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


def _start_understanding(text, hints=None, running=None):
    """Sözü arka planda anla; davranış değişikliklerini gelir gelmez uygula. Kutu: {"ev": Event, "anlam": Anlam|None}.
    `hints`: anlamaya giden ek sinyaller (ör. {"duyma": "düşük güven"}; A3c; araya giren sözde `lucy_su_an`).
    `running`: söz araya girdiyse süren işin defter kimliği ("" → yalnız konuşuyordu; None → boşta;
    `core/turn/interruption.apply_changes`). `applied`: gerçekten uygulananlar."""
    box = {"ev": threading.Event(), "anlam": None, "applied": [], "gorev_cevabi": []}
    from core import claudetest
    if claudetest.active(text):   # Claude test turn: understanding knows it is a developer test command
        hints = {**(hints or {}), "claudetest": claudetest.PROMPT_LINE}
    heard_at = time.time()   # söz damgası: bu söze verilen cevabın etiketi bundan sonra yazılır (irade)

    def _run():
        try:
            from core import understanding
            anlam = understanding.understand(text, source="voice", hints=hints)
            box["anlam"] = anlam
            if anlam is not None:
                box["applied"] = _apply_changes(anlam, text, running=running)
                box["gorev_cevabi"] = _answer_missions(anlam)
                _apply_feelings(anlam, text)
                _apply_will(anlam, text, heard_at)
        except Exception:  # noqa: BLE001 — anlama yoksa karar "cevap ver" (beyin anlar); kelime yedeği yok
            _swallowed()
        finally:
            box["ev"].set()
        _note_acquaintance(box["anlam"], text, box["applied"], heard_at)   # C6: after ev, off the reply path

    threading.Thread(target=_run, name="anlama", daemon=True).start()
    return box


def _understand_now(text, timeout=8.0):
    box = _start_understanding(text)
    box["ev"].wait(timeout)
    return box["anlam"]


def _understand_interruption(text, user_text, status, paused, worker=None, hearing=None):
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
    if hearing:   # CT1 B4 N2: tetiksiz kısık söz "yankı olabilir" bilgisiyle gider; karar Anlama'nın
        box = _start_understanding(text, hints=dict(_interruption.doing_now(user_text, status, running), duyma=hearing),
                                   running=running)
    else:
        box = _start_understanding(text, hints=_interruption.doing_now(user_text, status, running), running=running)
    box["running"] = running
    box["key"] = key
    box["ev"].wait(8.0)
    # CT1 final N1: söz iş açılmadan geldiyse iş anlama sürerken başlamış olabilir — karar ve durdurma TAZE süren işle
    # (eskiden "onu boşver" kimliksiz durduruyordu: iş "durduruldu" ama nedeni yazılmıyordu).
    if worker is not None:
        box["key"] = box["key"] or _lane.turn_task(worker)
        if not running:
            running = box["running"] = _turn_running(worker)
    return box, decide_interruption(box["anlam"], paused, running)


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
    from core.turn import addenda, lane
    box_i = box_i or {}
    key = box_i.get("key") or (lane.turn_task(worker) if worker is not None else "")
    if key:
        running = commitments.running_id(key)
        # Adım 4 Görev 8: sözün anlaşılan aileleri koşan turun kapsamına girer (`provenance.extend`; kapsam denetimi).
        # Anlam yoksa/okunamazsa aile verilmez: turun var olan aileleri korunur (denetim boşalmaz).
        try:
            from core.understanding.capabilities import plan_for
            _plan = plan_for(box_i.get("anlam"))
            _aileler = tuple(_plan.families) if _plan is not None and _plan.lane != "chat" else ()
        except (ImportError, AttributeError, KeyError, TypeError, ValueError):
            _aileler = ()
        addenda.push(key, said, kaynak, aileler=_aileler)
        if running:
            commitments.extend(running, said)
        return "ek", key, running
    anlam = turn_box.get("anlam") if turn_box is not None and turn_box["ev"].is_set() else None
    if anlam is None or anlam.hedefler or anlam.hizli_eylem:
        return "birlesik", f"{user_text} {said}", ""
    return "ayri", said, ""


def _leftover_addenda(added, keep=False):
    """Tur bitti: beynin tüketmediği ekler (son cevaptan sonra geldi) tek söz olarak — sonraki tur olur; kutular
    temizlenir. `added`: (tur kimliği, işin kimliği) çiftleri. Bu turda yapılmayan ek işin defterinden düşer (iş
    "…; ek: …" ile yapıldı görünmesin; ek sonraki turda kendi işi olur). `keep` (CT1 final N2): iş durduruldu ya da
    yeni isteğe geçildi — ek durdurulan işin defterinde KALIR ("devam et"te kaybolmaz). Ek yoksa ""."""
    from core.mind import commitments
    from core.turn import addenda
    texts = []
    for key, job in added:
        for e in addenda.leftover(key):
            texts.append(e["text"])
            if job and not keep:
                commitments.unextend(job, e["text"])
    return " ".join(texts)


def _take_understanding(carried, text, hints=None):
    """Araya giren söz yeni tura döndüyse o sözün ZATEN anlaşılmış kutusu taşınır: yeniden anlaşılmaz, değişiklikleri
    ikinci kez uygulanmaz. Taşınan kutu yoksa (ya da söz farklıysa) söz şimdi anlaşılmaya başlar."""
    box = carried.get("box") if carried.get("text") == text else None
    carried.clear()
    return box if box is not None else _start_understanding(text, hints=hints)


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
        if speaker is not None:
            try:
                speaker.speak(line, block=False, interrupt=False)
            except Exception:
                _swallowed()
    set_chat_hold(15, turn="lucy")   # Lucy'nin sözü (zemini tutmaz)
    return True


def _ask_clarification(anlam, text, speaker=None, note=""):
    """Netleştirme kapısı (ses ve yazılı yol; A3c): iş isteyen ama emin olunamayan söz ya da hangi işten vazgeçildiği
    belli olmayan söz → iş YAPILMAZ, Lucy kendi sözüyle sorar; soru Bekleyen Sorular'a açılır, Eray'ın cevabı bu
    bağlamla anlaşılır. Soru görev defterinde açılır (`commitments.ask`, her zaman TEK soru): iş isteği deftere
    "netleştirme bekliyor" olarak yazılır (cevap o işin devamı); yalnız vazgec bekleten sorunun `istek`i yoktur
    (vazgeçme cümlesi iş değildir). `note`: Lucy'nin bilmesi gereken doğrulanmış durum (ör. süren işi durdurdu).
    Dönüş: sorulan cümle."""
    from core.mind import commitments
    from core.understanding.turn import held_drop
    wants_work = bool(anlam.hedefler or anlam.hizli_eylem)
    situation = ("İşi YAPMADIN" if wants_work else
                 "Eray bir işinden vazgeçtiğini söyledi ama hangisi olduğu belli değil; hiçbir işi kapatmadın")
    situation += f". {note}" if note else ""
    try:
        from core.live_voice import generate_live_reaction
        line = generate_live_reaction(
            f"Eray şunu dedi ama tam anlaşılamadı: «{text}». Anladığın: {anlam.anlam}. Netleştirmen gereken: "
            f"{anlam.netlestir}. {situation}. Kendi sözünle çok kısa sor.", fallback="")
    except Exception:  # noqa: BLE001 — cümle üretilemezse anlama katmanının sorusu kullanılır (hazır cümle yok)
        line = ""
    line = line or anlam.netlestir
    commitments.ask(text, f"Eray'ın «{text[:80]}» sözü — Lucy sordu: {line[:120]}", istek=wants_work,
                    vazgec=held_drop(anlam))
    print(f"\nLUCY (NETLEŞTİRME) > {line}")
    send_chat("assistant", line)
    if speaker is not None:
        _say(speaker, line, "netleştirme")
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
