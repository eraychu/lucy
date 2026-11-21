"""C3 "Duygu" Task 0 — tohumlu duygu benzetim düzeneği (`tools/affect_sim.py`).

Sonraki C3 görevlerinin ölçüsü bu düzenektir; burada yalnız düzeneğin kendisi sınanır:
- aynı tohum → aynı sonuç; farklı tohum → farklı günlük kayma,
- gerçek `data/mood.json` ve `data/rapport.json`a dokunulmaz, eski yollar / bayrak / tohum geri gelir,
- bayrak kapalı: `hakaret` `sulk_turns` yolundan gider, iki Lucy cevabından sonra etiket `sulk` değildir,
- bütün senaryolar iki bayrakla da çalışır.
Ağ yok; sahte saat; birkaç saniye.
"""
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

PASS = 0
KEYS = ("kus_bitti_dk", "kirginlik_bitti_dk", "etiketler", "olaylar")


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def duzenek_deterministik():
    from tools import affect_sim as S

    a = S.run("hakaret", 3, minutes=60, step_sec=30)
    b = S.run("hakaret", 3, minutes=60, step_sec=30)
    c = S.run("hakaret", 4, minutes=60, step_sec=30)
    check(all(k in a for k in KEYS), f"sonuç anahtarları: {sorted(a)}")
    check(a == b, "aynı tohum → birebir aynı sonuç")
    pa, pc = a["parametreler"], c["parametreler"]
    check(pa["gunluk_kayma"] > 0, f"persona günlük kayma açık: {pa['gunluk_kayma']}")
    tau_a = pa["duygu"]["konusma_yorgunlugu_tau_sn"]
    tau_c = pc["duygu"]["konusma_yorgunlugu_tau_sn"]
    check(tau_a != tau_c, f"farklı tohum → kayan değer farklı ({tau_a} / {tau_c})")
    check({k: v for k, v in pa.items() if k != "tohum"} != {k: v for k, v in pc.items() if k != "tohum"},
          "farklı tohum → tohum dışındaki parametreler farklı (tohum adı tek başına yetmez)")
    check(a["parametreler"]["tohum"] == "3" and c["parametreler"]["tohum"] == "4", "tohum params'a ulaşır")
    rows = S.sweep("hakaret", seeds=range(2), minutes=10, step_sec=60)
    check([r["tohum"] for r in rows] == [0, 1], "sweep tohumları sırayla yürütür")


def dosya_izolasyonu():
    from core.mind import rapport, urges
    from soul import mood
    from tools import affect_sim as S

    real = ROOT / "data" / "mood.json"
    real_rapport = ROOT / "data" / "rapport.json"
    before = real.stat().st_mtime_ns if real.exists() else None
    before_r = real_rapport.stat().st_mtime_ns if real_rapport.exists() else None
    path, store = mood.MOOD_PATH, rapport.STORE
    old_flag = os.environ.get(S.FLAG_ENV)
    urges.set_seed_for_tests("dis-tohum")
    try:
        for name in ("hakaret", "hakaret_rica"):
            S.run(name, 1, minutes=20, step_sec=60)
        time.sleep(mood.FLUSH_DELAY_SEC + 0.3)   # gecikmeli yazıcı (Timer) da gerçek dosyaya yazmasın
        after = real.stat().st_mtime_ns if real.exists() else None
        after_r = real_rapport.stat().st_mtime_ns if real_rapport.exists() else None
        check(after == before, f"gerçek mood.json dokunulmadı ({before} → {after})")
        check(after_r == before_r, f"gerçek rapport.json dokunulmadı ({before_r} → {after_r})")
        check(mood.MOOD_PATH == path and rapport.STORE == store, "mood ve rapport yolları geri geldi")
        check(os.environ.get(S.FLAG_ENV) == old_flag, "bayrak ortamı geri geldi")
        check(urges.params()["tohum"] == "dis-tohum", "çağıranın tohumu geri geldi")
    finally:
        urges.set_seed_for_tests(None)


def will_izolasyonu():
    """C3 Task 6: ukde olayı (will) mood'a iner; düzenek irade dosyasını da geçici yola alır (gerçek data/will.json
    değişmez; env ve modül yolu geri gelir)."""
    from core.mind import will
    from tools import affect_sim as S

    real = ROOT / "data" / "will.json"
    before = real.stat().st_mtime_ns if real.exists() else None
    store, env = will.STORE, os.environ.get("JARVIS_WILL_FILE")
    seen = []
    real_apply = S._apply

    def spy(step, mods, now):
        seen.append((str(will.STORE), os.environ.get("JARVIS_WILL_FILE")))
        return real_apply(step, mods, now)

    S._apply = spy
    try:
        S.run("hakaret", 1, minutes=5, step_sec=60)
    finally:
        S._apply = real_apply
    after = real.stat().st_mtime_ns if real.exists() else None
    check(seen and all(Path(a) != real and Path(a) != Path(store) and b == a for a, b in seen),
          f"koşu sırasında will dosyası geçici yolda (modül + env): {seen[:1]}")
    check(after == before, f"gerçek will.json dokunulmadı ({before} → {after})")
    check(will.STORE == store and os.environ.get("JARVIS_WILL_FILE") == env, "will yolu ve env geri geldi")


def bayrak_kapali_tur():
    from tools import affect_sim as S

    r = S.run("hakaret", 0, minutes=30, step_sec=10, flag=False)
    olay = [w for _dk, w in r["olaylar"]]
    check("mood:sulk_tick" in olay and "mood:sulk_end" in olay, f"sulk_turns yolu (tur sayacı): {olay}")
    check(olay.count("lucy:cevap") == 2, f"iki Lucy cevabı: {olay}")
    check(r["etiketler"][0] == (0.0, "sulk"), f"hakaretten hemen sonra küs: {r['etiketler']}")
    check(r["kus_bitti_dk"] == 1.0, f"ikinci cevapla (1. dk) küslük biter: {r['kus_bitti_dk']}")
    check(all(lab != "sulk" for dk, lab in r["etiketler"] if dk >= 1.0), f"sonra sulk yok: {r['etiketler']}")
    check(r["kirginlik_bitti_dk"] is None, "kırgınlık pencereden uzun sürer (None)")


def bayrak_acik_cevap_bitirmez():
    from tools import affect_sim as S

    r = S.run("hakaret", 0, minutes=30, step_sec=10, flag=True)
    olay = [w for _dk, w in r["olaylar"]]
    check("mood:sulk_tick" not in olay, f"bayrak açık: cevap küslük sayacını düşürmez: {olay}")
    # C3 Task 1: küslük artık kırgınlıktan doğup yarım saat mertebesinde çözülür (eski ~3.4 sa taban kalktı); ölçü:
    # iki cevaptan sonra hâlâ küs (tur sayılmaz) ve 50 ek cevap süreyi değiştirmez.
    check(any(lab == "sulk" for dk, lab in r["etiketler"] if dk <= 1.0) and (r["kus_bitti_dk"] is None
                                                                            or r["kus_bitti_dk"] > 1.0),
          f"iki Lucy cevabından sonra küslük sürüyor: {r['etiketler']}")
    cok = S.run("hakaret_cok_cevap", 0, minutes=30, step_sec=10, flag=True)
    check(cok["kus_bitti_dk"] == r["kus_bitti_dk"], f"50 cevap süreyi değiştirmez: {cok['kus_bitti_dk']}")


def senaryolar_calisir():
    from tools import affect_sim as S

    for flag in (True, False):
        for name in S.SCENARIOS:
            r = S.run(name, 2, minutes=15, step_sec=60, flag=flag)
            check(all(k in r for k in KEYS) and r["etiketler"], f"{name} ({flag}) sonuç üretir")
            check(r["son_hakaret_dk"] == (10.0 if name == "tekrar_hakaret" else 0.0), f"{name}: son hakaret anı")
    rica = [w for _dk, w in S.run("hakaret_rica", 0, minutes=10, step_sec=60)["olaylar"]]
    check("rica:kuslik/azalt" in rica, f"rica rapport'a gider: {rica}")
    cok = [w for _dk, w in S.run("hakaret_cok_cevap", 0, minutes=60, step_sec=60)["olaylar"]]
    check(cok.count("lucy:cevap") == 52, f"50 ek Lucy cevabı: {cok.count('lucy:cevap')}")
    try:
        S.run("yok_boyle", 0)
    except ValueError:
        check(True, "bilinmeyen senaryo reddedilir")
    else:
        check(False, "bilinmeyen senaryo reddedilmeli")


def ended_at_kurali():
    from tools import affect_sim as S

    check(S._ended_at([(0, "x"), (1, "x")], lambda v: v == "sulk") == 0.0, "hiç küsmediyse 0.0")
    check(S._ended_at([(0, "sulk"), (1, "sulk")], lambda v: v == "sulk") is None, "sonda küsse None")
    seq = [(0, "sulk"), (1, "a"), (2, "sulk"), (3, "a"), (4, "a")]
    check(S._ended_at(seq, lambda v: v == "sulk") == 3, "son kez bittiği an")


if __name__ == "__main__":
    for fn in (ended_at_kurali, duzenek_deterministik, dosya_izolasyonu, will_izolasyonu, bayrak_kapali_tur,
               bayrak_acik_cevap_bitirmez, senaryolar_calisir):
        fn()
        print(f"OK {fn.__name__}")
    print(f"affect_sim_test: {PASS} kontrol geçti")
