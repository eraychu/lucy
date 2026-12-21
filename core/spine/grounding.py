"""Loop 1 Local GPU Grounder & Set-of-Mark (SoM) Fusion.

Combines:
1. Isolated RX 6650 XT DirectML GPU sidecar (`core/spine/gpu_worker.py` in `%LOCALAPPDATA%\\Lucy\\gpu-vision-env`):
   - OmniParser `icon_detect` (~12 ms)
   - YOLOv10n general object detector (~4 ms)
   - RapidOCR text detector (~200 ms, optional/on-demand in CURSOR mode)
2. Non-blocking Windows UIA tree fusion (optional, bounded timeout in CURSOR mode)
3. IoU deduplication into compact numbered `TargetAnchor`s (`[1]`, `[2]`, ...) + Set-of-Mark annotated JPEG.

Gracefully degrades to CPU/empty anchors if the GPU sidecar is not installed (offline tests stay 100% green).
"""
from __future__ import annotations

import atexit
import base64
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import threading
import time
from typing import Any

import cv2
import numpy as np

from core.jarvis_log import swallowed as _swallowed
from core.spine.state import TargetAnchor

_ENV_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Lucy" / "gpu-vision-env"
_ENV_PY = _ENV_DIR / "Scripts" / "python.exe"
_MODELS_DIR = _ENV_DIR / "models"
_WORKER_SCRIPT = Path(__file__).resolve().with_name("gpu_worker.py")

_ACTIVE_GROUNDERS: set["LocalGrounder"] = set()
_GLOCK = threading.Lock()
_WIN_OCR_LOCK = threading.Lock()
_WIN_OCR_TIMEOUT_S = 0.8
_WIN_OCR_CONF = 0.5


def gpu_env_available() -> bool:
    return _ENV_PY.is_file() and (_MODELS_DIR / "OmniParser-icon_detect" / "onnx" / "model_fp16.onnx").is_file()


def _iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if inter <= 0.0:
        return 0.0
    aa = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    ba = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    return inter / max(1e-6, aa + ba - inter)


def fuse_anchors(
    raw_items: list[dict[str, Any]],
    *,
    frame_ts: float,
    world_epoch: int,
    max_anchors: int = 45,
) -> tuple[TargetAnchor, ...]:
    """Deduplicate overlapping detections across UIA, OCR, Object, and Icon sources into numbered anchors."""
    # Priority: uia > ocr > object > icon (label-rich sources win over generic "icon" boxes)
    prio = {"uia": 4, "ocr": 3, "object": 2, "icon": 1}
    sorted_items = sorted(
        raw_items,
        key=lambda d: (prio.get(str(d.get("source", "")), 0), float(d.get("conf", 0.0))),
        reverse=True,
    )
    kept: list[dict[str, Any]] = []
    for item in sorted_items:
        bbox = item.get("bbox")
        if not bbox or len(bbox) != 4:
            continue
        box = (
            max(0.0, min(1.0, float(bbox[0]))),
            max(0.0, min(1.0, float(bbox[1]))),
            max(0.0, min(1.0, float(bbox[2]))),
            max(0.0, min(1.0, float(bbox[3]))),
        )
        if box[2] <= box[0] or box[3] <= box[1]:
            continue
        src = str(item.get("source") or "icon")
        lbl = str(item.get("label") or src).strip()
        merged = False
        for k in kept:
            if _iou(box, k["bbox"]) >= 0.55:
                # Enrich existing box label if it was generic "icon"
                if k["label"] == "icon" and lbl and lbl != "icon":
                    k["label"] = lbl
                merged = True
                break
        if not merged:
            kept.append({"label": lbl or "element", "bbox": box, "conf": float(item.get("conf", 0.5)), "source": src})
        if len(kept) >= max_anchors:
            break

    # Spatial reading order (top-to-bottom bands, left-to-right) for clean SoM numbering [1..N]
    kept.sort(key=lambda d: (round(d["bbox"][1] * 20), round(d["bbox"][0] * 40)))
    return tuple(
        TargetAnchor(
            anchor_id=str(i),
            label=d["label"],
            bbox_norm=d["bbox"],
            confidence=d["conf"],
            source=d["source"],
            frame_ts=frame_ts,
            world_epoch=world_epoch,
        )
        for i, d in enumerate(kept, 1)
    )


def render_som_jpeg(
    bgr: np.ndarray,
    anchors: tuple[TargetAnchor, ...],
    *,
    long_edge: int = 960,
    quality: int = 76,
    crosshair: bool = False,
) -> tuple[bytes, int, int]:
    """Resize frame to `long_edge`, overlay compact Set-of-Mark anchor numbers, and encode JPEG."""
    h, w = bgr.shape[:2]
    scale = min(1.0, long_edge / max(1, w, h))
    nw, nh = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
    canvas = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_AREA) if scale < 1.0 else bgr.copy()

    colors = {
        "uia": (80, 230, 80),
        "ocr": (0, 220, 255),
        "object": (255, 160, 40),
        "icon": (255, 90, 220),
    }
    for a in anchors:
        x1 = max(0, min(nw - 1, int(round(a.bbox_norm[0] * nw))))
        y1 = max(0, min(nh - 1, int(round(a.bbox_norm[1] * nh))))
        x2 = max(x1 + 1, min(nw, int(round(a.bbox_norm[2] * nw))))
        y2 = max(y1 + 1, min(nh, int(round(a.bbox_norm[3] * nh))))
        col = colors.get(a.source, (0, 230, 255))
        cv2.rectangle(canvas, (x1, y1), (x2, y2), col, 1)
        tag = a.anchor_id
        (tw, th), _ = cv2.getTextSize(tag, cv2.FONT_HERSHEY_SIMPLEX, 0.42, 1)
        ty1 = max(0, y1 - th - 4)
        cv2.rectangle(canvas, (x1, ty1), (min(nw, x1 + tw + 4), ty1 + th + 4), (15, 15, 20), -1)
        cv2.putText(canvas, tag, (x1 + 2, ty1 + th + 1), cv2.FONT_HERSHEY_SIMPLEX, 0.42, col, 1, cv2.LINE_AA)

    if crosshair:
        overlay = canvas.copy()
        guide_col = (180, 255, 180)
        x_ticks = (0.2, 0.35, 0.5, 0.65, 0.8)
        y_ticks = (0.25, 0.5, 0.75)
        for tx in x_ticks:
            px = max(0, min(nw - 1, int(round(tx * nw))))
            cv2.line(overlay, (px, 0), (px, nh - 1), guide_col, 1)
        for ty in y_ticks:
            py = max(0, min(nh - 1, int(round(ty * nh))))
            cv2.line(overlay, (0, py), (nw - 1, py), guide_col, 1)
        cv2.addWeighted(overlay, 0.35, canvas, 0.65, 0, canvas)

        font = cv2.FONT_HERSHEY_SIMPLEX
        for tx in x_ticks:
            lbl = f"{tx:g}"
            (tw, th), _ = cv2.getTextSize(lbl, font, 0.36, 1)
            px = max(2, min(nw - tw - 4, int(round(tx * nw)) - tw // 2))
            cv2.rectangle(canvas, (px - 2, 2), (px + tw + 2, th + 6), (12, 18, 12), -1)
            cv2.putText(canvas, lbl, (px, th + 3), font, 0.36, guide_col, 1, cv2.LINE_AA)
        for ty in y_ticks:
            lbl = f"{ty:g}"
            (tw, th), _ = cv2.getTextSize(lbl, font, 0.36, 1)
            py = max(th + 4, min(nh - 4, int(round(ty * nh)) + th // 2))
            cv2.rectangle(canvas, (2, py - th - 2), (tw + 6, py + 3), (12, 18, 12), -1)
            cv2.putText(canvas, lbl, (4, py), font, 0.36, guide_col, 1, cv2.LINE_AA)

        cx, cy = nw // 2, nh // 2
        cv2.line(canvas, (cx - 12, cy), (cx + 12, cy), (0, 255, 120), 1)
        cv2.line(canvas, (cx, cy - 12), (cx, cy + 12), (0, 255, 120), 1)

    ok, buf = cv2.imencode(".jpg", canvas, [int(cv2.IMWRITE_JPEG_QUALITY), max(20, min(95, int(quality)))])
    if not ok:
        raise RuntimeError("JPEG encode failed")
    return buf.tobytes(), nw, nh


def format_anchor_table(anchors: tuple[TargetAnchor, ...], *, limit: int = 35) -> str:
    """Compact anchor directory for Loop 2 / brain prompts (normalized 0..1000 centers)."""
    if not anchors:
        return "(yerel tespit edilen öğe yok)"
    lines = []
    for a in anchors[:limit]:
        cx, cy = a.center
        lines.append(f"[{a.anchor_id}] {a.source}: \"{a.label}\" @({int(cx*1000)},{int(cy*1000)})")
    return "\n".join(lines)


def encode_b64(jpeg: bytes) -> str:
    return base64.b64encode(jpeg).decode("ascii")


def _normalize_ocr_words(res: Any, width: float, height: float) -> list[dict[str, Any]]:
    """Convert a Windows OCR result into normalized per-word raw items for `fuse_anchors`."""
    items: list[dict[str, Any]] = []
    if res is None or width <= 0.0 or height <= 0.0:
        return items
    try:
        for line in res.lines:
            for word in line.words:
                label = str(word.text or "").strip()[:60]
                if not label:
                    continue
                rect = word.bounding_rect
                x, y, w, h = float(rect.x), float(rect.y), float(rect.width), float(rect.height)
                if not all(math.isfinite(v) for v in (x, y, w, h)) or w <= 0.0 or h <= 0.0:
                    continue
                bbox = [
                    round(min(1.0, max(0.0, x / width)), 4),
                    round(min(1.0, max(0.0, y / height)), 4),
                    round(min(1.0, max(0.0, (x + w) / width)), 4),
                    round(min(1.0, max(0.0, (y + h) / height)), 4),
                ]
                if bbox[2] > bbox[0] and bbox[3] > bbox[1]:
                    items.append({"label": label, "bbox": bbox, "conf": _WIN_OCR_CONF, "source": "ocr"})
    except Exception:  # noqa: BLE001 — malformed WinRT OCR objects -> discard partial results
        _swallowed()
        return []
    return items


def windows_ocr_items(bgr: np.ndarray) -> list[dict[str, Any]]:
    """OCR the already-captured BGR frame with Windows OCR on a bounded daemon worker.

    Single-flight: a second call returns `[]` immediately while an earlier (possibly hung)
    OCR job still owns the lock. Encoding, OCR and WinRT normalization run on the worker
    thread (WinRT thread affinity). Returns normalized word items or `[]` on failure/timeout.
    """
    if not isinstance(bgr, np.ndarray) or bgr.ndim < 2 or bgr.size == 0:
        return []
    height, width = bgr.shape[:2]
    if height <= 0 or width <= 0 or not _WIN_OCR_LOCK.acquire(blocking=False):
        return []
    box: list[list[dict[str, Any]]] = []

    def _work() -> None:
        try:
            import asyncio
            import tools.screen_text as screen_text

            ok, encoded = cv2.imencode(".png", bgr)
            if not ok or encoded is None or encoded.size == 0:
                return
            result = asyncio.run(screen_text._ocr_async(encoded.tobytes(), ""))
            ocr_res = result[0] if isinstance(result, tuple) and result else result
            box.append(_normalize_ocr_words(ocr_res, float(width), float(height)))
        except Exception:  # noqa: BLE001 — missing winsdk/module or OCR failure -> empty
            _swallowed()
        finally:
            _WIN_OCR_LOCK.release()

    worker = threading.Thread(target=_work, name="windows-ocr", daemon=True)
    try:
        worker.start()
    except Exception:  # noqa: BLE001 — thread start failure must not leak the single-flight lock
        _swallowed()
        _WIN_OCR_LOCK.release()
        return []
    worker.join(_WIN_OCR_TIMEOUT_S)
    return box[0] if box and not worker.is_alive() else []


class LocalGrounder:
    """Persistent client for the DirectML GPU vision worker."""

    def __init__(self, *, enabled: bool = True) -> None:
        self.enabled = bool(enabled)
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self.providers: dict[str, Any] = {}
        self.last_ms: float = 0.0
        self.last_error: str = ""
        with _GLOCK:
            _ACTIVE_GROUNDERS.add(self)

    def ensure_started(self) -> bool:
        if not self.enabled or not gpu_env_available():
            return False
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                return True
            self._close_locked()
            proc = None
            try:
                proc = subprocess.Popen(
                    [str(_ENV_PY), "-I", str(_WORKER_SCRIPT), str(_MODELS_DIR)],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                line = proc.stdout.readline() if proc.stdout else b""
                if not line:
                    self._proc = proc
                    self._close_locked()
                    self.last_error = "gpu worker exited before ready"
                    return False
                info = json.loads(line.decode("utf-8"))
                if not info.get("ready"):
                    self._proc = proc
                    self._close_locked()
                    self.last_error = "gpu worker not ready"
                    return False
                self._proc = proc
                self.providers = info.get("providers") or {}
                self.last_error = ""
                return True
            except (OSError, subprocess.SubprocessError, ValueError, TypeError) as exc:
                if proc is not None and self._proc is None:
                    self._proc = proc
                    self._close_locked()
                self.last_error = f"{type(exc).__name__}: {exc}"
                return False

    def detect(
        self,
        bgr: np.ndarray,
        *,
        modes: tuple[str, ...] = ("icon",),
        conf: float = 0.22,
        frame_ts: float | None = None,
        world_epoch: int = 1,
        extra_raw: list[dict[str, Any]] | None = None,
    ) -> tuple[TargetAnchor, ...]:
        """Run DirectML GPU detection on `bgr` and fuse with any `extra_raw` (e.g. UIA) detections."""
        ts = float(frame_ts if frame_ts is not None else time.monotonic())
        raw: list[dict[str, Any]] = list(extra_raw or [])
        if self.ensure_started():
            h, w = bgr.shape[:2]
            # Cap worker transport width to 960px (saves pipe bandwidth; YOLO uses 640px anyway)
            if w > 960:
                s = 960.0 / w
                send = np.ascontiguousarray(cv2.resize(bgr, (960, max(1, int(round(h * s)))), interpolation=cv2.INTER_AREA))
            else:
                send = np.ascontiguousarray(bgr)
            sh, sw = send.shape[:2]
            hdr = json.dumps({"w": sw, "h": sh, "modes": list(modes), "conf": float(conf)}).encode("utf-8")
            with self._lock:
                proc = self._proc
                if proc is not None and proc.poll() is None and proc.stdin and proc.stdout:
                    try:
                        proc.stdin.write(struct.pack("<I", len(hdr)))
                        proc.stdin.write(hdr)
                        proc.stdin.write(send.tobytes())
                        proc.stdin.flush()
                        line = proc.stdout.readline()
                        if line:
                            resp = json.loads(line.decode("utf-8"))
                            self.last_ms = float(resp.get("ms") or 0.0)
                            if resp.get("ok"):
                                raw.extend(resp.get("detections") or [])
                            else:
                                self.last_error = str(resp.get("error") or "")
                        else:
                            self._close_locked()
                    except (OSError, subprocess.SubprocessError, ValueError, TypeError) as exc:
                        self.last_error = f"{type(exc).__name__}: {exc}"
                        self._close_locked()
        return fuse_anchors(raw, frame_ts=ts, world_epoch=world_epoch)

    def _close_locked(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        try:
            if proc.stdin and proc.poll() is None:
                proc.stdin.write(struct.pack("<I", 0))
                proc.stdin.flush()
        except OSError:
            pass
        try:
            if proc.poll() is None:
                proc.wait(timeout=1.5)
        except subprocess.SubprocessError:
            try:
                proc.kill()
            except OSError:
                pass
        for s in (getattr(proc, "stdin", None), getattr(proc, "stdout", None)):
            try:
                if s is not None:
                    s.close()
            except OSError:
                pass

    def close(self) -> None:
        acquired = self._lock.acquire(timeout=1.5)
        if acquired:
            try:
                self._close_locked()
            finally:
                self._lock.release()
        else:
            proc = self._proc
            if proc is not None and proc.poll() is None:
                try:
                    proc.kill()
                except OSError:
                    _swallowed()
        with _GLOCK:
            _ACTIVE_GROUNDERS.discard(self)


def _close_all_grounders() -> None:
    with _GLOCK:
        gs = list(_ACTIVE_GROUNDERS)
        _ACTIVE_GROUNDERS.clear()
    for g in gs:
        try:
            g.close()
        except (OSError, RuntimeError):
            _swallowed()


atexit.register(_close_all_grounders)
