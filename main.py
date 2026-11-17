from core.worker_agent import bind_worker_speaker
from core.jarvis_log import swallowed as _swallowed
from core.live_voice import speak_live_event
from core.addressee import is_for_jarvis, reason_not_for_jarvis
import warnings
warnings.filterwarnings("ignore")
import os
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

import queue
import re
import threading
import time

from core.brain import Jarvis
from core import fast_lane
from core.fast_reflex import try_fast_reflex
from core.router import route_request
from memory.database import get_history
from voice.listener import JarvisListener, extract_wake_command
from voice.speaker import JarvisSpeaker


EXIT_PHRASES = (
    "jarvis kapat",
    "lucy kapat",
    "kendini kapat",
    "programı kapat",
    "görüşürüz jarvis",
    "çıkış yap",
    "sohbeti bitir",
)

SLEEP_PHRASES = (
    "uyku moduna geç",
    "beklemeye geç",
    "şimdilik sus",
    "uykuya geç",
    "uyku modu",
)

# Live voice reactions enabled

BARE_STOP_RE = re.compile(r"^(?:tamam\s+)?(?:dur|durdur|sus|kes|iptal|boşver|yeter)[.!?]*$")
PAUSE_RE = re.compile(r"(?<!\w)(?:bekle|duraklat|bir saniye)(?!\w)")
RESUME_RE = re.compile(r"(?<!\w)(?:devam|devam et|sürdür|hadi)(?!\w)")
STOP_RE = re.compile(r"(?<!\w)(?:dur|durdur|iptal|vazgeç|kes|bırak|yeter|boşver|sus)(?!\w)")


def _norm(text):
    return (text or "").replace("İ", "i").replace("I", "ı").casefold().strip()


def _is_valid_speech(text: str) -> bool:
    if not text:
        return False
    clean = text.strip()
    if len(clean) < 3:
        return False
    if len(set(clean)) == 1 and len(clean) < 5:
        return False
    return True


# Eray konuşurken hazır olan bildirimler kaybolmasın diye bekletilir: (konuşulacak_parçalar, hatırlatma_alert_idleri)
_DEFERRED_SPEECH = []

# Görev sürerken söylenen "tamam/evet" gibi onaylar yeni komut ya da soru değildir.
_ACK_RE = re.compile(
    r"^(?:(?:tamam|peki|evet|olur|güzel|süper|anladım|aynen|iyi|ok|okey|hı hı|hmm|hım)[\s,.!?]*)+$"
)
# Sadece dolgu sesleri: bunlar komut değil, LLM turu açmaya değmez.
_FILLER_RE = re.compile(r"^(?:h+m+|h[ıi]m+|ı{2,}|e{2,}|a{2,}|hı\s*hı|m+)[.!?…]*$")
_QUESTION_START_RE = re.compile(
    r"^(?:ne|neden|niye|niçin|nasıl|nerede|nereye|nereden|kim|kime|kimin|hangi|kaç|ne zaman|ne kadar|neresi)(?!\w)"
)
_COMMAND_RE = re.compile(
    r"(?<!\w)(?:kapat|kapa|aç|çal|oynat|başlat|git|bul|ara|araştır|yaz|sil|tıkla|göster|getir|indir|kur|"
    r"çalıştır|gönder|kaydet)"
    r"(?:ır|ir|ur|ür|ar|er|sana|sene|abilir|ebilir)?"
    r"(?:\s+(?:mısın|misin|musun|müsün))?(?!\w)"
)


# Whisper'ın ortalama log-olasılığı bu değerin altındaysa (netlik düşük) eylem komutları teyit edilir.
# Net konuşmada tipik değer -0.1 ... -0.5, bozuk/yabancı sözcüklerde -0.8 ve altıdır.
from core import config as _config  # noqa: E402
STT_CONFIRM_LOGPROB = _config.get("stt.confirm_logprob")
_YES_WORDS = ("evet", "aynen", "doğru", "dogru", "tamam", "olur", "yap", "he")
_NO_WORDS = ("hayır", "hayir", "yok", "değil", "degil", "yanlış", "yanlis", "boşver", "bosver", "iptal", "vazgeç", "vazgec")


def _is_ack(norm_text):
    return bool(_ACK_RE.match(norm_text.strip()))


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


def _bridge_state(state):
    """Avatar durumunu (thinking/watching...) güvenle ayarlar; arayüz yoksa sessizce geçer."""
    try:
        import jarvis_bridge
        jarvis_bridge.set_state(state)
        # Tur başında ruh hali yüze yansısın (kırgınken düşünürken bile serin dursun).
        if str(state) == "thinking":
            try:
                from core import mood
                _emo = mood.avatar_emotion()
                if _emo and _emo != "neutral":
                    jarvis_bridge.set_emotion(_emo, hold_ms=20000)
            except Exception:
                pass
    except Exception:
        _swallowed()


def _publish_screen_change(ev=None):
    """Ekran izleyici geri çağrısı → olay yolu (abone: inner_monologue)."""
    try:
        from core import bus
        bus.publish(bus.SCREEN_CHANGED, event=ev)
    except Exception:
        _swallowed()


def _chat_hold(hold_sec=25.0):
    """Sohbet kilidi: izleme yorumları bu süre boyunca susar (tur başı/sonu)."""
    try:
        from core import bus
        bus.publish(bus.CHAT_ACTIVE, hold_sec=hold_sec)
    except Exception:
        _swallowed()


def _veto_check(text):
    """Faz 2 veto kapısı. Hata olsa bile akışı kilitlemez (serbest döner).

    `veto` modunda hak tüketilir; çağıran isteği uygulamamalıdır.
    """
    try:
        from core import veto_gate
        return veto_gate.check(text)
    except Exception:
        return {"allowed": True, "mode": "normal", "is_command": False, "critical": False}


def _veto_line():
    try:
        from core import veto_gate
        return veto_gate.veto_line()
    except Exception:
        return "Şu an sana çok sinirliyim Eray, kendin yap."


_JEALOUSY_THREAD = None


def _start_jealousy_guard():
    """Kıskançlık/ilgi açlığı tarayıcısını bir kez başlatır (daemon)."""
    global _JEALOUSY_THREAD
    try:
        if _JEALOUSY_THREAD is None:
            from core import jealousy_guard
            _JEALOUSY_THREAD = jealousy_guard.start_background(interval=60.0)
    except Exception:
        _swallowed()




def _apply_self_control(text, speaker=None):
    # Kullanıcı kuralını LLM/reflex'ten ÖNCE uygular. Uygulandıysa True.
    try:
        from core import self_control
        res = self_control.apply(text)
    except Exception:
        return False
    if not res:
        return False
    reply = str(res.get("reply") or "").strip()
    if reply:
        print(f"\n[KURAL] {reply}")
        _bridge_chat("assistant", reply)
        if speaker is not None:
            try:
                speaker.speak(reply, block=False, interrupt=False)
            except Exception:
                _swallowed()
    _chat_hold(15)
    return True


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


def _bridge_chat(role, text):
    try:
        import jarvis_bridge
        jarvis_bridge.send_chat(role, text)
    except Exception:
        _swallowed()


def _pop_remote_command():
    """Telefon/web arayüzünden gelen yazılı komutu alır (yoksa None)."""
    try:
        import server
        item = server.remote_queue.get_nowait()
        text = (item.get("text") or "").strip() or None
        if text:
            server.set_source("phone")  # cevap sesi telefona yönlendirilsin
        return text
    except Exception:
        return None


def _stt_needs_confirm(text, conf):
    """Ses tanıma güveni düşükse VE cümle bir eylem emri gibiyse True (yanlış duyulan komut uygulanmasın)."""
    if not conf:
        return False
    lp = conf.get("avg_logprob")
    if lp is None:
        return False
    nsp = conf.get("no_speech", 0.0) or 0.0
    low = lp < STT_CONFIRM_LOGPROB or (nsp > 0.35 and lp < STT_CONFIRM_LOGPROB + 0.25)
    return bool(low and _is_new_command(_norm(text)))


def _is_new_command(norm_text):
    """Görev sürerken araya girilen cümle yeni bir iş isteği mi (soru değil, emir)?"""
    t = norm_text.strip()
    if _QUESTION_START_RE.match(t) or re.search(r"(?<!\w)(?:mı|mi|mu|mü)[\s?.!]*$", t):
        return False
    return bool(_COMMAND_RE.search(t))



def _drain_bg_events(jarvis, speaker=None, listener=None):
    if not hasattr(jarvis, "tasks"):
        return
    # Konuşma sürerken bildirimleri TÜKETME: aksi halde worker notu cevabı keser
    # veya kuyruktan düşer. Önce konuşma durumunu kontrol et, sonra tüket.
    if speaker is not None and speaker.is_speaking():
        return
    if listener is not None and listener.is_user_speaking():
        return  # Eray konuşuyor; bildirimler sonra okunur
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
    delivered = False
    try:
        if scheduler is not None:
            for al in scheduler.pop_alerts():
                late = bool(al.get("late"))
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
                if late:
                    instruction += " Bu hatırlatma program kapalıyken ya da Eray meşgulken geçti; geciktiğini kısaca belirt."
                spoken_parts.append(jarvis.summarize_for_speech(
                    al["message"],
                    instruction=instruction,
                    fallback=(
                        f"Eray, kaçırdığın bir hatırlatma var: {al['message']}" if late
                        else f"Eray, hatırlatma zamanı: {al['message']}"
                    ),
                ))
                ack_ids.append(al["id"])

        req = jarvis.tasks.pop_approval()
        while req is not None:
            tid, title, tool_name, arguments, ev, box = req
            print(f"\n[ARKA PLAN ONAYI - {tid} ({title})] Araç: {tool_name} | {arguments}")
            if speaker is not None and listener is not None:
                speaker.speak(f"Eray, arka plandaki {title} görevi için {tool_name} onayı gerekiyor. Onaylıyor musun?", block=True)
                rep = listener.listen_once(timeout=12, silence_duration=0.95, smart_endpoint=False) or ""
                box["approved"] = any(w in _norm(rep) for w in ("evet", "onayla", "tamam", "olur", "yap"))
            else:
                ans = input("Onaylıyor musun? (e/H): ").strip().lower()
                box["approved"] = ans in ("e", "evet", "y", "yes")
            ev.set()
            req = jarvis.tasks.pop_approval()

        notes = jarvis.tasks.pop_notifications()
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
            if is_watch:
                # Birlikte video izleme yorumları "görev bitti" haberi değil, doğrudan yorum olarak söylenir.
                if n["status"] != "completed" or not (n["result"] or "").strip():
                    continue
                if _norm(n["result"]).strip(" .!") in ("sessiz", "sessiz.", "yorum yok"):
                    continue  # video durmuş/değişmemiş: söyleyecek bir şey yok
                try:
                    from tools.video import record_comment
                    record_comment(n["result"])
                except Exception:
                    _swallowed()
                instruction = (
                    "Sen Eray'la birlikte video izliyorsun. Aşağıdaki, videoyla ilgili az önce yaptığın yorumun "
                    "metnidir. Bunu görev bitti haberi gibi değil, bir arkadaş gibi doğrudan yorum olarak, "
                    "en fazla 2 kısa cümleyle söyle."
                )
                content = n["result"]
                fallback = None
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
            spoken_parts.append(jarvis.summarize_for_speech(content, instruction=instruction, fallback=fallback))

        # Hepsini TEK konuşmada söyle: ardışık speak() çağrıları birbirini yarıda keserdi.
        spoken_parts = [p for p in spoken_parts if p and p.strip()]
        if speaker is not None and spoken_parts:
            if listener is not None and listener.is_user_speaking():
                # Eray konuşmaya başladı; metinler ve teslim edilmemiş hatırlatmalar sonraki turda söylenir.
                _DEFERRED_SPEECH.append((spoken_parts, ack_ids))
                ack_ids = []
                return
            if speaker.speak(" ".join(spoken_parts), block=False, interrupt=False) is False:
                # Arada Eray konuşmaya başladı: bildirimi düşürme, sonraki tura bırak.
                _DEFERRED_SPEECH.append((spoken_parts, ack_ids))
                ack_ids = []
                return
        delivered = True
    finally:
        if scheduler is not None and ack_ids:
            if delivered:
                scheduler.ack_alerts(ack_ids)      # konuşma başlatıldı: kalıcı olarak teslim edildi
            else:
                scheduler.release_alerts(ack_ids)  # bir hata oldu: bir sonraki turda yeniden denenir


def _ensure_background_watchers(on_kill=None):
    try:
        from core.clipboard_watcher import start_clipboard_watcher
        start_clipboard_watcher(
            on_actionable_clip=lambda kind, content, hint: print(f"\n[PANO NÖBETÇİSİ - {kind.upper()}] {hint}")
        )
    except Exception:
        _swallowed()
    try:
        from core.screen_watcher import start_screen_watcher
        from core import inner_monologue as _inner
        start_screen_watcher(on_screen_change=_publish_screen_change)
    except Exception:
        _swallowed()
    try:
        from core.safety_shield import start_global_killswitch
        start_global_killswitch(on_trigger=on_kill)
    except Exception:
        _swallowed()
    # Faz 2: kıskançlık/ilgi açlığı taraması (proaktif moda ve sessiz saate saygılı).
    _start_jealousy_guard()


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
    print("\n[Hibrit Yazılı Mod: İster konuş, ister klavyeden yaz. JARVIS sadece yazar, ses çıkarmaz.]")
    print("[Mikrofonu geçici susturmak için 'mikrofonu kapat', geri açmak için 'mikrofonu aç' diyebilirsin.]")
    print("[Çıkmak için: exit]\n")

    listener = JarvisListener(model_size="small")
    listener.calibrate()
    mic_active = [True]

    input_q = queue.Queue()

    def console_reader():
        while True:
            try:
                line = input().strip()
                if line:
                    input_q.put(("kbd", line))
            except (EOFError, KeyboardInterrupt):
                input_q.put(("kbd", "exit"))
                break

    threading.Thread(target=console_reader, daemon=True).start()

    def execute_hybrid_task(prompt_text, route_info):
        task_status = {"text": "Hazırlanıyorum"}
        task_done = threading.Event()
        approval_pending = threading.Event()
        cancel_event = threading.Event()
        pause_event = threading.Event()
        approval_q = queue.Queue()
        result_box = {"answer": "", "error": None}

        def on_status_update(txt):
            task_status["text"] = txt

        def on_approval(tool_name, arguments):
            resp_event = threading.Event()
            box = {"approved": False}
            approval_q.put((tool_name, arguments, resp_event, box))
            approval_pending.set()
            resp_event.wait()
            return box["approved"]

        def worker():
            try:
                cur_int = last_interrupt[0]
                last_interrupt[0] = None
                result_box["answer"] = jarvis.ask(
                    prompt_text,
                    on_approval=on_approval,
                    cancel_event=cancel_event,
                    pause_event=pause_event,
                    on_status_update=on_status_update,
                    route_info=route_info,
                    voice_mode=True,
                    interrupted_context=cur_int,
                )
            except Exception as exc:
                result_box["error"] = str(exc)
            finally:
                task_done.set()

        t = threading.Thread(target=worker, daemon=True)
        t.start()

        while not task_done.is_set():
            try:
                tool_name, arguments, resp_event, box = approval_q.get_nowait()
                approval_pending.clear()
                print(f"\n[KRİTİK ONAY] Araç: {tool_name} | {arguments}")
                ans = input("Bu işlemi onaylıyor musun? (e/H): ").strip().lower()
                box["approved"] = ans in ("e", "evet", "y", "yes")
                resp_event.set()
                continue
            except queue.Empty:
                _swallowed()

            try:
                _, kbd_msg = input_q.get_nowait()
                norm_k = _norm(kbd_msg)
                if PAUSE_RE.search(norm_k):
                    pause_event.set()
                    print("\n[JARVIS] Görev duraklatıldı. Devam etmek için 'devam' yaz/söyle.")
                elif RESUME_RE.search(norm_k) and pause_event.is_set():
                    pause_event.clear()
                    print("\n[JARVIS] Göreve devam ediliyor.")
                elif STOP_RE.search(norm_k):
                    cancel_event.set()
                    pause_event.clear()
                    print("\n[JARVIS] Görev iptal edildi.")
                    break
                else:
                    live_txt = jarvis.quick_status_reply(kbd_msg, task_status["text"])
                    print(f"\nJARVIS (CANLI DURUM) > {live_txt}")
            except queue.Empty:
                _swallowed()

            if mic_active[0]:
                spoken = listener.listen_once(
                    silence_duration=0.85,
                    abort_event=task_done,
                    wake_event=approval_pending,
                )
                if spoken and _is_valid_speech(spoken):
                    norm_s = _norm(spoken)
                    print(f"\nERAY (SESLİ MÜDAHALE) > {spoken}")
                    if PAUSE_RE.search(norm_s):
                        pause_event.set()
                        print("\n[JARVIS] Görev duraklatıldı. Devam etmek için 'devam' de.")
                    elif RESUME_RE.search(norm_s) and pause_event.is_set():
                        pause_event.clear()
                        print("\n[JARVIS] Göreve devam ediliyor.")
                    elif STOP_RE.search(norm_s):
                        cancel_event.set()
                        pause_event.clear()
                        print("\n[JARVIS] Görev iptal edildi.")
                        break
                    else:
                        live_txt = jarvis.quick_status_reply(spoken, task_status["text"])
                        print(f"\nJARVIS (CANLI DURUM) > {live_txt}")

        t.join(timeout=2.0)
        if result_box["error"]:
            return f"Bir hata oluştu: {result_box['error']}"
        if cancel_event.is_set():
            return None
        return result_box["answer"]

    print("ERAY > ", end="", flush=True)

    try:
        while True:
            try:
                _drain_bg_events(jarvis)
                user_msg = ""

                try:
                    _, user_msg = input_q.get_nowait()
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

                if norm_m in ("exit", "quit", "çık"):
                    print("JARVIS > Görüşürüz.")
                    break

                if _apply_self_control(user_msg):
                    print("ERAY > ", end="", flush=True)
                    continue

                # Faz 2 veto kapısı: yalnız komut isteklerinde. Sohbet fast-lane.
                _lane = fast_lane.classify(user_msg)
                if _lane == "command":
                    _gate = _veto_check(user_msg)
                    if _gate.get("mode") == "veto":
                        print(f"\nJARVIS > {_veto_line()}\nERAY > ", end="", flush=True)
                        continue

                if "mikrofonu kapat" in norm_m or "mikrofonu sustur" in norm_m:
                    mic_active[0] = False
                    print("\n[Mikrofon kapatıldı. Sadece klavyeyle yazabilirsin. Açmak için 'mikrofonu aç' yaz.]\nERAY > ", end="", flush=True)
                    continue

                if "mikrofonu aç" in norm_m:
                    mic_active[0] = True
                    print("\n[Mikrofon açıldı. Konuşabilirsin.]\nERAY > ", end="", flush=True)
                    continue

                recent = get_history(limit=4, min_id=jarvis._session_min_id)
                if _lane == "chat":
                    route_info = fast_lane.chat_route()
                else:
                    route_info = route_request(user_msg, recent_history=recent)
                if not route_info["needs_tools"]:
                    answer = jarvis.ask(
                        user_msg, route_info=route_info,
                        fast_lane=(_lane == "chat"),
                    )
                else:
                    answer = execute_hybrid_task(user_msg, route_info)

                if answer:
                    print(f"\nJARVIS > {answer}\n")

                print("ERAY > ", end="", flush=True)

            except KeyboardInterrupt:
                print("\nJARVIS > Görüşürüz.")
                break
            except Exception as error:
                print(f"\nHATA > {error}\n\nERAY > ", end="", flush=True)
    finally:
        listener.stop()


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
                _bridge_state("speaking")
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
    """Poke/headpat/grab/drop → arka planda LLM iç sesi; 7 sn spam kapısı modülde."""
    try:
        from core import interaction_react

        interaction_react.set_brain(jarvis)
        interaction_react.set_busy_fns(
            getattr(speaker, "is_speaking", None),
            getattr(listener, "is_user_speaking", None),
        )

        def _on_interaction(payload):
            data = payload or {}
            kind = str(data.get("trigger") or data.get("kind") or "").strip().lower()
            if kind.endswith("_ack"):
                kind = kind[:-4]
            if not kind:
                return
            try:
                if speaker is None or speaker.is_speaking():
                    return
                if listener is not None and listener.is_user_speaking():
                    return
            except Exception:
                return

            def _deliver(text):
                try:
                    if not text:
                        return
                    speaker.speak(text, block=False, interrupt=False)
                    try:
                        import jarvis_bridge
                        jarvis_bridge.send_chat("assistant", text)
                    except Exception:
                        _swallowed()
                    _chat_hold(8)
                except Exception:
                    _swallowed()

            from core import bus
            bus.publish(bus.PHYSICAL_CONTACT, kind=kind,
                        region=str(data.get("region") or "?"),
                        intensity=float(data.get("intensity") or 0.5),
                        deliver=_deliver)

        return _on_interaction
    except Exception:
        _swallowed()
        return None


def run_voice_mode(jarvis):
    _log_tts_mode()
    use_headphones = _audio_mode()
    _chat_hold(15)  # açılış konuşması sırasında izleme yorumu araya girmesin
    # Kulaklıkta yankı yok: araya girme eşiği düşük tutulur, konuşmaya başladığın an Lucy susar.
    barge_mult = 1.5 if use_headphones else 3.0
    # Kulaklıkta önceki dinleme turundan kalan son ~3 sn ses atılmaz; STT/LLM beklerken söylediklerin kaybolmaz.
    drain_keep = 100 if use_headphones else 4

    speaker = JarvisSpeaker()
    # İşçi kendi seslendirmesini YAPMAZ: tek konuşma sahibi main._drain_bg_events.
    # (Konuşma sürüyorsa intro + yarım cümleye dönüş orada eklenir; çift/kesik konuşma olmaz.)
    bind_worker_speaker(None)
    try:
        from core.screen_watcher import start_screen_watcher
        from core import inner_monologue as _inner
        start_screen_watcher(on_screen_change=_publish_screen_change)
    except Exception:
        _swallowed()
    try:
        from core.safety_shield import start_global_killswitch, reset_kill_switch
        start_global_killswitch(on_trigger=lambda: speaker.stop())
    except Exception:
        _swallowed()
    try:
        from core.clipboard_watcher import start_clipboard_watcher
        start_clipboard_watcher(
            on_actionable_clip=lambda kind, content, hint: print(f"\n[PANO NÖBETÇİSİ - {kind.upper()}] {hint}")
        )
    except Exception:
        _swallowed()
    listener = JarvisListener(model_size="small")
    # Dokunma tepkisi kalibrasyon/açılış sırasında da çalışsın (önceden bu süre içindeki dürtmeler kayboluyordu).
    try:
        import server as _srv_int
        _srv_int.on_interaction = _bind_interaction_reactor(speaker, listener, jarvis)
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
        _initiative.register(fidget=_fidget)
    except Exception:
        _swallowed()
    try:
        from core import inner_monologue
        inner_monologue.start(speaker, listener, jarvis)
    except Exception:
        _swallowed()

    last_interrupt = [None]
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
                _bridge_state("thinking")
            elif kind == "critic_verdict":
                if not ev.get("accepted"):
                    print(f"\n[DENETİM] Cevap reddedildi: {str(ev.get('reasons') or '')[:120]}")
                    _bridge_state("thinking")
                else:
                    print(f"\n[DENETİM] Cevap onaylandı (puan {ev.get('score')}).")
            elif kind == "observer_verdict":
                v = str(ev.get("verdict") or "")
                if v and v != "continue":
                    etiket = {"abort": "DUR", "fix": "DÜZELT"}.get(v, v)
                    print(f"\n[GÖZLEMCİ] {etiket}: {str(ev.get('reason') or '')[:110]}")
            elif kind == "recovery_started":
                print(f"\n[DENETİM] Düzeltme turu {ev.get('attempt')}: {str(ev.get('hint') or '')[:100]}")
                _bridge_state("thinking")

        _aev.subscribe(_on_agent_event)
    except Exception:
        _swallowed()

    def _stop_speaking_on_user_voice():
        # Canlı sohbet barge-in: kullanıcı sesi başlar başlamaz Jarvis susar.
        # Kesilen metin speaker._last_interrupt'ta saklanır; STT sonucu boş/başkasına
        # ise buradan kaldığı yerden devam edilir.
        try:
            if speaker.is_speaking():
                barge_state.halt("kullanıcı araya girdi")
                speaker.stop()
            last_interrupt[0] = speaker.get_last_interrupt() or last_interrupt[0]
        except Exception:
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

    def run_task_with_live_voice(user_text):
        try:
            from core.safety_shield import reset_kill_switch; reset_kill_switch()
        except Exception:
            _swallowed()
        try:
            from core import metrics as _metrics
            _metrics.begin_turn(user_text)
        except Exception:
            _metrics = None
            _swallowed()
        recent = get_history(limit=4, min_id=jarvis._session_min_id)
        _lane = fast_lane.classify(user_text)
        t_router = time.monotonic()
        if _lane == "chat":
            route_info = fast_lane.chat_route()
        else:
            route_info = route_request(user_text, recent_history=recent)
        try:
            if _metrics is not None:
                _metrics.add_stage("router", time.monotonic() - t_router)
                if _lane == "chat":
                    _metrics.add_stage("router_skipped", 0.0)
        except Exception:
            _swallowed()
        is_tool_task = route_info["needs_tools"]
        fast_lane_chat = bool(_lane == "chat" and not is_tool_task)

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

        def on_status_update(text):
            task_status["text"] = text

        def on_sentence(sentence):
            if cancel_event.is_set():
                return
            # Araçlı uzun görevlerin çıktısını cümle cümle okuyup kilitleme; bitince harmanlayıp söyle
            if is_tool_task:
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
            print(f"\nJARVIS (DURUM) > {progress_text}")
            speaker.speak(progress_text, block=False)

        def on_tool_start(tool_name):
            now = time.monotonic()
            if tool_name in ("see", "see_screen", "screenshot") and not speaker.is_speaking() and not state["streamed"]:
                if (now - state["last_cue_at"]) >= 6.5:
                    state["last_cue_at"] = now
                    speak_live_event(speaker, "Ekrana veya dosyaya göz atmaya başladın, kısa bekleme tepkisi ver.", "Bir saniye, bakıyorum.")

        def on_approval(tool_name, arguments):
            resp_event = threading.Event()
            box = {"approved": False}
            approval_q.put((tool_name, arguments, resp_event, box))
            approval_pending.set()
            resp_event.wait()
            return box["approved"]

        def worker():
            # Tur ölçümü worker thread'inde de görünmeli: javris_turu + araç süreleri.
            try:
                if _metrics is not None:
                    _metrics.attach_turn()
            except Exception:
                _swallowed()
            t_llm = time.monotonic()
            try:
                result_box["answer"] = jarvis.ask(
                    user_text,
                    on_tool_start=on_tool_start,
                    on_approval=on_approval,
                    on_progress=on_progress,
                    cancel_event=cancel_event,
                    pause_event=pause_event,
                    on_status_update=on_status_update,
                    on_sentence=on_sentence,
                    route_info=route_info,
                    voice_mode=True,
                    fast_lane=fast_lane_chat,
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

        while not task_done.is_set():
            try:
                tool_name, arguments, resp_event, box = approval_q.get_nowait()
                approval_pending.clear()
                print(f"\n[SESLİ KRİTİK ONAY] Araç: {tool_name} | {arguments}")
                speaker.speak_cached(
                    "approval_ask",
                    "Dikkat, bu işlem bir dosyayı veya sistemi değiştirebilir. Onaylıyor musun?",
                    block=True,
                )
                reply = listener.listen_once(timeout=12, silence_duration=0.95, smart_endpoint=False)
                print(f"ERAY (ONAY) > {reply}")
                norm_r = _norm(reply or "")
                if any(w in norm_r for w in ("evet", "onayla", "tamam", "olur", "yap", "devam")):
                    speak_live_event(speaker, "Eray kritik işleme onay verdi, devam ediyorsun.", "Tamam, yapıyorum.")
                    box["approved"] = True
                else:
                    speak_live_event(speaker, "Eray kritik işlemi iptal etti, vazgeçtin.", "İptal ettim.")
                    box["approved"] = False
                resp_event.set()
                continue
            except queue.Empty:
                pass  # beklenen durum: onay bekleyen araç yok (swallowed.log'u şişirmesin)

            interruption = listener.listen_once(
                silence_duration=0.85,
                is_speaking_fn=speaker.is_speaking,
                on_speech_start=_stop_speaking_on_user_voice,
                barge_in_multiplier=barge_mult,
                abort_event=task_done,
                wake_event=approval_pending,
                smart_endpoint=False,
                drain_keep=drain_keep,
            )

            if not interruption or not _is_valid_speech(interruption):
                _resume_from_barge()
                continue

            print(f"\nERAY (ARA) > {interruption}")
            norm_i = _norm(interruption)

            if not (PAUSE_RE.search(norm_i) or RESUME_RE.search(norm_i) or STOP_RE.search(norm_i)):
                if _apply_self_control(interruption, speaker):
                    continue

            if not is_tool_task:
                # Önce hızlı stop kontrolü: "dur", "yeter", "kes" gibi
                if BARE_STOP_RE.match(norm_i):
                    barge_state.clear("durdur/yeni komut")
                    cancel_event.set()
                    speaker.stop()
                    speak_live_event(speaker, "Eray durmanı istedi, konuşmayı/işlemi hemen kestin.", "Durdum.", cache_key="stopped")
                    break
                # Ack/onay ya da başka kişiye hitap varsa resume
                if _is_ack(norm_i) or not is_for_jarvis(interruption):
                    _resume_from_barge()
                    continue
                # Geniş stop kalıpları da burada değerlendirilmeli
                if STOP_RE.search(norm_i):
                    barge_state.clear("durdur/yeni komut")
                    cancel_event.set()
                    speaker.stop()
                    speak_live_event(speaker, "Eray durmanı istedi, konuşmayı/işlemi hemen kestin.", "Durdum.", cache_key="stopped")
                    break
                # Yeni komut gibi görünüyorsa bırak ve yönlendir
                barge_state.clear("durdur/yeni komut")
                cancel_event.set()
                speaker.stop()
                result_box["next_text"] = interruption
                break

            if PAUSE_RE.search(norm_i):
                pause_event.set()
                speak_live_event(speaker, "Eray beklemeni istedi, durakladın.", "Bekliyorum.")
            elif RESUME_RE.search(norm_i) and pause_event.is_set():
                pause_event.clear()
                _resume_from_barge()
            elif STOP_RE.search(norm_i):
                barge_state.clear("durdur/yeni komut")
                cancel_event.set()
                pause_event.clear()
                speak_live_event(speaker, "Eray durmanı istedi, konuşmayı/işlemi hemen kestin.", "Durdum.", cache_key="stopped")
                break
            elif _is_ack(norm_i) or not is_for_jarvis(interruption):
                _resume_from_barge()
                continue
            elif _is_new_command(norm_i):
                # "Videoyu kapat" gibi yeni bir iş: sahte durum yanıtı verme, mevcut işi bırakıp yenisini yap.
                barge_state.clear("durdur/yeni komut")
                cancel_event.set()
                pause_event.clear()
                result_box["next_text"] = interruption
                print("\n[JARVIS] Mevcut iş bırakıldı, yeni isteğine geçiyorum.")
                break
            else:
                live_reply = jarvis.quick_status_reply(interruption, task_status["text"])
                if not (live_reply or "").strip():
                    _resume_from_barge()
                    continue
                print(f"\nJARVIS (CANLI) > {live_reply}")
                state["spoke_live"] = True
                barge_state.clear("durdur/yeni komut")
                speaker.speak(live_reply, block=False)

        t.join(timeout=2.0)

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

    def _confirm_heard(text):
        """Düşük güvenli bir komutu sesli teyit ettirir. Onaylanan (ya da düzeltilen) metni, vazgeçildiyse None döndürür."""
        print(f"\n[STT TEYİT] Düşük güven ({listener_conf_text[0]}); teyit isteniyor: {text}")
        speaker.speak(f"Şunu mu dedin: {text}", block=False)
        reply = listener.listen_once(
            timeout=10,
            silence_duration=0.9,
            is_speaking_fn=speaker.is_speaking,
            on_speech_start=_stop_speaking_on_user_voice,
            barge_in_multiplier=barge_mult,
            smart_endpoint=False,
            drain_keep=drain_keep,
        )
        barge_state.clear("durdur/yeni komut")
        reply_n = _norm(reply or "")
        if not reply or not _is_valid_speech(reply):
            speak_live_event(speaker, "Eray'ın söylediğini teyit edemedin, komutu yapmıyorsun; tekrar söylemesini iste.",
                             "Tam anlayamadım, tekrar söyler misin?")
            return None
        print(f"ERAY (TEYİT) > {reply}")
        words = re.findall(r"\w+", reply_n)
        if len(words) <= 3 and any(w in _NO_WORDS for w in words):
            speak_live_event(speaker, "Eray yanlış anladığını söyledi, komutu yapmıyorsun.", "Tamam, boşver.")
            return None
        if len(words) <= 3 and any(w in _YES_WORDS for w in words):
            return text
        # Eray komutu yeniden / düzelterek söyledi: onu yeni komut olarak kullan.
        cleaned = re.sub(r"^(?:hayır|hayir|yok)[\s,.!]*", "", reply.strip(), flags=re.IGNORECASE)
        return cleaned or None

    listener_conf_text = [""]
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

    try:
        while True:
            # Barge'da kesilen cevap varsa bildirimlerden önce kaldığı yerden sürdür.
            _resume_if_halted()
            _drain_bg_events(jarvis, speaker=speaker, listener=listener)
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
                remote_cmd = _pop_remote_command()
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
                        smart_endpoint=True,
                        drain_keep=drain_keep,
                    )
                    heard_conf = listener.last_confidence
                    if text:
                        try:
                            import server as _srv_src
                            _srv_src.set_source("desktop")  # PC mikrofonundan konuşuldu: ses PC'de çalsın
                        except Exception:
                            _swallowed()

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
                _chat_hold(30)  # kullanıcı konuştu: izleme yorumları 30 sn sussun

                if not from_pending:
                    print(f"\nERAY (SES) > {text}")
                    _bridge_chat("user", text)
                norm_t = _norm(text)

                # Yalnızca dolgu sesi ("hmm", "ııı", "eee") ise LLM turu açma; boşa konuşup sohbeti bölmesin.
                if _FILLER_RE.match(norm_t.strip(" .!?…,")):
                    _resume_if_halted()
                    continue

                if any(p in norm_t for p in EXIT_PHRASES):
                    barge_state.clear("durdur/yeni komut")
                    speak_live_event(speaker, "Eray vedalaşıyor ve programı kapatıyorsun.", "Görüşürüz Eray.", block=True)
                    break

                if any(p in norm_t for p in SLEEP_PHRASES):
                    active_chat = False
                    barge_state.clear("durdur/yeni komut")
                    speak_live_event(speaker, "Eray uyku moduna geçmeni istedi, seslenene kadar bekleyeceksin.", "Tamam, seslenince buradayım.", block=True, cache_key="sleep")
                    print("\n[Uyku modu: 'Lucy' diyerek uyandırabilirsin]")
                    continue

                if _apply_self_control(text, speaker):
                    continue

                if BARE_STOP_RE.match(norm_t):
                    barge_state.clear("durdur/yeni komut")
                    speaker.stop()
                    try:
                        import jarvis_bridge as _jb
                        _jb.send_action("stop")
                    except Exception:
                        _swallowed()
                    speak_live_event(speaker, "Eray durmanı istedi, konuşmayı/işlemi hemen kestin.", "Durdum.", cache_key="stopped")
                    continue

                # "tamam/evet/peki" bir onaydır: devam eden cevabı yeni bir LLM turuyla kesme.
                # AMA Lucy az önce soru sorduysa ve konuşmuyorsa bu bir CEVAPTIR → normal tur.
                answering = (not barge_state.halted) and _awaiting_answer(jarvis._session_min_id)
                if _is_ack(norm_t) and not answering:
                    _resume_if_halted()
                    continue

                # Başka birine söylenen/ortam cümlesi: Lucy cevabı kaldığı yerden sürsün.
                # Telefon/klavye komutu (from_pending) ve Lucy'nin sorusuna cevap filtreye takılmaz.
                if not from_pending and not answering:
                    _why_not = reason_not_for_jarvis(text)
                    if _why_not:
                        print(f"\n[HİTAP] Lucy'ye değil sayıldı ({_why_not}): {text}")
                        _resume_if_halted()
                        continue

                # Düşük güvenle duyulmuş bir eylem komutu (ör. İngilizce kelimeli, bozuk cümle) uygulanmadan önce teyit edilir.
                if not from_pending and _stt_needs_confirm(text, heard_conf):
                    listener_conf_text[0] = f"avg_logprob={heard_conf.get('avg_logprob')}, no_speech={heard_conf.get('no_speech')}"
                    confirmed = _confirm_heard(text)
                    if confirmed is None:
                        continue
                    text = confirmed

                # Sesli komut → Lucy aksiyonu (git/dön/takla/zıpla/dans...). Farkındalık: kısa kabul cümlesi.
                try:
                    from core import lucy_presence
                    _act = lucy_presence.dispatch_action(text)
                except Exception:
                    _act = None
                if _act:
                    try:
                        import jarvis_bridge as _jb
                        _jb.send_action(_act["id"], _act.get("params") or {}, source="user")
                    except Exception:
                        _swallowed()
                    _bridge_state("acting")
                    if _act.get("ack"):
                        speaker.speak(_act["ack"], block=False)
                    else:
                        # Statik ack yok: kısa iç ses LLM'den gelsin (animasyon beklemez).
                        try:
                            from core import bus
                            bus.publish(
                                bus.PHYSICAL_CONTACT, kind="action",
                                region=str(_act.get("id") or "action"), intensity=0.6,
                                deliver=lambda line: speaker.speak(line, block=False, interrupt=False),
                            )
                        except Exception:
                            _swallowed()
                    _chat_hold(20)
                    continue

                # Faz 2 veto kapısı: yalnız komut isteklerinde. Sohbet fast-lane.
                _lane_v = fast_lane.classify(text)
                if _lane_v == "command":
                    _gate = _veto_check(text)
                    if _gate.get("mode") == "veto":
                        _vline = _veto_line()
                        print(f"\n[VETO] JARVIS > {_vline}\n")
                        try:
                            _bridge_chat("assistant", _vline)
                        except Exception:
                            _swallowed()
                        speaker.speak(_vline, block=False)
                        _chat_hold(15)
                        continue

                # Barge-in anında kesilen cümle bilgisi çalma thread'inde biraz sonra hazır olur; şimdi tazele.
                last_interrupt[0] = speaker.get_last_interrupt() or last_interrupt[0]
                reflex = try_fast_reflex(text, interrupted_context=last_interrupt[0])
                if reflex and reflex.get("handled"):
                    if reflex.get("consume_interrupt"):
                        last_interrupt[0] = None
                    ans = reflex["answer"]
                    print(f"\n[REFLEKS] JARVIS > {ans}\n")
                    speaker.speak(ans, block=False)
                    continue

                _bridge_state("thinking")
                answer, already_streamed, next_text = run_task_with_live_voice(text)
                last_activity = time.monotonic()
                if next_text:
                    pending_text = next_text
                if answer:
                    print(f"\nJARVIS > {answer}\n")
                    _bridge_chat("assistant", answer)
                    if not already_streamed:
                        _speech = jarvis.summarize_for_speech(answer)
                        # Kullanıcı o anda konuşuyorsa cevabı kaybetme; sonraki turda oku.
                        if _speech and speaker.speak(_speech, block=False) is False:
                            _DEFERRED_SPEECH.append(([_speech], []))
                if not (speaker.is_speaking() or already_streamed):
                    _bridge_state("idle")
                _chat_hold(25)  # cevap bitti: izleme 25 sn daha sussun
            else:
                # Uyku modunda bile Lucy bir bildirim okurken sen konuşmaya başlarsan sussun.
                text = listener.listen_once(
                    timeout=POLL_SEC,
                    silence_duration=1.25,
                    is_speaking_fn=speaker.is_speaking,
                    on_speech_start=_stop_speaking_on_user_voice,
                    barge_in_multiplier=barge_mult,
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

                if any(p in _norm(command) for p in EXIT_PHRASES):
                    speak_live_event(speaker, "Eray vedalaşıyor ve programı kapatıyorsun.", "Görüşürüz Eray.", block=True)
                    break

                if command:
                    if _apply_self_control(command, speaker):
                        continue
                    answer, already_streamed, next_text = run_task_with_live_voice(command)
                    last_activity = time.monotonic()
                    if next_text:
                        pending_text = next_text
                    if answer:
                        print(f"\nJARVIS > {answer}\n")
                        if not already_streamed:
                            speaker.speak(answer, block=False)
                else:
                    speak_live_event(speaker, "Uyku modundaydın, Eray sana Lucy diye seslendi ve uyandın.", "Dinliyorum.", cache_key="wake")

    except KeyboardInterrupt:
        print("\nJARVIS > Görüşürüz.")
    finally:
        listener.stop()
        speaker.close()


def main():
    import sys
    # --doctor: Jarvis'i başlatmadan kurulum raporu (setup_logging'den ÖNCE, çıktı konsola gitsin).
    if "--doctor" in sys.argv:
        from tools.doctor import main as _doctor_main
        raise SystemExit(_doctor_main())
    from core.jarvis_log import setup_logging
    setup_logging("main")
    print("\n================================")
    print("        JARVIS ONLINE (v3.0)")
    print("================================")

    mode = "voice"
    if "--text" in sys.argv or "-t" in sys.argv:
        mode = "text"
    elif "--turn-voice" in sys.argv or "--tv" in sys.argv:
        print("[UYARI] Turn-based sesli mod kaldırıldı; normal sesli mod açılıyor.")

    jarvis = Jarvis()
    from core import modules
    modules.load_builtin()  # olay abonelikleri (iç ses, izleme, etkileşim tepkisi)

    try:
        if mode == "text":
            run_text_mode(jarvis)
        else:
            run_voice_mode(jarvis)
    finally:
        try:
            modules.shutdown_all()  # thread'li modülleri (iç ses vb.) düzgün durdur
        except Exception:
            _swallowed()
        jarvis.close()


if __name__ == "__main__":
    main()