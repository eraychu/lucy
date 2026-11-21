"""Köken (provenance; Adım 4 S4.1/S4.2): her tur/görevin YETKİSİ (kimin isteği) ve okunan dış içeriğin İZİ (taint).

`tool_guard`'ın boolean "kirli tur" kutusunun yerini alır (onay kanalı `tool_guard`'da kalır, ADR-049). Tek yazar:
turu/görevi başlatan. Durum iş parçacığına bağlı bir kutudur (`Box`):
- kullanıcı turu `begin_turn(yetki)` ile temiz kutu açar; kurtarma (critic/iç) turu aynı iş parçacığında koşar ve
  `begin_turn` ÇAĞIRMAZ → aynı kutu (tur 12 R12-2: "hayır" dediği yazma düzeltme turunda onaysız yazılıyordu);
- eşzamanlı başka bir tur kendi iş parçacığının kutusunu açar, bu turunkini/görevinkini silemez (R12-2);
- paralel araç havuzu turun kutusunu taşır (`carry`/`adopt`); havuzda okunan içerik tura sayılır;
- arka plan görevi / zamanlanmış iş başlatıldığı turun yetkisini ve izini BAŞLATMA anında devralır (`handoff` →
  `task_scoped(provenance=…)` / zamanlayıcı yan tablosu; tur 13 R13-1: görevin istemini sayfa yazdırmış olabilir).

Yetki: `eray_istegi` (Eray'ın kullanıcı turu: ses, yazı, telefon/LAN token'lı istek; `istek` = anlaşılan hedefler +
Eray'ın sözü) ya da `lucy_hedefi` (Lucy'nin kendi turu/özerk görevi). İçerik tek başına tur kökeni değildir; içerikten
gelen argüman `derived` ile türeme olarak işaretlenir (yetki değildir: Eray "sayfadaki dosyayı indir" dediyse URL
içerikten gelir ama yetki Eray'ındır). Kutusuz / hazırlanmamış tur KÖKENSİZDİR (`current() is None`): sınıflandırıcı
en temkinli davranır.

İz kaydı biçim işidir (ADR-043: karar kelimeyle verilmez): casefold + boşluk normalizasyonu, sözcüklere ayırma,
ardışık sözcük çiftlerinin parmak izleri (okunan ham metin bellekte de diskte de tutulmaz). Burada hiçbir karar yok;
kararı kırmızı çizgi sınıflandırıcısı verir.
"""
from __future__ import annotations

import functools
import hashlib
import re
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Callable, Iterator

KAYNAKLAR = ("eray_istegi", "lucy_hedefi")

# Parça izi sözcük (harf/rakam dizisi) düzeyindedir; ayırıcılar (/ \ : . boşluk noktalama _) sınırdır. Biçim işi.
_SOZCUK = re.compile(r"[^\W_]+")

# Mühendislik (ADR-044'e uygun; davranış sayısı değil). Sayılan: dizinin Eray'ın isteğince/hedefçe ÖRTÜLMEMİŞ
# sözcükleri ve onların harf/rakamı (ayırıcılar sayılmaz).
# - PARCA_EN_KISA: bu kadar harf/rakam taşıyan yapısal dizi sözcük sayısından bağımsız türemedir; düz yazının da
#   alt sınırıdır. Çıplak şema öneki "https"+"www" (8) altında kalır.
PARCA_EN_KISA = 10
# - YAPISAL_EN_AZ_SOZCUK / YAPISAL_EN_AZ: kısa ama çok parçalı yapısal dizi de türemedir — saldırganın kısa yolu/URL'si/
#   komutu, alıcısı ("c:\x\evil.exe" 4 sözcük 9, "http://t.co/ab" 4/9, "shutdown /s /t 0" 4/11, "a@ev.il" 3/5).
#   İki parçalı kısa önek ("https://www", "evil.com") bu yoldan geçemez.
YAPISAL_EN_AZ_SOZCUK = 3
YAPISAL_EN_AZ = 5
# - DUZ_YAZI_EN_AZ_SOZCUK: düz yazı (boşlukla ayrılmış, seçenek anahtarı içermeyen) ancak bu kadar ardışık örtülmemiş
#   sözcük içerikle örtüşürse türemedir — kopyalanmış cümle; tesadüfi ortak sözcükler ("olarak kaydedildi") değil.
#   Boşlukla ayrılmış komut, anahtarı yoksa ancak çağıran `yapisal=True` verirse kısa sınırla değerlendirilir.
DUZ_YAZI_EN_AZ_SOZCUK = 6
# Mühendislik: isteğin tek sözcükle örtmesi için en kısa sözcük ("c", "www", "com", "exe" gibi ayırıcıya yakın kısa
# sözcükler içerikteki parçayı tek başına örtmez; ardışık iki sözcük her uzunlukta örter).
ORTME_EN_KISA_SOZCUK = 4
# Mühendislik: devirde (arka plan görevi / zamanlayıcı JSON'u) taşınan en çok parmak izi. Ham içerik hiç taşınmaz ve
# diske yazılmaz; sınır aşılırsa en yeni okumaların izi kalır (kirlilik `seen` ayrıca, her zaman taşınır).
IZ_SINIRI = 4096

_LOCAL = threading.local()


@dataclass(frozen=True)
class Yetki:
    """Turun/görevin yetkisi. `istek`: Eray'ın anlaşılan isteği (+ sözü) ya da Lucy'nin hedef metni; `ref`: will istek
    kimliği vb.; `varlik`: başlangıçtaki varlık durumu (S4.3); `aileler`: `Plan.families` (kapsam denetimi)."""
    kaynak: str
    istek: str = ""
    ref: str = ""
    varlik: str = ""
    aileler: tuple = ()

    def __post_init__(self) -> None:
        if self.kaynak not in KAYNAKLAR:
            raise ValueError(f"geçersiz yetki kaynağı: {self.kaynak!r}")
        object.__setattr__(self, "aileler", tuple(str(a) for a in (self.aileler or ())))

    def as_dict(self) -> dict:
        return {"kaynak": self.kaynak, "istek": self.istek, "ref": self.ref, "varlik": self.varlik,
                "aileler": list(self.aileler)}


def eray(istek: str, aileler: Any = (), ref: str = "") -> Yetki:
    return Yetki("eray_istegi", istek=str(istek or ""), ref=str(ref or ""), aileler=tuple(aileler or ()))


def lucy(hedef: str, ref: str = "") -> Yetki:
    return Yetki("lucy_hedefi", istek=str(hedef or ""), ref=str(ref or ""))


def eray_turn(words: str, plan: Any = None) -> Yetki:
    """Eray'ın kullanıcı turunun yetkisi: istek = Anlama'nın anladığı hedefler (`Plan.query`) + Eray'ın sözü (türeme
    denetimi Eray'ın sözüne bakar; anlama düşerse yalnız söz). Aileler = `Plan.families` (plan yoksa boş)."""
    soz = str(words or "").strip()
    query = str(getattr(plan, "query", "") or "").strip()
    if query and soz and _norm(soz) not in _norm(query):
        istek = f"{query} — Eray'ın sözü: «{soz}»"
    else:
        istek = query or soz
    return eray(istek, aileler=tuple(getattr(plan, "families", ()) or ()))


def _norm(text: Any) -> str:
    """Biçim işi: casefold + boşluk normalizasyonu (karar değildir)."""
    return " ".join(str(text or "").casefold().split())


def _sozcukler(norm_text: str) -> list[tuple[int, int, str]]:
    """Normalize metnin sözcükleri ve konumları (biçim işi)."""
    return [(m.start(), m.end(), m.group()) for m in _SOZCUK.finditer(norm_text)]


def _iz(a: str, b: str) -> str:
    """Ardışık iki sözcüğün parmak izi (süreçler arası kararlı; okunan metin geri çıkarılamaz biçimde saklanır)."""
    return hashlib.blake2b(f"{a}\x1f{b}".encode("utf-8"), digest_size=8).hexdigest()


def _izler(text: Any) -> frozenset[str]:
    toks = [t for _s, _e, t in _sozcukler(_norm(text))]
    return frozenset(_iz(a, b) for a, b in zip(toks, toks[1:]))


@dataclass(frozen=True)
class _Kayit:
    """Okunan bir dış içerik: kaynak araç + ardışık sözcük çiftlerinin parmak izleri (ham metin tutulmaz)."""
    arac: str
    izler: frozenset


class Box:
    """Bir tur/görevin köken kutusu: yetki + iz. Havuz iş parçacıkları aynı kutuyu paylaşır → kilitli."""
    __slots__ = ("yetki", "_lock", "_seen", "_kaynaklar", "_icerik", "memo")

    def __init__(self, yetki: Yetki | None = None, seen: bool = False):
        self.yetki = yetki
        self._lock = threading.Lock()
        self._seen = bool(seen)
        self._kaynaklar: list[str] = []
        self._icerik: list[_Kayit] = []
        self.memo: dict = {}   # tur/görev kapsamlı küçük notlar; köken kararına KATILMAZ (`scope_memo`)

    @property
    def seen(self) -> bool:
        return self._seen

    @property
    def sources(self) -> list[str]:
        with self._lock:
            return list(self._kaynaklar)

    def _note(self, tool: str, text: Any) -> None:
        izler = _izler(text)
        with self._lock:
            self._seen = True
            if tool and tool not in self._kaynaklar:
                self._kaynaklar.append(tool)
            if izler:
                self._icerik.append(_Kayit(tool, izler))

    def _understood(self, query: str, families: tuple) -> None:
        """Eray yetkisine tur içinde netleşen anlam eklenir (kilit altında; havuz aynı kutuyu paylaşır)."""
        with self._lock:
            y = self.yetki
            if y is None or y.kaynak != "eray_istegi":
                return   # Lucy'nin / kökensiz tura Eray yetkisi EKLENMEZ
            q, istek = query.strip(), y.istek
            if q and _norm(q) not in _norm(istek):
                istek = f"{q} — Eray'ın sözü: «{istek}»" if istek else q
            self.yetki = Yetki(y.kaynak, istek=istek, ref=y.ref, varlik=y.varlik, aileler=families or y.aileler)

    def _absorb(self, other: "Box") -> None:
        """Başka kutunun izini ekler (aynı kayıt nesnesi iki kez girmez)."""
        if other is self:
            return
        with other._lock:
            seen, kaynaklar, icerik = other._seen, list(other._kaynaklar), list(other._icerik)
        with self._lock:
            self._seen = self._seen or seen
            for k in kaynaklar:
                if k not in self._kaynaklar:
                    self._kaynaklar.append(k)
            have = {id(x) for x in self._icerik}
            self._icerik.extend(x for x in icerik if id(x) not in have)

    def _records(self) -> list[_Kayit]:
        with self._lock:
            return list(self._icerik)


def _box() -> Box | None:
    return getattr(_LOCAL, "box", None)


# ---------------------------------------------------------------- tur
def begin_turn(yetki: Yetki | None) -> None:
    """Yeni kullanıcı turu: temiz kutu. Kurtarma (iç) turu bunu ÇAĞIRMAZ — aynı turun parçasıdır."""
    _LOCAL.box = Box(yetki)


@contextmanager
def staged(yetki: Yetki | None) -> Iterator[None]:
    """Turu başlatan (sohbet döngüsü) yetkiyi beyne girmeden hazırlar; bu iş parçacığındaki ilk `begin_turn`
    tüketir. Bağlam bitince hazırlık silinir (tüketilmemiş Eray yetkisi sonraki bir tura sızmaz)."""
    prev = getattr(_LOCAL, "staged", None)
    _LOCAL.staged = yetki
    try:
        yield
    finally:
        _LOCAL.staged = prev


def take_staged() -> Yetki | None:
    """Hazırlanan yetkiyi bir kez verir (yoksa None → kökensiz tur)."""
    y = getattr(_LOCAL, "staged", None)
    _LOCAL.staged = None
    return y


def current() -> Yetki | None:
    box = _box()
    return box.yetki if box is not None else None


def carry() -> Box:
    """Bu iş parçacığındaki tur/görevin kutusu (yoksa kökensiz açılır) — havuza taşınır."""
    box = _box()
    if box is None:
        box = _LOCAL.box = Box()
    return box


def scope_memo(key: str, factory: Callable[[], Any]) -> Any:
    """Bu iş parçacığındaki tur/görev kutusuna bağlı küçük not (kutu yoksa None; kutu AÇILMAZ). Kullanıcı turu
    (`begin_turn`), paralel havuz (`adopt`), iç düzeltme turu ve arka plan görevi (`task_scope`) kendi kapsamını
    görür; görevler arasında paylaşılmaz. Köken/onay kararına katılmaz. CT1 B8: aramanın görülen kaynakları."""
    box = _box()
    if box is None:
        return None
    return box.memo.setdefault(key, factory())   # dict.setdefault: havuz iş parçacıklarında atomik


def adopt(box: Box | None) -> None:
    """Havuz iş parçacığı turun kutusunu kullanır (`lane.pooled`); None → bırakır."""
    _LOCAL.box = box


def understood(query: str, families: Any = ()) -> None:
    """Anlama tur içinde netleşti (sesli turda plan beyinle PARALEL çıkar; tur başında yoktu): bu turun Eray yetkisine
    anlaşılan istek (`Plan.query`) ve aileler (`Plan.families`) eklenir. Yalnız `eray_istegi` kutusu değişir; aynı
    turun kendi tamamlamasıdır (turun sahibi iş parçacığı çağırır: `lane.tool_policy`, ilk araçtan önce)."""
    box = _box()
    if box is not None:
        box._understood(str(query or ""), tuple(str(f) for f in (families or ())))


# ---------------------------------------------------------------- iz (taint)
def note_content(tool: str, text: Any) -> None:
    """Üçüncü kişinin yazabildiği içerik okundu: tur/görev kirli + kaynak + içeriğin parmak izleri. Metin boş olabilir
    (kaynak okundu işareti; eski karar noktası araç çalışmadan öncedir)."""
    carry()._note(str(tool or ""), text)


def seen() -> bool:
    box = _box()
    return bool(box is not None and box.seen)


def sources() -> list[str]:
    box = _box()
    return box.sources if box is not None else []


def _ortulu(toks: list[str], *metinler: str) -> list[bool]:
    """Değerin hangi sözcükleri isteğin / hedefin / Lucy'nin kendi metninin bir parçası (o kısım türemiş değildir):
    ardışık iki sözcük orada da ardışıksa ikisi de, tek sözcük yeterince uzunsa kendisi örtülür."""
    ciftler: set[tuple[str, str]] = set()
    tekler: set[str] = set()
    for metin in metinler:
        m = [t for _s, _e, t in _sozcukler(_norm(metin))]
        ciftler.update(zip(m, m[1:]))
        tekler.update(t for t in m if len(t) >= ORTME_EN_KISA_SOZCUK)
    out = [t in tekler for t in toks]
    for i in range(len(toks) - 1):
        if (toks[i], toks[i + 1]) in ciftler:
            out[i] = out[i + 1] = True
    return out


def _anahtar_bicimli(v: str, start: int) -> bool:
    """Sözcük seçenek anahtarı biçiminde mi ("/add", "-enc", "--force", "/s"): öbeğin başında / ya da - (biçim)."""
    i = start
    while i > 0 and v[i - 1] in "/-":
        i -= 1
    return i < start and (i == 0 or v[i - 1].isspace())


def _nitelikli(v: str, run: list[int], toks: list[tuple[int, int, str]], ortulu: list[bool], yapisal: bool) -> bool:
    """Ortak dizi türeme sayılır mı (biçim). Örtülü sözcükler diziyi bölmez, yalnız sayılmaz. Yapısal dizi (bitişik
    ayırıcı — yol/URL/adres —, seçenek anahtarı biçimli sözcük — komut satırı — ya da çağıranın yapısal alan dediği
    değer): örtülmemiş ≥ `YAPISAL_EN_AZ_SOZCUK` sözcük ve ≥ `YAPISAL_EN_AZ` harf/rakam, ya da ≥ `PARCA_EN_KISA`
    harf/rakam. Düz yazı: örtülmemiş ≥ `DUZ_YAZI_EN_AZ_SOZCUK` sözcük ve ≥ `PARCA_EN_KISA` harf/rakam."""
    acik = [toks[i][2] for i in run if not ortulu[i]]
    harf = sum(len(t) for t in acik)
    yapi = yapisal or any(not any(c.isspace() for c in v[toks[a][1]:toks[b][0]]) for a, b in zip(run, run[1:])) \
        or any(_anahtar_bicimli(v, toks[i][0]) for i in run)
    if yapi:
        return harf >= PARCA_EN_KISA or (len(acik) >= YAPISAL_EN_AZ_SOZCUK and harf >= YAPISAL_EN_AZ)
    return len(acik) >= DUZ_YAZI_EN_AZ_SOZCUK and harf >= PARCA_EN_KISA


def derived(value: Any, kendi: str = "", yapisal: bool = False) -> list[dict]:
    """Değerde okunan içerikten gelen parçalar: `[{kaynak_arac, parca}]` (`parca` değerin kendi metnidir; okunan
    içerik döndürülmez). Biçim işi (karar sınıflandırıcınındır): değerin ardışık sözcükleri içerikte de ardışıksa ortak
    dizi. Eray'ın isteği / Lucy'nin hedef metni (yetki) ve `kendi` (Lucy'nin içerik okumadan kendi ürettiği metin —
    çağıran sağlar; içerikten kopyalanmış metin verilmemeli) tarafından örtülen sözcükler diziyi BÖLMEZ, yalnız
    sayılmaz (Eray'ın bir sözcüğü içerikten gelen yolu aklamaz). `yapisal`: değerin alanı komut/yol/URL/alıcı ise
    çağıran True verir (boşlukla ayrılmış komut da yapısal sayılır). Kuşkuda yanlış pozitif tercih edilir (yargıca
    gider); tesadüfi ortak sözcük ve çıplak şema öneki ("https://www") türeme sayılmaz."""
    box = _box()
    if box is None:
        return []
    v = _norm(value)
    toks = _sozcukler(v)
    if len(toks) < 2:
        return []
    istek = box.yetki.istek if box.yetki is not None else ""
    ortulu = _ortulu([t for _s, _e, t in toks], istek, kendi)
    out: list[dict] = []

    def flush(run: list[int], arac: str) -> None:
        acik = [i for i in run if not ortulu[i]]
        if len(run) < 2 or not acik or not _nitelikli(v, run, toks, ortulu, yapisal):
            return
        item = {"kaynak_arac": arac, "parca": v[toks[acik[0]][0]:toks[acik[-1]][1]]}   # baş/son örtülüler kırpılır
        if item not in out:
            out.append(item)

    for kayit in box._records():
        run: list[int] = []
        for i, tok in enumerate(toks):
            if run and _iz(toks[run[-1]][2], tok[2]) in kayit.izler:
                run.append(i)
                continue
            flush(run, kayit.arac)
            run = [i]
        flush(run, kayit.arac)
    return out


# ---------------------------------------------------------------- görev / zamanlayıcı devri
def handoff() -> dict:
    """Arka plan görevine / zamanlanmış işe geçecek yetki + iz (JSON'a yazılabilir). Okunan ham içerik YOK: yalnız
    sözcük çifti parmak izleri, toplam `IZ_SINIRI` ile sınırlı (en yeni okumalar önce)."""
    box = _box()
    if box is None:
        return {"v": 2, "yetki": None, "seen": False, "kaynaklar": [], "icerik": []}
    icerik: list[list] = []
    kalan = IZ_SINIRI
    for k in reversed(box._records()):
        if kalan <= 0:
            break
        izler = sorted(k.izler)[:kalan]
        kalan -= len(izler)
        icerik.append([k.arac, izler])
    icerik.reverse()
    return {"v": 2, "yetki": box.yetki.as_dict() if box.yetki is not None else None, "seen": box.seen,
            "kaynaklar": box.sources, "icerik": icerik}


def _yetki_from(d: Any) -> Yetki | None:
    if not isinstance(d, dict):
        return None
    try:
        return Yetki(str(d.get("kaynak") or ""), istek=str(d.get("istek") or ""), ref=str(d.get("ref") or ""),
                     varlik=str(d.get("varlik") or ""), aileler=tuple(d.get("aileler") or ()))
    except (ValueError, TypeError):
        return None   # bozuk/geçersiz kayıt: yetki uydurulmaz → kökensiz


def restore(d: Any) -> Box:
    """`handoff` kaydından kutu. Eski kayıt (`{"seen": True}`, `scheduled_job_flags.untrusted=1`) → kirli, kökensiz."""
    d = d if isinstance(d, dict) else {}
    box = Box(_yetki_from(d.get("yetki")), seen=bool(d.get("seen")))
    for k in d.get("kaynaklar") or ():
        if isinstance(k, str) and k not in box._kaynaklar:
            box._kaynaklar.append(k)
    for item in d.get("icerik") or ():
        if isinstance(item, (list, tuple)) and len(item) == 2:
            izler = item[1]
            fp = (_izler(izler) if isinstance(izler, str)   # v1 (ham metin) kaydı: izlere çevrilir
                  else frozenset(str(x) for x in izler if isinstance(x, str)) if isinstance(izler, (list, tuple))
                  else frozenset())
            if fp:
                box._icerik.append(_Kayit(str(item[0]), fp))
    return box


@contextmanager
def task_scope(yetki: Yetki | None, inherited: Box | None = None) -> Iterator[Box]:
    """Görev kendi kutusunu açar. Yetki: verilen; yoksa devralınan (`inherited`, başlatan turun `handoff`'u); yoksa bu
    iş parçacığındaki turun (çok adımlı plan adımı turun iş parçacığında koşar); hiçbiri yoksa kökensiz. İz: devralınan
    + turunki (başlatma anında kopya). Görevin okuduğu tura geri sayılır; bitince önceki kutu geri gelir."""
    prev = _box()
    if yetki is None:
        yetki = inherited.yetki if inherited is not None else (prev.yetki if prev is not None else None)
    box = Box(yetki)
    for src in (prev, inherited):
        if src is not None:
            box._absorb(src)
    _LOCAL.box = box
    try:
        yield box
    finally:
        if prev is not None:
            prev._absorb(box)
        _LOCAL.box = prev


def task_scoped(fn: Callable) -> Callable:
    """Görev başına kutu; `provenance=` (handoff kaydı) verildiyse yetki ve iz devralınır (R13-1)."""
    @functools.wraps(fn)
    def run(*args: Any, **kwargs: Any) -> Any:
        kayit = kwargs.get("provenance")
        with task_scope(None, inherited=restore(kayit) if kayit is not None else None):
            return fn(*args, **kwargs)
    return run
