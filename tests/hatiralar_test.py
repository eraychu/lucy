"""memory/hatiralar.py: lazy strength, fading details, recall trace, UNIQUE evidence ref, backup gate, forget,
privacy, consciousness section budget. Offline (temp DB, embeddings patched)."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_TMP = tempfile.mkdtemp(prefix="hatiralar_test_")
os.environ["JARVIS_DB_PATH"] = str(Path(_TMP) / "t.db")

from core.nervous_system import consciousness as C  # noqa: E402
from memory import db, hatiralar, retention  # noqa: E402

FAILS: list[str] = []
DAY = 86400.0
T0 = 1_800_000_000.0


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip())
    if not cond:
        FAILS.append(name)


def _add(ozet, w, ref, det=("ayrinti bir",), now=T0):
    return hatiralar.add(ozet, list(det), {"sevinc": 0.5}, w, "tanima:test", ref, now=now)


def _wipe():
    with db.connect() as c:
        c.execute("DROP TABLE IF EXISTS hatiralar")
    db.reset_once_for_tests()
    hatiralar.invalidate_cache()


def _table_present() -> bool:
    with db.connect() as c:
        return c.execute("SELECT 1 FROM sqlite_master WHERE name='hatiralar'").fetchone() is not None


def main() -> int:
    # missing table: reads tolerate it and create nothing
    check("tablo yokken recall bos", hatiralar.recall("x", 3, now=T0) == [])
    check("tablo yokken prompt bos", hatiralar.prompt_section() == "")
    check("tablo yokken prune 0", hatiralar.prune(now=T0) == 0)
    check("okuma tablo yaratmaz", not _table_present())

    # agir_ani_uzun_yasar / siradan_ayrinti_siler
    heavy = _add("Birlikte güldük", 0.9, "ev1:an")
    light = _add("Hava konuşuldu", 0.1, "ev2:an")
    check("add id doner", bool(heavy) and bool(light))
    r30 = {m["id"]: m for m in hatiralar.recall("", 5, now=T0 + 30 * DAY)}
    check("agir an 30 gun sonra ayrintisiyla yasar", heavy in r30 and not r30[heavy]["silik"]
          and r30[heavy]["ayrintilar"] == ["ayrinti bir"])
    r7 = {m["id"]: m for m in hatiralar.recall("", 5, now=T0 + 7 * DAY)}
    check("siradan ayrinti 1 haftada silikler", r7[light]["silik"] and r7[light]["ayrintilar"] == [])
    check("silik: oz kalir", r7[light]["ozet"] == "Hava konuşuldu")
    check("recall guce gore sirali", hatiralar.recall("", 5, now=T0 + 7 * DAY)[0]["id"] == heavy)

    # prune deletes physically; prompt shows the faded marker and no strength numbers
    n = hatiralar.prune(now=T0 + 7 * DAY)
    check("prune silikleri siler", n == 1 and hatiralar.prune(now=T0 + 7 * DAY) == 0)
    with db.connect() as c:
        raw = c.execute("SELECT ayrintilar, detay_silindi FROM hatiralar WHERE id=?", (light,)).fetchone()
    check("prune ayrintiyi fiziksel siler", raw[0] == "[]" and raw[1] == 1)
    with patch("memory.hatiralar.time.time", return_value=T0 + 7 * DAY):
        hatiralar.invalidate_cache()
        sec = hatiralar.prompt_section()
    check("prompt silikleşti isareti", "(ayrıntısı silikleşti)" in sec and "Hava konuşuldu" in sec, sec)
    check("prompt rakamsiz (guc yok)", not any(ch.isdigit() for ch in sec), sec)
    check("prompt cap", len(sec) <= hatiralar.PROMPT_CAP)

    # anilma_pekistirir: only note_recalled writes the trace; recall/prompt do not
    _wipe()
    a = _add("Ortalama an", 0.3, "ev3:an")
    with db.connect() as c:
        iz0 = c.execute("SELECT iz FROM hatiralar WHERE id=?", (a,)).fetchone()[0]
    hatiralar.recall("", 3, now=T0 + DAY)
    hatiralar.prompt_section()
    with db.connect() as c:
        iz1 = c.execute("SELECT iz FROM hatiralar WHERE id=?", (a,)).fetchone()[0]
    check("recall/prompt iz yazmaz", iz0 == iz1 == 0)
    g_before = hatiralar.recall("", 1, now=T0 + 5 * DAY)[0]["guc"]
    hatiralar.note_recalled(a, now=T0 + 4 * DAY)
    g_after = hatiralar.recall("", 1, now=T0 + 5 * DAY)[0]["guc"]
    check("anilma gucu pekistirir", g_after > g_before, f"{g_before:.3f}->{g_after:.3f}")

    # kanitsiz_yok / UNIQUE idempotency / privacy
    check("kanitsiz yok (bos ref)", _add("x", 0.5, "") == "")
    check("kanitsiz yok (turu yok)", _add("x", 0.5, "ev9") == "")
    a2 = _add("Ortalama an (tekrar)", 0.3, "ev3:an")
    check("UNIQUE kayit_ref idempotent", a2 == a)
    with db.connect() as c:
        cnt = c.execute("SELECT COUNT(*) FROM hatiralar").fetchone()[0]
    check("tek satir", cnt == 1)
    fake = type(sys)("perception.omni_watch")
    fake.status = lambda: {"paused": True}
    with patch.dict(sys.modules, {"perception.omni_watch": fake}):
        check("mahremiyet: omni duraklatilmis -> kayit yok", _add("gizli", 0.9, "ev4:an") == "")
    check("bozuk agirlik reddedilir", hatiralar.add("y", [], {}, "abc", "k", "ev5:an") == "")

    # recall re-ranks by embedding similarity (patched)
    _wipe()
    x = _add("Yağmurda yürüdük", 0.5, "e1:an")
    y = _add("Oyun bitti", 0.5, "e2:an", now=T0 + 10)
    import numpy as np

    base = [m["id"] for m in hatiralar.recall("", 2, now=T0 + 100)]
    qv = np.array([1.0, 0.0], dtype=np.float32)
    pe = np.array([0.0, 1.0], dtype=np.float32)
    # make the currently-second item the most similar one
    docs = [pe, qv] if base[0] == x or base[0] == y else [qv, pe]
    with patch("memory.embeddings.embed_query", return_value=qv), \
            patch("memory.embeddings.embed_documents_batch", return_value=docs):
        order = [m["id"] for m in hatiralar.recall("oyun", 2, now=T0 + 100)]
    check("embedding yeniden siralar", order == [base[1], base[0]], f"{order} vs {base}")
    with patch("memory.embeddings.embed_query", return_value=None):
        check("embedding yoksa guc sirasi",
              [m["id"] for m in hatiralar.recall("oyun", 2, now=T0 + 100)] == base)

    # backup gate (real-DB path simulated)
    _wipe()
    with patch("memory.hatiralar._is_real_db", return_value=True), \
            patch("core.state_backup.snapshot", return_value=None) as snap:
        got = _add("kapi", 0.5, "g1:an")
    check("yedek basarisiz -> tablo yok, kayit yok", got == "" and not _table_present() and snap.called)
    with patch("memory.hatiralar._is_real_db", return_value=True), \
            patch("core.state_backup.snapshot", return_value=Path(_TMP)), \
            patch("core.state_backup.restore", return_value=["jarvis.db"]):
        got = _add("kapi", 0.5, "g1:an")
    check("yedek + integrity ok -> tablo yaratilir", bool(got) and _table_present())
    with patch("memory.hatiralar._is_real_db", return_value=True), \
            patch("core.state_backup.snapshot", return_value=None) as snap2:
        _add("ikinci", 0.5, "g2:an")
    check("tablo varken yedek kapisi yeniden calismaz", not snap2.called)
    check("bu test gercek DB ye dokunmaz", str(db.default_path()).startswith(_TMP))
    _wipe()

    class _BadDb:
        def __init__(self, real):
            self._real = real

        def __enter__(self):
            self._c = self._real.__enter__()
            return self

        def __exit__(self, *a):
            return self._real.__exit__(*a)

        def execute(self, sql, *a):
            if "integrity_check" in sql:
                return type("R", (), {"fetchone": lambda _s: ("corrupt page",)})()
            return self._c.execute(sql, *a)

    real_connect = db.connect
    with patch("memory.hatiralar._is_real_db", return_value=True), \
            patch("memory.hatiralar._db.connect", side_effect=lambda *a, **k: _BadDb(real_connect(*a, **k))), \
            patch("core.state_backup.snapshot", return_value=Path(_TMP)) as snap3:
        got = _add("bozuk", 0.5, "g3:an")
    check("integrity bozuk -> yedek alinmaz, tablo yok", got == "" and not snap3.called and not _table_present())

    # cache fence: a write/forget during prompt_section's read must not cache the stale text
    _add("eski an", 0.5, "c1:an")
    hatiralar.invalidate_cache()
    real_rows = hatiralar._rows

    def _rows_then_forget(now):
        out = real_rows(now)
        retention.forget_everything(clear_gist=False)   # forget lands mid-read
        return out

    with patch("memory.hatiralar._rows", side_effect=_rows_then_forget):
        hatiralar.prompt_section()
    check("unutma okumanin ortasinda: eski metin onbellege girmez", "eski an" not in hatiralar.prompt_section())

    # unut_hepsini
    check("FORGET_TABLES hatiralar", "hatiralar" in retention.FORGET_TABLES)
    retention.forget_everything(clear_gist=False)
    with db.connect() as c:
        left = c.execute("SELECT COUNT(*) FROM hatiralar").fetchone()[0]
    check("forget_everything tabloyu bosaltir", left == 0)
    check("forget sonrasi prompt bos", hatiralar.prompt_section() == "")

    # consciousness: a full block keeps the failures line; the memory section is trimmed first
    fail = C._FAIL_PREFIX + " (yaptım DEME, nedenini dürüstçe söyle): x → y"
    mem = "- Hatırladıkların (Eray'la yaşadıkların): " + "m" * 300
    lines = ["## baslik", "- Beden", "- " + "a" * 1400, "- " + "b" * 1400, mem, fail, "- " + "d" * 900]
    tail = ["- Son iç seslerin: yok", "- Son cümlelerin, yeniden eskiye (BUNLARI ASLA TEKRAR ETME): z"]
    with patch.object(C, "_absence_lines", return_value=""):
        out = C._assemble(lines, 5, tail)
    check("dolu blokta basarisizlik satiri kalir", fail in out)
    check("dolu blokta hafiza bolumu once duser", mem not in out)
    check("blok siniri", len(out) <= C.BLOCK_MAX, str(len(out)))

    # advertiser: hatirla draws from hatiralar, falls back to session summaries
    from core.mind import advertisers as AD
    _wipe()
    calls: list = []

    class _Ini:
        def perform(self, kind, neden, ek):
            calls.append((kind, ek))
            return "ok"

    sec = type("S", (), {"secenek": None, "neden_tr": "", "skor": 0.5})()
    with patch.object(AD, "_initiative", lambda: _Ini()), patch.object(
            AD, "_ozetler", lambda: [{"id": 7, "summary": "oturum ozeti"}]):
        r0 = AD._hatirla_yap(sec)
        check("hatira yokken oturum ozetine duser", r0.durum == "yapildi" and "oturum ozeti" in calls[-1][1])
        mid = _add("Birlikte güldük", 0.9, "ev9:an")
        r = AD._hatirla_yap(sec)
        check("hatira varken ondan secer", r.durum == "yapildi" and "Birlikte güldük" in calls[-1][1]
              and mid in r.kanit, str(r))
        with db.connect(rows=True) as c:
            iz = c.execute("SELECT iz FROM hatiralar WHERE id=?", (mid,)).fetchone()["iz"]
        check("yapilan hatirlama note_recalled yazar", iz > 0, str(iz))
        check("hatira varken uygun", bool(AD._hatiralar()))

    print(f"\n{len(FAILS)} FAIL")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
