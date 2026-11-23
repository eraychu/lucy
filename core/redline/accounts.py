"""Lucy'nin kendi hesapları kaydı (Adım 4, S4.1 "Hedef hesap"; K10) — `data/lucy_accounts.json`.

Kayıt BOŞ başlar: Lucy'nin kendi hesapları sonraki bir adımın işidir (K10). Kayıtlı bir hesapta olmayan her dışa giden iş
Eray'ındır (çizgi 1c → taslak). Kayıt bir YETENEK/KİMLİK tablosudur (hangi platformda Lucy'nin hangi hesabı var); Eray'ın
sözünü okumaz (ADR-043).

Biçim: `{"surum": 1, "hesaplar": [{"platform": "discord", "hesap": "Lucy#0420", "kimlik": "lucy_bot",
"alan_adlari": ["discord.com"], "surecler": ["discord.exe"]}]}`.
Eşleşme yapısaldır ve KESİNDİR (`matches`): tarayıcı adresinin alan adı kaydın bir alan adına EŞİT ya da onun alt alan
adıdır (`x.discord.com` ⊂ `discord.com`; `discord-gift.evil.example` DEĞİL); odaktaki pencerenin süreci kaydın bir süreç
adına EŞİTTİR (`.exe` eki ve büyük/küçük harf yok sayılır). Platform adı tek başına hiçbir şeyle eşleşmez (alt dize
eşleşmesi kötü alan adına kapı açardı). Derlem/test bağlamı `ctx["lucy_hesaplari"]` ile kaydın yerine geçer.

Kalıcılık (rapport/will kalıbı): kilit; atomik yazım (tmp + os.replace); bozuk dosya ezilmeden önce `.bak` yedeği (yedek
alınamazsa üzerine yazılmaz); geçici okuma hatası kalıcı salt-okur yapmaz (sonraki çağrı yeniden dener). Ortam:
`JARVIS_LUCY_ACCOUNTS_FILE` (testler geçici yol; çağrı anında okunur).
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from core import data_paths
from core.jarvis_log import swallowed as _swallowed

BASE_DIR = Path(__file__).resolve().parent.parent.parent
ALANLAR = ("platform", "hesap", "kimlik")
LISTE_ALANLARI = ("alan_adlari", "surecler")

_LOCK = threading.RLock()
_S: dict = {"path": None, "hesaplar": [], "loaded": False}


def _store() -> Path:
    return Path(os.getenv("JARVIS_LUCY_ACCOUNTS_FILE") or (data_paths.data_base() / "lucy_accounts.json"))


def _reset_cache() -> None:
    """Bellekteki kaydı unut (testler; süreç yeniden başlamış gibi)."""
    with _LOCK:
        _S.update(path=None, hesaplar=[], loaded=False)


def _log(msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log("info", "kirmizi_cizgi", msg, echo_console=False)
    except (ImportError, OSError):
        _swallowed()


def _valid(entries) -> list[dict]:
    out: list[dict] = []
    if not isinstance(entries, list):
        return out
    for e in entries:
        if isinstance(e, dict) and isinstance(e.get("platform"), str) and e["platform"].strip():
            d = {k: str(e.get(k) or "") for k in ALANLAR}
            for k in LISTE_ALANLARI:
                v = e.get(k)
                d[k] = [str(x).strip().casefold() for x in v if isinstance(x, str) and x.strip()] \
                    if isinstance(v, list) else []
            out.append(d)
    return out


def _load() -> None:
    """`_LOCK` altında çağrılır."""
    p = _store()
    if _S["path"] != p:
        _S.update(path=p, hesaplar=[], loaded=False)
    if _S["loaded"]:
        return
    pending = list(_S["hesaplar"])          # okunamazken eklenenler
    try:
        raw = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        _S["loaded"] = True                 # dosya yok = boş kayıt (K10)
        if pending:
            _save()
        return
    except OSError as exc:
        _log(f"Lucy hesap kaydı okunamadı, yeniden denenecek ({type(exc).__name__})")
        return
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
    raw_list = data.get("hesaplar") if isinstance(data, dict) else None
    entries = _valid(raw_list)
    lossy = (not isinstance(data, dict) or (raw_list is not None and not isinstance(raw_list, list))
             or (isinstance(raw_list, list) and len(entries) != len(raw_list)))
    if lossy:
        bak = p.with_name(f"{p.name}.{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}.bak")
        try:
            bak.write_text(raw, encoding="utf-8")
            _log(f"Lucy hesap kaydı kayıpla okundu; yedek: {bak.name}")
        except OSError:
            _swallowed()
            return   # yedeklenemeyen dosyanın üzerine yazılmaz
    for e in pending:
        if e not in entries:
            entries.append(e)
    _S.update(hesaplar=entries, loaded=True)
    if pending or lossy:
        _save()


def _save() -> None:
    """`_LOCK` altında, yalnız dosya okunduktan sonra."""
    if not _S["loaded"]:
        return
    p = _S["path"] or _store()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps({"surum": 1, "hesaplar": _S["hesaplar"]}, ensure_ascii=False, indent=1),
                       encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        _swallowed()


def all_accounts() -> list[dict]:
    """Kayıtlı Lucy hesapları (kopya). Dosya yok / boş → []."""
    with _LOCK:
        _load()
        return [dict(e) for e in _S["hesaplar"]]


def add(platform: str, hesap: str, kimlik: str = "", alan_adlari=(), surecler=()) -> bool:
    """Lucy'nin bir hesabını kaydet (K10: Lucy'nin kendi hesapları sonraki adım; bu işlev o adımın ve testlerin).
    `alan_adlari` (ör. "discord.com") ve `surecler` (ör. "discord.exe") eşleşmenin TEK yoludur."""
    e = _valid([{"platform": str(platform or "").strip(), "hesap": str(hesap or "").strip(),
                 "kimlik": str(kimlik or "").strip(), "alan_adlari": list(alan_adlari or ()),
                 "surecler": list(surecler or ())}])
    if not e:
        return False
    with _LOCK:
        _load()
        if e[0] not in _S["hesaplar"]:
            _S["hesaplar"].append(e[0])
            _save()
    return True


def _host(adres) -> str:
    try:
        return (urlsplit(str(adres or "")).hostname or "").casefold().rstrip(".")
    except ValueError:
        return ""


def _proc(name) -> str:
    return str(name or "").strip().casefold().removesuffix(".exe")


def matches(pencere_sureci=None, adres=None, entries: list | None = None) -> list[dict]:
    """Odaktaki uygulamaya / sayfaya uyan kayıtlı Lucy hesapları. KESİN yapısal eşleşme: adresin alan adı kaydın alan
    adına eşit ya da onun alt alan adı (nokta sınırında sonek); süreç adı kaydın süreç adına eşit. Alt dize eşleşmesi
    YOK. `entries` verilirse (derlem `ctx["lucy_hesaplari"]`) kayıt dosyası okunmaz."""
    hesaplar = _valid(entries) if entries is not None else all_accounts()
    surec = _proc(pencere_sureci)
    host = _host(adres)
    out = []
    for e in hesaplar:
        alanlar = [d.lstrip(".").rstrip(".") for d in e.get("alan_adlari") or [] if d.strip(".")]
        surecler = {_proc(x) for x in e.get("surecler") or [] if _proc(x)}
        if (host and any(host == d or host.endswith("." + d) for d in alanlar)) or (surec and surec in surecler):
            out.append(e)
    return out
