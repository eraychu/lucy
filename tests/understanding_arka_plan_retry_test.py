"""Uzun/çok adımlı bağımsız işte `arka_plan` ailesini atlayan geçerli anlamı en fazla bir kez yeniden değerlendir."""
import json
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


class _Msg:
    def __init__(self, content):
        self.content = content


class _Choice:
    def __init__(self, content, finish_reason=""):
        self.message = _Msg(content)
        self.finish_reason = finish_reason


class _Resp:
    def __init__(self, content, finish_reason=""):
        self.choices = [_Choice(content, finish_reason)]
        self.usage = None


def _seq_create(items, calls):
    """Sırayla yanıt döndür; metin olmayan Exception öğeleri çağrı hatası olarak yükseltilir."""
    def _create(purpose, **kw):
        calls.append((purpose, kw))
        item = items[min(len(calls) - 1, len(items) - 1)]
        if isinstance(item, Exception):
            raise item
        return _Resp(item if isinstance(item, str) else json.dumps(item, ensure_ascii=False))
    return _create


def H(yetenek, eylem="yap", nesne=""):
    return {"eylem": eylem, "nesne": nesne, "yetenek": yetenek, "guncel": False, "kisitlar": []}


def _payload(**over):
    base = {
        "kime": "lucy", "anlam": "uzun çok adımlı bağımsız iş", "guven": 0.95, "derinlik": "derin",
        "cevap_gerekir": True, "bekleyen_sorular": [], "durum_degisikligi": [],
        "hedefler": [H("dosya", "raporları derle", "raporlar"), H("sistem", "betiği çalıştır", "betik")],
        "hizli_eylem": [], "guncel_bilgi_gerekir": "",
    }
    base.update(over)
    return base


def _run(items, **kw):
    from core import understanding as U

    calls = []
    with patch("core.llm_gateway.create", side_effect=_seq_create(items, calls)):
        anlam = U.understand("raporları derle ve yayımla", source="http", pending=[], context={}, **kw)
    return anlam, calls, U


def reconsideration_adds_background_plan():
    first = _payload(anlam="ilk anlam")
    second = _payload(anlam="ikinci anlam",
                      hedefler=[H("dosya", "raporları derle", "raporlar"), H("sistem", "betiği çalıştır", "betik"),
                                H("arka_plan", "raporu yayımla", "rapor")])
    anlam, calls, U = _run([first, second], model="test-model")
    check(len(calls) == 2, f"koşul sağlanınca tek yeniden değerlendirme çağrısı: {len(calls)}")
    check(all(c[0] == "understand" for c in calls), "iki çağrı da understand amacıyla")
    k1, k2 = calls[0][1], calls[1][1]
    check(k1["max_tokens"] == k2["max_tokens"] == U.MAX_TOKENS and k1["temperature"] == k2["temperature"] == 0
          and k1["response_format"] == k2["response_format"] == {"type": "json_object"},
          "yeniden değerlendirme çağrısı aynı çıktı ayarlarıyla yapılmalı")
    check(k1.get("model") == k2.get("model") == "test-model", "açık model ikinci çağrıya da geçmeli")
    m1, m2 = k1["messages"], k2["messages"]
    check(m2[0] == m1[0], "sistem istemi önek önbelleği için aynı kalmalı")
    check(m2[1]["role"] == "user" and m2[1]["content"].startswith(m1[1]["content"]),
          "kullanıcı bağlamı korunup sonuna yönlendirme eklenmeli")
    check(U.ARKA_PLAN_NOTE in m2[1]["content"] and "arka_plan" in U.ARKA_PLAN_NOTE
          and "hedeflerini koru" in U.ARKA_PLAN_NOTE and "Yürütme adımlarını" in U.ARKA_PLAN_NOTE,
          "yönlendirme arka_plan ekleme, alan hedeflerini koruma ve adımları hedef yapmamayı söylemeli")
    check(anlam is not None and anlam.anlam == "ikinci anlam"
          and [h.yetenek for h in anlam.hedefler] == ["dosya", "sistem", "arka_plan"],
          f"arka_plan seçen ikinci yanıt kabul edilmeli: {anlam}")


def second_without_background_plan_returns_first():
    first = _payload(anlam="ilk geçerli anlam")
    second = _payload(anlam="arka_plansız ikinci", hedefler=[H("web", "ara", "konu")])
    anlam, calls, _ = _run([first, second])
    check(len(calls) == 2, "ikinci yanıt arka_plan seçmese de çağrı bir kez yapılır")
    check(anlam is not None and anlam.anlam == "ilk geçerli anlam"
          and [h.yetenek for h in anlam.hedefler] == ["dosya", "sistem"],
          f"arka_plan seçmeyen ikinci yanıt ilk sonucu değiştirmemeli: {anlam}")


def second_failure_returns_first_without_retry():
    first = _payload(anlam="ilk geçerli anlam")
    anlam, calls, _ = _run([first, "bu JSON değil"])
    check(len(calls) == 2 and anlam is not None and anlam.anlam == "ilk geçerli anlam",
          "geçersiz ikinci yanıt ilk geçerli sonuca düşmeli, ek retry yapmamalı")
    anlam, calls, _ = _run([first, ConnectionError("kopukluk")])
    check(len(calls) == 2 and anlam is not None and anlam.anlam == "ilk geçerli anlam",
          "ikinci çağrı provider hatası ilk sonucu düşürmemeli, retry bütçesini tüketmemeli")


def condition_skips_reconsideration():
    cases = [
        ("derin değil", _payload(derinlik="orta")),
        ("tek tool hedefi", _payload(hedefler=[H("dosya", "derle", "rapor")])),
        ("chat sonucu", _payload(hedefler=[])),
        ("manage sonucu", _payload(hedefler=[H("is_yonetimi", "zamanla", "iş"),
                                             H("is_yonetimi", "listele", "işler")])),
        ("zaten arka_plan", _payload(hedefler=[H("dosya", "derle", "rapor"), H("arka_plan", "bitir", "rapor")])),
        ("başkasına söylenmiş", _payload(kime="baska")),
    ]
    for name, payload in cases:
        anlam, calls, _ = _run([payload])
        check(anlam is not None and len(calls) == 1, f"{name}: yeniden değerlendirme yapılmamalı")


def two_tool_goals_or_families_trigger():
    same_family = _payload(hedefler=[H("dosya", "derle", "rapor"), H("dosya", "özetle", "rapor")])
    second = _payload(anlam="arka_planlı",
                      hedefler=[H("dosya", "derle", "rapor"), H("dosya", "özetle", "rapor"),
                                H("arka_plan", "raporu tamamla", "rapor")])
    anlam, calls, _ = _run([same_family, second])
    check(len(calls) == 2 and anlam is not None
          and any(h.yetenek == "arka_plan" for h in anlam.hedefler),
          "iki tool hedefi aynı ailede olsa da yeniden değerlendirme yapılmalı")
    one_goal_current = _payload(hedefler=[H("dosya", "derle", "rapor")], guncel_bilgi_gerekir="en yeni sürüm")
    anlam, calls, _ = _run([one_goal_current, second])
    check(len(calls) == 2, "güncel bilgiyle ikinci tool ailesi (web) oluşursa yeniden değerlendirme yapılmalı")


def existing_invalid_output_retry_preserved():
    first = "yarım kaldı"
    second = _payload(derinlik="orta", hedefler=[H("dosya", "derle", "rapor")])
    anlam, calls, U = _run([first, second])
    check(len(calls) == 2 and anlam is not None and anlam.derinlik == "orta",
          "geçersiz çıktı mevcut tek retry yolunu kullanmalı")
    check(U.RETRY_NOTE in calls[1][1]["messages"][1]["content"], "geçersiz çıktı retry'si RETRY_NOTE taşımalı")


def main():
    reconsideration_adds_background_plan()
    second_without_background_plan_returns_first()
    second_failure_returns_first_without_retry()
    condition_skips_reconsideration()
    two_tool_goals_or_families_trigger()
    existing_invalid_output_retry_preserved()
    print(f"ARKA PLAN RETRY TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
