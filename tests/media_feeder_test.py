"""Faz D — video izleme kanıtı (core/activity/feeders/media, ADR-017).

Canlı test 2026-11-18: Omni-Watch açıkken `watching` hiç başlamıyordu; Lucy YouTube açıkken "ne yapıyorsun?"
sorusuna "sana bakıyorum" dedi.
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="media_feeder_"))
os.environ["JARVIS_ACTIVITY_FILE"] = str(TMP / "activity.json")
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP))

from core import activity  # noqa: E402
from core.activity.feeders import media  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def main():
    activity.reset_for_tests(str(TMP / "activity.json"))
    media.reset_for_tests()
    yt = "Komik kedi videosu - YouTube - Opera"
    check(media.observe(0.05, "Belgeler - Not Defteri", now=99.0) == "", "medya penceresi yokken başlamaz")
    media.reset_for_tests()
    check(media.observe(0.0, yt, now=100.0) == "", "ses yokken izleme başlamaz")
    check(media.observe(0.05, yt, now=102.0) == "started", "ses + YouTube → izleme başlar")
    check(activity.is_active(media.KEY), "kayıt açık")
    line = activity.prompt_line(activity.snapshot())
    check("izliyorum" in line, f"bilinç satırı: {line}")
    check(media.observe(0.05, "Lucy", now=103.0) == "touched", "Lucy'nin penceresi öne gelince izleme sürer")
    check(not media.is_playing(now=102.0 + media.AUDIO_EVIDENCE_SEC + 1), "ses susunca kanıt düşer")
    check("YouTube" in media._label(yt) and "Bir video" in media._label("VLC media player"), "etiket kanıta göre")
    from core.mind import initiative as I

    check(I.classify(yt, 0.0, 0.05, False, since_chat=10.0) == "izliyor", "sohbet sürerken de video görünür")
    check(I.classify("Belgeler - Not Defteri", 0.0, 0.0, False, since_chat=10.0) == "lucy_ile", "yoksa sohbet")
    src = (ROOT / "perception" / "omni_watch.py").read_text(encoding="utf-8")
    check("_feed_media(title)" in src, "Omni döngüsü besleyiciyi çağırır")
    print(f"MEDYA BESLEYICI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
