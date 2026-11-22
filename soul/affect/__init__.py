"""Lucy duygu otoritesi v2 — duygu takip modülü (ADR-031).

`soul/mood.py` sayısal çekirdek ve TEK depodur (`data/mood.json`, ADR-001). Bu paket onun nedenli
katmanıdır:

- `appraisal`  — olay → etki + Türkçe neden (tek değerlendirme yolu; mood kilidi altında çalışır),
- `grievances` — kırgınlık defteri (K4 ilişki kanalının ilk dilimi),
- `snapshot`   — tek okuma API'si (`AffectSnapshot`, `prompt_block`, `expression`).

Yazma kapıları (hepsi mood çekirdeğine iner): `appraise(AffectEvent)`, `mood.on_user_message`,
`mood.apply_touch`, `mood.apply_absence`, `mood.apply_ignored`, `mood.apply_rival` (C3 kıskançlık), `mood.note_refusal`
(C3 öfkeyle ret), `mood.note_ukde` (C3 ukde → burukluk), `mood.apply_scene` (C4 izlenen sahnenin hissi), `mood.apply_kurcalama` (Y2
kendi alanına bakıldı: algı ya da Eray'ın itirafı), `work` (Step 5
T9: Eray'ın görevi kanıtla bitti ya da dürüstçe başarısız oldu). Her değişim `AFFECT_CHANGED` (v1) olarak yayınlanır; avatar,
ses tonu, inisiyatif ve ileride Body Director ("tepki projesi") ile Agenda bunu dinler.
Bayrak: `affect.v2` (kapalıyken prompt eski `mood.prompt_line` yolunu kullanır).
"""
from __future__ import annotations

from dataclasses import dataclass, field

CONTRACT_VERSION = 1


@dataclass(frozen=True)
class AffectEvent:
    kind: str                 # touch | utterance | absence | ignored | rival | ukde | sahne | work | kurcalama
    sub: str = ""             # touch: headpat/poke/shake ; utterance: (boş) ; ignored: kaynak (seslenme) ;
    #                           rival: kaynak (baskasini_tercih; boş = eski "ekranda rakip" metni)
    region: str = ""
    intensity: float = 0.5
    text: str = ""
    minutes: float = 0.0
    meta: dict = field(default_factory=dict)


def enabled() -> bool:
    try:
        from core import config
        return bool(config.get("affect.v2"))
    except (ImportError, KeyError):
        return True


def appraise(event: AffectEvent) -> dict:
    """Tek giriş kapısı: olayı duygu çekirdeğine işle. Güncel durum sözlüğünü döndürür."""
    from soul import mood

    if event.kind == "touch":
        return mood.apply_touch(event.sub, event.region, event.intensity)
    if event.kind == "utterance":
        # A3c: canlı yolda tetik Anlama'nın tutumu (meta["tutum"]); yoksa eski kelime yolu. Tutum `baskasini_tercih`
        # (CT1 B2) burada değil, onarım değerlendirmesinden SONRA `preferred_other` ile işlenir (mind/turn_control).
        # C6 T5a: meta["ton"] (Anlama `ton`, T1 contract) -> state labels merged into the same tone entry;
        # meta["guven"] optional (low -> "unsure").
        hal, emin = _hal(event.meta)
        if "tutum" not in event.meta:
            return mood.on_user_message(event.text, signals=None, hal=hal, hal_emin=emin)
        # Y2 T1: Eray says he looked into / read / changed Lucy's own things (tutum `kurcalama`, Understanding v12).
        # Same handler as perception (strength x Understanding confidence; his words never enter the cause), applied
        # BEFORE the rest of the utterance so an apology in the same words ("okudum, özür dilerim") repairs this act.
        confessed(event.meta["tutum"], event.meta.get("guven"))
        out = mood.on_user_message(event.text, signals=event.meta["tutum"], hal=hal, hal_emin=emin)
        _eray_tepkisi(mood.signals_to_hits(event.meta["tutum"]))
        return out
    if event.kind == "absence":
        return mood.apply_absence(event.minutes)
    if event.kind == "ignored":
        # C3 K6: cevapsız seslenme ("umursanmadım" düzeyi = intensity) → hafif kırgınlık + neden (defter değil).
        return mood.apply_ignored(event.intensity, event.sub or "seslenme")
    if event.kind == "rival":
        # C3 K4 / CT1 B2: kıskançlık ilişkiden (soul/jealousy_guard; sub = kaynak "baskasini_tercih", text boş: pencere
        # adı kalıcı nedene girmez; intensity = yakınlık × şiddet × güven).
        return mood.apply_rival(event.intensity, event.text, kaynak=event.sub)
    if event.kind == "ukde":
        # C3: bir istek içinde kaldı (core/mind/will._to_grudge; will kendi kilidi DIŞINDA yayınlar) → burukluk.
        # text = içinde kalan istek, intensity = ukdenin gücü.
        return mood.note_ukde(event.text, event.intensity)
    if event.kind == "sahne":
        # C4 (ADR-051): izlerken bir sahneye duyulan gerçek his (core/watch_react `[his: …]`). sub = his adı,
        # intensity = şiddet, text = yalnız medya başlığı (sahne betimi değil). Kırgınlık açmaz.
        return mood.apply_scene(event.sub, event.intensity, event.text)
    if event.kind == "kurcalama":
        # Y2 T1: Lucy noticed Eray looking into her own space (perception/own_space_watch). sub = what (gunluk |
        # eser_bitmedi | eser | arsiv | diger), intensity = match strength, text = only the item title.
        return _kurcalama(event.sub, event.intensity, event.text, itiraf=bool(event.meta.get("itiraf")))
    if event.kind == "work":
        # Step 5 T9: Eray'ın görevi bitti (görev motorunun KANITLI aşamasından; sub = done | failed, intensity = işin
        # önemi, text = yalnız işin adı). Kırgınlık açmaz: başarısızlık Eray'la yaşanan bir olay değildir.
        return _work(event)
    raise ValueError(f"bilinmeyen duygu olayı: {event.kind}")


def _hal(meta: dict) -> tuple[tuple, bool]:
    """Understanding's `ton` -> validated ERAY_HALLERI labels + whether the reading was confident (format work)."""
    if not meta.get("ton"):
        return (), True
    try:
        from core.understanding.schema import TON_MIN_CONF, ton_etiketleri

        hal = ton_etiketleri(meta.get("ton"))
        g = meta.get("guven")
        emin = g is None or float(g) >= TON_MIN_CONF
    except (ImportError, TypeError, ValueError):
        from core.jarvis_log import swallowed

        swallowed()
        return (), True
    return hal, emin


_IS_HISSI = {"done": "keyif", "failed": "uzuntu"}


def _work(event: AffectEvent) -> dict:
    """A finished Eray mission → a small real feeling. No new numbers: the per-axis effect is the persona's own scene
    row for `keyif` (done) / `uzuntu` (failed) (`ic_dunya.duygu.sahne`, daily drift via `urges.params()`), scaled by the
    job's importance and saturating like `mood.apply_scene`; the cause ("bitirdiğin iş" / "yapamadığın iş") goes to
    the appraisal ring. Lucy's own inner event (`_decay(eray=False)`); AFFECT_CHANGED after the mood lock."""
    import math
    import time

    from soul import mood
    from soul.affect import appraisal

    sonuc = event.sub if event.sub in _IS_HISSI else "failed"
    try:
        s = float(event.intensity)
    except (TypeError, ValueError):
        s = 0.0
    s = max(0.0, min(1.0, s)) if math.isfinite(s) else 0.0
    etki = mood._sahne_etki(_IS_HISSI[sonuc]) if s > 0.0 else {}
    with mood._LOCK:
        data = mood._load()
        mood._decay(data, eray=False)
        now = time.time()
        if etki:
            ax = mood._axes(data)
            for key, per in etki.items():
                cur = max(0.0, min(1.0, float(ax[key])))
                d = per * s
                ax[key] = max(0.0, min(1.0, cur + d * (1.0 - cur) if d > 0 else cur + d * cur))
            appraisal.work(data, sonuc, event.text, s, now)
            mood._push(data, "work")
        mood._grievance_floor(data, now)
        mood._save(data)
        out = dict(data)
    mood._publish_affect()
    return out


_KONU_ALT = {"gunluk": "gunluk", "eser": "eser", "arsiv": "arsiv", "diger": "diger"}


def _kurcalama(sub: str, intensity: float, baslik: str = "", itiraf: bool = False) -> dict:
    """Y2 T1: one look into Lucy's own space -> mood (`mood.apply_kurcalama_act`, single writer). Outside the mood lock:
    a real offence (diary, unfinished work) is remembered (`hatiralar.add`, its own private-moment gate), and a
    noticed look feeds her wish to say something to Eray (`seslenme`, `besleme.kurcalama` x the row's `soz` share);
    a confession needs no feed, she is already answering him. Errors are swallowed: the feeling stays recorded."""
    from soul import mood

    out, act = mood.apply_kurcalama_act(sub, intensity, baslik, itiraf=itiraf)
    if act is None:
        return out
    if act["hatira"] > 0.0:
        _kurcalama_hatira(act)
    if not act["itiraf"] and act["soz"] > 0.0:
        _kurcalama_soz(act)
    return out


def _kurcalama_hatira(act: dict) -> None:
    import uuid

    ozet = {"gunluk": "Eray günlüğümü okudu", "eser_bitmedi": "Eray bitmemiş işime baktı, sürprizim bozuldu"}
    try:
        from memory import hatiralar

        gist = ozet.get(act["sub"], "Eray kendi alanıma baktı")
        if act["itiraf"]:
            gist += " (bana kendisi söyledi)"
        hatiralar.add(gist, [act["ad"]] if act["ad"] else [], {"etiket": act["effect"]}, act["hatira"] * act["s"],
                      "kurcalama", f"{uuid.uuid4().hex[:12]}:kurcalama")
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError, RuntimeError):
        from core.jarvis_log import swallowed

        swallowed()


def _kurcalama_soz(act: dict) -> None:
    import sys

    initiative = sys.modules.get("core.mind.initiative")
    if initiative is None:
        return   # the initiative engine is not running: there is nobody to speak through
    try:
        initiative.feed_event("seslenme", "kurcalama", scale=act["soz"] * act["s"], reason=act["cause"])
    except (AttributeError, KeyError, TypeError, ValueError, OSError, RuntimeError):
        from core.jarvis_log import swallowed

        swallowed()


def confessed(tutum, guven) -> dict | None:
    """Y2 T1: Understanding tutum `kurcalama` (Eray says he looked into / read / changed Lucy's own things) -> the same
    handler as perception, sub from `Tutum.konu` (else `diger`), strength = tutum strength x Understanding confidence
    (a doubtful reading touches her little; ADR-043: the decision is the model's, not a keyword's). Not an insult:
    `signals_to_hits` ignores it. Returns the mood state, or None when there is no such tutum."""
    best = None
    for s in tutum or ():
        tur = str(getattr(s, "tur", None) or (s.get("tur") if isinstance(s, dict) else "") or "")
        if tur != "kurcalama":
            continue
        raw = getattr(s, "siddet", None) if not isinstance(s, dict) else s.get("siddet")
        konu = getattr(s, "konu", None) if not isinstance(s, dict) else s.get("konu")
        try:
            sid = 0.5 if raw is None else float(raw)
        except (TypeError, ValueError):
            continue
        if best is None or sid > best[0]:
            best = (sid, _KONU_ALT.get(str(konu or ""), "diger"))
    if best is None:
        return None
    try:
        g = 1.0 if guven is None else max(0.0, min(1.0, float(guven)))
    except (TypeError, ValueError):
        g = 1.0
    try:
        return _kurcalama(best[1], best[0] * g, "", itiraf=True)
    except (ImportError, KeyError, TypeError, ValueError, OSError, RuntimeError):
        from core.jarvis_log import swallowed

        swallowed()
        return None


def _eray_tepkisi(hits: dict) -> None:
    """Y1 (ADR-058 Task 6, ön-uçuş D13): Eray'ın Anlama'dan gelen tepkisi Lucy'nin açık söz deneyiminin keyfine gider
    (`core.mind.arbiter.note_eray_reaction`). Yalnız Anlama yolu: eski kelime yolu (`tutum` yok) buraya gelmez. Hakem
    yüklenmemişse açık deneyim de yoktur. Hata yutulur: duygu işlendi, keyif ikincildir."""
    import sys

    arbiter = sys.modules.get("core.mind.arbiter")
    if arbiter is None:
        return
    try:
        arbiter.note_eray_reaction(hits)
    except (AttributeError, KeyError, TypeError, ValueError, OSError):
        from core.jarvis_log import swallowed

        swallowed()


def preferred_other(tutum, guven) -> None:
    """CT1 B2: Anlama tutumu `baskasini_tercih` (Eray Lucy'nin yapabileceği bir işi başkasına yaptırıyor) kıskançlığın
    sahibine (soul/jealousy_guard) gider: etkin şiddet = tutum şiddeti × Anlama güveni (belirsiz okuma küçük besler;
    canlı ölçümde yedek model bu tutumu güvenilir okumadı). Karar sözcükten değil Anlama'dan (ADR-043). Sözün duygu
    ve onarım değerlendirmesinden SONRA, mood kilidi dışında çağrılır (aynı sözde özür + başkası: onarım önce).
    Hata yutulur: duygu işlenemese de sohbet sürer."""
    sid = 0.0
    for s in tutum or ():
        tur = str(getattr(s, "tur", None) or (s.get("tur") if isinstance(s, dict) else "") or "")
        if tur != "baskasini_tercih":
            continue
        raw = getattr(s, "siddet", None) if not isinstance(s, dict) else s.get("siddet")
        try:
            sid = max(sid, 0.5 if raw is None else float(raw))
        except (TypeError, ValueError):
            continue
    if sid <= 0.0:
        return
    try:
        g = max(0.0, min(1.0, float(guven)))
    except (TypeError, ValueError):
        g = 1.0
    try:
        from soul import jealousy_guard

        jealousy_guard.note_preferred_other(sid * g)
    except (ImportError, KeyError, TypeError, ValueError, OSError, RuntimeError):
        from core.jarvis_log import swallowed

        swallowed()


def publish_pending() -> int:
    """Bekleyen değerlendirmeleri AFFECT_CHANGED olarak yayınla (mood kilidi dışında çağrılır)."""
    from soul.affect import appraisal

    recs = appraisal.drain()
    if not recs:
        return 0
    try:
        from core import bus
    except ImportError:
        return 0
    for rec in recs:
        try:
            bus.publish(bus.AFFECT_CHANGED, v=CONTRACT_VERSION, kind=rec.get("kind"), cause=rec.get("cause"),
                        effect=rec.get("effect"), intensity=float(rec.get("w") or 0.0))
        except (AttributeError, ValueError):
            return 0
    return len(recs)


def snapshot():
    from soul.affect.snapshot import build

    return build()


def prompt_block(user_text: str = "") -> str:
    from soul.affect.snapshot import build

    return build(user_text=user_text).prompt_block()


def expression(user_text: str = ""):
    from soul.affect.snapshot import build

    return build(user_text=user_text).expression()


def _on_presence(**payload) -> None:
    """Eray döndü → yokluğu değerlendir (bağa göre özlem / habersizse hafif kırgınlık)."""
    view = payload.get("view") or {}
    if payload.get("new") == "present" and payload.get("old") == "away" and view.get("returned"):
        try:
            appraise(AffectEvent("absence", minutes=float(view.get("last_away_minutes") or 0.0)))
        except (ValueError, TypeError):
            pass


try:
    from core import bus as _bus

    _bus.subscribe(_bus.PRESENCE_CHANGED, _on_presence, module="affect")
except (ImportError, AttributeError, ValueError):
    pass
