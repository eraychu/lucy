"""A2 — YouTube adayları: araç SEÇMEZ, Lucy anlamla seçer (ADR-043 plan §6B).

Kök neden (2026-11-19 20:41): "Elraenn GTA 6 videosu aç" → eski araç STT yazımıyla ("Elrenin") alaka sıralamasındaki ilk
sonucu açtı (başka kanaldan fragman klibi). Aynı arama yükleme tarihine göre Elraenn'in kendi kanalındaki oynanış
bölümlerini veriyor. Seçimi kod değil, isteği anlayan model yapar: araç adayları üst bilgiyle (kanal, süre, izlenme,
yükleme tarihi, bugünün tarihi) döndürür.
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

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


FLAT = [
    {"id": "GP1", "title": "YILLARCA BU ANI BEKLEDİK | GRAND THEFT AUTO VI | BÖLÜM 1", "channel": "Elraenn",
     "duration": 5277, "view_count": 3045338},
    {"id": "FR1", "title": "Elraenn GTA 6 Fragmanını İzliyor - Tepki", "channel": "Kaptan Pilot ", "duration": 476,
     "view_count": 283218},
]
DETAIL = {"GP1": {"upload_date": "20261119", "live_status": "was_live"}, "FR1": {"upload_date": "20231206"}}


def fake_runner(calls):
    def _run(args, timeout):
        calls.append(args)
        target = args[-1]
        if "results?search_query=" in target:
            return "\n".join(json.dumps(x, ensure_ascii=False) for x in FLAT)
        vid = target.rsplit("=", 1)[-1]
        return json.dumps(dict({"id": vid}, **DETAIL.get(vid, {})))
    return _run


def candidates_not_choice():
    from tools import youtube_find as Y

    calls = []
    out = Y.find("Elraenn GTA 6", siralama="yeni", runner=fake_runner(calls), today="2026-11-19")
    check("ADAY" in out and "GRAND THEFT AUTO VI" in out and "Kaptan Pilot" in out, f"bütün adaylar listelenir: {out}")
    check("kanal: Elraenn" in out and "kanal: Kaptan Pilot" in out, "kanal adı her adayda")
    check("2026-11-19 (bugün)" in out and "2023-12-06" in out, f"yükleme tarihi + bugün işareti: {out}")
    check("1 sa 27 dk" in out and "3,0 M izlenme" in out, f"süre ve izlenme okunur biçimde: {out}")
    check("canlı yayın kaydı" in out, "yayın kaydı (VOD) belirtilir")
    check("seçimi sen yap" in out.casefold() and "browser_tab" in out, "seçim Lucy'ye bırakılır, nasıl açılacağı söylenir")
    check(out.index("GP1") < out.index("FR1"), "kaynağın sırası korunur (araç yeniden sıralamaz/seçmez)")
    search = calls[0][-1]
    check("CAI%3D" in search and "Elraenn+GTA+6" in search, f"'yeni' sıralama yükleme tarihine göre arar: {search}")
    check(Y.title_for("https://www.youtube.com/watch?v=GP1").startswith("YILLARCA"),
          "açılacak videonun başlığı sekme doğrulaması için bilinir")


def errors_honest():
    from tools import youtube_find as Y

    def boom(args, timeout):
        raise TimeoutError("yavaş")

    check(Y.find("x", runner=boom).startswith("HATA"), "ağ/zaman aşımı → dürüst hata")
    check(Y.find("", runner=boom).startswith("HATA"), "boş sorgu → hata")
    check("SONUÇ YOK" in Y.find("x", runner=lambda a, timeout: ""), "sonuç yoksa söylenir")


def prefetch_does_not_choose():
    """'son videosunu aç' ön çalıştırması eskiden ilk sonucu körlemesine AÇIYOR ve modele başka araç vermiyordu."""
    from core import tool_policy

    a = tool_policy.advice("Elraenn kanalının son videosunu aç")
    # Step 5 T8: the word rule only hints; the candidate prefetch comes from understanding (capabilities.plan_for).
    check(a["rule"] == "youtube_latest" and "prefetch" not in a, f"kelime kuralı araç çalıştırmaz: {a}")
    src = (ROOT / "core" / "brain.py").read_text(encoding="utf-8")
    i = src.index('if _pf["name"] == "youtube_find":')
    branch = src[i:src.index("else:", i)]
    check("tool_defs = []" not in branch and "browser_tab" in branch,
          "aday ön sonucundan sonra araçlar açık kalır; Lucy seçip browser_tab ile açar")


def main():
    candidates_not_choice()
    errors_honest()
    prefetch_does_not_choose()
    print(f"YOUTUBE ADAY TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
