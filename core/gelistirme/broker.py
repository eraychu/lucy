"""CORE broker for an extension's requests (ADR-056 S6.2, K6-4): secrets never reach the sandbox.

`llm`: only when the manifest declares `izinler.llm`. CORE calls `llm_gateway` with the ONE purpose `ext`
(model_policy: cheap Haiku tier with the extract profile, low effort; one shared runaway fuse for all extensions);
the extension id goes to metrics as a unit tag (`ext_llm:<id>`), never as a purpose (no per-id fuse/metrics growth).
No tools are passed: the model's text goes back to the extension only. An undeclared request gets `hata`; the same
undeclared request signature again (in this process) marks the extension `supheli` in the registry (security, not a
behaviour cap). Everything the extension sends is external data; nothing here executes it.
"""
from __future__ import annotations

import threading

from core.gelistirme import GelistirmeHatasi
from core.gelistirme import paths as gpaths

KONU = "ext"                  # llm_gateway purpose (one row in model_policy)
MESAJ_MAX = 64                # engineering: messages in one request
KARAKTER_MAX = 200_000        # engineering: characters of one request (all messages)
CEVAP_TOKEN = 2048            # engineering: max_tokens of the reply
_ROLLER = ("system", "user", "assistant")

_LOCK = threading.Lock()
_BEYANSIZ: dict[str, set[str]] = {}     # eid -> undeclared request signatures seen in this process


def _reset_for_tests() -> None:
    with _LOCK:
        _BEYANSIZ.clear()


def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "gelistirme", msg)
    except (ImportError, OSError, ValueError, TypeError):
        return


def _llm_hatalari() -> tuple:
    from core import llm_gateway

    hatalar: list[type] = [llm_gateway.RunawayLoop, OSError, RuntimeError, ValueError, TypeError, KeyError,
                           AttributeError, IndexError, TimeoutError]
    try:
        import openai

        hatalar.append(openai.OpenAIError)
    except (ImportError, AttributeError):
        pass
    try:
        import anthropic

        hatalar.append(anthropic.AnthropicError)
    except (ImportError, AttributeError):
        pass
    return tuple(hatalar)


def _gateway_llm(mesajlar: list[dict]) -> str:
    from core import llm_gateway

    resp = llm_gateway.create(KONU, messages=mesajlar, max_tokens=CEVAP_TOKEN)
    return str(resp.choices[0].message.content or "")


def beyansiz(eid: str, imza: str) -> bool:
    """Record an undeclared request. True when this signature repeated and the extension is now `supheli`."""
    imza = str(imza)[:80]
    with _LOCK:
        seen = _BEYANSIZ.setdefault(eid, set())
        tekrar = imza in seen
        seen.add(imza)
    _log("warning", f"eklenti {eid}: beyan dışı istek ({imza}){' yineledi' if tekrar else ''}")
    if not tekrar:
        return False
    try:
        from core.gelistirme import registry

        registry.eklenti_durum(eid, "supheli", neden=f"beyan dışı istek yineledi: {imza}")
    except (GelistirmeHatasi, OSError, ValueError) as e:
        _log("warning", f"eklenti {eid} şüpheli işaretlenemedi: {type(e).__name__}")
    return True


def _mesajlar(ham) -> list[dict]:
    if isinstance(ham, str):
        ham = [{"role": "user", "content": ham}]
    if not isinstance(ham, list) or not ham or len(ham) > MESAJ_MAX:
        raise ValueError(f"mesajlar 1-{MESAJ_MAX} öğelik bir liste olmalı")
    out, toplam = [], 0
    for m in ham:
        if not isinstance(m, dict) or m.get("role") not in _ROLLER or not isinstance(m.get("content"), str):
            raise ValueError("her mesaj {role: system|user|assistant, content: metin} olmalı")
        toplam += len(m["content"])
        out.append({"role": m["role"], "content": m["content"]})
    if toplam > KARAKTER_MAX:
        raise ValueError("istek çok uzun")
    return out


class Broker:
    """One per run: answers the extension's `llm` requests. `cevapla` never raises (returns a `cevap` body)."""

    def __init__(self, eid: str, izinler: dict | None, *, llm_fn=None) -> None:
        self.eid = gpaths.check_id(eid)
        self.izinler = dict(izinler or {})
        self._llm = llm_fn or _gateway_llm

    def cevapla(self, m: dict) -> dict:
        """`m` = a validated `llm` message (ipc.coz). Returns `{istek_id, deger}` or `{istek_id, hata}`."""
        iid = m.get("istek_id")
        if not self.izinler.get("llm"):
            beyansiz(self.eid, "llm")
            return {"istek_id": iid, "hata": "bu eklenti manifest'te llm iznini beyan etmedi"}
        try:
            mesajlar = _mesajlar(m.get("mesajlar"))
        except ValueError as e:
            return {"istek_id": iid, "hata": str(e)}
        try:
            from core import metrics

            metrics.count(f"ext_llm:{self.eid}")
        except (ImportError, OSError, ValueError, TypeError):
            pass
        try:
            return {"istek_id": iid, "deger": self._llm(mesajlar)}
        except _llm_hatalari() as e:
            from core import llm_gateway

            if isinstance(e, llm_gateway.RunawayLoop):
                return {"istek_id": iid, "hata": "kaçak döngü sigortası: eklenti model çağrıları durduruldu"}
            _log("warning", f"eklenti {self.eid} llm çağrısı başarısız: {type(e).__name__}")
            return {"istek_id": iid, "hata": f"model çağrısı başarısız ({type(e).__name__})"}
