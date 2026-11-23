"""Cümle seslendirme sarmalayıcıları (core/brain.py'den ayrıştırıldı — ADR-038 C, 2026-11-18).

`_wrap_directives`: [anim:..]/[ifade:..] yönergelerini ayıklar, duygu + jest gönderir, temiz cümleyi iletir.
`_emit_sentences`: araç turunun son cevabını cümle cümle seslendirir, GERÇEKTEN söylenen metni döner.
`heard_reply`: tur durdurulduysa geçmişe yazılacak söylenmiş cevap (tur 10 R10-1).
`remember_reply`: kaydedilen cevabı belleğe yazar (yalnız kullanıcı turu; tur 11 R11-3); müzakeredeki isteğin tavır
etiketini irade'ye iletir (Adım 3; `core/mind/will.note_reply`); araç çağrılmayan turdaki öfkeyle ret etiketini
duyguya iletir (C3; `soul/veto_gate.note_reply`).
"""
from core.jarvis_log import swallowed as _swallowed


def _emit_sentences(text, on_sentence, cancel_event=None) -> str:
    """Cevabı cümle cümle `on_sentence`'e verir (iptal gelince keser); söylenen cümleleri birleşik döner."""
    if not text or on_sentence is None:
        return ""
    from core.brain import _SENTENCE_SPLIT_RE
    from core.brain_util import _clean_dsml_leak

    said = []
    for part in _SENTENCE_SPLIT_RE.split(text.strip()):
        if cancel_event and cancel_event.is_set():
            break
        clean = _clean_dsml_leak(part)
        if clean:
            on_sentence(clean)
            said.append(clean)
    return " ".join(said)


def heard_reply(spoken, cancel_event) -> tuple[str, bool]:
    """(geçmişe yazılacak söylenmiş cevap, tur durduruldu mu) — iptal durumu TEK kez okunur.

    Tur 10 R10-1: sesli modda araç turunun cevabı denetimden ÖNCE söylenir; Eray denetim sürerken sözü keserse tur
    iptaldir ama Eray o cevabı DUYDU: geçmişe, belleğe ve ruh haline o (denetim notu olmadan) yazılır. Hiçbir şey
    söylenmediyse (yazılı mod) ya da söylenen yalnız etiketse "" (R9-4: görülmeyen cevap yazılmaz)."""
    from core.turn.lane import tags_only

    stopped = bool(cancel_event is not None and cancel_event.is_set())
    text = str(spoken or "").strip()
    return (text if stopped and text and not tags_only(text) else ""), stopped


def split_will_tags(answer) -> tuple[str, str]:
    """(temiz, ham): irade etiketleri (`[tavir: …]`, `[teklif: …]`, `[istek: …]`, `[ret: …]`, `[yuru: …]`) temiz metinden çıkar —
    sohbet paneli, konsol, geçmiş, bellek ve dönüş değeri temiz metni görür; ham metin YALNIZ `remember_reply(raw=…)` →
    `will.note_reply` / `veto_gate.note_reply`'a gider (Adım 3, fix 1; C3)."""
    raw = str(answer or "")
    from core.mind import will
    return will.strip_tags(raw), raw


def remember_reply(answer, raw=None, acted: bool = False, test: bool = False) -> None:
    """Lucy'nin geçmişe yazılan cevabı belleğe (`core.mind.remember`); bellek düşerse tur bozulmaz. `raw`: etiketli
    ham cevap (irade etiketleri; verilmezse `answer`). Boş `answer` (yalnız etiket) belleğe yazılmaz. `acted`: bu turda
    Lucy bir araç çağırdı mı (C3: öfkeyle ret `[ret: …]` yalnız araç çağrılmayan turda kayda geçer).

    Tur 11 R11-3: yalnız kullanıcı turu çağırır; denetim düzeltme turu (`skip_critic`) kaydetmez, hatırlamaz.
    `test`: Claude test turn (`core/claudetest`) — no memory, will stance or anger-refusal record; the body tag
    (`[yuru: …]`, an action) still goes through."""
    text = str(answer if raw is None else raw or "")
    if test:
        from core import claudetest
        claudetest.note("reply memory / will stance / veto record")
    else:
        _remember_personal(answer, text, acted)
    try:
        # Y1 (söz = eylem, §2.16): cevabın `[yuru: hedef]` etiketi → yürüyüş (core/mind/initiative.note_reply; arka plan).
        from core.mind import initiative
        initiative.note_reply(text)
    except (ImportError, OSError, ValueError, TypeError, KeyError, RuntimeError):
        _swallowed()


def _remember_personal(answer, text, acted) -> None:
    """Memory, will stance and anger-refusal record of Lucy's reply (skipped on a Claude test turn)."""
    if answer:
        try:
            from core import mind
            mind.remember(answer, "chat")
        except Exception:
            _swallowed()
    try:
        # Adım 3 (irade): müzakeredeki isteğe Lucy'nin seçtiği tavır (cevabındaki [tavir: …] / [teklif: …] etiketi).
        from core.mind import will
        will.note_reply(text)
    except (ImportError, OSError, ValueError, TypeError, KeyError):
        _swallowed()
    try:
        # C3 (öfkeyle ret): Lucy'nin kararı; kayıt yalnız araç çağrılmayan turda (soul/veto_gate.note_reply). Kilit
        # tutulmadan çağrılır (veto_gate → state_manager / mood).
        from soul import veto_gate
        veto_gate.note_reply(text, acted=bool(acted))
    except (ImportError, OSError, ValueError, TypeError, KeyError):
        _swallowed()


def _will_tag_at(sentence) -> int:
    """İrade etiketinin başladığı yer (-1: yok). Biçim işi."""
    try:
        from core.mind import will
        m = will.TAG_OPEN_RE.search(str(sentence or ""))
    except ImportError:
        return -1
    return m.start() if m else -1


def requested_body(anlam_box, new_turn: bool = True):
    """C5 G1: the `requested` source for `_wrap_directives` — a callable that reads Understanding's body requests
    (`gesture.requested_from`) once the turn's `anlam_box` is filled. A new user turn starts a new exchange, so the
    fast path's "already done" marks of earlier exchanges are forgotten (`gesture.fast_done()`)."""
    from core.mind import gesture

    if new_turn:
        gesture.fast_done()

    def _read() -> frozenset:
        if not anlam_box or not anlam_box.get("ev") or not anlam_box["ev"].is_set():
            return frozenset()
        return gesture.requested_from(anlam_box.get("anlam"))
    return _read


def _wrap_directives(on_sentence, requested=frozenset()):
    """on_sentence'i sarar: [anim:..]/[ifade:..] etiketlerini ayıkla, duygu + jest gönder.

    `[anim]` yalnız öneridir; oynatılacak jesti core.mind.gesture o anki duyguya göre seçer. `requested`: the body
    actions Eray asked for, from Understanding (`gesture.requested_from(anlam)`; ADR-043) — a frozenset or a
    zero-argument callable read per sentence (Understanding may land after the reply starts streaming).
    İrade etiketi (`[tavir:`, `[teklif:`, `[istek:`, `[ret:`; tek liste `will.IRADE_ETIKETLERI`) görülünce o noktadan sonra bu turda HİÇBİR şey seslendirilmez:
    etiketler sözleşme gereği cevabın sonundadır; akış bölücüsü etiketin içinden cümle bölse de ("… söz. Gerçekten!]")
    parçası okunmaz (Adım 3, fix 1)."""
    muted = {"on": False}

    def _requested() -> frozenset:
        try:
            got = requested() if callable(requested) else requested
            return frozenset(got or ())
        except (TypeError, ValueError, KeyError, AttributeError):
            _swallowed()
            return frozenset()

    def _speaker(sentence):
        if muted["on"]:
            return
        cut = _will_tag_at(sentence)
        if cut >= 0:
            muted["on"] = True
            sentence = str(sentence)[:cut]
            if not sentence.strip():
                return
        clean, action, emotion = sentence, None, None
        try:
            from core.lucy_presence import parse_directives
            clean, action, emotion = parse_directives(sentence)
        except Exception:
            _swallowed()
        try:
            import jarvis_bridge
            if emotion:
                jarvis_bridge.set_emotion(str(emotion), hold_ms=6000)
            if action:
                from core.mind import gesture
                chosen, why = gesture.choose(str(action), emotion, clean, requested=_requested())
                try:
                    from core.system_log import system_log
                    system_log("info", "gesture", f"öneri={action} duygu={emotion} -> {chosen} ({why})",
                               echo_console=False)
                except Exception:
                    _swallowed()
                if chosen:
                    # Eray istediyse kullanıcı yetkisi; yoksa yalnız jest (speech) — PostureMachine
                    # ilkesi: konuşma/jest alt vücudu değiştiremez (eskiden "rule" ile zeminde değiştirebiliyordu).
                    src = "user" if why == gesture.WHY_REQUESTED else "speech"
                    jarvis_bridge.send_action(chosen, {}, source=src)
        except Exception:
            _swallowed()
        if clean:
            try:
                on_sentence(clean)
            except Exception:
                _swallowed()
    return _speaker
