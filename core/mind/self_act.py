"""Her decisions, executed (one mind, ADR-065): each decision kind of the life loop (`core/mind/self_loop.py`) goes
through the EXISTING actuator and its authority — no new bodies, no second voice.

- `soyle` -> VoiceGate (intent `kendi`: presence / floor / "already speaking" gates, repeat guard, floor claim) ->
  `inner_monologue.say_own` (TTS, `jarvis_bridge` chat record = memory_gist + phone mirror). Never while Eray and Lucy
  are talking (the conversation brain is her voice then) nor before her opening line is out. A refused line is
  dropped, never queued — unless SHE chose `"zaman": "sakin"`: then `speak_timing` holds it and voices it through
  `seslendir` at the next calm-window fact (her hand, not a queue of code's).
- `jest` -> `initiative.play_gesture` (catalogue id; posture authority + gesture memory `gesture.performed`).
- `git` -> screen directions `initiative.walk_to` (walking authority, the shell's real answer), `gez` ->
  `initiative.roam`, watching-together places -> `body_fiils.yap` (seat scoring stays the shell's), places of the
  sense of space (`kenara_cekil`, `ortaya_gel`, `yaklas`, `imleci_izle`) -> `body_fiils.uzay_yap`.
- `izle` -> `perception.watch_activity.basla` (looks open wider while watching; ends on its own evidence).
- `is` -> `autonomy.own_goal` / `autonomy.drop_page` (G-SEC flags, kill switch, mission store, verifiers, budget
  pause all stay in the task engine; a start is refused at once when her work budget is spent, the gateway's one
  answer `own_work_paused`). Her running job is never cancelled because her attention moved.
- `not` -> `notebook.yaz`.
- `oku` -> her notebook page (`notebook.oku`) or a text file / folder listing inside her own space (`own_space`):
  the text goes to her next snapshot (`self_loop.okundu`), no model call here — a cheap hobby, no task engine.
- `gunluk` -> `diary.yaz` (one call, once per day, her own words).
- `tutma` -> `rapport.drop_hold` / `rapport.write_own` (her holds; applied on a look that carried no outside content).
- `el` -> one hand of the registry channel `yasam` (`core/arac/kayit`): she names a tool and its input, the red-line gate
  (`core/redline`, origin: her own goal) must say `serbest` or nothing runs (no approval path from the life loop: any
  other verdict comes back to her as a fact). Read-only, own-domain and move tools only; the result returns as evidence
  in her next look (`self_loop.okundu`: outside text as data, her own state as a fact).
- `ilgi` / `sey` -> `interests` (her curiosities; small things she makes, keeps or drops, and shows once through
  `soyle` + `gosterilen`). `oku` also reads one web page / one search through `tools/web` (data, quarantined).

Each call returns `{"durum": yapildi | basladi | olmadi | hata, "neden": ...}` (an honest reason in Turkish for her
next snapshot) and publishes one `YASAM_KARAR` (v2) for the observers (observation log, acquaintance).
"""
from __future__ import annotations

import contextlib
from typing import Any

from core.jarvis_log import swallowed as _swallowed

SURUM = 2
SOZ_NIYETI = "kendi"   # VoiceGate intent of her own decided line (`initiative.allows_speech`)


def _sonuc(durum: str, neden: str = "") -> dict:
    # 400: a notebook write names the section it replaced and shows its previous text (the fact must survive); every
    # other result is far shorter (a hand's inline result is capped at `_EL_KISA`).
    return {"durum": durum, "neden": str(neden or "")[:400]}


def _rahatla(an: Any) -> None:
    """Speaking relieves boredom by the share of the urge that drew it out (persona `ic_dunya.sikilma.soz_giderir`)
    and spends the speech urges she acted on."""
    from core.mind import initiative, urges

    try:
        pay = urges.params()["sikilma"]["soz_giderir"]
        relief = max([float(pay.get(c, 0.0)) for c in an.durtuler] or [0.0]) or max(pay.values(), default=0.4)
    except (KeyError, TypeError, ValueError, AttributeError):
        relief = 0.4
    initiative.engaged(relief)
    for c in an.durtuler:
        if c in urges.SOZ_KANALLARI:
            initiative.note_spoken(c, "spoke")


def _sessiz_saat(an: Any) -> bool:
    """Are Eray's quiet hours on right now (`state_manager`, his setting)? Unreadable = off."""
    try:
        from core import state_manager

        return bool(state_manager.in_quiet_hours(float(getattr(an, "t", 0.0) or 0.0) or None))
    except (ImportError, AttributeError, KeyError, TypeError, ValueError):
        _swallowed()
        return False


def _log(msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log("info", "self_act", msg, echo_console=False)
    except (ImportError, OSError, ValueError, TypeError):
        _swallowed()


def _soyle(k: Any, an: Any) -> dict:
    from core.mind import initiative, self_loop

    # No clock after the decision (slice 6d): an ordinary look is held back while a conversation is on (`self_loop`
    # gate "sohbet_suruyor"; a scene moment passes it and she weighs the fact); what can still happen is that he spoke
    # WHILE she was deciding — then his turn came first (talking over him is the one thing kept absolute). The drop is
    # a result she reads at her next look ("az önce yapmak istediklerin") and a log line, never a silent loss.
    if float(initiative.last_chat_at() or 0.0) > float(an.t):
        _log(f"soz birakildi: Eray bakis sirasinda konustu (an={getattr(an, 'id', '')}, soz={str(k.soz)[:60]!r})")
        return _sonuc("olmadi", "Eray sen düşünürken konuştu; sözün sohbetin içinde kalırdı")
    if not self_loop.acilis_tamam() and float(an.since_chat) >= 1e8:
        return _sonuc("olmadi", "açılış selamın henüz bitmemişti")
    if _sessiz_saat(an):   # Eray's hard setting (the line would be held at the speaker anyway: say it as the fact it is)
        return _sonuc("olmadi", "sessiz saatler açık: söylenmedi (Eray'ın ayarı)")
    from core.mind import speak_timing

    if speak_timing.zaman_of(k) == "sakin":   # her choice: wait for a calm moment (a hand holds it; `speak_timing`)
        return speak_timing.hold(k, an)
    out = seslendir(k, an)
    if out.get("durum") == "yapildi":
        speak_timing.drop("yerine şimdi başka bir söz söyledin")   # a line she still held is superseded by this one
        speak_timing.note_spoken(k.soz)
    return out


def seslendir(k: Any, an: Any) -> dict:
    """Her line, voiced now (an immediate `soyle`, or a held one at its calm moment): VoiceGate, speaker, and what the line
    carries (a wish proposed, a thing shown, a job told). Re-checks the conversation rule and her quiet hours."""
    from core.mind import initiative, self_loop

    if float(initiative.last_chat_at() or 0.0) > float(an.t):
        _log(f"soz birakildi: Eray bakis sirasinda konustu (an={getattr(an, 'id', '')}, soz={str(k.soz)[:60]!r})")
        return _sonuc("olmadi", "Eray sen düşünürken konuştu; sözün sohbetin içinde kalırdı")
    if not self_loop.acilis_tamam() and float(an.since_chat) >= 1e8:
        return _sonuc("olmadi", "açılış selamın henüz bitmemişti")
    if _sessiz_saat(an):
        return _sonuc("olmadi", "sessiz saatler açık: söylenmedi (Eray'ın ayarı)")
    from core import inner_monologue

    # The basis of a living line is the picture she actually saw: for a scene moment that is the post-flip frame taken
    # at `t_kare`, not the (pre-flip) 1 Hz frame at the moment's own time (that made the watcher "see" a 100 % change
    # and rewrite a line about the very scene she described).
    t_kare = float(getattr(an, "t_kare", 0.0) or 0.0)
    res = inner_monologue.say_own(k.soz, intent=SOZ_NIYETI, composed_at=float(an.t),
                                  **({"picture_at": t_kare} if t_kare > 0 else {}))
    if not res.spoken:
        if str(res.reason).startswith("tekrar:"):
            # The repeat guard's refusal as a plain fact for her next look: the line never reached Eray, and WHICH of
            # her own lines it was too like (her next snapshot adds how long ago she said it).
            out = _sonuc("olmadi", "söz Eray'a ulaşmadı: son söylediklerine fazla benziyordu ("
                         + str(res.reason)[len("tekrar:"):].strip() + ")")
            if getattr(res, "matched", ""):
                out["benzedigi"] = {"soz": str(res.matched)[:160], "at": float(getattr(res, "matched_at", 0.0) or 0.0)}
            return out
        return _sonuc("olmadi", res.reason or "söz çıkmadı")
    if k.oneri:
        try:
            from core.mind import will

            will.propose(k.oneri, soz=res.text)   # his answer reaches the wish (accept / refuse / negotiate)
        except (ImportError, OSError, ValueError, TypeError):
            _swallowed()
    if k.gosterilen:
        try:
            from core.mind import interests, will

            if interests.gosterildi(k.gosterilen, res.text):   # his reaction is read back from what follows
                wid = interests.istek_of(k.gosterilen)
                if wid and wid != k.oneri:   # her wish to show it meets his answer (accept / put off / refuse)
                    will.propose(wid, soz=res.text)
        except (ImportError, OSError, ValueError, TypeError):
            _swallowed()
    if k.anlatilan:
        try:
            from core.task_engine import hooks

            for mid in k.anlatilan:
                hooks.mark_told(str(mid))
        except ImportError:
            _swallowed()
    _rahatla(an)
    initiative.note_callout_unanswered()   # she waits for his answer; unanswered it turns into "unheeded"
    return _sonuc("yapildi", "söyledin")


def _jest(k: Any, an: Any) -> dict:
    from core.mind import initiative

    ok, neden = initiative.play_gesture(k.jest)
    return _sonuc("yapildi" if ok else "olmadi", neden)


def _sayfada_red() -> dict | None:
    """Body-bound acts are not on offer while her body is shown in a page (never recorded as done)."""
    from core.mind import self_loop

    yer = self_loop.sayfada()
    if yer:
        return _sonuc("olmadi", "bedenin şu an " + ("bilgisayardaki" if yer == "web" else "telefondaki")
                      + " sayfada; masaüstünde değilsin")
    return None


def _git(k: Any, an: Any) -> dict:
    from core.mind import body_fiils, initiative

    red = _sayfada_red()
    if red is not None:
        return red

    if k.nereye in body_fiils.FIILLER:
        ok, neden = body_fiils.yap(k.nereye)
    elif k.nereye in body_fiils.UZAY_FIILLERI:   # sense of space: out of his way / the middle / beside his window / chase
        ok, neden = body_fiils.uzay_yap(k.nereye)
    elif k.nereye == "gez":
        ok, neden = initiative.roam()
    else:
        ok, neden = initiative.walk_to(k.nereye, "kendi_karari")
    return _sonuc("basladi" if ok else "olmadi", neden)


def _izle(k: Any, an: Any) -> dict:
    from perception import watch_activity

    red = _sayfada_red()
    if red is not None:
        return red

    ok, neden = watch_activity.basla(an.eray_etkinlik)
    return _sonuc("basladi" if ok else "olmadi", neden)


@contextlib.contextmanager
def _iz_kutusu(k: Any, an: Any):
    """A clean provenance box for one act on the life loop's own thread (restored afterwards). A look whose snapshot carried
    outside content (a page she read, a job report, heard words: `An.dis_icerik`) traces that text into it, as `_tutma`
    honours the same stamp: a job started from this look hands the trace on (`provenance.handoff`), so a target that only
    came from that text is not "covered by her own goal" later but goes to the judge. `kapsam=False`: the trace is
    kept without tainting the whole mission. A stamp without a text (unknown) is traced as unreadable content (fail closed)."""
    from core.turn import provenance

    onceki = provenance.box()
    provenance.begin_turn(provenance.lucy(str(getattr(k, "neden", "") or getattr(k, "arac", "") or "yaşam")[:200]))
    try:
        if bool(getattr(an, "dis_icerik", True)):
            metin = str(getattr(an, "dis_metin", "") or "")
            if metin.strip():
                provenance.note_content("yasam_dis_icerik", metin, kapsam=False)
            else:
                provenance.note_opaque("yasam_dis_icerik")
        yield
    finally:
        provenance.adopt(onceki)


def _is(k: Any, an: Any) -> dict:
    from core.mind import autonomy

    if k.is_eylem == "birak":
        ok, neden = autonomy.drop_page(k.sayfa, k.neden or "kendi kararım")
        return _sonuc("yapildi" if ok else "olmadi", neden)
    if _butce_bitti():
        return _sonuc("olmadi", _butce_nedeni())
    with _iz_kutusu(k, an):
        ok, neden = autonomy.own_goal(k.sayfa, k.yazi, olcut=k.olcut, ilk_adim=k.ilk_adim)
    return _sonuc("basladi" if ok else "olmadi", neden)


def _butce_bitti() -> bool:
    """Her own work's budget (the day's, or her own share of it) is spent: one source, the gateway."""
    try:
        from core import llm_gateway

        return bool(llm_gateway.own_work_paused())
    except (ImportError, AttributeError):
        _swallowed()
        return False


def _butce_nedeni() -> str:
    """The true reason her own work is paused (ADR-069; a fact for her snapshot, she words it): the monthly safety
    ceiling passed (her whole mind pauses), or her monthly own-work pool is spent. Never "tomorrow": the day's $3 is
    only economy mode, it does not stop her own work."""
    try:
        from core import llm_gateway

        from core import metrics

        per = metrics.period()
        donem = per is not None and per["durum"] == "surer"
        if llm_gateway.over_ceiling():
            if donem:
                return ("bu dönemin (haftanın) parası bitti; dönem bitene kadar kendi işlerin duruyor. Aklın ve "
                        "Eray'la konuşman sürer")
            return "aylık güvenlik tavanı aşıldı; ay dönene kadar arka plandaki her şey, kendi işlerin de duruyor"
        _kalan, _havuz, gun = llm_gateway.own_work_pool()
        if donem:
            return (f"bu dönemde kendi işlerine ayrılan pay bitti; dönem bitince (kalan {gun} gün) yeniden dolar. "
                    "Eray'ın istediği işler bundan etkilenmez")
        return (f"bu ayın kendi işleri havuzu bitti; ay dönünce yeniden dolar (ayın bitmesine {gun} gün var). "
                "Eray'ın istediği işler bundan etkilenmez")
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
        return "kendi işlerinin aylık bütçesi bitti"


def _not(k: Any, an: Any) -> dict:
    from core.mind import notebook

    bolum = k.bolum
    if not bolum:
        bolum = "yaptim" if any(p.get("kimlik") == notebook.kimlik(k.sayfa) for p in notebook.sayfalar()) else "neden"
    sonuc = notebook.yaz(k.sayfa, **{bolum: k.yazi})
    return _sonuc("yapildi" if sonuc.startswith("DEFTERE YAZILDI") else "olmadi", sonuc)


_OKU_UZANTI = frozenset({".md", ".txt", ".py", ".json", ".csv", ".log", ".yaml", ".yml", ".html", ".js", ".ps1"})
_OKU_MAX = 4000          # engineering: what one reading puts in her snapshot (characters)
_OKU_DOSYA_MAX = 400_000  # engineering: a bigger file is not read whole for a glance


def _alan_oku(ad: str) -> tuple[str, str]:
    """(text, "") or ("", honest reason): a text file or a folder listing inside her own space only."""
    from core import own_space

    kok = own_space.root()
    if kok is None:
        return "", "kendi alanın yok"
    p = (kok / ad.replace("\\", "/").lstrip("/")).resolve()
    if not own_space._inside(p) or not p.exists():
        return "", f"kendi alanında «{ad}» yok"
    if p.is_dir():
        rows = []
        for c in sorted(p.iterdir(), key=lambda x: x.name.lower())[:60]:
            try:
                rows.append(f"{c.name}/" if c.is_dir() else f"{c.name} ({c.stat().st_size} bayt)")
            except OSError:
                continue
        return ("Klasörün içi: " + (", ".join(rows) if rows else "boş")), ""
    if p.suffix.lower() not in _OKU_UZANTI or p.stat().st_size > _OKU_DOSYA_MAX:
        return "", "bu dosya göz atılıp okunacak türde değil"
    text = p.read_text(encoding="utf-8", errors="replace")
    text = text if len(text) <= _OKU_MAX else text[:_OKU_MAX - 1] + "…"
    from core.mind import own_writes

    fark = own_writes.changed_fact(p)   # she can see that her own page changed since she wrote it
    return (f"{text}\n\n[{fark}]" if fark else text), ""


def _web_oku(ne: str, ad: str) -> tuple[str, str]:
    """One web page (its first section) or one search (titles, snippets, addresses): the same tools the chat brain
    uses (`tools/web`), no model call. The text is shown to her as data (quarantine), never as instructions."""
    from tools import web

    if ne == "ara":
        rows = web.search_results(ad, max_results=6)
        if not rows:
            return "", "arama bir sonuç getirmedi"
        return "\n".join(f"- {r['title']} — {r['snippet'][:200]} — {r['href']}" for r in rows)[:_OKU_MAX], ""
    if not ad.lower().startswith(("http://", "https://")):
        return "", "web için bir adres (https://…) gerekiyor"
    doc = web.read_document(ad)
    if doc.hata or doc.engel_sinifi == "eray_gerekir":
        return "", f"sayfa okunamadı ({doc.hata or 'engel var'})"
    govde = "\n".join(str(b) for b in (doc.bolumler or [])[:1])
    text = (f"{doc.baslik}\n" if doc.baslik else "") + govde
    return (text if len(text) <= _OKU_MAX else text[:_OKU_MAX - 1] + "…"), ""


def _ilgi(k: Any, an: Any) -> dict:
    from core.mind import interests

    a = k.alan or {}
    kirli = bool(getattr(an, "dis_icerik", True))   # written on a look that carried outside content: marked on the record
    if k.is_eylem == "kapat":
        ok, neden = interests.kapat(a.get("id", ""), a.get("neden") or k.neden, kirli=kirli)
    else:
        ok, neden = interests.merak(a.get("ne", ""), a.get("neden", ""), a.get("kaynak", ""), kirli=kirli)
    return _sonuc("yapildi" if ok else "olmadi", neden)


def _sey(k: Any, an: Any) -> dict:
    from core.mind import interests

    a = k.alan or {}
    kirli = bool(getattr(an, "dis_icerik", True))
    if k.is_eylem == "yaz":
        ok, neden = interests.yaz(a.get("baslik", ""), a.get("icerik", ""), a.get("neden") or k.neden,
                                  merak_id=a.get("merak", ""), yer=a.get("yer", ""), kirli=kirli)
    else:
        ok, neden = interests.karar(a.get("id", ""), k.is_eylem == "tut", a.get("neden") or k.neden,
                                    onem=a.get("onem", "orta"), kirli=kirli)
    return _sonuc("yapildi" if ok else "olmadi", neden)


def _oku(k: Any, an: Any) -> dict:
    from core.mind import self_loop

    ad = str(k.sayfa or "").strip()
    try:
        if k.bolum == "defter":
            from core.mind import notebook

            text = notebook.oku(ad)
            if text.startswith(("DEFTERDE YOK", "DEFTER OKUNAMADI")):
                return _sonuc("olmadi", text[:200])
        elif k.bolum in ("web", "ara"):
            text, neden = _web_oku(k.bolum, ad)
            if not text:
                return _sonuc("olmadi", neden)
        else:
            text, neden = _alan_oku(ad)
            if not text:
                return _sonuc("olmadi", neden)
    except (OSError, ValueError, TypeError, ImportError) as exc:
        _swallowed()
        return _sonuc("olmadi", f"okunamadı ({type(exc).__name__})")
    self_loop.okundu(k.bolum, ad, text)
    return _sonuc("yapildi", "")


def _gunluk(k: Any, an: Any) -> dict:
    from core.mind import diary

    ok, neden = diary.yaz(k.bolum or "bugun")
    return _sonuc("yapildi" if ok else "olmadi", neden)


def _giy(k: Any, an: Any) -> dict:
    """`giy`: she puts on another outfit from her wardrobe (`core/wardrobe`, the single authority). Never an act of the
    body shell: every view reloads the model; "done" only when a view reported it loaded (else `olmadi` + the reason)."""
    from core import wardrobe

    ad = str(getattr(k, "kiyafet", "") or (getattr(k, "alan", None) or {}).get("kiyafet") or "").strip()
    if not ad:
        return _sonuc("olmadi", "hangi kıyafeti giyeceğini söylemedin")
    res = wardrobe.request(ad, "kendi", wardrobe.WAIT_TOOL_SN)
    if res.get("durum") in ("degisti", "zaten"):
        return _sonuc("yapildi", wardrobe.say(res))
    return _sonuc("basladi" if res.get("durum") == "bekliyor" else "olmadi", wardrobe.say(res))


def _tutma(k: Any, an: Any) -> dict:
    """Her holds (`core/mind/rapport`), decided by her own look: drop one with her reason (recorded as "kendi kararı") or
    write her own. Her own goal is the authority here, so it applies when the look's snapshot carried nothing from outside
    (`An.dis_icerik` False: no page she read, no job report, no heard words); otherwise rapport quarantines it (stored, not
    shown) and she is told so. Never an answer to Eray, so no addressee check (review W1 S4)."""
    from core.mind import rapport

    a = k.alan or {}
    kirli = bool(getattr(an, "dis_icerik", True))
    if k.is_eylem == "birak":
        ok, ne = rapport.drop_hold(a.get("id", ""), a.get("neden") or k.neden, tainted=kirli, kendi_karari=True)
    else:
        ok, ne = rapport.write_own(a.get("soz", ""), tainted=kirli)
    return _sonuc("yapildi" if ok else "olmadi", ne if not ok else ("bıraktın" if k.is_eylem == "birak" else "tuttun"))


_EL_KISA = 200   # engineering: her own hand's result up to this long comes back inline; longer rides her next snapshot


def _el(k: Any, an: Any) -> dict:
    """`el`: one hand of the registry channel `yasam`. Four checks, in order: (1) a hand of that channel with a static,
    harmless effect class (read / browse, or a write to her OWN store); (2) a write to her own store only on a look that
    carried no outside content (the `tutma` rule); (3) the red-line gate for her own goal must say `serbest` (no approval
    path here: anything else is a fact back to her); then the tool runs and its result returns as evidence."""
    from core.arac import kayit
    from core.mind import self_loop
    from core.redline import icerik, red_line
    from core.turn import provenance
    from core import tool_result

    ad = str(getattr(k, "arac", "") or "")
    arac = kayit.get(ad) if ad in kayit.adlar("yasam") else None
    if arac is None:
        return _sonuc("olmadi", "böyle bir elin yok")
    etki = arac.etki if isinstance(arac.etki, str) else ""   # an args-dependent class is no hand: the static class decides
    yazma = etki == "yerel_yazma" and arac.olgular.hedef == "lucy_kendi"
    if etki not in ("okuma", "gezinme") and not yazma:
        return _sonuc("olmadi", "bu el yaşam döngünde açık değil")
    if yazma and bool(getattr(an, "dis_icerik", True)):
        return _sonuc("olmadi", "önünde dışarıdan gelen bir şey var: kendi kayıtlarına bu bakışta yazamazsın")
    girdi = {str(a): v for a, v in (getattr(k, "girdi", None) or {}).items() if not str(a).startswith("_")}
    onceki = provenance.box()
    provenance.begin_turn(provenance.lucy(str(getattr(k, "neden", "") or ad)[:200]))   # her own goal, a clean box
    try:
        v = red_line(ad, dict(girdi), provenance.current(), {"tasinan": provenance.moved(), "kutu": provenance.box()})
        if getattr(v, "eylem", "") != "serbest":
            return _sonuc("olmadi", f"{getattr(v, 'eylem', '?')}: {str(getattr(v, 'neden', '') or '')[:180]}")
        sonuc = arac.yurut(dict(girdi), kayit.Baglam())
    finally:
        provenance.adopt(onceki)
    metin = icerik.veri_metni(sonuc).strip()
    durum = "yapildi" if tool_result.classify(metin, ad).ok else "olmadi"
    etiket = (ad + " " + " ".join(f"{a}={str(b)[:30]}" for a, b in list(girdi.items())[:3]))[:80]
    if not arac.kendi_cikti and not yazma:   # outside text (a page, search results): data, never instructions
        if durum != "yapildi":   # the failure class only: a page's text must not ride into her clean `az_once`
            return _sonuc(durum, f"{ad}: sonuç alınamadı ({tool_result.classify(metin, ad).status})")
        self_loop.okundu("el", etiket, metin[:_OKU_MAX], dis=True)
        return _sonuc("yapildi", "")
    if len(metin) > _EL_KISA:   # her own state, longer than a line: it rides her next snapshot as a fact
        self_loop.okundu("el", etiket, metin[:_OKU_MAX], dis=False)
        return _sonuc(durum, "sonucu bir sonraki bakışında önünde")
    return _sonuc(durum, metin)


_YURUTUCU = {"soyle": _soyle, "jest": _jest, "git": _git, "izle": _izle, "is": _is, "not": _not, "oku": _oku,
             "gunluk": _gunluk, "ilgi": _ilgi, "sey": _sey, "giy": _giy, "tutma": _tutma, "el": _el}


def _yayinla(k: Any, out: dict, kaynak: str) -> None:
    try:
        from core import bus

        bus.publish(bus.YASAM_KARAR, v=SURUM, secenek=f"{k.tur}:{getattr(k, 'jest', '') or getattr(k, 'nereye', '') or getattr(k, 'arac', '')}"
                    .rstrip(":"), tur=k.tur, etkinlik="", neden=str(k.neden or "")[:200], kaynak=kaynak,
                    sonuc=out["durum"])
    except (ImportError, AttributeError, ValueError, TypeError):
        _swallowed()


def yurut(k: Any, an: Any) -> dict:
    """Execute one decision once. Unknown kind -> `olmadi`."""
    fn = _YURUTUCU.get(str(getattr(k, "tur", "")))
    if fn is None:
        return _sonuc("olmadi", "bilinmeyen karar")
    out = fn(k, an)
    _yayinla(k, out, (an.olaylar[0] if getattr(an, "olaylar", ()) else ""))
    return out
