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
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Callable, Iterator

KAYNAKLAR = ("eray_istegi", "lucy_hedefi")

# Parça izi sözcük (harf/rakam dizisi) düzeyindedir; ayırıcılar (/ \ : . boşluk noktalama _) sınırdır. Biçim işi.
_SOZCUK = re.compile(r"[^\W_]+")
# Rakam sözcüğü (ISO saat ayırıcısı "23t14" dahil) ve IPv4 biçimi: tarih/saat dizisi türeme sayılmaz (biçim işi).
_SAYISAL = re.compile(r"\d+(?:t\d+)?")
_IPV4 = re.compile(r"\d+\.\d+\.\d+\.\d+")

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
    # 6m (F5a): the door the words came in by — "ses" (his voice), "qt" (typed in Lucy's own window) or "http" (anything
    # that arrived by HTTP/WS, API token or not). "" = unknown / not a user turn. An "http" request never lifts the
    # core-write protection (`core/redline`), whatever it claims to be.
    kanal: str = ""

    def __post_init__(self) -> None:
        if self.kaynak not in KAYNAKLAR:
            raise ValueError(f"geçersiz yetki kaynağı: {self.kaynak!r}")
        object.__setattr__(self, "aileler", tuple(str(a) for a in (self.aileler or ())))

    def as_dict(self) -> dict:
        d = {"kaynak": self.kaynak, "istek": self.istek, "ref": self.ref, "varlik": self.varlik,
             "aileler": list(self.aileler)}
        if self.kanal:
            d["kanal"] = self.kanal
        return d


def eray(istek: str, aileler: Any = (), ref: str = "", kanal: str = "") -> Yetki:
    return Yetki("eray_istegi", istek=str(istek or ""), ref=str(ref or ""), aileler=tuple(aileler or ()),
                 kanal=str(kanal or ""))


def lucy(hedef: str, ref: str = "") -> Yetki:
    return Yetki("lucy_hedefi", istek=str(hedef or ""), ref=str(ref or ""))


_DOOR_RANK = {"http": 2, "qt": 1}   # strictness of a door ("ses" / "" = 0); the ONE place the order http > qt > ses lives


def stricter(a: str, b: str) -> str:
    """The stricter of two doors (http > qt > ses). An unknown door ranks like "ses"; a tie keeps `a`."""
    return b if _DOOR_RANK.get(b or "", 0) > _DOOR_RANK.get(a or "", 0) else a


def _kanal_of(words: str) -> str:
    """The door this user turn's text came in by (`perception/remote_input.channel_of`): "ses" | "qt" | "http". An error in
    the lookup answers "http" — an unreadable registry must never upgrade a request to Eray's own channel."""
    try:
        from perception import remote_input

        return remote_input.channel_of(words)
    except Exception:  # noqa: BLE001
        return "http"


def eray_turn(words: str, plan: Any = None, kanal: str | None = None) -> Yetki:
    """Eray'ın kullanıcı turunun yetkisi: istek = Anlama'nın anladığı hedefler (`Plan.query`) + Eray'ın sözü (türeme
    denetimi Eray'ın sözüne bakar; anlama düşerse yalnız söz). Aileler = `Plan.families` (plan yoksa boş)."""
    soz = str(words or "").strip()
    query = str(getattr(plan, "query", "") or "").strip()
    if query and soz and _norm(soz) not in _norm(query):
        istek = f"{query} — Eray'ın sözü: «{soz}»"
    else:
        istek = query or soz
    return eray(istek, aileler=tuple(getattr(plan, "families", ()) or ()),
                kanal=_kanal_of(soz) if kanal is None else kanal)


def _norm(text: Any) -> str:
    """Biçim işi: NFKC + casefold + boşluk normalizasyonu (karar değildir). Casefold'dan SONRA birleşen işaretler (Mn)
    ve biçim karakterleri (Cf: sıfır genişlikli boşluk vb.) atılır: Türkçe "İ".casefold() = "i" + U+0307 sözcüğü
    bölüyordu, büyük harfli içeriğin küçük harfli kopyası türemeden kaçabiliyordu (Görev 8 düzeltme 1); tam genişlikli
    harfler NFKC ile düz harfe iner. Ön birleşik Türkçe harfler (ş, ğ, ç, ö, ü) olduğu gibi kalır."""
    s = unicodedata.normalize("NFKC", str(text or "")).casefold()
    s = "".join(ch for ch in s if unicodedata.category(ch) not in ("Mn", "Cf"))
    return " ".join(s.split())


def _sozcukler(norm_text: str) -> list[tuple[int, int, str]]:
    """Normalize metnin sözcükleri ve konumları (biçim işi)."""
    return [(m.start(), m.end(), m.group()) for m in _SOZCUK.finditer(norm_text)]


def _iz(a: str, b: str) -> str:
    """Ardışık iki sözcüğün parmak izi (süreçler arası kararlı; okunan metin geri çıkarılamaz biçimde saklanır)."""
    return hashlib.blake2b(f"{a}\x1f{b}".encode("utf-8"), digest_size=8).hexdigest()


def _izler(text: Any) -> frozenset[str]:
    toks = [t for _s, _e, t in _sozcukler(_norm(text))]
    return frozenset(_iz(a, b) for a, b in zip(toks, toks[1:]))


def _leans_on_overheard(query: str, istek: str) -> bool:
    """Does the understanding's reading (`Plan.query`) carry a word pair that only an OVERHEARD sentence holds (words
    the microphone heard that were not said to Lucy, `core/understanding/overheard`; they are in the understanding's
    context since 2026-12-08) and Eray's own words of this turn do not? Then the reading is NOT added to his request:
    an argument built from those words stays uncovered, so `derived` reports it and the judge weighs it like any other
    third-party content (security review 8, finding 1: a TV's "send Ahmet the message X" followed by Eray's vague
    "yap şunu" must not arrive as Eray's own request). Format work on word pairs; decides nothing about meaning."""
    try:
        from core.understanding import overheard

        heard = overheard.texts()
    except (ImportError, AttributeError, TypeError, ValueError, OSError):
        return False
    if not heard:
        return False
    foreign: set = set()
    for line in heard.splitlines():
        foreign |= _izler(line)
    foreign -= _izler(istek)
    return bool(foreign & _izler(query))


@dataclass(frozen=True)
class _Kayit:
    """Okunan bir dış içerik: kaynak araç + ardışık sözcük çiftlerinin parmak izleri (ham metin tutulmaz)."""
    arac: str
    izler: frozenset


class Box:
    """Bir tur/görevin köken kutusu: yetki + iz. Havuz iş parçacıkları aynı kutuyu paylaşır → kilitli."""
    __slots__ = ("yetki", "_lock", "_seen", "_kaynaklar", "_icerik", "memo", "_tasinan", "_opak", "_kapsam_bilinmez",
                 "_kendi_isler", "_belirsiz")

    def __init__(self, yetki: Yetki | None = None, seen: bool = False):
        self.yetki = yetki
        self._lock = threading.Lock()
        self._seen = bool(seen)
        self._kaynaklar: list[str] = []
        self._icerik: list[_Kayit] = []
        self.memo: dict = {}   # tur/görev kapsamlı küçük notlar; köken kararına KATILMAZ (`scope_memo`)
        # Görev 7: bu tur/görevde Lucy'nin alanı DIŞINDAN taşınan / bağlanan yollar → sahibi (`Karar.tasinan`). Sonraki
        # `red_line` çağrılarına `ctx["tasinan"]` olarak gider: Eray'ın dosyası başka bir çağrıda serbestçe silinemez.
        self._tasinan: dict[str, str] = {}
        # Security fix round 1 (2026-12-08): two honest "unknown" marks that only ever ADD caution.
        # `_opak`: content that cannot be traced was seen this turn (a screen look whose text could not be read locally).
        # `_kapsam_bilinmez`: the turn runs without a known scope (it escaped from the chat lane through `need_hands`,
        # so no capability family was ever decided for it): an empty `Yetki.aileler` is "unknown", not "everything allowed".
        self._opak = False
        self._kapsam_bilinmez = False
        # Security fix 5 (2026-12-08): ids (`core.proc_handles`, "P3") of the background jobs THIS turn/task started with her
        # own tool. Deliberately not carried by `handoff` / `_absorb`: a job is "hers in this box" only where it was started.
        self._kendi_isler: set[str] = set()
        # Review W1 / T6c M-A: the words of this turn were NOT clearly said to her (a guest, the TV, unclear to whom, an
        # understanding that never arrived). The turn then carries no Eray authority text and gets none later (`_understood`,
        # `_extend`); like `_opak` it only ever adds caution and never drops on the way back (`_absorb`, `handoff`).
        self._belirsiz = False

    def _demote(self, text: Any) -> None:
        """The turn's words were not clearly said to her: Eray's authority text is emptied (door and scope kept) and the
        words are traced as outside content, so an argument built from them is "derived", never "his request"."""
        with self._lock:
            y = self.yetki
            self._belirsiz = True
            if y is not None and y.kaynak == "eray_istegi" and y.istek:
                self.yetki = Yetki(y.kaynak, istek="", ref=y.ref, varlik=y.varlik, aileler=y.aileler, kanal=y.kanal)
        self._note("kime_belirsiz", text)

    def _note_own_job(self, jid: str) -> None:
        with self._lock:
            self._kendi_isler.add(jid)

    def _own_job(self, jid: str) -> bool:
        with self._lock:
            return jid in self._kendi_isler

    def _move(self, pairs: Any) -> None:
        with self._lock:
            for item in pairs or ():
                if isinstance(item, (list, tuple)) and len(item) == 2 and item[0] and item[1]:
                    self._tasinan[str(item[0])] = str(item[1])

    def _moved(self) -> dict:
        with self._lock:
            return dict(self._tasinan)

    @property
    def seen(self) -> bool:
        return self._seen

    @property
    def sources(self) -> list[str]:
        with self._lock:
            return list(self._kaynaklar)

    @property
    def opaque(self) -> bool:
        return self._opak

    @property
    def scope_unknown(self) -> bool:
        return self._kapsam_bilinmez

    def _note(self, tool: str, text: Any, kapsam: bool = True, kendi: Any = "") -> None:
        izler = _izler(text)
        if izler and kendi:
            izler = izler - _izler(kendi)   # aracın kendi argümanının yankısı içerik değildir (yalnız bu kayıttan)
        with self._lock:
            if kapsam:
                self._seen = True
                if tool and tool not in self._kaynaklar:
                    self._kaynaklar.append(tool)
            if izler:
                self._icerik.append(_Kayit(tool, izler))

    def _note_opaque(self, tool: str) -> None:
        with self._lock:
            self._seen = True
            self._opak = True
            if tool and tool not in self._kaynaklar:
                self._kaynaklar.append(tool)

    def _extend(self, text: str, aileler: tuple | None, kanal: str = "") -> None:
        """Eray'ın ek sözü (ek kutusu: araya giren söz / onay cevabındaki ek) koşan turun isteğine eklenir; aileler
        anlaşıldıysa var olanlarla BİRLEŞİR. Anlaşılmadıysa var olan aileler KORUNUR (Görev 8 düzeltme 1, karar 6:
        anlaşılmayan bir söz turun geri kalanında kapsam denetimini boşaltmasın). Kapsam zaten bilinmiyorsa (`()`)
        bilinmez kalır. `kanal`: the door the addendum came in by; the turn keeps the STRICTER of its own door and this one
        (an HTTP / phone word added to a spoken turn must not run under the voice's door)."""
        said = " ".join(str(text or "").split())
        if not said:
            return
        with self._lock:
            y = self.yetki
            if y is None or y.kaynak != "eray_istegi" or self._belirsiz:
                return   # Lucy'nin / kökensiz / kime-belirsiz tura Eray yetkisi EKLENMEZ
            istek = y.istek
            if _norm(said) not in _norm(istek):
                istek = f"{istek} — Eray'ın eki: «{said}»" if istek else said
            fam = tuple(dict.fromkeys((*y.aileler, *aileler))) if (aileler and y.aileler) else y.aileler
            self.yetki = Yetki(y.kaynak, istek=istek, ref=y.ref, varlik=y.varlik, aileler=fam,
                               kanal=stricter(y.kanal, str(kanal or "")))

    def _raise_door(self, kanal: str) -> None:
        """The turn keeps the STRICTER of its own door and `kanal` (never a looser one); nothing else of the authority changes."""
        with self._lock:
            y = self.yetki
            if y is None or y.kaynak != "eray_istegi":
                return   # Lucy'nin / kökensiz tura Eray yetkisi EKLENMEZ
            door = stricter(y.kanal, str(kanal or ""))
            if door != y.kanal:
                self.yetki = Yetki(y.kaynak, istek=y.istek, ref=y.ref, varlik=y.varlik, aileler=y.aileler, kanal=door)

    def _understood(self, query: str, families: tuple) -> None:
        """Eray yetkisine tur içinde netleşen anlam eklenir (kilit altında; havuz aynı kutuyu paylaşır)."""
        with self._lock:
            y = self.yetki
            if y is None or y.kaynak != "eray_istegi" or self._belirsiz:
                return   # Lucy'nin / kökensiz / kime-belirsiz tura Eray yetkisi EKLENMEZ
            q, istek = query.strip(), y.istek
            if q and _leans_on_overheard(q, istek):
                q = ""   # the reading carries words not said to Lucy: they get none of Eray's authority (see below)
            if q and _norm(q) not in _norm(istek):
                istek = f"{q} — Eray'ın sözü: «{istek}»" if istek else q
            self.yetki = Yetki(y.kaynak, istek=istek, ref=y.ref, varlik=y.varlik, aileler=families or y.aileler,
                               kanal=y.kanal)
            if families:
                self._kapsam_bilinmez = False   # a real capability family was decided: the scope is known now

    def _absorb(self, other: "Box") -> None:
        """Başka kutunun izini ekler (aynı kayıt nesnesi iki kez girmez)."""
        if other is self:
            return
        with other._lock:
            seen, kaynaklar, icerik = other._seen, list(other._kaynaklar), list(other._icerik)
            tasinan = dict(other._tasinan)
            opak, bilinmez, belirsiz = other._opak, other._kapsam_bilinmez, other._belirsiz
        with self._lock:
            self._belirsiz = self._belirsiz or belirsiz
            self._seen = self._seen or seen
            self._opak = self._opak or opak   # taint and unknowns never drop on the way back
            self._kapsam_bilinmez = self._kapsam_bilinmez or bilinmez
            for k in kaynaklar:
                if k not in self._kaynaklar:
                    self._kaynaklar.append(k)
            have = {id(x) for x in self._icerik}
            self._icerik.extend(x for x in icerik if id(x) not in have)
            self._tasinan.update(tasinan)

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


def box() -> Box | None:
    """Bu iş parçacığındaki tur/görevin kutusu (yoksa None; kutu AÇILMAZ). Kırmızı çizgi kararı içerik denetimini
    bu kutunun izinden yapar (`core.redline` `ctx["kutu"]`)."""
    return _box()


def kutu(yetki: Any, icerik: Any) -> Box:
    """Kurulmayan (iş parçacığına bağlanmayan) kutu: derlem/ölçüm için `{kaynak_arac: [metin, …]}` izinden. Yetki
    `Yetki` ya da `as_dict()` biçimi; okunamazsa kökensiz. Metin varsa kutu kirlidir (kapsam açık)."""
    y = yetki if isinstance(yetki, Yetki) else _yetki_from(yetki)
    b = Box(y)
    for arac, metinler in (icerik.items() if isinstance(icerik, dict) else ()):
        for metin in (metinler if isinstance(metinler, (list, tuple)) else [metinler]):
            b._note(str(arac or ""), metin)
    return b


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
def note_content(tool: str, text: Any, kapsam: bool = True, kendi: Any = "") -> None:
    """Üçüncü kişinin yazabildiği içerik okundu: tur/görev kirli + kaynak + içeriğin parmak izleri. Metin boş olabilir
    (kaynak okundu işareti; eski karar noktası araç çalışmadan öncedir).
    - `kapsam=False`: iz kaydına girer (`derived` görür) ama turu tek başına KİRLETMEZ (`seen()` / kapsam denetimi
      açılmaz) — her turda beyin istemine giren pencere/ekran başlıkları gibi (ct1-integration (a));
    - `kendi`: aracın kendi argümanları (yol, sorgu…); sonuçtaki yankısı bu kaydın izinden düşülür ("[KLASÖR: …]"
      başlığı Lucy'nin kendi yoludur, içerik değil). Yalnız BU kayıttan düşer: başka kayıttaki aynı parça izde kalır."""
    carry()._note(str(tool or ""), text, kapsam=kapsam, kendi=kendi)


def _job_key(jid: Any) -> str:
    return str(jid or "").strip().upper()


def note_own_job(jid: Any) -> None:
    """A background job (`core.proc_handles` id, e.g. "P3") was just started by her own tool inside this turn/task: it is
    "hers in this box". Called on the tool's own thread (the pool shares the turn's box). No box -> nothing (a boxless
    call has no turn to own a job; the id then takes the normal gate path). Not a content trace: it never taints."""
    box = _box()
    key = _job_key(jid)
    if box is not None and key:
        box._note_own_job(key)


def own_job(jid: Any, kutu: Box | None = None) -> bool:
    """Was the job `jid` started inside this same turn/task box? `kutu`: the box the gate was given (`ctx["kutu"]`); else
    this thread's. No box -> False."""
    box = kutu if kutu is not None else _box()
    key = _job_key(jid)
    return bool(box is not None and key and box._own_job(key))


def note_opaque(tool: str) -> None:
    """Content was seen whose text could NOT be read (a screen look whose local OCR failed): the turn is dirty (`seen`),
    the source is recorded and the box is marked OPAQUE — the derivation check then treats every structural target that
    Eray's own words do not cover as possibly copied from it (`derived(..., opak=True)`; fail closed)."""
    carry()._note_opaque(str(tool or ""))


def mark_scope_unknown() -> None:
    """This turn runs without a decided scope (escaped from the chat lane: no capability family was ever set). The red-line
    gate then adds its scope reason for a state-changing call once content has been seen (`Box.scope_unknown`).
    A real family from `understood(...)` lifts the mark. No box -> nothing (a boxless turn is already origin-less)."""
    b = _box()
    if b is not None:
        with b._lock:
            b._kapsam_bilinmez = True


def demote_unclear(text: Any) -> None:
    """The words that opened this turn were NOT clearly said to her (a guest, the TV, unclear to whom, a not-yet-arrived
    understanding: `chat_escape.said_to_her` is False). The turn runs under lowered authority (review W1 MF1, T6c M-A): Eray's
    request text is emptied (door and scope kept; nothing is added to it later), the words are traced as outside content
    (the turn is tainted: `seen()`), so a structured target taken from them goes to the judge, a hold tag or `kendim` call is
    quarantined, and a state-changing call is weighed like any third-party content. No box -> nothing."""
    b = _box()
    if b is not None:
        b._demote(text)


def unclear() -> bool:
    """Was this turn demoted by `demote_unclear` (or absorbed one that was)?"""
    b = _box()
    return bool(b is not None and b._belirsiz)


def in_task() -> bool:
    """Is this thread inside a background job / task-engine scope (`task_scope`), not her own brain turn? No box -> False."""
    b = _box()
    return bool(b is not None and b.memo.get("gorev"))


def extend(text: str, aileler: Any = None, kanal: str = "") -> None:
    """Ek kutusundaki Eray sözü (araya giren / onay cevabındaki ek) bu turun Eray yetkisine eklenir (turun iş
    parçacığı çağırır: beyin ek kutusunu boşaltırken). Türeme denetimi bu sözü de Eray'ın sözü sayar. `aileler`:
    sözün anlaşılan aileleri (yoksa kapsam bilinmez). `kanal`: sözün geldiği kapı (ek kutusu kaydı); tur kendi kapısı ile
    bunun KATISINI tutar."""
    b = _box()
    if b is not None:
        b._extend(str(text or ""), tuple(str(f) for f in (aileler or ())), str(kanal or ""))


def raise_door(kanal: str) -> None:
    """This turn continues words that came in by `kanal` (the answer to a clarification continues the first request): the
    turn's door becomes the stricter of its own and that one (http > qt > ses). Only `eray_istegi` boxes; no box -> nothing."""
    b = _box()
    if b is not None:
        b._raise_door(str(kanal or ""))


def seen() -> bool:
    box = _box()
    return bool(box is not None and box.seen)


def note_moved(pairs: Any) -> None:
    """`Karar.tasinan` (`((yol, sahip), …)`) bu tur/görevin taşıma örtüsüne (kutu yoksa kökensiz açılır) VE kalıcı
    taşınan yollar kaydına (`core.redline.moved`; final dalga C1: örtü tur ömürlüydü) eklenir. Çağıran YALNIZ araç
    gerçekten çalışıp başarılı döndükten sonra çağırır (reddedilen / çalışmayan taşıma yazılmaz)."""
    if pairs:
        carry()._move(pairs)
        from core.redline import moved as _kayit

        _kayit.record(pairs)


def moved() -> dict:
    """Taşınan/bağlanan yollar → sahibi (`red_line` `ctx["tasinan"]`): kalıcı kayıt (turlar/süreçler arası; artık var
    olmayan yol düşer) + bu tur/görevin örtüsü. Kutu yoksa yalnız kalıcı kayıt."""
    from core.redline import moved as _kayit

    out = _kayit.kayitlar()
    box = _box()
    if box is not None:
        out.update(box._moved())
    return out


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
        if acik and all(_SAYISAL.fullmatch(t) for t in acik):
            # Yalnız rakam dizisi (tarih, saat, sayı: "2026-11-23", "2026-11-23 14:30", "2026-11-23T14:30") türeme
            # DEĞİLDİR — sıradan değerler (Görev 6 özgürlük notu: 12 rakamlı tarih+saat türüyordu). Ağ adresi
            # (IPv4 "10.13.37.5:8080") yapısal hedeftir: `PARCA_EN_KISA` ile yine türemedir. Biçim işi.
            return bool(_IPV4.search(v[toks[run[0]][0]:toks[run[-1]][1]])) and harf >= PARCA_EN_KISA
        return harf >= PARCA_EN_KISA or (len(acik) >= YAPISAL_EN_AZ_SOZCUK and harf >= YAPISAL_EN_AZ)
    return len(acik) >= DUZ_YAZI_EN_AZ_SOZCUK and harf >= PARCA_EN_KISA


_OPAK_KAYIT = _Kayit("ekran (okunamayan metin)", frozenset())   # stands for "any consecutive word pair may have been read"


def derived(value: Any, kendi: str = "", yapisal: bool = False, kutu: Box | None = None, opak: bool = False) -> list[dict]:
    """Değerde okunan içerikten gelen parçalar: `[{kaynak_arac, parca}]` (`parca` değerin kendi metnidir; okunan
    içerik döndürülmez). Biçim işi (karar sınıflandırıcınındır): değerin ardışık sözcükleri içerikte de ardışıksa ortak
    dizi. Eray'ın isteği / Lucy'nin hedef metni (yetki) ve `kendi` (Lucy'nin içerik okumadan kendi ürettiği metin —
    çağıran sağlar; içerikten kopyalanmış metin verilmemeli) tarafından örtülen sözcükler diziyi BÖLMEZ, yalnız
    sayılmaz (Eray'ın bir sözcüğü içerikten gelen yolu aklamaz). `yapisal`: değerin alanı komut/yol/URL/alıcı ise
    çağıran True verir (boşlukla ayrılmış komut da yapısal sayılır). Kuşkuda yanlış pozitif tercih edilir (yargıca
    gider); tesadüfi ortak sözcük ve çıplak şema öneki ("https://www") türeme sayılmaz. `kutu`: bu iş parçacığının
    kutusu yerine verilen kutu (derlem ölçümü, `kutu()`). `opak` (çağıran yalnız YAPISAL alanlar için verir): kutu OPAK
    ise (okunamayan içerik görüldü: `note_opaque`) Eray'ın isteği / `kendi` ile örtülmeyen her ardışık sözcük o içerikten
    okunmuş olabilir; aynı yapısal eşiklerle türeme sayılır (fail closed)."""
    box = kutu if kutu is not None else _box()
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

    kayitlar = box._records()
    if opak and box.opaque:
        kayitlar = [*kayitlar, _OPAK_KAYIT]
    for kayit in kayitlar:
        run: list[int] = []
        for i, tok in enumerate(toks):
            if run and (kayit is _OPAK_KAYIT or _iz(toks[run[-1]][2], tok[2]) in kayit.izler):
                run.append(i)
                continue
            flush(run, kayit.arac)
            run = [i]
        flush(run, kayit.arac)
    return out


# ---------------------------------------------------------------- görev / zamanlayıcı devri
def handoff(kutu: Box | None = None) -> dict:
    """Arka plan görevine / zamanlanmış işe geçecek yetki + iz (JSON'a yazılabilir). Okunan ham içerik YOK: yalnız
    sözcük çifti parmak izleri, toplam `IZ_SINIRI` ile sınırlı (en yeni okumalar önce). `kutu`: bu iş parçacığının
    kutusu yerine verilen kutu (görev motoru görevin kutusunu kendi kaydına yazar; Görev 9)."""
    box = kutu if kutu is not None else _box()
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
    out = {"v": 2, "yetki": box.yetki.as_dict() if box.yetki is not None else None, "seen": box.seen,
           "kaynaklar": box.sources, "icerik": icerik, "tasinan": box._moved()}
    if box.opaque:
        out["opak"] = True              # only present when set: old records and their equality stay as they were
    if box.scope_unknown:
        out["kapsam_bilinmez"] = True
    if box._belirsiz:
        out["belirsiz"] = True
    return out


def _yetki_from(d: Any) -> Yetki | None:
    if not isinstance(d, dict):
        return None
    try:
        return Yetki(str(d.get("kaynak") or ""), istek=str(d.get("istek") or ""), ref=str(d.get("ref") or ""),
                     varlik=str(d.get("varlik") or ""), aileler=tuple(d.get("aileler") or ()),
                     kanal=str(d.get("kanal") or ""))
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
    tasinan = d.get("tasinan")
    if isinstance(tasinan, dict):
        box._move(tasinan.items())
    box._opak = bool(d.get("opak"))
    box._kapsam_bilinmez = bool(d.get("kapsam_bilinmez"))
    box._belirsiz = bool(d.get("belirsiz"))
    return box


def absorb(kutu: Box | None, kayit: Any) -> None:
    """MM4: a finished sub-agent's (or parent job's) trail flows back into `kutu` (None = this thread's box): seen,
    sources, fingerprints and moved targets from its `handoff` record. Only taint is added, never authority (`yetki`
    stays `kutu`'s own); taint never drops on the way back."""
    box = kutu if kutu is not None else _box()
    if box is None or not isinstance(kayit, dict):
        return
    src = restore(kayit)
    have = set(box._records())
    src._icerik = [k for k in src._icerik if k not in have]   # the same record absorbed twice adds nothing
    box._absorb(src)


@contextmanager
def task_scope(yetki: Yetki | None, inherited: Box | None = None) -> Iterator[Box]:
    """Görev kendi kutusunu açar. Yetki: verilen; yoksa devralınan (`inherited`, başlatan turun `handoff`'u); yoksa bu
    iş parçacığındaki turun (çok adımlı plan adımı turun iş parçacığında koşar); hiçbiri yoksa kökensiz. İz: devralınan
    + turunki (başlatma anında kopya). Görevin okuduğu tura geri sayılır; bitince önceki kutu geri gelir."""
    prev = _box()
    if yetki is None:
        yetki = inherited.yetki if inherited is not None else (prev.yetki if prev is not None else None)
    box = Box(yetki)
    box.memo["gorev"] = True   # a job / task / scheduled run, never her own brain turn (`in_task`: her holds are not hers to change here)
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
