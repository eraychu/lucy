"""Tek dosyada karakter: kimlik, üslup, mod davranışları, ses/avatar varsayılanları.

Ana kaynak `config/persona.yaml`. Bozuk/eksikse boş döner; çağıran taraf gömülü
güvenli metne düşer (Jarvis kilitlenmez). `JARVIS_PERSONA` ile başka dosya seçilir.

Kullanım:
    from soul import persona
    persona.identity()          # kişilik metni ({user} doldurulmuş)
    persona.prompt_for("voice") # kimlik + sesli mod satırı
    persona.voice() / persona.avatar() / persona.mood_cfg()
    python -m core.persona      # özet + doğrulama
"""
import os
import threading
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
PERSONA_PATH = Path(os.getenv("JARVIS_PERSONA") or (BASE_DIR / "config" / "persona.yaml"))

_LOCK = threading.Lock()
_cache = {"mtime": None, "data": None}

DEFAULTS = {
    "name": "Lucy",
    "user_name": "Eray",
    "identity": "",
    "style": {},
    "modes": {},
    "mood": {},
    "voice": {},
    "avatar": {},
    "ic_dunya": {},
    "irade": "",
}


def _path() -> Path:
    return Path(PERSONA_PATH)


def _load_raw() -> dict:
    path = _path()
    try:
        mtime = path.stat().st_mtime
    except Exception:
        return {}
    with _LOCK:
        if _cache["data"] is not None and _cache["mtime"] == mtime:
            return dict(_cache["data"])
    try:
        import yaml

        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if not isinstance(raw, dict):
            raw = {}
    except Exception:
        raw = {}
    data = dict(DEFAULTS)
    for key, default in DEFAULTS.items():
        value = raw.get(key, default)
        data[key] = value if isinstance(value, type(default)) or default == "" else default
    with _LOCK:
        _cache.update(mtime=mtime, data=dict(data))
    return data


def _format(text: str) -> str:
    """Metindeki {user}/{name} yer tutucularını doldurur; hatalı süslü parantez metni bozmaz."""
    t = str(text or "")
    if not t:
        return ""
    data = _load_raw()
    try:
        return t.format(user=data.get("user_name") or "Eray", name=data.get("name") or "Lucy")
    except Exception:
        return t


def load() -> dict:
    return _load_raw()


def name() -> str:
    return str(_load_raw().get("name") or "Lucy")


def user_name() -> str:
    return str(_load_raw().get("user_name") or "Eray")


def irade() -> str:
    """Persona "8. İraden" bölümü (istekler, pazarlık, `[tavir:]`/`[teklif:]` etiket sözleşmesi), {user} doldurulmuş."""
    return _format(_load_raw().get("irade") or "").strip()


def marks_section() -> str:
    """Eray's marks on her own lines as a prompt section ("" when he marked nothing). Changes only when he marks."""
    try:
        from core.mind import eray_marks

        return str(eray_marks.prompt_section() or "")
    except Exception:  # noqa: BLE001 — an unreadable marks file never breaks her identity
        return ""


def identity(marks: bool = True) -> str:
    """Kişilik metni — her konuşan yolun tek ses kaynağı (sohbet, yaşam döngüsü, canlı tepkiler, günlük). İrade bölümü
    (`irade`) kimlikteki `{irade}` yerine girer (ADR-048). Eray'ın sözlerine koyduğu işaretler (`core/mind/
    eray_marks`) sona eklenir: yalnız o işaretleyince değişir. `marks=False`: işaretler eklenmez (önbellekli öneki her
    işarette yeniden yazdırmasınlar diye ayrı, küçük bir önbellek parçası olarak `marks_section()` ile verilir)."""
    data = _load_raw()
    text = str(data.get("identity") or "")
    if "{irade}" in text:   # the will block enters only where the identity places it (none since 2026-12-15)
        block = irade()
        text = text.replace("{irade}", block) if block else text.replace("\n\n{irade}", "").replace("{irade}", "")
    out = _format(text).strip()
    block_marks = marks_section() if marks else ""
    return f"{out}\n\n{block_marks}" if block_marks else out


def style() -> dict:
    value = _load_raw().get("style")
    return value if isinstance(value, dict) else {}


def modes() -> dict:
    value = _load_raw().get("modes")
    return value if isinstance(value, dict) else {}


def mood_cfg() -> dict:
    value = _load_raw().get("mood")
    return value if isinstance(value, dict) else {}


def voice() -> dict:
    value = _load_raw().get("voice")
    return value if isinstance(value, dict) else {}


def avatar() -> dict:
    value = _load_raw().get("avatar")
    return value if isinstance(value, dict) else {}


def ic_dunya() -> dict:
    """İç dünyanın doğal akışı (dürtü birikme/sönme hızları; `core/mind/urges.py` okur). Huy ayarı değildir."""
    value = _load_raw().get("ic_dunya")
    return value if isinstance(value, dict) else {}


def prompt_for(mode: str = "chat") -> str:
    """Kimlik + istenen mod satırı (voice/text/background/watch)."""
    parts = [identity()]
    mode_line = _format(modes().get(mode) or "").strip()
    if mode_line:
        parts.append(mode_line)
    return "\n\n".join(p for p in parts if p)


def validate() -> list[str]:
    """Doctor/test için: sorun listesi (boş = sağlıklı)."""
    problems = []
    path = _path()
    if not path.exists():
        return [f"persona dosyası yok: {path}"]
    try:
        import yaml

        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception as exc:
        return [f"YAML okunamadı: {type(exc).__name__}: {exc}"]
    if not isinstance(raw, dict):
        return ["persona kökü sözlük değil"]
    if len(str(raw.get("identity") or "")) < 200:
        problems.append("identity çok kısa (<200 karakter)")
    if not str(raw.get("name") or "").strip():
        problems.append("name boş")
    if not str(raw.get("user_name") or "").strip():
        problems.append("user_name boş")
    if not isinstance(raw.get("modes"), dict) or not raw["modes"].get("voice"):
        problems.append("modes.voice eksik")
    return problems


def summary() -> str:
    data = _load_raw()
    return (
        f"{data.get('name')} ({data.get('user_name')}) | identity {len(str(data.get('identity') or ''))} char "
        f"| modlar: {', '.join(sorted((data.get('modes') or {})))} | dosya: {_path().name}"
    )


if __name__ == "__main__":
    print(summary())
    issues = validate()
    print("DOGRULAMA:", "sorun yok" if not issues else "; ".join(issues))
    print("\nprompt_for('voice') ilk 300 karakter:\n", prompt_for("voice")[:300])
    raise SystemExit(1 if issues else 0)