"""Arka plan bildirimleri ve ertelenen söz: hatırlatmalar, arka plan onayları, iş sonuçları, işçi notları, izleme
yorumları (`_drain_bg_events`) ve sohbet cevabının tek konuşma kapısı (`_say`; söylenemeyen söz kaybolmaz).

`mind/dialog_loop.py`'den BİREBİR taşındı (Task 0, 2026-11-20; B grubu, ast.dump eşitliği doğrulandı).
"""
import queue
import threading
import time
from collections import deque

from core.jarvis_log import swallowed as _swallowed
from mind.approval import _approval_followup
from mind.intent_patterns import _norm


# Eray konuşurken hazır olan bildirimler kaybolmasın diye bekletilir: (konuşulacak_parçalar, hatırlatma_alert_idleri)
_DEFERRED_SPEECH = []
# Eray yokken gelen iş sonuçları: o dönünce söylenir (Dilim 0; vizyon §7 "bildirim sistemi gibi davranmaz"). YALNIZ bayrak
# `donus_raporu.v1` kapalıyken (eski yol); açıkken sonuçlar yokluk günlüğüne gider (`core/presence/absence`, S4.4):
# dönüşte toptan okuma yok, önemliler `seslenme` dürtüsüyle doğal akışta söylenir, rutinler sorulursa.
_HELD_NOTES: list = []
# Mühendislik: yokluk günlüğüne yazılan iş sonucunun özet sınırı (dosya/istem şişmesin).
_ABSENCE_OZET_SINIRI = 500
# İzleme yorumu bu kadar sn'den eskiyse ekran değişmiş olabilir: söylenmez (2026-11-19: video 27 sn'dir oynarken
# "video yok" dendi).
WATCH_NOTE_MAX_AGE_SEC = 15.0


def _bg_log(msg: str) -> None:
    try:
        from core.system_log import system_log
        system_log("info", "bildirim", msg, echo_console=False)
    except (ImportError, OSError):
        _swallowed()


def _eray_away() -> bool:
    try:
        from core import presence
        return presence.is_away() and not presence.remote_reachable()
    except (ImportError, AttributeError):
        _swallowed()
        return False


def _donus_raporu() -> bool:
    try:
        from core import config
        return bool(config.get("donus_raporu.v1"))
    except (ImportError, KeyError):
        _swallowed()
        return False


def _to_absence(n: dict) -> bool:
    """S4.4: Eray yokken biten iş yokluk günlüğüne `is_sonucu` (başarı yapısal: tamamlandı / hata / iptal). Yazılamazsa
    False → eski bekletme (sonuç kaybolmaz)."""
    status = str(n.get("status") or "")
    title = str(n.get("title") or "").strip() or "arka plan işi"
    if status == "completed":
        ozet, basarili = f"{title}: {n.get('result') or 'bitti'}", True
    elif status == "failed":
        ozet, basarili = f"{title}: hata verdi — {n.get('error') or 'bilinmeyen hata'}", False
    else:
        ozet, basarili = f"{title}: iptal edildi", None
    try:
        from core.presence import absence
        absence.record("is_sonucu", " ".join(ozet.split())[:_ABSENCE_OZET_SINIRI], kanit=[f"durum: {status or '?'}"],
                       ref=str(n.get("id") or ""), basarili=basarili)
        return True
    except (ImportError, OSError, ValueError, TypeError):
        _swallowed()
        return False


def _missed_while_away(al: dict) -> bool:
    """Hatırlatma Eray yokken düştüyse bugünkü yoldan GEÇ hatırlatma olarak söylenir (S4.4; bayrak açıkken)."""
    if not _donus_raporu():
        return False
    try:
        from core.presence import absence
        return absence.fired_while_away(al.get("fired_at"))
    except (ImportError, AttributeError):
        _swallowed()
        return False


def _note_said_to_room(text: str) -> None:
    """C: a reminder was spoken. The absence journal keeps the line until a sign of Eray follows or presence falls to
    `away` (then it becomes a "said but apparently not heard" record for his next confirmed return)."""
    if not _donus_raporu():
        return
    try:
        from core.presence import absence
        absence.note_said(text, kind="hatirlatma")
    except (ImportError, AttributeError, ValueError, TypeError):
        _swallowed()


def _own_job(jarvis, tid: str) -> bool:
    """The task record itself says the job was Lucy's own (its provenance authority is `lucy_hedefi`, set when she
    started it in her own turn). Anything else, or a record that cannot tell, is Eray's: he is told."""
    try:
        for rec in jarvis.tasks.list_tasks():
            if getattr(rec, "id", None) == tid:
                prov = getattr(rec, "provenance", None)
                yetki = prov.get("yetki") if isinstance(prov, dict) else None
                return isinstance(yetki, dict) and yetki.get("kaynak") == "lucy_hedefi"
    except (AttributeError, TypeError):
        _swallowed()
    return False


def _hold_as_news(n: dict, jarvis=None) -> bool:
    """A finished background job of HER OWN whose result is a clear success becomes untold news for her life loop
    (`mind/bg_news`: the `haber` urge rises, she is woken) instead of being spoken at once. Everything else is spoken as
    before 2026-12-05 (fail toward telling Eray): a failure, a cancel, anything Eray asked for as a one-off, a result the
    project's classifier (`tool_result.classify`) does not call ok (`core/tasks` marks a refused red line, an approval
    timeout or "YAPILMADI" as `completed`), a job whose owner the record cannot tell. A repeating job's record does not
    say it repeats (the scheduler passes no marker), so Eray's repeating jobs are spoken too. The reminders Eray asked
    for at a time never come here (alert path). False when her life loop cannot take it: the caller speaks it."""
    try:
        from core import tool_result
        from mind import bg_news
        if str(n.get("status") or "") != "completed" or not tool_result.classify(n.get("result"), "").ok:
            return False
        tid = str(n.get("id") or "")
        if not _own_job(jarvis, tid):
            return False
        return bg_news.note(tid, str(n.get("title") or ""), str(n.get("result") or ""), "done")
    except (ImportError, AttributeError):
        _swallowed()
        return False


def _watch_note_stale(n: dict) -> str:
    """İzleme yorumu artık söylenmemeli mi? Neden ya da ""."""
    created = float(n.get("created_at") or 0.0)
    if created and time.time() - created > WATCH_NOTE_MAX_AGE_SEC:
        return f"bayat ({int(time.time() - created)} sn)"
    try:
        from core.mind import initiative
        if created and initiative.last_chat_at() > created:
            return "Eray o arada konuştu"
    except (ImportError, AttributeError):
        _swallowed()
    return ""


def _refuse_bg_approvals(jarvis, req):
    """Arka plan onayı açıkken konsol kapandı / Ctrl+C (tur 11 R11-2): bu ve bekleyen tüm onaylar reddedilir, görevleri
    iptal edilir; işçiler beklemeden çıkar. Önce iptal, sonra ret (işçi reddi ve iptali birlikte görür)."""
    while req is not None:
        tid, _title, _tool, _args, ev, box = req
        jarvis.tasks.cancel(tid)
        box["approved"] = False
        ev.set()
        req = jarvis.tasks.pop_approval()


def _bg_extra(tid, result) -> None:
    """CT1 (d), ön plandaki onay yoluyla aynı: onay cevabındaki ek hedef (`ApprovalResult.extra`; onay da ret de olsa,
    karar Anlama'dan) koşan arka plan görevinin ek kutusuna girer (`addenda.push(..., kaynak="onay")`; görevin iş
    parçacığı onay sonucuyla birlikte okur, `core/brain_exec._bg_ekleri`) ve defterde o işe yazılır
    (`commitments.extend`; görevin defter işi yoksa yalnız kutu). Durdurmada `extra` boştur."""
    extra = tuple(getattr(result, "extra", ()) or ())
    if not extra:
        return
    from core.mind import commitments
    from core.turn import addenda

    key = addenda.bg_key(tid)
    if not key:
        return
    running = commitments.running_id(key)
    for said in extra:
        addenda.push(key, said, kaynak="onay")
        if running:
            commitments.extend(running, said)
        print(f"\n[LUCY] Arka plan onay cevabındaki ek göreve eklendi: {said}")


_SPEECH_DEFERRED_COUNT = [0]


def _say(speaker, text, where="", interrupt=True):
    """Sohbet cevabı için tek kapı: söylenemezse (Eray konuşuyor) ASLA sessiz kaybolmaz → erteleme
    kuyruğu (`_drain_bg_events` sonra okur) + system.log `speech` kaydı. Röntgen 2026-11-18: refleks,
    veto, eylem onayı, canlı durum ve uyanma yolu `speak()`'in False dönüşünü yok sayıyordu.
    `interrupt=False` (T6b MF2): çalan konuşmayı KESMEZ — konuşuyorsa `speak` False döner ve söz erteleme kuyruğuna gider
    (`_drain_bg_events` sessizlikte okur). Geç netleştirme sorusu böyle gider: cevabının klibini yarıda kesmez."""
    text = str(text or "").strip()
    if not text or speaker is None:
        return False
    ok = speaker.speak(text, block=False) if interrupt else speaker.speak(text, block=False, interrupt=False)
    if ok is False:
        _DEFERRED_SPEECH.append(([text], []))
        _SPEECH_DEFERRED_COUNT[0] += 1
        from core.system_log import system_log  # kendi içinde hata yutar
        system_log("warning", "speech", f"ertelendi ({where or '?'}): {text[:80]}")
    return ok


def _send_phone_chat(text: str) -> None:
    text = str(text or "").strip()
    if not text:
        return
    try:
        import jarvis_bridge
        jarvis_bridge.send_chat("assistant", text)
    except (ImportError, AttributeError, OSError, RuntimeError, ValueError, TypeError):
        _swallowed()


def _speak_worker_notes(speaker, listener, notes):
    """İşçi ajanı bildirimleri: mevcut cevabı ASLA kesme; uygun değilse sıraya al."""
    lines = []
    for n in notes or []:
        txt = str((n or {}).get("spoken") or "").strip()
        if txt:
            lines.append(txt)
    if not lines:
        return
    payload = " ".join(lines)
    if listener is not None and listener.is_user_speaking():
        _DEFERRED_SPEECH.append(([payload], []))
        return
    if speaker is not None and speaker.is_speaking():
        _DEFERRED_SPEECH.append(([payload], []))
        return
    if speaker is None:
        return
    # Arka plan notu sohbet cevabını kesmemeli; konuşma başladıysa düşür ve tekrar dene.
    if speaker.speak(payload, block=False, interrupt=False) is False:
        _DEFERRED_SPEECH.append(([payload], []))
    else:
        _send_phone_chat(payload)


# --- C7: speech rendering off the voice loop -------------------------------------------------------------------
# A background result / reminder becomes speech through an LLM call (`summarize_for_speech` with an instruction).
# With `async_render` (the voice loop) that call runs on this worker; the voice loop keeps listening and a later
# drain only speaks the ready text. One worker keeps the order. Items: (text, watch_note_or_None); a watch comment is
# re-checked for freshness when it is about to be spoken.
_RENDER_Q: queue.Queue = queue.Queue()
_READY: deque = deque()            # (items, ack_ids) rendered, waiting for a free floor
_RENDER_LOCK = threading.Lock()
_RENDER_THREAD: list = [None]
_RENDER_IDLE = threading.Event()   # set when nothing is queued or rendering (tests, diagnostics)
_RENDER_IDLE.set()
_RENDER_INFLIGHT = [0]


def _render_job(jarvis, job) -> str:
    try:
        return str(jarvis.summarize_for_speech(job["content"], instruction=job["instruction"],
                                               fallback=job["fallback"]) or "")
    except Exception:  # noqa: BLE001 — any render failure falls back to the plain line; the result is never lost
        _swallowed()
        return str(job["fallback"] or "")


def _render_batch(jarvis, jobs) -> list:
    return [(_render_job(jarvis, job), job.get("watch")) for job in jobs]


def _render_loop() -> None:
    while True:
        jarvis, jobs, ack_ids = _RENDER_Q.get()
        try:
            _READY.append((_render_batch(jarvis, jobs), list(ack_ids)))
        except Exception:  # noqa: BLE001 — the worker must outlive one bad batch; its reminders are released
            _swallowed()
            scheduler = getattr(jarvis, "scheduler", None)
            if scheduler is not None and ack_ids:
                scheduler.release_alerts(ack_ids)
        finally:
            with _RENDER_LOCK:
                _RENDER_INFLIGHT[0] = max(0, _RENDER_INFLIGHT[0] - 1)
                if not _RENDER_INFLIGHT[0]:
                    _RENDER_IDLE.set()


def _submit_render(jarvis, jobs, ack_ids) -> None:
    with _RENDER_LOCK:
        t = _RENDER_THREAD[0]
        if t is None or not t.is_alive():
            t = threading.Thread(target=_render_loop, name="bg-speech-render", daemon=True)
            t.start()   # RuntimeError here -> the caller renders inline
            _RENDER_THREAD[0] = t
        _RENDER_INFLIGHT[0] += 1
        _RENDER_IDLE.clear()
    _RENDER_Q.put((jarvis, jobs, list(ack_ids)))


def wait_rendered(timeout: float = 5.0) -> bool:
    """Tests/diagnostics: wait until every submitted batch is rendered (engineering timeout)."""
    return _RENDER_IDLE.wait(timeout)


def _accept_rendered(items) -> list:
    """Rendered items -> speakable texts. A watch comment is checked again now (stopped, stale, Eray spoke since);
    one that passes is recorded as made."""
    out = []
    for text, watch in items:
        text = str(text or "").strip()
        if not text:
            continue
        if watch is not None:
            try:
                from core import narration
                if narration.stopped_after(watch.get("created_at")):
                    continue   # Eray stopped the commentary after this one was made (live test 3b)
            except (ImportError, AttributeError):
                _swallowed()
            stale = _watch_note_stale(watch)
            if stale:
                _bg_log(f"izleme yorumu atıldı ({stale}): {str(watch.get('result') or '')[:60]}")
                continue
            try:
                from tools.video import record_comment
                record_comment(watch.get("result") or "")
            except Exception:
                _swallowed()
        out.append(text)
    return out


def _floor_taken() -> bool:
    """Speak-time floor check: Eray holds the floor or a spontaneous line has claimed it -> the ready text waits."""
    try:
        from core.mind import urges
        st = urges.floor_state()
        return st.get("holder") == "eray" or bool(st.get("talep"))
    except (ImportError, AttributeError, KeyError):
        _swallowed()
        return False


# Step 5 T9: the task engine's milestones for Eray's missions (`core/task_engine/hooks.pop_notes`): the instruction
# says what happened; Lucy says it in her own words (the engine text is a status line, not her sentence; ADR-010).
_GOREV_TALIMATI = {
    "done": "Arka planda yürüttüğün «{is}» görevi bitti ve kanıtla doğrulandı. Sonucu Eray'a kendi sözünle, doğal ve "
            "kısaca söyle; kanıtta olmayan bir şey ekleme.",
    "failed": "Arka planda yürüttüğün «{is}» görevi tamamlanamadı. Nedenini Eray'a kendi sözünle, kısaca ve dürüstçe "
              "söyle.",
    "need_input": "Arka planda yürüttüğün «{is}» görevi için Eray'dan bir şey öğrenmen gerekiyor. Soruyu kendi sözünle, "
                  "kısaca sor.",
    # 12-16 long jobs: the job waits on something only Eray can fix (model credit / key); it resumes by itself after.
    "blocked": "Arka planda yürüttüğün «{is}» görevi duruyor ve bekliyor: yalnız Eray'ın düzeltebileceği bir şey var. "
               "Durumu ve neyin gerektiğini kendi sözünle, kısaca ve dürüstçe söyle.",
    # Step 5 backlog review (hooks.review_backlog): the content is her own line, decided by her over all her open
    # work; it is rendered in her voice like any note, nothing is added to it.
    "geri_bakis": "Yarım kalan, bekleyen ve başarısız işlerine baktın ve her biri için kendin karar verdin; içerik, bu "
                  "bakıştan sonra Eray'a söylemek istediğin şey. Onu kendi sözünle, doğal ve kısaca söyle; içerikte "
                  "olmayan bir şey ekleme, bir soru varsa sor.",
}
_GOREV_GELISME = ("Arka planda yürüttüğün «{is}» görevinden bir gelişme var. Eray'a kendi sözünle çok kısaca söyle; "
                  "sohbeti bölüyorsan tek cümle yeter.")


def _mission_jobs(notes) -> list:
    """Mission notes -> render jobs (same path as background-task results; the floor/Eray-speaking checks apply)."""
    jobs = []
    for n in notes or ():
        talimat = _GOREV_TALIMATI.get(n.get("kind"), _GOREV_GELISME).format(**{"is": n.get("is") or "arka plan"})
        jobs.append({"content": n.get("text") or "", "instruction": talimat, "fallback": n.get("text") or ""})
    return jobs


def _pop_mission_notes(speaker) -> list:
    """Mission notes now (empty while the engine is off). Final results are handed to speech here: the desk drops
    them from its untold list (deferral keeps the text; it is not lost if Eray starts talking)."""
    try:
        from core.task_engine import hooks
        notes = hooks.pop_notes()
    except (ImportError, AttributeError):
        _swallowed()
        return []
    for n in notes:
        print(f"\n[GÖREV {n.get('mid')}] {n.get('kind')}: {str(n.get('text') or '')[:200]}\n")
        if n.get("final") or n.get("kind") in ("done", "failed"):
            try:
                hooks.mark_told(n.get("mid") or "")
            except (AttributeError, OSError, ValueError, TypeError):
                _swallowed()
        if n.get("kind") == "geri_bakis":   # her review line is handed to speech: told / asked, on record
            try:
                hooks.review_told(n)
            except (AttributeError, OSError, ValueError, TypeError):
                _swallowed()
    return notes if speaker is not None else []


def _ask_mission_approval(speaker, listener) -> bool:
    """Step 5 MM5: the task engine's open approval question (ApprovalBroker: one per channel, the job named) is asked
    in Lucy's own voice through the same consent conversation as background approvals (ADR-043: meaning + evidence).
    No reply / not understood -> no answer (the job keeps that work waiting, F12); a "dur" stops the job. True when a
    question was asked."""
    try:
        from core.task_engine import hooks
        q = hooks.open_approval("ses")
    except (ImportError, AttributeError):
        _swallowed()
        return False
    if not q or speaker is None or listener is None:
        return False
    from types import SimpleNamespace

    from core.mind import pending
    from core.turn.tool_guard import OnayIstegi
    from mind import approval

    pq = pending.get(str(q.get("soru_id") or ""))
    neden = str(((pq.details if pq is not None else None) or {}).get("neden") or "")
    karar = SimpleNamespace(ne=str(q.get("ne") or ""), neden=neden, eylem="onay", cizgi=None)
    is_adi = str(q.get("is_adi") or "")
    print(f"\n[GÖREV ONAYI - {q.get('mission_id')} ({is_adi})] {q.get('ne')}")
    res = approval.converse(speaker, listener, str(q.get("arac") or ""), OnayIstegi({}, karar),
                            prefix=f"«{is_adi}» işi için. " if is_adi else "", request=is_adi)
    print(f"ERAY (GÖREV ONAYI) > {'izin' if res else 'yapılmadı'} | {getattr(res, 'note', '')}")
    _approval_followup(res)   # "sus" etc. are applied; the job itself is stopped by answer_approval
    cevapsiz = not res and not getattr(res, "reply", "") and not getattr(res, "stop", False)
    try:
        hooks.answer_approval(str(q.get("soru_id") or ""), None if cevapsiz else res)
    except (AttributeError, OSError, ValueError, TypeError):
        _swallowed()
    return True


def _drain_bg_events(jarvis, speaker=None, listener=None, ask_answer=None, async_render=False):
    if not hasattr(jarvis, "tasks"):
        return
    # Konuşma sürerken bildirimleri TÜKETME: aksi halde worker notu cevabı keser
    # veya kuyruktan düşer. Önce konuşma durumunu kontrol et, sonra tüket.
    if speaker is not None and speaker.is_speaking():
        return
    if listener is not None and listener.is_user_speaking():
        return  # Eray konuşuyor; bildirimler sonra okunur
    if speaker is not None and _eray_away():
        # Eray yok: hiçbir şey seslendirilmez. Hatırlatmalar/onaylar/işçi notları kuyrukta bekler; iş sonuçları
        # dönüşe saklanır (bayrak açıkken yokluk günlüğüne; S4.4); izleme yorumları (o anın tepkisi) atılır.
        # 2026-11-19: 796 dk yokluğa 11 kez "video yok".
        donus = _donus_raporu()
        for n in jarvis.tasks.pop_notifications():
            if (n.get("title") or "").strip().casefold().startswith("video yorumu"):
                _bg_log(f"izleme yorumu atıldı (Eray yok): {str(n.get('result') or '')[:60]}")
            elif not (donus and _to_absence(n)):
                _HELD_NOTES.append(n)
        return
    # İşçi ajanı bildirimleri: bu kuyruk tüketilmezse kaybolur (deque maxlen).
    try:
        from core import worker_agent
        _notes = worker_agent.pop_completed_notifications()
        if _notes:
            _speak_worker_notes(speaker, listener, _notes)
    except Exception:
        _swallowed()
    scheduler = getattr(jarvis, "scheduler", None)
    spoken_parts = []
    ack_ids = []
    for parts, ids in _DEFERRED_SPEECH:
        spoken_parts.extend(parts)
        ack_ids.extend(ids)
    _DEFERRED_SPEECH.clear()
    while _READY:   # C7: text rendered off the voice loop since the last drain (watch comments re-checked now)
        items, ids = _READY.popleft()
        spoken_parts.extend(_accept_rendered(items))
        ack_ids.extend(ids)
    delivered = False

    def _render(jobs, job_acks):
        # Voice loop: the LLM render goes to the worker and a later drain speaks it; the reminder ids travel with the
        # batch (acked when spoken). Otherwise, or if the worker cannot start, render here as before.
        nonlocal ack_ids
        if not jobs:
            return
        if async_render:
            try:
                _submit_render(jarvis, jobs, job_acks)
                moved = set(job_acks)
                ack_ids = [i for i in ack_ids if i not in moved]
                return
            except RuntimeError:   # thread could not start: render inline, nothing is lost
                _swallowed()
        spoken_parts.extend(_accept_rendered(_render_batch(jarvis, jobs)))

    try:
        alert_jobs, alert_acks = [], []
        if scheduler is not None:
            for al in scheduler.pop_alerts():
                late = bool(al.get("late")) or _missed_while_away(al)   # yokken düştüyse geç hatırlatma (S4.4)
                print(f"\n[HATIRLATMA{' - KAÇIRILMIŞ' if late else ''}] {al['message']}\n")
                if speaker is None:
                    scheduler.ack_alerts([al["id"]])  # yazılı mod: konsola yazıldı = teslim edildi
                    continue
                # Hatırlatma metni bazen modelin kendine yazdığı bir talimattır ("Eray'a şunu söyle");
                # onu aynen okumak yerine Eray'a doğrudan söylenecek cümleye çevir.
                instruction = (
                    "Eray için önceden kurulmuş bir hatırlatmanın zamanı geldi. Aşağıdaki not hatırlatma "
                    "içeriğidir; Eray'a yazılmış bir talimat gibi ('Eray'a şunu söyle') de olabilir. "
                    "Eray'a doğrudan seslenerek hatırlatmayı söyle."
                )
                if late and not _donus_raporu():   # eski yol birebir
                    instruction += " Bu hatırlatma program kapalıyken ya da Eray meşgulken geçti; geciktiğini kısaca belirt."
                elif late:
                    instruction += (" Bu hatırlatma program kapalıyken ya da Eray meşgulken / bilgisayarın başında "
                                    "değilken geçti; geciktiğini kısaca belirt.")
                alert_jobs.append({
                    "content": al["message"],
                    "instruction": instruction,
                    "fallback": (
                        f"Eray, kaçırdığın bir hatırlatma var: {al['message']}" if late
                        else f"Eray, hatırlatma zamanı: {al['message']}"
                    ),
                })
                ack_ids.append(al["id"])   # released by `finally` if anything fails before the batch is handed off
                alert_acks.append(al["id"])
        _render(alert_jobs, alert_acks)   # before the approvals: the render runs while an approval is talked over

        req = jarvis.tasks.pop_approval()
        while req is not None:
            tid, title, tool_name, arguments, ev, box = req
            # M3 (final dalga): konsola ham argüman değil, işin insan dilindeki betimi (`Karar.ne`; yol/içerik yok).
            from mind import approval as _approval_desc
            print(f"\n[ARKA PLAN ONAYI - {tid} ({title})] Araç: {tool_name} | "
                  f"{_approval_desc.describe(tool_name, arguments)}")
            if speaker is not None and listener is not None:
                from mind import approval
                # ADR-043: onay bir konuşma; iş yalnız Eray'ın sözündeki kanıtla yapılır (cevapsız/anlaşılmaz = yapılmaz).
                box["approved"] = approval.converse(speaker, listener, tool_name, arguments,
                                                    prefix=f"Arka plandaki {title} görevi için. ", request=str(title))
                print(f"ERAY (ARKA PLAN ONAYI) > {'izin' if box['approved'] else 'yapılmadı'} | "
                      f"{getattr(box['approved'], 'note', '')}")
                _approval_followup(box["approved"])   # "sus" vb. uygulanır
                if getattr(box["approved"], "stop", False):
                    jarvis.tasks.cancel(tid)   # onay cevabında "dur": arka plan görevi de durur
                else:   # CT1 (d): cevaptaki ek hedef koşan göreve (işçi sürmeden ÖNCE kutuya; ev.set aşağıda)
                    _bg_extra(tid, box["approved"])
            else:   # yazılı mod: cevap tek konsol okuyucusundan (`ask_answer`, R11-1)
                try:
                    ans = (ask_answer or input)("Onaylıyor musun? (e/H): ").strip().lower()
                except (EOFError, KeyboardInterrupt):   # konsol kapandı / Ctrl+C: ret + iptal, işçi bekletilmez (R11-2)
                    _refuse_bg_approvals(jarvis, req)
                    raise
                box["approved"] = ans in ("e", "evet", "y", "yes")
            ev.set()
            req = jarvis.tasks.pop_approval()
        _ask_mission_approval(speaker, listener)   # Step 5 MM5: one open engine-mission question (broker)

        notes = jarvis.tasks.pop_notifications()
        note_jobs = []
        if _HELD_NOTES and speaker is not None:
            notes = _HELD_NOTES + list(notes)   # Eray yokken biten işler: döndü, şimdi söylenir
            _HELD_NOTES.clear()
        for n in notes:
            if n["status"] == "completed":
                msg = f"Arka plan görevi tamamlandı ({n['id']} - {n['title']}): {n['result']}"
            elif n["status"] == "failed":
                msg = f"Arka plan görevi hata verdi ({n['id']} - {n['title']}): {n['error']}"
            else:
                msg = f"Arka plan görevi iptal edildi ({n['id']} - {n['title']})."
            print(f"\n[ARKA PLAN BİLDİRİMİ] {msg}\n")
            if speaker is None:
                continue
            is_watch = (n["title"] or "").strip().casefold().startswith("video yorumu")
            if not is_watch and _hold_as_news(n, jarvis):
                continue   # a routine result is a fact she holds; whether and when she tells it is hers (mind/bg_news)
            if is_watch:
                # Birlikte video izleme yorumları "görev bitti" haberi değil, doğrudan yorum olarak söylenir.
                if n["status"] != "completed" or not (n["result"] or "").strip():
                    continue
                from core import narration
                if narration.stopped_after(n.get("created_at")):
                    continue  # Eray durdurduktan sonra biten eski yorum söylenmez (canlı test 3b)
                stale = _watch_note_stale(n)
                if stale:
                    _bg_log(f"izleme yorumu atıldı ({stale}): {str(n['result'])[:60]}")
                    continue  # ekran o arada değişmiş olabilir: eski gözlem "şimdi" diye söylenmez (Dilim 0)
                if _norm(n["result"]).strip(" .!") in ("sessiz", "sessiz.", "yorum yok"):
                    continue  # video durmuş/değişmemiş: söyleyecek bir şey yok
                # record_comment + the freshness re-check run when the comment is about to be spoken (_accept_rendered)
                instruction = (
                    "Sen Eray'la birlikte video izliyorsun. Aşağıdaki, videoyla ilgili az önce yaptığın yorumun "
                    "metnidir. Bunu görev bitti haberi gibi değil, yanında izleyen bir arkadaş gibi doğrudan, "
                    "araya kısa ve yerinde girerek söyle."
                )
                content = n["result"]
                fallback = None
                note_jobs.append({"content": content, "instruction": instruction, "fallback": fallback, "watch": n})
                continue
            # Talimat ve içerik ayrı verilir; talimat cümlesi sese karışmaz.
            elif n["status"] == "completed":
                instruction = (
                    f"Arka planda yürüttüğün '{n['title']}' işi bitti. Sonucu Eray'a doğal ve samimi şekilde, "
                    "kısaca haber ver."
                )
                content = n["result"]
                fallback = f"{n['title']} işi bitti."
            elif n["status"] == "failed":
                instruction = (
                    f"Arka planda yürüttüğün '{n['title']}' işi takıldı. Bunu Eray'a doğal bir dille, kısaca söyle."
                )
                content = n["error"] or "bilinmeyen hata"
                fallback = f"{n['title']} işi takıldı."
            else:
                instruction = f"Arka planda yürüttüğün '{n['title']}' işi iptal edildi. Eray'a kısaca haber ver."
                content = "iptal edildi"
                fallback = f"{n['title']} işi iptal edildi."
            note_jobs.append({"content": content, "instruction": instruction, "fallback": fallback})
        note_jobs.extend(_mission_jobs(_pop_mission_notes(speaker)))   # Step 5 T9: Eray's engine missions
        _render(note_jobs, [])

        # Hepsini TEK konuşmada söyle: ardışık speak() çağrıları birbirini yarıda keserdi.
        spoken_parts = [p for p in spoken_parts if p and p.strip()]
        if speaker is not None and spoken_parts:
            # Speak-time re-check: Eray started talking, or (voice loop) a spontaneous line claimed the floor.
            if (listener is not None and listener.is_user_speaking()) or (async_render and _floor_taken()):
                # Eray konuşmaya başladı; metinler ve teslim edilmemiş hatırlatmalar sonraki turda söylenir.
                _DEFERRED_SPEECH.append((spoken_parts, ack_ids))
                ack_ids = []
                return
            spoken_text = " ".join(spoken_parts)
            if speaker.speak(spoken_text, block=False, interrupt=False) is False:
                # Arada Eray konuşmaya başladı: bildirimi düşürme, sonraki tura bırak.
                _DEFERRED_SPEECH.append((spoken_parts, ack_ids))
                ack_ids = []
                return
            _send_phone_chat(spoken_text)
            if ack_ids:   # a reminder was delivered: whether anyone heard it is a fact settled later (absence.note_said)
                _note_said_to_room(spoken_text)
        delivered = True
    finally:
        if scheduler is not None and ack_ids:
            if delivered:
                scheduler.ack_alerts(ack_ids)      # konuşma başlatıldı: kalıcı olarak teslim edildi
            else:
                scheduler.release_alerts(ack_ids)  # bir hata oldu: bir sonraki turda yeniden denenir
