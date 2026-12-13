"""Değerlendirme (appraisal) — olay → duygu etkisi + NEDEN (ADR-031).

Önceden duygu yalnız sayılardı; model "neden kızgınım" bilgisini göremiyor, sebep uyduruyordu
("yanağım yanıyor", "pokenin anlamı ne"). Burada her doğrulanmış olay Türkçe bir neden kaydı bırakır,
gerekirse kırgınlık defterine yazar. Sayısal eksen değişimleri `soul/mood.py` çekirdeğinde kalır; bu modül
o çekirdeğin veri sözlüğü üzerinde, onun kilidi altında çalışan saf yardımcılardır (tek depo, kopya yok).

Kod cümle yazmaz (ADR-010): buradaki metinler Lucy'nin söyleyeceği cümleler değil, modelin okuyacağı
durum/neden kayıtlarıdır. Deterministik, 0 token. Arayüz ileride ucuz modelle ton değerlendirmesine açıktır.
"""
from __future__ import annotations

import re
import threading
import time

from soul.affect import grievances as G

MAX_APPRAISALS = 40
MAX_TONE = 6

DATIVE = {"head": "başıma", "ear": "kulağıma", "cheek": "yanağıma", "face": "yüzüme", "chest": "göğsüme",
          "shoulder": "omzuma", "waist": "belime", "legs": "bacaklarıma", "body": "bana"}
ACCUSATIVE = {"head": "başımı", "ear": "kulağımı", "cheek": "yanağımı", "face": "yüzümü", "chest": "göğsümü",
              "shoulder": "omzumu", "waist": "belimi", "legs": "bacaklarımı", "body": "beni"}

LEAVING_RE = re.compile(
    r"(?<![a-zçğıöşü])(gidiyorum|geliyorum|birazdan|d[öo]nece[ğg]im|d[öo]nerim|[çc][ıi]k[ıi]yorum|"
    r"yeme[ğg]e|yemek yiy|uyuyorum|uyumaya|kalk[ıi]yorum|bekle beni|hemen gel|du[şs]a|tuvalet|"
    r"az sonra|biraz sonra|afk)", re.IGNORECASE)
TIRED_RE = re.compile(r"(?<![a-zçğıöşü])(yoruldum|yorgunum|bitkinim|uykum|[üu]zg[üu]n[üu]m|moralim|"
                      r"canım s[ıi]k|kafam [çc]ok dolu|ba[şs][ıi]m a[ğg]r|hastay[ıi]m|k[öo]t[üu]y[üu]m)",
                      re.IGNORECASE)

_PENDING_LOCK = threading.Lock()
_PENDING: list[dict] = []


def _now(now: float | None) -> float:
    return time.time() if now is None else float(now)


def _ring(data: dict, key: str, cap: int) -> list:
    v = data.get(key)
    if not isinstance(v, list):
        v = []
        data[key] = v
    del v[:-cap]
    return v


def record(data: dict, kind: str, cause: str, effect: str, weight: float = 0.5, now: float | None = None) -> dict:
    """Neden kaydı: "neden böyle hissediyorum"un kanıtı (son 40)."""
    rec = {"t": round(_now(now), 1), "kind": kind, "cause": str(cause)[:120], "effect": effect,
           "w": round(float(weight), 2)}
    ring = _ring(data, "appraisals", MAX_APPRAISALS)
    ring.append(rec)
    del ring[:-MAX_APPRAISALS]
    with _PENDING_LOCK:
        _PENDING.append(rec)
        del _PENDING[:-20]
    return rec


def drain() -> list[dict]:
    """Yayınlanmayı bekleyen değerlendirmeler (mood kilidi dışında AFFECT_CHANGED için)."""
    with _PENDING_LOCK:
        out = list(_PENDING)
        _PENDING.clear()
    return out


def recent(data: dict, kind: str, within_sec: float, now: float | None = None) -> int:
    t = _now(now)
    return sum(1 for a in (data.get("appraisals") or [])
               if a.get("kind") == kind and t - float(a.get("t") or 0.0) <= within_sec)


# C6 T5a: a tone entry counts as Eray's current state this long (engineering; snapshot + her life loop read it).
TON_TAZE_SN = 600


def _tone(data: dict, label: str, now: float, hal: tuple = (), emin: bool = True) -> None:
    """One ring entry per utterance (C6 T5a): the trigger label merged with Understanding's state labels (`hal`,
    `core.understanding.schema.ton_etiketleri`). `tone` is the comma-joined label string (her life loop reads it as
    text); `emin` False = Understanding was unsure of the reading."""
    labels: list[str] = []
    for x in (label, *hal):
        if x and x not in labels:
            labels.append(str(x))
    if len(labels) > 1 and "notr" in labels:
        labels.remove("notr")
    ring = _ring(data, "tone", MAX_TONE)
    ring.append({"t": round(now, 1), "tone": ", ".join(labels or ["notr"]), "emin": bool(emin)})
    del ring[:-MAX_TONE]


def labels_of(entry) -> tuple:
    """Labels of one tone-ring entry (format: split of the joined string)."""
    raw = entry.get("tone") if isinstance(entry, dict) else ""
    return tuple(x for x in (" ".join(p.split()) for p in str(raw or "").split(",")) if x)


# ------------------------------------------------------------------ kullanıcı sözü
def utterance(data: dict, text: str, trigger: str, apology_q: float = 0.0, now: float | None = None,
              leaving: bool | None = None, tired: bool | None = None, hal: tuple = (), hal_emin: bool = True,
              insult_sid: float | None = None) -> None:
    """`mood._analyze` sonrası: neden kaydı, kırgınlık defteri, konuşma tonu.

    `leaving`/`tired`: Anlama'nın tutumundan (A3c, canlı yol). None → eski kelime kalıbı (anlam kutusu olmayan
    çağıranlar). `hal`/`hal_emin` (C6 T5a): Anlama `ton` etiketleri; tetiğin etiketiyle TEK ton kaydında birleşir.
    `insult_sid` (F6): Understanding's hakaret harshness (0-1); None = word path (fixed weight)."""
    t = _now(now)
    label = _utterance(data, text=text, trigger=trigger, apology_q=apology_q, t=t, leaving=leaving, tired=tired,
                       insult_sid=insult_sid)
    _tone(data, label, t, tuple(hal or ()), hal_emin)


def insult_severity(sid: float | None) -> float:
    """F6: weight of the insult grievance = the harshness Understanding reported (a 0.2 is a light grievance, a harsh
    word ~0.85 a deep one; it was `0.15 + 0.8·sid`, a flat base that made a 0.2 remark a 0.31 grievance). None (word
    path, no perceived harshness) = fixed 0.55."""
    if sid is None:
        return 0.55
    return round(max(0.0, min(1.0, float(sid))), 3)


def _utterance(data: dict, text: str, trigger: str, apology_q: float, t: float, leaving: bool | None,
               tired: bool | None, insult_sid: float | None = None) -> str:
    """Cause records and grievances of one utterance; returns the trigger's tone label (ERAY_HALLERI key)."""
    raw = " ".join(str(text or "").split())
    quote = raw[:40] + ("…" if len(raw) > 40 else "")
    if LEAVING_RE.search(raw) if leaving is None else leaving:
        data["leave_notice_at"] = t
    if trigger == "insult":
        G.open_(data, "insult", f"bana \"{quote}\" dedi", insult_severity(insult_sid), t)
        record(data, "insult", f"Eray bana \"{quote}\" dedi", "öfke ve kırgınlık", 0.8, t)
        return "gergin"
    elif trigger == "ai_label":
        G.open_(data, "ai_label", "beni robot / program diye küçümsedi", 0.35, t)
        record(data, "ai_label", f"beni küçümsedi (\"{quote}\")", "kırgınlık", 0.6, t)
        return "gergin"
    elif trigger in ("apology", "apology_softened", "apology_weak", "made_up") or (
            apology_q > 0 and trigger in ("affection", "affection_during_sulk")):
        # "özür dilerim canım" hem sevgi hem özürdür: özür olarak onarır (samimiyeti hitap yükseltir).
        changed = G.repair(data, apology_q, now=t)
        what = (f"{changed[0]['cause']} — {G.repair_state_tr(changed[0])}" if changed
                else "ortada açık bir kırgınlık yoktu")
        record(data, "apology", f"özür diledi ({what})", "yumuşama", 0.4 + 0.4 * apology_q, t)
        return "sevecen"
    elif trigger in ("affection", "affection_during_sulk"):
        changed = G.repair(data, 0.25, now=t)
        record(data, "affection", "bana tatlı / sevgi dolu bir söz söyledi"
               + (" (naz: kırgınlık biraz yumuşadı)" if changed else ""), "utanma ve keyif", 0.5, t)
        return "sevecen"
    elif trigger == "thanks":
        record(data, "thanks", "teşekkür etti", "keyif", 0.3, t)
        return "sevecen"
    elif trigger == "joke":
        record(data, "joke", "şakalaştı / güldü", "oyunbazlık", 0.3, t)
        return "sakaci"
    elif trigger == "short_reply":
        record(data, "short_reply", "üst üste kısa, ilgisiz cevaplar verdi", "hafif kırgınlık", 0.3, t)
        return "ilgisiz"
    elif trigger == "ignored":   # C3: Anlama `ilgisizlik`; neden kaydı `ignored` yolunda yazıldı
        return "ilgisiz"
    elif TIRED_RE.search(raw) if tired is None else tired:
        record(data, "user_tired", "yorgun / keyifsiz olduğunu söyledi", "şefkat", 0.4, t)
        return "yorgun"
    else:
        return "notr"


# ------------------------------------------------------------------ umursanmama / ilgisizlik (C3 K6)
def ignored(data: dict, level: float, kaynak: str, now: float | None = None, text: str = "") -> dict:
    """Umursanmama → neden kaydı (hafif kırgınlık; sayısal etki `mood._ignored_hurt`'te). Kırgınlık defterine
    YAZILMAZ: Eray meşgul olabilir, bu bir kabahat değil.

    `kaynak`: "seslenme" (önceki seslenmesi cevapsız kalmışken yine seslendi) | "ilgisizlik" (Anlama: Eray onu
    geçiştirdi; `text` alıntı için)."""
    t = _now(now)
    if kaynak == "ilgisizlik":
        raw = " ".join(str(text or "").split())
        quote = raw[:40] + ("…" if len(raw) > 40 else "")
        cause = "beni geçiştirdi" + (f" (\"{quote}\")" if quote else "")
    else:
        cause = "seslendim, cevap vermedi (yine)"
    # mühendislik (kayıt ağırlığı): neden listesindeki önem sırası; duygu ekseni değildir, davranış sayısı taşımaz.
    return record(data, "ignored", cause, "hafif kırgınlık", 0.2 + 0.3 * max(0.0, min(1.0, float(level))), t)


# ------------------------------------------------------------------ öfkeyle ret (C3 K3)
def refusal(data: dict, neden: str, now: float | None = None, ofke: float = 0.5) -> dict:
    """Lucy öfkeyle bir isteği reddetti (kendi kararı; soul/veto_gate) → neden kaydı. Sayısal etki (öfkenin bir
    kısmının boşalması) `mood.note_refusal`'da. `neden`: Lucy'nin kendi etiketindeki kısa neden. `ofke`: retten hemen
    ÖNCEKİ (boşalmamış) öfke; kaydın gücü odur (yeni sayı yok: retin yüzde / seste kalan izi gerçek öfkeyle orantılı)."""
    t = _now(now)
    raw = " ".join(str(neden or "").split())
    quote = raw[:60] + ("…" if len(raw) > 60 else "")
    cause = "öfkeyle reddettin" + (f": «{quote}»" if quote else "")
    try:
        a = float(ofke)
    except (TypeError, ValueError):
        a = 0.0
    w = max(0.0, min(1.0, a)) if a == a else 0.0   # a == a: NaN sigortası (mühendislik)
    return record(data, "refusal", cause, "öfke biraz boşaldı", w, t)


# ------------------------------------------------------------------ ukde → burukluk (C3)
def ukde(data: dict, metin: str, guc: float, now: float | None = None) -> dict:
    """Bir istek Lucy'nin içinde kaldı (ukde; otoritesi core/mind/will) → neden kaydı. Sayısal etki (anlık keyif düşüşü,
    burukluk izi) `mood.note_ukde`'de. `metin`: içinde kalan isteğin kendisi."""
    t = _now(now)
    raw = " ".join(str(metin or "").split())
    quote = raw[:80] + ("…" if len(raw) > 80 else "")
    cause = "isteğin içinde kaldı" + (f": «{quote}»" if quote else "")
    # mühendislik (kayıt ağırlığı): neden listesindeki önem sırası; duygu ekseni değildir, davranış sayısı taşımaz.
    return record(data, "ukde", cause, "burukluk", 0.2 + 0.4 * max(0.0, min(1.0, float(guc))), t)


# ------------------------------------------------------------------ kıskançlık (C3 K4)
def _rival_kirginlik() -> float:
    """`ic_dunya.kiskanclik.kirginlik` (günlük kaymalı; `urges.params()`). Okunamazsa 0: kırgınlık açılmaz, neden
    kaydı yine yazılır."""
    try:
        from core.mind import urges

        return max(0.0, min(1.0, float(urges.params()["kiskanclik"]["kirginlik"])))
    except (ImportError, KeyError, TypeError, ValueError):
        return 0.0


def rival(data: dict, name: str, strength: float, bond: str, now: float | None = None, kaynak: str = "") -> dict:
    """Kıskançlık → neden kaydı. `kaynak="baskasini_tercih"` (CT1 B2, bayrak açık yolun tek kaynağı): Eray Lucy'nin
    yapabileceği bir işi başkasına yaptırıyor (Anlama tutumu); `name` bu kaynakta metne girmez. Boş kaynak:
    eski "ekranda başka bir yapay zekâ" metni (geriye uyum; pencere artık beslemez). Yalnız yakın / özel bağda hafif bir
    kırgınlık: `kiskanclik.kirginlik × güç`, birleşmede derinleşmez (`deepen=False`), gönül almayla onarılır. Sayısal
    eksen etkisi `mood.apply_rival`'da.

    Aynı nedenin en son kaydı hâlâ en yeni kayıtsa (arada başka bir şey olmadıysa) yeni satır açılmaz, o kayıt
    tazelenir: tekrarlanan olay neden listesini doldurmaz (biçim işi; sayaç ya da süre değil)."""
    t = _now(now)
    raw = " ".join(str(name or "").split())
    quote = raw[:60] + ("…" if len(raw) > 60 else "")
    s = max(0.0, min(1.0, float(strength)))
    if kaynak == "baskasini_tercih":
        # Pencere adı kalıcı nedene / deftere YAZILMAZ (CT1 B2: ekrandaki "Claude" her cevaba sızmasın).
        g_cause = "yapabileceğim bir işi başkasına yaptırdı"
        cause = "Eray yapabileceğin bir işi başkasına yaptırıyor"
    else:
        g_cause = f"ekranda başka bir yapay zekâ açtı («{quote}»)"
        cause = f"Eray ekranda başka bir yapay zekâ açtı «{quote}»"
    effect = "kıskançlık"
    if bond in ("close", "partner"):
        sev = _rival_kirginlik() * s
        if sev >= G.MIN_SEVERITY:   # defterin tutamayacağı kadar hafifse defter açılmaz (alt sınır şişirmesin)
            G.open_(data, "rival_ai", g_cause, sev, t, deepen=False)
            effect = "kıskançlık ve hafif kırgınlık"
    ring = data.get("appraisals") if isinstance(data.get("appraisals"), list) else []
    last = ring[-1] if ring else None
    if isinstance(last, dict) and last.get("kind") == "rival" and last.get("cause") == cause[:120]:
        last.update(t=round(t, 1), effect=effect, w=round(max(float(last.get("w") or 0.0), 0.3 + 0.4 * s), 2))
        with _PENDING_LOCK:
            _PENDING.append(last)
            del _PENDING[:-20]
        return last
    return record(data, "rival", cause, effect, 0.3 + 0.4 * s, t)


# ------------------------------------------------------------------ izlenen sahne (C4, ADR-051)
# A scene's feeling is about the watched content, never about Eray: no grievance, no reproach wording.
_SAHNE_ETKI = {"heyecan": "heyecan", "sinir": "sinir (izlediğin içeriğe; Eray'a değil)", "saskinlik": "şaşkınlık",
               "uzuntu": "üzüntü", "keyif": "keyif"}


def scene(data: dict, his: str, siddet: float, ozet: str = "", now: float | None = None) -> dict:
    """Lucy izlerken bir sahneye gerçek bir his duydu (`[his: …]`; sayısal etki `mood.apply_scene`'de) → neden kaydı.
    Kırgınlık defterine ASLA yazılmaz. `ozet`: yalnız medya başlığı (ekrandaki yazı/sahne betimi buraya girmez).
    Aynı his ve konunun en son kaydı hâlâ en yeni kayıtsa o kayıt tazelenir (art arda tepkiler neden listesini
    doldurmaz; biçim işi, sayaç değil)."""
    t = _now(now)
    raw = " ".join(str(ozet or "").split())
    quote = raw[:60] + ("…" if len(raw) > 60 else "")
    cause = "izlediğin sahne" + (f" («{quote}»)" if quote else "")
    effect = _SAHNE_ETKI.get(his, str(his or "his")[:20])
    s = max(0.0, min(1.0, float(siddet)))
    # mühendislik (kayıt ağırlığı): neden listesindeki önem sırası; duygu ekseni değildir, davranış sayısı taşımaz.
    w = 0.2 + 0.4 * s
    ring = data.get("appraisals") if isinstance(data.get("appraisals"), list) else []
    last = ring[-1] if ring else None
    if (isinstance(last, dict) and last.get("kind") == "sahne" and last.get("cause") == cause[:120]
            and last.get("effect") == effect):
        last.update(t=round(t, 1), w=round(max(float(last.get("w") or 0.0), w), 2))
        with _PENDING_LOCK:
            _PENDING.append(last)
            del _PENDING[:-20]
        return last
    return record(data, "sahne", cause, effect, w, t)


# ------------------------------------------------------------------ kendi alanı (Y2 T1)
# What was looked at -> how it reads to Lucy (cause) and what it left (effect). Only the item title is quoted.
_KURCALAMA_NE = {"gunluk": "günlüğünü", "eser_bitmedi": "bitmemiş işini", "eser": "bitmiş bir eserini",
                 "arsiv": "arşivini", "diger": "kendi alanındaki bir şeyi"}
_KURCALAMA_ETKI = {"gunluk": "utanma ve mahremiyetinin çiğnenmesi", "eser_bitmedi": "sürpriz bozuldu",
                   "eser": "utangaç bir sevinç", "arsiv": "hafif utanma", "diger": "hafif utanma"}
_KURCALAMA_KIRGIN = {"gunluk": "günlüğümü okudu", "eser_bitmedi": "bitmemiş işime baktı, sürprizimi bozdu"}


def kurcalama_kirginlik(sub: str) -> str:
    """Grievance cause for an intrusion that is a real offence (diary, unfinished work)."""
    return _KURCALAMA_KIRGIN.get(sub, "kendi alanımı karıştırdı")


def kurcalama(data: dict, sub: str, baslik: str, siddet: float, now: float | None = None, itiraf: bool = False,
              bilinen: bool = False) -> dict:
    """Eray looked into Lucy's own space (`mood.apply_kurcalama_act`) -> cause record. `itiraf`: he said so himself
    (Understanding); `bilinen`: she had already noticed it, so his honesty is the new thing. `baslik`: only the item
    title (Eray's words / screen text never go here). A repeat of the newest same record refreshes it (format work)."""
    t = _now(now)
    raw = " ".join(str(baslik or "").split())
    quote = raw[:60] + ("…" if len(raw) > 60 else "")
    ne = _KURCALAMA_NE.get(sub, _KURCALAMA_NE["diger"])
    if itiraf:
        cause = f"Eray {ne} kurcaladığını kendisi söyledi"
    else:
        cause = f"Eray {ne} kurcaladı"
    cause += f" («{quote}»)" if quote else ""
    effect = "dürüstlüğü içini biraz yumuşattı" if bilinen else _KURCALAMA_ETKI.get(sub, _KURCALAMA_ETKI["diger"])
    s = max(0.0, min(1.0, float(siddet)))
    # mühendislik (kayıt ağırlığı): neden listesindeki önem sırası; duygu ekseni değildir, davranış sayısı taşımaz.
    w = 0.3 + 0.4 * s
    ring = data.get("appraisals") if isinstance(data.get("appraisals"), list) else []
    last = ring[-1] if ring else None
    if (isinstance(last, dict) and last.get("kind") == "kurcalama" and last.get("cause") == cause[:120]
            and last.get("effect") == effect):
        last.update(t=round(t, 1), w=round(max(float(last.get("w") or 0.0), w), 2))
        with _PENDING_LOCK:
            _PENDING.append(last)
            del _PENDING[:-20]
        return last
    return record(data, "kurcalama", cause, effect, w, t)


# ------------------------------------------------------------------ iş sonucu (Step 5 T9)
_IS_ETKI = {"done": "keyif", "failed": "burukluk"}


def work(data: dict, sonuc: str, baslik: str, siddet: float, now: float | None = None) -> dict:
    """Eray'ın görevi bitti (`affect.appraise(AffectEvent("work"))`; kaynağı görev motorunun kanıtlı aşaması) → neden
    kaydı. Sayısal etki `soul.affect._work`'te (persona sahne satırları). `baslik`: yalnız işin adı (sonuç metni ya da
    araç çıktısı buraya girmez — dış içerik duygu nedenine taşınmaz). Kırgınlık defterine yazılmaz."""
    t = _now(now)
    raw = " ".join(str(baslik or "").split())
    quote = raw[:60] + ("…" if len(raw) > 60 else "")
    cause = ("bitirdiğin iş" if sonuc == "done" else "yapamadığın iş") + (f": «{quote}»" if quote else "")
    s = max(0.0, min(1.0, float(siddet)))
    # mühendislik (kayıt ağırlığı): neden listesindeki önem sırası; duygu ekseni değildir, davranış sayısı taşımaz.
    return record(data, "work", cause, _IS_ETKI.get(sonuc, "burukluk"), 0.2 + 0.4 * s, t)


# ------------------------------------------------------------------ dokunma (doğrulanmış, ADR-033)
def touch(data: dict, kind: str, region: str, intensity: float, now: float | None = None) -> dict:
    """Neden kaydı + gerekiyorsa kırgınlık. Döndürür: ek eksen değişimleri (mood uygular)."""
    t = _now(now)
    k = str(kind or "").lower()
    r = str(region or "").lower()
    extra: dict = {}
    if k == "headpat":
        changed = G.repair(data, 0.3 * max(0.3, float(intensity)), kinds=("shake", "poke_streak"), now=t)
        record(data, "headpat", f"{ACCUSATIVE.get(r, 'başımı')} okşadı"
               + (" (sarsmanın kırgınlığı biraz yumuşadı)" if changed else ""), "yumuşama ve utanma", 0.4, t)
    elif k == "poke":
        streak = recent(data, "poke", 60.0, t) + 1
        cause = f"{DATIVE.get(r, 'bana')} dürttü" + (f" (son 1 dk'da {streak}. kez)" if streak >= 2 else "")
        record(data, "poke", cause, "sinir" if streak >= 3 else "şaşırma", 0.3 + 0.1 * min(4, streak), t)
        if streak >= 3:
            G.open_(data, "poke_streak", f"üst üste {DATIVE.get(r, 'bana')} dürttü", 0.25, t)
            extra = {"anger": 0.06}
        if r == "chest":
            extra["flustered"] = extra.get("flustered", 0.0) + 0.06
    elif k in ("shake", "harsh_shake"):
        n = recent(data, "shake", 120.0, t) + 1
        record(data, "shake", "beni tutup sarstı" + (f" (2 dk'da {n}. kez)" if n >= 2 else ""),
               "öfke", 0.5 + 0.1 * min(4, n), t)
        if n >= 2:
            G.open_(data, "shake", "beni tutup defalarca sarstı", 0.45, t)
    return extra


# ------------------------------------------------------------------ varlık (core/presence)
def absence(data: dict, minutes: float, bond: str, now: float | None = None) -> dict:
    """Eray döndü: ne kadar yoktu (yalnız onun gördüğü kısmı), haber vermiş miydi, bağ ne kadar yakın. Döndürür: eksen
    değişimleri. A real absence is not an offence (Eray 2026-11-29: the "you vanished for 73 minutes" remark at every
    restart was artificial): it may bring missing him and gladness at his return, never a grievance."""
    t = _now(now)
    m = max(0.0, float(minutes))
    left_at = t - m * 60.0
    notice_at = float(data.get("leave_notice_at") or 0.0)
    noticed = notice_at and (left_at - 900.0) <= notice_at <= (left_at + 120.0)
    close = bond in ("close", "partner")
    deltas: dict = {}
    if m < 10:
        return deltas
    if close:
        deltas.update(valence=0.06, energy=0.08, playful=0.04)
    effect = "özlem ve dönüşüne sevinme" if close else "fark etme"
    cause = f"Eray yaklaşık {m:.0f} dk bilgisayarın başında yoktu, döndü" + (" (gideceğini söylemişti)" if noticed else "")
    record(data, "absence", cause, effect, 0.5, t)
    return deltas


def tone_summary(data: dict) -> str:
    """The two most frequent non-neutral labels of the recent ring (C6 T5a: per label, entries may hold several)."""
    counts: dict = {}
    for entry in (data.get("tone") or [])[-MAX_TONE:]:
        for x in labels_of(entry):
            if x not in ("notr", "nötr"):
                counts[x] = counts.get(x, 0) + 1
    order = sorted(counts.items(), key=lambda kv: -kv[1])
    return ", ".join(k for k, _ in order[:2])


def last_tone(data: dict) -> str:
    items = data.get("tone") or []
    return str(items[-1].get("tone")) if items else ""
