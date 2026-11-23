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
from perception.remote_input import pop_remote_command
import warnings
warnings.filterwarnings("ignore")
import os
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

import queue
import threading
import time

from core.brain import Jarvis
from core.turn import provenance as _provenance
from voice.listener import JarvisListener, extract_wake_command
# CT1 B4 (canlı test 1: "susma çalıştı ama çok geç"): barge altı ses → kısma ipucu; tetikte kesme + Δ ölçümü.
from voice.listener import log_barge_cut as _log_barge_cut, voice_hint_hooks as _voice_hint_hooks
from voice.speaker import JarvisSpeaker
from core import config as _config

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
    _add_to_turn, _after_stop, _ask_clarification, _interruption_change_reply, _leftover_addenda, _reply_if_only_change,
    _start_understanding, _stop_task, _take_understanding, _text_turn_control, _turn_running, _understand_interruption,
)


# Lucy'nin son cümlesi soruysa bu süre içinde gelen "evet/tamam" bir CEVAPTIR.
ANSWER_WINDOW_SEC = 180.0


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
        from soul.safety_shield import start_global_killswitch
        start_global_killswitch(on_trigger=on_kill)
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
        task_status = {"text": "Hazırlanıyorum"}
        task_done = threading.Event()
        cancel_event = threading.Event()
        pause_event = threading.Event()
        approval_q = queue.Queue()
        result_box = {"answer": "", "error": None}
        ek_keys = []   # CT1 B5: süren işe ek söz konan (tur, iş) kimlikleri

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
                spoken = listener.listen_once(silence_duration=0.85, abort_event=task_done,
                                              wake_event=input_wake)
                if spoken and _is_valid_speech(spoken):
                    said = spoken
                    print(f"\nERAY (SESLİ MÜDAHALE) > {spoken}")
            if not said:
                if not mic_active[0]:
                    time.sleep(0.04)
                continue
            # Tur 7: araya giren söz sesli yolla AYNI anlaşılır (eskiden yazılı modda dur/bekle/devam kelime kapısı).
            # Tur 8 N5: konsol çıkış işareti (EOF/Ctrl+C, "exit") anlamadan geçmez; "programı kapat" anlamdan → kapan.
            if _console_exit(src, said):
                box_i, act = {"anlam": None, "running": _turn_running(t)}, "kapan"
            else:
                box_i, act = _understand_interruption(said, prompt_text, task_status["text"], pause_event.is_set(),
                                                      worker=t)
            if act == "hizli":
                from core.understanding.turn import run_quick
                # CT1: hızlı yoldan yapılamadı → söz ek olur (süren iş ölmez, söz kaybolmaz)
                act = "surdur" if all(d["ok"] for d in run_quick(box_i["anlam"])) else "ekle"
            if act == "kapan":   # iş durur (defterde durduruldu), sonra program kapanır
                _stop_task(cancel_event, box_i, neden=f"Eray programı kapattı: «{said}»")
                pause_event.clear()
                exit_req[0] = True
                break
            # CT1 B5 (ADR-049): yeni hedef eski işi iptal etmez — sesli yolla aynı yardımcı (`_add_to_turn`).
            ek = _add_to_turn(said, prompt_text, box_i, t, anlam_box) if act == "ekle" else None
            if ek and ek[0] == "ek":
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
                print("\n[LUCY] Görev duraklatıldı. Devam etmek için 'devam' yaz/söyle.")
            elif act == "devam":
                pause_event.clear()
                print("\n[LUCY] Göreve devam ediliyor.")
            elif act == "durum" and not _interruption_change_reply(box_i["anlam"], said, None, box_i["applied"]):
                print(f"\nLUCY (CANLI DURUM) > {jarvis.quick_status_reply(said, task_status['text'])}")

        active.pop("task", None)
        _refuse_pending(approval_q)   # döngü çıktı: karşılanmamış onay kalmaz (R13-2)
        t.join(timeout=2.0)
        left = _leftover_addenda(ek_keys, keep=cancel_event.is_set())   # CT1 B5 + final N2 (iptalde ek işte kalır)
        if left and not next_msg[0] and not cancel_event.is_set() and not exit_req[0]:
            next_msg[0] = left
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
                anlam_box = _take_understanding(carried, user_msg)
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

        def _speak(text):
            try:
                if speaker is None or speaker.is_speaking():
                    return False
                if listener is not None and listener.is_user_speaking():
                    return False
            except Exception:
                return False
            print(f"\n[İZLEME] {text}")
            # İzleme sesi sohbet cevabını ASLA kesmez: konuşma varsa yorum düşer.
            if speaker.speak(text, block=False, interrupt=False) is False:
                return False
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
        from soul.safety_shield import start_global_killswitch, reset_kill_switch
        start_global_killswitch(on_trigger=lambda: speaker.stop())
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
        from core.mind import gesture as _gesture, initiative as _initiative
        import jarvis_bridge as _jb_fidget

        def _fidget():
            g = _gesture.idle_fidget()
            if not g:
                return False
            _jb_fidget.send_action(g, {}, source="auto")
            return True
        # audible: Lucy'nin sesi çalıyor mu — canlı oynatma bayrağı (kendiliğinden söz bunu bekler).
        _initiative.register(fidget=_fidget, audible=speaker.is_speaking)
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
                    print(f"\n[DENETİM] Cevap onaylandı (puan {ev.get('score')}).")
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
        # Canlı sohbet barge-in: kullanıcı sesi başlar başlamaz Jarvis susar.
        # Kesilen metin speaker._last_interrupt'ta saklanır; STT sonucu boş/başkasına
        # ise buradan kaldığı yerden devam edilir.
        # CT1 B4: önce ses kesilir (ölçülen süre kesmenin kendisi), sonra zemin; zemin hatası kesmeyi engellemez.
        try:
            if speaker.is_speaking():
                barge_state.halt("kullanıcı araya girdi")
                speaker.stop()
                _log_barge_cut(listener)   # CT1 B4: ilk ses ipucu/tetik → ses kesildi (ms)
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
            last_interrupt[0] = None
            print(f"\nLUCY (DEVAM) > {remaining}")
            _say(speaker, remaining, "devam")
            return "continue"
        if kind == "hizli":
            from core.understanding.turn import run_quick
            if any(h.ad == "tekrarla" for h in anlam.hizli_eylem):
                # A3c: "ne dedin / duyamadım" → son cevap AYNEN (eskiden beyindeki _REPEAT_RE kalıbı).
                prev = jarvis.last_reply()
                if not prev:
                    return "full"
                print(f"\nLUCY (TEKRAR) > {prev}")
                _say(speaker, prev, "tekrar")
                if len(anlam.hizli_eylem) == 1:
                    return "continue"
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
                _say(speaker, line, "hızlı iş")
            return "continue"
        return "full"

    def run_task_with_live_voice(user_text, anlam_box=None, gate_turn=True):
        turn_decision["kind"] = None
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

        def on_status_update(text):
            task_status["text"] = text

        def on_lane(lane):
            """Beyin şeridi kesinleştirdi (anlamdan). Tur cevap gerektirmiyorsa (başkasına söylendi, geri bildirim, hızlı
            iş, uyku…) False → beyin turu bitirir, hiçbir araç çalışmaz (A3a'nın araçtan önceki kapısı)."""
            mode["tool"] = lane in ("tool", "manage")
            return _gate(wait_sec=0.0)

        def _gate(wait_sec=3.0):
            """ADR-043 A3a: tur Anlama'yla paralel başlar; konuşmadan/araç çalıştırmadan ÖNCE anlamın kararı beklenir.
            Söz Lucy'ye değilse, yalnız geri bildirimse ya da uyku/kapanma/hızlı işse tur sessizce iptal edilir."""
            if anlam_box is None or not gate_turn:
                return True
            if turn_decision["kind"] is None:
                anlam_box["ev"].wait(wait_sec)
                from core.understanding.turn import decide_turn
                turn_decision["kind"] = decide_turn(anlam_box["anlam"]) if anlam_box["ev"].is_set() else "cevap"
            if turn_decision["kind"] != "cevap":
                cancel_event.set()
                return False
            return True

        def on_sentence(sentence):
            if cancel_event.is_set():
                return
            if not _gate():
                return
            # Araçlı uzun görevlerin çıktısını cümle cümle okuyup kilitleme; bitince harmanlayıp söyle
            if mode["tool"]:
                return
            if barge_state.halted:
                # Ses kesildi ama LLM üretmeye devam ediyor: cümleyi kaybetme.
                if state["streamed"]:
                    state["resume_tail"].append(sentence)
                else:
                    state["pending_sentences"].append(sentence)
                return
            if not state["streamed"]:
                # Kullanıcı konuşuyorsa akış başlamaz (False); cümleyi kaybetme,
                # sonraki cümlede akış açılınca biriktirilenleri sırayla gönder.
                if speaker.start_stream() is False:
                    state["pending_sentences"].append(sentence)
                    return
                state["streamed"] = True
                pending = list(state["pending_sentences"])
                state["pending_sentences"].clear()
                for item in pending:
                    speaker.push_stream(item)
            speaker.push_stream(sentence)

        def _resume_from_barge():
            """Kesilen cevabı kaldığı yerden sürdür; yeni üretilen cümleleri de ekle."""
            if not barge_state.halted:
                return False
            intr = speaker.get_last_interrupt() or {}
            remaining = (intr.get("remaining") or "").strip()
            tail = [
                s for s in (state["resume_tail"] + state["pending_sentences"])
                if s and s.strip()
            ]
            state["resume_tail"].clear()
            state["pending_sentences"].clear()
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
            if speaker.start_stream() is False:
                # Kullanıcı hâlâ konuşuyor: metni kaybetme, sonra tekrar dene.
                state["resume_tail"] = ([remaining] if remaining else []) + tail
                return False
            barge_state.resume("kesilen cevap sürdürüldü")
            state["streamed"] = True
            state["resumed"] = True
            if remaining:
                speaker.push_stream(remaining)
            for item in tail:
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
            speaker.speak(progress_text, block=False)

        def on_tool_start(tool_name):
            """CT1 B1: araç başlarken dolgu bekleme sözü yok (iş kendini anlatmaz; ana cevap gelir)."""
            del tool_name

        on_approval = _queued_approval(approval_q, approval_pending, cancel_event)   # iş durunca bekleyen onay RET (R13-2)

        def worker():
            # Tur ölçümü worker thread'inde de görünmeli: javris_turu + araç süreleri.
            try:
                if _metrics is not None:
                    _metrics.attach_turn()
            except Exception:
                _swallowed()
            t_llm = time.monotonic()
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

        t = threading.Thread(target=worker, daemon=True)
        t.start()
        active_task["task"] = (cancel_event, t, approval_q)   # Ctrl+C bu döngünün içinde gelirse iş durur (R9-2)

        while not task_done.is_set():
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
                    wake_event=approval_pending,
                    smart_endpoint=False,
                    drain_keep=drain_keep,
                )
                if interruption is None and not task_done.is_set() and not approval_pending.is_set():
                    # The bounded poll ended with nothing heard: the old unbounded wait would still be listening, so
                    # nothing resumes here (a halted answer after "bekle" must not restart every poll).
                    continue

            if not interruption or not _is_valid_speech(interruption):
                _resume_from_barge()
                continue

            print(f"\nERAY ({'TELEFON' if remote_i else 'ARA'}) > {interruption}")   # the phone UI shows it already
            # ADR-043 A3a: araya giren sözün kararı ANLAMDAN (eskiden PAUSE/RESUME/STOP/BARE_STOP/is_ack/is_for_jarvis/
            # is_command kelime kapıları). İş arkada sürer; anlamayı beklemek güvenlidir. Davranış değişiklikleri
            # (sessizlik vb.) _start_understanding içinde uygulanır. Tur 7: süren iş defterdedir; vazgeç kimlikle (süren
            # işin kimliği → iş durur ve kapanır; başka işin kimliği → yalnız o kapanır, iş sürer). Yazılı modla aynı yol.
            from core.understanding.turn import run_quick
            box_i, act = _understand_interruption(interruption, user_text, task_status["text"], pause_event.is_set(),
                                                  worker=t, hearing=getattr(listener, "last_hearing_hint", None))
            anlam_i = box_i["anlam"]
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
                speak_live_event(speaker, "Eray beklemeni istedi, durakladın.", "Bekliyorum.")
                continue
            if act == "devam":
                pause_event.clear()
                _resume_from_barge()
                continue
            if act == "hizli":
                done_q = run_quick(anlam_i)
                if all(d["ok"] for d in done_q):
                    _resume_from_barge()
                    continue
                act = "ekle"   # CT1: hızlı yoldan yapılamadı → söz ek olur (süren iş ölmez, söz kaybolmaz)
            # CT1 B5 (ADR-049): yeni hedef eski işi iptal etmez — süren işe eklenir (iş sürer); süren iş yoksa söz
            # turun kendi sözüyle birleşir ya da (salt sohbette) kendi turunda ele alınır. Yazılı yolla aynı yardımcı.
            ek = _add_to_turn(interruption, user_text, box_i, t, anlam_box) if act == "ekle" else None
            if ek and ek[0] == "ek":
                if ek[1:] not in ek_keys:
                    ek_keys.append(ek[1:])
                print(f"\n[LUCY] Süren işe eklendi: {interruption}")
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
                    print("\n[LUCY] Ek isteğin bu isteğe katıldı; ikisini birlikte ele alıyorum.")
                    break
                result_box["next_text"] = interruption
                carried.update(text=interruption, box=box_i)   # yeni tur bu anlamı kullanır (yeniden anlaşılmaz)
                print("\n[LUCY] Mevcut iş bırakıldı, yeni isteğine geçiyorum.")
                break
            elif _interruption_change_reply(anlam_i, interruption, speaker, box_i["applied"]):
                # Tur 6 takip #1: defterdeki başka bir iş kapandı; süren iş sürer, Lucy kapanışı söyler.
                state["spoke_live"] = True
                barge_state.clear("durdur/yeni komut")
            else:
                live_reply = jarvis.quick_status_reply(interruption, task_status["text"])
                if not (live_reply or "").strip():
                    _resume_from_barge()
                    continue
                print(f"\nLUCY (CANLI) > {live_reply}")
                state["spoke_live"] = True
                barge_state.clear("durdur/yeni komut")
                _say(speaker, live_reply, "canlı durum")

        active_task.pop("task", None)
        _refuse_pending(approval_q)   # döngü çıktı ("dur" onayda / araya giren söz): karşılanmamış onay kalmaz (R13-2)
        t.join(timeout=2.0)
        left = _leftover_addenda(ek_keys, keep=cancel_event.is_set())   # CT1 B5 + final N2 (iptalde ek işte kalır)
        if left and not result_box["next_text"] and not cancel_event.is_set():
            result_box["next_text"] = left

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
        # Yalnızca gerçekten başlamış VE hâlâ çalan/tamamlanmış akış varsa "zaten
        # seslendirildi" say. Erken kesilen akışta final cevap tekrar okunabilsin.
        try:
            stream_ok = bool(
                state["streamed"]
                and (speaker.is_speaking() or speaker.stream_completed())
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
    speak_live_event(speaker, "Program yeni açıldı, hazırsın ve Eray ile sohbete başlıyorsun.", "Buradayım, dinliyorum.", cache_key="ready")
    _after_greeting()   # T9 Q2: cut jobs are judged in the background after the greeting

    try:
        while True:
            # Tur bitti (her çıkış yolu buraya döner: cevap, yok say, dolgu, uyku, boş dinleme) → zemin boş.
            # Süren kendiliğinden söz talebine dokunmaz (urges.floor_set).
            set_floor("bos")
            # Barge'da kesilen cevap varsa bildirimlerden önce kaldığı yerden sürdür.
            _resume_if_halted()
            # C7: LLM speech rendering runs on the bg worker; this loop only speaks ready text (floor re-checked).
            _drain_bg_events(jarvis, speaker=speaker, listener=listener, async_render=True)
            if speaker.is_speaking():
                last_activity = time.monotonic()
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
                remote_cmd = pop_remote_command()
                if remote_cmd and not pending_text:
                    pending_text = remote_cmd
                    from_pending = True
                    active_chat = True
                if pending_text:
                    text = pending_text
                    pending_text = None
                    print(f"\nERAY (SES) > {text}")
                else:
                    text = listener.listen_once(
                        timeout=POLL_SEC,
                        silence_duration=1.25,
                        is_speaking_fn=speaker.is_speaking,
                        on_speech_start=_stop_speaking_on_user_voice,
                        barge_in_multiplier=barge_mult,
                        **_hint_kw,
                        smart_endpoint=True,
                        drain_keep=drain_keep,
                    )
                    heard_conf = listener.last_confidence
                    heard_hint = getattr(listener, "last_hearing_hint", None)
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
                    idle_limit = WATCH_IDLE_SLEEP_SEC if _video_watching() else IDLE_SLEEP_SEC
                    if time.monotonic() - last_activity >= idle_limit:
                        active_chat = False
                        print("\n[Uyku modu: 'Lucy' diyerek uyandırabilirsin]")
                    _resume_if_halted()
                    continue

                last_activity = time.monotonic()
                if not text or not _is_valid_speech(text):
                    _resume_if_halted()
                    continue
                # kullanıcı konuştu: Eray'ın sözü, sıra Lucy'de
                set_chat_hold(30, floor="lucy", turn="eray")

                if not from_pending:
                    print(f"\nERAY (SES) > {text}")
                    send_chat("user", text)
                norm_t = _norm(text)

                # Yalnızca dolgu sesi ("hmm", "ııı", "eee") ise LLM turu açma; boşa konuşup sohbeti bölmesin.
                if _FILLER_RE.match(norm_t.strip(" .!?…,")):
                    _resume_if_halted()
                    continue

                # ADR-043 A3a: sözün kararı ANLAMDAN. Eskiden burada kelime kapıları vardı (programı kapatma/uyku alt
                # dizeleri, "dur/sus" kalıbı, "tamam" yutucu, hitap kalıbı, beden komutu kalıbı, veto, hızlı refleks):
                # biri yanlış eşleşince söz modele hiç ulaşmıyordu. Ses kesme (barge-in) akustik refleks olarak kalır.
                # A3c: düşük güvenle duyulmuş söz bir SİNYAL olarak anlamaya gider; iş isteyen ama emin olunamayan sözde
                # Lucy kendi sözüyle sorar (karar "netlestir"). Eskiden komut kalıbı + hazır teyit cümlesi + evet/hayır
                # kelime listesiydi.
                _hints = None
                if not from_pending and stt_low_confidence(heard_conf):
                    _hints = {"duyma": "düşük güven: kelimeler yanlış duyulmuş olabilir "
                                       f"(avg_logprob={heard_conf.get('avg_logprob')})"}
                if not from_pending and heard_hint:
                    _hints = dict(_hints or {})
                    _hints["duyma"] = "; ".join(x for x in (_hints.get("duyma"), heard_hint) if x)
                # Davranış değişiklikleri anlam gelince uygulanır; araya girip buraya dönen sözün anlamı taşınır.
                anlam_box = _take_understanding(carried, text, hints=_hints)
                if barge_state.halted and not from_pending:
                    # Lucy'nin yarım kalmış cevabı var: söz yalnız geri bildirimse ya da başkasınaysa cevap kaldığı
                    # yerden sürsün diye yeni tur başlamadan anlamın kararı beklenir.
                    from core.understanding.turn import decide_turn as _decide_turn
                    from core.turn import prefetch as _prefetch
                    # Memory recall overlaps this wait; `ask` takes it for the same text (never slower than inline).
                    try:
                        jarvis.prefetch_memory(text)
                    except Exception:  # noqa: BLE001 - no prefetch only means the turn recalls memory inline
                        _swallowed()
                    anlam_box["ev"].wait(4.0)
                    _pre = _decide_turn(anlam_box["anlam"]) if anlam_box["ev"].is_set() else "cevap"
                    if _pre in ("yok_say", "geri_bildirim"):
                        _prefetch.discard("memory")
                        _resume_if_halted()
                        continue

                last_interrupt[0] = speaker.get_last_interrupt() or last_interrupt[0]
                set_state("thinking")
                # Telefon/klavye komutu Lucy'ye yazılmıştır: hitap kararı uygulanmaz; şerit ve araçlar yine anlamdan.
                answer, already_streamed, next_text = run_task_with_live_voice(
                    text, anlam_box, gate_turn=not from_pending)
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
                    print(f"\nLUCY > {answer}\n")
                    send_chat("assistant", answer)
                    if not already_streamed:
                        # Kullanıcı o anda konuşuyorsa cevabı kaybetme; sonraki turda oku.
                        _say(speaker, jarvis.summarize_for_speech(answer), "cevap")
                if not (speaker.is_speaking() or already_streamed):
                    set_state("idle")
                # cevap bitti: Lucy'nin sözü, zemin boş, sohbet canlı
                set_chat_hold(25, floor="bos", turn="lucy")
            else:
                # Uyku modunda bile Lucy bir bildirim okurken sen konuşmaya başlarsan sussun.
                text = listener.listen_once(
                    timeout=POLL_SEC,
                    silence_duration=1.25,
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
                if not woke:
                    continue

                print(f"\n[Uyandı] ERAY (SES) > {text}")
                active_chat = True
                last_activity = time.monotonic()

                if command:
                    # ADR-043 A3a: uyandıran sözcük (ad) açık etkinleştirmedir; ardından gelen komutun kararı ANLAMDAN
                    # (eskiden programı kapatma alt dizesi burada da vardı).
                    anlam_box = _start_understanding(command)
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
                            continue
                        answer, already_streamed, next_text = run_task_with_live_voice(command, anlam_box,
                                                                                       gate_turn=False)
                        if turn_decision["kind"] == "kapan":   # tam tur sürerken çıkış istendi (tur 8 N5)
                            _apply_turn_decision("kapan", None, command)
                            break
                    if next_text:
                        pending_text = next_text
                    if answer:
                        print(f"\nLUCY > {answer}\n")
                        send_chat("assistant", answer)  # uyanma yolu da sohbet paneline yazsın
                        if not already_streamed:
                            _say(speaker, jarvis.summarize_for_speech(answer), "uyanma")
                else:
                    speak_live_event(speaker, "Uyku modundaydın, Eray sana Lucy diye seslendi ve uyandın.", "Dinliyorum.", cache_key="wake")

    except KeyboardInterrupt:
        _interrupt_running(active_task)   # görev sürüyorduysa iş durur, "çalışıyor" kalmaz (R9-2)
        print("\nLUCY > Görüşürüz.")
    finally:
        set_floor("bos")
        listener.stop()
        speaker.close()
        _stop_process_ring()
