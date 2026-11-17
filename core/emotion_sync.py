"""Duygu yayınının TEK kapısı (backend → avatar + frontend).

Faz 2 mimarisi: `soul/mood.py` iç durumun tek doğru kaynağıdır. Bu modül o
durumu okur ve **tek noktadan** şu kanallara dağıtır:

1. `jarvis_bridge.set_emotion()` → VRM yüz ifadesi (avatar duygu sözlüğü).
2. `jarvis_bridge.set_blush()`     → kızarma blend shape'i (0..1).
3. `jarvis_bridge.send_lucy_emotion()` → WebSocket `lucy_emotion` (tam eksen).
4. `self_state.record_emotion()`   → karakter günlüğü (salt okunur tüketici).

Neden: Faz 1'de frontend kendi `affection/annoyance` değerlerini hesaplıyordu;
backend ile çelişebiliyordu. Artık frontend yalnızca dinler.

Performans: `push()` bir sözlük okuması + karşılaştırmadır (≪ 1 ms). Değişim
yoksa veya 350 ms throttle içindeyse hiçbir şey yayınlanmaz (WebSocket trafiği
şişmez). Disk yazımı yoktur — kalıcılık `mood.py`'nin işidir.
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import threading
import time

from soul import mood as _mood

_LOCK = threading.RLock()
_MIN_INTERVAL = 0.35   # sn; aynı duygu için art arda yayınları bastırır
_AXIS_EPS = 0.07       # bu farkın altındaki eksen oynamaları "değişmedi" sayılır
_BUCKET = 0.1          # blush/energy 0.1'lik kovalara yuvarlanır

_LAST = {"payload": None, "at": 0.0}


def _rounded(payload: dict) -> dict:
    """Karşılaştırma için gürültüsüz kopya (float jitter'ı yayına dönüşmesin)."""
    out = {}
    for key, value in payload.items():
        if isinstance(value, bool) or isinstance(value, str):
            out[key] = value
        else:
            try:
                out[key] = round(float(value), 2)
            except Exception:
                out[key] = value
    return out


def _bucket(value) -> float:
    try:
        return round(float(value) / _BUCKET) * _BUCKET
    except Exception:
        return 0.0


def _changed(cur: dict, prev: dict | None) -> bool:
    if not prev:
        return True
    for key in ("label", "bond", "sulking"):
        if cur.get(key) != prev.get(key):
            return True
    for key in ("anger", "hurt", "flustered", "playful", "energy", "speech_fatigue"):
        if abs(float(cur.get(key) or 0.0) - float(prev.get(key) or 0.0)) >= _AXIS_EPS:
            return True
    if _bucket(cur.get("flustered")) != _bucket(prev.get("flustered")):
        return True
    return False


def snapshot() -> dict:
    """Anlık duygu paketi (yayın yapmaz; yeni bağlanan istemci hidrasyonu)."""
    payload = _mood.emotion_axes()
    payload["ts"] = round(time.time(), 3)
    return payload


def _emit(payload: dict, hold_ms: int = 0) -> None:
    """Duyguyu avatar + WebSocket kanallarına dağıtır (hatalar yutulur)."""
    try:
        avatar_emotion = _mood.avatar_emotion()
    except Exception:
        avatar_emotion = str(payload.get("label") or "neutral")
    if hold_ms <= 0:
        try:
            hold_ms = 6000 if _mood.is_active() else 0
        except Exception:
            hold_ms = 0
    try:
        import jarvis_bridge

        fn = getattr(jarvis_bridge, "set_emotion", None)
        if callable(fn):
            fn(avatar_emotion, hold_ms=int(hold_ms or 0))
        fn_blush = getattr(jarvis_bridge, "set_blush", None)
        if callable(fn_blush):
            fn_blush(float(payload.get("flustered") or 0.0))
        fn_axes = getattr(jarvis_bridge, "send_lucy_emotion", None)
        if callable(fn_axes):
            fn_axes(payload)
    except Exception:
        _swallowed()
    try:
        from core import self_state

        self_state.record_emotion(str(payload.get("label") or "neutral"))
    except Exception:
        _swallowed()
    # Bağ aşaması evrimi (yeni → arkadaş → yakın → özel): geçişte tek olay.
    try:
        trans = _mood.check_bond_transition()
        if trans:
            import jarvis_bridge

            fn = getattr(jarvis_bridge, "send_lucy_event", None)
            if callable(fn):
                fn({
                    "kind": "bond",
                    # Statik bağ cümlesi yok; metin gerekiyorsa iç ses/LLM hattı üretir.
                    "text": "",
                    "emotion": "shy" if trans.get("up") else "sad",
                    **trans,
                })
    except Exception:
        _swallowed()


def push(force: bool = False, hold_ms: int = 0, min_interval: float = _MIN_INTERVAL) -> dict | None:
    """Duygu değiştiyse tek noktadan yayınla; değişmediyse None.

    force=True: throttle'ı atla (önemli anlar: barışma, veto, kıskançlık).
    hold_ms: avatar duygusunu sabitleme süresi (0 → mood.is_active()'e göre).
    """
    payload = snapshot()
    compare = _rounded(payload)
    now = time.time()
    with _LOCK:
        prev = _LAST["payload"]
        if not force and not _changed(compare, prev):
            return None
        if not force and prev is not None and (now - float(_LAST["at"] or 0.0)) < float(min_interval):
            return None
        _LAST["payload"] = compare
        _LAST["at"] = now
    _emit(payload, hold_ms=hold_ms)
    return payload


def refresh(force: bool = False, hold_ms: int = 0) -> dict | None:
    """`push` takma adı (çağrı yerlerinde okunabilirlik için)."""
    return push(force=force, hold_ms=hold_ms)


def on_interaction(kind: str, region: str = "?", intensity: float = 0.5) -> dict | None:
    """Fiziksel etkileşimi ruh haline işle + yayınla (server köprüsü için).

    headpat: onarım yolu (öfke/kırgınlık azalır, utanma artar).
    poke   : ılımlı; tekrarı `interaction_react` ve frontend annoyance'ında zaten.
    """
    k = str(kind or "").strip().lower()
    try:
        if k == "headpat":
            _mood.apply_headpat(float(intensity or 0.8))
            return push(force=True)
        if k in ("hug", "pat"):
            _mood.apply_headpat(float(intensity or 0.6))
            return push(force=True)
    except Exception:
        return None
    return push()


def reset_throttle() -> None:
    """Test / teşhis: throttle penceresini sıfırla."""
    with _LOCK:
        _LAST["payload"] = None
        _LAST["at"] = 0.0
