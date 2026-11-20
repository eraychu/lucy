"""C1 (ADR-044) — Ricalar ve izlenimler: huy ayarı yok, değişen şey ilişkidir.

Eray bir şey istediğinde ("bu video boyunca sus", "daha çok yorum yap", "bana bu kadar küsme") Lucy bunu kabul ettiği
bir rica olarak tutar; ne zamana kadar geçerli olduğunu sözden anlar (anlama katmanı), durum bitince rica da biter
(video değişince, gün dönünce, Eray vazgeçince). Sayısal kişilik yok; sönme sabiti (45 dk / 5 dk) yok.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
TMP = Path(tempfile.mkdtemp(prefix="rapport_"))

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


VIDEO_A = {"tur": "izliyor", "medya": "Elraenn GTA VI BÖLÜM 2"}
VIDEO_B = {"tur": "izliyor", "medya": "Komik kedi derlemesi"}
CODING = {"tur": "odaklı_iş", "medya": ""}
CHAT = {"tur": "lucy_ile", "medya": ""}


def requests_and_scope():
    from core.mind import rapport as R

    R.reset_for_tests(str(TMP / "r1.json"))
    r = R.accept("konusma", "azalt", "Eray bu video boyunca sessiz kalmamı istedi", siddet=0.9,
                 gecerlilik="bu_etkinlik", current=VIDEO_A, now=1000.0)
    check(r.durum == "gecerli" and R.tilt("konusma", current=VIDEO_A, now=1001.0) < -0.5, "rica tutuluyor")
    check(R.tilt("yorum", current=VIDEO_A, now=1001.0) < -0.5, "'sus' konuşmanın hepsini kapsar (yorum dahil)")
    check(R.tilt("konusma", current=CHAT, now=1002.0) < -0.5, "Eray'la konuşurken rica sürer (yeni etkinlik değil)")
    check(R.tilt("konusma", current={"tur": "boşta", "medya": ""}, now=1003.0) < -0.5,
          "Eray uzaklaşınca rica bitmez (video aynı)")
    check(R.tilt("konusma", current=VIDEO_B, now=1004.0) == 0.0, "başka videoya geçince 'bu video boyunca' biter")
    check(R.active(current=VIDEO_B, now=1005.0) == [], "biten rica etkin listede yok")
    ended = R.all_requests()[-1]
    check(ended.durum == "bitti" and ended.bitis, f"neden bittiği kayıtlı: {ended.bitis}")

    R.accept("yorum", "artir", "Eray daha çok yorum yapmamı istedi", siddet=0.7, gecerlilik="bugun",
             current=VIDEO_A, now=2000.0)
    check(R.tilt("yorum", current=CODING, now=2001.0) > 0.5, "'bugün' geçerli rica etkinlik değişince sürer")
    check(R.tilt("yorum", current=CODING, now=2000.0 + 86400 * 1.2) == 0.0, "gün dönünce biter")

    R.accept("yorum", "artir", "daha çok yorum", siddet=0.7, gecerlilik="kalici", current=VIDEO_A, now=3000.0)
    R.accept("yorum", "azalt", "biraz daha az yorum", siddet=0.5, gecerlilik="kalici", current=VIDEO_A, now=3001.0)
    check(R.tilt("yorum", current=VIDEO_B, now=3002.0) < 0, "aynı davranışa yeni rica eskisinin yerine geçer")
    check(len([x for x in R.active(current=VIDEO_B, now=3002.0) if x.davranis == "yorum"]) == 1, "tek geçerli rica")

    R.accept("konusma", "azalt", "sus", siddet=0.9, gecerlilik="belirsiz", current=VIDEO_A, now=4000.0)
    R.accept("yorum", "artir", "ama yorum yapabilirsin", siddet=0.6, gecerlilik="belirsiz", current=VIDEO_A, now=4001.0)
    check(R.tilt("yorum", current=VIDEO_A, now=4002.0) > 0 and R.tilt("seslenme", current=VIDEO_A, now=4002.0) < 0,
          "daha özel ve daha yeni rica geçerli (sus ama yorum serbest)")
    R.release(neden="Eray konuşabilirsin dedi", now=4003.0)
    check(R.tilt("seslenme", current=VIDEO_A, now=4004.0) == 0.0, "konuşabilirsin → kısma ricaları biter")

    R.accept("kuslik", "azalt", "Eray bu kadar küsmememi istedi", siddet=0.7, gecerlilik="kalici", current=CHAT,
             now=5000.0)
    R.reset(neden="Eray eski haline dön dedi", now=5001.0)
    check(R.active(current=CHAT, now=5002.0) == [], "eski haline dön → ricalar biter")


def impressions_and_prompt():
    from core.mind import rapport as R

    R.reset_for_tests(str(TMP / "r2.json"))
    i = R.note_impression("oyun oynarken laf atınca sinirleniyor", davranis="seslenme", yon="azalt", siddet=0.6,
                          baglam="oyun", kanit="2026-11-20: oyundayken laf attım, 'sus ya' dedi", now=100.0)
    check(i.durum == "gecerli", "izlenim kanıtla yazılır")
    check(R.tilt("seslenme", current={"tur": "oyun", "medya": ""}, now=101.0) < 0, "izlenim kendi bağlamında etkiler")
    check(R.tilt("seslenme", current=CODING, now=101.0) == 0.0, "başka bağlamda etkilemez")
    R.weaken(i.id, kanit="bugün oyunda laf attım, güldü", now=200.0)
    check(R.impressions()[0].karsi_kanit, "çelişen kanıt kaydedilir (sayaç değil)")
    R.accept("konusma", "azalt", "Eray bu video boyunca sessiz kalmamı istedi", siddet=0.9,
             gecerlilik="bu_etkinlik", current=VIDEO_A, now=300.0)
    line = R.prompt_line(current=VIDEO_A, now=301.0)
    check("Eray bu video boyunca sessiz kalmamı istedi" in line and "oyun oynarken laf atınca" in line,
          f"bilinçte düz cümleler: {line}")
    check(not any(ch.isdigit() for ch in line.split("kanıt")[0]), f"bilinç satırında sayı/yüzde yok: {line}")

    R2 = json.loads((TMP / "r2.json").read_text(encoding="utf-8"))
    check(R2.get("ricalar") and R2.get("izlenimler"), "kalıcı (data/rapport.json)")
    R.reset_for_tests(str(TMP / "r2.json"), keep_file=True)
    check(R.active(current=VIDEO_A, now=302.0) and R.impressions(), "yeniden açılışta hatırlanır")


def initiative_bridge():
    from core.mind import initiative as I, rapport as R
    from unittest.mock import patch

    R.reset_for_tests(str(TMP / "r3.json"))
    I.reset_for_tests()
    src = (ROOT / "core" / "mind" / "initiative.py").read_text(encoding="utf-8")
    check("RESTRAINT_TAU" not in src and "math.exp(-max(0.0, now - float(r.get" not in src,
          "ricanın sabit sönme süreleri (45 dk / 5 dk) kalktı")
    with patch.object(R, "situation", return_value=VIDEO_A):
        I.restrain(0.9, "Eray sessiz kalmamı istedi")
        check(I.restraint_level() >= 0.85, "eski arayüz ricaya iner (tek otorite: rapport)")
        I.release("konuşabilirsin")
        check(I.restraint_level() == 0.0, "konuşabilirsin → rica biter")
    from core import state_manager as sm
    sm.reset()
    import time as _t
    sm.set_restraint({"level": 0.7, "activity": "*", "at": _t.time() - 60, "reason": "eski sessiz mod kaydı"})
    R.reset_for_tests(str(TMP / "r4.json"))
    I.reset_for_tests(load=True)
    with patch.object(R, "situation", return_value=VIDEO_A):
        check(I.restraint_level() > 0.5 and not (sm.get().get("restraint") or {}).get("level"),
              "eski durum kaydındaki kısıtlama bir kez ricaya taşınır, kopya kalmaz")
    sm.set_restraint({"level": 0.9, "activity": "boşta", "at": _t.time() - 86400, "reason": "Eray: sessiz ol"})
    R.reset_for_tests(str(TMP / "r6.json"))
    I.reset_for_tests(load=True)
    with patch.object(R, "situation", return_value=VIDEO_A):
        check(I.restraint_level() == 0.0 and not (sm.get().get("restraint") or {}).get("level"),
              "dünden kalmış (çoktan çözülmüş) eski kısıtlama yeniden canlanmaz")


def self_control_and_schema():
    from core.understanding import schema as S
    from core.mind import rapport as R
    from soul import self_control as sc
    from unittest.mock import patch

    check(S.SCHEMA_VERSION >= 5 and "rica" in S.DURUM_TURLERI, "şema: rica türü")
    base = {"kime": "lucy", "anlam": "x", "guven": 0.9}
    ok = S.parse(json.dumps(dict(base, durum_degisikligi=[{"tur": "rica", "davranis": "yorum", "yon": "artir",
                                                            "gecerlilik": "bu_etkinlik", "siddet": 0.7,
                                                            "ayrinti": "daha çok yorum yap"}])))
    ch = ok.durum_degisikligi[0]
    check(ch.davranis == "yorum" and ch.yon == "artir" and ch.gecerlilik == "bu_etkinlik", f"rica okunur: {ch}")
    check(S.parse(json.dumps(dict(base, durum_degisikligi=[{"tur": "rica", "davranis": "uçmak", "yon": "artir"}])))
          is None, "katalogda olmayan davranış uydurulmaz")
    check(S.parse(json.dumps(dict(base, durum_degisikligi=[{"tur": "rica", "davranis": "yorum"}]))) is None,
          "ricanın yönü zorunlu")

    R.reset_for_tests(str(TMP / "r5.json"))
    with patch.object(R, "situation", return_value=VIDEO_A):
        sc.apply_change(ch, "daha çok yorum yap")
        check(R.tilt("yorum") > 0, "rica değişikliği uygulanır")
        sus = S.parse(json.dumps(dict(base, durum_degisikligi=[{"tur": "sessizlik", "kapsam": "hepsi",
                                                                 "siddet": 0.9, "gecerlilik": "bu_etkinlik"}])))
        sc.apply_change(sus.durum_degisikligi[0], "bu video boyunca sus")
        check(R.tilt("konusma") < -0.5, "sessizlik de bir ricadır (tek otorite)")
        back = S.parse(json.dumps(dict(base, durum_degisikligi=[{"tur": "rica", "davranis": "genel",
                                                                  "yon": "eski_haline"}])))
        sc.apply_change(back.durum_degisikligi[0], "eskisi gibi ol")
        check(R.active() == [], "eski haline dön → ricalar biter")

    cons = (ROOT / "core" / "nervous_system" / "consciousness.py").read_text(encoding="utf-8")
    check("rapport.prompt_line()" in cons, "ricalar ve izlenimler bilinç bloğunda")


def main():
    requests_and_scope()
    impressions_and_prompt()
    initiative_bridge()
    self_control_and_schema()
    print(f"RICA VE IZLENIM TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
