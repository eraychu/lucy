"""Anlama kapısı (ADR-043): söz arka planda anlaşılır, davranış değişiklikleri uygulanır, duygu işlenir; araya
giren söz kararı, süren işi durdurma, netleştirme sorusu, durma tepkisi ve yalnız-değişiklik karşılığı. Ses ve
yazılı yol AYNI kapıdan geçer.

`mind/dialog_loop.py`'den BİREBİR taşındı (Task 0, 2026-11-20; B grubu, ast.dump eşitliği doğrulandı).
"""
import threading
import time

from core.jarvis_log import swallowed as _swallowed
from core.mind import acquaintance as _acquaintance   # C6: imported at start so the book hears Lucy's lines (bus)
from core.live_voice import speak_live_event
from core.nervous_system.frontend_bridge import send_chat, set_chat_hold
from core.turn import interruption as _interruption
from mind.bg_events import _say


# Değişikliklerin uygulanması ve vazgeç hedefi (görev defteri kimliğiyle): core/turn/interruption.py (tur 7).
_APPLIED = _interruption.APPLIED   # aynı sözün yeniden anlaşılma kaydı (tek sözlük)
_apply_changes = _interruption.apply_changes


_FELT = {"text": "", "at": 0.0}


def _lat_mark(name: str) -> None:
    """Measurement only (latency record of the current turn); never raises."""
    try:
        from core import latency
        latency.mark_once(name)
    except Exception:  # noqa: BLE001
        _swallowed()


def _claudetest_turn(text, what: str) -> bool:
    """Claude test turn (`core/claudetest`, dev channel flag for exactly this text): the personality step is skipped."""
    from core import claudetest
    if not claudetest.active(text):
        return False
    claudetest.note(what)
    return True


def _apply_feelings(anlam, text):
    """A3c: Eray'ın Lucy'ye tutumu (Anlama) duygu motoruna TEK kapıdan işlenir (eskiden mood kelime sözlükleri).
    Başkasına söylenen söz Lucy'yi kırmaz/sevindirmez. Aynı söz kısa sürede ikinci kez anlaşılırsa (araya giren söz
    yeni tura döndüğünde) duygu iki kez sayılmaz."""
    if anlam is None or anlam.kime != "lucy":
        return
    if _claudetest_turn(text, "feelings (affect/repair/jealousy)"):
        return
    now = time.monotonic()
    if _FELT["text"] == text and now - _FELT["at"] < 20.0:
        return
    _FELT.update(text=text, at=now)
    try:
        from soul import mood, repair_loop
        from soul.affect import AffectEvent, appraise, preferred_other
        tutum = _own_stance(anlam, text)   # F6: only this turn's own stance (a carried-over one is dropped, logged)
        before = mood.emotion_axes()
        appraise(AffectEvent(kind="utterance", text=text, meta={"tutum": tutum, "ton": anlam.ton,
                                                                       "guven": anlam.guven}))
        repair_loop.after_user_message(text, before=before, signals=tutum)
        preferred_other(tutum, anlam.guven)   # CT1 B2: kıskançlık ilişkiden, onarımdan sonra (güvenle ölçekli)
        _log_feelings(anlam, before, mood.emotion_axes(), tutum)
        from core import emotion_sync
        emotion_sync.push()
    except Exception:  # noqa: BLE001 — duygu işlenemezse sohbet yine sürer
        _swallowed()


_AXIS_TR = {"anger": "öfke", "hurt": "kırgınlık", "playful": "neşe", "flustered": "utanma", "energy": "enerji"}


def _own_stance(anlam, text) -> tuple:
    """F6 (live-2): the stance is this turn's own. A stance whose quote (`Tutum.kanit`) is not in this utterance was
    carried over from an earlier turn by the model (an insult re-applied to neutral requests pushed anger to 1.00);
    it is dropped and logged as a warning so a model failure stays visible."""
    try:
        own, dropped = anlam.stance_for(text)
    except AttributeError:   # an Anlam-like object without v13 (tests, old callers): its stance as given
        return tuple(getattr(anlam, "tutum", ()) or ())
    if dropped:
        try:
            from core.system_log import system_log

            system_log("warning", "duygu", "tutum bu sözde geçmiyor, uygulanmadı: " + ", ".join(
                f"{t.tur} {t.siddet:.1f} «{t.kanit[:40]}»" for t in dropped) + f" | söz: {str(text)[:60]}",
                echo_console=False)
        except (ImportError, OSError, TypeError, ValueError):
            _swallowed()
    return own


def _log_feelings(anlam, before: dict, after: dict, tutum=None) -> None:
    """L2: one line per Lucy-addressed utterance showing the stance applied and the axes it moved. A missing `tutum`
    field (the model skipped it) is a warning, not silence; an empty stance is debug only. `tutum`: the stance actually
    applied (F6; default the Anlam's own)."""
    try:
        from core.system_log import system_log

        stance = ", ".join(f"{t.tur} {t.siddet:.1f}" for t in (anlam.tutum if tutum is None else tutum))
        if not stance:
            if "tutum" not in (anlam.ham or {}):
                system_log("warning", "duygu", f"anlama tutum alanını yazmadı | ton: {anlam.ton or '-'}",
                           echo_console=False)
            else:
                system_log("debug", "duygu", f"tutum yok | ton: {anlam.ton or '-'}", echo_console=False)
            return
        moved = [f"{tr} {float(before.get(k) or 0):.2f}→{float(after.get(k) or 0):.2f}" for k, tr in _AXIS_TR.items()
                 if abs(float(after.get(k) or 0) - float(before.get(k) or 0)) >= 0.005]
        system_log("info", "duygu", f"tutum: {stance} | {', '.join(moved) or 'eksen değişmedi'}", echo_console=False)
    except (ImportError, OSError, TypeError, ValueError, AttributeError):
        _swallowed()


def _apply_will(anlam, text, heard_at=None):
    """Adım 3 (irade): Eray'ın sözü Lucy'nin açık bir önerisine cevapsa (Anlama `oneri_cevabi`, kanıt alıntısı kelime
    sınırında ve güven eşiğinde) `core/mind/will` durumu ilerler (kabul / ertelendi / müzakere). Kanıtsız söz hiçbir
    şeyi değiştirmez; kabul hiçbir işi başlatmaz (öneri yalnız sözdür). Ses ve yazılı yol aynı kapıdan. `heard_at`:
    sözün duyulduğu an — Lucy'nin bu söze verdiği cevabın tavır etiketi ile önceki bir cevabın bayat etiketi ayrılır."""
    if _claudetest_turn(text, "will (proposal answer)"):
        return
    try:
        from core.mind import will
        will.handle_understanding(anlam, text, heard_at=heard_at)
    except (ImportError, OSError, KeyError, TypeError, ValueError):
        _swallowed()


def _redirect_mission(box, text):
    """Transfer his own words once, after checking competing controls and the addressee."""
    from core.task_engine import hooks

    meaning = box.get("anlam")
    target = getattr(meaning, "duzelt_is_id", "")
    if (not target or "job_update" in box or meaning.kime != "lucy" or meaning.netlestir
            or meaning.yonlendirme or box.get("gorev_cevabi") or meaning.hizli_eylem
            or any(c.tur in ("vazgec", "durdur", "beklet", "devam_et", "oncele") for c in meaning.changes())
            or _claudetest_turn(text, "mission correction")):
        return
    box["job_update"] = f"{target} için düzeltme iletilemedi. Hedef değişmiş sayılmaz."
    if hooks.redirect_job(target, text):
        box["job_update"] = f"{target} düzeltmeyi aldı. Yeni sonucun gerçekleştiği henüz doğrulanmadı."


def _answer_missions(anlam):
    """Step 5 T9: Eray's understood answer to a background mission's open question (pending, `details.mission_id`)
    goes to that mission (`hooks.take_answers`; meaning only, ADR-043). Returns the answered mission ids."""
    try:
        from core.task_engine import hooks
        return hooks.take_answers(anlam)
    except (ImportError, AttributeError, KeyError, TypeError, ValueError):
        _swallowed()
        return []


def _note_acquaintance(anlam, text, applied, heard_at):
    """C6 T1: the understood utterance goes to the acquaintance book (evidence of Eray's reaction to Lucy's own lines;
    `core/mind/acquaintance`). Runs after the reply event is set, so the reply never waits; a hook error never touches
    the understanding result. Memory append only (debounced save)."""
    if anlam is None or _claudetest_turn(text, "acquaintance book"):
        return
    try:
        _acquaintance.note_eray_turn(anlam, text, list(applied or []), heard_at=heard_at)
    except (AttributeError, KeyError, OSError, RuntimeError, TypeError, ValueError):
        _swallowed()


def _note_company(anlam, text) -> None:
    """Keep who Eray says is with him ("Almyra sesli konuşuyor bu arada"; `core/presence/company`): a fact for the next
    turns. After the understanding was released (the first import of `core.presence` is slow and must not hold the reply)."""
    try:
        from core import claudetest

        if anlam is not None and not claudetest.active(text):   # a developer test command is no one beside him
            from core.presence import company

            company.note(anlam, text)
    except Exception:  # noqa: BLE001 — never breaks the turn
        _swallowed()


def _attach_verdict(box) -> None:
    """`prompt.lean` on: the box carries the turn's one `TurnVerdict` (every reader of the understanding takes its deadline,
    decided kind and late flag from it). Off: nothing is added and every reader keeps its own wait."""
    try:
        from core.turn import lean_context

        if lean_context.enabled():
            from core.turn import verdict

            box["verdict"] = verdict.TurnVerdict(box)
    except Exception:  # noqa: BLE001 - never breaks the turn: the box stays as before (readers fall back to their waits)
        _swallowed()


def _start_understanding(text, hints=None, running=None, *, typed=False):
    """Sözü arka planda anla; davranış değişikliklerini gelir gelmez uygula. Kutu: {"ev": Event, "anlam": Anlam|None}.
    `hints`: anlamaya giden ek sinyaller (ör. {"duyma": "düşük güven"}; A3c; araya giren sözde `lucy_su_an`).
    `running`: söz araya girdiyse süren işin defter kimliği ("" → yalnız konuşuyordu; None → boşta;
    `core/turn/interruption.apply_changes`). `applied`: gerçekten uygulananlar."""
    from core.understanding import turn_facts

    # Freeze the input before starting either worker. Playback mode and a later
    # input arriving on another channel cannot change this utterance's source.
    kaynak = "yazi" if typed or not turn_facts._spoken(text) else "voice"
    box = {"ev": threading.Event(), "anlam": None, "applied": [], "gorev_cevabi": [],
           "input_source": kaynak, "started_at": time.monotonic()}
    if kaynak == "voice" and hints and isinstance(hints.get("ses_duzeyi"), str) and hints["ses_duzeyi"]:
        box["ses_duzeyi"] = hints["ses_duzeyi"]
    _attach_verdict(box)   # lean (slice 4): the turn's ONE verdict (core/turn/verdict.py): one clock, one kind, one late flag
    from core import claudetest
    if claudetest.active(text):   # Claude test turn: understanding knows it is a developer test command
        hints = {**(hints or {}), "claudetest": claudetest.PROMPT_LINE}
    heard_at = time.time()   # söz damgası: bu söze verilen cevabın etiketi bundan sonra yazılır (irade)
    try:   # her posture-act record belongs to the exchange that starts HERE, before the understanding writes its hold (M2)
        from core.mind import gesture
        gesture.begin_exchange()
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()

    def _run():
        try:
            from core import understanding
            anlam = understanding.understand(text, source=kaynak, hints=hints)
            box["understood_at"] = time.monotonic()
            if box.get("abandoned"):
                return  # The interruption has no consumer. Do not apply a late command to a different job.
            box["anlam"] = anlam
            if anlam is not None:   # its reading of misheard words reaches the brain turn as a fact (turn_facts)
                line = turn_facts.note(text, anlam, spoken=kaynak == "voice")
                if kaynak == "voice" and isinstance(line, str) and line:
                    box["hearing_line"] = line
                if not claudetest.active(text):   # a developer test command is no overheard conversation
                    from core.understanding import overheard   # words not said to her stay as a fact she heard
                    overheard.remember(overheard.note(text, anlam, spoken=kaynak == "voice"), anlam)   # side table (12-13)
            _lat_mark("anlam_model_done")   # measurement only: the model call returned (latency record, 6e)
            if anlam is not None:
                box["applied"] = _apply_changes(anlam, text, running=running)
                try:   # a `beden` clip / `git` walk he asked for is her tags' to do: kept as a fact with his words (gesture.body_request_line)
                    from core.mind import gesture as _gest
                    _gest.note_body_request(anlam, text)
                except (ImportError, AttributeError, TypeError, ValueError):
                    _swallowed()
                box["gorev_cevabi"] = _answer_missions(anlam)
                if getattr(anlam, "duzelt_is_id", ""):
                    _redirect_mission(box, text)
                _apply_feelings(anlam, text)
                box["feelings_checked_at"] = time.monotonic()
                _apply_will(anlam, text, heard_at)
        except Exception:  # noqa: BLE001 — anlama yoksa karar "cevap ver" (beyin anlar); kelime yedeği yok
            _swallowed()
        finally:
            _lat_mark("anlam_done")   # measurement only: the box is released (model + applying its changes)
            box["settled_at"] = time.monotonic()
            box["ev"].set()
        _note_acquaintance(box["anlam"], text, box["applied"], heard_at)   # C6: after ev, off the reply path
        _note_company(box["anlam"], text)   # lean slice 3: who Eray says is with him, off the reply path too

    threading.Thread(target=_run, name="anlama", daemon=True).start()
    return box


def _understand_now(text, timeout=8.0):
    box = _start_understanding(text)
    box["ev"].wait(timeout)
    return box["anlam"]


def _understand_interruption(text, user_text, status, paused, worker=None, hearing=None, voice_level=None):
    """Görev/cevap sürerken araya giren söz — ses ve yazılı yol AYNI (tur 7; kelime kapısı yok). Süren iş görev
    defterindedir: kesilen turun (`worker` iş parçacığı) KENDİ işi (`lane.turn_task`; tur 8 N1 — arka plan işi değil).
    Anlama onu acik_isler'de "şu an çalışıyor" diye görür, vazgeç kimlikle uygulanır
    (`core/turn/interruption.apply_changes`), karar `decide_interruption`. Dönüş: (kutu, karar); kutu["running"],
    kutu["key"] (CT1 B5: anlama BAŞLARKEN kesilen turun kimliği — beyin anlama sürerken biterse ek yine o tura yazılır
    ve tur sonunda alınır; `_add_to_turn`)."""
    from core.understanding.turn import decide_interruption
    from core.turn import lane as _lane
    running = _turn_running(worker)
    # Tur kimliği anlama iş parçacığı başlamadan alınır: yük altında beyin anlama sürerken turu kapatırsa kimlik
    # silinir; geç alınan "" kimlik eki "birleşik" yapıp biten işin cevabını atıyordu (Y1 bekçi, yarış testi).
    key = _lane.turn_task(worker) if worker is not None else ""
    hints = _interruption.doing_now(user_text, status, running, paused=paused)
    if hearing:   # CT1 B4 N2: tetiksiz kısık söz "yankı olabilir" bilgisiyle gider; karar Anlama'nın
        hints["duyma"] = hearing
    if voice_level:
        hints["ses_duzeyi"] = voice_level
    box = _start_understanding(text, hints=hints, running=running)
    box["running"] = running
    box["key"] = key
    box["paused"] = bool(paused)
    # A live job must not resume with a stale action just because its decision
    # took longer than the chat wait. Use the same budget as the pending request.
    from core import llm_gateway
    wait_s = max(8.0, llm_gateway.timeout_for("understand") + 0.5) if running else 8.0
    if not box["ev"].wait(wait_s) and box.get("anlam") is None:
        box["abandoned"] = True
    # CT1 final N1: söz iş açılmadan geldiyse iş anlama sürerken başlamış olabilir — karar ve durdurma TAZE süren işle
    # (eskiden "onu boşver" kimliksiz durduruyordu: iş "durduruldu" ama nedeni yazılmıyordu).
    if worker is not None:
        box["key"] = box["key"] or _lane.turn_task(worker)
        if not running:
            running = box["running"] = _turn_running(worker)
    act = decide_interruption(box["anlam"], paused, running)
    _log_interruption(act, box["anlam"], paused, running, box["key"])
    from core.understanding.turn import pause_with_add, resume_after_add
    box["pause_with_add"] = act == "duraklat" and pause_with_add(box["anlam"], running)
    box["resume_after_add"] = resume_after_add(box["anlam"], paused, running)
    return box, act


def _log_interruption(act, anlam, paused, running, key):
    """Sanitized interruption decision + pause state for diagnosis: never the uttered text or its meaning."""
    try:
        from core.system_log import system_log

        steering = bool(anlam is not None and getattr(anlam, "kime", "") == "lucy"
                        and getattr(anlam, "yonlendirme", False) is True and not getattr(anlam, "netlestir", ""))
        system_log("info", "anlama",
                   f"araya giren söz kararı: karar={act} | duraklatılmış={bool(paused)} | "
                   f"yönlendirme={str(steering).lower()} | süren={running or '-'} | "
                   f"tur_kimliği={key or '-'}", echo_console=False)
    except (ImportError, OSError, TypeError, ValueError, AttributeError):
        _swallowed()


def _turn_running(worker=None):
    """Kesilen turun süren işinin defter kimliği (`worker` iş parçacığının kullanıcı turu) ya da ""."""
    from core.mind import commitments
    from core.turn import lane as _lane
    return commitments.running_id(_lane.turn_task(worker) if worker is not None else None)


def _stop_task(cancel_event, box_i, neden=""):
    """Araya giren söz süren işi durdurdu: iptal + defterde iş ŞİMDİ "durduruldu" (işçi uzun bir araçta takılı kalsa da;
    tur 8 N4 — boşta kimliksiz "boşver o işi" bu işi hedefler, ilgisiz eski işi değil). `neden` (CT1 B5): defterde
    işin neden durduğu (Eray'ın sözüyle); Lucy sonra olmayan bir sebep uydurmaz. Kutudaki süren iş anlama başlarken
    yoksa (iş anlama sürerken başladı) turun kimliğinden TAZE bakılır. Önce defter, sonra iptal: işçi iptali görüp
    turu kapatmadan iş nedeniyle "durduruldu" olur (geç dönen iptal nedeni korur)."""
    try:
        from core.mind import commitments
        box_i = box_i or {}
        running = str(box_i.get("running") or "")
        if not running and box_i.get("key"):
            running = commitments.running_id(box_i["key"])
        commitments.stop(running, neden=neden)
    finally:
        cancel_event.set()   # defter yazılamasa da iş HER ZAMAN durur


def _add_to_turn(said, user_text, box_i, worker, turn_box, kaynak="ara"):
    """CT1 B5 (ADR-049): araya giren söz yeni bir iş istiyor ama süren işi bırakmıyor (`decide_interruption` "ekle";
    karar Anlama'dan). Ses ve yazılı yol aynı yardımcıdan geçer.
    - Kesilen tur defterde kimlikli bir araç turuysa (anlama başlarken ya da şimdi) söz o turun ek kutusuna girer
      (`core/turn/addenda`; beyin her ajan turunun başında okur): iş SÜRER (duraklatılmışsa duraklatılmış kalır). İş
      hâlâ çalışıyorsa (anlamadan SONRA taze bakılır) defterde işe yazılır (`commitments.extend`). Beyin anlama
      sürerken bittiyse ek tur sonunda alınır (`_leftover_addenda`) — biten işin cevabı atılmaz, iş baştan başlamaz.
    - Turun hiç defter işi yoksa turun KENDİ anlamına bakılır: iş isteği ya da anlam henüz gelmedi (spekülatif tur;
      kayıttaki vaka) → iki söz BİRLEŞİK yeni tur olur (yeniden anlaşılır); salt sohbet → yeni söz kendi turunda.
    Dönüş: ("ek", tur kimliği, işin kimliği ya da "") | ("birlesik", birleşik söz, "") | ("ayri", söz, "")."""
    from core.mind import commitments
    from core.turn import addenda, chat_escape, lane
    box_i = box_i or {}
    key = box_i.get("key") or (lane.turn_task(worker) if worker is not None else "")
    mine = box_i.get("anlam")   # the interjection's own understanding (None: unknown)
    # Words whose addressee the understanding left unclear (a quick action that did not take the quick path, or goals said to
    # nobody in particular) are not "Eray added this": they reach the job as words of unclear addressee, add nothing to his
    # request or authority and no ledger line (T10-2). Only the interrupting-word source ("ara"); an approval answer is his.
    # `foreign_words`: the ONE rule (typed / phone text is always hers: only SPOKEN words can be of unclear addressee; SF5).
    unclear = kaynak == "ara" and chat_escape.foreign_words(mine, said)
    if key:
        running = commitments.running_id(key)
        # Adım 4 Görev 8: sözün anlaşılan aileleri koşan turun kapsamına girer (`provenance.extend`; kapsam denetimi).
        # Anlam yoksa/okunamazsa aile verilmez: turun var olan aileleri korunur (denetim boşalmaz).
        try:
            from core.understanding.capabilities import plan_for
            _plan = plan_for(mine)
            _aileler = tuple(_plan.families) if _plan is not None and _plan.lane != "chat" else ()
        except (ImportError, AttributeError, KeyError, TypeError, ValueError):
            _aileler = ()
        steering = (getattr(mine, "yonlendirme", False) is True and mine.kime == "lucy"
                    and not mine.netlestir and not mine.is_sonucu_sorusu and not unclear)
        addenda.push(key, said, "belirsiz" if unclear else kaynak, aileler=() if unclear else _aileler,
                     steering=steering)
        if running and not unclear:
            commitments.extend(running, said)
        return "ek", key, running
    anlam = turn_box.get("anlam") if turn_box is not None and turn_box["ev"].is_set() else None
    if unclear:
        # Words of unclear addressee are never joined to his (W2-4b MF-2; the T6b MF1 rule of `_leftover_addenda`): a joined text
        # is re-understood as HIS words and would carry the stranger's goal / address under his authority. A quick action
        # (volume, media, app) joined to the original request would also re-run it (her first answer again, review S5). The words
        # get their own, gated turn instead (carrying their own understanding: demoted in the tool lane), where her mind decides.
        return "ayri", said, ""
    if anlam is None or anlam.hedefler or anlam.hizli_eylem:
        return "birlesik", _join_texts(user_text, said), ""
    return "ayri", said, ""


def _join_texts(*parts) -> str:
    """Several of his texts as ONE new text (a combined turn, leftover addenda, a queued next turn). A joined text was never
    popped from the input queue, so `remote_input.channel_of` would give it the LAST input's door ("ses" after a spoken
    addition): an HTTP / phone command joined with a spoken word would run as his own voice and escape the http door's
    core-write block. The joined text is registered under the STRICTEST door of its parts (http > qt > ses)."""
    from core.turn import provenance
    from perception import remote_input

    texts = [" ".join(str(p or "").split()) for p in parts]
    joined = " ".join(t for t in texts if t)
    doors = [remote_input.channel_of(t) for t in texts if t]
    door = "ses"
    for d in doors:
        door = provenance.stricter(door, d)   # the one door order lives in `provenance`
    if len(doors) > 1 and door != "ses":
        remote_input._note_channel(joined, door)
    return joined


def _leftover_addenda(added, keep=False, unclear=None):
    """Tur bitti: beynin tüketmediği ekler (son cevaptan sonra geldi) tek söz olarak — sonraki tur olur; kutular
    temizlenir. `added`: (tur kimliği, işin kimliği) çiftleri. Bu turda yapılmayan ek işin defterinden düşer (iş
    "…; ek: …" ile yapıldı görünmesin; ek sonraki turda kendi işi olur). `keep` (CT1 final N2): iş durduruldu ya da
    yeni isteğe geçildi — ek durdurulan işin defterinde KALIR ("devam et"te kaybolmaz). Ek yoksa "".
    `unclear` (T6b MF1): "belirsiz" ekler (kime söylendiği belli olmayan söz) ASLA onun kendi sözleriyle birleşmez ve onun
    yetkisiyle sonraki tur olmaz: verilen listeye ayrı eklenir (çağıran GATED kuyruğa alır, `_queue_unclear`); liste
    verilmezse yalnız `overheard` kaydında kalırlar."""
    from core.mind import commitments
    from core.turn import addenda
    texts = []
    for key, job in added:
        for e in addenda.leftover(key):
            if e.get("kaynak") == "belirsiz":
                if unclear is not None:
                    unclear.append(e["text"])
                continue   # never on his job's ledger line (`_add_to_turn` wrote none), never part of his words
            texts.append(e["text"])
            if job and not keep:
                commitments.unextend(job, e["text"])
    return _join_texts(*texts)


def _queue_unclear(existing, unclear, carried):
    """The leftover words of unclear addressee as the next turn, GATED (T6b MF1): the next turn's loop re-understands them
    ("addressed to her?") before anything runs, so words that were not clearly said to her never take Eray's authority just
    by surviving the turn they were heard in. Only when nothing else is queued (they are never joined with his words: a
    guest's sentence must not borrow his `kime`); otherwise they stay in the `overheard` record only. Returns the next text."""
    if existing or not unclear:
        return existing
    return _queue_next("", _join_texts(*unclear), carried)


def _unanswered_notes(told):
    """Turn is over: settle the "durum" notes of the interjections the live voice handled (`dialog_loop._tell_job`) so that
    nothing he said vanishes (live review 2026-12-08, SHOULD 2). `told`: one dict per interjection, in order
    {"key" (turn key the note went under, "" = nothing was pushed), "text", "aloud" (the live voice answered aloud),
    "box" (its understanding box)}. Every note leaves the box here. What the job read was answered by the job; what the live
    voice said aloud was answered by her; a note NEITHER read nor answered (the live voice stayed silent and the job's last
    agent round / final answer was already past) is returned as (text, box) — the loop makes those the next turn."""
    from core.turn import addenda
    unread = {key: [" ".join(str(e.get("text") or "").split()) for e in addenda.settle_notes(key)]
              for key in {t["key"] for t in told if t.get("key")}}
    out = []
    for t in told:
        text = " ".join(str(t.get("text") or "").split())
        if t.get("key"):
            left = unread.get(t["key"], [])
            if text not in left:
                continue   # the job read it: its answer takes it into account
            left.remove(text)
        if not t.get("aloud") and text:
            if _addressed_understood(t.get("box")) and not _unclear_repeat(t.get("box")):
                # words nobody understood never become a turn (H1, `decide_interruption`); neither does a bare "Efendim?" of
                # unclear addressee (it would replay her last line; the `overheard` record keeps it; T6b Loop)
                out.append((text, t.get("box")))
            else:
                _note_unread(text, t.get("box"))   # …but that they were heard and not read stays a fact (A8, ADR-043)
    return out


def _note_unread(said, box) -> None:
    """Words that came through the microphone while a turn ran, whose understanding is None (timeout / invalid output /
    not arrived) and that the loop therefore dropped: record the FACT that they were heard (verbatim, when, not understood,
    unknown whether meant for her) in the turn facts authority (`core/understanding/turn_facts.note_unread`), so her next
    turn can ask (ADR-043: no action on words nobody understood; Lucy asks). Words the understanding DID read (not for her,
    feedback) are not "not understood" and leave no fact; typed text is no heard speech. The words themselves go nowhere
    else: not a turn, not provenance, not a job's input. Never raises."""
    try:
        if (box or {}).get("anlam") is not None:
            return
        from core.understanding import turn_facts

        if turn_facts._spoken(said):
            turn_facts.note_unread(said)
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()


def _addressed_understood(box) -> bool:
    """Has the understanding of these interjected words ARRIVED, is it not None, and does it read them as addressed to her
    and answerable (`decide_turn` == "cevap")? Only such words may be carried into a next turn: TV / bystander audio or a
    failed understanding must never open a turn with Eray's authority (live review 2026-12-08, H1; the same rule as
    `decide_interruption`: "anlaşılamayan söz … yeni tur da açmaz")."""
    ev = (box or {}).get("ev")
    if ev is None or not ev.is_set() or box.get("anlam") is None:
        return False
    from core.understanding.turn import decide_turn

    return decide_turn(box["anlam"]) == "cevap"


def _unclear_repeat(box) -> bool:
    """Is the interjection only a request to repeat ("Efendim?" / "ne dedin?": the understanding's own `tekrarla`, nothing
    else) whose addressee the understanding left unclear? During her chat answer such words stop nothing and open no turn: a
    turn of their own would cut her speech for a repeat of the line she is saying (`decide_interruption` "durum"; review T6
    S5). They are not lost: the understanding already put them in the `overheard` record, with their addressee."""
    anlam = (box or {}).get("anlam")
    if anlam is None or getattr(anlam, "kime", "lucy") == "lucy" or anlam.hedefler or not anlam.hizli_eylem:
        return False
    return all(h.ad == "tekrarla" for h in anlam.hizli_eylem)


def _queue_next(existing, text, carried, box=None):
    """Next-turn text after adding `text` to what is already queued (`existing`, "" = nothing). One text keeps its already
    understood box (`carried`: not understood twice); two texts are one joined sentence, understood together (as
    `_leftover_addenda` joins leftovers). The carry runs GATED (`carried["gate"]` = the queued text; the loop reads it:
    words that came through the microphone are checked again by the understanding "addressed to her?" before the turn),
    and texts that came in by different doors (`remote_input.channel_of`: spoken / typed in her window / HTTP) are never
    joined — a joined text is unregistered and would take the last input's door, lifting the stricter text to Eray's
    authority: the second one is dropped (a console note). Returns the new next-turn text."""
    text = " ".join(str(text or "").split())
    if not text:
        return existing
    if not existing:
        carried.clear()
        carried["gate"] = text
        if box is not None:
            carried.update(text=text, box=box)
        return text
    from perception import remote_input

    if remote_input.channel_of(text) != remote_input.channel_of(existing):
        print(f"\n[LUCY] Farklı kanaldan gelen söz ayrı turlara karıştırılmaz, bırakıldı: {text}")
        return existing
    joined = _join_texts(existing, text)   # same door: registered under it, never under the last input's
    carried.clear()
    carried["gate"] = joined
    return joined


def _take_understanding(carried, text, hints=None, *, typed=False):
    """Araya giren söz yeni tura döndüyse o sözün ZATEN anlaşılmış kutusu taşınır: yeniden anlaşılmaz, değişiklikleri
    ikinci kez uygulanmaz. Taşınan kutu yoksa (ya da söz farklıysa) söz şimdi anlaşılmaya başlar."""
    box = carried.get("box") if carried.get("text") == text else None
    carried.clear()
    if box is not None:
        return box
    # The keyboard, HTTP and Qt all use the normal understanding + plan path.
    return _start_understanding(text, hints=hints, typed=typed)


def _text_turn_control(anlam, applied, mic_active):
    """Yazılı mod: Anlama kararı gerçekten uygulanır (eskiden "programı kapat/uyu" uygulanmadan "sistem doğruladı"
    deniyordu). ("exit" | "ask" | "turn", uygulananlar). Uyku yazılı modda mikrofon dinlemesini kapatır (klavye açık
    kalır). "ask": netleştirme — Lucy sorar, iş yapılmaz."""
    if anlam is None:
        return "turn", list(applied or [])
    from core.understanding.turn import decide_turn
    kind = decide_turn(anlam)
    if kind == "kapan":
        return "exit", list(applied or [])
    done = list(applied or [])
    if kind == "netlestir":
        return "ask", done   # tur 6 #4: yazılı modda da iş yapılmaz, Lucy sorar (`_ask_clarification`)
    if kind == "uyu":
        mic_active[0] = False
        done.append("uyu (mikrofon dinlemesi kapandı; yazınca ya da 'mikrofonu aç' deyince döner)")
    return "turn", done


def _apply_self_control(text, speaker=None, wait=True):
    """Eray'ın davranış isteğini ANLAYARAK uygular (ADR-043; kelime kalıbı yok). Söz yalnız buysa ve ele alındıysa True.

    wait=False: Anlama arka planda çalışır, değişiklik gelince uygulanır (ek gecikme yok); cevabı Lucy'nin beyni verir.
    wait=True (yazılı mod): Anlama beklenir; söz yalnız bir davranış değişikliğiyse Lucy kendi sözüyle kısa karşılık
    verir (hazır cümle yok) ve tur açılmaz.
    """
    if not wait:
        _start_understanding(text)
        return False
    box = _start_understanding(text)
    box["ev"].wait(8.0)
    return _reply_if_only_change(box["anlam"], text, speaker, applied=box.get("applied"))


def _reply_if_only_change(anlam, text, speaker=None, applied=None):
    """Söz yalnız bir davranış değişikliğiyse (uygulandı) Lucy kendi sözüyle kısa karşılık verir; True = tur açılmaz.
    `applied`: GERÇEKTEN uygulananlar (`_apply_changes` sonucu); uygulanmamış değişiklik doğrulanmış diye söylenmez."""
    if anlam is None:
        return False
    done = list(applied or [])
    only_change = (bool(done) and not anlam.hedefler and not anlam.netlestir and not anlam.hizli_eylem
                   and not any(b.sorusu for b in anlam.bekleyen_sorular))
    if not only_change:
        return False
    try:   # a sit / lie / stand request needs her full reply (her tag is the only hand for it): "otur ve sus" is not a short line
        from core.mind import gesture
        if gesture.asks_posture(anlam):
            return False
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
    # Y1 §2.16 (söz = eylem): gezinme davetinin gerçek sonucu bu yolda da görünsün — gitmediyse gideceğini söylemesin.
    try:
        from core.mind import initiative
        beden = " ".join(x for x in (initiative.davet_satiri(), initiative.yuruyus_satiri()) if x)
    except (ImportError, AttributeError, KeyError, TypeError, ValueError):   # okunamazsa satır yok, karşılık var
        _swallowed()
        beden = ""
    try:
        from core.live_voice import generate_live_reaction
        line = generate_live_reaction(
            f"Eray şunu dedi: «{text}». Anlamı: {anlam.anlam}. Uyguladığın değişiklik (sistem doğruladı): "
            f"{', '.join(done)}." + (f" Bedeninin durumu (sistem doğruladı): {beden}" if beden else "")
            + " Kendi sözünle kısa ve doğal karşılık ver; susman istendiyse çok kısa ol ya da "
            "yalnız [SESSIZ] yaz.", fallback="")
    except Exception:  # noqa: BLE001 — cümle üretilemezse susar (hazır cümle yok)
        line = ""
    if line:
        print(f"\nLUCY > {line}")
        send_chat("assistant", line)
        _keep_in_history(text, line, anlam)
        if speaker is not None:
            try:
                speaker.speak(line, block=False, interrupt=False)
            except Exception:
                _swallowed()
    set_chat_hold(15, turn="lucy")   # Lucy'nin sözü (zemini tutmaz)
    return True


def _door_of_words(text) -> str:
    """The door the words came in by ("ses" | "qt" | "http"). An unreadable registry answers "http": it never upgrades a
    request to Eray's own channel (same rule as `provenance._kanal_of`)."""
    try:
        from perception import remote_input

        return remote_input.channel_of(text)
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
        return "http"


def _addressee_fact(anlam) -> str:
    """What the understanding said about WHO the words were for, when it was not clearly her (a fact for her question: Eray's
    answer may turn out to be about something else). Field of the understanding only; "" when it read them as hers."""
    kime = str(getattr(anlam, "kime", "lucy") or "lucy")
    if kime == "lucy":
        return ""
    return ("Bu sözün sana mı başkasına mı söylendiği de belli değildi (anlama katmanı: "
            + {"baska": "başkasına", "kendi": "kendi kendine"}.get(kime, "kime olduğu belirsiz") + "); Eray'ın cevabı "
            "bununla ilgili de olabilir.")


def _keep_in_history(text, line, anlam=None, his_row=True) -> None:
    """A question she ASKED outside the brain's turn is part of the conversation: his words and her line go to the chat
    history like any exchange, so his answer next turn is read with both (chat eval 2026-12-14: the voice gate stops the
    brain before anything is written, so the history skipped the exchange and his "evet sana, 12 demiştim" came with no
    question in front of it). His row: plain when the understanding read the words as his to her, the marked unclear-
    addressee row (`chat_escape.save_unsure`) when it could not tell, none when they were said to someone else; skipped
    when the newest row already holds the same words (the brain wrote them before it stopped). No learning from either."""
    try:
        from core.turn import chat_escape
        from memory.database import get_history, save_message

        if his_row and str(text or "").strip():
            newest = get_history(limit=1)
            if not (newest and newest[-1].get("role") == "user"
                    and str(newest[-1].get("content") or "").strip() == str(text).strip()):
                if anlam is None or not chat_escape.foreign_words(anlam, text):
                    save_message("user", str(text))
                else:
                    ev = threading.Event()
                    ev.set()
                    chat_escape.save_unsure({"ev": ev, "anlam": anlam}, str(text), save_message)
        from core.turn.display import visible
        if words := visible(line):
            save_message("assistant", words)
    except Exception:  # noqa: BLE001 — the history store is foreign (SQLite); the question was still asked
        _swallowed()


def _ask_clarification(anlam, text, speaker=None, note="", said=""):
    """Netleştirme kapısı (ses ve yazılı yol; A3c): iş isteyen ama emin olunamayan söz ya da hangi işten vazgeçildiği
    belli olmayan söz → iş YAPILMAZ, Lucy kendi sözüyle sorar; soru Bekleyen Sorular'a açılır, Eray'ın cevabı bu
    bağlamla anlaşılır. Soru görev defterinde açılır (`commitments.ask`, her zaman TEK soru): iş isteği deftere
    "netleştirme bekliyor" olarak yazılır (cevap o işin devamı); yalnız vazgec bekleten sorunun `istek`i yoktur
    (vazgeçme cümlesi iş değildir). `note`: Lucy'nin bilmesi gereken doğrulanmış durum (ör. süren işi durdurdu).
    `said` (geç yol): bu turda ZATEN söylediği söz; zaten aynı şeyi soruyorsa ikinci soru sormaz ([SESSIZ]) ve açık soru
    onun kendi sözüyle tutulur (Eray iki soru duymaz). Sözün geldiği kapı (ses / yazılı / http) soruyla birlikte defterde
    kalır: cevap turu daha sıkı kapıyla çalışır (provenance.stricter). Dönüş: sorulan cümle."""
    from core.mind import commitments
    from core.understanding.turn import held_drop
    wants_work = bool(anlam.hedefler or anlam.hizli_eylem)
    situation = ("İşi YAPMADIN" if wants_work else
                 "Eray bir işinden vazgeçtiğini söyledi ama hangisi olduğu belli değil; hiçbir işi kapatmadın")
    situation += f". {note}" if note else ""
    fact = _addressee_fact(anlam)
    situation += f" {fact}" if fact else ""
    ask_how = ("Kendi sözünle çok kısa sor." if not said else
               f"Bu turda zaten şunu söyledin: «{said}». O söz Eray'ın cevap verebileceği aynı soruyu zaten soruyorsa ikinci "
               "kez sorma, yalnız [SESSIZ] yaz; sormuyorsa kendi sözünle çok kısa sor.")
    silent = False
    try:
        from core import live_voice
        # keep_silent: an explicit [SESSIZ] stays visible, so a FAILED call (also "") is told apart from her choosing silence
        # (T6b SF2): only the explicit choice leaves her own spoken line as the open question; a failure asks the layer's own.
        raw = live_voice.generate_live_reaction(
            f"Eray şunu dedi ama tam anlaşılamadı: «{text}». Anladığın: {anlam.anlam}. Netleştirmen gereken: "
            f"{anlam.netlestir}. {situation}. {ask_how}", fallback="", keep_silent=True)
        silent = bool(raw) and bool(live_voice._SILENT_RE.search(raw))   # the protocol token, not words
        line = "" if silent else live_voice._voiced(raw)
    except Exception:  # noqa: BLE001 — cümle üretilemezse anlama katmanının sorusu kullanılır (hazır cümle yok)
        line = ""
    quiet = bool(said) and silent   # late path: nothing more to ask; her own spoken line is the open question
    line = said if quiet else (line or anlam.netlestir)
    commitments.ask(text, f"Eray'ın «{text[:80]}» sözü — Lucy sordu: {line[:120]}"
                    + (" (söz kime söylenmişti de belli değildi)" if fact else ""), istek=wants_work,
                    vazgec=held_drop(anlam), kanal=_door_of_words(text))
    if quiet:
        print("\n[LUCY] Netleştirme sorusu zaten söylediği sözde; ikinci kez sorulmadı.")
        return line
    print(f"\nLUCY (NETLEŞTİRME) > {line}")
    send_chat("assistant", line)
    _keep_in_history(text, line, anlam, his_row=not said)
    if speaker is not None:
        # She already spoke this turn (`said`): the question must not cut that clip. While it plays `_say(interrupt=False)`
        # parks the line (the ledger / pending question are already open) and the loop speaks it once she is quiet (MF2).
        _say(speaker, line, "netleştirme", interrupt=not said)
    return line


def _after_stop(anlam, text, speaker):
    """Araya giren söz süren işi durdurdu (decide_interruption "durdur"; ses ve yazılı yol). Hangi işten vazgeçildiği
    belli değilse (kimliksiz vazgec + netleştirme) "hangi iş?" sorusu (tek soru) sorulur; Lucy durduğunu ve soruyu tek
    sözle söyler. Değilse kısa durma tepkisi. Dönüş: "asked" | "stopped"."""
    from core.understanding.turn import decide_turn
    if anlam is not None and decide_turn(anlam) == "netlestir":
        _ask_clarification(anlam, text, speaker, note="Şu an yaptığın işi de durdurdun")
        return "asked"
    if speaker is None:
        print("\n[LUCY] Görev durduruldu.")
    else:
        speak_live_event(speaker, "Eray durmanı istedi, konuşmayı/işlemi hemen kestin.", "Durdum.", cache_key="stopped")
    return "stopped"


def _interruption_change_reply(anlam, text, speaker, applied):
    """Lucy bir iş yaparken Eray defterdeki BAŞKA bir işten vazgeçti (kimliğiyle); süren iş durmaz, tur normal
    cevaplanır — Lucy doğrulanmış kapanışı kendi sözüyle söyler (durum yanıtı yapmadığını söylemesin diye kapanışı
    bilmez). Kapanan iş yoksa False (durum yanıtı)."""
    if anlam is None or not applied or not any(ch.tur == "vazgec" for ch in anlam.changes()):
        return False
    return _reply_if_only_change(anlam, text, speaker, applied=applied)
