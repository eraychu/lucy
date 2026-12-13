"""`media_control` reads the state back after the key / session call: "sent" is not "done" (CLAIM_AUDIT cause 5).
Fakes only: no key is sent, no media is touched, no PowerShell runs."""
import ctypes
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

from core import tool_result  # noqa: E402
from tools import desk_system, hands, local  # noqa: E402

PASS = 0


def check(cond, msg=""):
    global PASS
    assert cond, msg
    PASS += 1


class Audio:
    """Stateful Core Audio fake: `reacts` = whether a key / set call moves the level."""

    def __init__(self, level=50.0, muted=False, reacts=True):
        self.level, self.muted, self.reacts = level, muted, reacts
        self.sets = []

    def get(self):
        return {"level": self.level, "muted": self.muted}

    def set_level(self, p):
        self.sets.append(("level", p))
        if self.reacts:
            self.level = p

    def set_mute(self, m):
        self.sets.append(("mute", m))
        if self.reacts:
            self.muted = m


def run(action, audio=None, now_playing=None, protected=False, session="OK:True"):
    """-> (result, keys_sent). `now_playing`: list of `_get_now_playing` answers, returned in order (last one repeats)."""
    keys = []
    reads = list(now_playing or ["NO_MEDIA_PLACEHOLDER"])
    calls = []

    def fake_np():
        calls.append(1)
        return reads.pop(0) if len(reads) > 1 else reads[0]

    def fake_key(vk, a, b, c):
        if b == 2:   # key-up
            return
        keys.append(vk)
        if audio is not None and audio.reacts and vk in (0xAF, 0xAE):
            audio.level += 2.0 if vk == 0xAF else -2.0

    user32 = ctypes.windll.user32
    with patch.object(user32, "keybd_event", fake_key), patch.object(desk_system, "AUDIO", audio or Audio()), \
            patch.object(local, "_get_now_playing", fake_np), patch.object(local, "_media_session_call", lambda m: session), \
            patch.object(hands, "_anticheat_refusal", lambda: "Korumalı oyun açık." if protected else ""), \
            patch("time.sleep"):
        out = local.media_control(action)
    return out, keys, len(calls)


def test_parse():
    p = local._parse_now_playing("PLAYING: Daft Punk - One More Time [Playing | Spotify.exe]")
    check(p == {"title": "Daft Punk - One More Time", "status": "Playing", "app": "Spotify.exe"}, p)
    check(local._parse_now_playing("SPOTIFY: Song - Artist")["title"] == "Song - Artist", "spotify window title")
    check(local._parse_now_playing("Şu an aktif bir medya oturumu bulunamadı.").get("none") is True, "no session")


def test_volume_key_read_back():
    a = Audio(50.0)
    out, keys, _ = run("volume_up", audio=a)
    check(keys == [0xAF] and out.startswith("Medya komutu gönderildi: volume_up."), out)
    check("ses %50 → %52" in out and "sessiz hayır → hayır" in out, out)
    check(tool_result.classify(out, "media_control").status == "ok", out)


def test_volume_key_without_effect_is_unverified():
    out, keys, _ = run("volume_down", audio=Audio(0.0, reacts=False))
    check(keys == [0xAE] and out.startswith("DOĞRULANAMADI:") and "değişmedi" in out, out)
    check(tool_result.classify(out, "media_control").status == "unverified", out)


def test_unreadable_state_says_so():
    class Broken:
        reacts = False

        def get(self):
            raise OSError("ses aygıtı yok")

    out, keys, _ = run("volume_up", audio=Broken())
    check(keys == [0xAF], "the key is still sent when the state cannot be read")
    check(out.startswith("GÖNDERİLDİ (okunamaz):") and "ses aygıtı yok" in out, out)
    check(tool_result.classify(out, "media_control").status == "unverified", out)


def test_transport_read_back():
    pl = "PLAYING: A - B [Playing | Spotify.exe]"
    pa = "PLAYING: A - B [Paused | Spotify.exe]"
    out, keys, reads = run("play_pause", now_playing=[pl, pa])
    check(keys == [0xB3] and "Playing → Paused" in out and "«A - B»" in out and reads == 2, f"{out} {reads}")
    check(tool_result.classify(out, "media_control").status == "ok", out)
    out, _, _ = run("next", now_playing=["PLAYING: A - B [Playing | S]", "PLAYING: C - D [Playing | S]"])
    check("Playing: A - B → Playing: C - D" in out, out)


def test_transport_unchanged_looks_twice():
    pl = "PLAYING: A - B [Playing | Spotify.exe]"
    out, keys, reads = run("play_pause", now_playing=[pl])
    check(keys == [0xB3] and out.startswith("DOĞRULANAMADI:") and reads == 3, f"{out} {reads}")
    check(tool_result.classify(out, "media_control").status == "unverified", out)


def test_protected_game_read_back():
    a = Audio(50.0)
    out, keys, _ = run("volume_down", audio=a, protected=True)
    check(keys == [] and a.sets == [("level", 48.0)] and "tuş gönderilmedi" in out and "ses %50 → %48" in out, f"{out} {keys}")
    check(tool_result.classify(out, "media_control").status == "ok", out)
    a = Audio(50.0, reacts=False)
    out, keys, _ = run("mute", audio=a, protected=True)
    check(keys == [] and out.startswith("DOĞRULANAMADI:") and "uygulandı: mute" in out, out)
    out, keys, _ = run("pause", now_playing=["PLAYING: A - B [Playing | S]", "PLAYING: A - B [Paused | S]"], protected=True)
    check(keys == [] and "medya oturumu üzerinden" in out and "Playing → Paused" in out, out)
    out, keys, _ = run("pause", protected=True, session="NO_SESSION")
    check(keys == [] and out.startswith("Korumalı oyun açık.") and "aktif medya oturumu yok" in out, out)


def test_now_playing_untouched():
    with patch.object(local, "_get_now_playing", lambda: "NOW"):
        check(local.media_control("now_playing") == "NOW", "reading what plays stays a plain read")


def main():
    for fn in (test_parse, test_volume_key_read_back, test_volume_key_without_effect_is_unverified, test_unreadable_state_says_so,
               test_transport_read_back, test_transport_unchanged_looks_twice, test_protected_game_read_back,
               test_now_playing_untouched):
        fn()
    print(f"MEDYA GERI OKUMA TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
