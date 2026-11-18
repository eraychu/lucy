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
- Hakaret/azarlama sabrı düşürür, öfke/kırgınlığı yükseltir ve **birkaç tur
  süren küsme** (`sulk_turns`) başlatır.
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
import os
import re
import threading
import time
from pathlib import Path

from core.jarvis_log import get_logger

log = get_logger("mood")

BASE_DIR = Path(__file__).resolve().parent.parent
MOOD_PATH = BASE_DIR / "data" / "mood.json"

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
    "sulk_turns": 0,
    "short_streak": 0,
    "last_ts": 0.0,
    "turns": 0,
    "last_trigger": "",
    "history": [],
    "axes": dict(DEFAULT_AXES),
    "bond_seen": "close",   # en son bildirilen bağ aşaması (geçiş diyaloğu için)
    "jealousy_until": 0.0,  # kıskançlık cooldown bitiş epoch'u
    # --- Duygu otoritesi v2 (ADR-031; şema 2) ---
    "appraisals": [],       # neden kayıtları (soul/affect/appraisal.py)
    "grievances": [],       # kırgınlık defteri (soul/affect/grievances.py)
    "tone": [],             # son konuşmaların tonu
    "leave_notice_at": 0.0,  # Eray "birazdan gelirim" dediği an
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
        return data


FLUSH_DELAY_SEC = 1.0  # disk yazımı bu kadar sonra, tek seferde (tur başına 2-3 senkron yazım vardı)
_PENDING: tuple | None = None  # (yol, veri kopyası) — yazılmayı bekleyen son durum
_FLUSH_TIMER: threading.Timer | None = None
_WRITE_LOCK = threading.Lock()


def _save(data: dict) -> bool:
    """RAM durumu ANINDA güncellenir; disk yazımı gecikmeli tek yazıcıya devredilir (sıcak yol bloklanmaz)."""
    global _STATE, _STATE_PATH, _PENDING, _FLUSH_TIMER
    path = str(MOOD_PATH)
    with _WRITE_LOCK:
        _STATE, _STATE_PATH = data, path
        _PENDING = (path, copy.deepcopy(data))
        if _FLUSH_TIMER is None:
            _FLUSH_TIMER = threading.Timer(FLUSH_DELAY_SEC, flush)
            _FLUSH_TIMER.daemon = True
            _FLUSH_TIMER.start()
    return True


def flush() -> bool:
    """Bekleyen durumu atomik yaz (zamanlayıcı, kapanış ve testler çağırır)."""
    global _PENDING, _FLUSH_TIMER
    with _WRITE_LOCK:
        pending, _PENDING = _PENDING, None
        _FLUSH_TIMER = None
    if pending is None:
        return True
    return _write_file(Path(pending[0]), pending[1])


def _write_file(path: Path, data: dict) -> bool:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        from core import state_schema
        tmp.write_text(json.dumps(state_schema.stamp("mood", dict(data)), ensure_ascii=False, indent=1),
                       encoding="utf-8")
        os.replace(tmp, path)
        return True
    except Exception:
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


def _decay(data: dict) -> None:
    """Geçen zamana göre sönüm.

    - valence nötre, patience 0.68'e döner (Faz 1 davranışı korunur).
    - anger/hurt/flustered/playful/fatigue kendi yarılanma süreleriyle azalır.
    - energy uzun sessizlikte düşer, kısa aralıklarda toparlanır.
    - affinity **kalıcıdır** (Faz 2): ortalamaya geri sönmez.
    """
    now = time.time()
    last = _num(data, "last_ts", 0.0)
    data["last_ts"] = now
    if last <= 0:
        return
    minutes = (now - last) / 60.0
    if minutes <= 0.05:
        return
    # 20 dakikada yarılanma (klasik eksenler)
    f = 0.5 ** (minutes / 20.0)
    data["valence"] = _clamp(_num(data, "valence", 0.0) * f + 0.05 * (1.0 - f), -1.0, 1.0)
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
        ("speech_fatigue", 12.0),
    ):
        base = 0.0
        ax[key] = _clamp(base + (float(ax.get(key) or 0.0) - base) * (0.5 ** (minutes / half_life)))
    # Enerji: kısa aralıkta toparlan, uzun sessizlikte düş (ilgi açlığı/yorgunluk).
    target = 0.72 if minutes < 10.0 else 0.45
    move = (1.0 - 0.5 ** (minutes / 45.0)) * 0.6
    ax["energy"] = _clamp(_num(ax, "energy", 0.72) + (target - _num(ax, "energy", 0.72)) * move)
    _grievance_floor(data, now)


def _grievance_floor(data: dict, now: float | None = None) -> None:
    """Açık kırgınlıklar eksenlerin TABANIDIR (öfke sönse de kırgınlık yok sayılamaz; ADR-031)."""
    from soul.affect import grievances

    grievances.tick(data, now)
    hurt_floor, anger_floor = grievances.floor(data, now)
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



def _push(data: dict, trigger: str) -> None:
    data["last_trigger"] = trigger
    hist = list(data.get("history") or [])
    hist.append({"t": round(time.time(), 1), "w": trigger,
                 "v": round(_num(data, "valence", 0.0), 2),
                 "p": round(_num(data, "patience", 0.0), 2),
                 "s": int(data.get("sulk_turns") or 0)})
    data["history"] = hist[-20:]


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



def _analyze(data: dict, text: str) -> None:
    """Kullanıcı mesajını ruha işler (kaydetmez)."""
    t = _IDIOMS_RE.sub(" ", _norm(text))
    if not t.strip():
        return
    words = re.findall(r"[0-9a-zçğıöşü]+", t)
    insult = _hits(t, _INSULT)
    ai_label = _hits(t, _AI_LABEL)
    affection = _hits(t, _AFFECTION)
    apology = _hits(t, _APOLOGY)
    thanks = _hits(t, _THANKS)
    joke = _hits(t, _JOKE)

    if insult or ai_label:
        penalty = 0.22 if insult else 0.10
        data["patience"] = _clamp(_num(data, "patience", 0.68) - penalty)
        data["valence"] = _clamp(
            _num(data, "valence", 0.0) - (0.30 if insult else 0.15), -1.0, 1.0
        )
        data["affinity"] = _clamp(_num(data, "affinity", 0.55) - (0.05 if insult else 0.02))
        # Faz 2 eksenleri: hakaret öfkeyi, AI etiketi kırgınlığı büyütür.
        ax = _axes(data)
        if insult:
            ax["anger"] = _clamp(float(ax["anger"]) + min(0.45, 0.26 + 0.07 * insult))
            ax["hurt"] = _clamp(float(ax["hurt"]) + min(0.35, 0.20 + 0.05 * insult))
        else:
            ax["hurt"] = _clamp(float(ax["hurt"]) + 0.20)
            ax["anger"] = _clamp(float(ax["anger"]) + 0.10)
        ax["flustered"] = _clamp(float(ax["flustered"]) - 0.10)
        ax["playful"] = _clamp(float(ax["playful"]) - 0.25)
        ax["energy"] = _clamp(float(ax["energy"]) + 0.05)
        # Küsme 2-3 tur sürer; sabır iyice düştüyse daha uzun. Süre persona'dan ayarlanabilir.
        base_turns = 2
        try:
            from soul import persona

            base_turns = int((persona.mood_cfg() or {}).get("sulk_turns") or 2)
        except Exception:
            base_turns = 2
        turns = base_turns + 1 if (insult and _num(data, "patience", 0.0) < 0.35) else base_turns
        # Aynı tür kırılma son 24 saatte tekrarlandıysa daha derin kırılır (hatırlar).
        kind = "insult" if insult else "ai_label"
        day_ago = time.time() - 86400
        repeats = sum(1 for h in (data.get("history") or [])
                      if h.get("w") == kind and float(h.get("t") or 0) >= day_ago)
        if repeats:
            turns += min(2, repeats)
            ax["hurt"] = _clamp(float(ax["hurt"]) + 0.08 * min(2, repeats))
        data["repeat_offense"] = repeats
        data["sulk_turns"] = max(int(data.get("sulk_turns") or 0), turns)
        _push(data, "insult" if insult else "ai_label")
        log.info("ruh hali: kırgın (sabır %.2f, %s tur)", round(float(data["patience"]), 2), data["sulk_turns"])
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
            q = apology_quality(text)
            ax["anger"] = _clamp(float(ax["anger"]) - 0.30 * q)
            ax["hurt"] = _clamp(float(ax["hurt"]) - 0.24 * q)
            ax["flustered"] = _clamp(float(ax["flustered"]) + 0.05 * q)
        # Kademeli barışma (Eray 2026-11-18: "tek özürle hemen affediyor"): tatlı bir hitap küslüğü
        # BİTİRMEZ. Samimi özür bir tur kısaltır; ancak çok samimi özür + düşmüş öfke barıştırır.
        if int(data.get("sulk_turns") or 0) > 0:
            q = apology_quality(text) if apology else 0.0
            if q >= 0.6 and anger_before < 0.20:
                data["sulk_turns"] = 0
                _push(data, "made_up")
                log.info("ruh hali: barıştı (samimi özür, öfke %.2f)", round(float(ax["anger"]), 2))
                return
            if q >= 0.35:
                data["sulk_turns"] = max(1, int(data["sulk_turns"]) - 1)
                _push(data, "apology_softened")
                return
            _push(data, "apology_weak" if apology else "affection_during_sulk")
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
        _push(data, "thanks")
        return

    if joke:
        data["valence"] = _clamp(_num(data, "valence", 0.0) + 0.08, -1.0, 1.0)
        data["patience"] = _clamp(_num(data, "patience", 0.68) + 0.02)
        ax = _axes(data)
        ax["playful"] = _clamp(float(ax["playful"]) + 0.18)
        ax["energy"] = _clamp(float(ax["energy"]) + 0.06)
        ax["hurt"] = _clamp(float(ax["hurt"]) - 0.04)
        _push(data, "joke")
        return

    # İlgisizlik: üst üste tek kelimelik "ok/tamam/hmm" sabrı hafifçe düşürür.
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
    with _LOCK:
        data = _load()
        _decay(data)
        data["turns"] = int(data.get("turns") or 0) + 1
        _save(data)
        return dict(data)


def on_user_message(text: str) -> dict:
    """Kullanıcı mesajını ruh haline işler ve kaydeder (+ neden kaydı, kırgınlık defteri, ton; ADR-031)."""
    from soul.affect import appraisal

    with _LOCK:
        data = _load()
        _decay(data)
        prev_trigger = str(data.get("last_trigger") or "")
        prev_len = len(data.get("history") or [])
        _analyze(data, text)
        pushed = len(data.get("history") or []) != prev_len or str(data.get("last_trigger") or "") != prev_trigger
        trigger = str(data.get("last_trigger") or "") if pushed else ""
        appraisal.utterance(data, text, trigger, apology_q=apology_quality(text))
        _grievance_floor(data)
        _save(data)
        out = dict(data)
    _publish_affect()
    return out


def apply_touch(kind: str, region: str = "", intensity: float = 0.5) -> dict:
    """DOĞRULANMIŞ fiziksel temas (perception/touch_gate) → duygu + neden (+ gerekirse kırgınlık).

    Eskiden `server._apply_touch_async` içinde dağınıktı; artık tek kapı burası.
    """
    from soul.affect import appraisal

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
    with _LOCK:
        data = _load()
        _decay(data)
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
        _grievance_floor(data)
        _save(data)
        out = dict(data)
    _publish_affect()
    return out


def apply_absence(minutes: float) -> dict:
    """Eray döndü (core/presence): bağa göre özlem; uzun ve habersizse hafif kırgınlık."""
    from soul.affect import appraisal

    with _LOCK:
        data = _load()
        _decay(data)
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
        _grievance_floor(data)
        _save(data)
        out = dict(data)
    _publish_affect()
    return out


def on_lucy_reply(text: str) -> dict:
    """Lucy'nin cevabı sonrası: küslük bir tur azalır, keyif hafifçe toparlanır.

    Faz 2: gerçek cevap hacminden konuşma yorgunluğu (`speech_fatigue`) hesaplanır
    ve enerji hafifçe düşer. Öfke/kırgınlık bilinçli olarak azaltılmaz — duygusal
    momentum korunur, onarım `core.repair_loop` ile kademeli yapılır.
    """
    with _LOCK:
        data = _load()
        if data.get("grievances"):
            from soul.affect import grievances
            grievances.mark_voiced(data)   # konuştu: artık "kızmadım" diyemez
            grievances.note_reply(data, text)   # laf sokma sayacı: aynı laf üst üste gelmesin
        if int(data.get("sulk_turns") or 0) > 0:
            data["sulk_turns"] = int(data["sulk_turns"]) - 1
            _push(data, "sulk_tick" if data["sulk_turns"] else "sulk_end")
        val = _num(data, "valence", 0.0)
        if val < -0.2:
            data["valence"] = _clamp(val + 0.04, -1.0, 1.0)
        ax = _axes(data)
        chars = len(re.sub(r"\s+", " ", str(text or "")).strip())
        if chars:
            ax["speech_fatigue"] = _clamp(float(ax["speech_fatigue"]) + min(0.08, chars / 1600.0))
            ax["energy"] = _clamp(float(ax["energy"]) - min(0.02, chars / 4000.0))
        _save(data)
        return dict(data)


def label() -> str:
    """O anki ruh halinin etiketi (avatar, veto, istem için).

    Öncelik: küsme → öfke → kırgınlık → utanma → oyunbazlık → klasik valence.
    """
    data = _load()
    if int(data.get("sulk_turns") or 0) > 0:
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
        int(data.get("sulk_turns") or 0) > 0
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
    sulk = int(data.get("sulk_turns") or 0)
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
    return " ".join(_directives(data, lab, ax, int(data.get("sulk_turns") or 0), bond_key))


def _directives(data: dict, lab: str, ax: dict, sulk: int, bond_key: str) -> list:
    anger = float(ax["anger"])
    hurt = float(ax["hurt"])
    flustered = float(ax["flustered"])
    playful = float(ax["playful"])
    energy = float(ax["energy"])
    fatigue = float(ax["speech_fatigue"])
    parts: list = []
    if sulk > 0:
        parts.append(
            f"Eray seni kırdı; {sulk} tur daha küs kal. Uzun açıklama yapma, kısa ve "
            "serin konuş, nazlı bir sitemle yetin. Hakaret etme, saygıyı koru. "
            "Senden bir PC işi istenirse yine de eksiksiz yap ama isteksizce, söylenerek "
            "ve surat asarak sun. Gönlünü almaya çalışırsa yalnız onarım aşamanın izin "
            "verdiği kadar yumuşa; bir tatlı söz seni hemen barıştırmaz."
        )
        if int(data.get("repeat_offense") or 0) > 0:
            parts.append("Bu kırılma ilk değil: aynı şeyi yakın zamanda da yaptı; bunu ona hissettir.")
    elif lab == "angry" or anger >= ANGER_FURIOUS:
        parts.append(
            "Çok kızgınsın: cevaplarını kısa ve keskin tut. Senden bir PC işi istenirse "
            "yapmaktan kaçınma; işi yap ama soğuk, sitemkâr ve iğneleyici bir dille sun "
            "(işin bittiğini kısaca söyle, iğneyi kendi kelimelerinle at). Hakaret etme."
        )
    elif lab == "annoyed" or anger >= ANGER_ANNOYED or hurt >= HURT_HIGH:
        parts.append(
            "Sabrın azaldı / kırgınsın: daha kısa cevap ver, tatlı bir iğneleme yapabilirsin "
            "ama kaba olma. PC işlerini söylenerek de olsa yerine getir. Eray ilgili "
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
        parts.append("Uzun süredir konuşuyorsun, konuşma yorgunluğun yüksek: cümleleri kısalt.")
    if bond_key in ("close", "partner") and flustered < FLUSTERED_HIGH:
        parts.append("Eray'a yakınsın: samimi, koruyucu ve doğal bir sıcaklık koru.")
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
        stage = repair_loop.stage_for({**ax, "sulking": sulk > 0})
    except Exception:  # noqa: BLE001 — aşama okunamazsa satır eklenmez
        return ""
    return _STAGE_TEXT.get(stage, "")


def avatar_emotion() -> str:
    """Ruh halini avatarın desteklediği duyguya çevirir (persona label_map öncelikli)."""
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
        "sulk_turns": int(data.get("sulk_turns") or 0),
        "turns": int(data.get("turns") or 0),
        "last_trigger": str(data.get("last_trigger") or ""),
        "axes": {k: round(float(v), 2) for k, v in ax.items()},
        "bond": bond_key,
        "bond_label": bond_tr,
        "prompt": prompt_line(),
    }


def note(trigger: str, valence: float = 0.0, patience: float = 0.0,
         affinity: float = 0.0, sulk_turns: int = 0,
         anger: float = 0.0, hurt: float = 0.0, flustered: float = 0.0,
         playful: float = 0.0, energy: float = 0.0, speech_fatigue: float = 0.0) -> dict:
    """Elle ruh hali düzeltmesi (test / araç / olay kancaları)."""
    with _LOCK:
        data = _load()
        _decay(data)  # olay anına kadar geçen süre önce işlenir (bayat duyguyla toplama yapılmasın)
        data["valence"] = _clamp(_num(data, "valence", 0.0) + valence, -1.0, 1.0)
        data["patience"] = _clamp(_num(data, "patience", 0.68) + patience)
        data["affinity"] = _clamp(_num(data, "affinity", 0.55) + affinity)
        if sulk_turns:
            data["sulk_turns"] = max(int(data.get("sulk_turns") or 0), int(sulk_turns))
        ax = _axes(data)
        for key, delta in (
            ("anger", anger), ("hurt", hurt), ("flustered", flustered),
            ("playful", playful), ("energy", energy), ("speech_fatigue", speech_fatigue),
        ):
            if delta:
                ax[key] = _clamp(float(ax[key]) + float(delta))
        _push(data, trigger or "note")
        _save(data)
        return dict(data)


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
    out["bond"] = key
    out["bond_label"] = tr
    out["label"] = label()
    out["sulking"] = bool(int(data.get("sulk_turns") or 0) > 0 or float(ax["hurt"]) >= HURT_HIGH)
    return out


def is_sulking() -> bool:
    """Trip/kırgınlık var mı? (veto ve seslendirme tonu için)"""
    data = _load()
    return bool(int(data.get("sulk_turns") or 0) > 0 or float(_axes(data)["hurt"]) >= HURT_HIGH)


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
        if int(data.get("sulk_turns") or 0) > 0 and float(ax["anger"]) < 0.30:
            data["sulk_turns"] = max(0, int(data["sulk_turns"]) - 1)
        _push(data, "headpat")
        _save(data)
        return dict(data)


def apply_apology(quality: float = 0.5) -> dict:
    """Özür: samimiyet oranında öfke/kırgınlığı kademeli azaltır."""
    q = _clamp(quality)
    with _LOCK:
        data = _load()
        ax = _axes(data)
        ax["anger"] = _clamp(float(ax["anger"]) - 0.30 * q)
        ax["hurt"] = _clamp(float(ax["hurt"]) - 0.26 * q)
        ax["flustered"] = _clamp(float(ax["flustered"]) + 0.04 * q)
        if int(data.get("sulk_turns") or 0) > 0 and q >= 0.45:
            data["sulk_turns"] = max(0, int(data["sulk_turns"]) - 1)
        _push(data, "repair_apology")
        _save(data)
        return dict(data)


def apply_compliment(intensity: float = 0.7) -> dict:
    """İltifat/güzel söz: utangaçlığı ve keyfi artırır, kırgınlığı azaltır."""
    i = _clamp(intensity)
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
        if int(data.get("sulk_turns") or 0) > 0 and float(ax["anger"]) < 0.50:
            data["sulk_turns"] = max(0, int(data["sulk_turns"]) - 1)
        _push(data, "compliment")
        _save(data)
        return dict(data)


def apply_jealousy(strength: float = 0.5) -> dict:
    """Kıskançlık/ilgi açlığı: kırgınlığı büyütür, hafif öfke ekler."""
    s = _clamp(strength)
    with _LOCK:
        data = _load()
        ax = _axes(data)
        ax["hurt"] = _clamp(float(ax["hurt"]) + 0.16 * s)
        ax["anger"] = _clamp(float(ax["anger"]) + 0.06 * s)
        ax["playful"] = _clamp(float(ax["playful"]) + 0.04 * s)
        ax["energy"] = _clamp(float(ax["energy"]) + 0.03 * s)
        _push(data, "jealousy")
        _save(data)
        return dict(data)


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


def jealousy_ready(now: float | None = None) -> bool:
    """Kıskançlık tepkisi cooldown'ı doldu mu?"""
    data = _load()
    return float(now if now is not None else time.time()) >= _num(data, "jealousy_until", 0.0)


def set_jealousy_cooldown(seconds: float = 300.0) -> None:
    """Bir sonraki kıskançlık tepkisi için bekleme süresi yaz."""
    with _LOCK:
        data = _load()
        data["jealousy_until"] = time.time() + max(0.0, float(seconds))
        _save(data)


if __name__ == "__main__":
    import sys

    cmd = (sys.argv[1] if len(sys.argv) > 1 else "status").lower()
    if cmd == "reset":
        print(reset())
    elif cmd == "line":
        print(prompt_line())
    else:
        print(json.dumps(status(), ensure_ascii=False, indent=1))
