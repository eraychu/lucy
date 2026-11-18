"""Canlı test düzeltmesi A: dokunma/oturma tepkileri (2026-11-18).

B.3 refaktöründe `interaction_react.set_brain` bağlantısı düşmüştü → sesli modda dokunmaya hiç sesli
tepki yoktu. Bu test gerçek bağlama yolunu (`dialog_loop._bind_interaction_reactor`) kullanır ve
olay veriyolundan geçen bir okşamanın gerçekten konuşmaya (`deliver`) ulaştığını doğrular.
"""
import os
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


class FakeBrain:
    def __init__(self):
        self.calls = []

    def inner_voice(self, kind, region, intensity, avoid=""):
        self.calls.append(kind)
        return {"headpat": "Hıh... devam etsene biraz.", "sit": "Buradan manzara güzelmiş."}.get(kind, "Ay!")


class FakeSpeaker:
    def is_speaking(self):
        return False


class FakeListener:
    def is_user_speaking(self):
        return False


def test_touch_reaches_voice():
    from mind import dialog_loop
    from core import bus, interaction_react

    brain = FakeBrain()
    on_interaction = dialog_loop._bind_interaction_reactor(FakeSpeaker(), FakeListener(), brain)
    check(callable(on_interaction), "bağlayıcı geri çağırma döndürmeli")
    check(interaction_react._brain is brain, "iç ses üreticisine beyin bağlanmalı (B.3 regresyonu)")

    got, done = [], threading.Event()

    def deliver(text):
        got.append(text)
        done.set()
        return True

    bus.publish(bus.PHYSICAL_CONTACT, kind="headpat", region="head", intensity=0.8, deliver=deliver)
    check(done.wait(5.0), "okşama sesli tepkiye ulaşmalı")
    check(got == ["Hıh... devam etsene biraz."] and brain.calls == ["headpat"], f"{got} {brain.calls}")


def test_event_names_and_sit_emit():
    from core.nervous_system.consciousness import ConsciousnessSnapshot

    snap = ConsciousnessSnapshot(pose="ledge_sitting", emotion_label="neutral")
    for kind, phrase in (("shake", "sarstı"), ("harsh_shake", "sertçe"), ("sit", "kenarına oturdun")):
        _s, user = snap.inner_voice_context(kind)
        check(phrase in user, f"{kind} olayı Türkçe anlatılmalı: {user[:60]}")
    led = (ROOT / "body" / "ledge.py").read_text(encoding="utf-8")
    check('emit_interaction_threadsafe("sit", "ledge", 0.5, "pet")' in led, "oturma olayı yayınlanmalı")


def main():
    test_touch_reaches_voice()
    test_event_names_and_sit_emit()
    print(f"FIX A TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
