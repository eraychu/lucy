"""A1 — Anlama çekirdeği + Bekleyen Sorular (ADR-043; docs/PLAN_ANLAYAN_LUCY_2026-11-19.md §2.1, §6A).

İlke: Lucy Eray'ın sözünü bağlamıyla ANLAR; karar kelime eşleşmesiyle ya da evet/hayır etiketiyle verilmez (Eray
madde 11). Bir işin yapılması yalnız KANITLA olur: Eray'ın sözünden tam o işe izin veren kısmın alıntısı, sözde
gerçekten geçmeli; değişiklik/koşul/soru varsa iş yapılmaz, karar Lucy'nin tam beynine döner.
Bu test anlamanın KALİTESİNİ değil (o `tools/understand_eval.py --live` ile gerçek modelde ölçülür), bağlantısını ve
güvenlik tabanını sınar.
"""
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
    def __init__(self, content):
        self.message = _Msg(content)


class _Resp:
    def __init__(self, content):
        self.choices = [_Choice(content)]
        self.usage = None


def _fake_create(payload, calls=None):
    def _create(purpose, **kw):
        if calls is not None:
            calls.append((purpose, kw))
        return _Resp(payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False))
    return _create


def _anlam(**over):
    base = {
        "kime": "lucy", "anlam": "Eray onayın neden gerektiğini soruyor", "beklenti": "Lucy açıklasın",
        "bekleyen_sorular": [{"soru_id": "Q1", "eray_ne_diyor": "neden onay istendiğini soruyor",
                              "izin_alintisi": "", "istenen_degisiklik": "", "sorusu": "Ne için lazım onay?"}],
        "durum_degisikligi": [], "hedefler": [], "ton": "meraklı", "guncel_bilgi_gerekir": "",
        "guven": 0.9, "netlestir": "",
    }
    base.update(over)
    return base


def schema():
    from core.understanding import schema as S

    a = S.parse(json.dumps(_anlam(), ensure_ascii=False))
    check(a is not None and a.kime == "lucy" and "neden" in a.anlam, f"zengin anlam okunur: {a}")
    check(S.parse("```json\n" + json.dumps(_anlam()) + "\n```") is not None, "kod çiti içindeki JSON da okunur")
    check(S.parse(json.dumps(_anlam(kime="herkes"))) is None, "bilinmeyen hitap değeri uydurulmaz")
    check(S.parse(json.dumps({k: v for k, v in _anlam().items() if k != "guven"})) is None, "güven zorunlu")
    check(S.parse(json.dumps({k: v for k, v in _anlam().items() if k != "anlam"})) is None, "anlam zorunlu")
    check(S.parse("evet onaylıyor") is None and S.parse("") is None, "JSON olmayan çıktı geçersiz")
    ch = _anlam(durum_degisikligi=[{"tur": "sessizlik", "ayrinti": "bu video bitene kadar", "kapsam": "konusma",
                                    "siddet": 0.9}])
    a2 = S.parse(json.dumps(ch, ensure_ascii=False))
    check(a2 and a2.durum_degisikligi[0].tur == "sessizlik" and "video" in a2.durum_degisikligi[0].ayrinti,
          "durum değişikliği ayrıntısıyla okunur (kalıp değil)")
    check(S.parse(json.dumps(_anlam(durum_degisikligi=[{"tur": "bilgisayari_bicimlendir"}]))) is None,
          "Lucy'nin yapamayacağı değişiklik türü kabul edilmez")
    check(0.0 <= S.parse(json.dumps(_anlam(guven=7))).guven <= 1.0, "güven 0..1'e sıkışır")


def consent_needs_evidence():
    from core.understanding import schema as S

    def a(q, guven=0.9, kime="lucy"):
        return S.parse(json.dumps(_anlam(kime=kime, guven=guven, bekleyen_sorular=[dict(
            {"soru_id": "Q1", "ilgili": True, "eray_ne_diyor": "", "izin_alintisi": "", "istenen_degisiklik": "",
             "sorusu": ""}, **q)]),
            ensure_ascii=False))

    söz = "Evet, kapat onu."
    ok, why = a({"izin_alintisi": "Evet, kapat onu"}).consent_for("Q1", söz)
    check(ok, f"sözde geçen izin alıntısı = kanıt: {why}")
    ok, why = a({"izin_alintisi": "onaylıyorum"}).consent_for("Q1", "Ne için lazım onay?")
    check(not ok and "geçmiyor" in why, f"sözde OLMAYAN alıntı kanıt değildir (uydurma onay yok): {why}")
    ok, why = a({"izin_alintisi": "Ne için lazım onay", "sorusu": "Ne için lazım onay?"}).consent_for(
        "Q1", "Ne için lazım onay?")
    check(not ok and "soru" in why, f"soru varken iş yapılmaz: {why}")
    ok, why = a({"izin_alintisi": "evet", "istenen_degisiklik": "önce kopyasını al"}).consent_for(
        "Q1", "evet ama önce kopyasını al")
    check(not ok and "değişiklik" in why, f"koşul/değişiklik varken iş yapılmaz, plan Lucy'ye döner: {why}")
    check(not a({"izin_alintisi": "Evet"}, guven=0.5).consent_for("Q1", "Evet")[0], "düşük güvende iş yapılmaz")
    check(not a({"izin_alintisi": "Evet"}, kime="baska").consent_for("Q1", "Evet")[0],
          "başkasına söylenen 'evet' Lucy'nin işine izin değildir")
    check(not a({"izin_alintisi": "Evet"}).consent_for("Q9", "Evet")[0], "başka soruya verilen izin bu soruya geçmez")


def pending_authority():
    from core.mind import pending as P

    P.reset_for_tests()
    q = P.open("onay", "fareyle ekranın üstüne tıklayacağım", details={"tool": "run_powershell"}, ttl_sec=60, now=100.0)
    check(q.id and [x.id for x in P.get_open(now=101.0)] == [q.id], "açık soru tek yerde")
    check(P.resolve(q.id, "yapıldı", now=102.0) and P.get_open(now=103.0) == [], "cevaplanan soru kapanır")
    q2 = P.open("onay", "x", ttl_sec=10, now=200.0)
    check(P.get_open(now=215.0) == [] and P.get(q2.id).status == "zaman_asimi", "süresi dolan soru kendiliğinden kapanır")
    check(not P.resolve(q2.id, "yapıldı", now=216.0), "kapanmış soru sonradan açılmaz")
    P.reset_for_tests()


def engine():
    from core import understanding as U
    from core.mind import pending as P

    P.reset_for_tests()
    q = P.open("onay", "fareyle ekranın üstüne tıklayacağım", details={"tool": "run_powershell"})
    calls = []
    payload = _anlam(bekleyen_sorular=[{"soru_id": q.id, "eray_ne_diyor": "neden onay gerektiğini soruyor",
                                        "izin_alintisi": "", "istenen_degisiklik": "", "sorusu": "Ne için lazım onay?"}])
    with patch("core.llm_gateway.create", side_effect=_fake_create(payload, calls)):
        a = U.understand("Ne için lazım onay?", source="voice", pending=[q])
    check(a is not None and not a.consent_for(q.id, "Ne için lazım onay?")[0], f"soru izin sayılmaz: {a}")
    purpose, kw = calls[0]
    check(purpose == "understand" and "model" not in kw, "geçit amacı 'understand', model kodda yazılmaz (M1)")
    blob = json.dumps(kw.get("messages"), ensure_ascii=False)
    check(q.id in blob and "fareyle" in blob and "Ne için lazım onay?" in blob,
          "bekleyen soru ve söz modele bağlamla gider")
    with patch("core.llm_gateway.create", side_effect=_fake_create("bence evet")):
        check(U.understand("evet", source="voice", pending=[q]) is None, "geçersiz model çıktısı → None (uydurma yok)")
    # y1-final ask_move_serious: yarıda kesilen JSON → tek yeniden deneme (mühendislik sınırı), ikincisi geçerliyse anlam.
    cut = json.dumps(payload, ensure_ascii=False)[:90]
    seq, rc = [cut, json.dumps(payload, ensure_ascii=False)], []

    def _seq(purpose, **kw):
        rc.append(kw)
        r = _Resp(seq[min(len(rc), len(seq)) - 1])
        r.choices[0].finish_reason = "length" if len(rc) == 1 else "stop"
        return r

    with patch("core.llm_gateway.create", side_effect=_seq):
        a2 = U.understand("Ne için lazım onay?", source="voice", pending=[q])
    check(a2 is not None and len(rc) == 2, f"yarım çıktı → bir kez yeniden denenir, ikinci geçerli: {len(rc)}")
    check(U.RETRY_NOTE in rc[1]["messages"][-1]["content"] and rc[0]["messages"][0] == rc[1]["messages"][0],
          "yeniden denemede sistem istemi aynı (önek önbelleği), not kullanıcı mesajında")
    check(U.MAX_TOKENS >= 1200 and "TEK KISA cümle" in U.SYSTEM, "çıktı bütçesi yeterli, anlam kısa cümleye bağlı")
    rc.clear()
    with patch("core.llm_gateway.create", side_effect=lambda purpose, **kw: (rc.append(kw), _Resp(cut))[1]):
        check(U.understand("evet", source="voice", pending=[q]) is None and len(rc) == 1 + U.RETRIES,
              f"iki kez geçersiz → None, yeniden deneme sınırlı: {len(rc)}")
    with patch("core.llm_gateway.create", side_effect=RuntimeError("ağ yok")):
        check(U.understand("evet", source="voice", pending=[q]) is None, "model yok → None → iş kararı yok")
    with patch.object(U, "enabled", return_value=False):
        check(U.understand("evet", source="voice", pending=[q]) is None, "bayrak kapalıyken anlama yok")
    check(U.understand("", source="voice") is None, "boş söz anlaşılmaz")
    vc = []
    with patch("core.llm_gateway.create", side_effect=_fake_create({"izin": True, "neden": "açık izin"}, vc)):
        check(U.verify_consent("evet yap", q) is True, "denetçi açık izni onaylar")
    check(vc[0][1].get("temperature") == 0 and "model" not in vc[0][1], "denetçi tutarlı (temperature 0), model kodda yok")
    with patch("core.llm_gateway.create", side_effect=_fake_create({"izin": "evet"})):
        check(U.verify_consent("evet", q) is False, "denetçide yalnız gerçek true izin sayılır")
    with patch("core.llm_gateway.create", side_effect=RuntimeError("ağ yok")):
        check(U.verify_consent("evet", q) is False, "denetçi yoksa izin yok")
    P.reset_for_tests()


def context_pack():
    from core.understanding import context as C
    from core.mind import pending as P

    P.reset_for_tests()
    q = P.open("onay", "x.txt öğesini KALICI olarak sileceğim", details={"tool": "run_powershell"})
    ctx = C.build(pending=[q], collectors={
        "recent": lambda: [("user", "masaüstündeki x.txt'yi kalıcı sil"), ("assistant", "Onay lazım…")],
        "modes": lambda: {"anlatim_acik": True, "sessizlik_ricasi": 0.0},
        "screen": lambda: "Opera — YouTube",
    })
    text = json.dumps(ctx, ensure_ascii=False)
    check(q.id in text and "KALICI" in text, "bağlamda bekleyen soru")
    check("anlatim_acik" in text and "x.txt" in text and "YouTube" in text and "tarih" in ctx,
          "kipler, konuşma, ekran, tarih")
    check(len(text) < 4000, f"bağlam kısa ({len(text)} karakter)")
    P.reset_for_tests()


def gateway_purpose():
    from core import llm_gateway as G
    from core.model_policy import chain_for

    check("understand" in G.NO_THINKING_PURPOSES and G.PURPOSE_TIMEOUT.get("understand"),
          "anlama: düşünme kapalı, kendi zaman aşımı")
    chain = chain_for("understand")
    check(chain and chain != chain_for("__yok__") and all("8b" not in m for _p, m in chain),
          f"anlama zinciri tanımlı, zayıf 8b modele düşmez: {chain}")


def main():
    schema()
    consent_needs_evidence()
    pending_authority()
    engine()
    context_pack()
    gateway_purpose()
    print(f"ANLAMA TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
