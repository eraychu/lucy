"""`hatirla`: she recalls a past day / period from her own records, truthfully (memory/recall.py, tools/memory_hands,
core/arac/bellek.py).

Seeded 3-day history on a TEMP data root (temp DB, temp diary / journal / missions): day digest, period digest, topic
filter, an empty day says "kayıt yok" (never "nothing happened"), marked rows (`[kime olduğu belirsiz: …]`) are labelled
and never Eray's request, approximate dates are labelled, size bound, unreadable store is named, secrets scrubbed, the
tool is registered (effect class okuma, brain channel), session summaries keep the marker.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config.settings  # noqa: E402,F401 — loads .env with override=True; the test env is written AFTER this

_TMP = Path(tempfile.mkdtemp(prefix="jarvis_test_recall_"))
os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or str(_TMP / "logs")
os.environ["JARVIS_TOOL_EFFECTS_FILE"] = str(_TMP / "tool_effects.json")
os.environ["JARVIS_DB_PATH"] = str(_TMP / "jarvis.db")
os.environ["JARVIS_MISSIONS_DIR"] = str(_TMP / "missions")
os.environ["JARVIS_LUCY_ALAN_DIR"] = str(_TMP / "lucy_alan")

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" {detail}" if detail and not cond else "")
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def _at(day: str, hm: str) -> float:
    return time.mktime(time.strptime(f"{day} {hm}", "%Y-%m-%d %H:%M"))


def _utc(t: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(t))


D1, D2, D3 = "2026-12-08", "2026-12-09", "2026-12-10"   # D2 has no record at all
NOW = _at("2026-12-11", "12:00")
SECRET = "sk-ant-api03-" + "A1b2C3d4" * 6
JOURNAL = _TMP / "self_loop.jsonl"
DIARY = _TMP / "lucy_alan" / "Lucy Günlüğü"
SEEDED: dict = {}


def seed() -> None:
    from core.understanding import overheard
    from memory import database, hatiralar, sessions
    from memory.knowledge import connect

    database.initialize()
    sessions.initialize_sessions()
    rows = []
    # D1: three conversations (gaps > 30 min), 12 words in all
    for hm, role, text in [("09:00", "user", "Merhaba Lucy, bugün Unity sahnesini kurmaya başlayalım"),
                           ("09:01", "assistant", "Tamam, önce sahne dosyasını açıyorum"),
                           ("09:05", "user", "Işık ayarları için bir referans bul"),
                           ("09:06", "assistant", "İki referans buldum"),
                           ("14:00", "user", "Akşam yemeği için tarif düşünüyorum"),
                           ("14:02", "assistant", "Mercimek çorbası olabilir"),
                           ("14:03", "user", "Tarifte limon kullanalım"),
                           ("14:04", "assistant", "Limon fikri güzel"),
                           ("21:30", "user", "Gece Unity derlemesini bitirelim"),
                           ("21:31", "assistant", "Derleme tamamlandı"),
                           ("21:40", "user", f"parolam {SECRET} not et"),
                           ("21:41", "assistant", "Gizli bilgiyi yazmadım")]:
        rows.append((role, text, _at(D1, hm)))
    # D3: a normal exchange and a marked row (unclear addressee)
    rows += [("user", "Bugün Spotify listemi güncelle", _at(D3, "10:00")),
             ("assistant", "Listeyi güncelledim", _at(D3, "10:01")),
             ("user", overheard.unsure_row("şu dosyayı sil"), _at(D3, "10:05")),
             ("assistant", "Emin olamadım, dosyayı silmedim", _at(D3, "10:06"))]
    with connect() as db:
        for role, text, t in rows:
            db.execute("INSERT INTO messages (role, content, created_at) VALUES (?, ?, ?)", (role, text, _utc(t)))
        ids = {r["created_at"]: r["id"] for r in db.execute("SELECT id, created_at FROM messages")}
        first, last = ids[_utc(_at(D1, "09:00"))], ids[_utc(_at(D1, "21:41"))]
        # a summary whose messages still exist: its day comes from them (written two days later)
        db.execute("INSERT INTO session_summaries (from_msg_id, to_msg_id, summary, created_at) VALUES (?,?,?,?)",
                   (first, last, "- Unity sahnesi kuruldu\n- Mercimek çorbası tarifi konuşuldu", _utc(_at(D3, "08:00"))))
        # a summary whose messages are gone: only its write date is known
        db.execute("INSERT INTO session_summaries (from_msg_id, to_msg_id, summary, created_at) VALUES (?,?,?,?)",
                   (9001, 9005, "- Eski bir konuşmada Blender dışa aktarma konuşuldu", _utc(_at(D3, "09:00"))))
    SEEDED["ids"] = (first, last)
    hatiralar.add("Eray ile Unity sahnesinde ilk ışığı birlikte kurduk", ["ışık"], {"mutlu": 0.5}, 0.6, "test",
                  "ev1:konusma", now=_at(D1, "22:00"))
    DIARY.mkdir(parents=True, exist_ok=True)
    (DIARY / f"Lucy Günlüğü {D1}.md").write_text(
        "## 22:10\n\nBugün Eray ile Unity sahnesine başladık, ışık işi hoşuma gitti.\n\n"
        "## 23:05\n\nGece geç oldu, çorba tarifi aklımda kaldı.\n", encoding="utf-8")
    (_TMP / "missions" / "done").mkdir(parents=True, exist_ok=True)
    (_TMP / "missions" / "done" / "M7.json").write_text(json.dumps(
        {"id": "M7", "created": _at(D3, "11:00"), "updated": _at(D3, "11:20"), "phase": "tamamlandı",
         "goal": "Spotify çalma listesini düzenle", "yetki": {"kaynak": "eray_istegi"}}), encoding="utf-8")
    (_TMP / "missions" / "M8.json").write_text(json.dumps(
        {"id": "M8", "created": _at(D3, "15:00"), "updated": _at(D3, "15:10"), "phase": "vazgeçildi",
         "goal": "Kendi notlarımı gözden geçir", "yetki": {"kaynak": "lucy_hedefi"}}), encoding="utf-8")
    (_TMP / "missions" / "M7.v1.bak.json").write_text("{not json", encoding="utf-8")
    with open(JOURNAL, "w", encoding="utf-8") as fh:
        for t, karar, sonuc in [(_at(D3, "13:00"), {"tur": "soyle", "soz": "Eray'a Unity için bir fikrim var"}, {"durum": "yapildi"}),
                                (_at(D3, "13:30"), {"tur": "hic"}, {}),
                                (_at(D1, "16:00"), {"tur": "jest", "neden": "canım sıkıldı"}, {"durum": "yapildi"})]:
            fh.write(json.dumps({"t": t, "cagri": True, "karar": karar, "sonuc": sonuc}, ensure_ascii=False) + "\n")


def _P():
    from memory import recall

    return recall.Paths(diary_dir=DIARY, journals=(JOURNAL,), missions_dir=_TMP / "missions")


def run(*a, **k) -> str:
    from memory import recall

    return recall.recall_period(*a, now=NOW, paths=_P(), **k)


def test_day_digest() -> None:
    out = run(D1)
    check("başlık tarih + kaynaklar", out.startswith("[GEÇMİŞ KAYITLARI] 2026-12-08") and "bakılan" in out, out[:160])
    check("kapsam satırı: oturum ve söz sayısı", "KAPSAM: 12-08: 3 oturum, 12 söz" in out, out)
    check("her satırın kaynak etiketi var", all(ln.startswith(("- [", "== ", "[GEÇMİŞ", "KAPSAM", "Not:")) for ln in out.splitlines()),
          out)
    check("konuşma, özet, günlük, hatıra etiketleri", all(s in out for s in ("[konuşma 12-08", "[oturum özeti #", "[günlük 12-08 22:10]",
                                                                                "[hatıra ")), out)
    check("özetin günü mesajlarından (yazıldığı 12-10 değil)", "konuşma 12-08" in out and "yaklaşık" not in out.split("== 12-08 ==")[0], out)
    check("sır kapatıldı", SECRET not in out and "sk-ant" not in out, out)
    check("olmayan gün sızmaz", "12-09" not in out.split("KAPSAM")[1].split("\n")[0] and "== 12-10 ==" not in out, out)
    check("boyut sınırı", len(out) <= 6000)


def test_period_and_empty_day() -> None:
    from memory import recall

    out = run(D1, D3)
    cov = out.split("\n")[1]
    check("üç günün kapsamı tek satırda", cov.startswith("KAPSAM: 12-08:") and "12-09: kayıt yok" in cov and "12-10:" in cov, cov)
    check("kayıt olmayan gün için bölüm açılmaz (uydurma yok)", "== 12-09 ==" not in out and "== 12-08 ==" in out and "== 12-10 ==" in out, out)
    empty = run(D2)
    check("kayıtsız gün: SONUÇ YOK + kayıt yok", empty.startswith("SONUÇ YOK") and "12-09: kayıt yok" in empty, empty)
    from core import tool_result
    check("SONUÇ YOK araç sonucunda 'boş' sınıfında, başarı değil", tool_result.classify(empty, "hatirla").status == "empty"
          and not tool_result.is_ok(empty, "hatirla"), str(tool_result.classify(empty, "hatirla")))
    fut = run("2026-12-20")
    check("gelecek gün: kayıt olamaz", fut.startswith("SONUÇ YOK") and "henüz gelmedi" in fut, fut)
    cut = recall.recall_period(D3, "2026-12-30", now=NOW, paths=_P())
    check("aralığın gelecek kısmı kesilir ve söylenir", "2026-12-10 – 2026-12-11" in cut and "kesildi" in cut, cut)
    check("çok geniş aralık reddedilir", run("2026-01-01", "2026-12-10").startswith("HATA"))
    check("bozuk tarih reddedilir", run("dün").startswith("HATA") and run(D3, D1).startswith("HATA"))


def test_topic_filter() -> None:
    out = run(D1, D3, konu="Spotify")
    check("konu: yalnız ilgili satırlar", "Spotify" in out and "çorba" not in out.lower() and "Unity" not in out.split("KAPSAM")[0], out)
    check("kapsam yine toplamı söyler, konuyla ilgisini ayırır", "konuyla ilgili" in out.split("\n")[1], out.split("\n")[1])
    none = run(D1, konu="Spotify")
    check("kayıt var ama konu yok: bunu söyler", none.startswith("SONUÇ YOK") and "ilgili olan yok" in none and "12 söz" in none, none)
    folded = run(D1, konu="CORBA tarifi")
    check("katlanmış eşleşme (çorba ~ CORBA)", "Mercimek" in folded or "çorba" in folded.lower(), folded)


def test_kinds() -> None:
    only = run(D1, D3, turler=["isler"])
    check("yalnız işler", "[iş M7" in only and "[konuşma" not in only and "[günlük" not in only, only)
    check("kendi hedefi 'kendi hayatı'nda, işin içinde değil", "[iş M8" not in only, only)
    own = run(D1, D3, turler="kendi_hayati")
    check("kendi hayatı: günlük + hayat günlüğü + kendi hedefi", all(s in own for s in ("[günlük 12-08", "[hayat günlüğü 12-10",
                                                                                         "[kendi hedefi M8")), own)
    check("'hiçbir şey' kararı olay satırı olmaz, yalnız bakış sayılır", "13:30" not in own and "hiç" not in own.lower().split("kapsam")[0], own)
    check("bozuk .bak dosyası okunmaz, hata vermez", "okunamadı" not in own, own)
    check("bilinmeyen tür reddedilir", run(D1, turler=["rüya"]).startswith("HATA"))
    check("tür belirtilmişse kapsam o türleri sayar", "oturum" not in own.split("\n")[1], own.split("\n")[1])


def test_marked_rows() -> None:
    out = run(D3, turler=["konusma"])
    line = next(ln for ln in out.splitlines() if "şu dosyayı sil" in ln)
    check("belirsiz satır etiketli", "kime olduğu belirsiz söz, Eray'ın isteği değil" in line, line)
    check("belirsiz söz Eray olarak yazılmaz", "Eray]" not in line and "Eray," not in line and "emin değildi" not in line, line)
    check("normal satır Eray olarak yazılır", any("Eray]" in ln and "Spotify listemi" in ln for ln in out.splitlines()), out)
    from core.understanding import overheard
    marked, words = overheard.split_unsure_row(overheard.unsure_row("şu dosyayı sil"))
    check("işaret tek tanımdan okunur", marked and words == "şu dosyayı sil" and overheard.split_unsure_row("sade söz") == (False, "sade söz"))


def test_approximate_dates() -> None:
    out = run(D3, turler=["ozet"])
    line = next(ln for ln in out.splitlines() if "Blender" in ln)
    check("mesajı olmayan özetin tarihi 'yaklaşık' ve yazılma tarihi diye etiketli",
          "yaklaşık 12-10" in line and "yazıldığı tarih" in line, line)
    check("kapsam da yaklaşık sayar", "özet (tarihi yaklaşık)" in out.split("\n")[1], out.split("\n")[1])
    check("not yaklaşıklığı söyler", "yaklaşık' tarihli" in out, out)
    d1 = run(D1, turler=["ozet"])
    check("mesajı duran özet gerçek güne bağlanır (12-08), yaklaşık değil", "konuşma 12-08" in d1 and "Blender" not in d1, d1)


def test_size_bound_and_scrub() -> None:
    from memory import database, recall

    with database.connect() as db:
        for i in range(300):
            db.execute("INSERT INTO messages (role, content, created_at) VALUES (?,?,?)",
                       ("user" if i % 2 == 0 else "assistant", f"uzun konuşma {i} " + "söz " * 60, _utc(_at(D2, "10:00") + i * 60)))
    out = recall.recall_period(D2, D3, now=NOW, paths=_P())
    check("çok kayıtta çıktı sınırlı", len(out) <= recall.MAX_OUT and out.count("\n- [") <= recall.MAX_LINES + 4, f"{len(out)} {out.count(chr(10))}")
    check("sığmayanı söyler", "sığmadı" in out, out[-300:])
    check("kapsam gerçek sayıyı verir", "300 söz" in out.split("\n")[1], out.split("\n")[1])
    with database.connect() as db:
        db.execute("DELETE FROM messages WHERE created_at >= ? AND created_at < ?", (_utc(_at(D2, "00:00")), _utc(_at(D2, "23:59"))))


def test_unreadable_store_is_named() -> None:
    from memory import recall

    bad = recall.Paths(diary_dir=_TMP / "kesinlikle_yok" / "x", journals=(JOURNAL,), missions_dir=_TMP / "missions")
    out = recall.recall_period(D1, D1, turler=["kendi_hayati"], now=NOW, paths=bad)
    check("klasör yoksa günlük yok sayılır, hata değil", "okunamadı" not in out)
    broken = _TMP / "journal_dir"
    broken.mkdir(exist_ok=True)
    p2 = recall.Paths(diary_dir=DIARY, journals=(broken,), missions_dir=_TMP / "missions")
    out2 = recall.recall_period(D1, D1, turler=["kendi_hayati"], now=NOW, paths=p2)
    check("okunamayan klasör sessizce 'yok' sayılmaz", "[günlük 12-08" in out2, out2)
    from unittest.mock import patch
    from memory import recall as R
    with patch.object(R, "_read_hayat", side_effect=OSError("disk")):
        out3 = R.recall_period(D1, D1, turler=["kendi_hayati"], now=NOW, paths=_P())
    check("okunamayan kaynak adıyla söylenir ve 'yok' denmez", "hayat günlüğü okunamadı" in out3 and "'yok' diyemem" in out3, out3)


def test_session_summaries_keep_the_marker() -> None:
    from core.understanding import overheard
    from memory import sessions
    from memory.knowledge import connect

    with connect() as db:
        db.execute("DELETE FROM session_summaries")
        base = db.execute("SELECT COALESCE(MAX(id),0) FROM messages").fetchone()[0]
        for i in range(8):
            text = overheard.unsure_row("şu dosyayı sil") if i == 3 else f"normal söz {i}"
            db.execute("INSERT INTO messages (role, content) VALUES ('user', ?)", (text,))
        top = db.execute("SELECT MAX(id) FROM messages").fetchone()[0]
    seen = {}

    def fake(system, transcript):
        seen["sys"], seen["t"] = system, transcript
        return "- özet"

    sessions.summarize_pending(None, "m", top, complete=fake)
    line = next(ln for ln in seen["t"].splitlines() if "şu dosyayı sil" in ln)
    check("özetleyiciye giden satır 'ERAY:' değil, belirsiz söz etiketli", not line.startswith("ERAY") and line.startswith("BELİRSİZ SÖZ")
          and "emin değildi" not in line, line)
    check("normal satır ERAY", any(ln.startswith("ERAY: normal söz 0") for ln in seen["t"].splitlines()), seen["t"])
    check("özet isteminde kural var", "BELİRSİZ SÖZ" in seen["sys"])
    del base


def test_tool_registration() -> None:
    from core.arac import kayit
    from core.redline import effects
    from core.understanding import capabilities as c
    from tools import memory_hands as M

    r = kayit.topla()
    check("kayıt hatasız", not r.hatalar and not kayit.hatalar(), str(r.hatalar))
    a = kayit.get("hatirla")
    check("araç kayıtlı, sira 1340, yerleşik", a is not None and a.sira == 1340 and a.grup == "yerlesik")
    check("etki sınıfı okuma", effects.of("hatirla", {"baslangic": D1}) == "okuma")
    check("yalnız kendi zihninin kanalları (beyin + yaşam döngüsü; alt ajan / görev motoru değil)",
          a.kanallar == frozenset({"beyin", "yasam"}))
    check("bellek ailesinde", "hatirla" in set(c.CATALOG["bellek"].araclar or ()), str(c.CATALOG["bellek"]))
    req = a.sema.get("required")
    check("yalnız baslangic zorunlu, tarihleri o doldurur", req == ["baslangic"] and "bitis" in a.sema["properties"])
    calls = []
    from unittest.mock import patch
    with patch.object(M, "recall_period", lambda *x: calls.append(x) or "SONUÇ YOK"):
        a.yurut({"baslangic": D1, "bitis": D3, "konu": "x", "turler": ["ozet"]}, kayit.Baglam())
    check("yürütücü uygulamaya doğru argümanla ulaşır", calls == [(D1, D3, "x", ["ozet"])], str(calls))
    from tools import memory_hands
    live = memory_hands.recall_period(D1, D1)   # the real wrapper on the temp DB (live file stores resolve to temp roots)
    check("sarmalayıcı gerçek kaynaklarla çalışır, çökmez", live.startswith(("[GEÇMİŞ", "SONUÇ YOK")), live[:200])


def main() -> int:
    seed()
    for fn in (test_day_digest, test_period_and_empty_day, test_topic_filter, test_kinds, test_marked_rows,
               test_approximate_dates, test_size_bound_and_scrub, test_unreadable_store_is_named,
               test_session_summaries_keep_the_marker, test_tool_registration):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 — a crashing test group is a failure, the others still run
            import traceback

            traceback.print_exc()
            check(f"{fn.__name__} çöktü", False, f"{type(exc).__name__}: {exc}")
    for line in RESULTS:
        print(line)
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} geçti")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
