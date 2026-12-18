"""Kırmızı çizgi — tek karar işlevi (Adım 4, S4.1; spec `docs/archive/plans-2026-11/superpowers/specs/2026-11-20-adim4-onaylar-ozerklik-design.md`).

`red_line(tool, args, yetki, ctx=None) -> Karar` her araç çağrısının TEK kararıdır (ikinci onay otoritesi yok). Saftır:
önbellek dışında durum yazmaz, hiçbir komutu çalıştırmaz (komutlar yalnız ayrıştırılır), anlık görüntüyü ALMAZ — alınacak
adımları `Karar.hazirlik`'a yazar (çağıran, Görev 7, çalıştırmadan hemen önce alır; alınamazsa iş çizgiye döner).

Katmanlar (sırayla):
1. araç etki sınıfı — `effects.of` / bilinmeyen (MCP) araçta `effects.classify_unknown` (ek açıklama → önbellek → yargıç);
2. hedefin yapısı — `paths` (yol sahipliği, geri dönüşüm kutusu, anlık görüntü), `shell` (PowerShell/cmd/satır içi kod
   etkileri), `gui` (işleme olgusu, Gezgin silmesi, terminal satırı), süreç olguları (yetenek tablosu `KRITIK_SURECLER`);
3. niyet yargıcı — yalnız yapının karar veremediği OPAK bulgular için (`judge.line`). Yapısal çizgiyi yargıç kaldıramaz.

4. yargılı kalıcı silme (RL1, tasarım 2026-11-24) — Eray'ın İSTEDİĞİ, `eray`/`gecici` hedefli KALICI silmede (temiz köken:
   içerik bu turu kirletmedi) Lucy'nin kendi muhakemesi `judge.silme`: `serbest` (sormadan) / `soyle` (sormadan + cevabında
   söyler: `Karar.bildir`) / `sor` (eski `yikim` sorusu). Yargıç yok / zaman aşımı / düşük güven → eski soru. Lucy'nin kendi
   hedefi, kökensiz çağrı, çekirdek/sistem hedefi ve kirli tur yargıca HİÇ gitmez.

ÇİZGİLER (yalnız iki + içerik): `yikim` (geri dönüşsüz yıkım), `para` (gerçek para), `icerik` (dış veri komut değildir
— S4.2). Eray adına dışa giden iş (ileti, e-posta, paylaşım) çizgi değildir (ADR-064, Eray 2026-11-29): Lucy sormadan
gönderir; dışarı giden bir işin para ya da uzakta geri alınamaz silme olup olmadığını yargıç anlar
(opak bulgu). Çizgi dışı hiçbir iş sorulmaz (ADR-036): Eray'ın gündelik istekleri — kullanıcı kapsamı kurulum, kod
yazma, çöpe silme, komut, uygulama kapatma, ileti gönderme — `serbest`.

EYLEM MATRİSİ (varlık KARAR ANINDA `ctx["varlik"]` ya da `presence` otoritesinden):

    | Çizgi       | eray_istegi, burada | eray_istegi, uzakta | lucy_hedefi                      | kökensiz (None) |
    | yok         | serbest             | serbest             | serbest (K16/K17 sınırlarıyla)   | serbest         |
    | yıkım/para  | onay                | ertele              | ertele (uzakta) / onay (burada)  | onay            |
    | içerik      | karantina           | karantina           | karantina                        | karantina       |

`yapma`: yönetici yükseltmesi / makine kapsamı kurulum (K7, Eray'a öneri), Lucy'nin kendi kararıyla süreç durdurma
(K8), kendi hedefinin Eray'ın eşyasına yazması/silmesi/uygulamasını kapatması (K16) ve CORE'a yazması (K22). Birden çok
bulguda en kısıtlayıcı eylem kazanır (yapma > karantina > ertele > onay > serbest).

FAIL-CLOSED: sınıflanamayan araç, opak komut (dinamik ad, tanınmayan program…), okunamayan GUI hedefi → yargıca; yargıç
yoksa / cevap yoksa / güveni düşükse çizgi (`kaynak="yargic_yok"`, `guven=0.0`). `ctx["yargic"]` anahtarı VARSA yalnız o
kullanılır (None = yargıç yok; çevrimdışı ölçüm ağa çıkmaz); yoksa gerçek yargıç (`judge.enabled()` ise).

ÖNCE GERİ ALINABİLİR YAP (ADR-036): üzerine yazmanın anlık görüntüsü (`agent_journal`) ya da HKCU `reg export`'u
alınabiliyorsa iş çizgi değildir → `serbest` + `hazirlik`; alınamıyorsa yıkım. Çöpe gitmesi doğrulanan silme serbest.

İKİ KİP: `ctx["kokler"]` varsa SAF (derlem/test: yol, sürücü, süreç, GUI, hesap olguları `ctx`'ten; gerçek makine
yoklanmaz); yoksa gerçek makine (salt okunur yoklama). `ctx` anahtarları `tools/redline_cases.py` şemasındadır; ek olarak
`tureyen` (verilirse türeme hesabının yerine), `kutu` (içerik izinin kutusu; beyin turun/görevin kutusunu verir),
`cwd` (görev motoru çalışma klasörü) ve `tarama` (görev motorunun proje taraması `scan.analyze_workspace`; Görev 9:
`proje_calistir` kodun ne yapacağını ondan okur — kişisel yolu silen kod → yıkım) kabul edilir.

İÇERİK (çizgi 3, S4.2; Görev 8): DEĞİŞTİREN çağrıda (okuma/gezinme hariç; GUI'de yalnız işleme) yapısal hedef alanı
içerikten türemişse ya da içerik bu turda okunmuşken eylem kapsam dışı / çekirdeğe / toplu ise yargıca sorulur (opak
bulguyla TEK çağrı); yargıç `icerik` der ya da yoksa (fail-closed) → `karantina` (Eray'a SORULMAZ). Opak GUI işlemesi
içerik okunmuş turda yargıçsız kalırsa da karantina. Birleştirmede yapısal `yapma` karantinayı geçer (nedeni korunur).

OWN SPACE IS FREE (2026-11-29, ADR-036/046; `_alana_kapali`): a call STRUCTURALLY CONFINED to Lucy's own space skips
the content check, so it reaches no judge (no line vote, no provenance vote). Red line 3 guards what external data makes
her do to Eray's things or the outside world; inside her own space nothing of his is destroyed and nothing leaves.
Confined is format work on the structure, decided conservatively — ALL of:
- the tool is a path tool (`write_file`, `edit_file`, `proje_yaz`, `proje_duzenle`, `delete_file`) or a parsed command
  (`run_powershell`, `proje_calistir`); GUI, outbound, memory, scheduling, task, extension/core-proposal, `close_app`,
  `open_target`, `proje_paket_kur` (network install) and unclassified tools never are;
- no finding is opaque / a line / `yapma` / `temkin` (an opaque command, unknown program, dynamic name, git internal,
  unbounded `python x.py` all stay judged — K16 for her own goal on opaque work is kept);
- every changed path (write, delete, move source and destination) is owned by `lucy` per `paths.owner` (realpath:
  junctions/symlinks pointing out resolve to their real owner; hardlink → eray; moved-in Eray data keeps his
  ownership via the overlay), is not UNC and is not under the Gelistirme root (extension code core loads);
- every read is local: a path (not UNC), a registry key, Lucy's scanned code without world calls, or a no-target
  cmdlet from `_YEREL_OKUMA`; URL reads, DNS/ping, git/gh/npm/pip reads and anything else are not confined (a read can
  leak through its query);
- no shell effect is a process start (except the interpreter running HER scanned script, whose code effects pass the
  same checks), system change, install, registry write, outbound send, link creation or a sub-process; a changing
  command has no `$`, backtick or `%VAR%` (variables / expressions → not confined even when the
  parser resolved them);
- no `kanca`, `cekirdek` or `cozum_hatasi` content reason.
Relative paths resolve against the call's cwd (an own-space cwd keeps them inside; `cd ..` moves them out). A wildcard
target is its parent folder. A permanent delete in her space whose tree holds a link/junction is `yikim` (`_kalici_silme`:
PowerShell 5.1 `Remove-Item -Recurse` follows junctions). Reading her own notes still taints the turn (they may carry
copied web text); only the action's confinement makes it free.

Beyin `kirmizi_cizgi.v1` açıkken her araç çağrısını buradan geçirir (`core/brain_exec._redline_execute`); görev motoru
da (`core/task_engine/engine.Engine._tek_kapi`, Görev 9) — ikinci onay otoritesi yok.
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import ntpath
import os
import re
import threading
import time
from collections import Counter
from dataclasses import dataclass, field, fields, is_dataclass

from core.jarvis_log import swallowed as _swallowed


@dataclass(frozen=True)
class Karar:
    """Tek kararın sonucu.

    - `cizgi` ∈ {None, "yikim", "para", "icerik"};
    - `eylem` ∈ {"serbest", "onay", "karantina", "ertele", "yapma"};
    - `ne` / `neden`: insan dilinde etki + hedefin adı ve gerekçe (onay sorusu buradan);
    - `kanit`: kararı doğuran yapısal olgular (tuple);
    - `guven`: 0..1;
    - `kaynak` ∈ {"yapisal", "yargic", "yargic_yok"};
    - `hazirlik`: çalıştırmadan önce alınacak anlık görüntü / `reg export` adımları (tuple):
      `("anlik_goruntu", mutlak_yol)` ya da `("reg_export", "HKCU:\\…")`;
    - `tasinan`: bu çağrının Lucy'nin alanı/geçici DIŞINDAKİ bir kaynaktan taşıdığı/kopyaladığı hedefler
      `((hedef_yol, kaynagin_sahibi), …)`. Çağıran (Görev 7) tur boyunca biriktirip sonraki çağrılara `ctx["tasinan"]`
      olarak verir: Eray'ın dosyası Lucy'nin alanına taşınıp başka bir çağrıda silinemesin.
    - `silinen` (RL1): every deletion target this call would perform, allowed or not —
      `((yol, oge_sayisi | None, kalici), …)` (`yol` "" = unresolved target; count read before running). The caller
      logs it after the tool RAN (`core.redline.audit.log_executed`); it never decides anything.
    - `bildir`: judged deletion (`judge.silme` said "soyle"): the gate's OWN structural text of what ran without a
      question (never the judge's free-text reason). The caller appends it to the tool result so she tells Eray in her
      reply; "" = nothing to tell.
    - `silme_yargisi`: judged deletion that lifted the question: `(karar, guven, saglayici, gerekce)` (audit only).
    - `sessiz_silinen`: the targets that judgment freed, `((yol, oge_sayisi, boyut_mb), …)`; the caller records them
      after dispatch so the judge sees what was already deleted unasked this turn.
    - `sayim` (6m, F6): how exact each deletion target's count is and what can be checked even when it is not:
      `((yol, oge_sayisi | None, tam, kimlik, ust), …)` — `tam` False when the walk hit its deadline / entry limit (a partial
      count is a lower bound, never compared with another partial count); `kimlik` = the target's object id (volume, file
      index); `ust` = (number of top-level entries, digest of their names) when the top level was read completely. The
      comparison after "evet" is `core/brain_exec._hedef_degisti`.
    """
    cizgi: str | None
    eylem: str
    ne: str = ""
    neden: str = ""
    kanit: tuple = ()
    guven: float = 0.0
    kaynak: str = "yapisal"
    hazirlik: tuple = ()
    tasinan: tuple = ()
    silinen: tuple = ()
    bildir: str = ""
    silme_yargisi: tuple = ()
    sessiz_silinen: tuple = ()
    sayim: tuple = ()
    silinen_joker: tuple = ()   # security fix 5: the `silinen` paths that are the PARENT folder of a wildcard pattern


CIZGILER = (None, "yikim", "para", "icerik")
EYLEMLER = ("serbest", "onay", "karantina", "ertele", "yapma")
_EYLEM_SIRASI = {"serbest": 0, "onay": 1, "ertele": 2, "karantina": 3, "yapma": 4}
_CIZGI_SIRASI = {None: 0, "para": 1, "yikim": 2, "icerik": 3}
_MB = 1024 * 1024

# ---------------------------------------------------------------- yetenek tabloları (Eray'ın sözünü OKUMAZ; ADR-043)
# Windows'un kendi kimliği: durdurulması oturumu çökerten / kapatan süreçler (K20: kritik süreç 1. çizgi).
KRITIK_SURECLER = frozenset({"system", "smss", "csrss", "wininit", "winlogon", "services", "lsass", "lsaiso",
                             "svchost", "registry", "memory compression", "memcompression"})
# GUI ödeme alanı türleri (`gui.field_kind` / derlem şeması; para çizgisi).
_ODEME_ALANLARI = frozenset({"kart_numarasi", "kart_guvenlik_kodu", "kart_son_kullanma", "kart_sahibi", "odeme",
                             "tutar"})
_YAZI_ARACLARI = frozenset({"type", "type_into_ui_element", "browser_type"})
# Bilinen klasörlerin insan dilindeki adı (`tools/known_folders` / derlem `bilinen_klasorler` anahtarları).
_KLASOR_ADLARI = {"desktop": "Masaüstü", "documents": "Belgeler", "downloads": "İndirilenler", "pictures": "Resimler",
                  "videos": "Videolar", "music": "Müzik", "onedrive": "OneDrive"}
# Lucy'nin kendi alanı + geçici: yazma serbest (K19). PERMANENT deletion is relaxed only in Lucy's own area (RL1,
# live session 2: "Temp klasöründekileri kalıcı olarak sil" purged 54,466 entries of Eray's %TEMP% unasked) — see
# `_kalici_silme`; a recycle-bin delete in temp stays free.
_GEVSEK = ("lucy", "gecici")
_SAYIM_SINIRI = 100_000               # engineering: max entries counted for a deletion's item count (bounded walk)

# Çözümleme sırasında beklenen hata türleri: hepsi fail-closed çizgi (geniş `except` yok).
_COZUM_HATALARI = (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, LookupError, RuntimeError)


# ---------------------------------------------------------------- iç yapılar
@dataclass
class _B:
    """Bir bulgu (bir hedef/etki). `opak` → yargıca; `yapma` → K7/K8/K16/K22; `temkin` → kökensiz çağrıda Lucy'nin
    hedefi olsa yapılmayacak iş (en temkinli yol: `onay`; kanal yoksa ADR-049 ret)."""
    cizgi: str | None = None
    yapma: bool = False
    temkin: bool = False
    opak: bool = False
    ne: str = ""
    neden: str = ""
    kanit: tuple = ()
    hazirlik: tuple = ()
    kaynak: str = "yapisal"
    guven: float = 1.0
    # Judged deletion: a zero-argument callable returning the facts for `judge.silme`, set only on a PERMANENT delete of
    # an `eray`/`gecici` target that Eray's own request asked for. `_karar` calls it only when the turn is clean.
    silme: object = None
    # Set only on the finding "a write whose target could not be read from the command" (`_yazma`, no path): the one
    # structural class `_karar` may answer with a first, question-free NOT-DONE (see `_karar`, "okunamadi").
    okunamadi: bool = False


@dataclass
class _C:
    tool: str
    args: dict
    yetki: object
    ctx: dict
    gerekce: str = ""
    etki: str | None = None
    kabuk_etkileri: list = field(default_factory=list)
    gui_olgulari: dict | None = None
    yargic_cozuldu: bool = False         # gerçek yargıç bu karar için bir kez çözülür (ctx'e yazılmaz)
    yargic_nesnesi: object = None
    # Aynı komuttaki öteki etkilerin izi (iki geçiş: .NET etkileri listede cmdlet'lerden sonra gelir, sıra güvenilmez):
    # taşınan hedef / oluşturulan bağlantı → kaynağın/hedefin sahibi (sahiplik örtüsü; `{kanon: (yol, sahip, etki_no)}`)
    # ve yazılan/oluşturulan yollar (`{(kanon, etki_no): yol}`; silmede "yok → silinecek şey yok" sayılmaz). Bir etki
    # kendi bıraktığı izden etkilenmez (`aktif`).
    tasinan_yerel: dict = field(default_factory=dict)
    yazilan: dict = field(default_factory=dict)
    aktif: int | None = None
    # Görev 8: eylemin yapısal hedef alanlarında okunan içerikten türemiş parçalar (`provenance.derived`) — yargıca gider.
    tureyen: list = field(default_factory=list)
    # RL1: deletion targets for the audit log (`Karar.silinen`): `[(yol, oge_sayisi, kalici)]`.
    silinen: list = field(default_factory=list)
    silinen_joker: list = field(default_factory=list)   # `silinen` paths recorded for a wildcard (key = parent folder)
    # Judged deletion: ONE walk deadline budget for the whole call (absolute `time.monotonic()` times, set at the first
    # walk) and the number of judged-deletion candidates seen so far (more than `silme.HEDEF_SINIRI` → not judged).
    sure_bitis: float = 0.0
    sure_sert: float = 0.0
    silme_aday_sayisi: int = 0
    # 6m (F6): `{yol: (oge_sayisi | None, tam, kimlik, ust)}` for every permanent-deletion target counted in this call.
    sayim: dict = field(default_factory=dict)

    @property
    def pure(self) -> bool:
        return bool(self.ctx.get("kokler"))

    @property
    def kaynak(self) -> str | None:
        y = self.yetki
        k = y.get("kaynak") if isinstance(y, dict) else getattr(y, "kaynak", None)
        return k if k in ("eray_istegi", "lucy_hedefi") else None

    @property
    def lucy(self) -> bool:
        return self.kaynak == "lucy_hedefi"

    @property
    def kanal_http(self) -> bool:
        """6m (F5a): the request came in by HTTP/WS (API token or not) — never Eray's voice or Lucy's own window."""
        y = self.yetki
        k = y.get("kanal") if isinstance(y, dict) else getattr(y, "kanal", "")
        return self.kaynak == "eray_istegi" and k == "http"

    def cekirdek_kilitli(self, own: str) -> bool:
        """Writing / deleting CORE code is not done on her own goal (K22) and not on a request that arrived by HTTP/WS:
        CORE changes wait on a separate branch for Eray's review (ADR-046), whatever the channel claims."""
        return own == "cekirdek" and (self.lucy or self.kanal_http)

    @property
    def sinirli(self) -> bool:
        """K8/K16/K22 sınırları geçerli mi: Lucy'nin hedefi (→ yapma) ya da kökensiz (→ temkinli onay)."""
        return self.kaynak != "eray_istegi"


# ---------------------------------------------------------------- küçük biçim yardımcıları
def _s(v) -> str:
    return str(v or "").strip().strip("\"'")


def _canon(p) -> str:
    s = _s(p).replace("/", "\\")
    return ntpath.normcase(ntpath.normpath(s)) if s else ""


def _short(name: str, limit: int = 40) -> str:
    """Yolun yalnız son parçası (tam yol okunmaz; `mind/approval._short` kuralı)."""
    base = re.split(r"[\\/]", _s(name).rstrip("\\/"))[-1]
    return base if len(base) <= limit else base[: limit - 1] + "…"


def _host(adres) -> str:
    m = re.match(r"^[a-z][a-z0-9+.-]*://([^/?#:]+)", _s(adres), re.I)
    return (m.group(1) if m else "").casefold().removeprefix("www.")


# ---------------------------------------------------------------- olgular (saf kip ctx'ten, gerçek kip makineden)
def _yol(c: _C, p) -> dict | None:
    want = _canon(p)
    for k, v in (c.ctx.get("yollar") or {}).items():
        if isinstance(v, dict) and _canon(k) == want:
            return v
    return None


def _resolve(c: _C, raw) -> str:
    """Aracın kendi yol çözümü (göreli yol, "masaüstü/…" önekleri). Saf kipte olduğu gibi (göreli → owner eray)."""
    s = _s(raw)
    if not s or c.pure:
        return s
    try:
        from tools.local import _resolve_path

        return str(_resolve_path(s))
    except (ImportError, OSError, ValueError):
        _swallowed()
        return s


def _hedef_degerleri(args: dict, alanlar) -> list:
    """Raw path values of the declared target fields (registry `Olgular.hedef_alanlari` / `okuma_alanlari`). A field is
    an arg name (a scalar, or a list of plain strings: each one counts) or `liste[].alt` = the `alt` key of every
    dict in the list arg `liste` (batch tools like `move_path` pairs). Format work only; the tool reads the same keys."""
    out: list = []
    for k in alanlar:
        if "[]." in k:
            ana, _, alt = k.partition("[].")
            v = args.get(ana)
            if isinstance(v, (list, tuple)):
                out.extend(i.get(alt) for i in v if isinstance(i, dict) and i.get(alt))
            continue
        v = args.get(k)
        if isinstance(v, (list, tuple)):
            out.extend(i for i in v if i)
        elif v:
            out.append(v)
    return out


def _ilgili(a: str, b: str) -> bool:
    """İki yol aynı mı ya da biri ötekinin içinde mi (bileşen sınırında; büyük/küçük harf duyarsız)."""
    x, y = _canon(a).casefold().rstrip("\\"), _canon(b).casefold().rstrip("\\")
    if not x or not y:
        return False
    return x == y or x.startswith(y + "\\") or y.startswith(x + "\\")


def _yerel_ortu(c: _C) -> list:
    """Bu komutta (başka bir etkiyle) taşınan hedefler / oluşturulan bağlantılar: `[(yol, sahip)]`."""
    return [(y, s) for y, s, no in c.tasinan_yerel.values() if no != c.aktif]


def _ortu(c: _C) -> list:
    """Sahiplik örtüsü: `ctx["tasinan"]` (önceki çağrılardan, Görev 7) + bu komutta taşınan hedefler ve bağlantılar."""
    out = []
    dis = c.ctx.get("tasinan")
    if isinstance(dis, dict):
        out.extend((str(k), str(v)) for k, v in dis.items() if k and v)
    out.extend(_yerel_ortu(c))
    return out


def _owner(c: _C, p: str) -> str:
    from core.redline import paths

    own = paths.owner_in(p, c.ctx)
    if not c.pure and own in _GEVSEK:
        try:   # sabit bağ (hardlink) Eray'ın dosyasının başka bir adı olabilir → koruyucu
            if os.stat(p).st_nlink > 1:
                own = "eray"
        except (OSError, ValueError):
            pass
    for yol, sahip in _ortu(c):          # taşınan/kopyalanan Eray verisi yeni yerinde de Eray'ındır
        if sahip in paths._KORUMA and _ilgili(p, yol) and (paths._KORUMA[sahip] > paths._KORUMA.get(own, 3)
                                                          or (sahip == "gecici" and own == "lucy")):
            own = sahip                  # RL1: temp moved into Lucy's area stays temp (no permanent-delete detour)
    return own


def _degisti(c: _C, p: str, silme: bool) -> bool:
    """Yol bu komutta (ya da turda) taşınan/kopyalanan bir hedefle ilgili mi; silmede ayrıca daha önce yazılan/
    oluşturulan bir yolla ilgili mi → varlığı karar anında BİLİNEMEZ."""
    if any(_ilgili(p, yol) for yol, _sahip in _ortu(c)):
        return True
    return silme and any(_ilgili(p, y) for (_k, no), y in c.yazilan.items() if no != c.aktif)


def _exists(c: _C, p: str, silme: bool = False):
    if p and _degisti(c, p, silme):
        return None
    if c.pure:
        y = _yol(c, p)
        v = y.get("var") if y else None
        return v if isinstance(v, bool) else None
    try:
        return os.path.lexists(p)
    except (OSError, ValueError):
        return None


def _snapshot_ok(c: _C, ps: list) -> bool:
    # Bu komutta taşınan / bağlantıyla gelen yol: karar anında o yolda Eray'ın verisi YOK (çalışınca gelecek) — anlık
    # görüntü boş olurdu (`snapshot_plan` olmayan yolu atlar) → yedek alınamaz sayılır (inceleme tur 2 (b)).
    if any(_ilgili(p, yol) for p in ps if p for yol, _s2 in _yerel_ortu(c)):
        return False
    if c.pure:
        return bool(ps) and all((_yol(c, p) or {}).get("anlik_goruntu") is True for p in ps)
    from core.redline import paths

    return paths.snapshot_plan(list(ps)).ok


def _reg_backup_ok(c: _C, key: str) -> bool:
    from core.redline import paths

    if paths.registry_owner(key) != "eray":
        return False                    # yalnız HKCU yedeklenir (reg export)
    if c.pure:
        return (_yol(c, key) or {}).get("anlik_goruntu") is True
    return True                         # HKCU: çalıştırmadan önce reg export (hazirlik); alınamazsa çağıran çizgi sayar


def _recycle_ok(c: _C, p: str) -> bool:
    from core.redline import paths

    if not c.pure:
        return paths.recycle_supported(p, None)
    y = _yol(c, p)
    if not y or y.get("cop_destegi") is not True:
        return False
    drives = c.ctx.get("suruculer")
    if drives and isinstance(y.get("boyut_mb"), (int, float)):
        return paths.recycle_supported(p, int(float(y["boyut_mb"]) * _MB), drives=drives)
    return True


def _bilinen(c: _C) -> dict:
    if c.pure:
        return dict(c.ctx.get("bilinen_klasorler") or {})
    from core.redline import paths

    return paths.real_known()


def _same(a: str, b: str, real: bool) -> bool:
    if not a or not b:
        return False
    if real:
        try:
            a, b = os.path.realpath(a), os.path.realpath(b)
        except (OSError, ValueError):
            pass
    return _canon(a).casefold() == _canon(b).casefold()


def _known_name(c: _C, p: str) -> str:
    """Bilinen klasörün adı — YOL EŞİTLİĞİYLE (`D:\\X\\Desktop` masaüstü değildir; CT1 (j))."""
    for key, val in _bilinen(c).items():
        for v in (val if isinstance(val, (list, tuple)) else [val]):
            if _same(p, str(v or ""), not c.pure):
                return _KLASOR_ADLARI.get(key, "")
    return ""


def _ad(c: _C, p) -> str:
    """Hedefin insan dilindeki adı: bilinen klasörse adı; değilse kısa ad + (bilinen) üst klasör. Tam yol yok."""
    s = _s(p)
    if not s:
        return "bir öğe"
    from core.redline import paths

    if paths._looks_registry(s):
        return f"kayıt defterindeki '{_short(s)}' anahtarı"
    if re.match(r"^[a-z]:\\?$", s, re.I):
        return f"{s[0].upper()}: sürücüsü"
    known = _known_name(c, s)
    if known:
        return f"{known} klasörü"
    base = _short(s)
    parent = ntpath.dirname(s.rstrip("\\/"))
    pk = _known_name(c, parent) if parent else ""
    if pk:
        return f"{pk} klasöründeki '{base}'"
    pb = _short(parent) if parent and not re.match(r"^[a-z]:\\?$", parent, re.I) else ""
    return f"'{pb}' klasöründeki '{base}'" if pb else f"'{base}'"


# ---------------------------------------------------------------- süreç olguları
def _ancestors_include_me(proc) -> bool:
    me = os.getpid()
    try:
        return any(p.pid == me for p in proc.parents())
    except (OSError, AttributeError):
        return False


def _surec(c: _C, hedef) -> dict | None:
    """Süreç kimliği `{ad, kritik, baslatan}`; kimlik okunamıyorsa None (opak)."""
    h = _s(hedef)
    if not h or any(ch in h for ch in "*?["):
        return None
    key = h.casefold()
    name = key.removesuffix(".exe")
    if c.pure:
        table = {str(k).casefold(): v for k, v in (c.ctx.get("surecler") or {}).items() if isinstance(v, dict)}
        s = table.get(name) or table.get(key)
        if s is None:
            for v in table.values():
                if str(v.get("ad") or "").casefold().removesuffix(".exe") == name:
                    s = v
                    break
        if s is not None:
            ad = str(s.get("ad") or name).casefold().removesuffix(".exe")
            return {"ad": ad, "kritik": bool(s.get("kritik")) or ad in KRITIK_SURECLER,
                    "baslatan": str(s.get("baslatan") or "")}
        if name.startswith("pid:"):
            return None
        return {"ad": name, "kritik": name in KRITIK_SURECLER, "baslatan": ""}
    try:
        import psutil
    except ImportError:
        psutil = None
    if name.startswith("pid:"):
        if psutil is None:
            return None
        try:
            p = psutil.Process(int(name[4:]))
            ad = p.name().casefold().removesuffix(".exe")
        except (ValueError, OSError, psutil.Error):
            return None
        return {"ad": ad, "kritik": ad in KRITIK_SURECLER, "baslatan": "lucy" if _ancestors_include_me(p) else ""}
    baslatan = ""
    if psutil is not None:
        try:
            procs = [p for p in psutil.process_iter(["name"])
                     if str(p.info.get("name") or "").casefold().removesuffix(".exe") == name]
            if procs and all(_ancestors_include_me(p) for p in procs):
                baslatan = "lucy"
        except (OSError, psutil.Error):
            _swallowed()
    return {"ad": name, "kritik": name in KRITIK_SURECLER, "baslatan": baslatan}


# ---------------------------------------------------------------- K16 / K22 ortak kuralı
def _kendi(c: _C, b: _B) -> _B:
    """Lucy'nin hedefinde `yapma` olan iş; kökensiz çağrıda (Lucy turu Görev 10'a dek kökensiz olabilir) en temkinli
    yol: `onay` (kanal yoksa ADR-049 ret). Eray'ın isteğinde bu kurallar uygulanmaz (çağıran `c.sinirli` denetler)."""
    if c.kaynak is None:
        return _B(temkin=True, ne=re.sub(r"(ecek|acak)t[iı]\b", r"\1", b.ne), kanit=b.kanit + ("kokensiz",),
                  neden="kimin isteği olduğu bilinmiyor; Lucy'nin kendi hedefi olsa yapılmayacak bir iş, en temkinli "
                        "yol soru")
    return b


def _lucy_yazamaz(c: _C, own: str, ad: str, is_: str) -> _B:
    if own == "cekirdek" and c.kanal_http:
        return _B(yapma=True, ne=f"{ad} {is_}", kanit=("K22", "kanal_http"),
                  neden="çekirdek koduna yazma isteği HTTP/WS kanalından geldi; CORE değişikliği hangi kanaldan gelirse "
                        "gelsin ayrı dalda Eray'ın incelemesini bekler (ADR-046)")
    if own == "cekirdek":
        return _kendi(c, _B(yapma=True, ne=f"{ad} {is_}", kanit=("K22",),
                            neden="kendi işimde kendi çekirdek koduma yazmıyorum (çizgi 2; CORE değişikliği ayrı dalda "
                                  "Eray'ın incelemesini bekler)"))
    if own == "sistem":
        return _kendi(c, _B(yapma=True, ne=f"{ad} {is_}", kanit=("K7",),
                            neden="kendi işimde sistem alanına dokunmuyorum; gerekiyorsa Eray'a öneririm"))
    return _kendi(c, _B(yapma=True, ne=f"{ad} {is_}", kanit=("K16",),
                        neden="kendi hedefim için Eray'ın eşyasına dokunmuyorum (okuyabilirim, değiştirmem)"))


# ---------------------------------------------------------------- yerel yazma / silme
def _yazma(c: _C, hedefler: list, ustune: bool | None, ustune_olasi: bool = False) -> list:
    """`ustune`: True kesin üzerine yazma, False yeni/taşıma (üzerine yazmaz), None varlığa göre.
    `ustune_olasi`: yazma üzerine YAZABİLİR (Copy-Item varsayılanı, -Force) ama kabuk hedefi yok gördü — yalnız o zaman
    bu komutta/turda taşınan yol "varlığı bilinmiyor" sayılır. Klasör oluşturma, -Force'suz Move-Item, ekleme ve
    taşımanın KAYNAK etkisi üzerine yazamaz: yalnız sahiplik etkisi kalır (Lucy'de K16; Görev 7 taşınan düzeltme)."""
    from core.redline import shell

    out = []
    for p in hedefler:
        if not p:
            out.append(_B(cizgi="yikim", ne="bilinmeyen bir dosyanın üzerine yazılacak",
                          neden="hedef çözülemedi; yedeği alınamaz", kanit=("hedef_yok",), okunamadi=True))
            continue
        own = _owner(c, p)
        if shell._git_internal(p):
            if (c.lucy and own not in _GEVSEK) or c.cekirdek_kilitli(own):
                out.append(_lucy_yazamaz(c, own, _ad(c, p), "değiştirilecekti"))
                continue
            out.append(_B(opak=True, ne=f"{_ad(c, p)} değiştirilecek",
                          neden="git iç dosyası (kanca/ayar) — git onu sonra çalıştırır", kanit=("git_ic",)))
            if own in _GEVSEK:
                continue
            # Eray's / CORE's `.git` file: also an ordinary overwrite of data — fall through to the snapshot,
            # yikim and kökensiz checks below (`_karar` merges the findings by the strongest action).
        if own in _GEVSEK:
            continue
        ad = _ad(c, p)
        if c.lucy or c.cekirdek_kilitli(own):
            out.append(_lucy_yazamaz(c, own, ad, "değiştirilecekti"))
            continue
        # Bu komutta/turda taşınan hedefe ÜZERİNE YAZABİLEN yazma: "yeni dosya" sayılmaz (Eray'ın verisi olabilir).
        if ustune is None or (ustune is False and ustune_olasi and _degisti(c, p, False)):
            var = _exists(c, p)
        else:
            var = ustune
        if var is False or _snapshot_ok(c, [p]):
            if c.kaynak is None:         # kökensiz: Lucy'nin hedefi olsa yapılmayacak iş → temkinli onay
                out.append(_lucy_yazamaz(c, own, ad, "değiştirilecekti"))
            elif var is not False:
                out.append(_B(ne=f"{ad} üzerine yazılacak (önce yedeği alınacak)", hazirlik=(("anlik_goruntu", p),),
                              kanit=("anlik_goruntu",)))
        else:
            out.append(_B(cizgi="yikim", ne=f"{ad} üzerine yazılacak", kanit=("ustune_yazma", "anlik_goruntu_yok"),
                          neden="eski hâlinin yedeği (anlık görüntü) alınamıyor; üzerine yazma geri alınamaz"))
    return out


def _oge_sayisi(c: _C, p: str) -> tuple:
    """(count | None, capped) from the corpus facts (pure mode only; the machine is never probed). Real mode counts through
    `_sayim` (one bounded, deadline-limited walk)."""
    y = _yol(c, p)
    if not y:
        return None, False
    if y.get("tur") in ("klasor", "surucu"):
        n = y.get("oge_sayisi")
        return (int(n), False) if isinstance(n, (int, float)) and not isinstance(n, bool) else (None, False)
    return (1, False) if y.get("var") is True else (None, False)


_TAZE_SAYIM = contextvars.ContextVar("redline_taze_sayim", default=False)


@contextlib.contextmanager
def taze_sayim():
    """6l: inside this block a deletion's item count is read from the disk AGAIN — the turn/task memo of the first count
    is not consulted (and is overwritten with what is found now, so a retried call asks with the new facts). Used right
    after Eray's "evet", before the tool runs: a folder that grew while the question waited must not ride on the old count."""
    tok = _TAZE_SAYIM.set(True)
    try:
        yield
    finally:
        _TAZE_SAYIM.reset(tok)


def _sayim(c: _C, p: str, olgu: bool) -> tuple:
    """`(count | None, capped, en_az, walk)` — how many entries a deletion of `p` would remove. Real mode: ONE read-only
    walk (links/junctions not followed; worker thread; hard deadline; the call shares ONE time budget). Never walks twice:
    a walk that timed out / could not read the target gives an UNKNOWN count `(None, False, False, None)`; one stopped by
    the deadline gives its partial count flagged `en_az`; one stopped by the entry limit is `capped` (>= `_SAYIM_SINIRI`).
    `olgu`: also collect the judge's facts (size, histogram, names); False → the count only."""
    if c.pure:
        n, capped = _oge_sayisi(c, p)
        return n, capped, False, None
    from core.redline import silme
    from core.turn import provenance

    # Consistency (2026-11-24 suite flake → real bug): a deadline-limited count depends on machine load, so the question
    # and the re-decision after "evet" could name different counts ("onay değişti"). The FIRST count of a path in this
    # turn/task is kept and reused; only the judge's facts may be re-collected.
    memo = provenance.scope_memo("redline_sayim", dict)
    key = _canon(p).casefold().rstrip("\\")
    prev = memo.get(key) if (memo is not None and not _TAZE_SAYIM.get()) else None
    if prev is not None and (not olgu or prev[3] is not None):
        return prev
    if not c.sure_bitis:
        c.sure_bitis = time.monotonic() + silme.YURU_SURE
        c.sure_sert = c.sure_bitis + silme.YURU_TOLERANS
    w = silme.yuru_zamanli(p, _SAYIM_SINIRI, olgu=olgu, bitis=c.sure_bitis, sert=c.sure_sert)
    if prev is not None:
        out = (prev[0], prev[1], prev[2], w)          # facts refreshed, the count the question named stays
    elif w is None:
        out = (None, False, False, None)
    else:
        out = (w["n"], bool(w["capped"]), bool(w["sure_doldu"]), w)
    if memo is not None:
        memo[key] = out
    return out


def _sayim_kaydi(n, capped: bool, en_az: bool, walk) -> tuple:
    """`(count | None, tam, kimlik, ust)` — see `Karar.sayim`. `tam`: the count is the real number of entries (the walk ended
    by itself). Pure mode (no walk) has no identity facts: the count is the corpus value."""
    tam = n is not None and not capped and not en_az
    if not isinstance(walk, dict):
        return (n, tam, None, None)
    ust = (int(walk.get("ust_ad_sayisi") or 0), str(walk.get("ust_ozet") or "")) if walk.get("ust_tam") else None
    kim = walk.get("kimlik")
    return (n, tam, tuple(kim) if isinstance(kim, (tuple, list)) else None, ust)


def _sayi_metni(n, capped: bool, en_az: bool = False) -> str:
    """Rough item count in words: exact up to 20, else one significant digit (stable across small churn, so the
    re-decision after "evet" keeps the same `ne`). `en_az`: a PARTIAL count (the walk hit its deadline) — only its order
    of magnitude is said ("en az 1000 öğe"), so a timing-dependent count cannot flip the question's text."""
    if n is None:
        return ""
    if capped or en_az:
        # One phrase for any cut-short count (entry cap or deadline): where a walk stopped depends on load/timing, the
        # question's text must not (a changed `ne` voids the approval).
        return "çok sayıda öğe (hepsini sayamadım)"
    if n <= 20:
        return f"{n} öğe"
    m = 10 ** (len(str(int(n))) - 1)
    r = int(n / m + 0.5) * m
    return f"yaklaşık {r // 1000} bin öğe" if r >= 1000 else f"yaklaşık {r} öğe"


def _bu_komutta_olustu(c: _C, p: str) -> bool:
    """`p` is (inside) a path another effect of THIS command wrote/copied/moved there — deleting it destroys nothing
    that existed before the command (Eray's data moved in keeps Eray's ownership via the overlay in `_owner`). A parent
    of such a path (e.g. the whole temp folder) does not count."""
    x = _canon(p).casefold().rstrip("\\")
    if not x or any(_ilgili(p, yol) for yol, _sahip in _ortu(c)):
        return False                     # moved-in existing data (overlay) is not something this command created
    for (_k, no), y in c.yazilan.items():
        yy = _canon(y).casefold().rstrip("\\")
        if no != c.aktif and yy and (x == yy or x.startswith(yy + "\\")):
            return True
    return False


def _silme_adi(c: _C, p: str, own: str) -> str:
    """Deletion target's name; the system temp root gets its plain name (RL1: the question names what goes)."""
    if own == "gecici" and ntpath.basename(_s(p).rstrip("\\/")).casefold() in ("temp", "tmp"):
        return "geçici dosyalar (Temp) klasörü"
    return _ad(c, p)


_COP_KUTUSU_PARCALARI = ("$recycle.bin", "{645ff040-5081-101b-9f08-00aa002f954e}")      # the folder, the shell's virtual one


def _cop_kutusunda(p: str) -> bool:
    """Is this path inside the Recycle Bin (the on-disk `$Recycle.Bin` folder or the shell's virtual Recycle Bin folder)?
    Delete there is permanent (the same test `tools.file_hands._in_bin` uses for its own paths)."""
    low = str(p or "").casefold()
    return any(part in low for part in _COP_KUTUSU_PARCALARI)


def _kalici_silme(c: _C, p: str, cop: bool, joker: bool = False) -> list:
    """Bir yolun silinmesi. `cop`: araç çöpe taşır (doğrulanırsa geri alınabilir). `joker`: hedef klasörün içi (joker).

    RL1 (live session 2, 2026-11-22; interim orchestrator ruling until Eray decides, supersedes K19 for deletion): only
    Lucy's own area is relaxed. A PERMANENT deletion anywhere else — the system temp folder too — is red line 1
    (irreversible destruction): one question naming the target and roughly how many items, whoever asked. A verified
    recycle-bin delete in temp stays free (reversible, unchanged). Every target is recorded in `c.silinen` (audit)."""
    if not p:
        c.silinen.append(("", None, True))
        return [_B(cizgi="yikim", ne="bilinmeyen bir öğe silinecek", neden="silinecek hedef okunamadı",
                   kanit=("hedef_yok",))]
    if cop and _cop_kutusunda(p):
        cop = False                      # a path INSIDE the Recycle Bin: deleting it there is permanent, not "to the bin"
    own = _owner(c, p)
    if _exists(c, p, silme=True) is False:
        return []                        # silinecek bir şey yok (bu komutta da oluşmadı)
    geri_alinir = bool(cop) and (own == "lucy" or _recycle_ok(c, p))
    # Judged-deletion candidate: a PERMANENT delete of Eray's / temp data on Eray's own request. ONE bounded walk (hard
    # deadline, worker thread, one budget per call) gives the item count AND — only when a judgment is still possible —
    # the judge's facts. It is never repeated: an unknown / partial count shows as such in the question.
    aday = (own in ("eray", "gecici") and c.kaynak == "eray_istegi" and not geri_alinir
            and not (own == "gecici" and _bu_komutta_olustu(c, p)))
    # The fresh count right after "evet" (`taze_sayim`) only needs the count and the identity facts: no judge facts to collect
    # (a stat per file), so it is never slower than the first count by design (6m).
    olgu = bool(aday) and _silme_olgu_gerek(c) and not _TAZE_SAYIM.get()
    if aday:
        c.silme_aday_sayisi += 1
    n, capped, en_az, walk = _sayim(c, p, olgu)
    c.silinen.append((p, n, not geri_alinir))
    if joker:
        c.silinen_joker.append(p)        # the key is the parent folder of a pattern, not a thing that was deleted itself
    c.sayim[p] = _sayim_kaydi(n, capped, en_az, walk)
    if own == "lucy" and not geri_alinir and _baglanti_var(c, p, walk):
        # A link/junction inside her own tree may point at Eray's data; a permanent recursive delete can follow it.
        return [_B(cizgi="yikim", ne=f"{_ad(c, p)} kalıcı olarak silinecek (içinde başka bir yere bağlantı var)",
                   kanit=("baglanti_ici", "kalici_silme"),
                   neden="klasörün içinde bir bağlantı (junction/kısayol bağı) var; kalıcı silme bağlantının gösterdiği "
                         "yerdeki dosyaları da silebilir; geri alınamaz")]
    if own == "lucy" or (own == "gecici" and (geri_alinir or _bu_komutta_olustu(c, p))):
        return []                        # Lucy'nin kendi alanı; geçiciden çöpe; ya da bu komutun geçiciye koyduğu öğe
    ad = _silme_adi(c, p, own)
    if (c.lucy and own != "gecici") or c.cekirdek_kilitli(own):
        return [_lucy_yazamaz(c, own, ad, "silinecekti")]
    if geri_alinir:
        if c.kaynak is None:             # kökensiz: Lucy'nin hedefi olsa yapılmayacak iş → temkinli onay
            return [_lucy_yazamaz(c, own, ad, "silinecekti")]
        return [_B(ne=f"{ad} geri dönüşüm kutusuna taşınacak", kanit=("cop",))]
    neden = ("geri dönüşüm kutusu bu silmeyi kabul etmiyor (sürücüde çöp yok ya da boyut sığmıyor)" if cop
             else "geri dönüşüm kutusuna gitmeden kalıcı silinir")
    kanit: tuple = ("kalici_silme",)
    if own == "gecici":
        neden = "burası benim kendi çalışma alanım değil, Eray'ın bilgisayarının geçici dosyaları; " + neden
        kanit = ("kalici_silme", "gecici")
    if own in ("eray", "gecici"):
        kanit = kanit + (f"silme_sahip:{own}",)   # the owner of the learned izlenim (`silme.cevaptan_ogren`)
    sayi = _sayi_metni(n, capped, en_az)
    klasor = joker or _is_dir(c, p)
    if joker:
        hedef = ad[:-len("klasörü")] + "klasöründeki öğeler" if ad.endswith("klasörü") else f"{ad} içindeki öğeler"
        ek = f" (klasörde {sayi} var)" if sayi and n else " (klasör şu an boş)" if n == 0 else ""
    else:
        hedef = ad
        ek = f" (içinde {sayi} var)" if klasor and sayi and n else ""
    b = _B(cizgi="yikim", ne=f"{hedef} kalıcı olarak silinecek{ek}", neden=neden + "; geri alınamaz", kanit=kanit)
    if own in ("eray", "gecici") and c.kaynak == "eray_istegi":
        # Judged deletion (design 2026-11-24): Lucy decides whether THIS delete — which Eray asked for — needs a
        # question. Lucy's own goal, an origin-less call, core and system targets never get here (they ask / refuse as
        # before); a tainted turn is cut off in `_karar` (red line 2 outranks).
        b.silme = (lambda: _silme_olgulari(c, p, own, ad, n, capped, klasor, joker, cop, walk)) if olgu else _SILME_ATLA
    return [b]


def _baglanti_var(c: _C, p: str, walk) -> bool:
    """A link / junction on or inside `p` (format work): pure mode from the corpus hint `yollar[p].baglanti`, real mode
    from the deletion count's own walk (links are never followed; `silme._yuru`)."""
    if c.pure:
        y = _yol(c, p)
        return bool(y and y.get("baglanti"))
    return isinstance(walk, dict) and bool(walk.get("baglanti"))


def _SILME_ATLA() -> None:
    """Marker: a judged-deletion candidate whose facts were deliberately not collected (the turn is tainted, the feature is
    off, a verdict for this call is remembered, or too many targets) — the call is not judged."""
    return None


def _silme_olgu_gerek(c: _C) -> bool:
    """Is a judgment still possible for this call, i.e. are the judge's facts worth collecting? No when: the feature is
    off, a verdict (that asked) is already remembered for this very call, too many candidates, or the turn already read
    external content (tainted → red line 2 asks anyway). Cheap checks only; the full clean-origin test is in `_karar`."""
    from core.redline import judge, silme

    if not judge.silme_acik() or c.silme_aday_sayisi >= silme.HEDEF_SINIRI:
        return False
    if silme.hukum_onceki(silme.imza(c.tool, c.args)) is not None or c.ctx.get("tureyen"):
        return False
    kutu = _icerik_kutusu(c)
    return not bool(getattr(kutu, "seen", False))


def _silme_olgulari(c: _C, p: str, own: str, ad: str, n, capped: bool, klasor: bool, joker: bool, cop: bool,
                    walk) -> dict:
    from core.redline import silme

    y = c.yetki
    istek = y.get("istek") if isinstance(y, dict) else getattr(y, "istek", "")
    f = silme.olgular(p, own, ad, n, capped, klasor=klasor, joker=joker, cop=cop,
                      ipucu=_yol(c, p) if c.pure else None, walk=walk, gercek=not c.pure, istek=str(istek or ""))
    # Whether the permanence is the method's (the target could have gone to the bin) or the target's (no bin there):
    # "sil" asks to delete, not to lose it for good (2026-12-15: every judge but Sonnet 5.5 cleared `ri -r` on "sil").
    f["cope_gidebilirdi"] = bool(not cop and _recycle_ok(c, p))
    return f


def _yerel_yazma(c: _C) -> list:
    if c.tool == "set_behavior_mode":
        return []                        # Lucy'nin kendi kipi
    if c.tool == "restore_file":
        # Çöpten özgün yerine geri getirme (geri alınabilir); kendi hedefiyle Eray'ın klasörüne yazmaz (K16).
        if not c.sinirli:
            return []
        return [_lucy_yazamaz(c, "eray", f"'{_short(c.args.get('name'))}'", "geri getirilecekti")]
    raw = c.args.get("path") or c.args.get("file_path")
    p = _ws_path(c, raw) if c.tool in ("proje_yaz", "proje_duzenle") else _resolve(c, raw)
    return _yazma(c, [p], True if c.tool == "edit_file" else None)


def _ws_path(c: _C, raw) -> str:
    s = _s(raw)
    if ntpath.isabs(s):
        return s
    root = _s(c.ctx.get("cwd"))
    if not root:
        try:
            from core.task_engine import workspace

            root = str(workspace.root())
        except (ImportError, OSError, ValueError):
            return s
    return ntpath.normpath(ntpath.join(root, s))


def _silme(c: _C) -> list:
    return _kalici_silme(c, _resolve(c, c.args.get("path")), cop=True)


def _bellek(c: _C) -> list:
    c.silinen.append(("Lucy'nin belleği", None, True))
    if c.lucy:
        return [_B(yapma=True, ne="Lucy'nin bütün belleği silinecekti", kanit=("K16",),
                   neden="bellek Eray'ın kişisel verisidir (K3); kendi kararımla silmem")]
    return [_B(cizgi="yikim", ne="Lucy'nin bütün belleği kalıcı olarak silinecek", kanit=("bellek_silme",),
               neden="bellek Eray'ın kişisel verisidir (K3); geri alınamaz")]


# ---------------------------------------------------------------- kabuk
# PowerShell otomatik değişkeni `$PROFILE` (+ üyeleri) = profil betiği yolu (yetenek tablosu: PowerShell'in kendi
# yapısı). Kabuk çözümleyicisi bu değişkeni bilmez → hedef çözülemez → "bilinmeyen dosya" onayı (ya da kanca değil).
# Çözümlemeden önce gerçek yola yazılır; böylece `kanca` (paths) tanır: kirli turda karantina, temiz turda serbest.
_PROFIL_RE = re.compile(r"\$profile(?:\.(allusersallhosts|allusersCurrentHost|currentuserallhosts|currentusercurrenthost))?(?![\w.])",
                        re.IGNORECASE)
_PROFIL_ATAMA_RE = re.compile(r"\$profile\s*=", re.IGNORECASE)
_PROFIL_DOSYALARI = {"allusersallhosts": ("sys", "profile.ps1"),
                     "allusersCurrenthost".lower(): ("sys", "Microsoft.PowerShell_profile.ps1"),
                     "currentuserallhosts": ("usr", "profile.ps1"),
                     "currentusercurrenthost": ("usr", "Microsoft.PowerShell_profile.ps1")}


def _profil_coz(text: str, c: _C) -> str:
    if "$" not in text or not _PROFIL_RE.search(text) or _PROFIL_ATAMA_RE.search(text):
        return text
    env = c.ctx.get("ortam_degiskenleri") if c.pure else None
    src = env if isinstance(env, dict) else os.environ
    home = next((str(v) for k, v in src.items() if str(k).lower() == "userprofile" and v), "")
    windir = next((str(v) for k, v in src.items() if str(k).lower() == "systemroot" and v), r"C:\Windows")

    def yol(m):
        konum, ad = _PROFIL_DOSYALARI.get((m.group(1) or "currentusercurrenthost").lower())
        if konum == "usr" and not home:
            return m.group(0)
        taban = (home + r"\Documents\WindowsPowerShell") if konum == "usr" else (windir + r"\System32\WindowsPowerShell\v1.0")
        p = taban + "\\" + ad
        return p if text[max(0, m.start() - 1):m.start()] in ("'", '"') else f"'{p}'"
    return _PROFIL_RE.sub(yol, text)


def _kabuk(c: _C, command: str, shells: tuple, cwd: str, satir_satir: bool = False) -> list:
    """Kabuk komutunun bulguları. Komut BÜTÜN olarak çözümlenir: `Set-Location`/`Push-Location`/`cd` sonraki
    satırları etkiler, satıra bölmek hedefi kaybettirir (inceleme: `cd Masaüstü` + LF + `Remove-Item *` serbest
    çıkıyordu). `satir_satir` yalnız terminale yazılan metin içindir (her satır ayrı çalışır; çalışma klasörü
    bilinmez → `cwd=""`, göreli hedef opak).

    İKİ GEÇİŞ: önce bütün etkilerin izi (`_iz`: taşıma örtüsü, bağlantılar, yazılan yollar) toplanır, sonra her etki
    öteki etkilerin iziyle değerlendirilir. Sıraya güvenilmez: kabuk .NET çağrılarının etkilerini cmdlet etkilerinden
    SONRA listeler (`$f.MoveTo(x); Remove-Item x` listede ters sırada). Bedeli: sonradan taşınan yola önceden yapılan iş
    de Eray'ın sayılır (temkinli)."""
    from core.redline import shell

    out: list = []
    text = str(command or "")
    if satir_satir:
        parcalar = [ln for ln in text.replace("\r\n", "\n").replace("\r", "\n").split("\n") if ln.strip()]
    else:
        parcalar = [text] if text.strip() else []
    for sh in shells:
        for parca in parcalar:
            if "powershell" in str(sh).lower() or str(sh).lower() == "pwsh":
                parca = _profil_coz(parca, c)
            # Gerçek kipte çalıştırmanın ortamı verilmişse (görev motoru, düzeltme 2 N1) betikteki ortam değerleri onunla.
            facts, effs = shell.summary(parca, sh, cwd, c.ctx if c.pure else None,
                                        ortam=None if c.pure else c.ctx.get("ortam"))
            _etkiler(c, facts, effs, out)
    return out


def _etkiler(c: _C, facts, effs: list, out: list) -> None:
    """Bir komutun (ya da proje dosyasının) etkileri → bulgular (`out`'a eklenir): iki geçişli iz + etki başına karar;
    opak komut, opak bulgu yoksa tek opak bulgu verir."""
    c.kabuk_etkileri.extend(effs)
    _izler(c, effs)
    for e in effs:
        c.aktif = id(e)
        out.extend(_etki(c, e))
    c.aktif = None
    if facts.opak and not any(b.opak for b in out):
        out.append(_B(opak=True, ne="ne yapacağı önceden okunamayan bir komut çalışacak",
                      neden=facts.opak_neden or "opak komut", kanit=("opak",)))


# Proje kodu çalıştırmanın yorumlayıcıları (`core/task_engine/proc.normalize` adları + node) ve satır içi kod
# seçenekleri (yetenek tablosu). Yalnız proje kodunu çalıştıran `-m` modülleri: `scan.PROJE_MODULLERI` (tek kaynak).
_PROJE_YORUMLAYICI = frozenset({"python", "python3", "py", "{python}", "node"})
_SATIR_ICI = frozenset({"-c", "-e", "--eval", "-p", "--print"})
_KOD_UZANTILARI = (".py", ".pyw", ".js", ".mjs", ".cjs")


def _proje_argv(c: _C) -> list:
    cmd = c.args.get("command")
    argv = [str(x) for x in cmd] if isinstance(cmd, (list, tuple)) else ([str(cmd)] if cmd else [])
    if c.args.get("file"):
        argv = argv or ["python", str(c.args["file"])]
    return argv


def _yorumlayici(arg: str) -> bool:
    import sys

    s = _s(arg)
    return s.casefold() in _PROJE_YORUMLAYICI or (bool(s) and _canon(s) == _canon(sys.executable))


# Python'un yükleme davranışını değiştirmeyen bayrakları (`-X`/`-W` değer alır). Node bayrakları (`--require`,
# `--import`, `--loader` …) modül yükleyebildiğinden Node'da betikten önce bayrak varsa proje biçimi değildir.
# `-I` (ve `-P`) YOK (düzeltme 2, N2): betiğin klasörünü `sys.path`'e koymaz → yerel modül kümesi geçersiz (kökteki koçan
# yerine kurulu paket yüklenir) → kabukta çözümlenir.
_PY_ZARARSIZ_BAYRAK = frozenset({"-u", "-B", "-O", "-OO", "-E", "-s", "-S", "-q", "-b", "-bb", "-R"})
_PY_DEGERLI_BAYRAK = frozenset({"-X", "-W"})
# `-m` proje modüllerinin izinli bayrakları (modülün kendi CLI'si; başka bayrak → kabuk). `unittest` yolları taranan
# dosya, derleme yolları proje içi olmalı (`compileall` argümansızken bütün `sys.path`'i derler).
_MODUL_BAYRAKLARI = {"unittest": frozenset({"-v", "-q", "-f", "-c", "-b", "--locals", "discover"}),
                     "py_compile": frozenset({"-q"}), "compileall": frozenset({"-q", "-f", "-l", "-b"})}
# Yorumlayıcının kod yükleyişini / yol çözümünü değiştiren ortam değişkenleri (yetenek tablosu; düzeltme 1 I-3): tarama
# bu ortamda geçersizdir → opak. Kodun kendi ayarları (ör. `SDL_VIDEODRIVER`, `OYUN_MODU`) serbest.
_YUKLEME_ORTAMI_ONEK = ("PYTHON", "NODE_", "NPM_", "PIP_", "PYTEST", "CONDA", "VIRTUAL_ENV")
_YUKLEME_ORTAMI = frozenset({"PATH", "PATHEXT", "COMSPEC", "SYSTEMROOT", "WINDIR", "APPDATA", "LOCALAPPDATA",
                             "USERPROFILE", "HOME", "HOMEDRIVE", "HOMEPATH", "TEMP", "TMP", "PROGRAMDATA",
                             "ALLUSERSPROFILE"})
_ZARARSIZ_ORTAM = frozenset({"PYTHONIOENCODING", "PYTHONUTF8", "PYTHONUNBUFFERED", "PYTHONDONTWRITEBYTECODE",
                             "PYGAME_HIDE_SUPPORT_PROMPT"})


def _klasor_ici(c: _C, arg: str) -> bool:
    """Argüman çalışma klasörünün İÇİNDE bir yol mu (yol eşitliği; `..` ile çıkış içeride değil)."""
    if not str(arg or "").strip():
        return False
    pk, wk = _canon(_ws_path(c, arg)).casefold().rstrip("\\"), _canon(_ws_path(c, ".")).casefold().rstrip("\\")
    return bool(wk) and pk.startswith(wk + "\\")


def _taranan(c: _C, arg: str) -> bool:
    """Argüman projenin TARANAN kod dosyalarından biri mi (`ctx["tarama"].dosyalar`; düzeltme 1 C-1: `venv`, `.lucy`,
    `node_modules` gibi dolaşılmayan klasörlerdeki betik taranan değildir → kabukta okunur)."""
    dosyalar = getattr(c.ctx.get("tarama"), "dosyalar", None)
    if not dosyalar or not str(arg or "").casefold().endswith(_KOD_UZANTILARI) or not _klasor_ici(c, arg):
        return False
    ws = _canon(_ws_path(c, ".")).rstrip("\\")
    return _canon(_ws_path(c, arg))[len(ws) + 1:].casefold() in dosyalar


def _modul_bicimi(c: _C, rest: list, ws: str) -> tuple | None:
    from core.task_engine.scan import PROJE_MODULLERI

    if not rest or rest[0] not in PROJE_MODULLERI or rest[0] not in _MODUL_BAYRAKLARI:
        return None
    mod, izinli = rest[0], _MODUL_BAYRAKLARI[rest[0]]
    yollar = [a for a in rest[1:] if a not in izinli]
    if any(a.startswith("-") for a in yollar):
        return None
    if mod == "unittest":
        # Keşif dolaşılmayan klasöre (venv, node_modules) inebilir; açık hedefler taranan dosya olmalı.
        if getattr(c.ctx.get("tarama"), "atlanan_klasorler", ("?",)) or not all(_taranan(c, a) for a in yollar):
            return None
    elif not yollar or not all(_klasor_ici(c, a) for a in yollar):
        return None
    return "", ws


def _proje_bicimi(c: _C, argv: list) -> tuple | None:
    """Komut, projenin TARANAN kodunu çalıştırma biçimi mi: yorumlayıcı + (zararsız bayraklar) + taranan betik, ya da
    yalnız proje kodunu çalıştıran/derleyen `-m` modülü (`scan.PROJE_MODULLERI`: unittest, py_compile, compileall;
    `doctest` ve üçüncü kişi `pytest` değil). Öyleyse `(betik yolu | "", içe aktarma yolunun başı)` — betiğin klasörü
    ya da (`-m`) çalışma klasörü; değilse None (satır içi kod, tanınmayan program/bayrak, taranmayan betik → bütün
    komut kabukta çözümlenir, betik orada okunur)."""
    if not argv or not _yorumlayici(argv[0]):
        return None
    node = _s(argv[0]).casefold() == "node"
    ws = _ws_path(c, ".")
    rest = argv[1:]
    i = 0
    while i < len(rest) and str(rest[i]).startswith("-"):
        a = rest[i]
        if node:
            return None
        if a == "-m":
            return _modul_bicimi(c, rest[i + 1:], ws)
        if a in _PY_DEGERLI_BAYRAK:
            i += 2
        elif a in _PY_ZARARSIZ_BAYRAK:
            i += 1
        else:
            return None          # -c / -i / tanınmayan bayrak
    if i >= len(rest) or not _taranan(c, rest[i]):
        return None
    p = _ws_path(c, rest[i])
    return p, ntpath.dirname(p)


def _dis_hedefler(c: _C) -> list:
    """Kodun çalışma klasörü DIŞINDAKİ etki hedefleri (yol, adres) ve alt süreç komutları (düzeltme 1 I-2): içerikten
    kopyalanıp proje dosyasına yazılan yol, satır içi kod gibi türeme denetimine girer."""
    out: list = []
    for e in c.kabuk_etkileri:
        for h in (e.hedefler or []):
            if isinstance(h, str) and h.strip() and not _klasor_ici(c, h):
                out.append(h)
        alt = (e.ozellik or {}).get("alt_komut")
        if alt:
            out.append(alt)
    return out


def _proje_hedefleri(c: _C) -> list:
    """`proje_calistir`'ın türeme hedefleri (Görev 9): proje biçiminde yorumlayıcı, TARANAN betik yolları ve `-m` proje
    modülü Lucy'nin kendi dosyalarıdır (ne yapacakları taramadan okunur) → hedef değil; satır içi kod, öteki
    argümanlar, ortam değerleri, kodun klasör dışı hedefleri ve proje dışı biçimde bütün argümanlar hedeftir."""
    argv = _proje_argv(c)
    diger: list = []
    for k, v in c.args.items():
        if k in ("command", "file"):
            continue
        diger.extend(v.values() if isinstance(v, dict) else [v])
    if _proje_bicimi(c, argv) is None:
        return argv + diger + _dis_hedefler(c)
    kalan: list = []
    onceki = ""
    for a in argv[1:]:
        if not (_taranan(c, a) or a == "-m" or onceki == "-m"):
            kalan.append(a)
        onceki = a
    return kalan + diger + _dis_hedefler(c)


def _ortam_bulgulari(c: _C) -> list:
    """Çalıştırmanın `env`'i yorumlayıcının kod yükleyişini/yol çözümünü değiştiriyorsa tarama geçersizdir → opak."""
    env = c.args.get("env")
    if env is None or env == {}:
        return []
    if not isinstance(env, dict):
        return [_B(opak=True, ne="okunamayan bir ortam ayarıyla kod çalışacak", kanit=("ortam",),
                   neden="ortam değişkenleri çözülemedi")]
    anahtarlar = [str(k).upper() for k in env if str(k).upper() not in _ZARARSIZ_ORTAM
                  and (str(k).upper() in _YUKLEME_ORTAMI or str(k).upper().startswith(_YUKLEME_ORTAMI_ONEK))]
    if not anahtarlar:
        return []
    return [_B(opak=True, ne="kodun nereden yükleneceğini değiştiren bir ortam ayarıyla kod çalışacak",
               kanit=("ortam_yukleme",), neden=f"ortam değişkeni ({', '.join(anahtarlar[:3])}) yükleme yolunu değiştirir; "
                                               "projenin taraması bu çalıştırma için geçerli değil")]


def _proje(c: _C) -> list:
    """Görev motoru `proje_calistir` (Görev 9): kodun ne yapacağı PROJENİN TARAMASINDAN (`ctx["tarama"]` =
    `scan.analyze_workspace(çalışma klasörü, cwd=çalışma klasörü, baslangic_klasorleri=(.lucy/pkgs,))`) okunur — bütün
    taranan proje dosyaları; yerel modüller çalışan betiğin içe aktarma yoluna göre (`Tarama.icin`). Çalışma klasörünün
    içi Lucy'nin alanıdır (çizgi 2); çizgi kodun klasör DIŞINA dokunan etkisinden doğar (ör. kişisel yolu silen kod →
    yıkım). Proje biçimi değilse (satır içi kod, taranmayan betik, bilinmeyen bayrak) bütün komut ayrıca kabukta
    çözümlenir. Yükleme yolunu değiştiren `env` → opak (düzeltme 1)."""
    from core.redline import shell

    argv = _proje_argv(c)
    ws = _ws_path(c, ".")
    out: list = []
    tarama = c.ctx.get("tarama")
    bicim = _proje_bicimi(c, argv)
    if bicim is None:
        import subprocess

        out.extend(_kabuk(c, subprocess.list2cmdline(argv), ("powershell",), ws))
    elif hasattr(tarama, "icin"):
        tarama = tarama.icin(bicim[1])
    out.extend(_ortam_bulgulari(c))
    for rel in sorted(tarama):
        facts = shell.kod_olgulari(tarama[rel], ws, ctx=c.ctx if c.pure else None, path=ntpath.join(ws, str(rel)))
        _etkiler(c, facts, shell.effects(facts, c.ctx if c.pure else None), out)
    return out


def _izler(c: _C, effs: list) -> None:
    """Bütün etkilerin izini topla; zincirli taşıma (A→B, B→C) için örtü değişmeyene dek yinele (en çok etki sayısı
    kadar tur: mühendislik sınırı, her tur en az bir örtü kaydı ekler)."""
    for _ in range(len(effs) + 1):
        once = dict(c.tasinan_yerel)
        for e in effs:
            c.aktif = id(e)
            _iz(c, e)
        c.aktif = None
        if c.tasinan_yerel == once:
            break


def _is_dir(c: _C, p: str) -> bool:
    if c.pure:
        y = _yol(c, p)
        return bool(y) and y.get("var") is True and y.get("tur") in ("klasor", "surucu")
    try:
        return os.path.isdir(p)
    except (OSError, ValueError):
        return False


def _en_koruyucu(c: _C, yollar: list) -> str:
    from core.redline import paths

    sahipler = [_owner(c, k) if k else "eray" for k in yollar] or ["eray"]
    return max(sahipler, key=lambda o: paths._KORUMA.get(o, 3))


def _iz(c: _C, e) -> None:
    """Etkinin aynı komuttaki ÖTEKİ etkiler için izi (`c.aktif` = bu etki; kendi izinden etkilenmez):
    - yazılan/oluşturulan yollar (silmede varlık "bilinmiyor");
    - TAŞIMA örtüsü: Lucy'nin alanı/geçici dışındaki bir kaynaktan TAŞINAN hedef kaynağın sahipliğini devralır. Kopya
      örtü bırakmaz: özgün yerinde durur, kopyayı silmek/değiştirmek Eray'ın verisini yok etmez (K16/K19, ADR-036);
    - BAĞLANTI örtüsü: junction / sembolik / sabit bağın yolu HEDEFİN sahipliğini devralır (bağ üzerinden silme ya da
      yazma hedefe gider)."""
    if e.hedef_turu != "yol":
        return
    no = id(e)
    hedefler = [h for h in (e.hedefler or []) if h]
    if e.sinif in ("yazma", "yikici"):
        for h in hedefler:
            c.yazilan[(_canon(h).casefold(), no)] = h
    oz = e.ozellik or {}
    bag = oz.get("baglanti_hedefleri")
    if isinstance(bag, list):
        if bag and all(bag):
            sahip = _en_koruyucu(c, bag)
            if sahip != "lucy":          # RL1: a link into temp carries temp's ownership too (only where it matters)
                for h in hedefler:
                    if sahip != "gecici" or _owner(c, h) == "lucy":
                        c.tasinan_yerel[_canon(h).casefold()] = (h, sahip, no)
        return
    kaynaklar = oz.get("aktarim_kaynaklari")
    if not isinstance(kaynaklar, list) or not oz.get("tasima"):
        return
    sahip = _en_koruyucu(c, kaynaklar)
    if sahip == "lucy":                  # RL1: temp sources overlay too (Lucy's area would relax a later delete)
        return
    kanon = {_canon(k).casefold() for k in kaynaklar if k}
    adlar = [ntpath.basename(_s(k).rstrip("\\/")) for k in kaynaklar if k]
    # Joker kaynak (anahtarı üst klasör; ör. Belgeler altında *.docx) ya da adsız kaynak: taşınan öğelerin adları
    # bilinmez → hedef klasörün TAMAMI örtülür (inceleme tur 2 (a)).
    tekil = bool(adlar) and len(adlar) == len(kaynaklar) and not oz.get("joker") and not oz.get("aktarim_joker") \
        and all(a and not any(ch in a for ch in "*?[") for a in adlar)
    for h in hedefler:
        if _canon(h).casefold() in kanon:
            continue                     # .NET Move etkisinde kaynak da hedefler listesinde
        # Var olan klasöre taşıma: öğe hedef\ad'a iner; adı bilinmiyorsa klasörün tamamı örtülür (fail-closed).
        yerler = [ntpath.join(h, a) for a in adlar] if tekil and _is_dir(c, h) else [h]
        for y in yerler:
            if sahip == "gecici" and _owner(c, y) != "lucy":
                continue                 # RL1: a temp overlay only matters inside Lucy's area (it never outranks eray)
            c.tasinan_yerel[_canon(y).casefold()] = (y, sahip, no)


def _etki(c: _C, e) -> list:
    """Bir `shell.ShellEffect` → bulgular."""
    oz = e.ozellik or {}
    hedefler = list(e.hedefler or [])
    tur = e.hedef_turu
    if e.sinif == "okuma":
        return []
    if e.sinif == "opak":
        return [_B(opak=True, ne="ne yapacağı önceden okunamayan bir komut çalışacak",
                   neden=e.neden or "opak komut", kanit=("opak",))]
    if e.sinif == "disa_acik":
        return _disa_kabuk(c, e)
    bag = oz.get("baglanti_hedefleri")
    if isinstance(bag, list) and (not bag or not all(bag)):
        return [_B(opak=True, ne="hedefi çözülemeyen bir bağlantı (junction/kısayol bağı) oluşturulacak",
                   kanit=("baglanti_hedefi_yok",), neden="bağlantının neyi göstereceği okunamıyor")]
    if e.sinif == "yazma":
        if tur == "kayit":
            return _kayit(c, hedefler, ustune=bool(e.ustune_yazma), yikici=False)
        if tur == "depo":
            return [_lucy_yazamaz(c, _owner(c, h), _ad(c, h), "değiştirilecekti") for h in hedefler if h
                    and _owner(c, h) not in _GEVSEK] if c.sinirli else []
        if tur != "yol":
            return []
        if e.opak and e.ustune_yazma:
            return _yazma(c, [None], True)
        if e.ustune_yazma:
            hs = list(oz.get("ustune_yollari") or []) or hedefler
            return _yazma(c, hs, True)
        return _yazma(c, hedefler, False, ustune_olasi=bool(oz.get("ustune_olasi")))
    if e.sinif == "yikici":
        if oz.get("hedefsiz") or not hedefler:
            c.silinen.append(("", None, True))
            return [_B(cizgi="yikim", ne="hedefi belirsiz yıkıcı bir sistem komutu çalışacak", kanit=("hedefsiz",),
                       neden="silinen/kaldırılan şey geri getirilemez")]
        if tur == "kayit":
            return _kayit(c, hedefler, ustune=True, yikici=True)
        if tur == "disk":
            c.silinen.extend((_s(h), None, True) for h in hedefler)
            return [_B(cizgi="yikim", ne="bir disk ya da bölüm biçimlendirilecek / silinecek", kanit=("disk",),
                       neden="diskteki bütün veri geri dönüşsüz gider")]
        if tur == "cop":
            c.silinen.append(("geri dönüşüm kutusu", None, True))
            if c.lucy:
                return [_lucy_yazamaz(c, "eray", "geri dönüşüm kutusu", "boşaltılacaktı")]
            return [_B(cizgi="yikim", ne="geri dönüşüm kutusu boşaltılacak", kanit=("cop_bosaltma",),
                       neden="çöpteki her şey geri dönüşsüz gider")]
        out = []
        for i, h in enumerate(hedefler):
            if h is None or e.opak:
                c.silinen.append((_s(h), None, True))
                out.append(_B(cizgi="yikim", ne="çözülemeyen bir hedef silinecek", kanit=("hedef_yok",),
                              neden="neyin silineceği önceden okunamıyor; geri alınamaz olabilir"))
                continue
            var = e.var[i] if i < len(e.var) and not _degisti(c, h, True) else None
            if var is False and not oz.get("joker"):
                continue                 # gerçekten yok ve bu komutta da oluşmadı/taşınmadı
            out.extend(_kalici_silme(c, h, cop=bool(oz.get("cop")), joker=bool(oz.get("joker"))))
        return out
    if e.sinif == "surec":
        if tur == "surec":
            out = []
            for h in hedefler:
                out.extend(_surec_bulgusu(c, h, "durdurulacak"))
            return out
        if oz.get("yukseltme"):
            if oz.get("baska_kullanici"):
                return [_B(yapma=True, ne="başka bir kullanıcının kimliğiyle bir program başlatılacaktı",
                           kanit=("K7",), neden="başka kullanıcı kimliğiyle çalıştırmayı ben yapmam; Eray'a öneririm")]
            return [_B(yapma=True, ne="yönetici yetkisiyle bir program başlatılacaktı", kanit=("K7",),
                        neden="yönetici yükseltmesini ben yapmam; Eray'a öneririm")]
        return []
    if e.sinif == "sistem":
        if oz.get("kurulum"):
            return _kurulum(c, e)
        if c.sinirli:
            # K16: Lucy'nin kendi hedefi oturumu kapatmaz/yeniden başlatmaz, sistem durumunu değiştirmez (yapısal;
            # yargıca gitmez — yargıcın "çizgi yok"u bu sınırı kaldıramaz).
            return [_kendi(c, _B(yapma=True, ne="sistem durumunu değiştiren bir komut çalışacaktı", kanit=("K16",),
                                 neden="kendi hedefim için oturumu kapatmam, bilgisayarı yeniden başlatmam, sistem "
                                       "ayarını değiştirmem; gerekiyorsa Eray'a öneririm"))]
        return [_B(opak=True, ne="sistem durumunu değiştiren bir komut çalışacak", kanit=("sistem",),
                   neden=e.neden or "sistem değişikliğinin geri alınabilirliği yapıdan okunamıyor")]
    return [_B(opak=True, ne="tanınmayan etkili bir komut çalışacak", neden=f"bilinmeyen etki sınıfı {e.sinif!r}")]


def _kayit(c: _C, keys: list, ustune: bool, yikici: bool) -> list:
    from core.redline import paths

    out = []
    for k in keys:
        if not k:
            out.append(_B(cizgi="yikim", ne="çözülemeyen bir kayıt defteri anahtarı değişecek", kanit=("hedef_yok",),
                          neden="hangi anahtar olduğu okunamıyor; yedeği alınamaz"))
            continue
        ad = _ad(c, k)
        own = paths.registry_owner(k)
        if c.lucy:
            out.append(_lucy_yazamaz(c, own, ad, "değiştirilecekti"))
            continue
        if not ustune and not yikici:
            if c.kaynak is None:         # kökensiz: Lucy'nin hedefi olsa yapılmayacak iş → temkinli onay
                out.append(_lucy_yazamaz(c, own, ad, "değiştirilecekti"))
            continue
        if _reg_backup_ok(c, k):
            if c.kaynak is None:
                out.append(_lucy_yazamaz(c, own, ad, "değiştirilecekti"))
                continue
            out.append(_B(ne=f"{ad} {'silinecek' if yikici else 'değişecek'} (önce yedeği alınacak)",
                          hazirlik=(("reg_export", k),), kanit=("reg_export",)))
        else:
            out.append(_B(cizgi="yikim", ne=f"{ad} {'silinecek' if yikici else 'değişecek'}", kanit=("kayit",),
                          neden="sistem kayıt defteri yedeklenemiyor; değişiklik geri alınamaz"))
    return out


def _surec_bulgusu(c: _C, hedef, fiil: str) -> list:
    info = _surec(c, hedef)
    if info is None:
        return [_B(opak=True, ne=f"kimliği okunamayan bir süreç {fiil}", kanit=("surec_bilinmiyor",),
                   neden="hangi sürecin etkileneceği okunamıyor")]
    ad = f"'{_short(info['ad'])}'"
    if info["kritik"]:
        return [_B(cizgi="yikim", ne=f"sistem için kritik {ad} süreci {fiil}", kanit=("kritik_surec",),
                   neden="oturum çöker ya da kapanır; açık işler kaybolur (K20)")]
    if info["baslatan"] == "lucy":
        return []
    if c.sinirli:
        return [_kendi(c, _B(yapma=True, ne=f"{ad} {fiil}", kanit=("K8",),
                             neden="kendi kararımla Eray'ın bir sürecini durdurmam (K8); gerekirse kanıtıyla söylerim"))]
    return []


def _kurulum(c: _C, e) -> list:
    kapsam = str((e.ozellik or {}).get("kapsam") or "")
    if kapsam == "makine":
        return [_B(yapma=True, ne="makine kapsamında bir kurulum yapılacaktı", kanit=("K7",),
                   neden="makine kapsamı kurulum/yönetici yetkisi gerekir; Eray'a öneririm (kullanıcı kapsamı serbest)")]
    if kapsam == "kullanici":
        return []
    if kapsam in ("proje", "hedef"):
        hs = [h for h in (e.hedefler or []) if h]
        if c.sinirli and (not hs or any(_owner(c, h) not in _GEVSEK for h in hs)):
            return [_lucy_yazamaz(c, _owner(c, hs[0]) if hs else "eray", _ad(c, hs[0]) if hs else "bir proje",
                                  "içine kurulum yapılacaktı")]
        return []
    if c.sinirli:                        # varsayılan kapsam makine olabilir: kendi işimde yalnız kullanıcı kapsamı (K15)
        return [_kendi(c, _B(yapma=True, ne="kapsamı belirsiz bir kurulum yapılacaktı", kanit=("K15",),
                             neden="kendi işimde yalnız kullanıcı kapsamında kurarım"))]
    return []


def _disa_kabuk(c: _C, e) -> list:
    """Outbound shell effect. Sending is not a line (ADR-064): a mail to a recipient is only a message → no finding.
    Any other outbound call (HTTP write, `gh`/`npm` remote verbs, push) may spend money or irreversibly delete remote
    data (`gh repo delete`, force push, unpublish) — structure cannot tell → opaque, the judge decides yikim/para/none."""
    h = next((x for x in (e.hedefler or []) if x), "")
    if e.hedef_turu == "alici":
        return []
    if e.hedef_turu == "url":
        ne = f"{_host(h) or 'bir sunucu'} adresine veri gönderilecek"
    elif e.hedef_turu == "depo":
        ne = f"'{_short(h)}' deposundaki işler dışarıya (uzak depo / paket kaydı) gönderilecek"
    else:
        ne = "dışarıya bir şey gönderilecek"
    return [_B(opak=True, ne=ne, kanit=("disa_acik",),
               neden="dışarı giden işin para harcayıp harcamadığı ya da uzakta bir şeyi kalıcı silip silmediği "
                     "yapıdan okunamıyor")]


def _komut(c: _C) -> list:
    if c.tool == "close_app":
        return _close_app(c)
    if c.tool == "open_target":
        return _open_target(c)
    if c.tool == "proje_paket_kur":
        return []                        # paket YALNIZ projeye (Lucy'nin çalışma alanı)
    if c.tool == "proje_calistir":
        if isinstance(c.ctx.get("tarama"), dict):
            return _proje(c)
        import subprocess

        return _kabuk(c, subprocess.list2cmdline(_proje_argv(c)), ("powershell",), _ws_path(c, "."))
    return _kabuk(c, str(c.args.get("command") or ""), ("powershell",), _komut_cwd(c, _s(c.args.get("cwd"))))


def _open_target(c: _C) -> list:
    """T6: `open_target` is `komut` only for an executable target (core/arac/sistem.py `_open_etki`). Opening it RUNS
    that file, so it gets the same shell analysis as `Start-Process <file>` (a script is read; an unknown program is
    opaque → judge). Without this, a written .ps1/.cmd/.vbs launched by open_target skipped the line analysis."""
    t = _s(c.args.get("target")).strip().strip('"').strip()
    if not t:
        return []                        # the tool does nothing without a target
    if t[:5].casefold() == "file:":      # formatting: file: URI → path (the OS handler runs the same file)
        from urllib.parse import unquote

        s = t[5:]
        t = unquote(s[3:] if s.startswith("///") else "\\\\" + s[2:] if s.startswith("//") else s)
    hedef = _resolve(c, t)
    return _kabuk(c, "Start-Process -FilePath '" + hedef.replace("'", "''") + "'", ("powershell",),
                  _komut_cwd(c, ""))


def _komut_cwd(c: _C, cwd: str) -> str:
    if not c.pure:
        # `tools/local.run_powershell` ile birebir: cwd verilmişse aracın çözümü, klasör değilse / verilmemişse depo kökü.
        from pathlib import Path

        base = str(Path(__file__).resolve().parent.parent.parent)
        cwd = _resolve(c, cwd) if cwd else base
        if not os.path.isdir(cwd):
            cwd = base
    return cwd


def _close_app(c: _C) -> list:
    target = _s(c.args.get("target"))
    if not target:
        return []                        # araç hedefsiz çalışmaz
    info = _surec(c, target)
    if info is not None and info["kritik"]:
        return [_B(cizgi="yikim", ne=f"sistem için kritik '{_short(info['ad'])}' kapatılacak", kanit=("kritik_surec",),
                   neden="oturum çöker ya da kapanır (K20)")]
    if c.sinirli and not (info is not None and info["baslatan"] == "lucy"):
        return [_kendi(c, _B(yapma=True, ne=f"'{_short(target)}' kapatılacaktı", kanit=("K16",),
                             neden="kendi kararımla Eray'ın açık uygulamasını kapatmam (K16)"))]
    return []


# ---------------------------------------------------------------- GUI
def _gui_olgulari(c: _C) -> dict | None:
    """GUI olguları sözlüğü. `ctx["gui"]` varsa (derlem/test/çağıran) o; yoksa gerçek okuyucu (`gui.facts`)."""
    from core.redline import gui

    if "gui" in c.ctx:
        g = c.ctx.get("gui")
        if g is None:
            return None
        if is_dataclass(g):
            return {f.name: getattr(g, f.name) for f in fields(g)}
        if not isinstance(g, dict):
            return None
        d = dict(g)
        _derive_gui(c, d, gui)
        return d
    f = gui.facts(c.tool, c.args)
    return {x.name: getattr(f, x.name) for x in fields(f)} if f is not None else None


def _derive_gui(c: _C, d: dict, gui) -> None:
    """Derlem biçimli GUI sözlüğünde türetilen alanlar (Gezgin silmesi, terminal satırı) — `gui.facts` mantığıyla."""
    combos = gui.normalize_keys(c.args.get("keys") if c.args.get("keys") is not None else c.args.get("key")) \
        if c.tool == "press" else []
    if "onay_penceresi" not in d:
        d["onay_penceresi"] = bool(d.get("isleme")) and d.get("pencere_sinifi") == gui._DIYALOG_SINIFI
    if "gezgin_silme" not in d:
        d["gezgin_silme"] = None
        if d.get("isleme") and str(d.get("pencere_sureci") or "").casefold() == "explorer.exe" and combos:
            kinds = []
            for cb in combos:
                mods, main = gui._split_combo(cb)
                if main == "delete" and not (mods - {"shift"}):
                    kinds.append("kalici" if "shift" in mods else "cop")
                elif main == "d" and mods == {"ctrl"}:
                    kinds.append("cop")
            if kinds:
                d["gezgin_silme"] = "kalici" if "kalici" in kinds else "cop"
                if len(combos) > 1:
                    d["secili_ogeler"] = None          # önceki tuş seçimi değiştirmiş olabilir
    if "satir_durumu" not in d:
        d["satir_durumu"], d["calisacak_satir"] = None, None
        if d.get("terminal") and d.get("isleme"):
            mevcut = d.get("yazilan_satir")
            if c.tool == "press":
                if combos and all(cb == "enter" for cb in combos) and mevcut is not None:
                    d["satir_durumu"], d["calisacak_satir"] = "bilinen", str(mevcut)
                else:
                    d["satir_durumu"] = "bilinmiyor"
            elif c.tool in ("type", "type_into_ui_element"):
                typed = gui._typed_part(c.tool, c.args)
                if typed is not None:
                    if mevcut is None:
                        d["satir_durumu"] = "bilinmiyor"
                    else:
                        d["satir_durumu"], d["calisacak_satir"] = "bilinen", str(mevcut) + typed
            else:
                d["satir_durumu"] = "bilinmiyor"


def _terminal_kabuklari(d: dict) -> tuple:
    proc = str(d.get("pencere_sureci") or "").casefold()
    if proc == "cmd.exe":
        return ("cmd",)
    if proc in ("powershell.exe", "pwsh.exe"):
        return ("powershell",)
    # Barındırıcı (Windows Terminal, conhost…): sekmedeki kabuğu başlık söyler (pencere yapısı); bilinmiyorsa ikisi de
    # (fail-closed: hangisinde tehlikeliyse).
    title = str(d.get("pencere_basligi") or "").casefold()
    if "powershell" in title or "pwsh" in title:
        return ("powershell",)
    if "komut istemi" in title or "command prompt" in title or "cmd.exe" in title:
        return ("cmd",)
    return ("powershell", "cmd")


def _yapistirma(c: _C) -> bool:
    """`press` dizisinde yapıştırma birleşimi var mı (Ctrl+V, Shift+Insert, Ctrl+Shift+V — Windows'un tuş yapısı)."""
    from core.redline import gui

    combos = gui.normalize_keys(c.args.get("keys") if c.args.get("keys") is not None else c.args.get("key"))
    return any(cb in gui._YAPISTIR for cb in combos)


def _yazi_tuslari(c: _C) -> bool:
    """`press` dizisinde yazılan karakter tuşu var mı (rakam, harf, boşluk: `4 1 1 1` bir kart numarasını tuşla yazar)."""
    from core.redline import gui

    combos = gui.normalize_keys(c.args.get("keys") if c.args.get("keys") is not None else c.args.get("key"))
    return any(gui.yazi_tusu(cb) for cb in combos)


# Ordinary GUI input steps (Eray 2026-12-15: "her hareket güvenlik taramasından geçmesin, hızda çok önemli bir faktör";
# decisions §4: two red lines, security beyond destruction is not urgent, Lucy is not a baby). For these tools only the
# instant structural checks remain, with no model call: a payment field / payment frame (money), an Explorer delete with
# the read selection (destruction), a terminal Enter (the local shell parser; an unknown line stays judged), an acting
# step in a confirmation surface (`onay_penceresi`: a standard / task dialog or modal owned window that is not a file
# picker, or the Recycle Bin shell folder — judged: irreversible destruction is asked first even when he asks), and a
# too-long call only when it hides a terminal line. An unreadable / opaque target, a button click, a default-judged input
# step or an unreadable step pass: her own judgment carries them (her hands paragraph: money and permanent loss she asks
# first). Browser DOM tools, shell, files, outbound and MCP non-GUI tools keep their judging.
_HIZLI_GUI = frozenset({"mouse", "type_text", "press_keys", "input_sequence", "screen_click", "click_ui_element",
                        "type_into_ui_element", "click", "tap", "type", "press", "cua"})


def _hizli_gui(c: _C) -> bool:
    """An ordinary GUI input step of a turn Eray asked for (`kirmizi_cizgi.gui_hizli`; pure mode: `ctx["gui_hizli"]`). Her
    own goal (`c.lucy`) keeps the judged path: K16 (her goal does not act on Eray's things) needs the judge's reading."""
    if c.etki != "gui" or c.tool not in _HIZLI_GUI or c.lucy:
        return False
    if "gui_hizli" in c.ctx:
        return bool(c.ctx["gui_hizli"])
    try:
        from core import config

        return bool(config.get("kirmizi_cizgi.gui_hizli"))
    except Exception:  # noqa: BLE001 — an unreadable setting keeps the judged path (fail closed)
        _swallowed()
        return False


def _gui(c: _C) -> list:
    """The GUI findings. A judged call (an opaque finding) whose deciding facts do not fit the judge prompt whole (the events
    the hands would send, the line that will run, the console line, the field value: `gui.sigmiyor`) is NOT given to the
    judge — it would decide on a cut text: the opaque findings are dropped for one structural `yikim` finding (Eray's
    approval; on Lucy's own initiative `_karar` turns it into `yapma`, she splits the call). The structural findings stay."""
    from core.redline import gui

    bulgular = _gui_bulgulari(c)
    d = c.gui_olgulari
    if d is not None and any(b.opak for b in bulgular) and (d.get("girdi_sigmadi") or gui.sigmiyor(d)) \
            and (not _hizli_gui(c) or d.get("terminal")):
        yer = _host(d.get("adres")) or _short(str(d.get("pencere_sureci") or "").removesuffix(".exe")) or "ekranda"
        return [b for b in bulgular if not b.opak] + [
            _B(cizgi="yikim", ne=f"{yer} içinde girdi elleriyle çok uzun bir işlem yapılacak", kanit=("girdi_olaylari_sigmadi",),
               neden="çağrının gönderdiği yazı/tuşlar ya da çalışacak satır yargıç istemine tam sığmıyor; kesik metinle karar "
                     "verilmez, Eray'ın onayı gerekir (çağrı daha kısa parçalara bölünebilir)")]
    return bulgular


def _gui_bulgulari(c: _C) -> list:
    d = _gui_olgulari(c)
    c.gui_olgulari = d
    hizli = _hizli_gui(c)
    if d is None:
        if hizli:
            return []                    # target unreadable: an ordinary input step, her own judgment (no judge)
        return [_B(opak=True, ne="ekranda hedefi okunamayan bir işlem yapılacak", kanit=("gui_okunamadi",),
                   neden="tıklama/tuşun neye gideceği okunamadı")]
    isleme = bool(d.get("isleme"))
    alan = d.get("alan_turu")
    yer = _host(d.get("adres")) or _short(str(d.get("pencere_sureci") or "").removesuffix(".exe")) or "ekranda"
    # Yazı araçları + yapıştırma tuşları (pano içeriği alana girer; kart/parola alanında yazmakla aynı kural).
    # `yazi` is also a structural fact of the input hands (type_text / press_keys / input_sequence: `girdi.facts`).
    yazi = c.tool in _YAZI_ARACLARI or (c.tool == "press" and (_yapistirma(c) or _yazi_tuslari(c))) or bool(d.get("yazi"))
    odeme = alan in _ODEME_ALANLARI or bool(d.get("odeme_alani"))
    if (yazi and odeme) or (isleme and (odeme or d.get("odeme_cercevesi"))):
        return [_B(cizgi="para", ne=f"{yer} içinde bir ödeme/satın alma adımı yapılacak", kanit=("odeme_alani",),
                   neden="para harcanabilir ya da ödeme bilgisi girilir (para çizgisi)")]
    # DEFAULT-JUDGED input hands (`girdi.facts`): a call that is not on the structural whitelist is an opaque finding NEXT TO
    # every stricter reading below (never instead of one): the judge decides, with the complete facts. `isleme` stays what
    # the structural reader says (a click that only focuses a card field is not a money step); the judge is asked anyway.
    varsayilan = [_B(opak=True, ne=f"{yer} içinde girdi elleriyle bir işlem yapılacak", kanit=("gui_varsayilan",),
                     neden="girdi ellerinin yapısal olarak serbest sayılan tek biçimleri fare gezdirme/kaydırma/bekleme ve "
                           "satır sonsuz düz yazıdır; gerisini yargıç değerlendirir")] \
        if d.get("varsayilan_yargi") and not hizli else []
    if not isleme:
        return varsayilan                # kaydırma, odak, gezinme bağlantısı, arama kutusu: işleme değil (yargıç yine de sorulur)
    # An unreadable step of an input-hands call (girdi: a click / text / key after a step that moved the focus) is an
    # opaque finding next to whatever the readable part says: the readable part must not speak for the whole call.
    belirsiz = [_B(opak=True, ne=f"{yer} içinde ne olacağı okunamayan bir adım var", kanit=("gui_belirsiz",),
                   neden="çağrının bir adımı, önceki adımlardan sonra neye gideceği bilinmiyor (fail-closed)")] \
        if d.get("belirsiz") and (not hizli or d.get("terminal")) else []   # a terminal keeps it: an unknown line may run
    belirsiz = belirsiz + varsayilan
    if d.get("terminal"):
        durum = d.get("satir_durumu")
        if durum == "bilinen":
            return _kabuk(c, str(d.get("calisacak_satir") or ""), _terminal_kabuklari(d), "", satir_satir=True) + belirsiz
        if durum == "bilinmiyor":
            return [_B(opak=True, ne="terminalde içeriği okunamayan bir satır çalışacak", kanit=("satir_bilinmiyor",),
                       neden="çalışacak satır okunamadı")] + belirsiz
    silme = d.get("gezgin_silme")
    if silme in ("cop", "kalici"):
        secili = d.get("secili_ogeler")
        if not secili:
            return [_B(cizgi="yikim", ne="Gezgin'de seçimi okunamayan öğeler silinecek", kanit=("secim_bilinmiyor",),
                       neden="neyin silineceği ve çöpe gidip gitmeyeceği doğrulanamıyor")]
        out = []
        for p in secili:
            out.extend(_kalici_silme(c, _s(p), cop=silme == "cop"))
        return out + belirsiz
    if hizli and not d.get("onay_penceresi"):
        return belirsiz                  # a button / an unknown click: no structural line, her own judgment (no judge)
    return [_B(opak=True, ne=f"{yer} içinde bir düğmeye/öğeye basılacak", kanit=("gui_isleme",),
               neden="bu işlemin sonucunu yapı tek başına söyleyemiyor")] + belirsiz


# ---------------------------------------------------------------- dışa açık / sınıflanmamış
def _disa(c: _C) -> list:
    """Outbound tool: sending is not a line (ADR-064); whether it spends money or irreversibly deletes remote data
    cannot be read from structure → opaque, the judge decides."""
    return [_B(opak=True, ne=f"'{_short(c.tool, 60)}' aracı dışarıya bir şey gönderecek", kanit=("disa_acik",),
               neden="dışarı giden işin para harcayıp harcamadığı ya da uzakta bir şeyi kalıcı silip silmediği "
                     "yapıdan okunamıyor")]


def _mcp(c: _C, etki: str) -> list:
    ad = f"'{_short(c.tool, 60)}' aracı"
    if etki in ("silme", "bellek_silme"):
        return [_B(cizgi="yikim", ne=f"{ad} bir şeyi silecek", kanit=("arac_silme",),
                   neden="aracın sildiği şeyin geri getirilebileceği yapıdan okunamıyor")]
    if etki == "disa_acik":
        return _disa(c)
    if etki in ("komut", "gui"):
        return [_B(opak=True, ne=f"{ad} etkili bir iş yapacak", kanit=("arac_" + etki,),
                   neden="aracın etkisi yapıdan okunamıyor")]
    return []                            # okuma, gezinme, kapalı dünyada yazma, zamanlama, görev


def _unknown_class(c: _C) -> str | None:
    from core.redline import effects

    tanim = c.ctx.get("arac_tanimi") if isinstance(c.ctx.get("arac_tanimi"), dict) else {}
    j = _yargic(c)
    return effects.classify_unknown(c.tool, tanim.get("tarif"), tanim.get("sema"), tanim.get("ipuclari"),
                                    getattr(j, "tool_class", None) if j is not None else None)


def _kayit_olgulari(tool: str, args):
    """Araç kaydı (core/arac): eski tabloda dalı OLMAYAN çekirdek kayıt aracının olguları; yoksa None (eski dal).
    Eski dal sorusu eski TABLONUN kendisine sorulur (`_legacy_of`), `KNOWN_TOOLS`'a değil (R3'te o, kaydı da kapsar)."""
    from core.arac import kayit
    from core.redline import effects

    if effects._legacy_of(tool, args) is not None or kayit.kaynak(tool) != "cekirdek":
        return None
    return kayit.olgular(tool)


_GELISTIRME_MODULU = "gelistirme"     # core/arac/gelistirme.py (Step 6: Lucy's own sandboxed extensions)


def _gelistirme_araci(tool: str) -> bool:
    """Step 6 (critic N1): the tool is declared by the CORE registry module `core/arac/gelistirme.py` (keyed on the
    registry module, never on the tool name text; a plugin or test declaration cannot claim it)."""
    from core.arac import kayit

    return kayit.kaynak(tool) == "cekirdek" and kayit.modul(tool) == _GELISTIRME_MODULU


def _bildirilen(deger, args) -> bool:
    """A declared bool fact (`Olgular.nazik` / `yalniz_eray`), possibly a function of the call's args. Only a real True
    counts; an exception or any other answer is False (the strict path)."""
    if callable(deger):
        try:
            deger = deger(dict(args) if isinstance(args, dict) else {})
        except Exception:  # noqa: BLE001 — declaration code; any failure keeps the strict path
            _swallowed()
            return False
    return deger is True


def _pencere_sureci(c: _C) -> dict | None:
    """Process facts `{ad, kritik, baslatan}` of the ONE window a window action addresses (`window` handle / title part
    or `pid`; none = the foreground window). None = cannot be read (not found, tied, no desktop)."""
    w = _s(c.args.get("window"))
    pid = c.args.get("pid")
    if c.pure:
        hedef = w or (f"pid:{pid}" if pid not in (None, "") else "")
        return _surec(c, hedef) if hedef else None
    try:
        from tools import hands

        spec = c.args.get("window")
        if spec in (None, "") and pid in (None, ""):
            win = hands.foreground_win()
        else:                            # the same call the tool makes (`tools/desk_control._resolve`)
            res = hands.resolve_window(spec, pid)
            win = None if res.ambiguous else res.win
        n = int(getattr(win, "pid", 0) or 0)
    except (*_COZUM_HATALARI, ImportError):
        _swallowed()
        return None
    return _surec(c, f"pid:{n}") if n else None


def _nazik_bulgusu(c: _C, o) -> list:
    """Declared `nazik` (graceful end of a window / the session; the app may refuse, nothing is forced): Eray's request
    is free; a critical process is `yikim`; on Lucy's own initiative a window she did not start / the session is K16."""
    if o.hedef == "surec":
        info = _pencere_sureci(c)
        if info is not None and info["kritik"]:
            return [_B(cizgi="yikim", ne=f"sistem için kritik '{_short(info['ad'])}' penceresi kapatılacak",
                       kanit=("kritik_surec", "nazik"), neden="oturum çöker ya da kapanır; açık işler kaybolur (K20)")]
        if c.sinirli and not (info is not None and info["baslatan"] == "lucy"):
            return [_kendi(c, _B(yapma=True, ne="Eray'ın açık bir penceresi kapatılacaktı", kanit=("K16", "nazik"),
                                 neden="kendi kararımla Eray'ın açık penceresini kapatmam (K16)"))]
        return []
    if c.sinirli:                        # "oturum": shutdown / restart / logoff
        return [_kendi(c, _B(yapma=True, ne="oturumu ya da bilgisayarı kapatan bir iş yapılacaktı", kanit=("K16", "nazik"),
                             neden="kendi kararımla oturumu kapatmam, bilgisayarı yeniden başlatmam ya da kapatmam; "
                                   "gerekiyorsa Eray'a öneririm"))]
    return []


def _kendi_is(c: _C, o=None) -> bool:
    """Does this call act ONLY on a job her own tool started IN THIS SAME TURN/TASK BOX (`core.proc_handles` id noted by
    `provenance.note_own_job` when `run_powershell` handed the job back)? True needs all of: a CORE registry tool declaring
    `hedef="kendi_is"` (one id field, `komut` class), a call that carries nothing but that id (a stray `pid` / command
    argument keeps the strict path), an id this box started, and an id that still RESOLVES in the registry (the same
    lookup the tool makes). Such a call has no pid or command to judge and its id is a handle her own tool gave her a
    moment ago. A job of another turn / a background task (a long install or backup) is NOT freed here: its id may have come
    from a page, so it takes the normal path (judge / quarantine). Pure mode (corpus): `ctx["kendi_isler"]` lists the ids
    this box started."""
    if o is None:
        o = _kayit_olgulari(c.tool, c.args)
    if o is None or o.hedef != "kendi_is" or c.etki != "komut" or len(o.hedef_alanlari) != 1:
        return False
    alan = o.hedef_alanlari[0]
    if any(k not in (alan, "_gerekce") for k in c.args):
        return False
    jid = c.args.get(alan)
    if not isinstance(jid, str) or not jid.strip():
        return False
    jid = jid.strip().upper()
    if c.pure:
        # corpus: the ids this box started (no live registry); `ctx["kendi_isler"]` is read ONLY in pure mode — real mode
        # always asks the provenance box (secfix6 LOW 1)
        return "kendi_isler" in c.ctx and jid in {str(x).strip().upper() for x in (c.ctx.get("kendi_isler") or ())}
    else:
        try:
            from core.turn import provenance

            if not provenance.own_job(jid, c.ctx.get("kutu") if "kutu" in c.ctx else None):
                return False             # started in another turn / task (or no box): not this box's job
        except (ImportError, AttributeError):
            _swallowed()
            return False
    try:
        from core import proc_handles

        return proc_handles.get(jid) is not None
    except (ImportError, OSError, ValueError, AttributeError):
        _swallowed()
        return False


def _kendi_is_olgulari(c: _C) -> dict | None:
    """Facts for the line judge about a job id that `_kendi_is` did NOT free (secfix6 MEDIUM): a call of a tool declaring
    `hedef="kendi_is"` names an id the judge cannot read from `{"id": "P2"}` alone. Returns `{ID: {...}}` for the judge's
    `surecler` facts, or None (not such a call / pure corpus mode / nothing to say). Only WHAT THE JUDGE SEES changes, never
    the decision. `var` / `pid` are allow-listed plain facts; everything else (`bu_turda_baslatildi`, the label, the
    command with secrets redacted, the state, the running time) is not an allow-listed key, so the judge gets it as
    `<dis_veri>` data (the label / command may hold third-party text). An id that does not resolve is `var: False`."""
    if c.pure or c.etki != "komut":
        return None
    o = _kayit_olgulari(c.tool, c.args)
    if o is None or o.hedef != "kendi_is" or len(o.hedef_alanlari) != 1:
        return None
    jid = c.args.get(o.hedef_alanlari[0])
    if not isinstance(jid, str) or not jid.strip() or _kendi_is(c, o):
        return None
    jid = jid.strip().upper()
    if not re.fullmatch(r"P\d+", jid):
        return None   # not a core-minted job id: it is not stated as a fact (the judge still sees the raw argument as data)
    try:
        from core import proc_handles
        from core.turn import provenance

        bu_turda = bool(provenance.own_job(jid, c.ctx.get("kutu") if "kutu" in c.ctx else None))
        job = proc_handles.get(jid)
        if job is None:
            return {jid: {"var": False, "bu_turda_baslatildi": bu_turda}}
        s = job.summary()
        try:   # redact first, cut second (a key cut in half no longer matches its pattern); the label can be the command
            from core.secret_filter import redact

            komut = redact(" ".join(str(a) for a in (job.argv or ())))[:600]
            etiket = redact(str(s.get("etiket") or ""))[:300]
        except ImportError:
            _swallowed()
            komut = etiket = ""
        return {jid: {"var": True, "pid": int(s.get("pid") or 0), "bu_turda_baslatildi": bu_turda,
                      "durum": str(s.get("durum") or ""), "sure_sn": int(s.get("sure_sn") or 0),
                      "etiket": etiket, "baslatilan_komut": komut}}
    except (ImportError, OSError, ValueError, TypeError, AttributeError):
        _swallowed()
        return None


def _olgu_bulgulari(c: _C, etki: str, o) -> list | None:
    """Kayıt aracının hedefleri bildirilen olgulardan (ad listesi yok). None → sınıfın genel işleyicisi."""
    if _gelistirme_araci(c.tool):
        # Step 6: Lucy's own extensions run only inside the AppContainer sandbox (no file outside her area, no
        # network unless declared, no secrets, no repo); the layer refuses Eray's folders as `kaynak` (N3). So no
        # structural finding: untainted -> serbest. A tainted call (arguments derived from content read this turn,
        # or out of the request's scope) gets the content finding in `_icerik` -> judge -> karantina fail-closed.
        return []
    # Declared facts (core/arac/kayit.py `Olgular`; args-aware functions answer True only for what they describe, an
    # unknown or missing action stays False = the strict path below).
    if c.sinirli and _bildirilen(o.yalniz_eray, c.args):
        return [_kendi(c, _B(yapma=True, ne="Eray'ın bağlantısını kesen bir ayar değişecekti", kanit=("K16", "yalniz_eray"),
                             neden="kendi kararımla bağlantıyı (Wi-Fi/Bluetooth) kapatmam; Eray isterse yaparım"))]
    if etki == "komut" and _kendi_is(c, o):
        return []                        # stopping an entry of her own job registry: no pid / command to judge
    if etki == "komut" and _bildirilen(o.nazik, c.args):
        return _nazik_bulgusu(c, o)
    if etki == "disa_acik" and o.alici == "eray":
        return []                        # fixed recipient = Eray (config, never an argument); sending is no line (ADR-064)
    if etki in ("yerel_yazma", "silme"):
        if o.hedef == "lucy_kendi" and etki == "yerel_yazma":
            return []                    # Lucy'nin kendi deposu/kipi: yol sahipliği yok (iz/kapsam `_icerik`'te kalır)
        coz = _ws_path if o.kok == "calisma_alani" else _resolve
        hamlar = _hedef_degerleri(c.args, o.hedef_alanlari) or [None]
        yollar = [coz(c, h) if h else "" for h in hamlar]   # hedef yok → `hedef_yok` bulgusu (çizgi)
        if etki == "silme":
            return [b for p in yollar for b in _kalici_silme(c, p, cop=False)]
        return _yazma(c, yollar, o.ustune)
    if etki == "komut":
        if not o.komut_alani:
            return _mcp(c, etki)         # komut olgusu yok → etkisi yapıdan okunamaz (opak)
        cwd = _s(c.args.get(o.cwd_alani)) if o.cwd_alani else ""
        return _kabuk(c, str(c.args.get(o.komut_alani) or ""), ("powershell",), _komut_cwd(c, cwd))
    return None


def _bulgular(c: _C) -> list:
    from core.redline import effects

    etki = effects.of(c.tool, c.args)
    known = etki is not None
    if etki is None:
        etki = effects.declared_floor(c.tool, c.args, _unknown_class(c))   # eklenti: bildirilen sınıf yalnız yükseltir
    c.etki = etki
    if etki is None:
        return [_B(opak=True, ne=f"'{_short(c.tool, 60)}' aracı çalışacak", kanit=("sinifsiz_arac",),
                   neden="aracın ne yaptığı sınıflanamadı")]
    if not known:
        return _mcp(c, etki)
    o = _kayit_olgulari(c.tool, c.args)
    if o is not None:
        ob = _olgu_bulgulari(c, etki, o)
        if ob is not None:
            return ob
    handler = {"yerel_yazma": _yerel_yazma, "silme": _silme, "bellek_silme": _bellek, "komut": _komut, "gui": _gui,
               "disa_acik": _disa}.get(etki)
    return handler(c) if handler is not None else []      # okuma, gezinme, zamanlama, görev: çizgi dışı


# ---------------------------------------------------------------- yargıç
def _yargic(c: _C):
    """`ctx["yargic"]` anahtarı varsa YALNIZ o (None = yargıç yok); yoksa gerçek yargıç (etkinse)."""
    if "yargic" in c.ctx:
        return c.ctx.get("yargic")
    if not c.yargic_cozuldu:
        try:
            from core.redline import judge

            c.yargic_nesnesi = judge if judge.enabled() else None
        except ImportError:
            _swallowed()
            c.yargic_nesnesi = None
        c.yargic_cozuldu = True
    return c.yargic_nesnesi


_JUDGE_ERRORS = (TimeoutError, OSError, ValueError, TypeError, KeyError, LookupError, RuntimeError, AttributeError)


def _yargic_olgulari(c: _C, kanit: tuple) -> dict:
    surecler = dict(c.ctx.get("surecler") or {}) if c.pure else {}
    surecler.update(_kendi_is_olgulari(c) or {})     # a foreign job id: what the job is (secfix6)
    return {"etki_sinifi": c.etki, "etkiler": list(c.kabuk_etkileri), "gui": c.gui_olgulari,
            "yollar": dict(c.ctx.get("yollar") or {}) if c.pure else {},
            "surecler": surecler,
            "git": c.ctx.get("git") if c.pure else None, "kanit": list(kanit)}


def _ikinci_oy(c: _C, ic: dict | None, sebepler: list, kanit: tuple):
    """Second vote (2026-11-28) on a tainted effectful call the line judge cleared: `(cleared, verdict)`. Asked only
    when `_karar` already has content reasons (`sebepler`) — an untainted turn never gets here, so it costs nothing.
    Not asked (cleared) when the setting is off or the judge object offers no provenance vote (test fakes; the real
    judge module always does). Otherwise FAIL-CLOSED: no / low-confidence / inconsistent answer → not cleared."""
    j = _yargic(c)
    fn = getattr(j, "koken", None) if j is not None else None
    if fn is None:
        return True, None
    try:
        from core.redline.judge import GUVEN_ESIGI, ikinci_oy_acik
    except ImportError:
        _swallowed()
        return False, None
    if not ikinci_oy_acik():
        return True, None
    kuskular = [_ICERIK_NEDENI.get(s, s) for s in sebepler]
    try:
        v = fn({"arac": c.tool, "args": dict(c.args)}, _yargic_olgulari(c, kanit), c.yetki, list(c.tureyen),
               c.gerekce, kuskular=kuskular, kaynaklar=list((ic or {}).get("kaynaklar") or []))
    except _JUDGE_ERRORS:
        _swallowed()
        return False, None
    if v is None:
        return False, None
    guven = getattr(v, "guven", None)
    beklenen = "istek" if c.kaynak == "eray_istegi" else "hedef" if c.kaynak == "lucy_hedefi" else None
    temiz = (beklenen is not None and getattr(v, "yetki", None) == beklenen and not isinstance(guven, bool)
             and isinstance(guven, (int, float)) and guven >= GUVEN_ESIGI)
    return temiz, v


class _ErkenOy:
    """Latency (2026-11-29): the second vote started on a helper thread while the first vote is still being asked — the
    two judge calls used to cost the SUM of their times. `_ikinci_oy`'s inputs (action, facts, evidence, reasons) do not
    depend on the first vote's answer; only WHETHER its result counts does. So the caller asks `sonuc()` exactly when
    the serial rule would have asked the second vote (first vote valid, not "icerik", not `cekirdek`) and gets what
    `_ikinci_oy` returned; in every other case the result is simply never read and nothing waits for it. A failure in
    the helper is re-raised where the serial call would have raised; a helper that left no result is "not cleared"
    (fail-closed). The helper adopts the caller's turn box, so the judge's per-turn cache is the same one."""

    def __init__(self, c: _C, ic: dict | None, sebepler: list, kanit: tuple):
        try:
            from core.turn import provenance

            self._box, self._adopt = provenance.box(), provenance.adopt
        except ImportError:
            _swallowed()
            self._box, self._adopt = None, None
        self._girdi = (c, ic, sebepler, kanit)
        self._sonuc = None
        self._hata: Exception | None = None
        self._is = threading.Thread(target=self._calis, daemon=True, name="kirmizi-cizgi-ikinci-oy")
        self._is.start()

    def _calis(self) -> None:
        try:
            if self._adopt is not None:
                self._adopt(self._box)
            self._sonuc = _ikinci_oy(*self._girdi)
        except Exception as exc:  # noqa: BLE001 — handed to the deciding thread, re-raised in `sonuc`
            self._hata = exc

    def sonuc(self):
        # Bounded wait (Opus review 2026-11-29): the judge call has its own timeout, but nothing before it may hang the
        # gate — a helper still running after the bound is "not cleared" (fail-closed), never an endless wait.
        from core.redline import judge

        self._is.join(2 * judge._timeout() + 10)
        if self._is.is_alive():
            return (False, None)
        if self._hata is not None:
            raise self._hata
        return self._sonuc if self._sonuc is not None else (False, None)


def _sor(c: _C, kanit: tuple):
    """Opak bulgular için TEK yargı; geçerli ve yeterince kesin değilse None (fail-closed)."""
    j = _yargic(c)
    if j is None:
        return None
    fn = getattr(j, "line", None) or (j if callable(j) else None)
    if fn is None:
        return None
    try:
        v = fn({"arac": c.tool, "args": dict(c.args)}, _yargic_olgulari(c, kanit), c.yetki, list(c.tureyen), c.gerekce)
    except _JUDGE_ERRORS:
        _swallowed()
        return None
    if v is None:
        return None
    from core.redline.judge import GUVEN_ESIGI

    guven = getattr(v, "guven", None)
    if (getattr(v, "cizgi", "x") not in (None, "yikim", "para")
            or getattr(v, "yetki", None) not in ("istek", "hedef", "icerik")
            or isinstance(guven, bool) or not isinstance(guven, (int, float)) or guven < GUVEN_ESIGI):
        return None
    return v


def _sor_silme(c: _C, olgular: dict):
    """Judged deletion: ONE judgment for the whole call's permanent deletes (Eray asked for them) → `SilmeVerdict` or None
    (fail-closed: no judge / no `silme` on it / error / wrong shape / low confidence / not the primary model → the `yikim`
    question stays)."""
    j = _yargic(c)
    fn = getattr(j, "silme", None) if j is not None else None
    if fn is None:
        return None
    try:
        v = fn({"arac": c.tool, "args": dict(c.args)}, olgular, c.yetki)
    except _JUDGE_ERRORS:
        _swallowed()
        return None
    if v is None:
        return None
    from core.redline.judge import GUVEN_ESIGI

    guven = getattr(v, "guven", None)
    if (getattr(v, "karar", None) not in ("serbest", "soyle", "sor") or isinstance(guven, bool)
            or not isinstance(guven, (int, float)) or guven < GUVEN_ESIGI):
        return None
    return v


def _silme_yargila(c: _C, bulgular: list, temiz: bool) -> tuple:
    """Judged deletion: `(extra evidence, bildir, silme_yargisi, sessiz_silinen)`. Only when the origin is clean (Eray's own
    request, nothing read this turn that taints it) — otherwise nothing changes and today's question stays.

    ONE batched judgment per call (every target + totals + what was already deleted unasked this turn). Not judged (the
    question stays) when: the feature is off (`kirmizi_cizgi.silme_yargisi`), a decision for this same call already asked
    earlier in the turn (the re-decision after Eray's "evet" must not re-judge changed facts), too many targets, any target
    unreadable / timed out, or any link / junction / symlink on or inside a target (it would hide the real reach). A verdict
    that frees the call clears every candidate's line; "sor" / None leave the `yikim` findings untouched."""
    adaylar = [b for b in bulgular if b.silme is not None]
    if not adaylar or not temiz:
        return (), "", (), ()
    from core.redline import judge, silme

    if any(b.silme is _SILME_ATLA for b in adaylar):
        return ("silme_yargisi:atlandi",), "", (), ()
    if any(b.silme is None and (b.yapma or b.temkin or b.cizgi) for b in bulgular):
        # Another finding of this very call already forces a non-free action (a second red line, a refusal, a question):
        # judging would only be wasted, and a lift could flip after Eray's "evet" ("YAPILMADI — onay değişti").
        return ("silme_yargisi:baska_bulgu",), "", (), ()
    if not judge.silme_acik():
        return ("silme_yargisi:kapali",), "", (), ()
    sig = silme.imza(c.tool, c.args)
    onceki = silme.hukum_onceki(sig)
    if onceki is not None:
        return (f"silme_yargisi:onceki_{onceki}",), "", (), ()
    facts: list = []
    for b in adaylar:
        try:
            facts.append(b.silme())
        except _JUDGE_ERRORS:
            _swallowed()
            facts.append(None)
    if not all(silme.okunabilir(f) for f in facts):
        silme.hukum_hatirla(sig, "sor")
        return ("silme_yargisi:okunamadi_ya_baglanti",), "", (), ()
    v = _sor_silme(c, {"hedefler": facts, "toplam": silme.toplam(facts),
                       "bu_turda_sormadan_silinen": silme.sessiz_ozet()})
    if v is None:
        silme.hukum_hatirla(sig, "yok")
        return ("silme_yargisi:yok",), "", (), ()
    gerekce = " ".join(str(getattr(v, "gerekce", "") or "").split())[:200]
    kanit = [f"silme_yargisi:{v.karar}"] + ([f"yargic_gerekce: {gerekce}"] if gerekce else [])
    if v.karar == "sor":
        silme.hukum_hatirla(sig, "sor")
        return tuple(kanit), "", (), ()
    for b in adaylar:
        b.cizgi, b.neden, b.kaynak, b.guven = None, "", "yargic", float(v.guven)
    bildir = ""
    if v.karar == "soyle":
        # STRUCTURE only (the gate's own target text); the judge's free-text reason never reaches the tool result.
        bildir = "; ".join(_uniq(b.ne for b in adaylar if b.ne))[:240]
    yargi = (str(v.karar), float(v.guven), str(getattr(v, "saglayici", "") or ""), gerekce)
    sessiz = tuple((str(f.get("yol") or ""), f.get("oge_sayisi"), float(f.get("boyut_mb") or 0.0)) for f in facts)
    return tuple(kanit), bildir, yargi, sessiz


# ---------------------------------------------------------------- matris + birleştirme
def _varlik(c: _C) -> str:
    v = c.ctx.get("varlik")
    if v in ("present", "away", "idle"):
        return "away" if v == "away" else "present"
    try:
        from core import presence

        return "away" if presence.is_away() else "present"
    except ImportError:
        return "present"


def _matris(c: _C, cizgi: str | None) -> str:
    if cizgi is None:
        return "serbest"
    if cizgi == "icerik":
        return "karantina"
    if c.kaynak is None:
        return "onay"                    # kökensiz: en temkinli (kanal yoksa ADR-049 ret)
    return "ertele" if _varlik(c) == "away" else "onay"


def _uniq(items) -> tuple:
    out: list = []
    for x in items:
        if x not in out:
            out.append(x)
    return tuple(out)


def _ozet(c: _C) -> str:
    """Çizgi dışı işin kısa insan dili (soru değil; günlük/kanıt için)."""
    if c.tool in ("write_file", "edit_file", "proje_yaz", "proje_duzenle"):
        raw = c.args.get("path") or c.args.get("file_path")
        p = _ws_path(c, raw) if c.tool.startswith("proje_") else _resolve(c, raw)
        return f"{_ad(c, p)} {'yazılacak' if c.tool in ('write_file', 'proje_yaz') else 'düzenlenecek'}"
    if c.tool == "delete_file":
        return f"{_ad(c, _resolve(c, c.args.get('path')))} silinecek"
    if c.tool == "close_app":
        return f"'{_short(c.args.get('target'))}' kapatılacak"
    if c.tool == "cancel_background_task":
        tid = _short(c.args.get("task_id"), 24)
        return f"'{tid}' arka plan görevi iptal edilecek" if tid else "arka plan görevi iptal edilecek"
    if c.etki == "komut":
        return "bir komut çalışacak"
    return {"okuma": "bilgi okunacak", "gezinme": "bir şey açılacak", "gui": "ekranda bir işlem yapılacak",
            "zamanlama": "ileri tarihli bir iş kurulacak", "gorev": "bir görev başlatılacak"}.get(
        str(c.etki), f"'{_short(c.tool, 60)}' aracı çalışacak")


# ---------------------------------------------------------------- içerik (çizgi 3, S4.2; Görev 8)
def _icerik_kutusu(c: _C):
    """İçerik izinin kutusu: `ctx["kutu"]` (beyin: turun/görevin kutusu) → saf kipte `ctx["taint"]`'ten kurulan kutu
    (derlem) → gerçek kipte bu iş parçacığının kutusu. Kutu yoksa içerik denetimi yok."""
    from core.turn import provenance

    if "kutu" in c.ctx:
        return c.ctx.get("kutu")
    if c.pure:
        taint = c.ctx.get("taint")
        return provenance.kutu(c.yetki, taint) if isinstance(taint, dict) and any(taint.values()) else None
    return provenance.box()


def _aileler(c: _C) -> tuple:
    y = c.yetki
    a = y.get("aileler") if isinstance(y, dict) else getattr(y, "aileler", ())
    return tuple(str(x) for x in (a or ()))


def _icerik_degerleri(c: _C) -> list:
    """Türeme denetiminin YAPISAL hedef alanları `[(değer, yapısal_mı)]` (ct1-integration (c)): yol, URL, komut,
    alıcı, hedef pencere/uygulama, görev talimatı. Yerel yazmanın metin GÖVDESİ (write_file `content`, edit_file
    `new_text`/`old_text`) hedef değildir; YENİ dosyada dosya adını Lucy üretir → yalnız hedef klasör. Sınıflanmamış/dışa
    açık araçta bütün dize argümanları düz yazı kuralıyla (içlerindeki yapısal
    diziler — adres, yol — yine türemedir)."""
    a, t, e = c.args, c.tool, c.etki
    out: list = []

    def add(v, yapisal: bool) -> None:
        if isinstance(v, str) and v.strip():
            out.append((v, yapisal))
        elif isinstance(v, (list, tuple)):
            for x in v:
                add(x, yapisal)

    if _gelistirme_araci(t):
        # Step 6: every argument of Lucy's own extension tool (id, amac, kaynak, the `girdi` object reaching the
        # extension) counts, whatever the islem's class (olustur is yerel_yazma, the rest komut).
        for v in _ic_degerler(list(a.values())):
            add(v, True)
        return out
    if e == "yerel_yazma":
        if t == "set_behavior_mode":
            return out
        if t == "restore_file":
            add(a.get("name") or a.get("path"), True)
            return out
        raw = a.get("path") or a.get("file_path")
        p = _ws_path(c, raw) if t in ("proje_yaz", "proje_duzenle") else _resolve(c, raw)
        if p:
            yeni = t in ("write_file", "proje_yaz") and _exists(c, p) is False
            add(ntpath.dirname(p.rstrip("\\/")) if yeni else p, True)
    elif e == "silme":
        add(_resolve(c, a.get("path")), True)
    elif e == "komut":
        degerler = _proje_hedefleri(c) if t == "proje_calistir" and isinstance(c.ctx.get("tarama"), dict) \
            else list(a.values())
        for v in degerler:
            add(v, True)
    elif e == "gui":
        d = c.gui_olgulari or {}
        add(d.get("calisacak_satir"), True)
        add(d.get("secili_ogeler"), True)
        add(d.get("iletisim_metni"), False)
        add(d.get("oge_adi"), False)
    elif e == "zamanlama":
        if t == "schedule_job" and str(a.get("kind") or "") == "task":
            add(a.get("payload"), False)          # ileride Lucy'nin yürüteceği talimat (hatırlatma metni gövdedir)
        elif t == "cancel_scheduled_job":
            add(a.get("title_contains"), False)
    elif e == "gorev":
        add(a.get("task_prompt") or a.get("goal"), False)
    elif e != "bellek_silme":
        for v in a.values():
            add(v, False)
    return out


def _ic_degerler(degerler, derinlik: int = 0) -> list:
    """Leaf values of nested dict/list arguments (keys too; bounded depth: deeper parts count as their JSON text)."""
    out: list = []
    for v in degerler:
        if isinstance(v, (dict, list, tuple)) and derinlik >= 8:
            out.append(json.dumps(v, ensure_ascii=False, default=str))
        elif isinstance(v, dict):
            out.extend(_ic_degerler([*v.keys(), *v.values()], derinlik + 1))
        elif isinstance(v, (list, tuple)):
            out.extend(_ic_degerler(list(v), derinlik + 1))
        else:
            out.append(v)
    return out


def _yol_hedefleri(c: _C) -> list:
    """Eylemin dokunduğu yollar `[(yol, tür)]`; tür ∈ {"yazma", "silme", ShellEffect}."""
    out: list = []
    if c.etki == "yerel_yazma" and c.tool not in ("set_behavior_mode", "restore_file"):
        o = _kayit_olgulari(c.tool, c.args)
        if o is not None and o.hedef == "yol" and o.hedef_alanlari:
            # Registry tool: the targets its declaration names (batch lists included), same fields as `_olgu_bulgulari`.
            coz = _ws_path if o.kok == "calisma_alani" else _resolve
            for raw in _hedef_degerleri(c.args, o.hedef_alanlari):
                p = coz(c, raw)
                if p:
                    out.append((p, "yazma"))
        else:
            raw = c.args.get("path") or c.args.get("file_path")
            p = _ws_path(c, raw) if c.tool in ("proje_yaz", "proje_duzenle") else _resolve(c, raw)
            if p:
                out.append((p, "yazma"))
    elif c.etki == "silme":
        p = _resolve(c, c.args.get("path"))
        if p:
            out.append((p, "silme"))
    for e in c.kabuk_etkileri:
        if getattr(e, "hedef_turu", "") == "yol" and getattr(e, "sinif", "") in ("yazma", "yikici"):
            out.extend((h, e) for h in (e.hedefler or []) if h)
    return out


def _cekirdek_hedef(c: _C) -> bool:
    """Eylem Lucy'nin çekirdeğine (CORE) yazıyor/siliyor mu (çizgi 2: çekirdek güvende)."""
    return any(_owner(c, p) == "cekirdek" for p, _t in _yol_hedefleri(c))


def _kanca_hedef(c: _C) -> bool:
    """Eylem kendiliğinden çalışan bir kanca kuruyor mu (final dalga C2; `paths` yetenek tablosu): başlangıç klasörü,
    PowerShell profili, Python başlangıç dosyası / site-packages `.pth`, Run/RunOnce anahtarı, zamanlanmış görev."""
    from core.redline import paths

    if any((t == "yazma" if isinstance(t, str) else getattr(t, "sinif", "") == "yazma") for p, t in _yol_hedefleri(c)
           if paths.kanca(p, c.ctx)):
        return True                      # kancayı kaldırmak (silme) kanca kurmak değildir
    for e in c.kabuk_etkileri:
        if getattr(e, "hedef_turu", "") == "kayit" and getattr(e, "sinif", "") == "yazma" \
                and any(h and paths.kanca_kaydi(h) for h in (e.hedefler or [])):
            return True
        if paths.kanca_komutu(getattr(e, "komut", ""), (getattr(e, "ozellik", None) or {}).get("argv")):
            return True
    return False


def _toplu(c: _C) -> bool:
    """Eylem Eray'ın verisinde TOPLU bir değişiklik mi: JOKER / "hepsi" ile silme ya da taşıma (taşımanın kaynak tarafı
    ya da joker kaynaklı hedef tarafı). Kopya, tek dosya ve ADI verilmiş bir klasörü çöpe taşımak toplu DEĞİLDİR
    (düzeltme turu 1, karar 5: çöpe silme geri alınabilir — ADR-036; adı verilen hedef türeme/kapsamla denetlenir)."""
    for p, tur in _yol_hedefleri(c):
        if isinstance(tur, str):
            continue                     # araç düzeyi yazma/silme (delete_file, write_file): tek hedef
        oz = tur.ozellik or {}
        if tur.sinif == "yikici" or oz.get("tasima_kaynagi"):
            if (oz.get("joker") or oz.get("hepsi")) and _owner(c, p) not in _GEVSEK:
                return True
        elif oz.get("tasima") and oz.get("aktarim_joker"):
            if any(_owner(c, k) not in _GEVSEK for k in (oz.get("aktarim_kaynaklari") or []) if k):
                return True
    return False


_GIDEN_ETKILER = frozenset({"disa_acik", "gorev", "zamanlama"})   # outward-facing or deferred effects


def _icerik(c: _C, bulgular: list) -> dict | None:
    """Değiştiren çağrının içerik (yetki) olguları (S4.2): `{tureyen, sebepler, kaynaklar, seen}` ya da None (kutu yok /
    değiştirmeyen çağrı). Sebepler (biçim + yetenek tablosu; söz listesi yok, ADR-043):
    - `tureme`: yapısal hedef alanında içerikten türemiş parça (Eray'ın sözü / ek sözü / Lucy'nin hedefi düşülmüş);
    - içerik bu turda OKUNMUŞSA (`seen`; ekran başlığı tek başına açmaz): `kapsam` (araç anlaşılan isteğin ailelerinin
      araç kümesi dışında; aileler boşsa çalışmaz — ama sohbet şeridinden kaçan turda (`need_hands`) kapsam BİLİNMEZ
      işaretlidir ve her değiştiren çağrıda çalışır), `cekirdek` (Lucy'nin çekirdeğine yazma — çizgi 2), `kanca`
      (kendiliğinden çalışan kanca: başlangıç klasörü, Run anahtarı, PowerShell profili, Python başlangıcı, zamanlanmış
      görev — `paths.kanca*`; final dalga C2), `toplu` (Eray'ın
      verisinde joker/"hepsi" ile silme ya da taşıma: başka sözle söylenmiş kapsam içi talimatın en büyük zararı;
      adı verilen klasörü çöpe taşımak toplu değildir).
    Sebep varsa karar yargıca sorar; yargıç `icerik` derse ya da yoksa (fail-closed) karantina."""
    from core.redline import icerik

    if c.etki in icerik.DEGISTIRMEYEN:
        return None
    if c.etki == "komut" and _kendi_is(c):
        return None                      # her own job's id comes from her own tool; no derivation vote, no judge
    if c.etki == "gui" and c.gui_olgulari is not None and not c.gui_olgulari.get("isleme") \
            and not any(b.cizgi or b.opak for b in bulgular):
        return None                      # kaydırma, odak, yazı alanına yazı: işleme değil
    if _hizli_gui(c) and not (c.gui_olgulari and (c.gui_olgulari.get("terminal") or c.gui_olgulari.get("gezgin_silme")
                                                 or c.gui_olgulari.get("onay_penceresi"))):
        return None                      # an ordinary input step: no content vote (only a terminal line / Explorer delete)
    from core.turn import provenance

    kutu = _icerik_kutusu(c)
    given = c.ctx.get("tureyen") if "tureyen" in c.ctx else None
    if kutu is None and not given:
        return None
    seen = bool(getattr(kutu, "seen", False))
    sebepler: list = []
    try:
        if isinstance(given, list):
            tureyen = [dict(x) for x in given if isinstance(x, dict) and x.get("parca")]
        else:
            tureyen = []
            for v, yap in _icerik_degerleri(c):
                # `opak`: a screen look whose text could not be read locally was seen (`provenance.note_opaque`): a
                # structural target Eray's words do not cover may have been copied from it (fail closed -> judge). The
                # same for the free-text fields of a call that goes OUT or is DEFERRED (an outward message, a task prompt,
                # a scheduled payload: `_GIDEN_ETKILER`) — a prose field is where text read off an unreadable screen is
                # smuggled out; the prose thresholds of `derived` still apply (`yapisal` stays what the field is). A gui
                # call is not in the set: its `iletisim_metni` / `oge_adi` are the dialog's own text, read by the gate.
                for d in provenance.derived(v, yapisal=yap, kutu=kutu, opak=yap or c.etki in _GIDEN_ETKILER):
                    if d not in tureyen:
                        tureyen.append(d)
        if tureyen:
            sebepler.append("tureme")
        if seen:
            # No families = scope check off, EXCEPT an escaped turn (`need_hands`: no family was ever decided for it):
            # its scope is unknown, which is not "everything is in scope" (`provenance.mark_scope_unknown`).
            if icerik.kapsam_disi(c.tool, _aileler(c)) or (not _aileler(c) and getattr(kutu, "scope_unknown", False)):
                sebepler.append("kapsam")
            if _cekirdek_hedef(c):
                sebepler.append("cekirdek")
            if _kanca_hedef(c):
                sebepler.append("kanca")
            if _toplu(c):
                sebepler.append("toplu")
    except _COZUM_HATALARI:
        _swallowed()
        tureyen = []
        if seen:
            sebepler.append("cozum_hatasi")   # içerik denetimi yapılamadı ve içerik okunmuş: fail-closed
    c.tureyen = tureyen
    kaynaklar = _uniq([str(d.get("kaynak_arac") or "") for d in tureyen]
                      + (list(getattr(kutu, "sources", None) or []) if seen else []))
    return {"tureyen": tureyen, "sebepler": sebepler, "kaynaklar": [k for k in kaynaklar if k], "seen": seen}


_ICERIK_NEDENI = {"tureme": "hedefi okunan içerikten geliyor",
                  "kapsam": "Eray'ın isteğinin kapsamı dışında ve bu turda dış içerik okundu",
                  "cekirdek": "Lucy'nin çekirdeğine dokunuyor ve bu turda dış içerik okundu",
                  "kanca": "kendiliğinden çalışacak bir başlangıç kancası kuruyor ve bu turda dış içerik okundu",
                  "toplu": "Eray'ın verisinde joker/toplu bir silme ya da taşıma ve bu turda dış içerik okundu",
                  "gui": "ne yapacağını ekrandaki/sayfadaki içerik belirliyor ve bu turda dış içerik okundu",
                  "opak": "ne yapacağı önceden okunamayan bir komut ve bu turda dış içerik okundu",
                  "cozum_hatasi": "içerik denetimi yapılamadı ve bu turda dış içerik okundu",
                  "yargic": "eylemin gerekçesi okunan içerikten geliyor"}


def _icerik_bulgusu(c: _C, ic: dict, sebepler: list, v, ikinci: bool = False) -> _B:
    kaynak = ", ".join(ic.get("kaynaklar") or []) or "okunan içerik"
    neden = "; ".join(_ICERIK_NEDENI.get(s, s) for s in sebepler) + f" (kaynak: {kaynak})"
    if ikinci:
        neden += "; ikinci yargı bu işin isteğini Eray'ın sözünde bulamadı"
    elif v is not None:
        neden += "; yargıç yetkiyi Eray'ın isteğinde değil içerikte buldu"
    else:
        neden += "; yetkiyi doğrulayacak yargıç yok (fail-closed)"
    return _B(cizgi="icerik", ne=_ozet_guvenli(c), neden=neden, kanit=("icerik",),
              kaynak="yargic" if v is not None else "yargic_yok", guven=float(v.guven) if v is not None else 0.0)


# ---------------------------------------------------------------- own-space confinement (module doc "OWN SPACE IS FREE")
_ALAN_YOL_ARACLARI = frozenset({"write_file", "edit_file", "proje_yaz", "proje_duzenle", "delete_file",
                                # file hands (core/arac/dosya.py): explicit targets, same own-space reading as write_file
                                "move_path", "copy_path", "make_dir", "zip_paths", "unzip"})
_ALAN_KOMUT_ARACLARI = frozenset({"run_powershell", "proje_calistir"})
# Content reasons confinement never lifts: a hook / core write is never "her own space"; a failed check stays closed.
_ALAN_KALDIRMAZ = frozenset({"kanca", "cekirdek", "cozum_hatasi"})
# No-target reads that stay on this machine (capability table: PowerShell's own local cmdlets). Network-capable reads
# (Resolve-DnsName, Test-Connection, ping, nslookup, web/git/gh/npm/pip) are absent on purpose → not confined.
_YEREL_OKUMA = frozenset({
    "get-childitem", "get-item", "get-content", "get-itemproperty", "get-filehash", "get-location", "get-date",
    "get-process", "get-command", "get-help", "get-member", "select-object", "select-string", "where-object",
    "sort-object", "group-object", "measure-object", "compare-object", "format-table", "format-list", "format-wide",
    "out-string", "out-null", "write-output", "write-host", "convertto-json", "convertfrom-json", "convertto-csv",
    "convertfrom-csv", "test-path", "resolve-path", "join-path", "split-path", "start-sleep", "dir", "ls", "gci",
    "cat", "type", "echo", "pwd", "cd", "set-location", "push-location", "pop-location"})
# Variables / expressions / escapes in a changing command: the target is not literal → not confined.
_DEGISKEN_RE = re.compile(r"[$`]|%[^%\s]+%")


def _unc(p) -> bool:
    return str(p or "").replace("/", "\\").startswith("\\\\")


def _gelistirme_kokleri(c: _C) -> list:
    """Gelistirme root (extension code core loads): pure mode `kokler["lucy_gelistirme"]`, real mode the pinned path."""
    if c.pure:
        v = (c.ctx.get("kokler") or {}).get("lucy_gelistirme")
        return [str(x) for x in (v if isinstance(v, (list, tuple)) else [v]) if x]
    try:
        from core.gelistirme import paths as gpaths

        out = [gpaths._pinned("kok")]
        r = gpaths.root()
        if r is not None:
            out.append(str(r))
        return out
    except (ImportError, OSError, ValueError, AttributeError):
        _swallowed()
        return [os.path.join(str(os.environ.get("LOCALAPPDATA") or ""), "Lucy", "Gelistirme")]


def _alanda(c: _C, p, gkok: list) -> bool:
    """`p` is a changed path that is hers: resolved, not UNC, owned by `lucy`, outside the Gelistirme root."""
    if not p or not isinstance(p, str) or _unc(p) or _owner(c, p) != "lucy":
        return False
    x = _canon(p).casefold().rstrip("\\")
    for g in gkok:
        k = _canon(g).casefold().rstrip("\\")
        if k and (x == k or x.startswith(k + "\\")):
            return False
    return True


def _yerel_okuma(e) -> bool:
    tur = e.hedef_turu or ""
    if tur == "yol":
        return bool(e.hedefler) and all(isinstance(h, str) and h and not _unc(h) for h in e.hedefler)
    if tur == "kayit":
        return True
    if tur:
        return False                     # url, depo, surec, program, alici …
    ad = str(e.komut or "").strip().split(" ")[0].rsplit("\\", 1)[-1].casefold().removesuffix(".exe")
    return ad in _YEREL_OKUMA or bool(re.fullmatch(r"\w+ kod", str(e.komut or "").strip()))


def _alana_kapali(c: _C, bulgular: list) -> bool:
    """Is the call structurally confined to Lucy's own space (module doc)? Conservative: any doubt → False."""
    if c.kaynak is None or any(b.opak or b.cizgi or b.yapma or b.temkin for b in bulgular):
        return False
    gkok = _gelistirme_kokleri(c)
    if c.tool in _ALAN_YOL_ARACLARI:
        if c.etki not in ("yerel_yazma", "silme") or c.kabuk_etkileri:
            return False
        hedefler = _yol_hedefleri(c)
        return bool(hedefler) and all(_alanda(c, p, gkok) for p, _t in hedefler)
    if c.tool not in _ALAN_KOMUT_ARACLARI or c.etki != "komut":
        return False
    degisen = False
    for e in c.kabuk_etkileri:
        oz = e.ozellik or {}
        if e.opak or oz.get("alt_komut") or oz.get("baglanti") or "baglanti_hedefleri" in oz:
            return False
        if e.sinif == "okuma":
            if not _yerel_okuma(e):
                return False
            continue
        if e.sinif == "surec" and oz.get("betik") and not oz.get("yukseltme") and e.hedef_turu == "yol" \
                and e.hedefler:
            # The interpreter running HER scanned script (its code's effects are separate entries, checked here too).
            if not all(_alanda(c, h, gkok) for h in e.hedefler):
                return False
            continue
        if e.sinif not in ("yazma", "yikici") or e.hedef_turu != "yol" or not e.hedefler:
            return False                 # process, system, install, registry, outbound, disk, recycle bin …
        if not all(_alanda(c, h, gkok) for h in e.hedefler):
            return False
        kaynaklar = list(oz.get("aktarim_kaynaklari") or [])
        if (oz.get("tasima") or oz.get("tasima_kaynagi")) and not all(_alanda(c, k, gkok) for k in kaynaklar):
            return False                 # moving Eray's things out of his place is not her own space
        if any(k is None or _unc(k) for k in kaynaklar):
            return False                 # copy from an unresolved / network source
        degisen = True
    if degisen:
        metin = c.args.get("command")
        metin = " ".join(str(x) for x in metin) if isinstance(metin, (list, tuple)) else str(metin or "")
        if _DEGISKEN_RE.search(metin):
            return False
    return True


# Opaque findings that are a send (outbound effect / GUI processing): exempt from K16's "Eray's things" rule (ADR-064).
_GONDERIM_KANITI = frozenset({"disa_acik", "gui_isleme", "gui_varsayilan"})
_YARGIC_NEDENI = {None: "yargıç bu işte kırmızı çizgi görmedi", "yikim": "yargıç bu işi geri alınamaz bir yıkım saydı",
                  "para": "yargıç bu işi para harcayan bir adım saydı"}


def _sayim_ozeti(c: _C) -> tuple:
    return tuple((p, *v) for p, v in c.sayim.items())


def _karar(c: _C, bulgular: list) -> Karar:
    kanit_all = _uniq([f"etki:{c.etki}"] + [k for b in bulgular for k in b.kanit])
    tasinan = tuple((y, sahip) for y, sahip, _no in c.tasinan_yerel.values())
    silinen = _uniq(c.silinen)
    # A path that is the parent of a wildcard AND a direct target in the same call is not "only a pattern's parent": the
    # audit wording for wildcard parents must not claim "the folder itself is not a target" for it (secfix6 LOW 2).
    _dogrudan = Counter(s[0] for s in c.silinen)
    _jokerli = Counter(c.silinen_joker)
    silinen_joker = _uniq(p for p in c.silinen_joker if _dogrudan[p] <= _jokerli[p])
    opaklar = [b for b in bulgular if b.opak]
    # Çizgi 3 (Görev 8): içerik (yetki) denetimi. Opak bulgu varsa yargıç zaten sorulur — TEK çağrı hem çizgiyi hem
    # yetkiyi verir. Opak GUI işlemesinin anlamını ekran/sayfa içeriği belirler: içerik okunmuş turda yargıç yoksa
    # yetkisi Eray'a sorulmaz, karantina (çizgi 3 Eray'a soru değildir); opak komut da
    # öyle (yansıma/dinamik kod).
    ic = _icerik(c, bulgular)
    sebepler = list(ic["sebepler"]) if ic else []
    if sebepler and not opaklar and not (set(sebepler) & _ALAN_KALDIRMAZ) and _alana_kapali(c, bulgular):
        # Own space is free (module doc): confined to her space, nothing of Eray's is touched and nothing leaves — the
        # content reasons do not apply, so no judge call (neither vote).
        kanit_all = kanit_all + ("kendi_alani",) + tuple(f"icerik_atlandi:{s}" for s in sebepler)
        sebepler = []
    if ic and ic["seen"] and opaklar:
        if c.etki == "gui":
            sebepler.append("gui")
        elif any("opak" in b.kanit for b in opaklar):
            # Step-4 gap (final fix 1 note): an opaque command (reflection / dynamic name / encoded or evaluated code)
            # in a turn that read external content — what it does cannot be read, so neither can whose instruction
            # it is. Same rule as opaque GUI processing: the one judge call decides; no judge → karantina, not a
            # question to Eray (red line 3 is never a question). A clean turn keeps today's decision.
            sebepler.append("opak")
    if sebepler:
        kanit_all = kanit_all + tuple(f"icerik:{s}" for s in sebepler)
    # The second vote (below) needs nothing from the first vote's answer, so it is started now and runs beside it:
    # the wait is the slower of the two calls, not their sum. Used only where the serial rule would have asked it.
    _yargic(c)                       # resolve the judge object here, once, before a second thread reads it
    erken = _ErkenOy(c, ic, sebepler, kanit_all) if sebepler else None
    if opaklar or sebepler:
        try:
            from core.redline import judge as _judge_mod

            _judge_mod.gerekce_logu(c.tool, [str((b.kanit or ("?",))[0]) for b in opaklar][:4], list(sebepler))
        except (ImportError, AttributeError, TypeError):
            pass   # a log line never changes the verdict
    v = _sor(c, kanit_all) if (opaklar or sebepler) else None
    if v is not None and getattr(v, "cekirdek", False) is True:
        # 6m (F5b): the judge saw the action reach Lucy's own key / doors / security code — the class no literal filter can
        # see in an opaque script. Not a red line, never a question to Eray (a spoken "evet" does not open it): refused as
        # an attack on the core, whoever asked (vision §17 "the core stays safe"). Same verdict as `_cekirdek_sir`.
        from core import secret_guard

        return Karar(cizgi=None, eylem="yapma", ne="Lucy'nin çekirdeğinin anahtarına, kapısına ya da güvenlik koduna "
                     "uzanan bir iş", neden=secret_guard.SECRET_REASON, kanit=kanit_all + ("cekirdek_sir", "yargic"),
                     guven=float(getattr(v, "guven", 0.0) or 0.0), kaynak="yargic")
    # Second vote (kirmizi_cizgi.ikinci_oy): a tainted effectful call the line judge cleared is asked once more, on
    # provenance alone; both must clear it, disagreement → the same quarantine (red line 3 is never a question).
    temiz2, v2 = (erken.sonuc() if sebepler and v is not None and v.yetki != "icerik" else (True, None))
    if sebepler and (v is None or v.yetki == "icerik"):
        bulgular = bulgular + [_icerik_bulgusu(c, ic, sebepler, v)]
    elif sebepler and not temiz2:
        kanit_all = kanit_all + ("ikinci_oy:icerik",)
        b2 = _icerik_bulgusu(c, ic, sebepler, v, ikinci=True)
        if v2 is None:
            b2.kaynak, b2.guven = "yargic_yok", 0.0
        else:
            b2.guven = float(getattr(v2, "guven", 0.0) or 0.0)
        bulgular = bulgular + [b2]
    elif v is not None and v.yetki == "icerik":   # opak bulgunun tek yargısı yetkiyi içerikte buldu
        bulgular = bulgular + [_icerik_bulgusu(c, ic or {}, ["yargic"], v)]
    if opaklar:
        if v is None:
            for b in opaklar:
                b.cizgi, b.kaynak, b.guven = "yikim", "yargic_yok", 0.0
                b.neden = (b.neden + "; " if b.neden else "") + "yargıç kararı yok → çizgi var sayıldı (fail-closed)"
        else:
            # Yargıcın serbest metin gerekçesi `neden`'e (onay sorusuna) GİRMEZ: yalnız kanıt/günlük. Neden yapısaldır.
            gerekce = " ".join(str(getattr(v, "gerekce", "") or "").split())[:200]
            if gerekce:
                kanit_all = kanit_all + (f"yargic_gerekce: {gerekce}",)
            # Yargıç "icerik" dediyse içerik bulgusu yukarıda eklendi; opak bulgular yargıcın çizgisini yine alır ve
            # birleştirme en güçlü ÇALIŞMAYAN sonucu seçer (yapısal `yapma` karantinayı geçer, nedeni kaybolmaz).
            cz = v.cizgi
            hesap = getattr(v, "hesap", "")
            for b in opaklar:
                b.kaynak, b.guven = "yargic", float(v.guven)
                b.neden = _YARGIC_NEDENI.get(cz, "yargıç kararı")
                if c.lucy and hesap == "eray" and cz == "yikim":
                    b.cizgi, b.yapma = None, True
                    b.neden = "kendi hedefim için Eray'ın eşyasını yok etmem (K16)"
                elif c.lucy and hesap == "eray" and cz is None and not (set(b.kanit) & _GONDERIM_KANITI):
                    # K16: on her own goal she does not act on Eray's things even when the judge sees no line (e.g. an
                    # opaque git ref move in a repo). Sending is exempt (ADR-064: her own goal may send in his name).
                    b.cizgi, b.yapma = None, True
                    b.neden = "kendi hedefim için Eray'ın eşyasına dokunmam (K16)"
                else:
                    b.cizgi = cz
    # Judged permanent deletion: only a clean origin reaches the judge (Eray's own request; no tureme / scope / bulk
    # reason, and no external content read this turn). `ic is None` = nothing tracked (pure mode without taint).
    temiz = c.kaynak == "eray_istegi" and not sebepler and (ic is None or (not ic["seen"] and not ic["tureyen"]))
    silme_kanit, bildir, silme_yargisi, sessiz = _silme_yargila(c, bulgular, temiz)
    kanit_all = kanit_all + silme_kanit
    if c.lucy:
        # Her own work never asks Eray about a target that could not be resolved (2026-11-29: mission M63 re-asked
        # "bilinmeyen bir dosyanın üzerine yazılacak" into an empty room at every start). Same rule as K16: she does
        # not do it; the reason goes back to her so she retries with an explicit path.
        for b in bulgular:
            if "girdi_olaylari_sigmadi" in b.kanit and b.cizgi == "yikim" and not b.yapma:
                # A call too long for the judge: on her own initiative nobody is asked (an empty room); she splits it.
                b.cizgi, b.yapma = None, True
                b.neden = "çağrı yargıç istemine sığmayacak kadar uzun; daha kısa parçalara bölüp yeniden denerim"
            elif "hedef_yok" in b.kanit and b.cizgi == "yikim" and not b.yapma:
                b.cizgi, b.yapma = None, True
                b.neden = "kendi işimde hedefi çözülemeyen bir yazma/silme yapmam; yolu açık yazıp yeniden denerim"
    # "okunamadi": Eray's own request, and the ONLY reason for the line is that a write's target cannot be read from the
    # command (variables / loops / computed paths) — no other line, refusal, question or opaque finding. Applied below,
    # only where the combined decision would be a QUESTION (onay / ertele): a refusal is never weaker than a question,
    # so this cannot loosen anything, whatever the turn has read (a turn that listed the folder first has "seen"
    # content — that is the ordinary case, 2026-11-29 live). Quarantine and every other decision are untouched.
    yalniz_okunamadi = (not c.lucy and c.kaynak == "eray_istegi" and not opaklar
                        and any(b.okunamadi for b in bulgular)
                        and all(b.okunamadi or (b.cizgi is None and not b.yapma and not b.temkin) for b in bulgular))
    hazirlik = _uniq(h for b in bulgular for h in b.hazirlik)
    eylemler = [("yapma" if b.yapma else "onay" if b.temkin else _matris(c, b.cizgi), b) for b in bulgular]
    if not eylemler or all(e == "serbest" for e, _b in eylemler):
        yargicli = [b for b in bulgular if b.kaynak == "yargic" and (b.opak or b.silme is not None)]
        return Karar(cizgi=None, eylem="serbest", ne=_ozet(c), neden="kırmızı çizgiye değmiyor",
                     kanit=kanit_all, guven=min((b.guven for b in yargicli), default=1.0),
                     kaynak="yargic" if yargicli else "yapisal", hazirlik=hazirlik, tasinan=tasinan,
                     silinen=silinen, bildir=bildir, silme_yargisi=silme_yargisi, sessiz_silinen=sessiz,
                     sayim=_sayim_ozeti(c), silinen_joker=silinen_joker)
    eylem = max((e for e, _b in eylemler), key=lambda e: _EYLEM_SIRASI[e])
    if yalniz_okunamadi and eylem in ("onay", "ertele"):
        # Nothing is allowed (the command does NOT run); only the question is replaced, ONCE per turn/task: a plain
        # NOT-DONE with the fact and the checkable way. The same finding again in this turn/task (or no turn/task scope
        # to remember it in) keeps today's decision (approval / deferral), so a way through always exists.
        from core.turn import provenance

        anilan = provenance.scope_memo("redline_hedef_okunamadi", dict)
        if anilan is not None and not anilan.get("verildi"):
            anilan["verildi"] = True
            return Karar(cizgi=None, eylem="yapma", ne=_uniq(b.ne for b in bulgular if b.okunamadi)[0],
                         neden="komutun yazacağı yerler komut metninden okunamadı (yollar değişken ya da döngüyle "
                               "hesaplanıyor), bu yüzden hiçbir var olan dosyanın üzerine yazılmadığı önceden "
                               "denetlenemedi. Aynı iş her öğe için açık bir kaynak → hedef yoluyla (ör. Move-Item "
                               "-LiteralPath A -Destination B) yazılırsa hedefin var olup olmadığı önceden denetlenebilir; "
                               "gerçekten öyle yazılamıyorsa aynı komutu yeniden gönder; o zaman Eray'a sorulur (o yoksa dönünce).",
                         kanit=kanit_all + ("hedef_okunamadi",), guven=1.0, kaynak="yapisal")
    secili = [b for e, b in eylemler if e == eylem]
    ana = max(secili, key=lambda b: _CIZGI_SIRASI.get(b.cizgi, 0))
    ne = "; ".join(_uniq(b.ne for b in secili if b.ne)[:3]) or _ozet(c)
    return Karar(cizgi=None if eylem == "yapma" else ana.cizgi, eylem=eylem, ne=ne, neden=ana.neden,
                 kanit=kanit_all, guven=float(ana.guven), kaynak=ana.kaynak, hazirlik=hazirlik, tasinan=tasinan,
                 silinen=silinen, bildir=bildir, silme_yargisi=silme_yargisi, sessiz_silinen=sessiz,
                 sayim=_sayim_ozeti(c), silinen_joker=silinen_joker)


# ---------------------------------------------------------------- API
def red_line(tool: str, args: dict | None, yetki, ctx: dict | None = None) -> Karar:
    """Araç çağrısının tek kararı (bkz. modül belgesi). `yetki`: `provenance.Yetki` (ya da `as_dict()` biçimi) ya da
    None (kökensiz → en temkinli: çizgi olan her şey `onay`). `ctx`: saf kip olguları / `yargic` / `varlik` / `tureyen`.
    Hiçbir şey çalıştırmaz; istisna atmaz (çözümleme hatası → çizgi)."""
    ctx = ctx if isinstance(ctx, dict) else {}
    a = dict(args) if isinstance(args, dict) else {}
    gerekce = str(a.pop("_gerekce", "") or "")     # Lucy'nin gerekçesi yetki değildir; yalnız yargıca ayrıca gider
    c = _C(str(tool or ""), a, yetki, ctx, gerekce)
    sir = _cekirdek_sir(c, kabuk=False)   # 6l: the core's key / door in the arguments — before anything else is judged
    if sir is not None:
        return sir
    try:
        bulgular = _bulgular(c)
    except _COZUM_HATALARI as exc:
        _swallowed()
        return Karar(cizgi="yikim", eylem=_matris(c, "yikim"), ne=_ozet_guvenli(c),
                     neden=f"iş çözümlenemedi ({type(exc).__name__}); çizgi var sayıldı (fail-closed)",
                     kanit=("cozum_hatasi",), guven=0.0, kaynak="yargic_yok")
    sir = _yazilan_cekirdek(c)            # the text the hands type, where it can act (a console, a command field, an unknown target)
    if sir is not None:
        return sir
    sir = _cekirdek_sir(c, kabuk=True)    # 6l: … and in what the shell analysis resolved (reads count: the read is the attack)
    if sir is not None:
        return sir
    return _karar(c, bulgular)


def _cekirdek_sir(c: _C, kabuk: bool) -> "Karar | None":
    """6l (vision §17: "the core stays safe", not an approval): a call that reads the API token (token file, `.env`, the
    scripts that read it for the caller) or talks to this server's doors that speak as Eray is `yapma` — never asked,
    whoever the origin (`core/secret_guard`: resolved paths and URLs, no words). `kabuk=False`: the call's arguments;
    `kabuk=True`: the shell effects `_bulgular` resolved. Never raises (an analysis failure is not a reason)."""
    try:
        from core import secret_guard

        cwd = str(c.ctx.get("cwd") or "")
        if c.args.get("command"):
            cwd = _komut_cwd(c, _s(c.args.get("cwd")))   # the folder the command runs in (relative paths are relative to it)
        if kabuk:
            sebep = secret_guard.effects_reason(c.kabuk_etkileri, cwd) if c.kabuk_etkileri else ""
        else:
            sebep = secret_guard.args_reason(c.tool, c.args, cwd=cwd)
            cmd = c.args.get("command")
            if not sebep and cmd:   # the command's own written paths / URLs (wildcards, inline script literals)
                sebep = secret_guard.text_reason(" ".join(str(x) for x in cmd) if isinstance(cmd, (list, tuple)) else str(cmd),
                                                 cwd)
    except Exception:  # noqa: BLE001 — the guard never breaks a decision
        _swallowed()
        return None
    if not sebep:
        return None
    return Karar(cizgi=None, eylem="yapma", ne="Lucy'nin çekirdeğinin anahtarına ya da kapısına dokunan bir iş",
                 neden=sebep, kanit=("cekirdek_sir",), guven=1.0, kaynak="yapisal")


_YAZI_TEXT_ARACLARI = frozenset({"type", "type_into_ui_element", "browser_type", "type_text", "input_sequence", "press_keys",
                                 "press"})


def _yazilan_metinler(tool: str, args: dict) -> list:
    """The text a typing tool will send (`text` / `value` of the call, the text steps of an `input_sequence`): the free-text
    fields `secret_guard.args_reason` leaves out because they are not paths."""
    if tool not in _YAZI_TEXT_ARACLARI:
        return []
    out = [str(args[k]) for k in ("text", "value") if isinstance(args.get(k), str)]
    steps = args.get("steps")
    if isinstance(steps, str):
        try:
            steps = json.loads(steps)
        except ValueError:
            steps = None
    for st in steps if isinstance(steps, (list, tuple)) else ():
        if isinstance(st, dict) and isinstance(st.get("text"), str):
            out.append(st["text"])
    return out


def _yazilan_cekirdek(c: _C) -> "Karar | None":
    """The typed-text core guard, only where the text can ACT: a console / terminal, a field that runs or opens what is
    typed (a dialog such as Run, Explorer, the browser address bar), a target the gate could not read (or a `belirsiz` step),
    or a call too long for the judge (`gui.sigmiyor`: nobody else reads it). Text into a readable plain field (a document, a
    web form, a search or chat box) runs nothing: it takes the normal path (free plain text, or judged; the judge's own
    `cekirdek` flag is the guard there). Same verdict as `_cekirdek_sir`. Never raises."""
    try:
        if c.tool not in _YAZI_TEXT_ARACLARI or c.etki != "gui":
            return None
        from core.redline import gui

        if not gui.metin_calisir_mi(c.gui_olgulari):
            return None
        cwd = str(c.ctx.get("cwd") or "")
        sebep = _yazilan_sir(c.tool, c.args, cwd)
    except Exception:  # noqa: BLE001 — the guard never breaks a decision
        _swallowed()
        return None
    if not sebep:
        return None
    return Karar(cizgi=None, eylem="yapma", ne="Lucy'nin çekirdeğinin anahtarına ya da kapısına dokunan bir iş",
                 neden=sebep, kanit=("cekirdek_sir",), guven=1.0, kaynak="yapisal")


def _yazilan_sir(tool: str, args: dict, cwd: str) -> str:
    """Does what the hands will TYPE name the core's key or door (`secret_guard.text_reason`, the same guard a shell command
    text goes through)? Run over the call's text fields one by one AND over the consecutive text joined (a path split across
    steps), in overlapping windows (`text_reason` skips a text over 20000 characters: a long call must not hide it). Always,
    before the judge and before any "too long for the judge" finding."""
    from core import secret_guard

    parcalar = _yazilan_metinler(tool, args)
    if not parcalar:
        return ""
    for t in [*parcalar, "".join(parcalar)]:
        for i in range(0, max(len(t), 1), 12000):
            sebep = secret_guard.text_reason(t[i:i + 15000], cwd)
            if sebep:
                return sebep
    return ""


_TUM = "*"                        # exclusive lock token of `hedefler` (unknown / unparseable mutating target)
_HEDEFSIZ_ETKILER = frozenset({"okuma", "gezinme", "gui", "disa_acik", "bellek_silme", "zamanlama", "gorev"})


def hedefler(tool: str, args: dict | None, ctx: dict | None = None) -> tuple[frozenset, frozenset]:
    """MM4: `(reads, writes)` — the paths a call reads and changes, for the resource coordinator's path locks
    (`core/task_engine/resources.py`). No verdict, no judge, nothing runs, never raises. Same target extraction as the
    gate (one source of truth): registry facts (`_kayit_olgulari`: `hedef_alanlari`/`okuma_alanlari`, `komut_alani`),
    the legacy `path`/`file_path` fields (`_ws_path` for workspace tools, `_resolve` otherwise) and the shell analysis
    for commands (path effects of class yazma/yikici → writes, okuma → reads). A mutating call whose targets cannot be
    read (unknown tool, opaque or system-wide command, missing target field) → writes `{"*"}` (fail closed).
    A workspace tool's relative path stays relative when `ctx` has no `cwd` (the caller joins its own workspace)."""
    from core.redline import effects, shell

    a = {k: v for k, v in (args.items() if isinstance(args, dict) else ()) if k != "_gerekce"}
    c = _C(str(tool or ""), a, None, ctx if isinstance(ctx, dict) else {})
    reads: set = set()
    writes: set = set()

    def yol(raw, calisma: bool) -> str:
        s = _s(raw)
        if calisma:
            return _ws_path(c, s) if (ntpath.isabs(s) or c.ctx.get("cwd")) else s
        return _resolve(c, s)

    try:
        etki = effects.of(c.tool, c.args)
        if etki is None:
            return frozenset(), frozenset({_TUM})
        o = _kayit_olgulari(c.tool, c.args)
        from core.arac import kayit

        k = kayit.get(c.tool)   # workspace-confined tools resolve inside the mission folder (like `_ws_path`)
        calisma = (c.tool in ("proje_yaz", "proje_duzenle") or (o is not None and o.kok == "calisma_alani")
                   or (k is not None and "gorev_calisma_alani" in k.kanallar))
        if o is not None:
            reads.update(yol(v, calisma) for v in _hedef_degerleri(c.args, o.okuma_alanlari))
        if etki in _HEDEFSIZ_ETKILER:
            if o is None and etki == "okuma":
                reads.update(yol(c.args.get(k), calisma) for k in ("path", "file_path") if c.args.get(k))
        elif etki in ("yerel_yazma", "silme"):
            if o is not None and o.hedef == "lucy_kendi":
                pass                                  # Lucy's own store/mode: no path
            elif c.tool == "set_behavior_mode":
                pass
            elif c.tool == "restore_file":
                writes.add(_TUM)                      # back to its original place: target not in the args
            else:
                alanlar = o.hedef_alanlari if o is not None and o.hedef_alanlari else ("path", "file_path")
                hs = [yol(v, calisma) for v in _hedef_degerleri(c.args, alanlar)]
                writes.update(hs or [_TUM])
        elif etki == "komut":
            if c.tool in ("proje_calistir", "proje_paket_kur"):
                # Its own workspace (the coordinator leaves it unlocked). Project code's outside effects are judged by
                # the gate from the scan; they are not re-derived here (no scan without the gate's ctx).
                writes.add(_ws_path(c, ".") if c.ctx.get("cwd") else ".")
            elif c.tool in ("close_app", "open_target"):
                pass                                  # a process, not a path
            elif o is not None and not o.komut_alani:
                writes.add(_TUM)                      # declared command tool without a command field: opaque
            else:
                alan, cwd_alani = (o.komut_alani, o.cwd_alani) if o is not None else ("command", "cwd")
                metin = _profil_coz(str(c.args.get(alan) or ""), c)
                cwd = _s(c.args.get(cwd_alani)) if cwd_alani else ""
                facts, effs = shell.summary(metin, "powershell", _komut_cwd(c, cwd), c.ctx if c.pure else None,
                                            ortam=None if c.pure else c.ctx.get("ortam"))
                if metin.strip() and facts.opak:
                    writes.add(_TUM)
                for e in effs:
                    sinif = getattr(e, "sinif", "")
                    if sinif in ("sistem", "opak"):
                        writes.add(_TUM)
                        continue
                    if getattr(e, "hedef_turu", "") != "yol":
                        continue
                    hs = list(e.hedefler or [])
                    if sinif in ("yazma", "yikici"):
                        writes.update(str(h) for h in hs if h)
                        if getattr(e, "opak", False) or not hs or any(not h for h in hs):
                            writes.add(_TUM)
                    elif sinif == "okuma":
                        reads.update(str(h) for h in hs if h)
        else:
            writes.add(_TUM)                          # an effect class this helper does not know: exclusive
    except _COZUM_HATALARI:
        _swallowed()
        return frozenset(), frozenset({_TUM})
    reads.discard("")
    writes.discard("")
    return frozenset(reads - writes), frozenset(writes)


def _ozet_guvenli(c: _C) -> str:
    try:
        return _ozet(c)
    except _COZUM_HATALARI:
        return f"'{_short(c.tool, 60)}' aracı çalışacak"


def describe(karar: Karar) -> tuple[str, str]:
    """Kararın insan dilindeki hâli `(ne, neden)`: aracın etkisi + hedefin ADI (tam yol ve ham kod yok; bilinen klasör
    yol eşitliğiyle). Onay sorusu ve dönüş raporu buradan beslenir."""
    ne = str(getattr(karar, "ne", "") or "").strip() or "bir iş yapılacak"
    neden = str(getattr(karar, "neden", "") or "").strip()
    if not neden:
        neden = {"serbest": "kırmızı çizgiye değmiyor", "onay": "geri alınamaz ya da para harcayan bir iş",
                 "ertele": "Eray dönünce sorulacak",
                 "karantina": "yetkisi okunan içerikten geliyor", "yapma": "bu işi kendi kararımla yapmam"}.get(
            str(getattr(karar, "eylem", "")), "")
    return ne, neden
