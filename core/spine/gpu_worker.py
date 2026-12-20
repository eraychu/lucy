"""Persistent DirectML GPU vision sidecar (runs inside %LOCALAPPDATA%\\Lucy\\gpu-vision-env).

Protocol (binary stdin -> JSON-line stdout, stderr unused for protocol):
- Request: 4-byte little-endian uint32 `hdr_len` + `hdr_len` UTF-8 JSON bytes
  `{"w": int, "h": int, "modes": ["icon", "object", "ocr"], "conf": 0.25}`
  + `w * h * 3` raw BGR uint8 bytes.
  `hdr_len == 0` -> clean shutdown.
- Response: 1 UTF-8 JSON line:
  `{"ok": true, "providers": {...}, "ms": 14.2, "detections": [{"label": ..., "bbox": [x1,y1,x2,y2], "conf": 0.85, "source": "icon"|"object"|"ocr"}]}`
  All `bbox` coordinates are normalized `[0.0, 1.0]`.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import struct
import sys
import time
from typing import Any

import cv2
import numpy as np
import onnxruntime as ort

_COCO_NAMES = (
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat", "traffic light",
    "fire hydrant", "stop sign", "parking meter", "bench", "bird", "cat", "dog", "horse", "sheep", "cow",
    "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee",
    "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove", "skateboard", "surfboard",
    "tennis racket", "bottle", "wine glass", "cup", "fork", "knife", "spoon", "bowl", "banana", "apple",
    "sandwich", "orange", "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch",
    "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse", "remote", "keyboard", "cell phone",
    "microwave", "oven", "toaster", "sink", "refrigerator", "book", "clock", "vase", "scissors", "teddy bear",
    "hair drier", "toothbrush",
)


def _letterbox(bgr: np.ndarray, size: int = 640) -> tuple[np.ndarray, float, int, int]:
    h, w = bgr.shape[:2]
    scale = min(size / max(1, h), size / max(1, w))
    nw, nh = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
    resized = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_LINEAR)
    pad = np.full((size, size, 3), 114, dtype=np.uint8)
    pad[:nh, :nw] = resized
    rgb = pad[:, :, ::-1]
    blob = np.ascontiguousarray(rgb.transpose(2, 0, 1), dtype=np.float32) / 255.0
    return blob[None, ...], scale, w, h


def _nms(boxes: np.ndarray, scores: np.ndarray, iou_thresh: float = 0.45) -> list[int]:
    if len(boxes) == 0:
        return []
    x1, y1, x2, y2 = boxes[:, 0], boxes[:, 1], boxes[:, 2], boxes[:, 3]
    areas = np.maximum(0.0, x2 - x1) * np.maximum(0.0, y2 - y1)
    order = scores.argsort()[::-1]
    keep: list[int] = []
    while order.size > 0:
        i = int(order[0])
        keep.append(i)
        if order.size == 1:
            break
        xx1 = np.maximum(x1[i], x1[order[1:]])
        yy1 = np.maximum(y1[i], y1[order[1:]])
        xx2 = np.minimum(x2[i], x2[order[1:]])
        yy2 = np.minimum(y2[i], y2[order[1:]])
        inter = np.maximum(0.0, xx2 - xx1) * np.maximum(0.0, yy2 - yy1)
        iou = inter / np.maximum(1e-6, areas[i] + areas[order[1:]] - inter)
        order = order[1:][iou <= iou_thresh]
    return keep


class _Worker:
    def __init__(self, models_dir: Path) -> None:
        self.models_dir = models_dir
        self.icon_sess = self._load_onnx(models_dir / "OmniParser-icon_detect" / "onnx" / "model_fp16.onnx", basic=False)
        self.obj_sess = self._load_onnx(models_dir / "yolov10n" / "onnx" / "model.onnx", basic=True)
        self._ocr: Any = None
        self.providers = {
            "icon": self.icon_sess.get_providers() if self.icon_sess else [],
            "object": self.obj_sess.get_providers() if self.obj_sess else [],
        }

    def _load_onnx(self, path: Path, *, basic: bool) -> ort.InferenceSession | None:
        if not path.is_file():
            return None
        so = ort.SessionOptions()
        so.log_severity_level = 3
        if basic:
            so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
        try:
            sess = ort.InferenceSession(str(path), sess_options=so, providers=["DmlExecutionProvider", "CPUExecutionProvider"])
        except (OSError, RuntimeError, ValueError):
            sess = ort.InferenceSession(str(path), sess_options=so, providers=["CPUExecutionProvider"])
        # Warmup one static 640x640 tensor so DirectML compiles shaders once at startup
        inp = sess.get_inputs()[0]
        dtype = np.float16 if "float16" in inp.type else np.float32
        sess.run(None, {inp.name: np.zeros((1, 3, 640, 640), dtype=dtype)})
        return sess

    def _get_ocr(self):
        if self._ocr is None:
            from rapidocr_onnxruntime import RapidOCR
            self._ocr = RapidOCR(det_use_cuda=False, cls_use_cuda=False, rec_use_cuda=False)
        return self._ocr

    def run_icons(self, bgr: np.ndarray, conf_thresh: float = 0.20) -> list[dict[str, Any]]:
        if self.icon_sess is None:
            return []
        blob, scale, orig_w, orig_h = _letterbox(bgr, 640)
        inp = self.icon_sess.get_inputs()[0]
        if "float16" in inp.type:
            blob = blob.astype(np.float16)
        out = self.icon_sess.run(None, {inp.name: blob})[0]
        preds = np.asarray(out, dtype=np.float32).squeeze().T  # (8400, 5) -> cx, cy, w, h, conf
        if preds.ndim != 2 or preds.shape[1] < 5:
            return []
        scores = preds[:, 4]
        mask = scores >= conf_thresh
        if not np.any(mask):
            return []
        sel = preds[mask]
        sc = scores[mask]
        cx, cy, bw, bh = sel[:, 0], sel[:, 1], sel[:, 2], sel[:, 3]
        x1 = np.clip((cx - bw * 0.5) / scale / orig_w, 0.0, 1.0)
        y1 = np.clip((cy - bh * 0.5) / scale / orig_h, 0.0, 1.0)
        x2 = np.clip((cx + bw * 0.5) / scale / orig_w, 0.0, 1.0)
        y2 = np.clip((cy + bh * 0.5) / scale / orig_h, 0.0, 1.0)
        boxes = np.stack([x1, y1, x2, y2], axis=1)
        keep = _nms(boxes, sc, iou_thresh=0.45)[:60]
        return [
            {"label": "icon", "bbox": [round(float(v), 4) for v in boxes[i]], "conf": round(float(sc[i]), 3), "source": "icon"}
            for i in keep
        ]

    def run_objects(self, bgr: np.ndarray, conf_thresh: float = 0.25) -> list[dict[str, Any]]:
        if self.obj_sess is None:
            return []
        blob, scale, orig_w, orig_h = _letterbox(bgr, 640)
        inp = self.obj_sess.get_inputs()[0]
        if "float16" in inp.type:
            blob = blob.astype(np.float16)
        out = self.obj_sess.run(None, {inp.name: blob})[0]
        preds = np.asarray(out, dtype=np.float32).squeeze()  # (300, 6) -> x1, y1, x2, y2, conf, cls
        if preds.ndim != 2 or preds.shape[1] < 6:
            return []
        dets: list[dict[str, Any]] = []
        for row in preds:
            conf = float(row[4])
            if conf < conf_thresh:
                continue
            cls_id = int(row[5])
            label = _COCO_NAMES[cls_id] if 0 <= cls_id < len(_COCO_NAMES) else f"obj_{cls_id}"
            x1 = max(0.0, min(1.0, float(row[0]) / scale / orig_w))
            y1 = max(0.0, min(1.0, float(row[1]) / scale / orig_h))
            x2 = max(0.0, min(1.0, float(row[2]) / scale / orig_w))
            y2 = max(0.0, min(1.0, float(row[3]) / scale / orig_h))
            if x2 > x1 and y2 > y1:
                dets.append({
                    "label": label,
                    "bbox": [round(x1, 4), round(y1, 4), round(x2, 4), round(y2, 4)],
                    "conf": round(conf, 3),
                    "source": "object",
                })
        return dets[:40]

    def run_ocr(self, bgr: np.ndarray) -> list[dict[str, Any]]:
        h, w = bgr.shape[:2]
        # Downscale large frames to <= 800px wide & skip angle cls for fast UI/menu OCR
        if w > 800:
            s = 800.0 / w
            work = cv2.resize(bgr, (800, max(1, int(round(h * s)))), interpolation=cv2.INTER_AREA)
            wh, ww = work.shape[:2]
        else:
            work, ww, wh = bgr, w, h
        res, _ = self._get_ocr()(work, use_det=True, use_cls=False, use_rec=True)
        dets: list[dict[str, Any]] = []
        for item in (res or []):
            pts, text, score = item[0], str(item[1] or "").strip(), float(item[2])
            if not text or score < 0.45:
                continue
            xs = [float(p[0]) for p in pts]
            ys = [float(p[1]) for p in pts]
            x1 = max(0.0, min(1.0, min(xs) / max(1, ww)))
            y1 = max(0.0, min(1.0, min(ys) / max(1, wh)))
            x2 = max(0.0, min(1.0, max(xs) / max(1, ww)))
            y2 = max(0.0, min(1.0, max(ys) / max(1, wh)))
            dets.append({
                "label": text[:60],
                "bbox": [round(x1, 4), round(y1, 4), round(x2, 4), round(y2, 4)],
                "conf": round(score, 3),
                "source": "ocr",
            })
        return dets[:60]


def _read_exact(stream, n: int) -> bytes | None:
    chunks = []
    got = 0
    while got < n:
        part = stream.read(n - got)
        if not part:
            return None
        chunks.append(part)
        got += len(part)
    return b"".join(chunks)


def main() -> None:
    models_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else (
        Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Lucy" / "gpu-vision-env" / "models"
    )
    worker = _Worker(models_dir)
    stdin = sys.stdin.buffer
    stdout = sys.stdout.buffer
    # Announce ready
    ready = json.dumps({"ready": True, "providers": worker.providers}, ensure_ascii=False).encode("utf-8") + b"\n"
    stdout.write(ready)
    stdout.flush()

    while True:
        raw_len = _read_exact(stdin, 4)
        if not raw_len:
            break
        hdr_len = struct.unpack("<I", raw_len)[0]
        if hdr_len == 0:
            break
        raw_hdr = _read_exact(stdin, hdr_len)
        if not raw_hdr:
            break
        hdr = json.loads(raw_hdr.decode("utf-8"))
        w, h = int(hdr["w"]), int(hdr["h"])
        nbytes = w * h * 3
        raw_img = _read_exact(stdin, nbytes)
        if not raw_img:
            break
        t0 = time.perf_counter()
        try:
            bgr = np.frombuffer(raw_img, dtype=np.uint8).reshape((h, w, 3))
            modes = hdr.get("modes") or ["icon"]
            conf = float(hdr.get("conf", 0.22))
            dets: list[dict[str, Any]] = []
            if "icon" in modes:
                dets.extend(worker.run_icons(bgr, conf_thresh=conf))
            if "object" in modes:
                dets.extend(worker.run_objects(bgr, conf_thresh=conf))
            if "ocr" in modes:
                dets.extend(worker.run_ocr(bgr))
            resp = {"ok": True, "ms": round((time.perf_counter() - t0) * 1000.0, 2), "detections": dets}
        except (OSError, RuntimeError, ValueError, TypeError, KeyError) as exc:
            resp = {"ok": False, "error": f"{type(exc).__name__}: {exc}", "detections": []}
        stdout.write(json.dumps(resp, ensure_ascii=False).encode("utf-8") + b"\n")
        stdout.flush()


if __name__ == "__main__":
    main()
