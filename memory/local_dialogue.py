"""Optional offline sentence search. Only vectors are cached, never message text or row ids."""
from __future__ import annotations

import hashlib
import os
import threading
from collections import OrderedDict

from core import data_paths
from core.jarvis_log import swallowed

ROOT = data_paths.BASE_DIR / "model" / "dialogue-minilm"
MODEL = ROOT / "model_quint8_avx2.onnx"
TOKENIZER = ROOT / "tokenizer.json"


class Encoder:
    def __init__(self):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.tokenizer = Tokenizer.from_file(str(TOKENIZER))
        self.tokenizer.enable_truncation(max_length=128)
        self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.session = ort.InferenceSession(str(MODEL), opts, providers=["CPUExecutionProvider"])
        self.names = {i.name for i in self.session.get_inputs()}

    def encode(self, texts):
        import numpy as np

        enc = self.tokenizer.encode_batch(texts)
        ids = np.asarray([e.ids for e in enc], dtype=np.int64)
        mask = np.asarray([e.attention_mask for e in enc], dtype=np.int64)
        inputs = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self.names:
            inputs["token_type_ids"] = np.zeros_like(ids)
        hidden = self.session.run(None, inputs)[0]
        pooled = (hidden * mask.astype(np.float32)[:, :, None]).sum(axis=1)
        return pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-9)


_LIMIT = 1024
_lock = threading.Lock()
_vectors: OrderedDict = OrderedDict()
_encoder: Encoder | None = None
_failed = False


def enabled():
    return (os.getenv("JARVIS_LOCAL_DIALOGUE", "1" if data_paths.real_data() else "0") == "1"
            and MODEL.is_file() and TOKENIZER.is_file() and not _failed)


def _matrix(texts):
    import numpy as np

    global _encoder
    if _encoder is None:
        _encoder = Encoder()
    keys = [hashlib.sha256(x.encode()).digest() for x in texts]
    missing = {k: x for k, x in zip(keys, texts) if k not in _vectors}
    todo = list(missing)
    for i in range(0, len(todo), 8):
        batch = todo[i:i + 8]
        for k, vec in zip(batch, _encoder.encode([missing[key] for key in batch])):
            _vectors[k] = vec.copy()
    result = np.stack([_vectors[k] for k in keys])
    for k in keys:
        _vectors.move_to_end(k)
    while len(_vectors) > _LIMIT * 2:
        _vectors.popitem(last=False)
    return result


def warm():
    """Run on the existing summary worker. One batch per lock so a foreground lookup can go first."""
    if not enabled():
        return
    from core.understanding.overheard import split_unsure_row
    from memory import database
    from memory.dialogue import excerpt

    with database.connect() as db:
        rows = db.execute("SELECT content FROM messages WHERE role IN ('user', 'assistant') "
                          "ORDER BY id DESC LIMIT ?", (_LIMIT,)).fetchall()
    texts = [excerpt(text, 480) for (text,) in rows if not split_unsure_row(text)[0]
             and not text.startswith("[claudetest]")]
    for i in range(0, len(texts), 8):
        with _lock:
            _matrix(texts[i:i + 8])


def nearest(query, rows):
    """Rerank only on deliberate recall. Candidates are always read afresh from the eligible SQL rows."""
    global _failed
    if not rows or not enabled():
        return {}
    from memory.dialogue import excerpt

    candidates = rows[:_LIMIT]
    try:
        with _lock:
            matrix = _matrix([excerpt(text, 480) for _, text in candidates] + [query[:480]])
        scores = matrix[:-1] @ matrix[-1]
        best = float(scores.max())
        return {candidates[i][0]: float(scores[i]) for i in scores.argsort()[::-1][:3]
                if scores[i] >= max(0.40, best - 0.09)}
    except Exception:  # noqa: BLE001 — optional native runtime, keep exact search available
        _failed = True
        swallowed()
        return {}

