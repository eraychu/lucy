"""D2 (canlı test 3) — komut sohbete düşmesin; yönlendirici sağlığı.

Kök neden: fast_lane "siler misin"i doğru "command" sayıyordu ama plan_turn yine LLM yönlendiriciye soruyordu;
Groq 15 Kasım'dan beri HER çağrıda başarısızdı (hata yutuluyordu), Gemini süreye sığmıyordu → fallback_route
"siler misin"i tanımadı → sohbet şeridi, araç yok, "sildim" uydurması.
"""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def main():
    from core import router as RT
    from core.turn import plan_turn

    called = []

    def broken_router(msg, hist):
        called.append(msg)
        raise AssertionError("komutta LLM yönlendirici çağrılmamalı")

    for text in ("Lucy, masaüstündeki vücutgeliştirme.txt dosyasını siler misin?",
                 "Operayı kapatır mısın", "müziği açar mısın"):
        p = plan_turn(text, route_fn=broken_router)
        check(p.lane == "tool" and p.needs_tools and not p.used_router, f"{text!r}: araç şeridi ({p.lane})")
    check(called == [], "komutta yönlendirici beklenmedi")
    p = plan_turn("selam nasılsın", route_fn=broken_router)
    check(p.is_chat, "sohbet yine sohbet")

    check(RT.fallback_route("masaüstündeki dosyayı siler misin")["needs_tools"], "yedek rota kibar komutu tanır")
    check(RT.fallback_route("şu api.txt'yi bir kontrol et")["needs_tools"], "dosya uzantısı → araç")
    check(not RT.fallback_route("bugün çok yoruldum")["needs_tools"], "sohbet yedekte de sohbet")

    RT._BREAKER.clear()

    class _Boom:
        class chat:  # noqa: N801
            class completions:  # noqa: N801
                @staticmethod
                def create(**kw):
                    raise RuntimeError("model_not_found")

    with patch.object(RT, "_get_groq_client", lambda: _Boom()):
        for _ in range(RT.BREAKER_FAILS):
            check(RT._classify_with_groq("x") is None, "hata → None")
        check(RT._provider_open("groq"), "3 hata sonrası devre açık (sağlayıcı atlanır)")
    RT._BREAKER.clear()
    print(f"KOMUT SERIDI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
