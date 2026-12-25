"""Sohbet döngüsü (Faz 1 / B.4): sesli ve yazılı mod ana döngüleri + yardımcıları.

`main.py`'den BİREBİR taşındı (davranış değişikliği yok; AST eşitliği doğrulandı). `main.py` artık
yalnız başlatıcı: ayarlar, Jarvis kurulumu, yaşam döngüsü kayıtları ve mod seçimi.

Task 0 (2026-11-20) ayrıştırması: anlama kapısı `mind/turn_control.py`, arka plan bildirimleri + `_say`
`mind/bg_events.py`, konsol/onay kanalı `mind/console_io.py`, onay cevabı takibi `mind/approval.py`.
Sıradaki adım (ayrı iş): `run_voice_mode` (~730 satır) → `VoiceSession` (dinle / tur / boşalt aşamaları).
"""
from core.worker_agent import bind_worker_speaker
from core.jarvis_log import swallowed as _swallowed
from core.live_voice import speak_live_event
from core.nervous_system.frontend_bridge import set_state, publish_screen_change, set_chat_hold, send_chat, set_floor
from perception.remote_input import QueuedText, pop_remote_command
import warnings
warnings.filterwarnings("ignore")
import os
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

import queue
import threading
import time

from core.brain import Jarvis
from core.turn import provenance as _provenance
from core.turn import verdict as _turn_verdict
from voice.listener import JarvisListener, extract_wake_command
# CT1 B4 (canlı test 1: "susma çalıştı ama çok geç"): barge altı ses → kısma ipucu; tetikte kesme + Δ ölçümü.
from voice.listener import log_barge_cut as _log_barge_cut, voice_hint_hooks as _voice_hint_hooks
from voice.speaker import JarvisSpeaker
from core import config as _config
from core.understanding import sleep_hearing as _sleep_hearing

# ADR-043 A3a / tur 7: araya giren sözde kelime kapısı yok (ses ve yazılı yol aynı: _understand_interruption).
from mind.intent_patterns import (
    _FILLER_RE, _norm, _is_valid_speech,
    stt_low_confidence,
)
# Task 0 (2026-11-20): yardımcılar kendi modüllerinde (BİREBİR taşındı; B grubu davranışı aynı).
from mind.approval import _approval_followup
from mind.bg_events import _drain_bg_events, _say
from mind.console_io import (
    _console_answer, _console_approval, _console_exit, _interrupt_running, _queued_approval, _refuse_pending,
)
from mind.turn_control import (
    _add_to_turn, _addressed_understood, _after_stop, _ask_clarification, _interruption_change_reply, _leftover_addenda,
    _keep_in_history, _note_unread, _queue_next, _queue_unclear, _reply_if_only_change, _start_understanding, _stop_task, _take_understanding, _text_turn_control, _turn_running,
    _unanswered_notes, _understand_interruption, _unclear_repeat,
)


# Lucy'nin son cümlesi soruysa bu süre içinde gelen "evet/tamam" bir CEVAPTIR.
ANSWER_WINDOW_SEC = 180.0
# A work turn's next line waits at most this long for the line she is saying (a stream never cuts her own line).
LINE_QUEUE_SEC = 12.0


def _remote_interruption_callback(hold, wake, pending, pending_lock, previous=None):
    """Seal the active dispatch gate before waking its listener for a queued typed command."""
    def notify(text):
        with pending_lock:
            pending.set()
            if hold:
                hold.begin()
            wake.set()
        if text is not None and callable(previous):
            previous(text)
    return notify


def _release_dispatch_hold(hold, pending):
    if hold and not pending.is_set():
        hold.release()


def _hearing_fact(confidence, hint):
    """The same evidence reaches understanding on first speech and interruptions."""
    if not stt_low_confidence(confidence):
        return hint
    low = f"düşük güven: kelimeler yanlış duyulmuş olabilir (avg_logprob={confidence.get('avg_logprob')})"
    return f"{low}; {hint}" if hint else low


def _end_of_speech_sec() -> float:
    """Silence that ends an utterance in the main (awake / asleep) listening: `ses.sessizlik_sn` (engineering; floor 0.3 s
    so a bad value cannot cut every word in two). The task / approval / interjection listens keep their own shorter values."""
    try:
        return max(0.3, float(_config.get("ses.sessizlik_sn")))
    except (KeyError, TypeError, ValueError):
        return 1.0


def _tell_job(box_i, said, live_reply=""):
    """A live line answered his interjection while a tool job runs: the job learns what was said and what she already
    said aloud (addenda box, read at the start of its next agent round), so its own answer neither repeats nor
    contradicts it. The words go in under kaynak "durum": the understanding layer did NOT read them as a request, so they
    are not added to the job's request (no `provenance.extend`; TV / bystander audio must not widen what the job may do).
    Words the understanding could not read at all (`anlam` None: timeout / invalid output) do not touch the job.
    NOT registered in `ek_keys`: the box is a note to the running turn, a leftover must never come back as a new turn.
    No turn key (turn not in the ledger) → nothing is pushed. Returns the turn key the note went under ("" = nothing pushed):
    the loop settles the unread notes at its turn close (`turn_control._unanswered_notes`)."""
    from core.turn import addenda, chat_escape
    key = str((box_i or {}).get("key") or "")
    if (box_i or {}).get("anlam") is None or not key or not " ".join(str(said or "").split()):
        return ""
    # W2-4b SHOULD-1: words the understanding did not read as clearly said to her are no "Eray said": the job sees the truthful label
    addenda.push(key, str(said or ""), "durum", karsilik=str(live_reply or ""),
                 belirsiz=chat_escape.foreign_words(box_i["anlam"], str(said or "")))
    return key


def _commit_live(line):
    """The live line is being handed to the speaker (voice) / printed (typed): only now does it count as said — the tag
    owners, the repeat-guard memory and the exchange record of `live_voice.status_reply(commit=False)` are written. A plain
    string (a stand-in, an old caller) has nothing to commit."""
    commit = getattr(line, "commit", None)
    if callable(commit):
        commit()


def _awaiting_answer(min_id=0, now=None):
    """Lucy'nin son mesajı yakın zamanda sorulmuş bir soru muydu? O zaman 'evet' yutulmaz."""
    try:
        from memory.database import get_last_message
        last = get_last_message(min_id)
    except Exception:
        return False
    if not last or last.get("role") != "assistant":
        return False
    text = str(last.get("content") or "").strip().rstrip(" .…\"'")
    if not text.endswith("?"):
        return False
    try:
        return (now or time.time()) - float(last.get("ts")) <= ANSWER_WINDOW_SEC
    except (TypeError, ValueError):
        return False


def _start_process_ring():
    """Process ring runs from startup, independent of omni.enabled (read-only sensing)."""
    try:
        from perception import process_ring as _pr
        _pr.start_ring()
    except Exception:
        _swallowed()


def _start_task_engine(jarvis):
    """Step 5 T9: the task engine joins Lucy (one engine, restart recovery without a model call). G-SEC: no-op while
    `task_engine.enabled` is off (env-only)."""
    try:
        from core.task_engine import hooks
        hooks.ensure(jarvis)
    except Exception:  # noqa: BLE001 - the engine missing must not stop Lucy's start; background work stays legacy
        _swallowed()


def _after_greeting():
    """Step 5 T9 (Eray 2.15 Q2): after Lucy's opening line, ONE background judgement of the jobs a restart cut."""
    try:
        from core.task_engine import hooks
        hooks.after_greeting()
    except Exception:  # noqa: BLE001 - no judgement only means the cut jobs stay yarıda_kaldı (Lucy can ask)
        _swallowed()


# Step 5 T9 (D12): while a turn runs, the mic wait wakes this often so a phone/web command is not left until the
# turn ends. Engineering poll (ADR-044), the same as the idle loop's POLL_SEC.
_ARA_YOKLAMA_SN = 1.5


def _stop_process_ring():
    try:
        from perception import process_ring as _pr
        _pr.stop_ring()
    except Exception:
        _swallowed()


def _ensure_background_watchers(on_kill=None):
    _start_process_ring()
    try:
        from core.screen_watcher import start_screen_watcher
        from core import inner_monologue as _inner
        from perception import omni_watch as _omni
        if not _omni.start(on_screen_change=publish_screen_change):  # Omni kapalıysa eski izleyici
            start_screen_watcher(on_screen_change=publish_screen_change)
    except Exception:
        _swallowed()
    try:
        from soul.safety_shield import start_global_killswitch, start_mic_hotkey
        start_global_killswitch(on_trigger=on_kill)
        start_mic_hotkey()
    except Exception:
        _swallowed()
    # Rakip YZ olayının sahibi yüklensin (abonelik modül yüklenince; sesli kipte initiative de yükler).
    try:
        from soul import jealousy_guard as _jealousy_guard  # noqa: F401
    except ImportError:
        _swallowed()


def run_text_mode(jarvis):
    _ensure_background_watchers()
    last_interrupt = [None]  # metin modunda söz kesme yok; execute_hybrid_task bunu okur
    try:
        import server as _srv_txt
        from core import interaction_react as _ir_txt
        _ir_txt.set_brain(jarvis)

        def _text_interaction(p):
            # Metin modu: tepkiyi LLM'den üret ve yazdır (önceden hep boş metin basıyordu).
            _ir_txt.spawn_line(str(p.get("trigger") or p.get("kind") or ""), str(p.get("region") or "?"),
                               float(p.get("intensity") or 0.5),
                               lambda line: print(f"\n[ETKİLEŞİM] Lucy > {line}"))
        _srv_txt.on_interaction = _text_interaction
    except Exception:
        _swallowed()
    print("\n[Hibrit Yazılı Mod: İster konuş, ister klavyeden yaz. Lucy sadece yazar, ses çıkarmaz.]")
    print("[Mikrofonu geçici susturmak için 'mikrofonu kapat', geri açmak için 'mikrofonu aç' diyebilirsin.]")
    print("[Çıkmak için: exit]\n")

    listener = JarvisListener(model_size="small")
    listener.calibrate()
    _start_task_engine(jarvis)   # T9 (G-SEC: no-op while task_engine.enabled is off)
    mic_active = [True]
    next_msg = [None]   # araya giren yeni istek: bir sonraki tur (sesli moddaki pending_text)
    carried = {}        # araya giren sözün anlaşılmış kutusu yeni tura taşınır
    exit_req = [False]  # görev sürerken "programı kapat"/"exit": iş durdu, döngü çıkar (tur 8 N5)

    input_q = queue.Queue()
    # Görev sürerken mikrofon dinlemesi (`listen_once`, süresiz) yazılan satırda ve onay isteğinde HEMEN uyanır;
    # eskiden yazılan "exit"/EOF ancak iş bitince okunuyordu (tur 9 N5).
    input_wake = threading.Event()
    active = {}   # süren görev: Ctrl+C onu durdurur (tur 9 R9-2)

    def console_reader():
        while True:
            try:
                line = input().strip()
                if line:
                    input_q.put(("kbd", line))
                    input_wake.set()
            except (EOFError, KeyboardInterrupt):
                input_q.put(("eof", "exit"))   # konsol kapandı: görev sürerken de çıkış (tur 8 N5)
                input_wake.set()
                break

    threading.Thread(target=console_reader, daemon=True).start()

    def execute_hybrid_task(prompt_text, anlam_box, plan=None):
        from core.turn.voice_draft import SpeechHold

        # The console worker already uses voice_mode. Share the same dispatch
        # barrier without starting a speculative draft or changing run_voice_mode.
        hold = SpeechHold()
        anlam_box["voice_hold"] = hold
        task_status = {"text": "Hazırlanıyorum"}
        task_done = threading.Event()
        cancel_event = threading.Event()
        pause_event = threading.Event()
        approval_q = queue.Queue()
        result_box = {"answer": "", "error": None}
        ek_keys = []   # CT1 B5: süren işe ek söz konan (tur, iş) kimlikleri
        told = []      # interjections the live status line handled (see `_unanswered_notes`)

        def on_status_update(txt):
            task_status["text"] = txt

        on_approval = _queued_approval(approval_q, input_wake, cancel_event)   # iş durunca bekleyen onay RET (R13-2)

        def worker():
            try:
                cur_int = last_interrupt[0]
                last_interrupt[0] = None
                # Adım 4 köken: Eray'ın turu; yetki beynin koştuğu BU iş parçacığında hazırlanır (tur başı tüketir).
                with _provenance.staged(_provenance.eray_turn(prompt_text, plan)):
                    result_box["answer"] = jarvis.ask(
                        prompt_text,
                        on_approval=on_approval,
                        cancel_event=cancel_event,
                        pause_event=pause_event,
                        on_status_update=on_status_update,
                        anlam_box=anlam_box,
                        voice_mode=True,
                        interrupted_context=cur_int,
                    )
            except Exception as exc:
                result_box["error"] = str(exc)
            finally:
                task_done.set()

        t = threading.Thread(target=worker, daemon=True)
        t.start()
        active["task"] = (cancel_event, t, approval_q)   # Ctrl+C bu döngünün içinde gelirse iş durur (R9-2)

        while not task_done.is_set():
            input_wake.clear()   # önce temizle, sonra kuyrukları yokla: arada gelen satır dinlemeyi yine uyandırır
            try:
                tool_name, arguments, resp_event, box = approval_q.get_nowait()
                from mind import approval as _approval
                print(f"\n[KRİTİK ONAY] Araç: {tool_name} | {_approval.console_detail(tool_name, arguments)}")
                try:   # cevap tek konsol okuyucusundan; ana iş parçacığında input() yok (tur 11 R11-1)
                    ans = _console_answer(input_q, "Bu işlemi onaylıyor musun? (e/H): ").strip().lower()
                except (EOFError, KeyboardInterrupt):   # konsol kapandı / Ctrl+C onay açıkken (tur 10 R10-2)
                    ans, exit_req[0] = "", True
                    _stop_task(cancel_event, {"running": _turn_running(t)},   # önce iptal + defter, sonra ret
                               neden="Eray konsoldan durdurdu (onay sorusu açıkken)")
                    pause_event.clear()
                box["approved"] = ans in ("e", "evet", "y", "yes")
                resp_event.set()   # işçi beklemeden çıkar: reddi ve iptali görür
                if exit_req[0]:
                    break
                continue
            except queue.Empty:
                _swallowed()

            said, src = "", ""
            try:
                src, said = input_q.get_nowait()
            except queue.Empty:
                _swallowed()
            if not said and mic_active[0]:
                # STT can outlast the entire remaining job. Keep the same
                # hold through classification, but never strand it on noise.
                try:
                    spoken = listener.listen_once(silence_duration=0.85, abort_event=task_done,
                                                  wake_event=input_wake, on_speech_start=hold.begin)
                    if spoken and _is_valid_speech(spoken):
                        print(f"\nERAY (SESLİ MÜDAHALE) > {spoken}")
                        said = spoken
                except BaseException:
                    cancel_event.set()
                    raise
                finally:
                    if not said:
                        hold.release()
            if not said:
                if not mic_active[0]:
                    time.sleep(0.04)
                continue
            # Freeze new proposals while the meaning is unresolved. Already
            # dispatched work may finish. Release before generating a chat reply.
            hold.begin()
            try:
                # Tur 7: araya giren söz sesli yolla AYNI anlaşılır (eskiden yazılı modda dur/bekle/devam kelime kapısı).
                # Tur 8 N5: konsol çıkış işareti (EOF/Ctrl+C, "exit") anlamadan geçmez; "programı kapat" anlamdan → kapan.
                if _console_exit(src, said):
                    box_i, act = {"anlam": None, "running": _turn_running(t)}, "kapan"
                else:
                    box_i, act = _understand_interruption(said, prompt_text, task_status["text"], pause_event.is_set(),
                                                          worker=t)
                if act == "hizli":
                    from core.understanding.turn import quick_done, repeat_only, run_quick
                    # CT1: hızlı yoldan yapılamadı → söz ek olur (süren iş ölmez, söz kaybolmaz); an empty result is not "done"
                    if repeat_only(box_i["anlam"]):   # a bare "tekrarla" is the loop's reflex (`run_quick` skips it): her last line again, the job goes on
                        prev = jarvis.last_reply()
                        if prev:
                            print(f"\nLUCY (TEKRAR) > {prev}")
                            send_chat("assistant", prev, tur="tekrar")
                        act = "surdur"
                    else:
                        act = "surdur" if quick_done(run_quick(box_i["anlam"])) else "ekle"
                if act == "kapan":   # iş durur (defterde durduruldu), sonra program kapanır
                    _stop_task(cancel_event, box_i, neden=f"Eray programı kapattı: «{said}»")
                    pause_event.clear()
                    exit_req[0] = True
                    break
                # CT1 B5 (ADR-049): yeni hedef eski işi iptal etmez — sesli yolla aynı yardımcı (`_add_to_turn`).
                ek = _add_to_turn(said, prompt_text, box_i, t, anlam_box) if act == "ekle" else None
                if ek and ek[0] == "ek":
                    hold.revise()
                    if box_i.get("resume_after_add") and ek[2] == box_i.get("running"):
                        pause_event.clear()
                    if ek[1:] not in ek_keys:
                        ek_keys.append(ek[1:])
                    print(f"\n[LUCY] Süren işe eklendi: {said}")
                    continue
                if ek or act in ("durdur", "yeni_istek"):
                    _stop_task(cancel_event, box_i, neden=f"Eray durdurdu: «{said}»" if act == "durdur"
                               else f"Eray'ın araya giren yeni isteği: «{said}»")
                    pause_event.clear()
                    if act == "durdur":
                        _after_stop(box_i["anlam"], said, None)
                    elif ek and ek[0] == "birlesik":
                        carried.clear()   # birleşik söz yeniden anlaşılır
                        next_msg[0] = ek[1]
                        print("\n[LUCY] Ek isteğin bu isteğe katıldı; ikisini birlikte ele alıyorum.")
                    else:
                        carried.update(text=said, box=box_i)   # yeni tur bu anlamı kullanır (yeniden anlaşılmaz)
                        next_msg[0] = said
                        print("\n[LUCY] Mevcut iş bırakıldı, yeni isteğine geçiyorum.")
                    break
                if act == "duraklat":
                    pause_event.set()
                    if box_i.get("pause_with_add") and box_i.get("key"):
                        pending = _add_to_turn(said, prompt_text, box_i, t, anlam_box)
                        if pending and pending[0] == "ek":
                            if hold:
                                hold.revise()
                            if pending[1:] not in ek_keys:
                                ek_keys.append(pending[1:])
                    print("\n[LUCY] Görev duraklatıldı. Devam etmek için 'devam' yaz/söyle.")
                elif act == "devam":
                    pause_event.clear()
                    print("\n[LUCY] Göreve devam ediliyor.")
            except BaseException:
                cancel_event.set()
                raise
            finally:
                hold.release()
            if act == "durum" and not _interruption_change_reply(box_i["anlam"], said, None, box_i["applied"]):
                live_text = jarvis.quick_status_reply(said, task_status["text"], anlam_box=box_i)   # his own box: his holds in the line are his only if the words were hers
                told.append({"key": _tell_job(box_i, said, live_text),   # the running job must know what he said and what she said
                             "text": said, "aloud": bool((live_text or "").strip()), "box": box_i})
                _commit_live(live_text)   # printed now: only now it counts as said
                if live_text:
                    _keep_in_history(said, live_text, box_i.get("anlam"))
                print(f"\nLUCY (CANLI DURUM) > {live_text}")

        active.pop("task", None)
        _refuse_pending(approval_q)   # döngü çıktı: karşılanmamış onay kalmaz (R13-2)
        t.join(timeout=2.0)
        # (T6b MF1: unclear-addressee leftovers are not queued here: this loop has no gate, so they stay in `overheard`)
        left = _leftover_addenda(ek_keys, keep=cancel_event.is_set())   # CT1 B5 + final N2 (iptalde ek işte kalır)
        if left and not next_msg[0] and not cancel_event.is_set() and not exit_req[0]:
            next_msg[0] = left
        quiet = _unanswered_notes(told)   # words nobody answered (live line silent, job never read them): the next turn
        if quiet and not exit_req[0]:
            for q_text, q_box in quiet:   # after what is already queued; one text keeps its understanding, two are joined
                next_msg[0] = _queue_next(next_msg[0] or "", q_text, carried, q_box)
        if result_box["error"]:
            return f"Bir hata oluştu: {result_box['error']}"
        if cancel_event.is_set():
            return None
        return result_box["answer"]

    print("ERAY > ", end="", flush=True)
    _after_greeting()   # T9 Q2: text mode has no spoken greeting; the prompt is its opening

    try:
        while True:
            try:
                _drain_bg_events(jarvis, ask_answer=lambda p: _console_answer(input_q, p))   # tek okuyucu (R11-1)
                user_msg, next_msg[0] = next_msg[0] or "", None
                src = ""

                if not user_msg:
                    try:
                        src, user_msg = input_q.get_nowait()
                    except queue.Empty:
                        _swallowed()

                if not user_msg and mic_active[0]:
                    spoken = listener.listen_once(timeout=1.0, silence_duration=1.05)
                    if spoken and _is_valid_speech(spoken):
                        user_msg = spoken
                        print(f"{spoken}")

                if not user_msg:
                    time.sleep(0.04)
                    continue

                norm_m = _norm(user_msg)

                if _console_exit(src, user_msg):
                    print("LUCY > Görüşürüz.")
                    break

                if "mikrofonu kapat" in norm_m or "mikrofonu sustur" in norm_m:
                    mic_active[0] = False
                    print("\n[Mikrofon kapatıldı. Sadece klavyeyle yazabilirsin. Açmak için 'mikrofonu aç' yaz.]\nERAY > ", end="", flush=True)
                    continue

                if "mikrofonu aç" in norm_m:
                    mic_active[0] = True
                    print("\n[Mikrofon açıldı. Konuşabilirsin.]\nERAY > ", end="", flush=True)
                    continue

                # ADR-043: söz bir kez anlaşılır; davranış değişiklikleri uygulanır, şerit ve araçlar da bu anlamdan.
                anlam_box = _take_understanding(carried, user_msg, typed=src == "kbd")
                anlam_box["ev"].wait(8.0)
                _ctl, _applied = _text_turn_control(anlam_box["anlam"], anlam_box.get("applied"), mic_active)
                if _ctl == "exit":
                    print("LUCY > Görüşürüz.")
                    break
                if _ctl == "ask":
                    _ask_clarification(anlam_box["anlam"], user_msg)
                    print("ERAY > ", end="", flush=True)
                    continue
                if _reply_if_only_change(anlam_box["anlam"], user_msg, applied=_applied):
                    print("ERAY > ", end="", flush=True)
                    continue

                # ADR-043 A3b: şerit anlamdan (router + fast_lane kelime kapıları kalktı); onaylı araç işi konsolda.
                # Devam turu (Lucy'nin sorusuna cevap) da araç şeridindedir: bakış yan etkisiz (soruyu beyin kapatır).
                from core.turn.lane import turn_plan
                _cap = turn_plan(anlam_box["anlam"], peek=True)
                if _cap is None or _cap.lane == "chat":
                    with _provenance.staged(_provenance.eray_turn(user_msg, _cap)):   # Adım 4 köken: Eray'ın turu
                        answer = jarvis.ask(user_msg, anlam_box=anlam_box, on_approval=_console_approval(input_q))
                else:
                    answer = execute_hybrid_task(user_msg, anlam_box, _cap)
                    if exit_req[0]:
                        print("\nLUCY > Görüşürüz.")
                        break

                if answer:
                    print(f"\nLUCY > {answer}\n")

                print("ERAY > ", end="", flush=True)

            except (KeyboardInterrupt, EOFError):   # EOF: arka plan onayı açıkken konsol kapandı (R11-2), "HATA" değil
                _interrupt_running(active)   # görev sürüyorduysa iş durur, "çalışıyor" kalmaz (R9-2)
                print("\nLUCY > Görüşürüz.")
                break
            except Exception as error:
                active.pop("task", None)
                print(f"\nHATA > {error}\n\nERAY > ", end="", flush=True)
    finally:
        listener.stop()
        _stop_process_ring()


def _log_tts_mode():
    """Açılışta hangi seslendirme yolunun aktif olduğunu tek satır yazar."""
    try:
        from tools import fish_voice
        if not fish_voice.available():
            print("[SES] Fish anahtarı yok — Cartesia kullanılacak.")
            return

        def prepare():
            try:
                fish_voice.prepare_client()
            except (OSError, RuntimeError, ValueError):
                _swallowed()

        threading.Thread(target=prepare, daemon=True, name="fish-prepare").start()
        vid = fish_voice.voice_id()
        if vid:
            print(f"[SES] Fish klonu aktif: {vid[:10]}…")
        else:
            print("[SES] Fish inline klon modu (her cümlede referans gönderiliyor). "
                  "Kalıcı klon için fish.audio'da bakiye yükleyip: python -m tools.fish_voice clone")
    except Exception:
        _swallowed()


def _audio_mode() -> bool:
    """Kulaklık mı kullanılıyor? -> True/False.

    Sıra: JARVIS_AUDIO_MODE (.env/ortam) > tercih (ses.audio_mode) > soru.
    Etkileşimsiz başlatmada (stdin yok/tty değil) sormadan varsayılana düşer;
    böylece servis/otomasyon başlatmalarında Jarvis soruya takılmaz.
    """
    env = str(_config.get("audio.mode") or "").strip().lower()
    if env in ("headphones", "kulaklik", "kulaklık", "e", "evet", "yes", "1", "true"):
        return True
    if env in ("speakers", "hoparlor", "hoparlör", "h", "hayir", "hayır", "no", "0", "false"):
        return False
    try:
        from core import preferences

        pref = str(preferences.get("ses.audio_mode", "") or "").strip().lower()
    except Exception:
        pref = ""
    if pref in ("headphones", "speakers"):
        return pref == "headphones"
    try:
        import sys as _sys

        if not _sys.stdin or not _sys.stdin.isatty():
            print("[SES] Kulaklık sorusu atlandı (etkileşimsiz başlatma) — varsayılan: kulaklık.")
            return True
        ans = input("Kulaklık mı kullanıyorsun? (E/h) [bir kez sorulur, kaydedilir]: ").strip().lower()
    except (EOFError, OSError, KeyboardInterrupt):
        print("[SES] Kulaklık sorusu yanıtsız — varsayılan: kulaklık (kaydedilmedi).")
        return True
    headphones = ans not in ("h", "hayır", "hayir", "hoparlör", "hoparlor", "no")
    try:
        from core import preferences
        preferences.set("ses.audio_mode", "headphones" if headphones else "speakers")
        print("[SES] Tercih kaydedildi (data/preferences.json → ses.audio_mode).")
    except Exception:
        _swallowed()
    return headphones


def _bind_watch_reactor(speaker, listener):
    """İzleme modunda kendiliğinden yorum: Lucy/kullanıcı konuşmuyorsa tek cümle söyler."""
    try:
        from core import watch_react

        def _speak(text, composed_at=None):   # composed_at: the frame's capture time (canli_soz), when known
            try:
                if speaker is None or speaker.is_speaking():
                    return False
                if listener is not None and listener.is_user_speaking():
                    return False
            except Exception:
                return False
            print(f"\n[İZLEME] {text}")
            # İzleme sesi sohbet cevabını ASLA kesmez: konuşma varsa yorum düşer.
            kw = {} if composed_at is None else {"composed_at": composed_at}
            if speaker.speak(text, block=False, interrupt=False, **kw) is False:
                return False
            send_chat("assistant", text, tur="izleme")
            try:
                set_state("speaking")
            except Exception:
                _swallowed()
            return True

        watch_react.set_handler(_speak)
    except Exception:
        _swallowed()

    # Sistem sesi çalınca izleme kendiliğinden başlasın ("video izliyorum" demeye gerek yok).
    try:
        from tools import video as _video
        _video.start_auto_watch()
    except Exception:
        _swallowed()


def _bind_interaction_reactor(speaker, listener, jarvis):
    """Poke/headpat/grab/drop → arka planda LLM iç sesi."""
    from mind.touch_reflex import set_brain, set_busy_fns, handle_physical_contact
    
    set_brain(jarvis)
    set_busy_fns(
        getattr(speaker, "is_speaking", None),
        getattr(listener, "is_user_speaking", None),
    )
    
    def _on_interaction(payload):
        handle_physical_contact(payload, speaker)
    
    return _on_interaction


def run_voice_mode(jarvis):
    _log_tts_mode()
    use_headphones = _audio_mode()
    set_chat_hold(15, turn="lucy")  # açılış konuşması Lucy'nin sözü sayılır
    # Kulaklıkta yankı yok: araya girme eşiği düşük tutulur, konuşmaya başladığın an Lucy susar.
    barge_mult = 1.5 if use_headphones else 3.0
    # Kulaklıkta önceki dinleme turundan kalan son ~3 sn ses atılmaz; STT/LLM beklerken söylediklerin kaybolmaz.
    drain_keep = 100 if use_headphones else 4

    speaker = JarvisSpeaker()
    _hint_kw = _voice_hint_hooks(speaker)   # CT1 B4: barge altı ses → kısma ipucu (her barge dinlemesinde)
    # İşçi kendi seslendirmesini YAPMAZ: tek konuşma sahibi main._drain_bg_events.
    # (Konuşma sürüyorsa intro + yarım cümleye dönüş orada eklenir; çift/kesik konuşma olmaz.)
    bind_worker_speaker(None)
    _start_process_ring()
    _start_task_engine(jarvis)   # T9 (G-SEC: no-op while task_engine.enabled is off)
    try:
        from core.screen_watcher import start_screen_watcher
        from core import inner_monologue as _inner
        from perception import omni_watch as _omni
        if not _omni.start(on_screen_change=publish_screen_change):  # Omni kapalıysa eski izleyici
            start_screen_watcher(on_screen_change=publish_screen_change)
    except Exception:
        _swallowed()
    try:
        from soul.safety_shield import start_global_killswitch, start_mic_hotkey, reset_kill_switch
        start_global_killswitch(on_trigger=lambda: speaker.stop())
        start_mic_hotkey()
    except Exception:
        _swallowed()
    listener = JarvisListener(model_size="small")
    listener.barge_multiplier = barge_mult   # CT1 B4: ana döngü dışındaki dinlemeler (onay) aynı çarpanla keser
    if not use_headphones:   # CT1 B4: hoparlörde tetiksiz kısık söz Lucy'nin kendi yankısı olabilir (yazıyla süzülür)
        listener.echo_text_fn = getattr(speaker, "echo_texts", None)
    # Dokunma tepkisi kalibrasyon/açılış sırasında da çalışsın (önceden bu süre içindeki dürtmeler kayboluyordu).
    try:
        import server as _srv_int
        _srv_int.on_interaction = _bind_interaction_reactor(speaker, listener, jarvis)
        _srv_int.debug_speaker = speaker   # dev konsolu `say` (yalnız JARVIS_DEV_API=1 iken ucu açık)
    except Exception:
        _swallowed()
    listener.calibrate()
    # Kullanıcı konuşurken hiçbir kaynak (canlı tepki, bildirim, ilerleme) Lucy'yi konuşturamaz.
    speaker.user_speaking_fn = listener.is_user_speaking
    _bind_watch_reactor(speaker, listener)
    try:
        from core.mind import initiative as _initiative
        import jarvis_bridge as _jb_jest

        def _jest(g):
            # C5 G1: the `jest` urge chose a gesture of her own (initiative decides; the shell only plays it).
            # Honest result: True only when the body took the move; a refusal is already in the ActionLedger as
            # "not done" + reason, and `initiative.play_gesture` then neither remembers nor spends it.
            return bool(_jb_jest.send_action(str(g), {}, source="auto"))
        # audible: Lucy'nin sesi çalıyor mu — canlı oynatma bayrağı (kendiliğinden söz bunu bekler).
        _initiative.register(jest=_jest, audible=speaker.is_speaking)
    except Exception:
        _swallowed()
    try:
        from core import inner_monologue
        inner_monologue.start(speaker, listener, jarvis)
    except Exception:
        _swallowed()

    last_interrupt = [None]
    # Araya girip yeni tura dönen sözün anlaşılmış kutusu: {"text", "box"} (değişiklikler iki kez uygulanmasın).
    carried = {}
    # ADR-043 A3a: son tur için Anlama kararı (cevap / yok_say / geri_bildirim / uyu / kapan / hizli).
    turn_decision = {"kind": None}
    quick_ran = {"anlam": None}   # the understanding whose quick actions `_apply_turn_decision("hizli")` already ran (never again)
    active_task = {}   # süren görev: Ctrl+C onu durdurur (tur 9 R9-2)
    # Barge-in: ses algılanınca Jarvis anında susar; STT sonrası ya resume ya iptal.
    from core.turn.state import TurnState
    barge_state = TurnState()  # söz kesme durumu: açık geçişler + neden kaydı

    # Telefondan "stop" (barge-in) gelirse konuşmayı hem PC'de hem telefonda kes.
    try:
        import server as _srv_stop
        _srv_stop.on_stop = lambda: speaker.stop()
    except Exception:
        _swallowed()

    # Denetim görünürlüğü: Lucy "kontrol ediyorum / düzeltiyorum" durumunu göstersin.
    try:
        from core import agent_events as _aev

        def _on_agent_event(ev):
            kind = ev.get("kind")
            if kind == "critic_started":
                set_state("thinking")
            elif kind == "critic_verdict":
                if not ev.get("accepted"):
                    print(f"\n[DENETİM] Cevap reddedildi: {str(ev.get('reasons') or '')[:120]}")
                    set_state("thinking")
                else:
                    print(f"\n[DENETİM] Denetlenemedi ({ev.get('skipped')})." if ev.get("skipped") else f"\n[DENETİM] Cevap onaylandı (puan {ev.get('score')}).")
            elif kind == "observer_verdict":
                v = str(ev.get("verdict") or "")
                if v and v != "continue":
                    etiket = {"abort": "DUR", "fix": "DÜZELT"}.get(v, v)
                    print(f"\n[GÖZLEMCİ] {etiket}: {str(ev.get('reason') or '')[:110]}")
            elif kind == "recovery_started":
                print(f"\n[DENETİM] Düzeltme turu {ev.get('attempt')}: {str(ev.get('hint') or '')[:100]}")
                set_state("thinking")

        _aev.subscribe(_on_agent_event)
    except Exception:
        _swallowed()

    def _stop_speaking_on_user_voice():
        hold = active_task.get("voice_hold")
        if hold:
            hold.begin()
        # Canlı sohbet barge-in: kullanıcı sesi başlar başlamaz Jarvis susar.
        # Kesilen metin speaker._last_interrupt'ta saklanır; STT sonucu boş/başkasına
        # ise buradan kaldığı yerden devam edilir.
        # CT1 B4: önce ses kesilir (ölçülen süre kesmenin kendisi), sonra zemin; zemin hatası kesmeyi engellemez.
        try:
            if speaker.is_speaking():
                barge_state.halt("kullanıcı araya girdi")
                speaker.stop()
                _log_barge_cut(listener)   # CT1 B4: ilk ses ipucu/tetik → ses kesildi (ms)
                try:   # the sit she wrote after a walk belongs to the turn he just cut; it is not done at some later walk's end
                    from core.mind import initiative as _ini
                    _ini.drop_walk_sit()
                except (ImportError, AttributeError):
                    _swallowed()
            last_interrupt[0] = speaker.get_last_interrupt() or last_interrupt[0]
        except Exception:
            _swallowed()
        try:
            set_floor("eray")   # Eray konuşuyor → hiçbir kendiliğinden söz başlamaz, süren talep düşer
        except (AttributeError, RuntimeError, TypeError, ValueError, OSError):
            _swallowed()

    def _resume_if_halted():
        """Görev dışındaki (idle) barge'da kesilen sesi kaldığı yerden sürdür."""
        if not barge_state.halted:
            return False
        barge_state.resume("idle barge sonrası sürdür")
        try:
            return speaker.resume_interrupted()
        except Exception:
            _swallowed()
            return False

    def _apply_turn_decision(kind, anlam, text):
        """ADR-043 A3a: Anlama kararını uygula. Dönen: "continue" | "sleep" | "break" | "full" (tam tura gönder)."""
        if kind == "yok_say":
            print(f"\n[ANLAMA] Lucy'ye söylenmedi: {getattr(anlam, 'anlam', '')[:100]}")
            _resume_if_halted()
            return "continue"
        if kind == "geri_bildirim":
            _resume_if_halted()
            return "continue"
        if kind == "uyu":
            barge_state.clear("durdur/yeni komut")
            speak_live_event(speaker, "Eray uyku moduna geçmeni istedi, seslenene kadar bekleyeceksin.",
                             "Tamam, seslenince buradayım.", block=True, cache_key="sleep")
            print("\n[Uyku modu: 'Lucy' diyerek uyandırabilirsin]")
            return "sleep"
        if kind == "kapan":
            barge_state.clear("durdur/yeni komut")
            speak_live_event(speaker, "Eray vedalaşıyor ve programı kapatıyorsun.", "Görüşürüz Eray.", block=True)
            return "break"
        if kind == "netlestir":
            # A3c: iş isteyen ama anlamadan emin olunamayan söz (tur 6 #4: ya da hangi işten vazgeçildiği belli
            # olmayan söz) → iş YAPILMAZ, Lucy kendi sözüyle sorar; soru Bekleyen Sorular'a açılır.
            _ask_clarification(anlam, text, speaker)
            return "continue"
        if kind == "devam":
            remaining = (last_interrupt[0] or {}).get("remaining") if isinstance(last_interrupt[0], dict) else None
            if not remaining:
                return "full"
            cut, last_interrupt[0] = last_interrupt[0], None
            # He asked her to go on: the cut's facts and his words reach her, the words are made now (no verbatim replay).
            from core.live_voice import after_cut
            line = after_cut(cut, (), [{"text": text, "at": time.monotonic(),
                                        "gloss": str(getattr(anlam, "anlam", "") or "")}])
            if line:
                print(f"\nLUCY (DEVAM) > {line}")
                send_chat("assistant", line, tur="devam")
                _say(speaker, line, "devam")
            return "continue"
        if kind == "hizli":
            from core.understanding.turn import run_quick
            if any(h.ad == "tekrarla" for h in anlam.hizli_eylem):
                # A3c: "ne dedin / duyamadım" → son cevap AYNEN (eskiden beyindeki _REPEAT_RE kalıbı).
                prev = jarvis.last_reply()
                if not prev:
                    return "full"
                print(f"\nLUCY (TEKRAR) > {prev}")
                send_chat("assistant", prev, tur="tekrar")
                _say(speaker, prev, "tekrar")
                if len(anlam.hizli_eylem) == 1:
                    return "continue"
            quick_ran["anlam"] = anlam   # a full turn that follows (below) must not run these again (`_late_verdict`)
            done = run_quick(anlam)
            if any(not d["ok"] and "güvenli listesinde değil" in d["sonuc"] for d in done):
                return "full"
            if any(d["ad"] == "beden" and d["ok"] for d in done):
                set_state("acting")
            ok_txt = "; ".join(f"{d['ad']} {d['nesne']}".strip() for d in done if d["ok"]) or "yok"
            bad_txt = "; ".join(f"{d['ad']} {d['nesne']} ({d['sonuc'][:60]})" for d in done if not d["ok"]) or "yok"
            try:
                from core.live_voice import generate_live_reaction
                line = generate_live_reaction(
                    f"Eray şunu dedi: «{text}». Yaptıkların (sistem doğruladı): {ok_txt}. Yapamadıkların: {bad_txt}. "
                    "Kendi sözünle çok kısa karşılık ver; yapamadığını yaptım deme. Söylenecek bir şey yoksa yalnız "
                    "[SESSIZ] yaz.", fallback="")
            except Exception:  # noqa: BLE001 — cümle üretilemezse susar (hazır cümle yok)
                line = ""
            if line:
                print(f"\nLUCY > {line}")
                send_chat("assistant", line)
                _keep_in_history(text, line, anlam)
                _say(speaker, line, "hızlı iş")
            return "continue"
        if kind == "hizli_gec":
            return _apply_late_quick(anlam)
        return "full"

    def _apply_late_quick(anlam):
        """A quick action whose understanding arrived after her chat line began (`_late_verdict`): done now, silently (she
        already spoke; no `generate_live_reaction` on success, so no double speech). `run_quick_late` skips what would repeat
        (`tekrarla`, a gesture / walk her reply already did) and writes every failure to the action ledger, so her next turn
        knows. A failure also gets ONE short deferred line made from the real outcome (`_say(..., interrupt=False)`: it never
        cuts what is playing): she may have said "tamam" and must not be left having promised it.
        (Under `beden.anlama_oynatir` off a `beden` / `git` item is not run here: her tags do it. Remove that part with the setting.)"""
        from core.understanding.turn import run_quick_late

        quick_ran["anlam"] = anlam
        done = run_quick_late(anlam, turn_decision.get("t0") or 0.0)
        ok_txt = "; ".join(f"{d['ad']} {d['nesne']}".strip() for d in done if d["ok"]) or "yok"
        bad_txt = "; ".join(f"{d['ad']} {d['nesne']} ({d['sonuc'][:60]})" for d in done if not d["ok"])
        print(f"\n[ANLAMA] geç gelen hızlı iş: yapılan: {ok_txt}; yapılamayan: {bad_txt or 'yok'}")
        if not bad_txt:
            return "continue"
        try:
            from core.live_voice import generate_live_reaction
            line = generate_live_reaction(
                f"Az önce bir şey söyledin ama Eray'ın istediği iş (anlama geç geldi) şöyle sonuçlandı. Yaptıkların (sistem "
                f"doğruladı): {ok_txt}. Yapamadıkların: {bad_txt}. Söylediğin sözle çelişiyorsa kendi sözünle çok kısa ve "
                "dürüst düzelt; yaptım deme. Söylenecek bir şey yoksa yalnız [SESSIZ] yaz.", fallback="")
        except Exception:  # noqa: BLE001 — a line that cannot be made stays unsaid (the ledger fact still reaches her)
            line = ""
        if line:
            print(f"\nLUCY > {line}")
            send_chat("assistant", line)
            _keep_in_history("", line, anlam, his_row=False)
            _say(speaker, line, "geç hızlı iş", interrupt=False)
        return "continue"

    def _ask_late_unclear(text, answer):
        """After a finished turn (`run_task_with_live_voice` flagged it, once): the understanding arrived too late to stop
        the turn and read the words as unclear. She answered / spoke already; now she asks the clarifying question through
        the same door as the voice path (`_ask_clarification`: one pending question, her own words), told what she said."""
        anlam = turn_decision.get("unclear")
        turn_decision["unclear"] = None
        if anlam is None:
            return
        said = " ".join(str(answer or "").split())
        _ask_clarification(anlam, text, speaker, note=f"Bu turda zaten şunu söyledin: «{said}»" if said else "", said=said)

    def run_task_with_live_voice(user_text, anlam_box=None, gate_turn=True, *, fresh_remote=False):
        turn_decision["kind"] = None
        turn_decision["late"] = False   # set by `_gate` when the understanding missed its wait (chat went on provisionally)
        turn_decision["unclear"] = None   # the understanding, when the finished turn must still ask (`_late_unclear`)
        turn_decision["after"] = None     # "uyu" | "kapan" | "hizli_gec" the late understanding asked for (`_late_verdict`)
        turn_decision["t0"] = time.time()  # the turn began (a walk started since is hers already: `run_quick_late`)
        try:
            from soul.safety_shield import reset_kill_switch; reset_kill_switch()
        except Exception:
            _swallowed()
        try:
            from core import metrics as _metrics
            _metrics.begin_turn(user_text)
        except Exception:
            _metrics = None
            _swallowed()
        # ADR-043 A3b: router ve fast_lane kelime kapıları yok. Şerit (sohbet/araç/iş yönetimi) anlamdan çıkar ve
        # beynin TurnPlan'ı tek otoritedir; döngü şeridi `on_lane` ile öğrenir. Anlam henüz yoksa tur sohbette akar,
        # anlam araç derse hiçbir cümle söylenmeden aynı tur araç şeridine geçer (sohbet turunda ek gecikme yok).
        mode = {"tool": False}

        state = {
            "last_cue_at": 0.0,
            "spoke_live": False,
            "streamed": False,
            # start_stream() kullanıcı konuşurken False dönerse cümleler burada bekler.
            "pending_sentences": [],
            # Barge sırasında üretilen ama henüz söylenmemiş cümleler.
            "resume_tail": [],
            "resumed": False,
            # The cut (speaker interrupt record) and what he said while her line stood cut: her facts at the resume.
            "cut": None,
            "heard": [],
        }
        barge_state.clear("yeni tur başladı")
        task_status = {"text": "Hazırlanıyorum"}
        task_done = threading.Event()
        approval_pending = threading.Event()
        cancel_event = threading.Event()
        pause_event = threading.Event()
        approval_q = queue.Queue()
        result_box = {"answer": "", "error": None, "next_text": None}
        ek_keys = []   # CT1 B5: süren işe ek söz konan (tur, iş) kimlikleri (tur sonunda tüketilmeyen ek alınır)
        told = []      # interjections the live line handled (see `_unanswered_notes`): nothing he says may vanish

        def on_status_update(text):
            task_status["text"] = text

        def on_lane(lane):
            """Beyin şeridi kesinleştirdi (anlamdan). Tur cevap gerektirmiyorsa (başkasına söylendi, geri bildirim, hızlı
            iş, uyku…) False → beyin turu bitirir, hiçbir araç çalışmaz (A3a'nın araçtan önceki kapısı)."""
            mode["tool"] = lane in ("tool", "manage")
            if mode["tool"] and state["streamed"]:
                # Late understanding (lane.LaneGate): a chat sentence was already spoken before the lane was known. Close
                # that stream so the work turn's own answer is voiced normally, not taken for "already said".
                try:
                    speaker.end_stream()
                except (OSError, RuntimeError, AttributeError, ValueError):
                    _swallowed()
                state["streamed"] = False
            return _gate(wait_sec=0.0)

        def _gate(wait_sec=3.0):
            """ADR-043 A3a: tur Anlama'yla paralel başlar; konuşmadan/araç çalıştırmadan ÖNCE anlamın kararı beklenir.
            Söz Lucy'ye değilse, yalnız geri bildirimse ya da uyku/kapanma/hızlı işse tur sessizce iptal edilir."""
            if anlam_box is None:
                return True
            if not gate_turn:
                # A typed / phone turn is for her whatever the addressee reading says, so nothing gates it; but an understanding
                # that is ALREADY here and says "unclear" is applied like a voice turn's: she asks instead of answering first
                # and asking after (review S4). No waiting here: a later arrival is `_late_unclear`'s.
                # Only while nothing was said yet: an understanding that lands mid-stream must not cut a half-spoken answer
                # and speak over it; it is the late path's (`_late_verdict` / `_late_unclear`, applied after the turn).
                said_already = state["streamed"] or state["pending_sentences"] or state["resume_tail"]
                if turn_decision["kind"] is None and anlam_box["ev"].is_set() and not said_already:
                    from core.understanding.turn import decide_turn
                    # A quick action he typed for her ("biraz kenara çekil") is done by the loop too, like a spoken one: the
                    # chat lane has no hands for it and its `need_hands` is refused for a quick-action turn (live
                    # 2026-12-12: she said a filler line and did not move).
                    # (A `beden` / `git` item is her tags' since `beden.anlama_oynatir` is off: `decide_turn` answers "cevap" for
                    # it, so this special case serves reflex items and the rollback only. Remove with beden.anlama_oynatir.)
                    _typed = decide_turn(anlam_box["anlam"])
                    # Fresh Qt/HTTP input has a normal reading now. Never replay a carried control.
                    if _typed in ("netlestir", "hizli") or (fresh_remote and _typed in ("uyu", "kapan")):
                        turn_decision["kind"] = _typed
                if turn_decision["kind"] in ("netlestir", "hizli", "uyu", "kapan"):
                    cancel_event.set()
                    return False
                return True
            if turn_decision["kind"] is None:
                one = _turn_verdict.of(anlam_box)
                if one is not None:
                    # Lean: the turn's one clock, decided kind and late flag (core/turn/verdict.py). The lane gate waited
                    # to the same deadline already, so this call waits only for what is left of it (nothing, usually).
                    turn_decision["kind"] = one.decide(cap=wait_sec)
                    turn_decision["late"] = one.late
                else:
                    anlam_box["ev"].wait(wait_sec)
                    from core.understanding.turn import decide_turn
                    if anlam_box["ev"].is_set():
                        turn_decision["kind"] = decide_turn(anlam_box["anlam"])
                    else:
                        # The understanding did not arrive in time: chat goes on provisionally (kind stays "cevap" so no
                        # later sentence waits again), but the turn is marked late: when the understanding lands it may
                        # still say "unclear" (`_late_unclear`), and then Eray is asked instead of the turn just having
                        # been a chat line.
                        turn_decision["kind"] = "cevap"
                        turn_decision["late"] = True
            if turn_decision["kind"] != "cevap":
                cancel_event.set()
                return False
            return True

        def _is_late():
            """The turn's chat line began before the understanding arrived. Lean: the verdict's one flag; off: `_gate`'s."""
            one = _turn_verdict.of(anlam_box)
            return one.late if one is not None else bool(turn_decision.get("late"))

        def _late_verdict():
            """"uyu" | "kapan" | "hizli_gec" (or None) when the understanding of a turn whose chat line went on before it
            arrived says Eray asked her to sleep / to close the program / for a quick action. "uyu" / "kapan": the 3 s timeout
            fixed a spoken turn as "cevap" (`late`), so the loop applies the verdict after the turn through
            `_apply_turn_decision` (it speaks its own line, which replaces the provisional chat line: that answer was to a
            different question). "hizli_gec": a quick action (walk, body gesture, volume...) is done after the turn WITHOUT a new
            spoken line, for a `late` spoken turn and a typed / phone turn (`gate_turn` False) alike: nothing else applies it
            (the chat lane has no hands for it). Never for a turn that entered the tool lane (it does the work), one whose
            quick actions the loop already ran (`quick_ran`: a quick path that handed the words to a full turn), or one that
            only asks to repeat (`tekrarla` would speak). A late "not for her" / feedback changes nothing (what she said is
            recorded, her clip is not cut; the brain's `_foreign` keeps the words out of his history)."""
            if anlam_box is None or mode["tool"] or turn_decision["kind"] not in (None, "cevap"):
                return None
            late = _is_late()
            anlam = anlam_box.get("anlam") if anlam_box["ev"].is_set() else None
            if anlam is not None and not cancel_event.is_set() and quick_ran["anlam"] is not anlam:
                from core.understanding.turn import posture_with_quick
                if posture_with_quick(anlam):
                    # "otur ve sesi kıs": the turn went to her full reply (her posture tag is her hand), so the quick items
                    # of the same words are done silently after it, not lost with the quick lane (review W2A S2).
                    return "hizli_gec"
            if not late and gate_turn:
                return None
            if anlam is None:
                return None
            one = _turn_verdict.of(anlam_box)
            if one is not None:   # lean: the one decided kind
                kind = one.kind()
            else:
                from core.understanding.turn import decide_turn
                kind = decide_turn(anlam)
            if kind in ("uyu", "kapan"):
                return kind if late or (fresh_remote and not cancel_event.is_set()) else None
            if kind == "hizli" and quick_ran["anlam"] is not anlam and any(h.ad != "tekrarla" for h in anlam.hizli_eylem):
                return "hizli_gec"
            return None

        def _late_unclear():
            """The finished turn's understanding (or None) when Eray's words were unclear to the understanding ("netlestir")
            and the turn did not stop for it: chat went on before the understanding arrived (`late`), or the turn is typed /
            from the phone (`gate_turn` False: nothing gates it). `decide_turn` answers "netlestir" for a work request it
            could not read WITHOUT looking at `kime`: the words may have been for someone else or of unclear addressee too, so
            the question carries that fact (`_ask_clarification`). Never for a turn that entered the tool lane, was cancelled,
            or already stopped for the question (`_apply_turn_decision`: kind "netlestir")."""
            if anlam_box is None or cancel_event.is_set() or mode["tool"]:
                return None
            if turn_decision["kind"] not in (None, "cevap") or not (_is_late() or not gate_turn):
                return None
            anlam = anlam_box.get("anlam") if anlam_box["ev"].is_set() else None
            if anlam is None:
                return None
            one = _turn_verdict.of(anlam_box)
            if one is not None:   # lean: the one decided kind
                return anlam if one.kind() == "netlestir" else None
            from core.understanding.turn import decide_turn
            return anlam if decide_turn(anlam) == "netlestir" else None

        def on_sentence(sentence):
            # False = this sentence's turn is cancelled / not for her / not a chat turn: `_wrap_directives` then lets none of
            # the body tags riding on it (posture, gesture, emotion) act (review W2A M1). None = taken (spoken or queued).
            # Keep composing into the barge queues below. Only tool dispatch waits for interpretation.
            if cancel_event.is_set():
                return False
            if not _gate():
                return False
            # A work turn's answer is heard sentence by sentence too, the moment the brain has it (2026-12-16; it used to be
            # dropped here and voiced as one clip after the whole turn). In the tool lane the brain hands over only its answer
            # or a round it streams (core/turn/answer_stream.py); a streamed status line is closed when the tool starts.
            # One line per sentence handed to the speaker from the stream: a turn may end with no `LUCY >` line (it returns
            # nothing) and what she said aloud must still be in the console/log. A distinct label: `LUCY >` is the turn's
            # answer line (the day digest reads it), this is the stream, so her words are never counted twice.
            print(f"\nLUCY (AKIŞ) > {sentence}")
            if barge_state.halted:
                # Ses kesildi ama LLM üretmeye devam ediyor: cümleyi kaybetme.
                if state["streamed"]:
                    state["resume_tail"].append(sentence)
                else:
                    state["pending_sentences"].append(sentence)
                return
            if not state["streamed"]:
                if mode["tool"]:
                    _after_current_line()   # a work turn's lines queue: a new stream never cuts her status line
                # Kullanıcı konuşuyorsa akış başlamaz (False); cümleyi kaybetme,
                # sonraki cümlede akış açılınca biriktirilenleri sırayla gönder.
                if speaker.start_stream(composed_at=turn_decision.get("t0")) is False:   # canli_soz: she composed at the turn's start
                    state["pending_sentences"].append(sentence)
                    return
                state["streamed"] = True
                pending = list(state["pending_sentences"])
                state["pending_sentences"].clear()
                for item in pending:
                    speaker.push_stream(item)
            speaker.push_stream(sentence)

        def _after_current_line(limit=LINE_QUEUE_SEC):
            """A work turn: the line she is saying (a status line from `on_progress`, or a narrated round whose stream ended at
            the tool start) is finished before the next stream opens: `start_stream` stops what plays (review 12-16: "Spotify'ı
            açı—" then "Açtım."). Bounded; a stop or a barge-in ends the wait (the barge path owns what follows)."""
            end = time.monotonic() + limit
            while speaker.is_speaking() and time.monotonic() < end and not cancel_event.is_set() and not barge_state.halted:
                time.sleep(0.05)

        def _turn_is_hers():
            """The gate without a sentence: a reply that is only body tags has no sentence to ask it (`_wrap_directives`)."""
            return not cancel_event.is_set() and _gate()

        on_sentence.gate_probe = _turn_is_hers

        def _resume_from_barge():
            """A cut answer goes on only as she decides (2026-12-13 voice harness: a "dur bi saniye" hold came back ~11 s
            later as the verbatim rest in ONE 41 s clip). Nothing understood was said meanwhile (a cough, a filtered sound):
            her own words go on where they stopped. He said something (`state["heard"]`): once her answer is composed
            (`task_done`) she gets the facts of the cut (`live_voice.after_cut`) and what she says, or nothing, is hers.
            Either way one clip per sentence (`split_sentences`)."""
            if not barge_state.halted:
                return False
            heard = list(state["heard"])
            if heard and not task_done.is_set():
                return False   # her answer is still being composed: she decides on all of it at once
            intr = state["cut"] or speaker.get_last_interrupt() or {}
            remaining = (intr.get("remaining") or "").strip()
            tail = [
                s for s in (state["resume_tail"] + state["pending_sentences"])
                if s and s.strip()
            ]
            # Sentences held after a work turn's status stream closed are its next words (its answer, or a later round's
            # line): once replayed below they are what she said, and the caller must not voice the answer again.
            after_close = any(s and s.strip() for s in state["pending_sentences"])
            state["resume_tail"].clear()
            state["pending_sentences"].clear()
            state["cut"], state["heard"] = None, []
            if not remaining and not tail:
                # Henüz okunmuş bir şey yok; normal akış devam edebilir.
                barge_state.resume("kesilen cevap sürdürüldü")
                return False
            # Metni state'e aldık; start_stream başarısız olsa bile eski interrupt'ı
            # tekrar tekrar okumayalım.
            try:
                speaker.clear_last_interrupt()
            except Exception:
                _swallowed()
            if heard and mode["tool"] and not state["streamed"]:
                # A work turn's cut line was a status line; its answer, voiced by the caller, is what comes next. (A cut
                # answer of a work turn is its stream, `state["streamed"]`: she decides on it below, as on a chat answer.)
                barge_state.clear("kesilen durum satırı")
                return True
            from voice.speaker import split_sentences
            parts = split_sentences(remaining) + tail
            if heard:
                from core.live_voice import after_cut
                line = after_cut(intr, tail, heard)
                if not line:   # her choice (or nothing could be made): the unsaid stays a fact for a later "devam et"
                    last_interrupt[0] = dict(intr, remaining=" ".join(([remaining] if remaining else []) + tail))
                    barge_state.clear("kesilen cevaba dönmedi")
                    state["cut_let_go"] = True   # the caller must not voice the whole answer again (`stream_ok`)
                    print("\n[LUCY] Kesilen cevaba dönmedi.")
                    return True
                parts = split_sentences(line)
            if speaker.start_stream(composed_at=turn_decision.get("t0")) is False:
                # Kullanıcı hâlâ konuşuyor: metni kaybetme, sonra tekrar dene (she decides again then).
                state["resume_tail"] = ([remaining] if remaining else []) + tail
                state["cut"], state["heard"] = (dict(intr, remaining=""), heard) if heard else (None, [])
                return False
            barge_state.resume("kesilen cevap sürdürüldü")
            if not mode["tool"] or after_close:   # a cut status line alone is not a work turn's answer: that is voiced after
                state["streamed"] = True
            state["resumed"] = True
            if heard:
                print(f"\nLUCY (DEVAM) > {line}")
                send_chat("assistant", line, tur="devam")
            for item in parts:
                speaker.push_stream(item)
            return True

        def on_progress(progress_text):
            now = time.monotonic()
            if speaker.is_speaking() or state["streamed"]:
                return
            if (now - state["last_cue_at"]) < 5.0:
                return
            state["last_cue_at"] = now
            print(f"\nLUCY (DURUM) > {progress_text}")
            try:
                from core import latency
                latency.status_line()   # measurement only: the next audio start is this line, not an answer
            except (ImportError, AttributeError):
                _swallowed()
            speaker.speak(progress_text, block=False)

        stream_lock = threading.Lock()

        def on_tool_start(tool_name):
            """CT1 B1: araç başlarken dolgu bekleme sözü yok (iş kendini anlatmaz; ana cevap gelir). Sentences the brain streamed
            before a tool starts were a status line (its round went on to call tools, core/turn/answer_stream.py): that
            stream ends once they are said, so the work's own answer is voiced as its own line, not taken for "already said"
            (the same close `on_lane` does for a late escalation). Tools of one round may start in parallel: closed once."""
            del tool_name
            with stream_lock:
                if not (mode["tool"] and state["streamed"]):
                    return
                state["streamed"] = False
            try:
                speaker.end_stream()
                from core import latency
                latency.streamed_status()   # measurement only: that sound was a status line, not her answer
            except (ImportError, OSError, RuntimeError, AttributeError, ValueError):
                _swallowed()

        on_approval = _queued_approval(approval_q, approval_pending, cancel_event)   # iş durunca bekleyen onay RET (R13-2)

        def worker():
            # Tur ölçümü worker thread'inde de görünmeli: javris_turu + araç süreleri.
            try:
                if _metrics is not None:
                    _metrics.attach_turn()
            except Exception:
                _swallowed()
            t_llm = time.monotonic()
            try:   # the turn gate of a tags-only reply, on the thread that runs `ask` (the brain's timing wrapper hides `gate_probe`)
                from core.turn import speech as _speech
                _speech.set_gate_probe(_turn_is_hers)
            except (ImportError, AttributeError):
                _swallowed()
            try:
                # Adım 4 köken: Eray'ın turu (ses / telefon / LAN token'lı istek; hepsi bu kuyruktan). Anlam sesli
                # turda beyinle paralel netleşir → plan henüz yok: istek Eray'ın sözü, aileler boş. Yetki beynin
                # koştuğu BU iş parçacığında hazırlanır, tur başı tüketir.
                with _provenance.staged(_provenance.eray_turn(user_text)):
                    result_box["answer"] = jarvis.ask(
                        user_text,
                        on_tool_start=on_tool_start,
                        on_approval=on_approval,
                        on_progress=on_progress,
                        cancel_event=cancel_event,
                        pause_event=pause_event,
                        on_status_update=on_status_update,
                        on_sentence=on_sentence,
                        voice_mode=True,
                        anlam_box=anlam_box,
                        on_lane=on_lane,
                    )
            except Exception as exc:
                result_box["error"] = str(exc)
            finally:
                try:
                    if _metrics is not None:
                        _metrics.add_stage("javris_turu", time.monotonic() - t_llm)
                except Exception:
                    _swallowed()
                if state["streamed"]:
                    speaker.end_stream()
                task_done.set()

        hold = (anlam_box or {}).get("voice_hold")
        if hold is None and anlam_box is not None:
            from core.turn.voice_draft import SpeechHold
            hold = anlam_box["dispatch_hold"] = SpeechHold()
        remote_pending = threading.Event()
        remote_pending_lock = threading.Lock()
        remote_callback = None
        previous_remote_callback = None
        try:
            import server as _server

            previous_remote_callback = _server.on_remote_command

            remote_callback = _remote_interruption_callback(
                hold, remote_pending, remote_pending, remote_pending_lock, previous_remote_callback,
            )
            with _server.remote_command_effect_lock:
                _server.on_remote_command = remote_callback
                if not _server.remote_queue.empty():
                    remote_callback(None)
        except (ImportError, AttributeError):
            _swallowed()
        active_task["voice_hold"] = hold
        t = threading.Thread(target=worker, daemon=True)
        t.start()
        active_task["task"] = (cancel_event, t, approval_q)   # Ctrl+C bu döngünün içinde gelirse iş durur (R9-2)

        while not task_done.is_set():
            _release_dispatch_hold(hold, remote_pending)   # previous interruption fully handled, including any addendum
            try:
                tool_name, arguments, resp_event, box = approval_q.get_nowait()
                approval_pending.clear()
                from mind import approval
                # CT1 B6: konsola ham argüman (dosya içeriği, tam yol, komut) dökülmez; araç adı + işin insan dilindeki hali.
                print(f"\n[SESLİ ONAY] Araç: {tool_name} | {approval.describe(tool_name, arguments)}")
                # ADR-043 (canlı test 2026-11-19: "Ne için lazım onay?" onay sayılıp komut çalışmıştı): onay bir konuşma;
                # iş yalnız Eray'ın sözündeki KANITLA yapılır. Soru → Lucy açıklar ve yeniden sorar; değişiklik/koşul →
                # yapılmaz ve Eray'ın sözü + anlamı araç sonucuyla modele gider (plan değişir). Cevapsız/anlaşılmaz = yapılmaz.
                result = approval.converse(speaker, listener, tool_name, arguments, request=user_text)
                print(f"ERAY (ONAY) > {'izin' if result else 'yapılmadı'} | {result.note}")
                if result.stop:   # CT1 B5: iş defterde nedeniyle durur (işçi iptali görmeden önce)
                    _stop_task(cancel_event, {"running": _turn_running(t)},
                               neden=f"Eray onay sorusunda durdurdu: «{result.reply}»")
                if _approval_followup(result, cancel_event):
                    # Onay cevabında "dur/vazgeç": iş yapılmaz VE görev durur (araç döngüsü başka yol denemez).
                    box["approved"] = result
                    resp_event.set()
                    barge_state.clear("durdur/yeni komut")
                    pause_event.clear()
                    speak_live_event(speaker, "Eray onay sorusuna durmanı söyledi; işi bıraktın.", "Durdum.",
                                     cache_key="stopped")
                    if result.next_text and not result_box["next_text"]:
                        # CT1 B6: "onu boşver, şunu yap" — yeni hedefli söz sonraki tur (araya giren söz yoluyla
                        # aynı); anlamı taşınır (yeniden anlaşılıp vazgeç ikinci kez başka işe uygulanmaz).
                        result_box["next_text"] = result.next_text
                        _ev = threading.Event()
                        _ev.set()
                        carried.update(text=result.next_text, box={"ev": _ev, "anlam": result.anlam, "applied": []})
                    break
                # CT1 B1: onay sonrası "başlıyorum" dolgu sözü yok — onay sorusunu Lucy kendi sözüyle sordu; iş başlar,
                # ana cevap gelir (canlı test 3b'deki "İşlem tamam" uydurması da bu sözden doğuyordu).
                # CT1 B6: onay cevabındaki ek hedef (onay da ret de olsa; karar Anlama'dan) koşan turun ek kutusuna girer
                # ve defterde işe yazılır — araçlı turda olduğu gibi aynı yardımcı. Kutuya işçi sürmeden ÖNCE konur:
                # beyin onay sonucundan sonraki ajan turunda okur. Turun defter kimliği yoksa ek sonraki tur olur.
                for said in result.extra:
                    # Adım 4 Görev 8: ekin anlamı → aileleri koşan turun kapsamına (`_add_to_turn`)
                    ek = _add_to_turn(said, user_text, {"anlam": result.anlam}, t, anlam_box, kaynak="onay")
                    if ek[0] == "ek":
                        if ek[1:] not in ek_keys:
                            ek_keys.append(ek[1:])
                        print(f"\n[LUCY] Onay cevabındaki ek işe eklendi: {said}")
                    elif not result_box["next_text"]:
                        result_box["next_text"] = said
                box["approved"] = result
                resp_event.set()
                continue
            except queue.Empty:
                pass  # beklenen durum: onay bekleyen araç yok (swallowed.log'u şişirmesin)

            # T9 (D12): a phone/web command during the turn is an interruption like a spoken one (same understanding
            # path), not a message queued behind the turn. The mic wait wakes every _ARA_YOKLAMA_SN to look.
            remote_i = pop_remote_command()
            if remote_i:
                try:
                    import server as _server

                    with remote_pending_lock:
                        if _server.remote_queue.empty():
                            remote_pending.clear()
                except (ImportError, AttributeError):
                    remote_pending.clear()
                if hold:
                    hold.begin()
                interruption = remote_i
                listener.last_hearing_hint = None   # typed words carry no hearing hint (no stale one from the mic)
            else:
                interruption = listener.listen_once(
                    timeout=_ARA_YOKLAMA_SN,
                    silence_duration=0.85,
                    is_speaking_fn=speaker.is_speaking,
                    on_speech_start=_stop_speaking_on_user_voice,
                    barge_in_multiplier=barge_mult,
                    **_hint_kw,
                    abort_event=task_done,
                    wake_event=remote_pending,
                    smart_endpoint=False,
                    drain_keep=drain_keep,
                )
                if interruption is None and not task_done.is_set() and not approval_pending.is_set():
                    # The bounded poll ended with nothing heard: the old unbounded wait would still be listening, so
                    # nothing resumes here (a halted answer after "bekle" must not restart every poll).
                    continue

            if not interruption or (not remote_i and not _is_valid_speech(interruption)):
                _resume_from_barge()
                continue

            print(f"\nERAY ({'TELEFON' if remote_i else 'ARA'}) > {interruption}")   # the phone UI shows it already
            # ADR-043 A3a: araya giren sözün kararı ANLAMDAN (eskiden PAUSE/RESUME/STOP/BARE_STOP/is_ack/is_for_jarvis/
            # is_command kelime kapıları). İş arkada sürer; anlamayı beklemek güvenlidir. Davranış değişiklikleri
            # (sessizlik vb.) _start_understanding içinde uygulanır. Tur 7: süren iş defterdedir; vazgeç kimlikle (süren
            # işin kimliği → iş durur ve kapanır; başka işin kimliği → yalnız o kapanır, iş sürer). Yazılı modla aynı yol.
            from core.understanding.turn import quick_done, repeat_only, run_quick
            hearing = None if remote_i else _hearing_fact(getattr(listener, "last_confidence", None),
                                                         getattr(listener, "last_hearing_hint", None))
            box_i, act = _understand_interruption(interruption, user_text, task_status["text"], pause_event.is_set(),
                                                  worker=t, hearing=hearing, voice_level=None if remote_i else
                                                  getattr(listener, "last_voice_level", None))
            anlam_i = box_i["anlam"]
            if barge_state.halted:   # her line stands cut: what he said is a fact for her choice at the resume
                state["cut"] = state["cut"] or speaker.get_last_interrupt()
                state["heard"].append({"text": interruption, "at": time.monotonic(),
                                       "gloss": str(getattr(anlam_i, "anlam", "") or "")})
            if act == "surdur":
                _resume_from_barge()
                continue
            if act == "kapan":
                # Tur 8 N5: görev sürerken "çıkış yap/programı kapat" → iş durur (defterde durduruldu), sonra döngü
                # vedalaşıp kapanır (`_apply_turn_decision("kapan")`, tur kararı üzerinden).
                barge_state.clear("durdur/yeni komut")
                _stop_task(cancel_event, box_i, neden=f"Eray programı kapattı: «{interruption}»")
                pause_event.clear()
                speaker.stop()
                turn_decision["kind"] = "kapan"
                break
            if act == "durdur":
                barge_state.clear("durdur/yeni komut")
                _stop_task(cancel_event, box_i, neden=f"Eray durdurdu: «{interruption}»")
                pause_event.clear()
                speaker.stop()
                # Tur 6 takip #2: belirsiz "bırak" → iş durur VE "hangi iş?" sorusu açılır.
                _after_stop(anlam_i, interruption, speaker)
                break
            if act == "duraklat":
                pause_event.set()
                if box_i.get("pause_with_add") and box_i.get("key"):
                    pending = _add_to_turn(interruption, user_text, box_i, t, anlam_box)
                    if pending and pending[0] == "ek":
                        if hold:
                            hold.revise()
                        if pending[1:] not in ek_keys:
                            ek_keys.append(pending[1:])
                speak_live_event(speaker, "Eray beklemeni istedi, durakladın.", "Bekliyorum.")
                continue
            if act == "devam":
                pause_event.clear()
                _resume_from_barge()
                continue
            if act == "hizli":
                if repeat_only(anlam_i):   # a bare "tekrarla" is the loop's reflex (`run_quick` skips it): what she was saying goes on (the cut part again)
                    if not _resume_from_barge() and not barge_state.halted:   # nothing was cut off (not "he is still talking"): her last line once more
                        prev = jarvis.last_reply()
                        if prev:
                            print(f"\nLUCY (TEKRAR) > {prev}")
                            send_chat("assistant", prev, tur="tekrar")
                            _say(speaker, prev, "tekrar")
                    continue
                done_q = run_quick(anlam_i)
                if quick_done(done_q):
                    _resume_from_barge()
                    continue
                act = "ekle"   # CT1: hızlı yoldan yapılamadı (ya da hiçbir şey yapılmadı) → söz ek olur (süren iş ölmez, söz kaybolmaz)
            # CT1 B5 (ADR-049): yeni hedef eski işi iptal etmez — süren işe eklenir (iş sürer); süren iş yoksa söz
            # turun kendi sözüyle birleşir ya da (salt sohbette) kendi turunda ele alınır. Yazılı yolla aynı yardımcı.
            ek = _add_to_turn(interruption, user_text, box_i, t, anlam_box) if act == "ekle" else None
            if ek and ek[0] == "ek":
                if hold:
                    hold.revise()
                if box_i.get("resume_after_add") and ek[2] == box_i.get("running"):
                    pause_event.clear()
                if ek[1:] not in ek_keys:
                    ek_keys.append(ek[1:])
                print(f"\n[LUCY] Süren işe eklendi: {interruption}")
                _resume_from_barge()
                continue
            if not ek and act != "yeni_istek" and not mode["tool"] and (not _addressed_understood(box_i)
                                                                         or _unclear_repeat(box_i)):
                # Chat lane, words nobody understood (or understood as not for her), or a bare "Efendim?" of unclear addressee
                # (a repeat of the line she is saying: a turn of its own would cut it): they stop nothing and open no turn
                # (`decide_interruption`: "anlaşılamayan söz … yeni tur da açmaz"; H1). Her answer simply goes on.
                _note_unread(interruption, box_i)   # heard but not read: a fact for her next turn (A8)
                _resume_from_barge()
                continue
            if ek or act == "yeni_istek" or not mode["tool"]:
                # Yeni bir iş/soru: mevcut işi bırak, söz kendi turunda ele alınsın.
                barge_state.clear("durdur/yeni komut")
                _stop_task(cancel_event, box_i, neden=f"Eray'ın araya giren yeni isteği: «{interruption}»")
                pause_event.clear()
                speaker.stop()
                if ek and ek[0] == "birlesik":
                    result_box["next_text"] = ek[1]
                    carried.clear()   # birleşik söz yeniden anlaşılır (ek sözün tek başına anlamı taşınmaz)
                    carried["gate"] = ek[1]   # …and runs gated: a join the understanding reads as "ask first" / not for her stops
                    print("\n[LUCY] Ek isteğin bu isteğe katıldı; ikisini birlikte ele alıyorum.")
                    break
                result_box["next_text"] = interruption
                carried.update(text=interruption, box=box_i)   # yeni tur bu anlamı kullanır (yeniden anlaşılmaz)
                if act != "yeni_istek":
                    carried["gate"] = interruption   # the chat-lane "durum" carry (H1): the next turn runs gated
                print("\n[LUCY] Mevcut iş bırakıldı, yeni isteğine geçiyorum.")
                break
            elif _interruption_change_reply(anlam_i, interruption, speaker, box_i["applied"]):
                # Tur 6 takip #1: defterdeki başka bir iş kapandı; süren iş sürer, Lucy kapanışı söyler.
                state["spoke_live"] = True
                barge_state.clear("durdur/yeni komut")
            else:
                live_reply = jarvis.quick_status_reply(interruption, task_status["text"], anlam_box=box_i)
                if task_done.is_set():
                    # The job finished while the live line was being made: the line is stale (her real answer is
                    # already on its way). Not spoken (and nothing of it is committed as said: `quick_status_reply`
                    # returns an uncommitted line); his words get a real answer as the next turn, after what another
                    # branch already queued (two texts are joined, understood together). Only words the understanding
                    # read as addressed to her are queued (H1): an unread / not-for-her line is dropped.
                    if _addressed_understood(box_i):
                        result_box["next_text"] = _queue_next(result_box["next_text"] or "", interruption, carried, box_i)
                    else:
                        _note_unread(interruption, box_i)   # heard but not read: a fact for her next turn (A8)
                    continue
                told.append({"key": _tell_job(box_i, interruption, live_reply),   # the running job must know what he said and what she said
                             "text": interruption, "aloud": bool((live_reply or "").strip()), "box": box_i})
                if not (live_reply or "").strip():
                    _resume_from_barge()
                    continue
                _commit_live(live_reply)   # handed to the speaker from here on: only now it counts as said
                print(f"\nLUCY (CANLI) > {live_reply}")
                state["spoke_live"] = True
                barge_state.clear("durdur/yeni komut")
                send_chat("assistant", live_reply, tur="canlı durum")
                _keep_in_history(interruption, live_reply, anlam_i)
                _say(speaker, live_reply, "canlı durum")

        active_task.pop("voice_hold", None)
        try:
            import server as _server

            if remote_callback is not None and _server.on_remote_command is remote_callback:
                _server.on_remote_command = previous_remote_callback
        except (ImportError, AttributeError):
            _swallowed()
        if hold:
            hold.release()
        active_task.pop("task", None)
        _refuse_pending(approval_q)   # döngü çıktı ("dur" onayda / araya giren söz): karşılanmamış onay kalmaz (R13-2)
        t.join(timeout=2.0)
        unclear_left = []   # words of unclear addressee the job never read: gated next turn, never joined with his (MF1)
        left = _leftover_addenda(ek_keys, keep=cancel_event.is_set(), unclear=unclear_left)   # CT1 B5 + final N2
        if left and not result_box["next_text"] and not cancel_event.is_set():
            result_box["next_text"] = left
        quiet = _unanswered_notes(told)   # words nobody answered (live line silent, job never read them): the next turn
        if quiet and turn_decision["kind"] != "kapan":
            for q_text, q_box in quiet:   # after what is already queued; one text keeps its understanding, two are joined
                result_box["next_text"] = _queue_next(result_box["next_text"] or "", q_text, carried, q_box)
        if unclear_left and turn_decision["kind"] != "kapan" and not cancel_event.is_set():
            result_box["next_text"] = _queue_unclear(result_box["next_text"] or "", unclear_left, carried)

        # Görev, barge sırasında bittiyse ve resume hâlâ yapılmadıysa şimdi tamamla.
        if barge_state.halted and not cancel_event.is_set():
            _resume_from_barge()
        if state["resumed"]:
            speaker.end_stream()

        # Tur süresi özeti: logs/metrics.jsonl + tek satır konsol logu (hangi aşama yavaş, görünür olsun).
        try:
            if _metrics is not None:
                _summary = _metrics.end_turn()
                if _summary:
                    print(_summary)
        except Exception:
            _swallowed()

        if result_box["error"]:
            return f"Bir hata oluştu: {result_box['error']}", False, result_box["next_text"]
        if cancel_event.is_set():
            return None, False, result_box["next_text"]
        turn_decision["unclear"] = _late_unclear()   # the caller asks AFTER it has shown / spoken her answer line
        turn_decision["after"] = _late_verdict()     # …and applies a late sleep / close the same way
        # Yalnızca gerçekten başlamış VE hâlâ çalan/tamamlanmış akış varsa "zaten
        # seslendirildi" say. Erken kesilen akışta final cevap tekrar okunabilsin.
        try:
            stream_ok = bool(
                state["streamed"]
                and (speaker.is_speaking() or speaker.stream_completed() or state.get("cut_let_go"))
            )
        except Exception:
            stream_ok = bool(state["streamed"])
        return result_box["answer"], stream_ok, result_box["next_text"]

    active_chat = True
    pending_text = None
    # Dinleme kısa aralıklarla yoklanır: hatırlatma/arka plan bildirimleri en geç ~1.5 sn'de teslim edilir
    # (eskiden listen_once 45 sn / uykuda süresiz bloklanıyordu ve zamanı gelen hatırlatma hiç okunmuyordu).
    # Uyku penceresi: konuşma bittikten sonra 2,5 dk boyunca "Lucy" demeden devam edilebilir.
    IDLE_SLEEP_SEC = 150.0
    WATCH_IDLE_SLEEP_SEC = 600.0  # video izleme açıkken uykuya geçme süresi
    POLL_SEC = 1.5
    last_activity = time.monotonic()
    sleep_reason = _sleep_hearing.SLEEP_REQUESTED   # why she sleeps: idle (understands a nameless sentence) or asked (name only)
    sleep_probe = None   # an idle-asleep sentence without her name, handed to the awake branch to be understood
    lucy_spoke_at = None   # monotonic time she last spoke (a fact for the understanding of an idle-asleep sentence)

    def _video_watching():
        try:
            from tools import video
            return video.is_listening()
        except Exception:
            _swallowed()
            return False

    print("\n[Sesli mod aktif — Konuşabilirsin. Çıkmak için 'çıkış yap' veya Ctrl+C]")
    # Cartesia WS ısıtması yalnız Cartesia birincil sağlayıcıyken anlamlı; fish modunda
    # gereksiz bağlantı (ve kota bittiyse 402 → thread çökmesi) üretiyordu.
    if str(getattr(speaker, "provider", "")).strip().lower() not in ("fish", "auto"):
        try:
            threading.Thread(target=speaker._get_ws, daemon=True).start()
        except Exception:
            _swallowed()
    # One mind (2026-11-29): no separate opening line. Her own situation is read and her first look of this run is
    # woken; whether she says anything is her life loop's decision.
    from core.mind import self_loop as _self_loop
    from core import listening as _listening
    _self_loop.acilis()
    _after_greeting()   # T9 Q2: cut jobs are judged in the background after the greeting

    try:
        while True:
            # Tur bitti (her çıkış yolu buraya döner: cevap, yok say, dolgu, uyku, boş dinleme) → zemin boş.
            # Süren kendiliğinden söz talebine dokunmaz (urges.floor_set).
            set_floor("bos")
            # Eray's page sleep button (core/listening): apply his request, then report the real state each pass.
            _istek_uyu = _listening.take()
            if _istek_uyu:
                sleep_reason = _sleep_hearing.SLEEP_REQUESTED   # he asked for it: her name stays the key
            if _istek_uyu is not None and _istek_uyu == active_chat:
                active_chat = not _istek_uyu
                print("\n[Uyku modu: sayfadan]" if _istek_uyu else "\n[Uyandı: sayfadan]")
            _listening.note(not active_chat)
            # Barge'da kesilen cevap varsa bildirimlerden önce kaldığı yerden sürdür.
            _resume_if_halted()
            # C7: LLM speech rendering runs on the bg worker; this loop only speaks ready text (floor re-checked).
            _drain_bg_events(jarvis, speaker=speaker, listener=listener, async_render=True)
            if speaker.is_speaking():
                last_activity = lucy_spoke_at = time.monotonic()
            if not active_chat:
                try:
                    import server as _srv
                    if not _srv.remote_queue.empty():
                        active_chat = True  # telefondan yazıldı: uyku modundan çık
                        last_activity = time.monotonic()
                except Exception:
                    _swallowed()
            if active_chat:
                from_pending = bool(pending_text)
                heard_conf = None
                heard_hint = None   # CT1 B4 N2: tetiksiz kısık söz → "yankı olabilir" duyma ipucu (karar Anlama'nın)
                sleep_reason = _sleep_hearing.SLEEP_REQUESTED   # any sleep entered below but the idle one is one he asked for
                _probe = None
                # A queued carry-over turn goes first; a phone/web command waits in the queue for the next iteration (it used
                # to be popped here and thrown away when `pending_text` was set).
                remote_cmd = None if pending_text else pop_remote_command()
                if remote_cmd and not pending_text:
                    pending_text = remote_cmd
                    from_pending = True
                    active_chat = True
                if pending_text:
                    text = pending_text
                    pending_text = None
                    print(f"\nERAY (SES) > {text}")
                else:
                    # An idle-asleep sentence without her name (handed over below) is understood like an awake one.
                    _probe, sleep_probe = sleep_probe, None
                    text = _probe["text"] if _probe else listener.listen_once(
                        timeout=POLL_SEC,
                        wake_event=QueuedText,
                        silence_duration=_end_of_speech_sec(),
                        is_speaking_fn=speaker.is_speaking,
                        on_speech_start=_stop_speaking_on_user_voice,
                        barge_in_multiplier=barge_mult,
                        **_hint_kw,
                        smart_endpoint=True,
                        drain_keep=drain_keep,
                    )
                    heard_conf = listener.last_confidence
                    heard_hint = getattr(listener, "last_hearing_hint", None)
                    if _probe:   # what the microphone made of the sentence when it was heard asleep
                        heard_conf, heard_hint = _probe["conf"], _probe["hint"]
                    if text:
                        try:
                            import server as _srv_src
                            _srv_src.set_source("desktop")  # PC mikrofonundan konuşuldu: ses PC'de çalsın
                        except Exception:
                            _swallowed()
                        from core import claudetest as _ct
                        _ct.disarm()   # a spoken utterance is never a Claude test turn (channel flag only)

                if text is None:
                    # Yalnızca yoklama turu bitti: bildirimleri teslim edip dinlemeye devam et.
                    # Video birlikte izlenirken uykuya geçme: izleyiciler arada sessiz kalır, her seferinde "Lucy" demek zorunda kalma.
                    from core import mic_switch as _mic_switch
                    if _mic_switch.is_off():   # deaf by Eray's switch: silence is not "quiet", she stays awake
                        last_activity = time.monotonic()
                    idle_limit = WATCH_IDLE_SLEEP_SEC if _video_watching() else IDLE_SLEEP_SEC
                    if time.monotonic() - last_activity >= idle_limit:
                        active_chat = False
                        sleep_reason = _sleep_hearing.SLEEP_IDLE   # nobody asked for this sleep
                        print("\n[Uyku modu: 'Lucy' diyerek uyandırabilirsin]")
                    _resume_if_halted()
                    continue

                last_activity = time.monotonic()
                if not text or (not from_pending and not _is_valid_speech(text)):
                    _resume_if_halted()
                    continue
                # kullanıcı konuştu: Eray'ın sözü, sıra Lucy'de
                set_chat_hold(30, floor="lucy", turn="eray")

                if not from_pending:
                    print(f"\nERAY (SES) > {text}")
                    send_chat("user", text)
                norm_t = _norm(text)

                # Yalnızca dolgu sesi ("hmm", "ııı", "eee") ise LLM turu açma; boşa konuşup sohbeti bölmesin.
                if not from_pending and _FILLER_RE.match(norm_t.strip(" .!?…,")):
                    if _probe:   # a filler sound is no reason to leave idle sleep
                        active_chat, sleep_reason, last_activity = False, _sleep_hearing.SLEEP_IDLE, _probe["prev"]
                    _resume_if_halted()
                    continue

                # ADR-043 A3a: sözün kararı ANLAMDAN. Eskiden burada kelime kapıları vardı (programı kapatma/uyku alt
                # dizeleri, "dur/sus" kalıbı, "tamam" yutucu, hitap kalıbı, beden komutu kalıbı, veto, hızlı refleks):
                # biri yanlış eşleşince söz modele hiç ulaşmıyordu. Ses kesme (barge-in) akustik refleks olarak kalır.
                # A3c: düşük güvenle duyulmuş söz bir SİNYAL olarak anlamaya gider; iş isteyen ama emin olunamayan sözde
                # Lucy kendi sözüyle sorar (karar "netlestir"). Eskiden komut kalıbı + hazır teyit cümlesi + evet/hayır
                # kelime listesiydi.
                hearing = None if from_pending else _hearing_fact(heard_conf, heard_hint)
                _hints = {"duyma": hearing} if hearing else None
                if not from_pending:
                    level = _probe.get("level") if _probe else getattr(listener, "last_voice_level", None)
                    if level:
                        _hints = {**(_hints or {}), "ses_duzeyi": level}
                if barge_state.halted and not from_pending:
                    _hints = {**(_hints or {}), "lucy_su_an": "Lucy konuşurken Eray araya girdi. Ses kesildi."}
                if _probe:   # idle-asleep sentence: the same understanding call plus one context fact (no prompt change)
                    _hints = {**(_hints or {}), **_probe["fact"]}
                # Davranış değişiklikleri anlam gelince uygulanır; araya girip buraya dönen sözün anlamı taşınır.
                carry_gated = carried.get("gate") == text   # a microphone carry-over is checked like any spoken word (H1)
                anlam_box = _take_understanding(carried, text, hints=_hints, typed=bool(remote_cmd))
                # Memory recall (the embed is ~0.3 s) overlaps the understanding and this loop's own work for EVERY voice
                # turn, as soon as the transcript exists; `ask` takes it for the same text (never slower than inline).
                try:
                    jarvis.prefetch_memory(text)
                except Exception:  # noqa: BLE001 - no prefetch only means the turn recalls memory inline
                    _swallowed()
                if not from_pending and not _probe and not barge_state.halted:
                    from core import thin_core
                    thin_core.prepare_voice(anlam_box, text, _hints)
                if _probe:
                    # She is still asleep until the understanding says the words were for her: no reply is prepared before
                    # that (a late reading must never let her answer a sentence meant for someone else).
                    anlam_box["ev"].wait(_sleep_hearing.WAIT_SEC)
                    _wake, _why = _sleep_hearing.after_understanding(
                        anlam_box["anlam"] if anlam_box["ev"].is_set() else None)
                    if _wake == "sleep":
                        print("\n[UYKU] adsız söz " + ("Lucy'ye söylenmedi" if _why == "baska" else "anlaşılamadı")
                              + ", uykuda kaldı")
                        if _why == "baska":
                            _apply_turn_decision("yok_say", anlam_box["anlam"], text)   # same line as an awake sentence
                        try:
                            from core.turn import prefetch as _prefetch_sleep
                            _prefetch_sleep.discard("memory")
                        except Exception:  # noqa: BLE001 - an unused prefetch only expires
                            _swallowed()
                        active_chat, sleep_reason, last_activity = False, _sleep_hearing.SLEEP_IDLE, _probe["prev"]
                        set_chat_hold(20, floor="bos")
                        continue
                    print("\n[UYKU] adsız söz anlamayla uyandırdı")
                if barge_state.halted and not from_pending:
                    # Lucy'nin yarım kalmış cevabı var: söz yalnız geri bildirimse ya da başkasınaysa cevap kaldığı
                    # yerden sürsün diye yeni tur başlamadan anlamın kararı beklenir.
                    from core.understanding.turn import decide_turn as _decide_turn, holds_playback
                    from core.turn import prefetch as _prefetch
                    anlam_box["ev"].wait(4.0)
                    _pre = _decide_turn(anlam_box["anlam"]) if anlam_box["ev"].is_set() else "cevap"
                    if _pre in ("yok_say", "geri_bildirim"):
                        _prefetch.discard("memory")
                        if _pre == "geri_bildirim" and holds_playback(anlam_box["anlam"]):
                            barge_state.clear("sesin sürmesini istemedi")
                        else:
                            _resume_if_halted()
                        continue

                last_interrupt[0] = speaker.get_last_interrupt() or last_interrupt[0]
                set_state("thinking")
                # Telefon/klavye komutu Lucy'ye yazılmıştır: hitap kararı uygulanmaz; şerit ve araçlar yine anlamdan.
                answer, already_streamed, next_text = run_task_with_live_voice(
                    text, anlam_box, gate_turn=(not from_pending) or carry_gated, fresh_remote=bool(remote_cmd))
                if answer == "" and anlam_box.get("request_control"):
                    # No tool or history row yet. Reuse the normal control gate, including barge-in.
                    anlam_box = _start_understanding(text)
                    answer, already_streamed, following = run_task_with_live_voice(text, anlam_box, gate_turn=True)
                    if following:
                        next_text = _queue_next(next_text, following, carried) if next_text else following
                last_activity = time.monotonic()
                _kind = turn_decision["kind"]
                if _kind not in (None, "cevap"):
                    _flow = _apply_turn_decision(_kind, anlam_box["anlam"], text)
                    if _flow == "break":
                        break
                    if _flow == "sleep":
                        active_chat = False
                        continue
                    if _flow != "full":
                        if next_text:
                            # Words that arrived while this turn ran keep their own turn even when the turn itself ends
                            # without an answer (not for her, feedback, a quick act): on a call "…" to the friend and
                            # then "Lucy, …" used to lose the second sentence here (2026-12-08 rehearsal 5).
                            pending_text = next_text
                        set_chat_hold(20, floor="bos")
                        continue
                    # Hızlı yoldan yapılamadı ya da devam edilecek söz yok: söz tam turda ele alınır (iş kaybolmaz).
                    answer, already_streamed, next_text = run_task_with_live_voice(text, anlam_box, gate_turn=False)
                    if turn_decision["kind"] == "kapan":   # tam tur sürerken çıkış istendi (tur 8 N5)
                        _apply_turn_decision("kapan", None, text)
                        break
                if next_text:
                    pending_text = next_text
                if answer:
                    lucy_spoke_at = time.monotonic()
                    print(f"\nLUCY > {answer}\n")
                    send_chat("assistant", answer)
                    if not already_streamed:
                        # Kullanıcı o anda konuşuyorsa cevabı kaybetme; sonraki turda oku.
                        _say(speaker, jarvis.summarize_for_speech(answer), "cevap")
                _late = turn_decision.get("after")   # the understanding came too late to stop the turn: sleep / close now
                if _late:
                    _flow = _apply_turn_decision(_late, anlam_box["anlam"], text)
                    if _flow == "break":
                        break
                    if _flow == "sleep":
                        active_chat = False
                        continue
                _ask_late_unclear(text, answer)   # the understanding came too late to stop the turn: she asks now
                if not (speaker.is_speaking() or already_streamed):
                    set_state("idle")
                # cevap bitti: Lucy'nin sözü, zemin boş, sohbet canlı
                set_chat_hold(25, floor="bos", turn="lucy")
            else:
                # Uyku modunda bile Lucy bir bildirim okurken sen konuşmaya başlarsan sussun.
                text = listener.listen_once(
                    timeout=POLL_SEC,
                    wake_event=QueuedText,
                    silence_duration=_end_of_speech_sec(),
                    is_speaking_fn=speaker.is_speaking,
                    on_speech_start=_stop_speaking_on_user_voice,
                    barge_in_multiplier=barge_mult,
                    **_hint_kw,
                    smart_endpoint=True,
                    drain_keep=drain_keep,
                )
                if not text or not _is_valid_speech(text):
                    continue

                woke, command = extract_wake_command(text)
                _route = _sleep_hearing.asleep_route(woke, sleep_reason, _sleep_hearing.enabled())
                if _route == _sleep_hearing.ROUTE_UNDERSTAND:
                    # Idle sleep (nobody asked for it): the name is a fact in the sentence, not the key. The awake branch
                    # understands it next pass; she wakes only when the understanding says it was for her.
                    _quiet = time.monotonic() - last_activity
                    sleep_probe = {
                        "text": text, "prev": last_activity,
                        "conf": getattr(listener, "last_confidence", None),
                        "hint": getattr(listener, "last_hearing_hint", None),
                        "level": getattr(listener, "last_voice_level", None),
                        "fact": _sleep_hearing.dinleme_fact(
                            _quiet, (time.monotonic() - lucy_spoke_at) if lucy_spoke_at else None,
                            _video_watching()),
                    }
                    print(f"\n[UYKU] adsız söz anlamaya gitti: boşta uyku, {len(text.split())} kelime")
                    active_chat = True
                    continue
                if _route == _sleep_hearing.ROUTE_DROP:
                    # Countable; the words themselves are not logged here (a sentence dropped in his asked-for sleep was
                    # never printed before).
                    _why_drop = "istek" if sleep_reason == _sleep_hearing.SLEEP_REQUESTED else "bayrak_kapali"
                    print(f"\n[UYKU] adsız söz atlandı: neden={_why_drop}, {len(text.split())} kelime")
                    continue

                print(f"\n[Uyandı] ERAY (SES) > {text}")
                active_chat = True
                last_activity = time.monotonic()

                if command:
                    # ADR-043 A3a: uyandıran sözcük (ad) açık etkinleştirmedir; ardından gelen komutun kararı ANLAMDAN
                    # (eskiden programı kapatma alt dizesi burada da vardı).
                    level = getattr(listener, "last_voice_level", None)
                    anlam_box = _start_understanding(command, hints={"ses_duzeyi": level} if level else None)
                    set_floor("lucy")   # uyanma komutu → Lucy'nin sırası (döngü başı boşaltır)
                    answer, already_streamed, next_text = run_task_with_live_voice(command, anlam_box)
                    last_activity = time.monotonic()
                    _kind = turn_decision["kind"]
                    if _kind not in (None, "cevap"):
                        _flow = _apply_turn_decision(_kind, anlam_box["anlam"], command)
                        if _flow == "break":
                            break
                        if _flow == "sleep":
                            active_chat = False
                            continue
                        if _flow != "full":
                            if next_text:
                                pending_text = next_text   # words that arrived during the silent turn keep their turn
                            continue
                        answer, already_streamed, next_text = run_task_with_live_voice(command, anlam_box,
                                                                                       gate_turn=False)
                        if turn_decision["kind"] == "kapan":   # tam tur sürerken çıkış istendi (tur 8 N5)
                            _apply_turn_decision("kapan", None, command)
                            break
                    if next_text:
                        pending_text = next_text
                    if answer:
                        lucy_spoke_at = time.monotonic()
                        print(f"\nLUCY > {answer}\n")
                        send_chat("assistant", answer)  # uyanma yolu da sohbet paneline yazsın
                        if not already_streamed:
                            _say(speaker, jarvis.summarize_for_speech(answer), "uyanma")
                    _late = turn_decision.get("after")   # a late sleep / close verdict (the wake path has the same timeout)
                    if _late:
                        _flow = _apply_turn_decision(_late, anlam_box["anlam"], command)
                        if _flow == "break":
                            break
                        if _flow == "sleep":
                            active_chat = False
                            continue
                    _ask_late_unclear(command, answer)
                else:
                    speak_live_event(speaker, "Uyku modundaydın, Eray sana Lucy diye seslendi ve uyandın.", "Dinliyorum.", cache_key="wake")

    except KeyboardInterrupt:
        _interrupt_running(active_task)   # görev sürüyorduysa iş durur, "çalışıyor" kalmaz (R9-2)
        print("\nLUCY > Görüşürüz.")
    finally:
        if active_task.get("voice_hold") and active_task.get("task"):
            active_task["task"][0].set()
            active_task["voice_hold"].release()
        set_floor("bos")
        listener.stop()
        speaker.close()
        _stop_process_ring()
