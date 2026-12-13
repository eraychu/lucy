"""Lucy'nin çok eksenli ruh hali motoru — TEK DUYGU KAYNAĞI (kalıcı, tur bazlı).

Amaç: asistanın her turda "aşırı kibar robot" olmasını engellemek; Faz 2'de
gerçekten hisseden, kin tutan, utanabilen, kıskanabilen bir psikoloji motoru.

Klasik eksenler (Faz 1, korunur):
- `valence` (-1..1): genel duygusal ton (keyifli ↔ keyifsiz).
- `patience` (0..1): sabır. Düşerse tersler, huysuzlaşır.
- `affinity` (0..1): Eray'a yakınlık. **Faz 2:** artık ortalamaya geri sönmez,
  kalıcı evrimleşir (`bond_stage()`: yeni → arkadaş → yakın → özel).

Faz 2 çok eksenli durum (`axes` alt sözlüğü):
- `anger` (0..1): öfke. Hakaret/ısrarla artar; onarım döngüsü ve zamanla azalır.
- `hurt` (0..1): kırgınlık/trip. AI etiketi, küçümsenme, ilgisizlikle artar.
- `flustered` (0..1): utanma/kızarma. İltifat, baş okşama, romantik sözle artar.
- `playful` (0..1): oyunbazlık. Şaka/enerjiyle artar; ciddi anlarda söner.
- `energy` (0..1): canlılık. Etkileşim artırır, uzun sessizlik düşürür.
- `speech_fatigue` (0..1): konuşma yorgunluğu. Lucy'nin gerçek cevap hacminden
  hesaplanır; yükselince daha kısa, sakin cevaplar verir.

Kurallar:
- Hakaret/azarlama sabrı düşürür, öfke/kırgınlığı yükseltir ve küsme başlatır. Küslük (`kus`, C3) açık
  kırgınlıktan doğar, zamanla (yakınlık, rica, öfke çarpanlarıyla) ve gönül almayla çözülür; tur saymaz.
- İltifat, özür, teşekkür küsneyi çözer; utanma/oyunbazlığı ve keyfi yükseltir.
- Öfke/kırgınlık Lucy cevap verdikçe mekanik olarak silinmez; `core.repair_loop`
  kademeli gönül alma yapar.
- Zamanla sönümlenir (valence/anger/hurt/flustered/playful/fatigue) ve her turda
  hafifçe toparlanır; `affinity` kalıcıdır.
- `prompt_line()` sistem istemine `[RUH HALİ]` satırı olarak eklenir.
- `bias_emotion()` cümle bazlı duygu tahminini ruh haline göre harmanlar (avatar).
- `emotion_axes()`/`bond_stage()` karar katmanlarına (veto, TTS, avatar) besler.

Kalıcı dosya: `data/mood.json` (atomik yazım). Testler `MOOD_PATH`'i geçici
dosyaya çevirip `reset()` çağırır.
"""
from core.jarvis_log import swallowed as _swallowed
import atexit
import copy
import json
import math
import re
import threading
import time
from pathlib import Path

from core.jarvis_log import get_logger

log = get_logger("mood")

BASE_DIR = Path(__file__).resolve().parent.parent
# JARVIS_MOOD_FILE: testler gerçek data/mood.json'a yazmasın (state_manager deseni).
from core.data_paths import data_file as _data_file  # noqa: E402
MOOD_PATH = _data_file("JARVIS_MOOD_FILE", "mood.json")

_LOCK = threading.RLock()
_STATE = None
_STATE_PATH = None

DEFAULT_AXES = {
    "anger": 0.0,
    "hurt": 0.0,
    "flustered": 0.0,
    "playful": 0.0,
    "energy": 0.72,
    "speech_fatigue": 0.0,
}

DEFAULTS = {
    "valence": 0.15,
    "patience": 0.68,
    "affinity": 0.55,
    "short_streak": 0,
    "last_ts": 0.0,
    "turns": 0,
    "last_trigger": "",
    "history": [],
    "axes": dict(DEFAULT_AXES),
    "bond_seen": "close",   # en son bildirilen bağ aşaması (geçiş diyaloğu için)
    # --- Duygu otoritesi v2 (ADR-031; şema 2) ---
    "appraisals": [],       # neden kayıtları (soul/affect/appraisal.py)
    "grievances": [],       # kırgınlık defteri (soul/affect/grievances.py)
    "tone": [],             # son konuşmaların tonu
    "leave_notice_at": 0.0,  # Eray "birazdan gelirim" dediği an
    "eray_ts": 0.0,         # Eray'ın da içinde olduğu son duygu olayı (enerji hedefi; Lucy'nin kendi sözü saymaz)
    # --- C3 Duygu: küslük kırgınlıktan doğar, kendiliğinden söner (tur saymaz) ---
    "kus": {"duzey": 0.0, "at": 0.0},
    # C3 §5: son kaydedilen hâl küs müydü (`_kus_watch`: küslüğe giriş / çıkış durum kaydı `sulk_start` / `sulk_end`).
    "kus_hal": False,
    # C3: içinde kalan bir istek (ukde; otoritesi core/mind/will) ruh hâlinde burukluk izi bırakır,
    # `ic_dunya.ukde.burukluk_tau_sn` ile kendiliğinden söner (`note_ukde`, `ukde_trace`).
    "ukde_izi": {"guc": 0.0, "at": 0.0},
    # Y2 T1: the last noticed look into her own space per thing (diary / work / archive / other), so his confession
    # of the same act is not counted twice (`apply_kurcalama_act`; kept as long as the ledger merges a grievance).
    "kurcalama_izi": {},
}

# Bağ aşamaları: affinity kalıcı evrimleşir, ortalamaya geri sönmez.
BOND_STAGES = (
    (0.72, "partner", "özel"),
    (0.48, "close", "yakın"),
    (0.28, "friend", "arkadaş"),
    (0.00, "new", "yeni"),
)

# Veto ve karar katmanları için eşikler (tek yerde).
ANGER_FURIOUS = 0.70      # bu eşik üzeri: veto hakkı / öfke patlaması
ANGER_ANNOYED = 0.42
HURT_HIGH = 0.50
FLUSTERED_HIGH = 0.50
PLAYFUL_HIGH = 0.45
ENERGY_LOW = 0.30
FATIGUE_HIGH = 0.60


# --- Tetikleyici sözlükleri (küçük harf, Türkçe karakterler korunur) ---
_AFFECTION = (
    "aşkım", "askim", "canım", "canim", "tatlım", "tatlim", "bebeğim", "bebegim",
    "sevgilim", "kuzum", "güzelim", "guzelim", "seni seviyorum", "özledim", "ozledim",
    "harikasın", "harikasin", "mükemmelsin", "mukemmelsin", "iyi ki varsın", "iyi ki varsin",
    "çok iyisin", "cok iyisin", "seninle güzel", "seninle guzel",
)
_APOLOGY = (
    "özür", "ozur", "pardon", "kusura bakma", "hatalıydım", "hataliydim", "haklısın",
    "haklisin", "kızdırmak istemedim", "kizdirmak istemedim", "yanlış anladım", "yanlis anladim",
)
_THANKS = ("teşekkür", "tesekkur", "sağ ol", "sag ol", "sağol", "sagol", "eyvallah")
_INSULT = (
    "aptal", "salak", "gerizekalı", "gerizekali", "işe yaramaz", "ise yaramaz",
    "beceriksiz", "sus artık", "sus artik", "kes sesini", "boşver sen", "bosver sen",
    "yapamadın", "yapamadin", "berbat", "rezalet", "sen kimsin",
)
# Sevgi sözcüğü içeren ama sevgi OLMAYAN deyimler ("canım sıkıldı" = canı sıkıldı). Eşleşmeden önce silinir.
_IDIOMS_RE = re.compile(
    r"\bcan[ıi]m(ı|i)?\s+(s[ıi]k|yan|ac[ıi]|[çc][ıi]k|isti|ist[ie]|al[ıi]n)\w*", re.IGNORECASE)
# Kelime BAŞI sınırı: "kapat" gibi alt dizeler başka kelimenin ortasında eşleşmesin; Türkçe ekler serbest
# ("aptalsın", "canımsın" eşleşir).
_WORD_START = r"(?<![0-9a-zçğıöşüâîû])"
_AI_LABEL = (
    "yapay zeka", "robotsun", "robot musun", "gerçek değilsin", "gercek degilsin",
    "rol yapma", "sadece bir program", "sadece programsın", "asistansın", "asistansin",
)
_JOKE = ("haha", "ahah", "dalga", "şaka", "saka", "komik", "güldüm", "guldum")
_SHORT_OK = ("ok", "okay", "tamam", "tmm", "he", "hee", "hmm", "hm", "evet", "yok", "peki")


def _clamp(v, lo=0.0, hi=1.0):
    return max(lo, min(hi, float(v)))


def _num(data: dict, key: str, default: float) -> float:
    """None-güvenli sayı: 0.0 GEÇERLİ bir değerdir (eskiden `x or 0.68` sabrı 0'ken 0.68 okuyordu)."""
    v = data.get(key)
    if v is None:
        return float(default)
    try:
        return float(v)
    except (TypeError, ValueError):
        return float(default)


def _load() -> dict:
    """Durumu döndürür (dosyadan bir kez, bozuksa varsayılanlar)."""
    global _STATE, _STATE_PATH
    with _LOCK:
        if _STATE is not None and _STATE_PATH == str(MOOD_PATH):
            return _STATE
        data = copy.deepcopy(DEFAULTS)
        from core import state_schema
        raw = state_schema.read_json(MOOD_PATH, "mood")
        for key in DEFAULTS:
            if key in raw:
                data[key] = raw[key]
        # Faz 2: eksik/bozuk `axes` alt sözlüğünü varsayılanlarla tamamla.
        axes = dict(DEFAULT_AXES)
        if isinstance(data.get("axes"), dict):
            axes.update({k: v for k, v in data["axes"].items() if k in DEFAULT_AXES})
        data["axes"] = axes
        data["history"] = list(data.get("history") or [])[-20:]
        _STATE, _STATE_PATH = data, str(MOOD_PATH)
        # Kapalı geçen süre de zamandır (stab1 2026-11-23): diskten ilk okumada canlı döngünün AYNI sönüm yasası
        # (`_decay`) son olaydan bu yana geçen gerçek duvar saatine uygulanır. Eskiden sönüm yalnız bir olayda
        # çalışıyordu; açılıştaki okumalar (avatar hidrasyonu, bilinç satırı) ~25 sa önceki öfkeyi (0.93, "angry")
        # aynen gösteriyordu. Açık kırgınlıklar tabandır (`_grievance_floor`) ve küslük okunduğu an hesaplanır —
        # bilerek süren duygular sürer, ham öfke/utanma/oyunculuk gevşer. Lucy'nin kendi olayı sayılır (eray=False:
        # Eray'la etkileşim zamanı değişmez).
        _decay(data, eray=False)
        return data


FLUSH_DELAY_SEC = 1.0  # disk yazımı bu kadar sonra, tek seferde (tur başına 2-3 senkron yazım vardı)
# (sürüm, yol, veri kopyası) — yazılmayı bekleyen son durum. Sürüm her `_save`'de artar (mühendislik: yazım sırası,
# davranış sayacı değil); bir flush kilidi bıraktıktan sonra yazarken daha yeni bir flush araya girerse eski veri yenisinin
# üstüne YAZILMAZ (`_WRITTEN`, yazım kilidi altında denetlenir).
_PENDING: tuple | None = None
_FLUSH_TIMER: threading.Timer | None = None
_WRITE_LOCK = threading.Lock()
_FILE_LOCK = threading.Lock()   # disk yazımı tek sırada (sıcak yol `_WRITE_LOCK`'u beklemez)
_SEQ = 0
_WRITTEN: dict[str, int] = {}   # yol → diske inen son sürüm


def _save(data: dict) -> bool:
    """RAM durumu ANINDA güncellenir; disk yazımı gecikmeli tek yazıcıya devredilir (sıcak yol bloklanmaz).

    Her kayıttan önce küslüğe giriş / çıkış görülür (`_kus_watch`; C3 §5): küslük okunduğu an hesaplandığı için geçiş
    hangi yazma kapısında görülürse orada tek bir durum kaydı olur (mood kilidi altında; yayın kilit dışında)."""
    global _STATE, _STATE_PATH, _PENDING, _FLUSH_TIMER, _SEQ
    _kus_watch(data)
    path = str(MOOD_PATH)
    with _WRITE_LOCK:
        _STATE, _STATE_PATH = data, path
        _SEQ += 1
        _PENDING = (_SEQ, path, copy.deepcopy(data))
        if _FLUSH_TIMER is None:
            _FLUSH_TIMER = threading.Timer(FLUSH_DELAY_SEC, flush)
            _FLUSH_TIMER.daemon = True
            _FLUSH_TIMER.start()
    return True


def flush() -> bool:
    """Bekleyen durumu atomik yaz (zamanlayıcı, kapanış ve testler çağırır). Eşzamanlı iki flush'ta (zamanlayıcı +
    kapanış) yalnız daha yeni sürüm diske iner; yazım başarısızsa ve arada yenisi gelmediyse durum yeniden bekler."""
    global _PENDING, _FLUSH_TIMER
    with _WRITE_LOCK:
        pending, _PENDING = _PENDING, None
        _FLUSH_TIMER = None
    return _flush_pending(pending)


def _flush_pending(pending: tuple | None) -> bool:
    """`flush`'ın kilit dışı yarısı: alınmış bekleyen durumu yaz (yalnız diske inen son sürümden yeniyse)."""
    global _PENDING
    if pending is None:
        return True
    seq, path, data = pending
    with _FILE_LOCK:
        if seq <= _WRITTEN.get(path, 0):
            return True   # daha yeni bir sürüm zaten yazıldı: bayat veri onun üstüne inmez
        ok = _write_file(Path(path), data)
        if ok:
            _WRITTEN[path] = seq
    if not ok:
        with _WRITE_LOCK:
            if _PENDING is None:
                _PENDING = pending   # sonraki kayıt / flush yeniden dener (yenisi geldiyse o yazılır)
    return ok


def _write_file(path: Path, data: dict) -> bool:
    from core import state_schema
    from core.data_paths import atomic_write_json

    try:
        atomic_write_json(path, state_schema.stamp("mood", dict(data)), indent=1)
        return True
    except (OSError, TypeError, ValueError) as exc:
        log.warning(f"ruh hali yazılamadı ({path.name}): {type(exc).__name__}: {exc}")
        return False


atexit.register(flush)


def _axes(data: dict) -> dict:
    """`axes` alt sözlüğüne güvenli erişim (her zaman tam anahtar seti döner)."""
    ax = data.get("axes")
    if not isinstance(ax, dict):
        ax = dict(DEFAULT_AXES)
        data["axes"] = ax
    for key, default in DEFAULT_AXES.items():
        if key not in ax:
            ax[key] = default
    return ax


def _ritim_hedef(taban: float, now: float) -> float:
    """Enerji hedefini Eray'ın öğrenilmiş ritmine hafifçe çeker (`core/mind/life`). Tek yön: `mood` → `life` okur, `life`
    mood'u bilmez. Ritim verisi yok / `yasam.v1` kapalı / okuma hatası → `taban` birebir. Tetik değil, yalnız hedef."""
    try:
        from core import config

        try:
            if not config.get("yasam.v1"):
                return taban
        except KeyError:
            pass  # ayar henüz tanımlı değil: açık say
        from core.mind import life, urges

        beklenen = life.expected_liveliness(now)
        if beklenen is None:
            return taban
        guven = life.rhythm_confidence(now)
        r = urges.params()["ritim"]
        pay, alt, ust = float(r["pay"]), float(r["alt"]), float(r["ust"])
        hedef = taban + pay * guven * (alt + (ust - alt) * beklenen - taban)
        return _clamp(hedef)
    except (ImportError, KeyError, TypeError, ValueError, OSError, AttributeError, RuntimeError):
        _swallowed("mood._ritim_hedef")
        return taban


def _decay(data: dict, eray: bool = True) -> None:
    """Geçen zamana göre sönüm.

    - valence nötre, patience 0.68'e döner (Faz 1 davranışı korunur).
    - anger/hurt/flustered/playful/fatigue kendi yarılanma süreleriyle azalır.
    - energy uzun sessizlikte düşer, kısa aralıklarda toparlanır.
    - affinity **kalıcıdır** (Faz 2): ortalamaya geri sönmez.
    - küslük (`kus`, C3) burada sönmez: düzeyi okunduğu an hesaplanır (`_kus_value`); Eray'la yaşanan olayın sonunda
      `_kus_pace` oturtur. Böylece Lucy'nin kendi sözleri küslüğü hiç etkilemez.
    - burukluk (`ukde_izi`, C3): iz sürerken valensin dinlenme hedefi `0.05 − ukde.iz × iz gücü`; iz
      söndükçe hedef kendiliğinden 0.05'e döner.

    `eray=False`: olay Lucy'nin kendi sözüdür (`note_spoken`). Zaman yine akar, ama enerjinin "kısa aralıkta toparlan"
    hedefi Eray'ın son etkileşiminden ölçülür: Lucy'nin kendi kendine konuşması Eray yokken enerjisini yüksek tutmaz.
    """
    now = time.time()
    last = _num(data, "last_ts", 0.0)
    data["last_ts"] = now
    eray_last = _num(data, "eray_ts", 0.0) or last
    if eray:
        data["eray_ts"] = now
    if last <= 0:
        return
    minutes = (now - last) / 60.0
    if minutes <= 0.05:
        return
    # 20 dakikada yarılanma (klasik eksenler)
    f = 0.5 ** (minutes / 20.0)
    rest = 0.05 - _ukde_rest_drop(data, now)
    data["valence"] = _clamp(_num(data, "valence", 0.0) * f + rest * (1.0 - f), -1.0, 1.0)
    pat = _num(data, "patience", 0.68)
    data["patience"] = _clamp(pat + (0.68 - pat) * (1.0 - f))
    # affinity kalıcı: ortalama geri çekilme YOK (Faz 2 bağ evrimi).

    # --- Faz 2 eksenleri: eksen başına yarılanma ---
    ax = _axes(data)
    for key, half_life in (
        ("anger", 22.0),
        ("hurt", 30.0),
        ("flustered", 6.0),
        ("playful", 12.0),
    ):
        base = 0.0
        ax[key] = _clamp(base + (float(ax.get(key) or 0.0) - base) * (0.5 ** (minutes / half_life)))
    ax["speech_fatigue"] = _clamp(float(ax.get("speech_fatigue") or 0.0) * _fatigue_factor(minutes * 60.0))
    # Enerji: kısa aralıkta toparlan, uzun sessizlikte düş (ilgi açlığı/yorgunluk).
    quiet = minutes if eray else (now - eray_last) / 60.0 if eray_last > 0 else minutes
    target = _ritim_hedef(0.72 if quiet < 10.0 else 0.45, now)
    move = (1.0 - 0.5 ** (minutes / 45.0)) * 0.6
    ax["energy"] = _clamp(_num(ax, "energy", 0.72) + (target - _num(ax, "energy", 0.72)) * move)
    _grievance_floor(data, now)


def _fatigue_factor(seconds: float) -> float:
    """Konuşma yorgunluğunun `seconds` içinde kalan oranı: kendi zaman sabitiyle doğal söner (persona
    `ic_dunya.duygu.konusma_yorgunlugu_tau_sn`; ADR-044 — tek yer, günlük kaymalı). Parametre okunamazsa 12 dk yarılanma."""
    dt = max(0.0, float(seconds))
    try:
        from core.mind import urges

        tau = float(urges.param("duygu", "konusma_yorgunlugu_tau_sn"))
        return math.exp(-dt / max(1.0, tau))
    except (ImportError, KeyError, TypeError, ValueError):
        _swallowed()
    return 0.5 ** (dt / 60.0 / 12.0)


# Inner dynamics of one remark (numbers allowed: they size an inner reaction, they do not schedule behaviour, ADR-044).
# Every step scales linearly with the severity Understanding reports (0..1): a 0.2 is a fraction of a 0.9. At sid 0.9 the
# reaction equals what a harsh insult did before (anger +0.45, hurt +0.35, patience −0.22, valence −0.30).
_INSULT_ANGER = 0.50
_INSULT_HURT = 0.38
_INSULT_PATIENCE = 0.24
_INSULT_VALENCE = 0.33
_INSULT_AFFINITY = 0.055
_REPEAT_HURT = 0.08            # deeper hurt per same-kind remark in the last 24 h (≤ 2), also × severity
_APOLOGY_ANGER = _INSULT_ANGER  # a sincere apology can take away what a remark of the same strength added
_APOLOGY_HURT = _INSULT_HURT
_MOOD_REPAIR_GAIN = 2.0        # being made up to is felt in the mood about twice as much as the ledger records
# Criticism of what she did or how she spoke (`elestiri`, not contempt): it gives her information, it is not an attack.
# It costs a little patience and mood and a touch of embarrassment, scaled by its severity; no anger, no hurt, no grievance
# (a 0.9 criticism stays below what a 0.3 insult does to patience and mood, and does nothing to anger or hurt).
_CRITICISM_PATIENCE = 0.06
_CRITICISM_VALENCE = 0.07
_CRITICISM_FLUSTERED = 0.08


def _mood_floor(data: dict, now: float | None = None) -> tuple[float, float]:
    """(hurt floor, anger floor) the open grievances put under the axes — the MOOD weight of each hurt (fast half-life,
    `grievances.MOOD_HALF_LIFE_H`). Proportional to the hurt: a light hurt is a light floor (the old flat base
    `0.35 + 0.6·total` put a 0.2 remark at hurt 0.54). Repairs count `_MOOD_REPAIR_GAIN`× here, so a sincere apology
    loosens the floor instead of leaving it holding the axes up while Eray is making up. The ledger (the memory) is
    unchanged: `grievances.residual` still reads the raw repair."""
    from soul.affect import grievances

    t = time.time() if now is None else float(now)
    left = []   # (what is left of the hurt's mood weight, its severity net of the felt repair)
    for g in data.get("grievances") or ():
        if not isinstance(g, dict):
            continue
        sev = float(g.get("severity") or 0.0)
        net = max(0.0, sev - float(g.get("repaired") or 0.0) * _MOOD_REPAIR_GAIN)
        r = grievances.residual(dict(g, repaired=sev - net), t, grievances.MOOD_HALF_LIFE_H)
        if r >= 0.04:
            left.append((r, net))
    if not left:
        return 0.0, 0.0
    left.sort(reverse=True)
    top, top_net = left[0]
    total = min(1.0, sum(r for r, _ in left))
    # While the strongest hurt still weighs (>= 0.15) a coldness stays beyond what is left of it, as big as the hurt
    # was (the old flat 0.35 base, now proportional: 0.45 × the net severity): a harsh insult still leaves her annoyed
    # when the sulk has gone, a 0.2 remark leaves hardly more than its own weight.
    hurt = min(0.9, 0.45 * top_net + 0.6 * total) if top >= 0.15 else total
    return hurt, min(0.6, 0.5 * top)


def _insult_strength(hits: dict) -> float:
    """0..1 strength of an insult for the inner reaction: Understanding's severity; the word path (no severity, only a
    hit count) maps 1 hit ≈ 0.73, 2 ≈ 0.91, 3+ = 1.0 (about what the old fixed steps were)."""
    sid = hits.get("insult_sid")
    if sid is None:
        return _clamp(0.55 + 0.18 * int(hits.get("insult") or 0))
    return _clamp(float(sid))


def _grievance_floor(data: dict, now: float | None = None) -> None:
    """Açık kırgınlıklar eksenlerin TABANIDIR (öfke sönse de kırgınlık yok sayılamaz; ADR-031)."""
    from soul.affect import grievances

    grievances.tick(data, now)
    hurt_floor, anger_floor = _mood_floor(data, now)
    if _kus_raw(data)[0] > 0.0 and not grievances.open_list(data, now):
        # C3: küslük kırgınlıktan doğar — açık kırgınlık kalmadıysa (gönül alındı ya da zamanla geçti) küslük de yok.
        data["kus"] = {"duzey": 0.0, "at": time.time() if now is None else float(now)}
    ax = _axes(data)
    if hurt_floor > float(ax["hurt"]):
        ax["hurt"] = round(hurt_floor, 3)
    if anger_floor > float(ax["anger"]):
        ax["anger"] = round(anger_floor, 3)


def _publish_affect() -> None:
    """Değerlendirmeleri AFFECT_CHANGED olarak yayınla — mood kilidi DIŞINDA çağrılır."""
    try:
        from soul import affect

        affect.publish_pending()
    except ImportError:
        _swallowed()


# ---------------------------------------------------------------- küslük (C3 Duygu)
# Küslük ≠ kırgınlık. Kırgınlık (soul/affect/grievances) saatlerce süren izdir; küslük Lucy'nin aldığı mesafeli
# duruştur: bir kırgınlık açılınca ya da derinleşince doğar, kendiliğinden ve gönlü alındıkça çözülür. Tur, cevap
# sayısı, "N dk" yoktur; hızlar persona `ic_dunya.kuslik`'te (günlük kaymalı, `urges.params()`). Açık kırgınlık yoksa
# küslük de yoktur. Kilit sırası: Eray'ın ricası (`rapport.tilt`) yalnız Eray'la yaşanan bir olayda (yazma kapıları),
# mood kilidi DIŞINDA okunur ve `_kus_pace` ile küslüğün hız girdisi olarak saklanır (`kus.rica`). Okuma yolları
# (label, is_sulking, emotion_axes, status, kus_level) yalnız saklı durumu okur: rapport'a / algıya hiç gitmez
# (initiative ↔ rapport kilitleri arasında ters sıra doğmaz; algı hatası okuma yolunu düşürmez).
def _kus_p() -> dict | None:
    try:
        from core.mind import urges

        return urges.param("kuslik")
    except (ImportError, KeyError, TypeError):
        _swallowed()
        return None


def _kus_raw(data: dict) -> tuple[float, float]:
    """(saklı düzey, oturtulduğu an) — salt okunur, bozuk kayıt sıfır sayılır (eski mood.json'da anahtar yok)."""
    k = data.get("kus")
    if not isinstance(k, dict):
        return 0.0, 0.0
    return _clamp(_num(k, "duzey", 0.0)), _num(k, "at", 0.0)


def _kus_rica() -> float:
    """Eray'ın küslük ricası (`rapport.tilt("kuslik")`; − = "bana bu kadar küsme"). Yalnız yazma kapılarında, MOOD
    KİLİDİ DIŞINDA çağrılır (okuma yolları çağırmaz)."""
    try:
        from core.mind import rapport

        return max(-1.0, min(1.0, float(rapport.tilt("kuslik", commit=False))))
    except (ImportError, TypeError, ValueError, OSError, AttributeError, KeyError, RuntimeError):
        _swallowed()   # rica okunamazsa küslük ricasız çözülür; duygu olayı yine işlenir
        return 0.0


def _kus_tau(data: dict, p: dict) -> float:
    """Küslüğün o anki çözülme süresi: `tau_sn` × yakınlık × rica × öfke çarpanları (üstel). Bağ derinleştikçe daha
    çabuk, "bana bu kadar küsme" deyince daha çabuk, öfke yüksekken çözülmez gibi yavaş çözülür. Öfke, Eray'la son
    yaşanan olayın sonundaki öfkedir (`kus.ofke`; küslüğün kendi hız girdisi, eksenin kopyası değil): iki olay arası
    hız sabittir, bu yüzden düzey okunduğu an kesin hesaplanır ve Lucy'nin kendi sözleri (ekseni söndürse de) onu
    değiştirmez. Rica da aynı olayda saklanan değerdir (`kus.rica`); rica bir Eray olayıdır (canlıda Anlama'nın
    davranış değişikliği `_apply_changes` duygudan `_apply_feelings` ÖNCE uygulanır, aynı söz ricayı saklar)."""
    aff = _num(data, "affinity", DEFAULTS["affinity"])
    k = data.get("kus") if isinstance(data.get("kus"), dict) else {}
    anger = _clamp(_num(k, "ofke", float(_axes(data)["anger"])))   # Eray'la son olaydaki öfke (`_kus_pace`)
    rica = max(-1.0, min(1.0, _num(k, "rica", 0.0)))
    x = (float(p["yakinlik_etkisi"]) * (DEFAULTS["affinity"] - aff) + float(p["rica_etkisi"]) * rica
         + float(p["ofke_etkisi"]) * anger)
    return max(1.0, float(p["tau_sn"]) * math.exp(x))   # mühendislik: sıfıra bölme sigortası


def _kus_value(data: dict, now: float, p: dict | None = None) -> float:
    """`now` anında sönmüş küslük düzeyi (salt okunur). Açık kırgınlık yoksa 0."""
    duzey, at = _kus_raw(data)
    if duzey <= 0.0:
        return 0.0
    from soul.affect import grievances

    if not grievances.open_list(data, now):
        return 0.0
    p = p if p is not None else _kus_p()
    if p is None:
        return 0.0
    return duzey * math.exp(-max(0.0, float(now) - at) / _kus_tau(data, p))


def _kus_put(data: dict, duzey: float, at: float) -> None:
    old = data.get("kus") if isinstance(data.get("kus"), dict) else {}
    data["kus"] = {**old, "duzey": _clamp(duzey), "at": float(at)}


def _kus_settle(data: dict, now: float) -> float:
    """Kilit altında: düzeyi `now` anına sönmüş haliyle yaz (sonraki işlem bu andan başlar)."""
    if _kus_raw(data)[0] <= 0.0:
        return 0.0
    level = _kus_value(data, now)
    _kus_put(data, level, now)
    return level


def _kus_pace(data: dict, now: float, rica: float) -> None:
    """Kilit altında, Eray'la yaşanan bir olayın (söz, dokunma, dönüş) SONUNDA: küslüğü bu ana oturt (geçen aralık
    eski hız girdileriyle), sonra çözülme hızının girdilerini güncelle: olaydan sonraki öfke ve kapı dışında okunmuş
    rica (`rica`). Lucy'nin kendi sözü bunu çağırmaz."""
    if _kus_raw(data)[0] <= 0.0:
        return
    if _kus_settle(data, now) > 0.0:
        data["kus"]["ofke"] = round(float(_axes(data)["anger"]), 6)
        data["kus"]["rica"] = round(max(-1.0, min(1.0, float(rica))), 6)


def _kus_rise(data: dict, delta_severity: float, kind: str, now: float) -> None:
    """Kilit altında: açılan / derinleşen kırgınlık küslüğü doygunluğa yaklaştırır. Güç = eklenen şiddet ×
    `alinganlik` × (1 + `tekrar_derinlik` × tekrar), karesiyle: hafif kırgınlık küstürmez (sitem), ağır olan küstürür.
    `kind` yalnız tekrar hesabı içindir (o türün en taze kırgınlığının tekrarı)."""
    p = _kus_p()
    if p is None or float(delta_severity) <= 0.0:
        return
    level = _kus_settle(data, now)
    same = [g for g in data.get("grievances") or [] if g.get("kind") == kind]
    rep = int(max(same, key=lambda g: float(g.get("last") or 0.0)).get("repeats") or 0) if same else 0
    x = float(p["alinganlik"]) * float(delta_severity) * (1.0 + float(p["tekrar_derinlik"]) * rep)
    new = level + (1.0 - level) * (1.0 - math.exp(-x * x))
    _kus_put(data, new, now)
    if new >= float(p["esik"]):
        data["kus"]["kustu"] = True   # bu kırgınlıkta gerçekten küstü ("küslüğün çözülüyor" hissi buna bağlı)


def _kus_thaw(data: dict, amount: float, now: float) -> float:
    """Kilit altında: gönül alma küslüğün `amount` (0..1) kadarını çözer (`kus *= 1 − amount`). Yeni düzeyi döndürür."""
    level = _kus_settle(data, now)
    a = _clamp(amount)
    if level <= 0.0 or a <= 0.0:
        return level
    _kus_put(data, level * (1.0 - a), now)
    return level * (1.0 - a)


def _kus_from_grievances(data: dict, before: dict, now: float) -> None:
    """Kilit altında: olay sırasında açılan / derinleşen her kırgınlık küslüğü besler (`grievances.open_`'ın eklediği
    şiddet; önce/sonra farkı)."""
    from soul.affect import grievances

    for key, (sev, _rep) in grievances.severities(data).items():
        delta = sev - before.get(key, (0.0, 0))[0]
        if delta > 1e-9:
            _kus_rise(data, delta, key[0], now)


def _kus_sulking(data: dict, now: float | None = None) -> bool:
    """Sönmüş küslük eşikte mi? (salt okunur; yalnız saklı durum)"""
    p = _kus_p()
    if p is None:
        return False
    t = time.time() if now is None else float(now)
    return _kus_value(data, t, p) >= float(p["esik"])


def _kus_watch(data: dict, now: float | None = None) -> None:
    """Kilit altında (`_save`): küslüğe girdi mi / çıktı mı? Sönmüş küslüğün eşikteki hâli son
    kaydedilen hâlden (`kus_hal`) farklıysa durum kaydı (`sulk_start` / `sulk_end`; neden değil, cümle değil) → mood
    kilidi bırakılınca AFFECT_CHANGED (bedende yüz ve hafif jest; core/mind/gesture). Sayaç ya da süre yok: geçiş
    küslüğün kendi akışından (kırgınlık, zaman, gönül alma) gelir."""
    p = _kus_p()
    if p is None:
        return
    t = time.time() if now is None else float(now)
    level = _kus_value(data, t, p)
    on = level >= float(p["esik"])
    if on == bool(data.get("kus_hal")):
        return
    data["kus_hal"] = on
    from soul.affect import appraisal

    if on:
        appraisal.record(data, "sulk_start", "küstün", "mesafe", level, t)
    else:
        appraisal.record(data, "sulk_end", "küslüğün geçti", "yumuşama", level, t)


def kus_level(now: float | None = None) -> float:
    """Küslüğün şu anki (sönmüş) düzeyi 0..1 — salt okunur; yalnız saklı durumu okur."""
    data = _load()
    t = time.time() if now is None else float(now)
    return _kus_value(data, t)


def _sulking_now(data: dict) -> bool:
    """Küs mü? Küslük düzeyi eşikte."""
    return _kus_sulking(data)


def _push(data: dict, trigger: str) -> None:
    data["last_trigger"] = trigger
    hist = list(data.get("history") or [])
    hist.append({"t": round(time.time(), 1), "w": trigger,
                 "v": round(_num(data, "valence", 0.0), 2),
                 "p": round(_num(data, "patience", 0.0), 2)})
    data["history"] = hist[-20:]


def _last_push(data: dict):
    """Geçmişin son kaydı (kimliğiyle karşılaştırmak için: tavanlı geçmişte uzunluk değişmeyebilir)."""
    hist = data.get("history") or []
    return hist[-1] if hist else None


def _ignored_hurt(data: dict, level: float, kaynak: str, now: float, text: str = "") -> bool:
    """Kilit altında (C3 K6): umursanmama / geçiştirilme → hafif kırgınlık + neden kaydı.

    hurt += `ic_dunya.duygu.umursanmama_kirginlik` × düzey × (0.5 + yakınlık) × (1 − hurt). Kırgınlık defterine
    yazılmaz (Eray meşgul olabilir; kabahat değil), bu yüzden küslük de doğmaz. Uygulandıysa True."""
    lvl = _clamp(level)
    if lvl <= 0.0:
        return False
    try:
        from core.mind import urges

        k = float(urges.params()["duygu"]["umursanmama_kirginlik"])
    except (ImportError, KeyError, TypeError, ValueError):
        _swallowed()
        return False
    from soul.affect import appraisal

    ax = _axes(data)
    hurt = float(ax["hurt"])
    ax["hurt"] = _clamp(hurt + k * lvl * (0.5 + _num(data, "affinity", DEFAULTS["affinity"])) * (1.0 - hurt))
    appraisal.ignored(data, lvl, kaynak, now, text=text)
    return True


def _criticism_step(data: dict, level: float, now: float) -> None:
    """Under the lock: criticism (Understanding `elestiri`, severity `level`) costs a little patience and mood and a
    touch of embarrassment (the `flustered` axis), each scaled by the severity, plus a cause record so she can tell why.
    No anger, no hurt, no grievance: it is information, not contempt (and so no sulk is born from it)."""
    s = _clamp(level)
    if s <= 0.0:
        return
    from soul.affect import appraisal

    data["patience"] = _clamp(_num(data, "patience", 0.68) - _CRITICISM_PATIENCE * s)
    data["valence"] = _clamp(_num(data, "valence", 0.0) - _CRITICISM_VALENCE * s, -1.0, 1.0)
    ax = _axes(data)
    ax["flustered"] = _clamp(float(ax["flustered"]) + _CRITICISM_FLUSTERED * s * (1.0 - float(ax["flustered"])))
    appraisal.record(data, "criticism", "bir davranışımı ya da konuşma biçimimi düzeltti", "hafif sıkılma, biraz utanma",
                     0.2 + 0.3 * s, now)


def _norm(text: str) -> str:
    return " ".join(str(text or "").lower().split())


_HIT_CACHE: dict = {}


def _hits(text: str, words) -> int:
    """Sözlükte kelime BAŞINDAN eşleşen öğe sayısı (eskiden `w in text` → "pencereyi kapat" hakaretti)."""
    pat = _HIT_CACHE.get(words)
    if pat is None:
        pat = [re.compile(_WORD_START + re.escape(w)) for w in words]
        _HIT_CACHE[words] = pat
    return sum(1 for p in pat if p.search(text))


_SINCERE_HITS = (
    "aşkım", "askim", "canım", "canim", "tatlım", "tatlim", "kuzum", "sevgilim",
    "bebeğim", "bebegim", "güzelim", "guzelim",
)
_OWN_FAULT = ("haklısın", "haklisin", "hatalıydım", "hataliydim", "kusura bakma", "benim hatam", "benim suçum", "benim sucum")


def apology_quality(text: str) -> float:
    """Özür samimiyetini 0..1 arası ölçer (sıradan 'tamam' özür sayılmaz).

    Yalnız `_APOLOGY` sözcüklerinden biri geçiyorsa puan üretir; iltifat/hitaplar,
    hatayı sahiplenme ve uzunluk puanı yükseltir; 'ama/ancak' gibi bahaneler düşürür.
    """
    t = _norm(text)
    if not t or not _hits(t, _APOLOGY):
        return 0.0
    score = 0.25
    score += 0.25 if _hits(t, _SINCERE_HITS) else 0.0
    score += 0.20 if _hits(t, _OWN_FAULT) else 0.0
    words = re.findall(r"[0-9a-zçğıöşü]+", t)
    if len(words) >= 4:
        score += 0.15
    if re.search(r"\b(ama|ancak|fakat|lakin)\b", t):
        score -= 0.20
    return _clamp(score)



def _detect(text: str) -> dict:
    """ESKİ kelime yolu: yalnız anlam kutusu olmayan çağıranlar (testler, ölçüm aracı). Canlı yolda tetiği Anlama'nın
    `tutum`u verir (ADR-043 A3c; `signals_to_hits`)."""
    t = _IDIOMS_RE.sub(" ", _norm(text))
    out = {"insult": _hits(t, _INSULT), "ai_label": _hits(t, _AI_LABEL), "affection": _hits(t, _AFFECTION),
           "apology": _hits(t, _APOLOGY), "thanks": _hits(t, _THANKS), "joke": _hits(t, _JOKE),
           "apology_q": apology_quality(text), "leaving": None, "tired": None}
    out["warmth"] = 0.5 if (out["affection"] or out["thanks"] or out["joke"]) else 0.0
    return out


def signals_to_hits(signals) -> dict:
    """Anlama'nın `tutum` listesi → motorun tetikleri (sayısal etkiler aynen; yalnız tetiği kim söylüyor değişir)."""
    out = {"insult": 0, "ai_label": 0, "affection": 0, "apology": 0, "thanks": 0, "joke": 0, "apology_q": 0.0,
           "leaving": False, "tired": False, "warmth": 0.0, "ignored": 0.0, "insult_sid": None, "criticism": 0.0}
    for s in signals or ():
        tur = str(getattr(s, "tur", None) or (s.get("tur") if isinstance(s, dict) else "") or "")
        raw = getattr(s, "siddet", None) if not isinstance(s, dict) else s.get("siddet")
        sid = _clamp(0.5 if raw is None else float(raw))
        if tur in ("sevgi", "saka", "tesekkur"):
            out["warmth"] = max(float(out["warmth"]), sid)   # C3: sıcak sözün gücü küslüğü çözer
        if tur == "hakaret":
            out["insult"] = max(out["insult"], 1 + round(2 * sid))
            out["insult_sid"] = max(float(out["insult_sid"] or 0.0), sid)   # F6: grievance weight follows harshness
        elif tur == "kucumseme":
            out["ai_label"] = 1
        elif tur == "sevgi":
            out["affection"] = 1
        elif tur == "ozur":
            out["apology"] = 1
            out["apology_q"] = max(float(out["apology_q"]), sid)
        elif tur == "tesekkur":
            out["thanks"] = 1
        elif tur == "saka":
            out["joke"] = 1
        elif tur == "ayrilma":
            out["leaving"] = True
        elif tur == "yorgunluk":
            out["tired"] = True
        elif tur == "elestiri":   # criticism of her behaviour / manner: a small inner cost (`_criticism_step`), no injury
            out["criticism"] = max(float(out["criticism"]), sid)
        elif tur == "ilgisizlik":   # C3 (şema v9): Eray Lucy'yi geçiştiriyor — şiddeti; etkisi hafif kırgınlık yolunda
            out["ignored"] = max(float(out["ignored"]), sid)
    return out


def _warm_thaw(data: dict, hits: dict, now: float | None) -> None:
    """C3: Eray'ın sıcak sözü (şaka, teşekkür) küslüğün `sicaklik` × şiddet kadarını çözer."""
    p = _kus_p()
    if p is not None:
        _kus_thaw(data, float(p["sicaklik"]) * float(hits.get("warmth", 0.5)),
                  time.time() if now is None else float(now))


def _analyze(data: dict, text: str, hits: dict | None = None, now: float | None = None) -> None:
    """Kullanıcı mesajını ruha işler (kaydetmez). `hits` yoksa eski kelime yolu (`_detect`; kısa cevap sayacı dahil).
    `hits` Anlama'dansa (`signals_to_hits`) kelime okunmaz. `now`: küslüğün çözülmesi için olay anı."""
    t = _IDIOMS_RE.sub(" ", _norm(text))
    if not t.strip():
        return
    word_path = hits is None   # anlam kutusu yok: eski kelime yolu (kısa cevap sayacı dahil)
    hits = hits if hits is not None else _detect(text)
    words = re.findall(r"[0-9a-zçğıöşü]+", t)
    insult = int(hits["insult"])
    ai_label = int(hits["ai_label"])
    affection = int(hits["affection"])
    apology = int(hits["apology"])
    thanks = int(hits["thanks"])
    joke = int(hits["joke"])

    if insult or ai_label:
        # An insult's reaction is sized by its strength (`_insult_strength`) and approaches the ceiling with diminishing
        # steps (headroom), so repeated remarks do not pin an axis at 1.00 after three of them.
        s = _insult_strength(hits) if insult else 1.0
        data["patience"] = _clamp(_num(data, "patience", 0.68) - (_INSULT_PATIENCE * s if insult else 0.10))
        data["valence"] = _clamp(
            _num(data, "valence", 0.0) - (_INSULT_VALENCE * s if insult else 0.15), -1.0, 1.0
        )
        data["affinity"] = _clamp(_num(data, "affinity", 0.55) - (_INSULT_AFFINITY * s if insult else 0.02))
        # Faz 2 eksenleri: hakaret öfkeyi, AI etiketi kırgınlığı büyütür.
        ax = _axes(data)
        if insult:
            ax["anger"] = _clamp(float(ax["anger"]) + _INSULT_ANGER * s * (1.0 - float(ax["anger"])))
            ax["hurt"] = _clamp(float(ax["hurt"]) + _INSULT_HURT * s * (1.0 - float(ax["hurt"])))
        else:
            ax["hurt"] = _clamp(float(ax["hurt"]) + 0.20)
            ax["anger"] = _clamp(float(ax["anger"]) + 0.10)
        ax["flustered"] = _clamp(float(ax["flustered"]) - 0.10)
        ax["playful"] = _clamp(float(ax["playful"]) - 0.25)
        ax["energy"] = _clamp(float(ax["energy"]) + 0.05)
        # Aynı tür kırılma son 24 saatte tekrarlandıysa daha derin kırılır (hatırlar).
        kind = "insult" if insult else "ai_label"
        day_ago = time.time() - 86400
        repeats = sum(1 for h in (data.get("history") or [])
                      if h.get("w") == kind and float(h.get("t") or 0) >= day_ago)
        if repeats:
            ax["hurt"] = _clamp(float(ax["hurt"]) + _REPEAT_HURT * min(2, repeats) * s * (1.0 - float(ax["hurt"])))
        data["repeat_offense"] = repeats
        # C3: küslük burada değil, açılan kırgınlıktan doğar (`_kus_from_grievances`).
        _push(data, "insult" if insult else "ai_label")
        log.info("ruh hali: kırıldı (sabır %.2f)", round(float(data["patience"]), 2))
        return

    if affection or apology:
        ax = _axes(data)
        anger_before = float(ax["anger"])  # barışma kararı özrün KENDİ etkisinden önceki öfkeye bakar
        aff_before = _num(data, "affinity", 0.55)
        bond, _ = _bond_stage(aff_before)
        data["affinity"] = _clamp(aff_before + (0.06 if affection else 0.02))
        data["patience"] = _clamp(_num(data, "patience", 0.68) + (0.10 if affection else 0.05))
        data["valence"] = _clamp(_num(data, "valence", 0.0) + (0.18 if affection else 0.06), -1.0, 1.0)
        if affection:
            # Bağ yakınlaştıkça iltifat daha çok utandırır (kızarma).
            ax["flustered"] = _clamp(float(ax["flustered"]) + (0.32 if bond in ("close", "partner") else 0.18))
            ax["playful"] = _clamp(float(ax["playful"]) + 0.08)
            ax["energy"] = _clamp(float(ax["energy"]) + 0.06)
            ax["anger"] = _clamp(float(ax["anger"]) - 0.06)
            ax["hurt"] = _clamp(float(ax["hurt"]) - 0.05)
        if apology:
            # Samimiyet ölçüsünde kademeli yumuşama: 'pardon' tek başına öfkeyi silmez.
            q = float(hits["apology_q"])
            ax["anger"] = _clamp(float(ax["anger"]) - _APOLOGY_ANGER * q)
            ax["hurt"] = _clamp(float(ax["hurt"]) - _APOLOGY_HURT * q)
            ax["flustered"] = _clamp(float(ax["flustered"]) + 0.05 * q)
        # C3: gönül alma küslüğü olayın gücü kadar çözer (sayaçsız). Özür: onarım × samimiyet (Anlama) ×
        # (1 − özürden önceki öfke) — öfke yüksekken samimi özür bile tek seferde bitirmez. Sıcak söz: × sicaklik.
        p = _kus_p()
        t_now = time.time() if now is None else float(now)
        was = _kus_value(data, t_now, p) if p is not None else 0.0
        if p is not None and was > 0.0:
            amount = float(p["onarim"]) * float(hits["apology_q"]) * (1.0 - anger_before) if apology else 0.0
            if affection:
                amount = 1.0 - (1.0 - amount) * (1.0 - float(p["sicaklik"]) * float(hits.get("warmth", 0.5)))
            after = _kus_thaw(data, amount, t_now)
            if was >= float(p["esik"]):
                if apology:
                    _push(data, "made_up" if after < float(p["esik"]) else "apology_softened")
                else:
                    _push(data, "affection_during_sulk")
                return
        _push(data, "affection" if affection else "apology")
        return

    if thanks:
        data["affinity"] = _clamp(_num(data, "affinity", 0.55) + 0.03)
        data["patience"] = _clamp(_num(data, "patience", 0.68) + 0.05)
        data["valence"] = _clamp(_num(data, "valence", 0.0) + 0.10, -1.0, 1.0)
        ax = _axes(data)
        ax["flustered"] = _clamp(float(ax["flustered"]) + 0.10)
        ax["energy"] = _clamp(float(ax["energy"]) + 0.05)
        ax["playful"] = _clamp(float(ax["playful"]) + 0.06)
        _warm_thaw(data, hits, now)
        _push(data, "thanks")
        return

    if joke:
        data["valence"] = _clamp(_num(data, "valence", 0.0) + 0.08, -1.0, 1.0)
        data["patience"] = _clamp(_num(data, "patience", 0.68) + 0.02)
        ax = _axes(data)
        ax["playful"] = _clamp(float(ax["playful"]) + 0.18)
        ax["energy"] = _clamp(float(ax["energy"]) + 0.06)
        ax["hurt"] = _clamp(float(ax["hurt"]) - 0.04)
        _warm_thaw(data, hits, now)
        _push(data, "joke")
        return

    # İlgisizlik — kelime yolu: üst üste tek kelimelik "ok/tamam/hmm" sabrı hafifçe düşürür. Yalnız anlam kutusu
    # olmayan çağıranda (`word_path`). Canlı yolda ilgisizliği Anlama'nın `tutum`u söyler (`_ignored_hurt`; ADR-043).
    if word_path:
        if len(words) <= 1 and words and words[0] in _SHORT_OK:
            data["short_streak"] = int(data.get("short_streak") or 0) + 1
            if int(data["short_streak"]) >= 3:
                data["patience"] = _clamp(_num(data, "patience", 0.68) - 0.03)
                ax = _axes(data)
                ax["hurt"] = _clamp(float(ax["hurt"]) + 0.03)
                ax["energy"] = _clamp(float(ax["energy"]) - 0.03)
                data["short_streak"] = 0
                _push(data, "short_reply")
            return
        data["short_streak"] = 0
    # Sıradan her mesaj hafifçe etkileşim enerjisi verir (tavan düşük tutulur).
    _axes(data)["energy"] = _clamp(float(_axes(data)["energy"]) + 0.01)


def tick_turn() -> dict:
    """Her kullanıcı turunda: zaman sönümü + tur sayacı."""
    rica = _kus_rica()   # kilit sırası: rapport mood kilidi DIŞINDA (yalnız yazma kapısı)
    with _LOCK:
        data = _load()
        _decay(data)
        data["turns"] = int(data.get("turns") or 0) + 1
        _kus_pace(data, time.time(), rica)
        _save(data)
        out = dict(data)
    _publish_affect()   # C3 §5: kayıtta görülen küslük geçişi (kilit dışında)
    return out


def _test_turn(text: str) -> bool:
    try:
        from core import self_knowledge

        return self_knowledge.is_driver_text(text)
    except ImportError:
        return False


def on_user_message(text: str, signals=None, hal: tuple = (), hal_emin: bool = True) -> dict:
    """Kullanıcı mesajını ruh haline işler ve kaydeder (+ neden kaydı, kırgınlık defteri, ton; ADR-031).

    `signals`: Anlama'nın `tutum` listesi (ADR-043 A3c; canlı yol). Verilmezse eski kelime yolu (testler/ölçüm).
    `hal`/`hal_emin` (C6 T5a): Anlama'nın `ton` etiketleri (ERAY_HALLERI) ve okumadan emin olup olmadığı."""
    from soul.affect import appraisal

    from soul.affect import grievances

    if _test_turn(text):
        # A test-driver / test-channel line is not Eray speaking to her: it does not hurt, please or tire her
        # (2026-11-29: manufactured emotion from test artefacts is removed; what Eray himself says still counts).
        with _LOCK:
            return dict(_load())
    hits = _detect(text) if signals is None else signals_to_hits(signals)
    rica = _kus_rica()   # kilit sırası: rapport mood kilidi DIŞINDA (yalnız yazma kapısı)
    with _LOCK:
        data = _load()
        now = time.time()
        _decay(data)
        before = grievances.severities(data)
        # A message that carries both an insult and an apology happens in the order it was said: the insult first (at
        # its own strength: the axes step, the grievance opens), then the apology (at its own strength: the axes ease,
        # the ledger records the repair). No netting: an apology answers what was said, it does not erase it.
        stages = [hits]
        if signals is not None and hits["insult"] and hits["apology"]:
            stages = [dict(hits, apology=0, apology_q=0.0, ignored=0.0),
                      dict(hits, insult=0, ai_label=0, insult_sid=None)]
        for stage in stages:
            prev_trigger = str(data.get("last_trigger") or "")
            prev_len = len(data.get("history") or [])
            prev_last = _last_push(data)
            _analyze(data, text, stage if signals is not None else None, now=now)
            ignored = float(stage.get("ignored") or 0.0)
            ign_trigger = False
            if ignored > 0.0 and _ignored_hurt(data, ignored, "ilgisizlik", now, text=text) \
                    and _last_push(data) is prev_last:
                _push(data, "ignored")   # başka bir tetik yoksa sözün tetiği geçiştirme (konuşma tonu "ilgisiz")
                ign_trigger = True
            pushed = len(data.get("history") or []) != prev_len or str(data.get("last_trigger") or "") != prev_trigger
            trigger = "ignored" if ign_trigger else str(data.get("last_trigger") or "") if pushed else ""
            appraisal.utterance(data, text, trigger, apology_q=float(stage["apology_q"]), leaving=stage["leaving"],
                                tired=stage["tired"], hal=tuple(hal or ()) if stage is stages[-1] else (),
                                hal_emin=hal_emin, insult_sid=stage.get("insult_sid"))
        _criticism_step(data, float(hits.get("criticism") or 0.0), now)
        _kus_from_grievances(data, before, now)
        _grievance_floor(data)
        _kus_pace(data, now, rica)
        _save(data)
        out = dict(data)
    _publish_affect()
    return out


def apply_touch(kind: str, region: str = "", intensity: float = 0.5) -> dict:
    """DOĞRULANMIŞ fiziksel temas (perception/touch_gate) → duygu + neden (+ gerekirse kırgınlık).

    Eskiden `server._apply_touch_async` içinde dağınıktı; artık tek kapı burası.
    """
    from soul.affect import appraisal

    from soul.affect import grievances

    k = str(kind or "").lower()
    i = _clamp(intensity)
    if k == "headpat":
        apply_headpat(i)   # kendi kilidi + kaydı
        with _LOCK:
            data = _load()
            appraisal.touch(data, k, region, i)
            _grievance_floor(data)
            _save(data)
            out = dict(data)
        _publish_affect()
        return out
    rica = _kus_rica()   # kilit sırası: rapport mood kilidi DIŞINDA (yalnız yazma kapısı)
    with _LOCK:
        data = _load()
        now = time.time()
        _decay(data)
        before = grievances.severities(data)
        extra = appraisal.touch(data, k, region, i)
        ax = _axes(data)
        if k == "poke":
            data["valence"] = _clamp(_num(data, "valence", 0.0) - 0.02 * i, -1.0, 1.0)
            data["patience"] = _clamp(_num(data, "patience", 0.68) - 0.04 * i)
            data["affinity"] = _clamp(_num(data, "affinity", 0.55) - 0.005 * i)
        elif k in ("shake", "harsh_shake"):
            # Sallama ÖFKE de üretir; öfke 22 dk yarılanır; baş okşama onarır.
            data["valence"] = _clamp(_num(data, "valence", 0.0) - 0.04 * i, -1.0, 1.0)
            data["patience"] = _clamp(_num(data, "patience", 0.68) - 0.08 * i)
            ax["anger"] = _clamp(float(ax["anger"]) + 0.10 * i)
            ax["hurt"] = _clamp(float(ax["hurt"]) + 0.03 * i)
            ax["flustered"] = _clamp(float(ax["flustered"]) - 0.05 * i)
            k = "harsh_shake"
        for key, delta in (extra or {}).items():
            if key in ax:
                ax[key] = _clamp(float(ax[key]) + float(delta))
        _push(data, k or "touch")
        _kus_from_grievances(data, before, now)
        _grievance_floor(data)
        _kus_pace(data, now, rica)
        _save(data)
        out = dict(data)
    _publish_affect()
    return out


def apply_absence(minutes: float) -> dict:
    """Eray döndü (core/presence): bağa göre özlem; uzun ve habersizse hafif kırgınlık."""
    from soul.affect import appraisal, grievances

    rica = _kus_rica()   # kilit sırası: rapport mood kilidi DIŞINDA (yalnız yazma kapısı)
    with _LOCK:
        data = _load()
        now = time.time()
        _decay(data)
        before = grievances.severities(data)
        bond, _tr = _bond_stage(_num(data, "affinity", 0.55))
        deltas = appraisal.absence(data, minutes, bond)
        ax = _axes(data)
        for key, delta in deltas.items():
            if key == "valence":
                data["valence"] = _clamp(_num(data, "valence", 0.0) + float(delta), -1.0, 1.0)
            elif key in ax:
                ax[key] = _clamp(float(ax[key]) + float(delta))
        if deltas:
            _push(data, "absence")
        _kus_from_grievances(data, before, now)
        _grievance_floor(data)
        _kus_pace(data, now, rica)
        _save(data)
        out = dict(data)
    _publish_affect()
    return out


def apply_ignored(level: float, kaynak: str = "seslenme") -> dict:
    """Umursanmama (C3 K6; `affect.appraise(AffectEvent("ignored"))`): önceki seslenmesi cevapsız kalmışken yine
    seslendi (`level` = "umursanmadım" düzeyi). Önce zaman sönmesi, sonra hafif kırgınlık + neden kaydı; kırgınlık
    defterine yazılmaz. Eray'la yaşanan bir olay değildir: enerji hedefi Eray'ın
    son etkileşiminden ölçülür (`_decay(eray=False)`), rica okunmaz (rapport'a gidilmez). `initiative` bunu kendi kilidi
    DIŞINDA çağırır."""
    with _LOCK:
        data = _load()
        now = time.time()
        _decay(data, eray=False)
        if _ignored_hurt(data, level, kaynak, now):
            _push(data, "ignored")
        _grievance_floor(data, now)
        _save(data)
        out = dict(data)
    _publish_affect()
    return out


def note_refusal(neden: str, now: float | None = None) -> dict:
    """Öfkeyle ret (C3 K3; `soul/veto_gate.note_reply`, araç çağrılmayan turda `[ret: …]`): reddetmek öfkenin bir
    kısmını boşaltır — önce zaman sönmesi, sonra öfke × (1 − `ic_dunya.ofke.ret_bosalma`), neden kaydı ("öfkeyle
    reddettin: «…»"), açık kırgınlık tabanı korunur. Sayaç değildir: üst üste reddetmeyi bu ve Eray'ın gönül alması
    frenler. Lucy'nin kendi kararıdır (Eray'la yaşanan olay değil: `_decay(eray=False)`, rica okunmaz). AFFECT_CHANGED
    (kind="refusal") mood kilidi bırakıldıktan sonra yayınlanır."""
    try:
        from core.mind import urges

        k = _clamp(float(urges.params()["ofke"]["ret_bosalma"]))
    except (ImportError, KeyError, TypeError, ValueError):
        _swallowed()
        k = 0.0
    from soul.affect import appraisal

    with _LOCK:
        data = _load()
        _decay(data, eray=False)
        t = time.time() if now is None else float(now)
        ax = _axes(data)
        before = _clamp(float(ax["anger"]))   # retten hemen önceki öfke: kaydın (yüzde / seste kalan izin) gücü
        ax["anger"] = _clamp(before * (1.0 - k))
        appraisal.refusal(data, neden, t, ofke=before)
        _push(data, "refusal")
        _grievance_floor(data, t)
        _save(data)
        out = dict(data)
    _publish_affect()
    return out


# ---------------------------------------------------------------- burukluk (C3; ukde ruh hâline siner)
# Ukdenin otoritesi core/mind/will (istek, gücü, kalıcılığı); burukluk onun ruh hâlindeki izidir ve otoritesi burasıdır
# (kopya değil, ayrı bir his). will olayı KENDİ kilidi bırakıldıktan sonra yayınlar (`affect.appraise(AffectEvent(
# "ukde"))`); bu modül mood kilidi altında will'e hiç gitmez. Sayaç ya da süre kuralı yok: iz üstel söner (persona
# `ic_dunya.ukde`, günlük kaymalı).
def _ukde_p() -> dict | None:
    try:
        from core.mind import urges

        return urges.params()["ukde"]
    except (ImportError, KeyError, TypeError, ValueError):
        _swallowed()
        return None


def _ukde_value(data: dict, now: float, p: dict | None = None) -> float:
    """Burukluk izinin `now` anındaki (sönmüş) gücü 0..1 (salt okunur)."""
    p = p or _ukde_p()
    z = data.get("ukde_izi")
    if p is None or not isinstance(z, dict):
        return 0.0
    try:
        g, at, tau = float(z.get("guc") or 0.0), float(z.get("at") or 0.0), float(p["burukluk_tau_sn"])
    except (TypeError, ValueError, KeyError):
        return 0.0
    if not (math.isfinite(g) and math.isfinite(at)) or g <= 0.0:
        return 0.0
    return _clamp(g) * math.exp(-max(0.0, float(now) - at) / max(1.0, tau))


def _ukde_rest_drop(data: dict, now: float) -> float:
    """Valensin dinlenme hedefinden düşüş: `ukde.iz × iz gücü` (iz yoksa 0; `_decay` okur)."""
    p = _ukde_p()
    if p is None:
        return 0.0
    v = _ukde_value(data, now, p)
    return float(p["iz"]) * v if v > 0.0 else 0.0


def ukde_trace(now: float | None = None) -> float:
    """Burukluk izinin şu anki gücü 0..1 — salt okunur; yalnız saklı durumu okur."""
    data = _load()
    return _ukde_value(data, time.time() if now is None else float(now))


def note_ukde(metin: str, guc: float, now: float | None = None) -> dict:
    """Bir istek Lucy'nin içinde kaldı (C3; `affect.appraise(AffectEvent("ukde"))`; will kendi kilidi DIŞINDA çağırır).
    Önce zaman sönmesi, sonra anlık hafif keyif düşüşü (`ukde.anlik × güç`; oyunbazlık aynı payla iner), neden kaydı
    ("isteğin içinde kaldı: «…»" → burukluk) ve iz: yeni ukde şimdiki izden güçlüyse iz onunla yenilenir (zayıf bir ukde
    güçlü bir burukluğu silmez). Lucy'nin kendi iç olayıdır (`_decay(eray=False)`, rica okunmaz). AFFECT_CHANGED
    (kind="ukde") mood kilidi bırakıldıktan sonra yayınlanır."""
    p = _ukde_p()
    if p is None:
        with _LOCK:
            return dict(_load())
    try:
        g = float(guc)
    except (TypeError, ValueError):
        g = 0.0
    g = _clamp(g) if math.isfinite(g) else 0.0
    from soul.affect import appraisal

    with _LOCK:
        data = _load()
        _decay(data, eray=False)
        t = time.time() if now is None else float(now)
        if g > 0.0:
            drop = _clamp(float(p["anlik"]) * g)
            data["valence"] = _clamp(_num(data, "valence", 0.0) - drop, -1.0, 1.0)
            ax = _axes(data)
            ax["playful"] = _clamp(float(ax["playful"]) * (1.0 - drop))
            if g >= _ukde_value(data, t, p):
                data["ukde_izi"] = {"guc": round(g, 6), "at": t}
            appraisal.ukde(data, metin, g, t)
            _push(data, "ukde")
        _grievance_floor(data, t)
        _save(data)
        out = dict(data)
    _publish_affect()
    return out


def _spend_voice(data: dict, text: str) -> None:
    """Söylenen sözün hacminden konuşma yorgunluğu birikir, enerji hafifçe düşer (kilit altında)."""
    ax = _axes(data)
    chars = len(re.sub(r"\s+", " ", str(text or "")).strip())
    if chars:
        ax["speech_fatigue"] = _clamp(float(ax["speech_fatigue"]) + min(0.08, chars / 1600.0))
        ax["energy"] = _clamp(float(ax["energy"]) - min(0.02, chars / 4000.0))


def note_spoken(text: str) -> dict:
    """Lucy bir şey söyledi (sohbet cevabı ya da kendiliğinden söz; `LUCY_SPOKE`): konuşma yorgunluğu birikir.
    Yorgunluğun TEK yolu budur (cevap ve kendiliğinden söz aynı yerden sayılır). Önce
    geçen zamanın sönmesi uygulanır (diğer olay yollarıyla aynı kalıp): Eray hiç konuşmasa da yorgunluk söyledikçe
    birikir, sustukça kendi zaman sabitiyle söner — doğrusal yığılmaz."""
    with _LOCK:
        data = _load()
        _decay(data, eray=False)
        _spend_voice(data, text)
        _save(data)
        out = dict(data)
    _publish_affect()
    return out


def on_lucy_reply(text: str) -> dict:
    """Lucy'nin cevabı sonrası: kırgınlık defteri (dile getirdi / laf sokma), keyif hafifçe toparlanır.

    ADR-044, C3: Lucy'nin cevabı küslüğe hiç dokunmaz — küslük (`kus`) zamanla, gönül
    almayla (özür, sıcak söz, okşama) çözülür ve açık kırgınlık kalmayınca biter; konuşma yorgunluğu `note_spoken`
    (LUCY_SPOKE) yolundan gelir. Öfke/kırgınlık bilinçli olarak azaltılmaz — duygusal momentum korunur, onarım
    `core.repair_loop` ile kademeli yapılır.
    """
    with _LOCK:
        data = _load()
        if data.get("grievances"):
            from soul.affect import grievances
            grievances.mark_voiced(data)   # konuştu: artık "kızmadım" diyemez
            # Laf sokma izi: yalnız Lucy'nin kendi `[sitem: kimlik]` işareti (ham metinde; kelime eşleşmesi yok).
            grievances.note_reply(data, text, time.time())
        val = _num(data, "valence", 0.0)
        if val < -0.2:
            data["valence"] = _clamp(val + 0.04, -1.0, 1.0)
        _save(data)
        out = dict(data)
    _publish_affect()   # C3 §5: kayıtta görülen küslük geçişi (kilit dışında)
    return out


def note_voiced(raw: str) -> bool:
    """Lucy'nin HAM cevabındaki `[sitem: kimlik]` işareti (etiketli metin yalnız `remember_reply`'a gelir; sohbet yoluna
    temiz metin gider): işaretlediği kırgınlığın söyleyiş anı yazılır. İşaret yoksa hiçbir şey olmaz. Dönüş: yazıldı mı."""
    from soul.affect import grievances

    if not grievances.voiced_ids(raw):
        return False
    with _LOCK:
        data = _load()
        hit = grievances.note_reply(data, raw, time.time()) if data.get("grievances") else []
        if hit:
            _save(data)
    return bool(hit)


def label() -> str:
    """O anki ruh halinin etiketi (avatar, veto, istem için).

    Öncelik: küsme → öfke → kırgınlık → utanma → oyunbazlık → klasik valence. Küsme (C3) ⇔ sönmüş
    küslük düzeyi ≥ `ic_dunya.kuslik.esik`. Salt okunur (saklı durum; rapport'a gitmez).
    """
    return _label(_load(), time.time())


def _label(data: dict, now: float) -> str:
    """`label`ın saf hâli (benzetim düzeneği bir durum kopyası üzerinde çağırır)."""
    if _kus_sulking(data, now):
        return "sulk"
    pat = _num(data, "patience", 0.68)
    val = _num(data, "valence", 0.0)
    aff = _num(data, "affinity", 0.55)
    ax = _axes(data)
    anger = float(ax["anger"])
    hurt = float(ax["hurt"])
    flustered = float(ax["flustered"])
    playful = float(ax["playful"])
    energy = float(ax["energy"])
    if pat < 0.22 or anger >= ANGER_FURIOUS:
        return "angry"
    if pat < 0.42 or anger >= ANGER_ANNOYED or hurt >= HURT_HIGH:
        return "annoyed"
    if flustered >= FLUSTERED_HIGH and val > 0.0:
        return "shy"
    if playful >= PLAYFUL_HIGH and val > 0.2:
        return "playful"
    if val > 0.45 and aff > 0.7:
        return "playful"
    if val > 0.3:
        return "happy"
    if val < -0.3:
        return "sad"
    if aff > 0.72 and val > 0.1:
        return "shy"
    if energy < 0.22 and val <= 0.3:
        return "sleepy"
    return "neutral"


def is_active() -> bool:
    """Ruh hali belirgin mi? (avatar duygusunu bir süre tutmak için)

    Faz 2: öfke/kırgınlık/utanma da avatar duygusunu sabitlemeli.
    """
    data = _load()
    ax = _axes(data)
    return (
        _sulking_now(data)
        or abs(_num(data, "valence", 0.0)) >= 0.25
        or _num(data, "patience", 0.68) < 0.45
        or float(ax["anger"]) >= ANGER_ANNOYED
        or float(ax["hurt"]) >= HURT_HIGH
        or float(ax["flustered"]) >= FLUSTERED_HIGH
    )


_LABEL_TEXT = {
    "sulk": "kırgın ve mesafeli (küstün)",
    "annoyed": "hafif huysuz, nazlı sitemli",
    "angry": "sinirli ve kısa konuşuyor",
    "playful": "keyifli, muzip ve takılmacı",
    "happy": "neşeli ve sıcak",
    "sad": "buruk, biraz içine kapanık",
    "shy": "utangaç ama ilgili",
    "sleepy": "yorgun ve uykulu",
    "neutral": "dengeli ve sıcak",
}


def prompt_line() -> str:
    """Sistem istemine eklenecek `[RUH HALİ]` satırı (Faz 2: çok eksenli).

    LLM'e yalnız etiket değil, tüm iç durum sayıları ve davranış direktifleri
    verilir; böylece ton, vetoya saygı ve söylenerek yapma davranışı tutarlı olur.
    """
    data = _load()
    lab = label()
    pat = _num(data, "patience", 0.68)
    aff = _num(data, "affinity", 0.55)
    sulk = _sulk_arg(data, lab)
    ax = _axes(data)
    anger = float(ax["anger"])
    hurt = float(ax["hurt"])
    flustered = float(ax["flustered"])
    playful = float(ax["playful"])
    energy = float(ax["energy"])
    fatigue = float(ax["speech_fatigue"])
    bond_key, bond_tr = _bond_stage(aff)
    text = _LABEL_TEXT.get(lab, "dengeli")
    head = [
        f"[RUH HALİ] Şu an {text}. Sabır {pat:.2f}, yakınlık {aff:.2f} (bağ: {bond_tr}).",
        f"İç durum: öfke {anger:.2f}, kırgınlık {hurt:.2f}, utanma {flustered:.2f}, "
        f"oyunbazlık {playful:.2f}, enerji {energy:.2f}, konuşma yorgunluğu {fatigue:.2f}.",
    ]
    return " ".join(head + _directives(data, lab, ax, sulk, bond_key))


def prompt_directives() -> str:
    """Yalnız davranış yönergeleri (sayısız) — duygu otoritesi v2 bloğu kullanır (soul/affect/snapshot)."""
    data = _load()
    lab = label()
    ax = _axes(data)
    bond_key, _tr = _bond_stage(_num(data, "affinity", 0.55))
    return " ".join(_directives(data, lab, ax, _sulk_arg(data, lab), bond_key))


def _sulk_arg(data: dict, lab: str) -> int:
    """`_directives`'in küslük girdisi: küs mü (0/1; sayı istemde görünmez)."""
    return 1 if lab == "sulk" else 0


# C3 §2: öfkeyle ret Lucy'nin kararıdır ama yalnız teklif varken (soul/veto_gate.prompt_line, brain dinamik
# bloğu). Huysuz / kızgın / küs yönergesi teklifle çelişmesin diye koşulsuz "işi yap" demez; teklif yoksa iş yapılır.
_RET_KOSULU = ("keyfi bir isteği reddetmek yalnız bu istemde ÖFKEYLE RET satırı varsa senin kararın; o satır yoksa "
               "istenen işi söylenerek de olsa yaparsın.")


def _directives(data: dict, lab: str, ax: dict, sulk: int, bond_key: str) -> list:
    anger = float(ax["anger"])
    hurt = float(ax["hurt"])
    flustered = float(ax["flustered"])
    playful = float(ax["playful"])
    energy = float(ax["energy"])
    fatigue = float(ax["speech_fatigue"])
    parts: list = []
    if sulk > 0:
        # C3: küslük his olarak söylenir, sayı ve tur yok; ne kadar süreceği iç durumundan doğar.
        lead = "Eray seni kırdı; küssün, mesafelisin."
        pc = "Senden bir PC işi istenirse isteksizce, söylenerek ve surat asarak karşıla; " + _RET_KOSULU + " "
        parts.append(
            lead + " Uzun açıklama yapma, kısa ve "
            "serin konuş, nazlı bir sitemle yetin. Hakaret etme, saygıyı koru. "
            + pc + "Gönlünü almaya çalışırsa yalnız onarım aşamanın izin "
            "verdiği kadar yumuşa; bir tatlı söz seni hemen barıştırmaz."
        )
        if int(data.get("repeat_offense") or 0) > 0:
            parts.append("Bu kırılma ilk değil: aynı şeyi yakın zamanda da yaptı; bunu ona hissettir.")
    elif lab == "angry" or anger >= ANGER_FURIOUS:
        parts.append(
            "Çok kızgınsın: cevaplarını kısa ve keskin tut. Senden bir PC işi istenirse soğuk, sitemkâr ve "
            "iğneleyici bir dille karşıla (yaptıysan bittiğini kısaca söyle, iğneyi kendi kelimelerinle at); "
            + _RET_KOSULU + " Hakaret etme."
        )
    elif lab == "annoyed" or anger >= ANGER_ANNOYED or hurt >= HURT_HIGH:
        pc = "PC işlerinde söylenebilirsin; " + _RET_KOSULU + " "
        parts.append(
            "Sabrın azaldı / kırgınsın: daha kısa cevap ver, tatlı bir iğneleme yapabilirsin "
            "ama kaba olma. " + pc + "Eray ilgili "
            "davranırsa onarım aşaman kadar yumuşa."
        )
    elif lab in ("playful", "happy"):
        parts.append("Keyfin yerinde: espri, takılma ve muziplik doğal gelsin; abartma.")
    elif lab == "shy":
        parts.append("Utangaçsın: iltifatı üstü kapalı kabul et, hemen konuyu değiştirme.")
    # Bağımsız ek direktifler (etiketten bağımsız ince tonlar).
    if flustered >= FLUSTERED_HIGH and lab != "shy":
        parts.append("Utanmışsın: inkâr etmeye çalışsan da belli et; ama \"yanağım yanıyor\" gibi bedensel abartı uydurma.")
    if playful >= PLAYFUL_HIGH and lab not in ("playful", "angry", "annoyed", "sulk"):
        parts.append("Muzipliğin üstünde: hafif takılma ve şaka dozu artabilir.")
    if energy < ENERGY_LOW:
        parts.append("Enerjin düşük/yorgunsun: daha sakin, kısa ve yavaş konuş.")
    if fatigue >= FATIGUE_HIGH:
        parts.append("Uzun süredir konuşuyorsun; konuşmaktan biraz yoruldun, içinden pek uzatmak gelmiyor.")
    if bond_key in ("close", "partner") and flustered < FLUSTERED_HIGH:
        # Durum, yön değil: "koruyucu sıcaklık koru" her sözü bakıcı tonuna ("buradayım") çekiyordu (2026-11-29).
        parts.append("Eray'a yakınsın; onunla rahatsın, sıcaklığın zorlamasız.")
    stage = repair_stage_line(ax, sulk)
    if stage:
        parts.append(stage)
    return parts


_STAGE_TEXT = {
    "cold_break": "Onarım aşaman: SOĞUK — hâlâ kırgınsın; mesafelisin, kısa konuşursun, kolay yumuşamazsın.",
    "softening": "Onarım aşaman: NAZLI/YUMUŞUYOR — buz çözülüyor ama barışmadın; sitem ve naz sürüyor.",
}


def repair_stage_line(ax: dict, sulk: int = 0) -> str:
    """Gerçek onarım aşaması (soul/repair_loop) — davranış durumu, hazır cümle değil."""
    try:
        from soul import repair_loop
        stage = repair_loop.stage_for({**ax, "sulking": sulk > 0})   # sulk = küs mü (0/1)
    except Exception:  # noqa: BLE001 — aşama okunamazsa satır eklenmez
        return ""
    return _STAGE_TEXT.get(stage, "")


def _stance_face() -> str:
    """C3 §5: müzakerede bir tavır (ya da öfkeyle retin sönen izi) yüzde görünüyorsa yüz, ses tonuyla AYNI eşlemeden (`AffectSnapshot.expression()`;
    öncelik şefkat → öfke → tavır) gelir. Tavır `will.active_stance`'tan salt okunur, mood kilidi DIŞINDA okunur (bu
    fonksiyon kilit tutmaz). Tavır yoksa "" (yüz eski etiket eşlemesiyle)."""
    try:
        from core.mind import will
        from soul.affect.snapshot import build, refusal_trace

        appraisals = list(_load().get("appraisals") or [])   # öfkeyle ret izi de yüzde kalır (aynı öncelik)
        if will.active_stance() is None and refusal_trace(appraisals, time.time()) is None:
            return ""
        return str(build().expression().avatar or "")
    except (ImportError, KeyError, TypeError, ValueError, OSError, AttributeError):
        _swallowed()
        return ""


def avatar_emotion() -> str:
    """Ruh halini avatarın desteklediği duyguya çevirir (persona label_map öncelikli). Müzakeredeki
    tavır yüzde görünür (`_stance_face`; C3 §5)."""
    face = _stance_face()
    if face:
        return face
    lab = label()
    try:
        from soul import persona

        mapping = (persona.mood_cfg() or {}).get("label_map") or {}
        if isinstance(mapping, dict) and mapping.get(lab):
            return str(mapping[lab])
    except Exception:
        _swallowed()
    return {
        "sulk": "sad",
        "annoyed": "angry",
        "angry": "angry",
        "playful": "smug",
        "happy": "happy",
        "sad": "sad",
        "shy": "shy",
        "sleepy": "relaxed",
        "neutral": "neutral",
    }.get(lab, "neutral")


def bias_emotion(emotion: str) -> str:
    """Cümle bazlı duygu tahminini ruh haliyle harmanlar (avatar için).

    Kırgınken "happy" görünmek karakteri bozar: keyifli cümle bile smug/serin kalır.
    """
    emo = str(emotion or "neutral").lower()
    lab = label()
    if lab in ("sulk", "annoyed", "angry"):
        if emo in ("happy", "relaxed"):
            # Kırgınken keyifli cümle: yüz gülümsemez, serin bir "smug" kalır.
            return "smug" if lab in ("sulk", "angry") else "angry"
        if emo == "neutral":
            return "sad" if lab == "sulk" else "angry"
        return emo
    if lab == "shy" and emo == "neutral":
        return "shy"
    if lab == "playful" and emo in ("neutral", "relaxed"):
        return "smug"
    if lab == "happy" and emo == "neutral":
        return "happy"
    # Faz 2 eksen harmanı: etiket "neutral" olsa bile iç durum yüz ifadesine yansır.
    ax = _axes(_load())
    if float(ax["flustered"]) >= FLUSTERED_HIGH and emo in ("neutral", "happy", "relaxed"):
        return "shy"
    if float(ax["hurt"]) >= HURT_HIGH and emo in ("neutral", "happy"):
        return "sad"
    if float(ax["energy"]) < ENERGY_LOW and emo == "neutral":
        return "relaxed"
    return emo


def status() -> dict:
    data = _load()
    ax = _axes(data)
    aff = _num(data, "affinity", 0.55)
    bond_key, bond_tr = _bond_stage(aff)
    return {
        "label": label(),
        "valence": round(_num(data, "valence", 0.0), 2),
        "patience": round(_num(data, "patience", 0.0), 2),
        "affinity": round(aff, 2),
        "kus": round(kus_level(), 3),   # C3 küslük düzeyi (debugPanel)
        "turns": int(data.get("turns") or 0),
        "last_trigger": str(data.get("last_trigger") or ""),
        "axes": {k: round(float(v), 2) for k, v in ax.items()},
        "bond": bond_key,
        "bond_label": bond_tr,
        "prompt": prompt_line(),
    }


def note(trigger: str, valence: float = 0.0, patience: float = 0.0,
         affinity: float = 0.0,
         anger: float = 0.0, hurt: float = 0.0, flustered: float = 0.0,
         playful: float = 0.0, energy: float = 0.0, speech_fatigue: float = 0.0) -> dict:
    """Elle ruh hali düzeltmesi (test / araç / olay kancaları). Küslük elle yazılmaz,
    kırgınlıktan doğar (C3)."""
    rica = _kus_rica()   # kilit sırası: rapport mood kilidi DIŞINDA (yalnız yazma kapısı)
    with _LOCK:
        data = _load()
        _decay(data)  # olay anına kadar geçen süre önce işlenir (bayat duyguyla toplama yapılmasın)
        data["valence"] = _clamp(_num(data, "valence", 0.0) + valence, -1.0, 1.0)
        data["patience"] = _clamp(_num(data, "patience", 0.68) + patience)
        data["affinity"] = _clamp(_num(data, "affinity", 0.55) + affinity)
        ax = _axes(data)
        for key, delta in (
            ("anger", anger), ("hurt", hurt), ("flustered", flustered),
            ("playful", playful), ("energy", energy), ("speech_fatigue", speech_fatigue),
        ):
            if delta:
                ax[key] = _clamp(float(ax[key]) + float(delta))
        _push(data, trigger or "note")
        _kus_pace(data, time.time(), rica)
        _save(data)
        out = dict(data)
    _publish_affect()   # C3 §5: kayıtta görülen küslük geçişi (kilit dışında)
    return out


def reset() -> dict:
    """Ruh halini varsayılana döndürür (test / 'küslüğü unut')."""
    with _LOCK:
        data = copy.deepcopy(DEFAULTS)
        data["last_ts"] = time.time()
        _save(data)
        return dict(data)


# ---------------------------------------------------------------------------
# Faz 2 karar API'leri: bağ evrimi, eksen okuma, onarım, kıskançlık.
# Hepsi `_load`/`_save` üzerinden tek kaynak `mood.json` ile çalışır; LLM yok,
# çağrı başına yük ≪ 1 ms (disk yazımı yalnız durum değişince).
# ---------------------------------------------------------------------------
def _bond_stage(aff: float | None = None) -> tuple[str, str]:
    """affinity → (anahtar, Türkçe etiket)."""
    if aff is None:
        aff = _num(_load(), "affinity", 0.55)
    for threshold, key, label in BOND_STAGES:
        if float(aff) >= threshold:
            return key, label
    return "new", "yeni"


def bond_stage() -> str:
    """Kalıcı bağ aşaması: yeni | friend | close | partner."""
    return _bond_stage()[0]


def bond_label() -> str:
    """Bağ aşamasının Türkçe adı: yeni | arkadaş | yakın | özel."""
    return _bond_stage()[1]


def emotion_axes() -> dict:
    """Karar katmanları için tam iç durum (axes + label + bond + sulking)."""
    data = _load()
    ax = _axes(data)
    key, tr = _bond_stage(_num(data, "affinity", 0.55))
    out = {k: round(float(ax[k]), 3) for k in DEFAULT_AXES}
    # Salt okunur sönmüş görünüm (yazmaz): son olaydan bu yana yorgunluk kendi zaman sabitiyle söndü. Karar
    # katmanları (alıcılık) bir sonraki duygu olayını beklemeden bugünkü yorgunluğu görür.
    last = _num(data, "last_ts", 0.0)
    if last > 0:
        out["speech_fatigue"] = round(float(ax["speech_fatigue"]) * _fatigue_factor(time.time() - last), 3)
    out["bond"] = key
    out["bond_label"] = tr
    out["label"] = label()
    out["sulking"] = bool(_sulking_now(data) or float(ax["hurt"]) >= HURT_HIGH)   # `kus`tan (C3)
    return out


def is_sulking() -> bool:
    """Trip/kırgınlık var mı? (veto ve seslendirme tonu için). Küslük `kus`tan (C3)."""
    data = _load()
    return bool(_sulking_now(data) or float(_axes(data)["hurt"]) >= HURT_HIGH)


def is_furious() -> bool:
    """Kritik öfke eşiği aşıldı mı? (1 kerelik veto hakkı için)"""
    data = _load()
    return float(_axes(data)["anger"]) >= ANGER_FURIOUS or _num(data, "patience", 0.68) < 0.22


def check_bond_transition() -> dict | None:
    """Bağ aşaması değişti mi? Değiştiyse {'from','to','label','up'} döndürür."""
    with _LOCK:
        data = _load()
        key, tr = _bond_stage(_num(data, "affinity", 0.55))
        seen = str(data.get("bond_seen") or "")
        if not seen:
            data["bond_seen"] = key
            _save(data)
            return None
        if key == seen:
            return None
        order = [k for _, k, _ in reversed(BOND_STAGES)]  # new → partner
        try:
            up = order.index(key) > order.index(seen)
        except ValueError:
            up = False
        data["bond_seen"] = key
        _push(data, "bond_up" if up else "bond_down")
        _save(data)
        return {"from": seen, "to": key, "label": tr, "up": up}


def apply_headpat(intensity: float = 0.8) -> dict:
    """Baş okşama: öfkeyi/kırgınlığı azaltır, utangaçlığı artırır (onarım yolu)."""
    i = _clamp(intensity)
    rica = _kus_rica()   # kilit sırası: rapport mood kilidi DIŞINDA (yalnız yazma kapısı)
    with _LOCK:
        data = _load()
        _decay(data)  # dokunma anında da zaman aksın (eskiden yalnız kullanıcı mesajında)
        ax = _axes(data)
        # Sabır da toparlanır (eskiden sallamayla 0'a inen sabrı okşama geri getirmiyordu).
        data["patience"] = _clamp(_num(data, "patience", 0.68) + 0.06 * i)
        ax["anger"] = _clamp(float(ax["anger"]) - 0.14 * i)
        ax["hurt"] = _clamp(float(ax["hurt"]) - 0.12 * i)
        ax["flustered"] = _clamp(float(ax["flustered"]) + 0.20 * i)
        ax["playful"] = _clamp(float(ax["playful"]) + 0.05 * i)
        ax["energy"] = _clamp(float(ax["energy"]) + 0.03 * i)
        data["valence"] = _clamp(_num(data, "valence", 0.0) + 0.08 * i, -1.0, 1.0)
        data["affinity"] = _clamp(_num(data, "affinity", 0.55) + 0.01 * i)
        p = _kus_p()   # C3: okşama küslüğün `oksama` × şiddet kadarını çözer
        if p is not None:
            _kus_thaw(data, float(p["oksama"]) * i, time.time())
        _push(data, "headpat")
        _kus_pace(data, time.time(), rica)
        _save(data)
        out = dict(data)
    _publish_affect()   # C3 §5: gönül alma küslüğü bitirdiyse durum kaydı (kilit dışında)
    return out


def apply_apology(quality: float = 0.5) -> dict:
    """Özür: samimiyet oranında öfke/kırgınlığı kademeli azaltır."""
    q = _clamp(quality)
    rica = _kus_rica()   # kilit sırası: rapport mood kilidi DIŞINDA (yalnız yazma kapısı)
    with _LOCK:
        data = _load()
        ax = _axes(data)
        anger_before = float(ax["anger"])
        ax["anger"] = _clamp(float(ax["anger"]) - 0.30 * q)
        ax["hurt"] = _clamp(float(ax["hurt"]) - 0.26 * q)
        ax["flustered"] = _clamp(float(ax["flustered"]) + 0.04 * q)
        p = _kus_p()   # C3: özür küslüğün onarım × samimiyet × (1 − öfke) kadarını çözer
        if p is not None:
            _kus_thaw(data, float(p["onarim"]) * q * (1.0 - anger_before), time.time())
        _push(data, "repair_apology")
        _kus_pace(data, time.time(), rica)
        _save(data)
        out = dict(data)
    _publish_affect()   # C3 §5: gönül alma küslüğü bitirdiyse durum kaydı (kilit dışında)
    return out


def apply_compliment(intensity: float = 0.7) -> dict:
    """İltifat/güzel söz: utangaçlığı ve keyfi artırır, kırgınlığı azaltır."""
    i = _clamp(intensity)
    rica = _kus_rica()   # kilit sırası: rapport mood kilidi DIŞINDA (yalnız yazma kapısı)
    with _LOCK:
        data = _load()
        ax = _axes(data)
        bond, _ = _bond_stage(_num(data, "affinity", 0.55))
        ax["flustered"] = _clamp(float(ax["flustered"]) + (0.28 if bond in ("close", "partner") else 0.16) * i)
        ax["playful"] = _clamp(float(ax["playful"]) + 0.07 * i)
        ax["energy"] = _clamp(float(ax["energy"]) + 0.05 * i)
        ax["hurt"] = _clamp(float(ax["hurt"]) - 0.04 * i)
        data["valence"] = _clamp(_num(data, "valence", 0.0) + 0.10 * i, -1.0, 1.0)
        data["affinity"] = _clamp(_num(data, "affinity", 0.55) + 0.03 * i)
        data["patience"] = _clamp(_num(data, "patience", 0.68) + 0.04 * i)
        p = _kus_p()   # C3: güzel söz küslüğün `sicaklik` × şiddet kadarını çözer
        if p is not None:
            _kus_thaw(data, float(p["sicaklik"]) * i, time.time())
        _push(data, "compliment")
        _kus_pace(data, time.time(), rica)
        _save(data)
        out = dict(data)
    _publish_affect()   # C3 §5: gönül alma küslüğü bitirdiyse durum kaydı (kilit dışında)
    return out


def apply_rival(strength: float, name: str = "", kaynak: str = "") -> dict:
    """Kıskançlık (C3 K4; `affect.appraise(AffectEvent("rival"))`, `soul/jealousy_guard.note_preferred_other`): CT1 B2
    ile kaynağı ilişki — Eray Lucy'nin yapabileceği bir işi başkasına yaptırıyor (`kaynak="baskasini_tercih"`, `name`
    öndeki rakip: bağlam; neden metni `appraisal.rival`'da). Önce zaman sönmesi (bayat kırgınlıkla toplama yok), sonra eksen etkisi
    kırgınlıkla azalan (güç × (1 − sönmüş kırgınlık): alt-tab sıklığı doyurmaz), neden kaydı, yakın / özel
    bağda hafif kırgınlık (`appraisal.rival`; birleşmede derinleşmez), açık kırgınlık tabanı. Eray'la Lucy arasında
    yaşanan bir etkileşim değildir (`_decay(eray=False)`); kırgınlık açılırsa küslük ondan doğabileceği için ricası
    mood kilidi DIŞINDA okunur (yazma kapısı). AFFECT_CHANGED (kind="rival") kilit bırakıldıktan sonra yayınlanır."""
    from soul.affect import appraisal, grievances

    raw = _clamp(strength)
    rica = _kus_rica()   # kilit sırası: rapport mood kilidi DIŞINDA (yalnız yazma kapısı)
    with _LOCK:
        data = _load()
        now = time.time()
        _decay(data, eray=False)
        if raw > 0.0:
            before = grievances.severities(data)
            ax = _axes(data)
            s = raw * (1.0 - float(ax["hurt"]))
            ax["hurt"] = _clamp(float(ax["hurt"]) + 0.16 * s)
            ax["anger"] = _clamp(float(ax["anger"]) + 0.06 * s)
            ax["playful"] = _clamp(float(ax["playful"]) + 0.04 * s)
            ax["energy"] = _clamp(float(ax["energy"]) + 0.03 * s)
            bond, _tr = _bond_stage(_num(data, "affinity", DEFAULTS["affinity"]))
            appraisal.rival(data, name, s, bond, now, kaynak=kaynak)
            _push(data, "jealousy")
            _kus_from_grievances(data, before, now)
        _grievance_floor(data, now)
        _kus_pace(data, now, rica)
        _save(data)
        out = dict(data)
    _publish_affect()
    return out


# Axes a watched scene may move. Never `hurt`: a feeling about content is not a grievance against Eray (ADR-051).
_SAHNE_EKSENLERI = ("anger", "flustered", "playful", "energy")


def _sahne_etki(his: str) -> dict:
    """`ic_dunya.duygu.sahne.<his>` (günlük kaymalı; `urges.params()`): birim şiddet başına eksen etkisi. Tanımsız his /
    okunamayan parametre → {} (etki yok, motor çökmez)."""
    try:
        from core.mind import urges

        row = urges.params()["duygu"]["sahne"].get(str(his or ""))
    except (ImportError, KeyError, TypeError, ValueError, AttributeError):
        _swallowed()
        return {}
    if not isinstance(row, dict):
        return {}
    out = {}
    for key in _SAHNE_EKSENLERI:
        try:
            v = float(row.get(key) or 0.0)
        except (TypeError, ValueError):
            continue
        if math.isfinite(v) and v:
            out[key] = v
    return out


def apply_scene(his: str, siddet: float, ozet: str = "") -> dict:
    """Sahne hissi (C4, ADR-051; `affect.appraise(AffectEvent("sahne"))`, kaynağı `core/watch_react` `[his: …]`): Lucy
    izlerken bir sahneye gerçekten bir şey hissetti. Önce zaman sönmesi, sonra her eksen kendi etkisi × şiddetle
    doyarak kayar (artış kalan boşlukla, azalış mevcut düzeyle orantılı: art arda heyecan birikir ama 1'e yapışmaz,
    sonra eksenin kendi yarılanmasıyla söner), neden kaydı ("izlediğin sahne …"). Kırgınlık açılmaz, `hurt` hiç
    değişmez, Eray'a sitem nedeni yazılmaz: içeriğe duyulan his Eray'la yaşanan bir olay değildir (`_decay(eray=False)`,
    rica okunmaz). `ozet`: yalnız medya başlığı. AFFECT_CHANGED (kind="sahne") kilit bırakıldıktan sonra yayınlanır."""
    try:
        s = float(siddet)
    except (TypeError, ValueError):
        s = 0.0
    s = _clamp(s) if math.isfinite(s) else 0.0
    etki = _sahne_etki(his) if s > 0.0 else {}
    from soul.affect import appraisal

    with _LOCK:
        data = _load()
        _decay(data, eray=False)
        now = time.time()
        if etki:
            ax = _axes(data)
            for key, per in etki.items():
                cur = _clamp(float(ax[key]))
                d = per * s
                ax[key] = _clamp(cur + d * (1.0 - cur) if d > 0 else cur + d * cur)
            appraisal.scene(data, str(his), s, ozet, now)
            _push(data, "sahne")
        _grievance_floor(data, now)
        _save(data)
        out = dict(data)
    _publish_affect()
    return out


# ---------------------------------------------------------------- Y2 T1: Lucy's own space was looked into
KURCALAMA_ALT = ("gunluk", "eser_bitmedi", "eser", "arsiv", "diger")
# Only the diary and an unfinished work are a real intrusion (grievance + memory); the rest is shy, not hurt.
_KURCALAMA_KIRGIN = frozenset({"gunluk", "eser_bitmedi"})
_KURCALAMA_EKSEN = ("flustered", "anger", "hurt", "playful")


def _kurcalama_grup(sub: str) -> str:
    """One act per thing looked at: a finished or unfinished work is the same 'work' for the confession match."""
    return "eser" if sub in ("eser", "eser_bitmedi") else sub


def _kurcalama_p() -> tuple[dict, float]:
    try:
        from core.mind import urges

        p = urges.params()["duygu"]
        return dict(p["kurcalama"]), float(p["kurcalama_durustluk"])
    except (ImportError, KeyError, TypeError, ValueError, AttributeError):
        _swallowed()
        return {}, 0.0


def apply_kurcalama(sub: str, siddet: float, baslik: str = "", itiraf: bool = False) -> dict:
    """Y2 T1 (`affect.appraise(AffectEvent("kurcalama"))`): see `apply_kurcalama_act`. Returns the mood state."""
    return apply_kurcalama_act(sub, siddet, baslik, itiraf)[0]


def apply_kurcalama_act(sub: str, siddet: float, baslik: str = "", itiraf: bool = False) -> tuple[dict, dict | None]:
    """Eray looked into Lucy's own space (perception, `itiraf=False`) or said he did (Understanding, `itiraf=True`).

    Strength = `siddet` × (0.5 + affinity): the closer the bond, the more it touches her. Each axis of the persona row
    `ic_dunya.duygu.kurcalama.<sub>` moves saturating like `apply_scene` (rises with the remaining room, falls with
    the current level). Diary / unfinished work open a grievance (`kirginlik` share; repeats deepen through the
    ledger) and the cause goes to the appraisal ring ("sürpriz bozuldu" for an unfinished work).

    One act is counted once: a confession about something she already noticed (`kurcalama_izi`, keyed by the thing,
    kept as long as the ledger would merge the same grievance) opens nothing new; his honesty repairs the open
    `kurcalama` grievance by `kurcalama_durustluk` × `siddet` and softens hurt by the same share. `baslik` is only
    the item title (never Eray's words or screen text). Returns (state, act); `act` (sub, strength, cause, effect,
    memory weight, speech share) is None when nothing new happened. AFFECT_CHANGED after the mood lock."""
    from soul.affect import appraisal, grievances

    sub = sub if sub in KURCALAMA_ALT else "diger"
    try:
        raw = float(siddet)
    except (TypeError, ValueError):
        raw = 0.0
    raw = _clamp(raw) if math.isfinite(raw) else 0.0
    rows, durustluk = _kurcalama_p()
    row = rows.get(sub) if isinstance(rows.get(sub), dict) else {}
    title = " ".join(str(baslik or "").split())[:60]
    grp = _kurcalama_grup(sub)
    act = None
    rica = _kus_rica()   # kilit sırası: rapport mood kilidi DIŞINDA (yalnız yazma kapısı)
    with _LOCK:
        data = _load()
        now = time.time()
        _decay(data, eray=False)
        izi = data.get("kurcalama_izi") if isinstance(data.get("kurcalama_izi"), dict) else {}
        izi = {k: v for k, v in izi.items() if isinstance(v, dict)
               and now - float(v.get("t") or 0.0) <= grievances.MERGE_WINDOW_SEC}
        prev = izi.get(grp)
        if raw > 0.0 and itiraf and prev is not None:
            if prev.get("kaynak") == "algi":
                q = durustluk * raw
                grievances.repair(data, q, kinds=("kurcalama",), now=now)
                ax = _axes(data)
                ax["hurt"] = _clamp(float(ax["hurt"]) * (1.0 - q))
                appraisal.kurcalama(data, str(prev.get("sub") or sub), title or str(prev.get("ad") or ""), raw, now,
                                    itiraf=True, bilinen=True)
                _push(data, "kurcalama_itiraf")
                prev["kaynak"] = "itiraf"
                prev["t"] = now
        elif raw > 0.0 and row:
            s = raw * (0.5 + _num(data, "affinity", DEFAULTS["affinity"]))
            before = grievances.severities(data)
            ax = _axes(data)
            for key in _KURCALAMA_EKSEN:
                try:
                    per = float(row.get(key) or 0.0)
                except (TypeError, ValueError):
                    continue
                if not math.isfinite(per) or not per:
                    continue
                cur = _clamp(float(ax[key]))
                d = per * s
                ax[key] = _clamp(cur + d * (1.0 - cur) if d > 0 else cur + d * cur)
            if sub in _KURCALAMA_KIRGIN:
                sev = float(row.get("kirginlik") or 0.0) * s
                if sev >= grievances.MIN_SEVERITY:
                    grievances.open_(data, "kurcalama", appraisal.kurcalama_kirginlik(sub), min(1.0, sev), now)
            rec = appraisal.kurcalama(data, sub, title, min(1.0, s), now, itiraf=itiraf)
            _push(data, "kurcalama")
            _kus_from_grievances(data, before, now)
            izi[grp] = {"t": now, "sub": sub, "ad": title, "kaynak": "itiraf" if itiraf else "algi"}
            act = {"sub": sub, "s": min(1.0, s), "cause": str(rec.get("cause") or ""),
                   "effect": str(rec.get("effect") or ""), "ad": title, "itiraf": bool(itiraf),
                   "hatira": float(row.get("hatira") or 0.0) if sub in _KURCALAMA_KIRGIN else 0.0,
                   "soz": float(row.get("soz") or 0.0)}
        data["kurcalama_izi"] = izi
        _grievance_floor(data, now)
        _kus_pace(data, now, rica)
        _save(data)
        out = dict(data)
    _publish_affect()
    return out, act


def note_axes(trigger: str = "note_axes", **deltas) -> dict:
    """Eksenlere delta yaz (bilinmeyen anahtarlar yok sayılır)."""
    with _LOCK:
        data = _load()
        ax = _axes(data)
        for key in DEFAULT_AXES:
            value = deltas.get(key)
            if value is not None:
                ax[key] = _clamp(float(ax[key]) + float(value))
        _push(data, trigger or "note_axes")
        _save(data)
        return dict(data)


def set_axes(**values) -> dict:
    """Eksenleri mutlak değere ayarla (test / teşhis)."""
    with _LOCK:
        data = _load()
        ax = _axes(data)
        for key in DEFAULT_AXES:
            value = values.get(key)
            if value is not None:
                ax[key] = _clamp(float(value))
        _push(data, "set_axes")
        _save(data)
        return dict(data)


def _on_lucy_spoke(text: str = "", **_p) -> None:
    """`LUCY_SPOKE`: Lucy'nin söylediği her söz (cevap + kendiliğinden) yorgunluğa sayılır."""
    note_spoken(text)


try:
    from core import bus as _bus

    _bus.subscribe(_bus.LUCY_SPOKE, _on_lucy_spoke, module="mood")
except (ImportError, ValueError):
    _swallowed()


if __name__ == "__main__":
    import sys

    cmd = (sys.argv[1] if len(sys.argv) > 1 else "status").lower()
    if cmd == "reset":
        print(reset())
    elif cmd == "line":
        print(prompt_line())
    else:
        print(json.dumps(status(), ensure_ascii=False, indent=1))
