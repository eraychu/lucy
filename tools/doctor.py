"""Jarvis kurulum doktoru: eksik anahtar, modül, cihaz, port ve ses sağlayıcısı kontrolü.

Kullanım:
    python -m tools.doctor            # hızlı, çevrimdışı kontroller
    python -m tools.doctor --online    # Fish bakiye/klon durumunu da sorar
    python main.py --doctor            # aynı rapor, Jarvis'i başlatmadan

Çıkış kodu: 0 = kritik sorun yok, 1 = kritik sorun var.
Amaç: "neden çalışmıyor?" turlarını bitirmek; her eksik için **çözüm komutu** yazmak.
"""
from core.jarvis_log import swallowed as _swallowed
import importlib
import os
import shutil
import socket
import sys
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")  # pygame importu banner basmasın

BASE_DIR = Path(__file__).resolve().parent.parent

# .env'i kendimiz yüklüyoruz: doctor tek başına çalıştığında config.settings import edilmez.
try:
    from dotenv import load_dotenv

    load_dotenv(BASE_DIR / ".env", override=True)
except Exception:
    _swallowed()

_results: list[dict] = []


def add(name: str, ok: bool, detail: str = "", fix: str = "", critical: bool = False) -> bool:
    _results.append({
        "name": str(name), "ok": bool(ok), "detail": str(detail or ""),
        "fix": str(fix or ""), "critical": bool(critical),
    })
    return bool(ok)


def _has(name: str) -> bool:
    return bool(str(os.getenv(name) or "").strip())


def check_keys() -> None:
    """API anahtarları: değer asla yazdırılmaz, yalnız var/yok."""
    required = [
        ("DEEPSEEK_API_KEY", "sohbet LLM'i"),
        ("GROQ_API_KEY", "konuşma tanıma (Whisper)"),
    ]
    optional = [
        ("FISH_API_KEY", "TTS (Kano klonu)"),
        ("GEMINI_API_KEY", "router / vision"),
        ("OPENROUTER_API_KEY", "vision yedeği"),
        ("CARTESIA_API_KEY", "TTS yedeği"),
    ]
    for key, why in required:
        add(f"Anahtar {key}", _has(key), why,
            f"{key}=... satırını .env dosyasına ekle", critical=True)
    for key, why in optional:
        add(f"Anahtar {key}", _has(key), why,
            f"{key}=... satırını .env dosyasına ekle (opsiyonel)")


def check_imports() -> None:
    """Kurulu olması gereken Python modülleri (özellik sessizce kapanmasın)."""
    mods = [
        ("sounddevice", "mikrofon / hoparlör", True),
        ("pygame", "ses çalma", True),
        ("numpy", "ses işleme", True),
        ("httpx", "HTTP istemcisi", True),
        ("faster_whisper", "yerel STT yedeği", False),
        ("mss", "ekran yakalama", False),
        ("PIL", "ekran görüntüsü işleme", False),
        ("uiautomation", "UI otomasyonu (isimle tıklama)", False),
        ("pyautogui", "koordinat tıklama / yazma", False),
        ("pyperclip", "pano nöbetçisi", False),
        ("playwright", "tarayıcı otomasyonu", False),
        ("soundfile", "ses dosyası okuma/yazma", False),
        ("ormsgpack", "Fish MessagePack gövdesi", False),
    ]
    for mod, why, crit in mods:
        try:
            importlib.import_module(mod)
            add(f"Modül {mod}", True, why, critical=crit)
        except Exception as exc:
            add(f"Modül {mod}", False, f"{why}: {type(exc).__name__}",
                f"pip install {mod}", critical=crit)


def check_audio() -> None:
    """Mikrofon ve çıkış cihazı var mı? (sesli modun ön koşulu)"""
    try:
        import sounddevice as sd

        devices = sd.query_devices()
        ins = [d for d in devices if d["max_input_channels"] > 0]
        outs = [d for d in devices if d["max_output_channels"] > 0]
        add("Mikrofon", bool(ins), f"{len(ins)} giriş cihazı",
            "Windows > Ayarlar > Ses > Giriş", critical=True)
        add("Hoparlör / kulaklık", bool(outs), f"{len(outs)} çıkış cihazı",
            "Windows > Ayarlar > Ses > Çıkış", critical=True)
        try:
            d = sd.query_devices(kind="input")
            add("Varsayılan giriş", True, str(d.get("name") or "?"))
        except Exception as exc:
            add("Varsayılan giriş", False, f"{type(exc).__name__}: {exc}",
                "Windows'ta varsayılan mikrofon seç", critical=True)
    except Exception as exc:
        add("Ses cihazları", False, f"{type(exc).__name__}: {exc}",
            "pip install sounddevice", critical=True)


def check_port(port: int = 8765) -> None:
    """Avatar sunucusu portu: dolu ise başka bir Jarvis açık olabilir."""
    busy = False
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.4)
            busy = s.connect_ex(("127.0.0.1", port)) == 0
    except Exception:
        busy = False
    add(f"Port {port}", not busy,
        "dolu (Jarvis zaten çalışıyor olabilir)" if busy else "boş",
        "Eski Jarvis penceresini kapat; tek kopya çalıştır")


def check_files() -> None:
    """Kritik dosyalar yerinde mi?"""
    items = [
        (BASE_DIR / "model" / "lucy.vrm", "avatar modeli", True),
        (BASE_DIR / "voice" / "studio" / "library" / "kano.wav", "Kano ses kaynağı", True),
        (BASE_DIR / "config" / "manifest.json", "sürüm/yetenek manifestosu", True),
        (BASE_DIR / "data" / "preferences.json", "tercihler", False),
        (BASE_DIR / ".env", "ortam değişkenleri", True),
    ]
    for path, why, crit in items:
        add(f"Dosya {path.name}", path.exists(), f"{why} ({path})",
            "Dosyayı geri yükle / oluştur", critical=crit)


def check_tts(online: bool = False) -> None:
    """TTS sağlayıcısı, klon kimliği ve (istenirse) Fish bakiyesi."""
    try:
        from core import preferences

        provider = str(preferences.get("tts.provider", "fish") or "fish").strip().lower()
        voice_id = str(preferences.get("tts.fish_voice_id", "") or "").strip()
        state = str(preferences.get("tts.fish_state", "") or "").strip()
    except Exception as exc:
        add("TTS tercihleri", False, f"{type(exc).__name__}: {exc}",
            "data/preferences.json dosyasını kontrol et")
        return
    add("TTS sağlayıcı", provider in ("fish", "cartesia", "auto"), provider,
        "TTS_PROVIDER=fish|cartesia|auto", critical=True)
    if provider in ("fish", "auto"):
        add("Fish klon kimliği", bool(voice_id),
            f"{voice_id[:10]}… ({state or 'durum bilinmiyor'})" if voice_id else "tanımlı değil",
            "python -m tools.fish_voice clone", critical=True)
    if not online:
        return
    try:
        from tools import fish_voice

        h = fish_voice.health()
        add("Fish bakiye / klon limiti", bool(h.get("ok")),
            f"kredi={h.get('credit')} limit={h.get('clone_limit')} model={h.get('model')}",
            "fish.audio > Billing > API credit yükle", critical=False)
    except Exception as exc:
        add("Fish bakiye / klon limiti", False, f"{type(exc).__name__}: {exc}",
            "FISH_API_KEY ve internet bağlantısını kontrol et")


def check_fs() -> None:
    """Log klasörü yazılabilir mi + disk alanı yeterli mi?"""
    logs = Path(os.getenv("JARVIS_LOG_DIR") or (BASE_DIR / "logs"))
    try:
        logs.mkdir(parents=True, exist_ok=True)
        probe = logs / ".doctor_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        add("logs/ yazılabilir", True, str(logs))
    except Exception as exc:
        add("logs/ yazılabilir", False, f"{type(exc).__name__}: {exc}",
            "Klasör izinlerini kontrol et", critical=True)
    try:
        free_gb = shutil.disk_usage(str(BASE_DIR)).free / (1024 ** 3)
        add("Disk alanı", free_gb >= 2.0, f"{free_gb:.1f} GB boş",
            "En az 2 GB boş alan bırak")
    except Exception:
        _swallowed()


def check_persona() -> None:
    """Karakter dosyası: geçerli mi, hangi karakter aktif?"""
    try:
        from soul import persona

        issues = persona.validate()
        add("Persona", not issues,
            persona.summary() if not issues else "; ".join(issues),
            "config/persona.yaml dosyasını düzelt (veya JARVIS_PERSONA ile başka dosya seç)",
            critical=False)
    except Exception as exc:
        add("Persona", False, f"{type(exc).__name__}: {exc}", "config/persona.yaml", critical=False)


def run(online: bool = False) -> list[dict]:
    """Tüm kontrolleri çalıştırır ve sonuç listesini döndürür."""
    _results.clear()
    check_keys()
    check_imports()
    check_audio()
    check_port()
    check_files()
    check_persona()
    check_tts(online=online)
    check_fs()
    return list(_results)


def print_report(results: list[dict] | None = None) -> int:
    results = list(_results) if results is None else list(results)
    print("\nJARVIS DOKTOR")
    print("=" * 46)
    for r in results:
        if r["ok"]:
            icon = "OK   "
        elif r["critical"]:
            icon = "HATA "
        else:
            icon = "UYARI"
        print(f"[{icon}] {r['name']}: {r['detail']}")
        if not r["ok"] and r["fix"]:
            print(f"         çözüm: {r['fix']}")
    fails = [r for r in results if not r["ok"] and r["critical"]]
    warns = [r for r in results if not r["ok"] and not r["critical"]]
    print(f"\n{len(fails)} kritik sorun, {len(warns)} uyarı.")
    if fails:
        print("Kritik sorunlar giderilmeden Jarvis tam çalışmayabilir.")
    return 1 if fails else 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    return print_report(run(online="--online" in argv))


if __name__ == "__main__":
    # Read-only diagnosis of Lucy's real prefs: point only the prefs store at data/ (no other store goes real).
    os.environ.setdefault("JARVIS_PREFS_FILE", str(BASE_DIR / "data" / "preferences.json"))
    raise SystemExit(main())
