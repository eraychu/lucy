"""Arka plan bildirimleri ve ertelenen söz: hatırlatmalar, arka plan onayları, iş sonuçları, işçi notları, izleme
yorumları (`_drain_bg_events`) ve sohbet cevabının tek konuşma kapısı (`_say`; söylenemeyen söz kaybolmaz).

`mind/dialog_loop.py`'den BİREBİR taşındı (Task 0, 2026-11-20; B grubu, ast.dump eşitliği doğrulandı).
"""
import time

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
        return presence.is_away()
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


def _say(speaker, text, where=""):
    """Sohbet cevabı için tek kapı: söylenemezse (Eray konuşuyor) ASLA sessiz kaybolmaz → erteleme
    kuyruğu (`_drain_bg_events` sonra okur) + system.log `speech` kaydı. Röntgen 2026-11-18: refleks,
    veto, eylem onayı, canlı durum ve uyanma yolu `speak()`'in False dönüşünü yok sayıyordu."""
    text = str(text or "").strip()
    if not text or speaker is None:
        return False
    ok = speaker.speak(text, block=False)
    if ok is False:
        _DEFERRED_SPEECH.append(([text], []))
        _SPEECH_DEFERRED_COUNT[0] += 1
        from core.system_log import system_log  # kendi içinde hata yutar
        system_log("warning", "speech", f"ertelendi ({where or '?'}): {text[:80]}")
    return ok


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








def _drain_bg_events(jarvis, speaker=None, listener=None, ask_answer=None):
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
    delivered = False
    try:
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

        notes = jarvis.tasks.pop_notifications()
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
                try:
                    from tools.video import record_comment
                    record_comment(n["result"])
                except Exception:
                    _swallowed()
                instruction = (
                    "Sen Eray'la birlikte video izliyorsun. Aşağıdaki, videoyla ilgili az önce yaptığın yorumun "
                    "metnidir. Bunu görev bitti haberi gibi değil, yanında izleyen bir arkadaş gibi doğrudan, "
                    "araya kısa ve yerinde girerek söyle."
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
