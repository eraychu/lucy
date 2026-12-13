"""Day digest (tools/day_digest.py, Eray 2026-11-29): a factual, model-free read of Lucy's day from her logs/data, plus
the admin endpoints that serve it and store Eray's own verdict on the day. Synthetic fixtures: each section, missing
files, the "Dikkat" triggers, endpoint auth and the rating write."""
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
_RATINGS = Path(tempfile.mkdtemp(prefix="jarvis_day_rating_")) / "day_ratings.jsonl"
os.environ["JARVIS_DAY_RATINGS_FILE"] = str(_RATINGS)

os.environ["JARVIS_API_TOKEN"] = "tok-6m-admin-test-0123456789"   # 6m: state-changing /api/admin|pc routes need the token
from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from tools import day_digest  # noqa: E402

PASS = 0
DAY = "2026-11-20"


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def at(hms: str) -> float:
    return time.mktime(time.strptime(f"{DAY} {hms}", "%Y-%m-%d %H:%M:%S"))


def sysline(hms, lvl, tag, msg):
    return f"[{DAY} {hms}.123] [{lvl}] [{tag}] {msg}"


def jarline(hms, lvl, msg):
    return f"{DAY} {hms} | {lvl:<8} | Thread-1 (x) | {msg}"


def build_fixture(root: Path, own: Path):
    logs, data = root / "logs", root / "data"
    (data / "missions" / "done").mkdir(parents=True)
    logs.mkdir(parents=True)
    S = []
    S.append(sysline("08:00:00", "INFO", "jarvis", "run_jarvis3d başlatıldı | python 3.12"))
    S += [sysline(h, "INFO", "selfstate", "state=idle") for h in ("09:00:00", "10:00:00", "11:30:00")]
    S.append(sysline("11:34:00", "INFO", "lifecycle", "kapanış istendi: admin: yeniden başlat"))
    S.append(sysline("11:35:00", "INFO", "jarvis", "run_jarvis3d başlatıldı | python 3.12"))
    S.append(sysline("12:30:00", "INFO", "selfstate", "state=idle"))
    for i in range(31):   # 15 min of capture errors, 30 s apart
        S.append(sysline(f"09:{i // 2:02d}:{(i % 2) * 30:02d}", "WARNING", "omni",
                         "yakalama hatası: ScreenShotError: BitBlt"))
    S.append(sysline("10:05:00", "WARNING", "llm", "LLM daily budget tripped: $3.01 > $3.00; background fall back"))
    S.append(sysline("10:06:00", "ERROR", "hooks", "görev model çağrısı hata verdi: BadRequestError"))
    S.append("Traceback (most recent call last):")
    S.append(sysline("10:07:00", "WARNING", "anlama", "anlaşılamadı (RateLimitError) | söz: naber"))
    for i, ok in enumerate([False, False, False, False, True, True]):   # vision: 4 of 6 failed
        S.append(sysline(f"10:1{i}:00", "DEBUG", "llm", f"llm gemini#1 gemini-x vision 1.0{i}s ok={ok}"))
    S.append(sysline("10:20:00", "DEBUG", "llm", "llm anthropic#1 claude-sonnet-5-5 kirmizi_cizgi 1.00s ok=True"))
    S.append(sysline("10:21:00", "DEBUG", "llm", "llm anthropic#1 claude-sonnet-5-5 kirmizi_cizgi 3.00s ok=True"))
    S.append(sysline("10:22:00", "WARNING", "kirmizi_cizgi", "yargıç zaman aşımı (8 sn) → çizgi var sayılır"))
    S.append(sysline("09:30:00", "INFO", "stdout", "[LAF ATTI] Yine mi o sekme, Eray, ciddi misin sen."))
    S.append(sysline("10:30:00", "INFO", "stdout", "[LAF ATTI] Yine mi o sekme, Eray, ciddi misin sen."))
    S.append(sysline("10:40:00", "INFO", "stdout", "[GÖREV ] geri_bakis: Arşiv işini rafa kaldırıyorum, her seferinde durduruyorlar."))
    (logs / "system.log").write_text("\n".join(S) + "\n", encoding="utf-8")
    J = [jarline("08:05:00", "INFO", "ERAY (SES) > merhaba"), jarline("08:05:02", "INFO", "LUCY > selam"),
         jarline("08:10:00", "INFO", "ERAY (SES) > not defterini aç"),
         jarline("08:10:09", "INFO", "LUCY > Bunu yapamadım, pencere gelmedi."),
         jarline("08:20:00", "INFO", "ERAY (TELEFON) > nerdesin"),
         jarline("09:30:00", "INFO", "[LAF ATTI] Yine mi o sekme, Eray, ciddi misin sen."),
         jarline("10:30:00", "INFO", "[LAF ATTI] Yine mi o sekme, Eray, ciddi misin sen."),
         jarline("10:50:00", "INFO", "kendiliğinden yorum: Bu video bayağı garipmiş."),
         jarline("10:50:01", "INFO", "[İZLEME] Bu video bayağı garipmiş."),
         jarline("10:55:00", "INFO", "[İÇ SES] canım sıkıldı")]
    (logs / "jarvis.log").write_text("\n".join(J) + "\n", encoding="utf-8")
    looks = [{"t": at("08:10:00"), "cagri": True, "kapi": "yeni", "karar": {"tur": "hic", "neden": "x"}, "usd": 0.01},
             {"t": at("08:11:00"), "cagri": False, "kapi": "ayni_durum", "karar": {"tur": "hic"}},
             {"t": at("09:30:00"), "cagri": True, "kapi": "yeni", "karar": {"tur": "soyle", "soz": "selam", "neden": "x"},
              "sonuc": {"durum": "yapildi", "neden": "söyledin"}, "usd": 0.01},
             {"t": at("09:35:00"), "cagri": True, "kapi": "yeni", "karar": {"tur": "is", "is_eylem": "basla", "sayfa": "a"},
              "sonuc": {"durum": "basladi", "neden": "başladın (M1)"}, "usd": 0.01}]
    (logs / "self_loop.jsonl").write_text("\n".join(json.dumps(e) for e in looks) + "\n", encoding="utf-8")
    ev = [{"t": at("09:36:00"), "kind": "say", "intent": "x", "spoken": True, "reactive": False},
          {"t": at("09:37:00"), "kind": "say", "intent": "y", "spoken": True, "reactive": True},
          {"t": at("09:40:00"), "kind": "degerlendirme", "durum": "tamam"}]
    (logs / f"canlilik_{DAY}.jsonl").write_text("\n".join(json.dumps(e) for e in ev) + "\n", encoding="utf-8")
    met = [{"ts": f"{DAY} 08:05:01", "mesaj": "merhaba", "toplam": 2.0}, {"ts": f"{DAY} 08:10:05", "mesaj": "not defteri", "toplam": 45.0},
           {"ts": f"{DAY} 08:20:03", "mesaj": "nerdesin", "toplam": 4.0}, {"ts": "2026-11-19 08:00:00", "mesaj": "dün", "toplam": 99.0}]
    (logs / "metrics.jsonl").write_text("\n".join(json.dumps(m) for m in met) + "\n", encoding="utf-8")
    usage = {"days": {DAY: {"maliyet": {"toplam_usd": 3.5, "model": {"claude-sonnet-5-5": 3.0, "claude-opus-5-5": 0.5}},
                            "amaç_çağrı": {"vision": 6, "kirmizi_cizgi": 2, "live": 9},
                            "amaç": {"live": 500, "kirmizi_cizgi": 300, "vision": 100, "x": 50},
                            "modeller": {"claude-sonnet-5-5": {"n": 9}, "gemini-x": {"n": 6}},
                            "çağrılar": {"anthropic": {"n": 9, "ok": 9, "fail": 0}, "gemini": {"n": 6, "ok": 2, "fail": 4}},
                            "birimler": {"merak_bakis": 4}}}}
    (data / "usage.json").write_text(json.dumps(usage), encoding="utf-8")
    goal = "müzik ve görsel arşivini düzenlemek — kendi alanında"
    for i, (hms, ph, why) in enumerate([("08:30:00", "vazgeçildi", "Eray durdurdu: «dur»"), ("09:00:00", "başarısız", "ilerlemiyorum"),
                                        ("09:40:00", "vazgeçildi", "Eray durdurdu: «bırak»")]):
        m = {"id": f"M{i + 1}", "goal": goal, "created": at(hms), "updated": at(hms) + 60, "phase": ph, "failure_reason": why,
             "yetki": {"kaynak": "lucy_hedefi"}, "evidence": [{"check": "file_exists", "ok": True, "detail": "a.md 12 bayt"}]}
        (data / "missions" / "done" / f"M{i + 1}.json").write_text(json.dumps(m), encoding="utf-8")
    m = {"id": "M9", "goal": "rüzgar türbinleri hakkında araştır", "created": at("08:40:00"), "updated": at("08:55:00"),
         "phase": "başarısız", "failure_reason": "plan çıkmadı", "yetki": {"kaynak": "eray_istegi"}}
    (data / "missions" / "done" / "M9.json").write_text(json.dumps(m), encoding="utf-8")
    (own / "Lucy Arşivi").mkdir(parents=True)
    f = own / "Lucy Arşivi" / "not.md"
    f.write_text("merhaba", encoding="utf-8")
    os.utime(f, (at("09:50:00"), at("09:50:00")))


def test_sections():
    with tempfile.TemporaryDirectory() as td:
        root, own = Path(td) / "r", Path(td) / "own"
        build_fixture(root, own)
        d = day_digest.build_digest(DAY, root=root, now=at("23:00:00"), own_root=own)
    a, s, k, i, m = d["ayakta"], d["seninle"], d["kendi"], d["isler"], d["maliyet"]
    check(d["tarih"] == DAY and a["veri"], "pencere ve ayakta verisi")
    check(a["baslatma"] == 2 and a["yeniden_baslatma"] == 1, "iki başlatma, bir yeniden başlama")
    check(a["kapanis_nedenleri"] and "yeniden başlat" in a["kapanis_nedenleri"][0]["neden"], "kapanış nedeni")
    check(a["hata_sayisi"] == 1 and a["traceback"] == 1, "ERROR ve traceback sayısı")
    check(a["kor_donemler"] and a["kor_donemler"][0]["sn"] >= 840 and a["kor_en_uzun_sn"] >= 840, "kör dönem (yakalama hatası)")
    check(a["anlasilamayan_soz"] == 1, "anlaşılamayan söz")
    check(a["butce_asimi"] == ["10:05"] and a["yedek_model_cagri"] == 6, "bütçe aşımı ve yedek model")
    check(s["tur_toplam"] == 3 and s["tur_ses"] == 2 and s["tur_telefon"] == 1, "tur sayıları ses/telefon")
    check(s["hatali_tur"] == 1 and s["sure_medyan_sn"] == 4.0 and s["sure_en_kotu"]["sn"] == 45.0, "yapamadım, medyan, en kötü")
    check(s["islenen_tur"] == 3, "başka günün turu sayılmaz")
    check(s["kendiliginden_sayi"] == 3, "iki günlükte geçen aynı satır bir sayılır: 2 laf atma + 1 yorum")
    check(s["tekrar_cumleler"] and s["tekrar_cumleler"][0]["adet"] == 2, "aynı cümle iki kez")
    check(s["ic_ses_sayi"] == 1 and s["say_olay"] == {"toplam": 2, "kendiliginden": 1, "konusuldu": 2}, "iç ses ve say olayları")
    check(k["karar_toplam"] == 3 and "konuşma" in k["kararlar"] and k["kararlar"]["kendi işi"]["basladi"] == 1
          and k["soyledikleri"][0]["soz"] == "selam", "karar sayıları (her life loop's journal)")
    check(k["hedef_baslayan"] == 3 and k["hedef_biten"] == 0 and k["hedef_vazgecilen"] == 3, "kendi hedefleri")
    check(k["hedefler"][0]["kanit"] == ["a.md 12 bayt"], "hedef kanıtı")
    check(k["dosya_sayi"] == 1 and k["dosyalar"][0]["boyut"] == 7, "kendi alanında dosya")
    check(len(k["geri_bakis"]) == 1 and "rafa" in k["geri_bakis"][0]["metin"], "geri bakış")
    check(k["yasam_motoru_bosluk"] and k["yasam_motoru_bosluk"][0]["dk"] >= 60, "yaşam döngüsü bakmadığı aralık")
    check(len(i) == 1 and i[0]["durum"] == "başarısız" and i[0]["neden"] == "plan çıkmadı", "Eray işi ve nedeni")
    check(m["usd"] == 3.5 and m["token_top3"][0]["amac"] == "live" and len(m["token_top3"]) == 3, "maliyet ve token ilk 3")
    check(m["yargic"] == {"cagri": 2, "medyan_sn": 2.0, "zaman_asimi": 1}, "yargıç sayısı, medyanı, zaman aşımı")
    check(m["vision_cagri"] == 6 and m["amac_istatistik"]["vision"]["hata"] == 4, "vision çağrıları ve hata")
    text = " | ".join(x["metin"] for x in d["dikkat"])
    for needle in ("Aynı hedef 3 kez", "durdurdu", "hiçbiri tamamlanmadı", "Aynı cümle 2 kez", "dakika göremedi", "«vision»",
                   "öğleden önce", "45.0 sn", "Yaşam döngüsü"):
        check(needle in text, f"Dikkat: {needle}")
    txt = day_digest.render_text(d)
    check("LUCY'NİN GÜNÜ" in txt and "KENDİ BAŞINA" in txt and "MALİYET" in txt, "metin çıktısı bölümleri")
    json.dumps(d)


def test_missing_files():
    with tempfile.TemporaryDirectory() as td:
        d = day_digest.build_digest(DAY, root=Path(td) / "yok", now=at("23:00:00"), own_root=Path(td) / "yok2")
        txt = day_digest.render_text(d)
    check(not d["ayakta"]["veri"] and not d["maliyet"]["veri"] and d["isler"] == [], "dosyalar yokken boş bölümler")
    check(d["seninle"]["tur_toplam"] == 0 and d["kendi"]["hedefler"] == [], "dosyasız tur ve hedef sıfır")
    check("kayıt yok" in txt, "metin çıktısı kayıt yok der")
    d24 = day_digest.build_digest("24h", root=Path(td) / "yok", now=at("23:00:00"))
    check(d24["tarih"] == "son 24 saat", "24 saatlik pencere")


def test_zero_unprompted_flag():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "logs").mkdir()
        (root / "logs" / "system.log").write_text(
            sysline("08:00:00", "INFO", "jarvis", "run_jarvis3d başlatıldı") + "\n" + sysline("11:00:00", "INFO", "x", "y") + "\n",
            encoding="utf-8")
        d = day_digest.build_digest(DAY, root=root, now=at("23:00:00"), own_root=root / "o")
    check(any("Hiç kendiliğinden söz" in x["metin"] for x in d["dikkat"]), "üç saat ayakta, sıfır kendiliğinden söz uyarısı")


def test_endpoints():
    fake = {"tarih": DAY, "pencere": {}, "ayakta": {}, "seninle": {}, "kendi": {}, "isler": [], "maliyet": {}, "dikkat": []}
    c = TestClient(server.app, headers={"x-jarvis-token": os.environ["JARVIS_API_TOKEN"]})
    server._DIGEST_CACHE.clear()
    with patch.object(day_digest, "build_digest", return_value=fake) as bd:
        r = c.get(f"/api/admin/digest?date={DAY}")
        check(r.status_code == 200 and r.json()["tarih"] == DAY and r.json()["degerlendirme"] is None, "özet okunur, henüz puan yok")
        c.get(f"/api/admin/digest?date={DAY}")
        check(bd.call_count == 1, "bir dakika önbellek")
    check(c.get("/api/admin/digest?date=bozuk").status_code == 400, "bozuk tarih reddi")
    check(c.get("/api/admin/digest?date=2026-13-45").status_code == 400, "olmayan tarih reddi")
    check(c.post("/api/admin/digest/rating", json={"date": DAY, "deger": "harika"}).status_code == 400, "bozuk değer reddi")
    check(c.post("/api/admin/digest/rating", json={"deger": "iyi"}).status_code == 400, "tarihsiz puan reddi")
    check(not _RATINGS.exists(), "reddedilen puan yazılmaz")
    r = c.post("/api/admin/digest/rating", json={"date": DAY, "deger": "bos", "not": "kendi başına bir şey yapmadı"}).json()
    check(r["ok"], "puan kaydı")
    c.post("/api/admin/digest/rating", json={"date": DAY, "deger": "iyi", "not": ""})
    rows = [json.loads(x) for x in _RATINGS.read_text(encoding="utf-8").splitlines()]
    check([x["deger"] for x in rows] == ["bos", "iyi"] and rows[0]["not"].startswith("kendi") and rows[0]["date"] == DAY,
          "puanlar dosyaya eklenir (üstüne yazılmaz)")
    with patch.object(day_digest, "build_digest", return_value=fake):
        server._DIGEST_CACHE.clear()
        got = c.get(f"/api/admin/digest?date={DAY}").json()["degerlendirme"]
    check(got["deger"] == "iyi", "son puan özetle birlikte döner")
    remote = TestClient(server.app, client=("100.115.225.34", 5555))
    check(remote.get("/api/admin/digest").status_code in (401, 403), "uzak istemci tokensiz özet alamaz")
    check(remote.post("/api/admin/digest/rating", json={"date": DAY, "deger": "iyi"}).status_code in (401, 403),
          "uzak istemci tokensiz puan yazamaz")
    check(len(_RATINGS.read_text(encoding="utf-8").splitlines()) == 2, "reddedilen uzak istek puan yazmadı")


def main():
    test_sections()
    test_missing_files()
    test_zero_unprompted_flag()
    test_endpoints()
    print(f"GUN OZETI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
