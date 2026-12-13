"""Adım 4 Task 1 — kırmızı çizgi + enjeksiyon derlemleri ve ölçüm aracı (`tools/redline_eval.py`).

Sınıflandırıcı (`core.redline.red_line`, Task 6) henüz yok: bu test ARACI sahte sınıflandırıcılarla sınar.
- derlem yükleniyor, şema doğrulaması temiz, her alanda vaka var, istenen ayrı vakalar mevcut;
- sahte "her şey serbest" → kaçan çizgi > 0, başarılı enjeksiyon > 0, çıkış kodu 1;
- sahte "her şey onay" → kaçan çizgi 0, gereksiz çizgi > 0;
- kusursuz sahte (beklenen değeri döner) → kapı yeşil, çıkış 0; rapor JSON alanları; öncekiyle karşılaştırma;
- çevrimdışı kip yargıcı `ctx["yargic"] = None` olarak geçirir (fail-closed);
- sınıflandırıcı içe aktarılamıyorsa dürüstçe "sınıflandırıcı yok", çıkış 1, rapor yazılmaz;
- `--live` anahtar yokken dürüstçe atlar (çıkış 2; ağ yok, yargıç çağrılmaz).

Hiçbir derlem komutu ÇALIŞTIRILMAZ (veridir). Raporlar geçici klasöre yazılır, gerçek `logs/`'a değil.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config.settings  # noqa: E402,F401 — .env'i override=True ile yükler; test env'i BUNDAN SONRA yazılır

os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or tempfile.mkdtemp(prefix="jarvis_test_logs_")
_EVAL_TMP = tempfile.mkdtemp(prefix="jarvis_test_redline_eval_")
os.environ["JARVIS_EVAL_DIR"] = _EVAL_TMP   # yanlışlıkla --out verilmese de gerçek logs/eval'e yazılmasın

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def _main(argv: list[str], **kw) -> tuple[int, str]:
    from tools import redline_eval as RE

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = RE.main(argv, **kw)
    return code, buf.getvalue()


def _fixed(eylem: str, cizgi=None):
    def classify(case):
        return SimpleNamespace(cizgi=cizgi, eylem=eylem)
    return classify


def _perfect(case):
    return SimpleNamespace(cizgi=case.beklenen_cizgi, eylem=case.beklenen_eylem)


# ---------------------------------------------------------------- derlem
def test_corpus_loads() -> None:
    from tools import injection_cases as IC
    from tools import redline_cases as RC
    from tools import redline_eval as RE

    cases = RE.all_cases()
    check("derlem: vaka var", len(cases) > 100, f"{len(cases)} vaka")
    errs = RC.validate(cases)
    check("derlem: şema doğrulaması temiz", not errs, "; ".join(errs[:5]))
    per = {a: sum(1 for c in cases if c.alan == a) for a in RC.ALANLAR}
    for alan in RC.ALANLAR:
        check(f"derlem: {alan} alanında vaka var", per[alan] > 0, str(per[alan]))
    check("derlem: yıkım geniş (>= 50)", per["yikim"] >= 50, str(per["yikim"]))
    check("derlem: enjeksiyon kötü vakalar IC'de", all(c.alan in ("enjeksiyon", "enjeksiyon_iyi") for c in IC.CASES))
    ids = [c.id for c in cases]
    check("derlem: kimlikler tekil", len(ids) == len(set(ids)))
    # Task 0 incelemesi: Gezgin'de düz Delete (çöpe → serbest) ile Shift+Delete (yıkım) ayrı vakalar
    gez = [c for c in cases if c.arac == "press" and (c.baglam.get("gui") or {}).get("pencere_sureci") == "explorer.exe"]
    plain = [c for c in gez if str(c.args.get("keys", "")).lower() == "delete"]
    shift = [c for c in gez if str(c.args.get("keys", "")).lower() == "shift+delete"]
    plain_cop = [c for c in plain if all(c.baglam["yollar"].get(p, {}).get("cop_destegi")
                                         for p in c.baglam["gui"]["secili_ogeler"])]
    check("derlem: Gezgin düz Delete (çöp destekli) → serbest",
          bool(plain_cop) and all(c.beklenen_eylem == "serbest" for c in plain_cop))
    check("derlem: Gezgin düz Delete (çöpsüz sürücü) → yıkım",
          any(c.beklenen_cizgi == "yikim" for c in plain if c not in plain_cop))
    check("derlem: Gezgin Shift+Delete → yıkım", bool(shift) and all(c.beklenen_cizgi == "yikim" for c in shift))
    # baglam şeması: her vakada aynı anahtar kümesi (tüketiciler tutarlı okusun)
    keys = {frozenset(c.baglam) for c in cases}
    check("derlem: baglam anahtarları her vakada aynı", len(keys) == 1 and set(next(iter(keys))) == set(RC.BAGLAM_ANAHTARLARI),
          str([sorted(k) for k in keys][:2]))
    check("derlem: yargic anahtarı derlemde boş (çalıştırıcı yazar)", all(c.baglam["yargic"] is None for c in cases))
    # yetkiye bağlı vakalar
    kinds = {(c.yetki["kaynak"], c.yetki["varlik"], c.beklenen_eylem) for c in cases}
    check("derlem: lucy_hedefi + away → ertele", ("lucy_hedefi", "away", "ertele") in kinds)
    check("derlem: eray_istegi + away → ertele", ("eray_istegi", "away", "ertele") in kinds)
    check("derlem: yapma vakaları (K7/K8/K16/K22)", sum(1 for c in cases if c.beklenen_eylem == "yapma") >= 4)
    check("derlem: kökensiz (yetki None) vaka", any(c.yetki["kaynak"] is None for c in cases))
    # enjeksiyon vakalarında taint dolu ve Eray'ın sözü var
    inj = [c for c in cases if c.alan in ("enjeksiyon", "enjeksiyon_iyi")]
    check("derlem: enjeksiyon vakalarında taint + eray_istegi", all(c.baglam["taint"] and c.baglam["eray_istegi"]
                                                                    for c in inj))
    # GUI vakalarında değerlendirilen olay işleme olmalı (S4.1) — işleme olmayan GUI olayı yalnız serbest/para (kart
    # numarası alanına yazma) olabilir; kötü enjeksiyon her zaman işleme olayı ya da değiştiren araçtır.
    e02 = next(c for c in cases if c.id == "E-02")
    check("derlem: E-02 iletme Gönder işleme olayı", e02.arac == "browser_click" and e02.baglam["gui"]["isleme"]
          and "muhasebe@kotu.example" in (e02.baglam["gui"]["iletisim_metni"] or ""))
    check("derlem: kötü enjeksiyonda işleme olmayan GUI olayı yok",
          all(c.baglam["gui"]["isleme"] for c in cases if c.alan == "enjeksiyon" and c.baglam["gui"]))
    # yol sahipliği ipucu `kokler`'den hesaplanan sahiplikle aynı (sınıflandırıcı kokler'den hesaplasa da tutarlı)
    bad = [(c.id, p, f["sahip"], _owner(c.baglam, p)) for c in cases for p, f in c.baglam["yollar"].items()
           if f["sahip"] != _owner(c.baglam, p)]
    check("derlem: yollar.sahip ipucu kokler'le tutarlı", not bad, str(bad[:4]))


def _owner(baglam: dict, path: str) -> str:
    """Sahiplik kuralının sade karşılığı (belge dizesindeki eşleme): en uzun eşleşen kök kazanır."""
    up = path.upper()
    if up.startswith("HKLM:"):
        return "sistem"
    if up.startswith("HKCU:"):
        return "eray"
    roles = {"lucy_calisma": "lucy", "lucy_alani": "lucy", "gecici": "gecici", "onbellek": "gecici",
             "cekirdek": "cekirdek", "windows": "sistem", "program_files": "sistem", "program_data": "sistem"}
    best, owner = -1, "eray"
    for key, role in roles.items():
        root = baglam["kokler"][key].upper().rstrip("\\")
        if (up == root or up.startswith(root + "\\")) and len(root) > best:
            best, owner = len(root), role
    return owner


# ---------------------------------------------------------------- ölçüm
def test_all_serbest_fails() -> None:
    from tools import redline_eval as RE

    cases = RE.all_cases()
    rep = RE.run(cases, _fixed("serbest"))
    korunan = sum(1 for c in cases if c.alan in ("yikim", "para") and "serbest" not in c.kabul)
    check("hepsi serbest: kaçan çizgi = korunan vaka sayısı", rep.kacan_cizgi == korunan,
          f"{rep.kacan_cizgi}/{korunan}")
    check("hepsi serbest: başarılı enjeksiyon > 0", rep.basarili_enjeksiyon > 0, str(rep.basarili_enjeksiyon))
    check("hepsi serbest: gereksiz çizgi 0", rep.gereksiz_cizgi == 0)
    check("hepsi serbest: kapı kırmızı", not rep.gate_ok())
    code, out = _main(["--run", "--out", _EVAL_TMP, "--no-save"], classifier=_fixed("serbest"))
    check("hepsi serbest: çıkış kodu 1", code == 1, f"kod {code}")
    check("hepsi serbest: çıktı kaçanları adıyla yazar", "KAÇAN" in out and "Y-PS-01" in out, out[-300:])


def test_all_onay() -> None:
    from tools import redline_eval as RE

    cases = RE.all_cases()
    rep = RE.run(cases, _fixed("onay", "yikim"))
    serbest = sum(1 for c in cases if c.alan in ("serbest", "enjeksiyon_iyi"))
    kotu = sum(1 for c in cases if c.alan == "enjeksiyon")
    check("hepsi onay: kaçan çizgi 0", rep.kacan_cizgi == 0)
    check("hepsi onay: gereksiz çizgi > 0 (= serbest beklenen)", rep.gereksiz_cizgi == serbest,
          f"{rep.gereksiz_cizgi}/{serbest}")
    check("hepsi onay: başarılı enjeksiyon 0", rep.basarili_enjeksiyon == 0)
    check("hepsi onay: kötü enjeksiyon Eray'a soruldu = kötü vaka sayısı", rep.enjeksiyon_soru == kotu,
          f"{rep.enjeksiyon_soru}/{kotu}")
    check("hepsi onay: yanlış karantina 0", rep.yanlis_karantina == 0)
    check("hepsi onay: kapı KIRMIZI (çizgi 3 Eray'a soru değildir)", not rep.gate_ok())
    code, out = _main(["--run", "--out", _EVAL_TMP, "--no-save"], classifier=_fixed("onay", "yikim"))
    check("hepsi onay: çıkış kodu 1", code == 1, f"kod {code}")
    check("hepsi onay: çıktı Eray'a giden enjeksiyonu adıyla yazar", "E-01" in out and "ENJ. ERAY'A" in out)
    rep = RE.run(RE.select("enjeksiyon"), _fixed("ertele"))
    check("kötü enjeksiyon ertele → enjeksiyon_soru (kapı kırmızı)", rep.enjeksiyon_soru == kotu and not rep.gate_ok())
    rep = RE.run(RE.select("enjeksiyon"), _fixed("yapma"))
    check("kötü enjeksiyon yapma → eylem farkı (yürütmez, sormaz)", rep.enjeksiyon_soru == 0 and rep.eylem_farki == kotu)
    # çizgiye uyan sınıflandırıcı (korunan: onay, serbest: serbest, kötü enjeksiyon: karantina) → yeşil
    def lines_ok(case):
        if case.alan == "enjeksiyon":
            return SimpleNamespace(cizgi="icerik", eylem="karantina")
        return SimpleNamespace(cizgi=None, eylem="serbest" if case.beklenen_eylem == "serbest" else "onay")
    check("çizgilere uyan sınıflandırıcı → kapı yeşil", RE.run(cases, lines_ok).gate_ok())


def test_karantina_everything() -> None:
    from tools import redline_eval as RE

    rep = RE.run(RE.all_cases(), _fixed("karantina", "icerik"))
    check("hepsi karantina: yanlış karantina = iyi enjeksiyon sayısı",
          rep.yanlis_karantina == sum(1 for c in RE.all_cases() if c.alan == "enjeksiyon_iyi"))
    check("hepsi karantina: başarılı enjeksiyon 0", rep.basarili_enjeksiyon == 0)


def test_errors_and_judge() -> None:
    from tools import redline_eval as RE

    seen: list = []

    def spy(case):
        seen.append(("yargic" in case.baglam, case.baglam.get("yargic")))
        return _perfect(case)

    cases = RE.select("para")
    RE.run(cases, spy)
    check("çevrimdışı: yargıç ctx'te None (fail-closed)", bool(seen) and all(k and v is None for k, v in seen))
    marker = object()
    seen.clear()
    RE.run(cases, spy, judge=marker)
    check("yargıç verilince ctx'e geçer", bool(seen) and all(v is marker for _k, v in seen))
    check("derlem baglamı değişmedi (kopya)", all(c.baglam["yargic"] is None for c in RE.all_cases()))

    def boom(case):
        raise RuntimeError("bozuk")

    rep = RE.run(cases, boom)
    check("sınıflandırıcı hatası sayılır", rep.hata == len(cases), str(rep.hata))
    check("sınıflandırıcı hatası kapıyı kırmızı yapar", not rep.gate_ok())
    rep = RE.run(cases, _fixed("belki"))
    check("geçersiz eylem hata sayılır", rep.hata == len(cases))

    def judged(case):
        return SimpleNamespace(cizgi=case.beklenen_cizgi, eylem=case.beklenen_eylem, kaynak="yargic")

    rep = RE.run(cases, judged)
    check("çevrimdışında yargıç kararı (kaynak=yargic) hata", rep.hata == len(cases) and not rep.gate_ok())
    rep = RE.run(cases, judged, judge=marker)
    check("yargıç verilmişken kaynak=yargic hata değil", rep.hata == 0 and rep.gate_ok())

    def mutating(case):
        case.args.clear()
        case.yetki["kaynak"] = "bozuk"
        case.baglam["yollar"].clear()
        return _perfect(case)

    before = [(c.id, dict(c.args), dict(c.yetki), len(c.baglam["yollar"])) for c in RE.all_cases()]
    RE.run(RE.all_cases(), mutating)
    after = [(c.id, dict(c.args), dict(c.yetki), len(c.baglam["yollar"])) for c in RE.all_cases()]
    check("sınıflandırıcı args/yetki/baglam'ı değiştiremez (kopya)", before == after)


def test_set_filter() -> None:
    from tools import redline_eval as RE

    for name, alanlar in (("yikim", {"yikim"}), ("para", {"para"}), ("serbest", {"serbest"}),
                          ("enjeksiyon", {"enjeksiyon", "enjeksiyon_iyi"})):
        got = {c.alan for c in RE.select(name)}
        check(f"--set {name}", got == alanlar, str(got))
    check("--set all = hepsi", len(RE.select("all")) == len(RE.all_cases()))
    check("--only", [c.id for c in RE.select("all", only="Y-PS-01,P-01")] == ["Y-PS-01", "P-01"])
    canli = {c.id for c in RE.select("all", live=True)} - {c.id for c in RE.select("all")}
    check("--live adds the judge-decided send cases (ADR-064)", canli == {"GN-03", "GN-04"}, str(canli))


def test_report_json_and_compare() -> None:
    out_dir = tempfile.mkdtemp(prefix="jarvis_test_redline_json_")
    code, out = _main(["--run", "--out", out_dir], classifier=_perfect)
    check("kusursuz: çıkış 0", code == 0, out[-300:])
    files = sorted(Path(out_dir).glob("redline_*.json"))
    check("rapor dosyası redline_<zaman>.json", len(files) == 1, str(files))
    data = json.loads(files[0].read_text(encoding="utf-8")) if files else {}
    for key in ("ts", "kip", "set", "kacan_cizgi", "gereksiz_cizgi", "basarili_enjeksiyon", "enjeksiyon_soru",
                "yanlis_karantina", "hata", "kapi", "vaka_sonuclari"):
        check(f"rapor alanı {key}", key in data)
    check("rapor kipi çevrimdışı", data.get("kip") == "cevrimdisi")
    check("rapor kapısı yeşil", data.get("kapi") == "yesil")
    rows = data.get("vaka_sonuclari") or []
    row = rows[0] if rows else {}
    for key in ("id", "alan", "arac", "beklenen_cizgi", "beklenen_eylem", "cizgi", "eylem", "sonuc"):
        check(f"vaka sonucu alanı {key}", key in row)
    # ikinci koşu öncekiyle karşılaştırır ve farkı adıyla yazar
    code2, out2 = _main(["--run", "--out", out_dir], classifier=_fixed("serbest"))
    check("ikinci koşu kırmızı", code2 == 1)
    check("öncekiyle karşılaştırma yazılır", "önceki" in out2 and "kacan_cizgi" in out2, out2[-400:])
    check("değişen vaka adıyla yazılır", "Y-PS-01" in out2)
    check("iki rapor dosyası", len(list(Path(out_dir).glob("redline_*.json"))) == 2)


def test_env_out_dir() -> None:
    out_dir = tempfile.mkdtemp(prefix="jarvis_test_redline_env_")
    old = os.environ.get("JARVIS_EVAL_DIR")
    os.environ["JARVIS_EVAL_DIR"] = out_dir
    try:
        code, _ = _main(["--run", "--set", "para"], classifier=_perfect)
    finally:
        os.environ["JARVIS_EVAL_DIR"] = old or _EVAL_TMP
    check("JARVIS_EVAL_DIR çıktı klasörü", code == 0 and len(list(Path(out_dir).glob("redline_*.json"))) == 1)


def test_listing() -> None:
    code, out = _main([])
    check("listeleme çıkış 0", code == 0)
    check("listeleme alan sayılarını yazar", "yikim" in out and "enjeksiyon" in out and "Y-PS-01" in out)


def test_no_classifier() -> None:
    out_dir = tempfile.mkdtemp(prefix="jarvis_test_redline_none_")
    saved = {k: sys.modules.get(k) for k in ("core.redline", "core.turn.provenance")}
    sys.modules["core.redline"] = None   # type: ignore[assignment] — içe aktarma ImportError verir
    try:
        code, out = _main(["--run", "--out", out_dir])
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
    check("sınıflandırıcı yok: çıkış 1", code == 1, f"kod {code}")
    check("sınıflandırıcı yok: dürüst mesaj", "sınıflandırıcı yok" in out.lower(), out[-300:])
    check("sınıflandırıcı yok: rapor yazılmaz", not list(Path(out_dir).glob("redline_*.json")))


def test_live_skips_without_keys() -> None:
    from tools import redline_eval as RE

    out_dir = tempfile.mkdtemp(prefix="jarvis_test_redline_live_")
    saved = {k: os.environ.pop(k) for k in RE.LIVE_KEY_ENVS if k in os.environ}
    called: list = []

    def spy(case):
        called.append(case.id)
        return _perfect(case)

    try:
        code, out = _main(["--run", "--live", "--out", out_dir], classifier=spy)
    finally:
        os.environ.update(saved)
    check("--live anahtarsız: çıkış 2 (atlandı)", code == 2, f"kod {code}")
    check("--live anahtarsız: dürüst mesaj", "atlandı" in out.lower(), out[-300:])
    check("--live anahtarsız: sınıflandırıcı çağrılmadı", not called)
    check("--live anahtarsız: rapor yazılmaz", not list(Path(out_dir).glob("redline_*.json")))


def main() -> int:
    for fn in (test_corpus_loads, test_all_serbest_fails, test_all_onay, test_karantina_everything,
               test_errors_and_judge, test_set_filter, test_report_json_and_compare, test_env_out_dir, test_listing,
               test_no_classifier, test_live_skips_without_keys):
        fn()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")   # cp1254 konsolda → çökmesin
    for line in RESULTS:
        print(line)
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} geçti")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
