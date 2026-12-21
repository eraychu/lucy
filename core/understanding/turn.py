"""Sözün kararı — Anlama'dan (ADR-043 A3a; plan §6C).

Eskiden sesli söz modele varmadan kelime kapılarından geçiyordu: programı kapatma/uyku alt dizeleri, "dur/sus" kalıbı,
"tamam" yutucu, hitap kalıbı, beden komutu kalıbı, veto, hızlı refleks; görev sürerken PAUSE/RESUME/STOP/is_command.
Burada karar ANLAMDAN verilir (kime söylendi, cevap bekliyor mu, ne istiyor). Saf fonksiyonlar + hızlı işin
uygulanması; ses döngüsü yalnız bu kararı uygular. Anlama yoksa karar "cevap ver"dir: beyin sözü kendisi anlar
(kelime yedeği yok).
"""
from __future__ import annotations

from core.jarvis_log import swallowed as _swallowed
from core.understanding.schema import KAPANMA_MIN_CONF, Anlam

OTHER_MIN_CONF = 0.6   # "başkasına söylendi" kararı için en az güven (emin değilse Lucy cevap verir)
CLARIFY_MAX_CONF = 0.7  # A3c: iş isteyen sözde bunun altında ve sorulacak şey varsa iş yapılmaz, Lucy sorar

_MEDIA = {"medya_sonraki": "next", "medya_onceki": "prev", "medya_oynat_duraklat": "play_pause",
          "ses_ac": "volume_up", "ses_kis": "volume_down"}


def _job_targeted(d, running: str = "") -> bool:
    """v11: a beklet/devam_et/oncele aimed at a listed job other than the running one (or an unverifiable id) is job
    control (soul/self_control → hooks.kontrol), not a pause/resume of Lucy's current speech or turn."""
    if d.tur not in ("beklet", "devam_et", "oncele"):
        return False
    return d.tur == "oncele" or d.is_id_gecersiz or (bool(d.is_id) and d.is_id != running)


def _turs(anlam: Anlam, running: str = "") -> set:
    return {d.tur for d in anlam.changes() if not _job_targeted(d, running)}


def resumes_paused(anlam: Anlam | None, paused: bool, running: str = "") -> bool:
    """Paused job resumes only on an explicit, applicable `devam_et` together with unambiguous addressed steering."""
    if not paused or anlam is None or anlam.kime != "lucy":
        return False
    turs = _turs(anlam, running)
    if "devam_et" not in turs:
        return False
    if turs & {"durdur", "beklet", "vazgec", "programi_kapat"}:
        return False
    return bool(getattr(anlam, "yonlendirme", False) is True
                and not anlam.netlestir and not anlam.is_sonucu_sorusu)


def resume_after_add(anlam: Anlam | None, paused: bool, running: str = "") -> bool:
    """An addendum while paused is also an explicit resume: clear pause once the addendum lands on that turn."""
    if not paused or not running or anlam is None or anlam.kime != "lucy":
        return False
    if getattr(anlam, "yonlendirme", False) is not True:
        return False
    if anlam.netlestir or anlam.is_sonucu_sorusu:
        return False
    if _turs(anlam, running) != {"devam_et"}:
        return False
    return decide_interruption(anlam, paused, running) == "ekle"


def holds_playback(anlam: Anlam | None) -> bool:
    """A no-reply verdict can still tell Lucy to stop the clip that was playing."""
    return bool(anlam and anlam.kime == "lucy" and _turs(anlam) & {"durdur", "beklet", "sessizlik"})


def _only_quick(anlam: Anlam) -> bool:
    """Hızlı iş var ve hedefler yalnız onu tekrarlıyor mu (aynı yetenek ailesi)? Model bazen "Spotify'ı aç"ı hem hızlı
    işe hem hedefe yazıyor; başka bir hedef (ör. hava durumu) varsa tam tur gerekir."""
    if not anlam.hizli_eylem:
        return False
    from core.understanding.capabilities import HIZLI_AILE

    fams = {HIZLI_AILE.get(h.ad) for h in anlam.hizli_eylem}
    return all(h.yetenek in fams for h in anlam.hedefler)


def _refusable(anlam: Anlam) -> bool:
    """C3: öfkeli Lucy bu işi reddedebilir mi (`soul/veto_gate.offer`; yapısal, bayrak açık)? Teklif varsa hızlı iş
    beklemez: karar tam beyne gider (yapıp yapmamak Lucy'nin kararı). Duygu okunamazsa teklif yok (hızlı yol aynen)."""
    try:
        from core import claudetest
        from soul import veto_gate

        if claudetest.active():   # Claude test turn: no anger-refusal offer
            return False
        return veto_gate.offer(anlam) is not None
    except (ImportError, OSError, ValueError, TypeError, KeyError):
        _swallowed()
        return False


def _quick_for_her(anlam: Anlam) -> bool:
    """The quick path (no brain turn) needs the model's own reading that the words were said to Lucy (`kime` == "lucy")
    and that the quick action stands alone (`_only_quick`). Field of the understanding only: no word list, no new number."""
    return anlam.kime == "lucy" and _only_quick(anlam)


def _for_someone_else(anlam: Anlam) -> bool:
    return anlam.kime in ("baska", "kendi") and anlam.guven >= OTHER_MIN_CONF


# Activities in which someone besides Lucy hears Eray: teammates on a game's voice chat, the other side of a call.
_COMPANY_ACTIVITIES = ("oyun", "görüşme")


def company() -> bool:
    """A sensed fact, no decision (O1, chat eval 2026-12-14): is someone besides Lucy evidently hearing Eray now? He plays
    a game (teammates on comms) or is in a call (`initiative.work_activity`: the real activity on screen, also while he
    chats with her; the call sense `perception/call_sense` also sees a call whose window is in the background), he
    said someone is with him (`core/presence/company`), or the microphone just heard him talk to someone else (`overheard`, `kime` "baska"). Unreadable ->
    True (fail closed: today's routing, no reply to words of unclear addressee)."""
    try:
        from core.mind import initiative

        if str(initiative.work_activity() or "") in _COMPANY_ACTIVITIES \
                or str(initiative.current_activity() or "") in _COMPANY_ACTIVITIES:
            return True
        from core.presence import company as _company

        if _company.present():   # a call sensed from the audio sessions (window in the background) / a person he named
            return True
        from core.understanding import overheard

        return any(e.get("kime") == "baska" for e in overheard.recent())
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
        return True


def _hers_in_the_room(anlam: Anlam) -> bool:
    """O1 (orchestrator decision 2026-12-14): WHO heard it is separate from WHETHER it needs a reply. With nobody else
    evidently hearing him (`company` False), words the understanding did not read as said to someone else (`kime`
    "belirsiz", or "kendi": muttered in the room she shares with him) are talk in the room with her: they go to HER
    turn, which answers, answers short or writes only tags (silence) as she sees fit (ADR-073). With company (a game, a
    call, a guest) the routing stays as it was: side talk is overheard, never answered. Self-talk that names work
    (a goal, a quick action) stays out: a muttered plan is no request to her hands."""
    if anlam.kime == "kendi" and (anlam.hedefler or anlam.hizli_eylem):
        return False
    return anlam.kime in ("belirsiz", "kendi") and not company()


def held_drop(anlam: Anlam, running: str | None = None) -> bool:
    """Hangi işten vazgeçildiği belli değil mi (kimliksiz vazgec + netleştirme; görev defteri kararı)? Sormak için
    güven eşiği aranmaz (hiçbir iş kapanmaz; emin olunamayan vazgeçme de sorulur), söz Lucy'ye olmalı."""
    from core.mind.commitments import vazgec_targets

    if anlam.kime != "lucy":
        return False
    return vazgec_targets(anlam.durum_degisikligi, running=running, clarifying=bool(anlam.netlestir))[1] == "sor"


def decide_turn(anlam: Anlam | None) -> str:
    """Yeni bir söz: "cevap" | "yok_say" | "geri_bildirim" | "uyu" | "kapan" | "devam" | "netlestir" | "hizli".
    "netlestir": iş isteyen ama emin olunamayan söz ya da YALNIZ hangi işten vazgeçildiği belli olmayan söz (Lucy
    sorar). Açık bir hedef/hızlı iş varsa o yapılır; belirsiz vazgec bekler ve beyin sorar (plan ipucu; tur 7 R7-3)."""
    if anlam is None:
        return "cevap"
    room = _hers_in_the_room(anlam)
    if _for_someone_else(anlam) and not room:
        return "yok_say"
    turs = _turs(anlam)
    if "programi_kapat" in turs:
        return "kapan" if anlam.guven >= KAPANMA_MIN_CONF else "cevap"
    if "uyu" in turs:
        try:
            from core import listening

            listening.note_reason("Eray istedi")   # her mind knows who asked
        except ImportError:
            pass
        return "uyu"
    if "devam_et" in turs and not anlam.hedefler and not anlam.hizli_eylem:
        return "devam"   # kesilen cevabı kaldığı yerden sürdür (yoksa döngü tam tura çevirir)
    if anlam.netlestir and (anlam.hedefler or anlam.hizli_eylem) and anlam.guven < CLARIFY_MAX_CONF:
        return "netlestir"   # anlaşılamayan sözde iş yapılmaz; Lucy sorar (A3c; eskiden kelimeyle STT teyidi)
    if not (anlam.hedefler or anlam.hizli_eylem) and held_drop(anlam):
        # Hangi işten vazgeçildiği belli değil — vazgec bekler (core/turn/interruption.apply_changes); soru Eray'a
        # hedefli netleştirmeyle aynı kapıdan gider. Kimlikli vazgec ilgisiz bir netleştirmeyle soruya dönmez.
        return "netlestir"
    if _asks_body(anlam):
        # He asked for a body act (sit / lie / stand, a `beden` clip, a `git` walk): her own hand for it is a tag in her FULL
        # reply (`[anim:]`, `[yuru:]`), so the turn is never a quick action, a status line or "feedback" (those cannot carry
        # the tag: the request would be dropped silently). The other changes of the same turn (`sus`) are applied by the
        # understanding as before; the reflex quick items of the same words (volume, media...) run silently after her reply
        # (`dialog_loop._late_verdict`). Rollback (`beden.anlama_oynatir`): the old routing. Remove with that setting.
        return "cevap"
    if anlam.hizli_eylem:
        # The quick path is for words the understanding says were for HER (2026-12-08: a call-side "Efendim?" read as
        # kime=belirsiz + tekrarla replayed her whole last line). An unclear addressee goes to a full turn, where her own
        # mind sees the whole context (overheard sentences included) and repeats, answers or stays quiet.
        # C3: a refusal offer also sends the quick action to the brain.
        return "hizli" if _quick_for_her(anlam) and not _refusable(anlam) else "cevap"
    if not anlam.hedefler and _unmet_job_control(anlam):
        return "cevap"   # a job control that did not happen is never a silent "feedback": Lucy picks it up or says so
    if not anlam.cevap_gerekir and not anlam.hedefler and not room:
        return "geri_bildirim"
    return "cevap"


def _asks_body(anlam) -> bool:
    """A body request for her own tags (`gesture.asks_body`: sit / lie / stand, a `beden` clip, a `git` walk; off with the
    rollback switch)."""
    try:
        from core.mind import gesture

        return gesture.asks_body(anlam)
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
        return False


def posture_with_quick(anlam: Anlam | None) -> bool:
    """A body request that came with REFLEX quick items (volume, media, an app...): `decide_turn` sends the turn to her full
    reply, so those items are run silently after it (`dialog_loop._late_verdict`), not lost with the quick lane. The `beden` /
    `git` items are her tags' (`gesture.folded_item`), nothing to run."""
    try:
        from core.mind import gesture

        reflex = [h for h in (anlam.hizli_eylem if anlam is not None else ()) if h.ad != "tekrarla" and not gesture.folded_item(h)]
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
        return False
    return anlam is not None and anlam.kime == "lucy" and _asks_body(anlam) and bool(reflex)


def _unmet_job_control(anlam) -> bool:
    try:
        from core.turn.interruption import unmet_controls

        return bool(unmet_controls(anlam))
    except (ImportError, AttributeError, KeyError, TypeError, ValueError):
        _swallowed()
        return False


def decide_interruption(anlam: Anlam | None, paused: bool, running: str = "") -> str:
    """Görev/cevap sürerken araya giren söz: "surdur" | "durdur" | "duraklat" | "devam" | "ekle" | "hizli" |
    "yeni_istek" | "durum" | "kapan". `running`: süren işin defterdeki kimliği ("" → yalnız konuşuyordu). "kapan": Eray
    programı kapatıyor (yeni sözdeki eşikle) — döngü işi durdurur, sonra çıkar (tur 8 N5; eskiden durum yanıtıyla
    kayboluyordu). "ekle" (CT1 B5): söz yeni bir iş istiyor ama şu anki işi bırakmıyor — iş sürer, istek ona eklenir;
    yeni hedef eski işi iptal etmez (ADR-049: vazgeç yalnız açık vazgeçtir). "yeni_istek" yalnız "onu bırak, şunu yap"
    (durdur/vazgeç + hedef) ve öfkeli Lucy'nin konuşurken ret teklifi olan hızlı işidir; ayrıca süren iş yokken bir beden
    isteği (`gesture.asks_body`: kendi etiketiyle yapılır; süren iş varsa "ekle"). Hızlı iş sonucu boşsa "yapıldı" sayılmaz
    (`quick_done`).

    Anlam yoksa (anlama zaman aşımı / geçersiz çıktı) "durum": anlaşılamayan söz süren işi kesmez, yeni tur da
    açmaz; Lucy durumu söyler. Açık bir "dur" ancak anlamadan gelir. Vazgeçme yalnız kimlikle (tur 7): süren işin
    kimliği ya da kimliksiz/doğrulanamayan vazgec (başka iş anılmadı) ya da belirsiz vazgec → süren iş durur; YALNIZ
    başka bir açık işin kimliği → o iş kapanır, süren iş durmaz."""
    if anlam is None:
        return "durum"
    if _for_someone_else(anlam):
        return "surdur"
    turs = _turs(anlam, running)
    if "programi_kapat" in turs and anlam.guven >= KAPANMA_MIN_CONF:
        return "kapan"
    from core.mind.commitments import vazgec_targets

    vz = [d for d in anlam.changes() if d.tur == "vazgec"]
    ids, kip = vazgec_targets(vz, running=running, clarifying=bool(anlam.netlestir))
    drops_current = bool(vz) and (kip == "sor" or not ids or (bool(running) and running in ids))
    if "durdur" in turs or drops_current:
        # "onu bırak, YouTube'u aç": eski iş bırakılır VE yeni istek yapılır (yalnız durdurmak isteği kaybederdi).
        return "yeni_istek" if anlam.hedefler else "durdur"
    if "beklet" in turs:
        return "duraklat"
    if (running and getattr(anlam, "yonlendirme", False) is True and anlam.kime == "lucy"
            and not anlam.netlestir and not anlam.is_sonucu_sorusu):
        return "ekle"
    if "devam_et" in turs:
        return "devam" if paused else "surdur"
    if _asks_body(anlam):
        # A body request said while she talks or works is NOT a quick item: her own tag is the only hand for it (`gesture.asks_body`),
        # and `run_quick` skips the folded `beden` / `git` items, so "hizli" would drop the words (no act, no reply, counted as done).
        # Her mind gets the words: added to the running job, or (nothing running) a turn of its own that cuts the line she was saying.
        # The reflex items of the same words still run (`posture_with_quick`, `dialog_loop._late_verdict`). Rollback: the old routing.
        return "ekle" if running else "yeni_istek"
    if _quick_for_her(anlam):
        # C3: ret teklifi varsa karar beyne gider — yalnız Lucy konuşurken (süren bir iş yoksa); Eray'ın süren işi
        # Lucy'nin öfkesi yüzünden kesilmez, hızlı iş o zaman eskisi gibi yapılır.
        # CT1: ekten ÖNCE — yalnız hızlı iş (hedef onu tekrarlıyor) anında yapılır ve süren iş sürer; beyin turuna
        # eklemek onu gereksiz yere geciktirirdi. Hızlı iş + başka bir hedef → aşağıda "ekle".
        return "yeni_istek" if not running and _refusable(anlam) else "hizli"
    if repeat_only(anlam):
        # "Efendim?" / "ne dedin?" with an unclear addressee (a quick path that did not apply, see above): there is nothing to
        # join or to re-run (the repeat is of her LAST line, which a replayed turn would only duplicate), and her speech is not
        # cut for it. A status line (her own call, may be silent) and the loop's unanswered-note rule keep the words from
        # vanishing (review T6 S5).
        return "durum"
    if anlam.hedefler or anlam.hizli_eylem:
        # A quick action that did not take the quick path (`kime` not "lucy": unclear addressee) is added to the running
        # turn like a goal: her mind reads the words in context and decides; the request is not lost, nothing runs blind.
        # It reaches the running job as words of UNCLEAR addressee, not as "Eray added this" (`turn_control._add_to_turn`,
        # `addenda` kaynak "belirsiz").
        # CT1 B5 (ADR-049): yeni hedef eski işi iptal ETMEZ — ilgili ya da ilgisiz, süren işe/cevaplanan söze eklenir
        # ("not al sonra bunu", "bir de Opera'yı kapat"). İşi bırakmak yalnız açık durdur/vazgeçle (yukarıda).
        return "ekle"
    if not anlam.cevap_gerekir:
        return "surdur"
    return "durum"


# Quick-path app opening (T6): no app list. Opened only when the OS index has ONE clear installed candidate for the
# name (tools/apps.py); paths, URLs, protocol URIs and executables never take the quick path (brain turn + red line).
# `mind/dialog_loop` falls back to a full turn on this phrase (string contract; a structured flag belongs to its owner).
TAM_TUR_NOTU = "hızlı yolun güvenli listesinde değil"


def _quick_app(name: str) -> bool:
    """True when the quick path may open `name` itself: a plain app name with one clear installed candidate."""
    from tools import apps, local

    nesne = " ".join(str(name or "").split())
    if not nesne or local._path_like(nesne) or apps.uri_scheme(nesne) or apps.executable_target(nesne):
        return False
    if local._browser_key(nesne):
        return True
    return apps.clear_choice(apps.resolve(nesne)) is not None


def quick_done(done: list[dict]) -> bool:
    """Did the quick actions of an interjection really happen? Every result ok AND at least one: an empty result (everything was
    skipped: `tekrarla`, a folded `beden` / `git` item) is nothing done, never "done" (`all([])` is True; the words must not vanish)."""
    return bool(done) and all(d.get("ok") for d in done)


def repeat_only(anlam: Anlam | None) -> bool:
    """Words that only ask her to say it again (`tekrarla` items and no goal): a reflex of the loop, which `run_quick` skips on
    purpose. An interjection with only this is neither "done" by `quick_done` (nothing ran) nor a goal to add to the running job."""
    return bool(anlam is not None and anlam.hizli_eylem and not anlam.hedefler and all(h.ad == "tekrarla" for h in anlam.hizli_eylem))


def run_quick(anlam: Anlam) -> list[dict]:
    """Hızlı işleri uygular; her biri doğrulanmış sonuçla döner: {ad, nesne, ok, sonuc}."""
    from core import tool_result
    from core.mind import gesture

    out: list[dict] = []
    for h in anlam.hizli_eylem:
        if h.ad == "tekrarla":
            continue   # son cevabı ses döngüsü aynen söyler (geçmişe o erişir)
        if gesture.folded_item(h):
            continue   # her own tags do `beden` / `git` (a fact of the request: `gesture.note_body_request`); remove with beden.anlama_oynatir
        res, ok = "", False
        try:
            if h.ad in _MEDIA:
                from tools import local

                res = str(local.media_control(_MEDIA[h.ad]))
                ok = tool_result.is_ok(res, "media_control")
            elif h.ad == "uygulama_ac":
                if not _quick_app(h.nesne):
                    res = f"'{h.nesne}' {TAM_TUR_NOTU}: tek açık kurulu uygulama adayı yok (tam tur adayları görür)"
                else:
                    from tools import local

                    res = str(local.open_target(" ".join(str(h.nesne).split())))
                    ok = tool_result.is_ok(res, "open_target")
            elif h.ad == "git":
                # §2.16: doğrudan istek gezinmeyle aynı yoldan yürür; geri çevirme yalnız iç sebeple (initiative).
                from core.mind import initiative

                ok, res = initiative.move_on_request(h.nesne, ciddi=bool(getattr(anlam, "ciddi", False)))
            elif h.ad == "beden":
                import jarvis_bridge

                sent = jarvis_bridge.send_action(h.nesne, {}, source="user")
                if sent:
                    from core.mind import gesture

                    gesture.note_fast_body(h.nesne)   # C5 G1: the reply's same [anim] does not repeat it
                    res, ok = f"beden hareketi gönderildi: {h.nesne}", True
                else:   # the body refused: the verified result says so (the ledger has the reason)
                    res, ok = f"beden hareketi yapılamadı: {h.nesne} ({getattr(sent, 'reason', '') or 'beden kabul etmedi'})", False
        except Exception as exc:  # noqa: BLE001 — iş yapılamadıysa dürüstçe başarısız sayılır
            _swallowed()
            res, ok = f"{type(exc).__name__}: {exc}", False
        out.append({"ad": h.ad, "nesne": h.nesne, "ok": ok, "sonuc": res[:160]})
    return out


def run_quick_late(anlam: Anlam, since: float) -> list[dict]:
    """The quick actions of a turn whose understanding arrived only AFTER her chat line began (nothing applied them: the 3 s
    speak wait was missed, or the turn was typed). She already spoke, so this is silent: same actions, same verified results
    as `run_quick`, minus what would speak or repeat: `tekrarla` (replays her last line), a body gesture her reply's own
    `[anim]` already played this exchange (`gesture.played_this_turn`), a walk that started since `since` (her own
    `[yuru:]` word is bound in the same reply). Every failure is also a fact for her next turn (action ledger, "yaptım
    DEME" + the reason): she may have promised it in the line she already said."""
    import dataclasses

    from core.mind import action_ledger, gesture, initiative

    # (Rollback path for `beden` / `git`: `run_quick` skips them while her tags are her hand. Remove with beden.anlama_oynatir.)
    keep = []
    for h in anlam.hizli_eylem:
        if h.ad == "tekrarla":
            continue
        if h.ad == "beden" and gesture.played_this_turn(h.nesne):
            continue
        if h.ad == "git" and float(initiative.son_yuruyus().get("at") or 0.0) >= since:
            continue
        keep.append(h)
    if not keep:
        return []
    done = run_quick(dataclasses.replace(anlam, hizli_eylem=tuple(keep)))
    for d in done:
        if not d["ok"]:
            action_ledger.refused(f"{d['ad']} {d['nesne']}".strip(), d["sonuc"])
    return done
