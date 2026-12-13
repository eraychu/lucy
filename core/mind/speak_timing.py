"""WHEN she talks (Eray 2026-12-13, VALORANT: "ne zaman konuşacağını bilmeli ... her oyun için bir sürü faktör var, bunları
düşünsün" — she must know when to talk; every game has many factors; she should think them through).

Intelligence, not rules (ADR-043/044/073). Code here only senses and is a hand:

- Senses (facts, 0 tokens): how much his voice has been going lately and to whom the understanding took it
  (`overheard.utterances_since`), how busy his screen and the game's sound have been (`fast_sense.intensity`), whether the
  moment that woke her settled, what followed her last line in his game (his words to her, his voice to others, her line
  cut short), her own notes for this game (`core/play/notes`, keyed by `game_key(exe, title)`). `section(an)` turns them
  into the "Eray'ın oyunu" section of her look; nothing in it tells her what to do.
- Hand "wait for a calm moment": her `soyle` with `"zaman": "sakin"` is held here (one line) and released by `tick` at
  the next calm-window FACT (his voice quiet + no sudden screen / sound moment just now; the numbers are sensing
  definitions in `core/config.py`, `seyirci.sakin_*`). Released through the very same speaking path as an immediate line
  (`self_act.seslendir`: VoiceGate floor / presence / repeat guard; the living speech judges the words against the screen
  she composed them on). Dropped only when: she replaces or drops it, he spoke TO HER meanwhile (his turn comes first,
  as for every line of hers), or the engineering freeze guard `seyirci.bekleyen_max_sn` passes. Every outcome reaches her
  next look as a fact (`self_loop.sonuc_ekle`) and a `[seyirci]` log line.
- Hand "game note": any decision may carry `"oyun_notu"` (her words) -> appended to her page for this game. Code writes
  nothing of its own there.

No clock decides whether she speaks; no per-game rule; no canned line.
"""
from __future__ import annotations

import threading
import time
from typing import Any

from core.jarvis_log import swallowed as _swallowed

POLL_SEC = 0.25          # engineering: how often a held line looks for its calm window
_TEPKI_TAZE_SN = 600.0   # engineering: her last in-game line stays in her look this long (as `self_loop._SATIR_TAZE_SN`)
_NOT_MAX = 600           # engineering: her game page's share of the section (characters)
_YENIDEN_DENE = ("meşgul", "zemin", "teslim edilmedi")   # refusal reasons of a moment that was not quiet after all
_DEFAULTS = {"seyirci.yogunluk_pencere_sn": 20.0, "seyirci.sakin_ses_sn": 4.0, "seyirci.sakin_ekran_sn": 3.0,
             "seyirci.bekleyen_max_sn": 180.0}

_LOCK = threading.RLock()
_S: dict[str, Any] = {"held": None, "gen": 0, "son": None, "thread": None, "threads_on": True}


def _cfg(key: str) -> float:
    try:
        from core import config

        return float(config.get(key))
    except (ImportError, KeyError, ValueError, TypeError):
        return float(_DEFAULTS[key])


def _log(msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log("info", "seyirci", msg, echo_console=False)
    except (ImportError, OSError, ValueError, TypeError):
        _swallowed()


def _sn(x: float) -> str:
    x = max(0.0, float(x))
    return f"{x:.0f}" if x >= 10 else f"{x:.1f}".replace(".", ",")


# ---------------------------------------------------------------- which game
def in_game(an: Any = None) -> bool:
    """Is he playing (the settled activity of this look, else the latest work activity), or is a guarded game running?"""
    try:
        if an is not None and str(getattr(an, "eray_etkinlik", "")) == "oyun":
            return True
        from core.mind import initiative

        if initiative.work_activity() == "oyun":
            return True
    except (ImportError, AttributeError):
        _swallowed()
    return bool(_korumali_oyun())


def _korumali_oyun() -> str:
    try:
        from perception import anticheat

        return str(anticheat.protected_game() or "")
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
        return ""


def game_key() -> str:
    """Her page key for the game on screen: `notes.game_key(exe, title)`; the exe is the guarded game's when one runs,
    else "pencere" (the title stem then tells the games apart). "" when no title and no guarded game."""
    try:
        from core.mind import initiative
        from core.play import notes

        title = " ".join(str(initiative.last_context().title or "").split())
        exe = _korumali_oyun() or ("pencere" if notes.title_stem(title) else "")
        return notes.game_key(exe, title) if exe else ""
    except (ImportError, AttributeError, TypeError):
        _swallowed()
        return ""


# ---------------------------------------------------------------- senses
def intensity(now: float | None = None) -> dict:
    """`fast_sense.intensity` over `seyirci.yogunluk_pencere_sn`; {} when the sense is unavailable."""
    try:
        from perception import fast_sense

        return dict(fast_sense.intensity(_cfg("seyirci.yogunluk_pencere_sn"), now))
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
        return {}


def _ekran_kelimesi(s: float) -> str:
    """The detector's own thresholds as words: under re-arm = still, under a moment = moving, else a jump right now."""
    from perception import fast_sense

    return "durgun" if s < fast_sense.REARM else ("hareketli" if s < fast_sense.MOMENT_MIN else "ani bir değişimin içinde")


def ekran_olgulari(now: float | None = None, ani: dict | None = None) -> list[str]:
    """The screen / game-sound intensity as fact lines ([] when the fast sense is not sampling)."""
    it = intensity(now)
    if not it.get("aktif"):
        return []
    w = float(it.get("pencere_sn") or 0.0)
    e, s = int(it.get("ekran_ani") or 0), int(it.get("ses_ani") or 0)
    if e or s:
        line = (f"Hızlı his, son {_sn(w)} sn: ekranda {e} ani değişim, seste {s} ani patlama; sonuncusu "
                f"{_sn(it.get('son_ani_sn') or 0.0)} sn önce.")
    else:
        line = f"Hızlı his, son {_sn(w)} sn: ekranda ve seste ani bir değişim yok."
    out = [line + f" Ekran şu an {_ekran_kelimesi(float(it.get('simdi') or 0.0))}."]
    if ani:
        yatisti = int(it.get("sakin_ornek") or 0) >= 2
        out.append("Seni uyandıran andan sonra ekran " + ("yatıştı." if yatisti else "hareketli kalmaya devam ediyor."))
    return out


_KIME_TR = {"baska": "başkasına", "kendi": "kendi kendine", "belirsiz": "kime olduğu belirsiz"}


def ses_olgulari(now: float | None = None) -> list[str]:
    """How much he has been talking to others lately (no words quoted)."""
    t = time.time() if now is None else float(now)
    w = _cfg("seyirci.yogunluk_pencere_sn") * 3.0   # comms come in bursts: the voice gets a longer look than the screen
    try:
        from core.understanding import overheard

        ut = overheard.utterances_since(t - w, t)
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
        return []
    if not ut:
        return [f"Son {_sn(w)} sn'de mikrofon Eray'dan başkasına söylenmiş bir söz duymadı."]
    baska = sum(1 for _t, k in ut if k == "baska")
    return [f"Son {_sn(w)} sn'de mikrofon Eray'ın sana söylenmemiş {len(ut)} sözünü duydu ({baska} tanesi "
            f"başkasına); sonuncusu {_sn(t - ut[-1][0])} sn önce."]


def note_spoken(soz: str, zaman: str = "simdi", bekledi: float = 0.0, now: float | None = None) -> None:
    """Her line was really spoken while he was in a game: remembered so what followed reaches her next look."""
    if not in_game():
        return
    with _LOCK:
        _S["son"] = {"t": time.time() if now is None else float(now), "soz": " ".join(str(soz or "").split()),
                     "zaman": zaman, "bekledi": float(bekledi)}


def _kesildi_mi(son: dict) -> bool:
    try:
        from core import inner_monologue

        sp: Any = inner_monologue._state.get("speaker")
        intr = sp.get_last_interrupt() if sp is not None else None
    except (ImportError, AttributeError, TypeError):
        _swallowed()
        return False
    if not isinstance(intr, dict) or float(intr.get("at") or 0.0) < float(son["t"]):
        return False
    full = " ".join(str(intr.get("full_text") or "").split())
    return bool(full) and (full[:40] in son["soz"] or son["soz"][:40] in full)


def tepki_olgusu(now: float | None = None) -> str:
    """Her last in-game line and what followed it: his words to her (quoted: they were said to her), his voice to others
    (counted), her line cut short when he started talking, or nothing at all."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        son = dict(_S["son"]) if _S["son"] else None
    if not son or not 0.0 <= t - son["t"] <= _TEPKI_TAZE_SN:
        return ""
    head = (f"Oyunda son sözün {_sn(t - son['t'])} sn önceydi"
            + (f" ({_sn(son['bekledi'])} sn sakin bir an bekleyip söyledin)" if son["zaman"] == "sakin" else "")
            + f": «{son['soz'][:120]}».")
    after: list[str] = []
    if _kesildi_mi(son):
        after.append("sözün o konuşmaya başlayınca yarıda kesildi")
    try:
        from core import memory_gist

        sana = [r for r in memory_gist._records()
                if r.get("role") == "user" and r.get("text") and float(r.get("at") or 0.0) > son["t"]]
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
        sana = []
    if sana:
        r = sana[0]
        after.append(f"{_sn(float(r['at']) - son['t'])} sn sonra sana «{' '.join(str(r['text']).split())[:100]}» dedi")
    try:
        from core.understanding import overheard

        ut = overheard.utterances_since(son["t"], t)
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
        ut = []
    if ut:
        after.append(f"{_sn(ut[0][0] - son['t'])} sn sonra konuştu ({_KIME_TR.get(ut[0][1], 'başkasına')}); "
                     f"o zamandan beri sana söylenmemiş {len(ut)} sözü var")
    if not after:
        return head + " Ardından ne sana bir şey dedi ne de mikrofon ondan bir söz duydu."
    return head + " Ardından: " + "; ".join(after) + "."


def notlar(key: str) -> str:
    try:
        from core.play import notes

        text, fact = notes.read_bounded(key, _NOT_MAX)
    except (ImportError, OSError, ValueError, TypeError, KeyError):
        _swallowed()
        return ""
    if not text:
        return "Bu oyun için kendi notun yok."
    return "Bu oyun için kendi notların:\n" + text.strip() + (f"\n({fact})" if fact else "")


def section(an: Any) -> str:
    """The "Eray'ın oyunu" section of her look ("" when he is not playing): intensity, his voice to others, what followed
    her last line, her notes for this game."""
    if not in_game(an):
        return ""
    now = float(getattr(an, "t", 0.0) or time.time())
    ani = dict(getattr(an, "ani", ()) or ()) or None
    out = ekran_olgulari(now, ani) + ses_olgulari(now)
    r = tepki_olgusu(now)
    if r:
        out.append(r)
    key = game_key()
    if key:
        out.append(notlar(key))
    return "\n".join(o for o in out if o)


# ---------------------------------------------------------------- calm window
def calm_now(now: float | None = None) -> tuple[bool, str]:
    """(is this a calm moment, why not). Calm = his voice quiet (floor not his, nobody speaking to the listener, his last
    understood words at least `seyirci.sakin_ses_sn` old) and her own voice not playing and no sudden screen / sound
    moment in the last `seyirci.sakin_ekran_sn` nor one under way. The screen part counts only while the fast sense
    samples (otherwise his voice alone)."""
    t = time.time() if now is None else float(now)
    try:
        from core.mind import initiative, urges

        if urges.floor_state()["holder"] == "eray":
            return False, "Eray konuşuyor"
        if initiative.lucy_audible():
            return False, "kendi sesin duyuluyor"
        if 0.0 <= t - float(initiative.last_chat_at() or 0.0) < _cfg("seyirci.sakin_ses_sn"):
            return False, "Eray az önce seninle konuştu"
    except (ImportError, KeyError, AttributeError, TypeError, ValueError):
        _swallowed()
        return False, "zemin okunamadı"
    try:
        from core import inner_monologue

        li: Any = inner_monologue._state.get("listener")
        if li is not None and li.is_user_speaking():
            return False, "Eray konuşuyor"
    except Exception:  # noqa: BLE001 — an unreadable listener is not proof of quiet
        _swallowed()
        return False, "dinleyici okunamadı"
    try:
        from core.understanding import overheard

        lu = overheard.last_utterance(t)
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
        lu = None
    if lu is not None and lu[0] < _cfg("seyirci.sakin_ses_sn"):
        return False, "Eray az önce konuştu"
    it = intensity(t)
    if it.get("aktif"):
        from perception import fast_sense

        son = it.get("son_ani_sn")
        if son is not None and float(son) < _cfg("seyirci.sakin_ekran_sn"):
            return False, "az önce ani bir ekran / ses değişimi oldu"
        if float(it.get("simdi") or 0.0) >= fast_sense.MOMENT_MIN:
            return False, "ekran şu an ani bir değişimin içinde"
    return True, ""


# ---------------------------------------------------------------- the held line (her "zaman": "sakin")
def zaman_of(k: Any) -> str:
    """Her timing choice on a `soyle` decision: "sakin" (wait for a calm moment) or "simdi" (default)."""
    ham = getattr(k, "ham", None)
    z = str((ham or {}).get("zaman") or "").strip().lower() if isinstance(ham, dict) else ""
    return "sakin" if z == "sakin" else "simdi"


def hold(k: Any, an: Any, now: float | None = None) -> dict:
    """Hold her line for the next calm window (one line; a newer one replaces it). Returns her act's result."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        eski = _S["held"]
        _S["gen"] += 1
        _S["held"] = {"k": k, "an": an, "t": t, "gen": _S["gen"]}
    if eski is not None:
        _sonuc_yaz(eski, "olmadi", "beklettiğin sözün yerine yenisini seçtin; eskisi söylenmedi", t)
        _log(f"bekleyen dustu neden=yerine_yeni soz={str(eski['k'].soz)[:60]!r}")
    _log(f"bekleyen tutuldu soz={str(k.soz)[:80]!r} oyun_ani={_oyun_ani(k)!r}")
    _ensure_thread()
    return {"durum": "basladi", "neden": "sözün bekliyor: Eray'ın sesi ve ekran sakinleşince söylenecek"}


def pending(now: float | None = None) -> str:
    """The held line as a fact for her look ("" = none)."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        h = _S["held"]
    if h is None:
        return ""
    return (f"Beklettiğin bir söz var ({_sn(t - h['t'])} sn önce): «{str(h['k'].soz)[:120]}» — sakin bir an gelince "
            "söylenecek. Yeni bir söz seçersen onun yerine geçer; vazgeçersen kararına \"bekleyen\": \"birak\" ekle.")


def drop(why: str, now: float | None = None) -> bool:
    """Drop the held line (her choice or a fact that ends it); its end reaches her next look. False = none held."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        h, _S["held"] = _S["held"], None
    if h is None:
        return False
    _sonuc_yaz(h, "olmadi", why, t)
    _log(f"bekleyen dustu neden={why!r} bekledi={t - h['t']:.1f}s soz={str(h['k'].soz)[:60]!r}")
    return True


def tick(now: float | None = None) -> str:
    """One look of the held line at the world: "" (nothing held), "bekliyor", "soylendi", "dustu"."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        h = _S["held"]
    if h is None:
        return ""
    try:
        from core.mind import initiative

        if float(initiative.last_chat_at() or 0.0) > h["t"]:
            drop("Eray bu arada seninle konuştu; beklettiğin söz sohbetin içinde kalırdı", t)
            return "dustu"
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
    if t - h["t"] >= _cfg("seyirci.bekleyen_max_sn"):
        drop(f"{_sn(t - h['t'])} sn içinde sakin bir an gelmedi; söz söylenmedi", t)
        return "dustu"
    ok, _why = calm_now(t)
    if not ok:
        return "bekliyor"
    with _LOCK:
        if _S["held"] is not h:
            return "bekliyor"   # replaced / dropped meanwhile
        _S["held"] = None
    try:
        from core.mind import self_act

        out = dict(self_act.seslendir(h["k"], h["an"]) or {})
    except Exception as exc:  # noqa: BLE001 — a failed release is a result, not a crash
        _swallowed()
        out = {"durum": "hata", "neden": f"{type(exc).__name__}"}
    neden = str(out.get("neden") or "")
    if out.get("durum") != "yapildi" and neden.startswith(_YENIDEN_DENE):
        with _LOCK:   # the quiet moment was not quiet after all (he started talking at that instant): keep waiting
            if _S["held"] is None:
                _S["held"] = h
        _log(f"bekleyen yeniden bekliyor neden={neden!r}")
        return "bekliyor"
    bekledi = t - h["t"]
    if out.get("durum") == "yapildi":
        note_spoken(h["k"].soz, "sakin", bekledi, t)
        _sonuc_yaz(h, "yapildi", f"beklettiğin sözü {_sn(bekledi)} sn sonra sakin bir anda söyledin", t)
        _log(f"bekleyen soylendi bekledi={bekledi:.1f}s soz={str(h['k'].soz)[:60]!r}")
        return "soylendi"
    _sonuc_yaz(h, "olmadi", "beklettiğin söz sakin anda da çıkmadı: " + (neden or "söz çıkmadı"), t)
    _log(f"bekleyen dustu neden={neden!r} bekledi={bekledi:.1f}s")
    return "dustu"


def _sonuc_yaz(h: dict, durum: str, neden: str, t: float) -> None:
    try:
        from core.mind import self_loop

        self_loop.sonuc_ekle({"t": t, "tur": "soyle", "durum": durum, "neden": neden[:400],
                              "ozet": str(h["k"].soz)[:120]})
    except (ImportError, AttributeError, TypeError):
        _swallowed()


def _loop(gen: int) -> None:
    while True:
        time.sleep(POLL_SEC)
        with _LOCK:
            h = _S["held"]
        if h is None:
            break
        try:
            tick()
        except Exception:  # noqa: BLE001 — the watcher never dies of one bad look
            _swallowed()
    with _LOCK:
        if _S["thread"] is threading.current_thread():
            _S["thread"] = None


def _ensure_thread() -> None:
    with _LOCK:
        if not _S["threads_on"]:
            return
        th = _S["thread"]
        if th is not None and th.is_alive():
            return
        th = threading.Thread(target=_loop, args=(_S["gen"],), name="speak-timing", daemon=True)
        _S["thread"] = th
    th.start()


# ---------------------------------------------------------------- her decision's side fields
def _oyun_ani(k: Any) -> str:
    ham = getattr(k, "ham", None)
    return str((ham or {}).get("oyun_ani") or "").strip()[:60] if isinstance(ham, dict) else ""


def after_decision(k: Any, an: Any) -> dict:
    """Her decision's optional fields, done as she named them: `"oyun_notu"` -> a dated line on her page for this game,
    `"bekleyen": "birak"` -> the held line dropped. Returns facts for the journal record (incl. her timing choice and her
    own words for the moment of the game, for the live check)."""
    ham = getattr(k, "ham", None)
    if not isinstance(ham, dict):
        return {}
    rec: dict = {}
    if str(getattr(k, "tur", "")) == "soyle":
        rec["zaman"] = zaman_of(k)
    oa = _oyun_ani(k)
    if oa:
        rec["oyun_ani"] = oa
    if str(ham.get("bekleyen") or "").strip().lower() == "birak":
        rec["bekleyen"] = "birak" if drop("beklettiğin sözden vazgeçtin") else "yoktu"
    metin = ham.get("oyun_notu")
    if isinstance(metin, str) and metin.strip():
        key = game_key()
        if not key:
            rec["oyun_notu"] = "Not yazılmadı: hangi oyun olduğu belli değil."
        else:
            try:
                from core.play import notes

                rec["oyun_notu"] = notes.write(key, "", metin.strip()[:1000], "ekle")
            except (ImportError, OSError, ValueError, TypeError) as exc:
                _swallowed()
                rec["oyun_notu"] = f"Not yazılmadı: {type(exc).__name__}"
        try:   # the hand's answer reaches her next look like every act's result
            from core.mind import self_loop

            self_loop.sonuc_ekle({"t": float(getattr(an, "t", 0.0) or time.time()), "tur": "oyun_notu",
                                  "durum": "yapildi" if str(rec["oyun_notu"]).startswith("Not yazıldı") else "olmadi",
                                  "neden": str(rec["oyun_notu"])[:400], "ozet": metin.strip()[:120]})
        except (ImportError, AttributeError, TypeError):
            _swallowed()
    if in_game(an) or rec.get("zaman") == "sakin":
        _log(f"karar tur={getattr(k, 'tur', '')} zaman={rec.get('zaman', '-')} oyun_ani={oa!r}"
             + (f" bekleyen={rec['bekleyen']}" if "bekleyen" in rec else "")
             + (" oyun_notu" if "oyun_notu" in rec else ""))
    return rec


# ---------------------------------------------------------------- tests
def install_for_tests(threads: bool = False) -> None:
    with _LOCK:
        _S.update(held=None, son=None, thread=None, threads_on=bool(threads))


def reset_for_tests() -> None:
    with _LOCK:
        _S.update(held=None, gen=0, son=None, thread=None, threads_on=True)
