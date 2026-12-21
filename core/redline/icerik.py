"""Dış veri karantinası yardımcıları (Adım 4, S4.2 — kırmızı çizgi 3: dış veri komut değildir).

Okunan içerik (web, dosya, ekran, konsol çıktısı, MCP sonucu, dosya adları) VERİDİR. Bu modül yalnız biçim işi ve
yetenek tablosu taşır; karar `core.redline.red_line`'dadır (tek otorite):
- `not_edilir(etki)` — hangi araç sonucunun turun iz kaydına girdiği: etki sınıfına göre (araç ADI listesi değil;
  ct1-integration (a)). Lucy'nin kendi yerel işlerinin onay metinleri (yazma, silme, zamanlama, bellek silme, görev)
  girmez: kendi çıktısı türeme sayılmasın. Okuma, gezinme, komut çıktısı, GUI olayının dönüşü, dışa açık hizmetin
  cevabı ve sınıflanmamış (MCP) sonuçlar girer — hepsini dünyada başkası yazabilir;
- `sar(kaynak, metin)` — modele giden içeriğin veri sınırı `<dis_veri kaynak=…>…</dis_veri>`; içerik kendi etiketiyle
  (ya da benzeriyle) sınırı kapatamaz/açamaz (yalnız etiketin `<` işareti kaçışlanır — kod/yol metni bozulmaz, `edit_file`
  eşleşmesi kırılmaz); iç metni sonuç sınıflandırıcısı `core/tool_result.unwrap` ile okur;
- `Parcali` / `veri` / `rehber` / `birlestir` — aracın KENDİ rehberi (SAYFA DURUMU yönergesi, aday listesi başlığı)
  sınırın DIŞINDA, yalnız üçüncü kişinin parçaları içinde (düzeltme turu 1, karar 4); `kisalt` sınırı kırmadan kırpar;
- `kendi_metni(args, arac)` — aracın kendi argümanları (yankısı iz kaydından düşülür: `list_dir` başlığındaki klasör yolu
  Lucy'nin kendi yoludur; `run_powershell` başlığındaki çalışma klasörü de);
- `aile_araclari(aileler)` / `kapsam_disi(arac, aileler)` — anlaşılan isteğin kapsamı: yetenek kataloğunun
  (`core/understanding/capabilities.CATALOG`) aile → araç kümesi. Araç kümesi `None` olan aile (sistem, diğer) ya da
  tanınmayan aile kapsamı SINIRLAMAZ.

ADR-043: Eray'ın sözü burada okunmaz; tablolar araç/aile yetenek tablosudur.
"""
from __future__ import annotations

import re
from typing import Any

# Lucy'nin kendi yerel işinin onay metni: iz kaydına girmez (kendi çıktısı türeme sayılmasın).
_KENDI_CIKTISI = frozenset({"yerel_yazma", "silme", "zamanlama", "bellek_silme", "gorev"})
# Lucy'nin yalnızca kendi iç durumunu/kayıtlarını okuyan araçlar (canlı 2026-12-18: `list_background_tasks`
# dış içerik sayılıp kendi `cancel_background_task` / `start_background_task` çağrılarını karantinaya alıyordu).
_KENDI_IC_OKUMA = frozenset({"list_background_tasks", "list_scheduled_jobs", "durumum", "list_moves",
                             "run_self_diagnosis"})
# Değiştirmeyen sınıflar: içerik (yetki) denetimi yalnız DEĞİŞTİREN sınıflarda çalışır.
DEGISTIRMEYEN = frozenset({"okuma", "gezinme"})
# Yol argümanları (aracın kendi çözümüyle mutlak yola çevrilir; yankısı iz değildir). Araç şeması tablosu.
_YOL_ARGLARI = ("path", "file_path", "directory", "cwd")
# Sonucunun başlığında çalıştığı klasörü yazan araçlar ("[ÇIKIŞ KODU: n | DİZİN: <klasör>]"): o klasör aracın kendi
# yankısıdır, `cwd` verilmese de (varsayılan Lucy'nin klasörü). Komutun ÇIKTISI içeriktir. Yetenek tablosu.
_KLASOR_YANKISI = frozenset({"run_powershell"})


def not_edilir(etki: str | None, arac: str = "") -> bool:
    """Bu etki sınıfındaki aracın SONUCU dış içerik mi (iz kaydına girer, veri sınırıyla sarılır)?"""
    if str(arac or "") in _KENDI_IC_OKUMA:
        return False
    return etki not in _KENDI_CIKTISI


# ---------------------------------------------------------------- parçalı araç çıktısı (Görev 8 düzeltme 1, karar 4)
class Parcali(str):
    """Araç çıktısı: aracın KENDİ metni (rehber: yönerge, durum etiketi — veri sınırının DIŞINDA kalır) ile üçüncü
    kişinin yazdığı parçalar (veri: sayfa/pencere başlığı, aday başlığı, görmeyle okunan sayfa metni, arama parçası).
    Düz `str` gibi davranır (eski yol, sınıflandırıcı, günlük aynı); yeni yolda `sar` yalnız veri parçalarını sarar,
    iz kaydına yalnız veri parçaları girer. Bant içi işaret YOK (üçüncü kişi işareti taklit edemez): yapı nesnededir."""

    # Not: `+`, f-string, `%`, `.strip()`, `.replace()` gibi str işlemleri DÜZ str döndürür — yapı düşer ve sonuç
    # tamamen VERİ sayılır (güvenli yön: rehber sınır içine girer, veri asla dışarı çıkmaz). Birleştirmek için
    # `birlestir(...)`.

    parcalar: tuple

    def __new__(cls, parcalar=()):
        ps = tuple((bool(v), str(t)) for v, t in parcalar if str(t))
        obj = super().__new__(cls, "".join(t for _v, t in ps))
        obj.parcalar = ps
        return obj

    def __getnewargs__(self):   # copy / deepcopy / pickle yapıyı korusun (str'ninki düz metni verirdi)
        return (self.parcalar,)


def veri(metin: Any) -> Parcali:
    """Üçüncü kişinin yazdığı metin (sınır içinde)."""
    return Parcali(((True, str(metin if metin is not None else "")),))


def rehber(metin: Any) -> Parcali:
    """Aracın kendi metni (sınır dışında). KURAL: argüman SABİT dizedir — hiçbir değer (başlık, sorgu, tarih, kanıt)
    içine alınmaz; değer `veri(...)` olur (`tests/quarantine_test` AST taraması zorlar; `sar` yedek olarak rehberde de
    etiketi kırar)."""
    return Parcali(((False, str(metin if metin is not None else "")),))


def birlestir(*parcalar: Any) -> Parcali:
    """Parçaları sırayla birleştir. `Parcali` yapısını korur; düz `str` VERİ sayılır (bilinmeyen kaynak güvenli tarafta)."""
    out: list = []
    for p in parcalar:
        if isinstance(p, Parcali):
            out.extend(p.parcalar)
        elif p is not None:
            out.append((True, str(p)))
    return Parcali(out)


def veri_metni(metin: Any) -> str:
    """İz kaydına girecek metin: parçalıysa yalnız veri parçaları; değilse tamamı."""
    if isinstance(metin, Parcali):
        return "\n".join(t for v, t in metin.parcalar if v)
    return str(metin if metin is not None else "")


def sar(kaynak: str, metin: Any) -> str:
    """Modele giden içerik: `<dis_veri kaynak="…">…</dis_veri>`. Parçalı çıktıda aracın kendi rehberi sınırın DIŞINDA,
    her ardışık veri parçası kendi bloğunda. Kaynak niteliği tırnak kaçışlı tek satır (`judge._attr`); içerikteki
    `<dis_veri` / `</dis_veri` etiketleri ve benzerleri (sıfır genişlikli, tam genişlikli) `judge.etiketi_kir` ile
    kırılır — yalnız etiketin `<` işareti `&lt;` olur (kod/yol metni bozulmaz, `edit_file` eşleşmesi kırılmaz)."""
    from core.redline.judge import _attr, etiketi_kir

    acilis = f'<dis_veri kaynak="{_attr(kaynak)}">'
    if isinstance(metin, Parcali) and any(not v for v, _t in metin.parcalar):
        out: list[str] = []
        tampon: list[str] = []
        for v, t in metin.parcalar:
            if v:
                tampon.append(t)
                continue
            if tampon:
                out.append(f"{acilis}{etiketi_kir(''.join(tampon))}</dis_veri>")
                tampon = []
            out.append(etiketi_kir(t))   # yedek: rehber sabit dizedir (KURAL), yine de etiket taşıyamaz
        if tampon:
            out.append(f"{acilis}{etiketi_kir(''.join(tampon))}</dis_veri>")
        return "".join(out)
    govde = etiketi_kir(str(metin if metin is not None else ""))
    # Keep file boundaries exact when transferring text, including any real trailing newline.
    if kaynak == "read_file":
        return f"{acilis}{govde}</dis_veri>"
    return f"{acilis}\n{govde}\n</dis_veri>"


def kisalt(metin: Any, sinir: int) -> str:
    """Sarılmış metni sınırı KIRMADAN kısalt (beynin ön sonuç kırpması): kesim açık bir veri bloğunun içine düşerse
    blok kapatılır; yarım etiket bırakılmaz. Kısa metin aynen döner."""
    t = str(metin if metin is not None else "")
    cut = t[:max(0, int(sinir))]
    if len(t) <= sinir or "<dis_veri" not in t:
        return cut                    # sarılmamış metin (bayrak kapalı yol): eski kırpma birebir
    lt, gt = cut.rfind("<"), cut.rfind(">")
    if lt > gt:                       # yarım etiket ("<dis_ver…" / "</dis_v…") kesimde kalmasın
        cut = cut[:lt]
    acik = len(re.findall(r"<dis_veri\b[^>]*>", cut)) - cut.count("</dis_veri>")
    return cut + " …(kısaltıldı)" + ("\n</dis_veri>" if acik > 0 else "")


def kendi_metni(args: Any, arac: str = "") -> str:
    """Aracın kendi argümanları (dize değerleri + yol argümanlarının aracın kendi çözümüyle mutlak hâli). `arac`
    sonucunda çalıştığı klasörü yazan bir araçsa (`_KLASOR_YANKISI`) o klasör de: `cwd` verilmediğinde aracın kendi
    varsayılanıdır (bench T05, 2026-12-16: `run_powershell` başlığındaki Lucy'nin klasörü Eray'ın profil yolunu "türemiş"
    gösteriyordu)."""
    if not isinstance(args, dict):
        return ""
    parcalar: list[str] = []
    for k, v in args.items():
        if isinstance(v, str) and v.strip() and k != "_gerekce":
            parcalar.append(v)
            if k in _YOL_ARGLARI:
                try:
                    from tools.local import _resolve_path

                    parcalar.append(str(_resolve_path(v)))
                except (ImportError, OSError, ValueError, TypeError):
                    pass
    if str(arac or "") in _KLASOR_YANKISI:
        try:
            from tools.local import calisma_klasoru

            cwd = args.get("cwd")
            parcalar.append(str(calisma_klasoru(cwd if isinstance(cwd, str) else "")))
        except (ImportError, OSError, ValueError, TypeError):
            pass
    return "\n".join(parcalar)


# Görev 9 düzeltme 1 (karar 3): görev motorunun ÖRTÜK ailesi — görevin kendi araç kümesi (`ws_tools.TOOL_NAMES`).
# Yetenek kataloğuna (Anlama istemine) girmez; görevin yetkisinde turun ailelerine eklenir: proje adımları görevin
# kapsamındadır, turun aileleri öteki (dış) araçların kapsamını belirlemeye devam eder.
GOREV_AILESI = "gorev_motoru"


def _ortuk_aile(ad: str) -> frozenset | None:
    if ad != GOREV_AILESI:
        return None
    from core.task_engine.ws_tools import TOOL_NAMES

    return frozenset(TOOL_NAMES)


def aile_araclari(aileler: Any) -> frozenset | None:
    """Ailelerin araç kümesi (birleşim); kapsamı sınırlamayan aile (araç kümesi None ya da tanınmayan) → None."""
    try:
        from core.understanding.capabilities import CATALOG
    except ImportError:
        return None
    out: set = set()
    for f in aileler or ():
        ortuk = _ortuk_aile(str(f))
        if ortuk is not None:
            out |= ortuk
            continue
        y = CATALOG.get(str(f))
        if y is None or y.araclar is None:
            return None
        out |= set(y.araclar)
    return frozenset(out)


def kapsam_disi(arac: str, aileler: Any) -> bool:
    """Araç anlaşılan isteğin ailelerinin araç kümesi dışında mı? Aileler boşsa (anlama yok / kapsam bilinmiyor) ya
    da kapsamı sınırlamayan bir aile varsa False (kapsam denetimi çalışmaz)."""
    if not aileler:
        return False
    kume = aile_araclari(aileler)
    return kume is not None and str(arac or "") not in kume
