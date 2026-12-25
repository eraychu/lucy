"""Cümle seslendirme sarmalayıcıları (core/brain.py'den ayrıştırıldı — ADR-038 C, 2026-11-18).

`_wrap_directives`: [anim:..]/[ifade:..] yönergelerini ayıklar, duygu + jest gönderir, temiz cümleyi iletir.
`_emit_sentences`: araç turunun son cevabını cümle cümle seslendirir, GERÇEKTEN söylenen metni döner.
`heard_reply`: tur durdurulduysa geçmişe yazılacak söylenmiş cevap (tur 10 R10-1).
`remember_reply`: kaydedilen cevabı belleğe yazar (yalnız kullanıcı turu; tur 11 R11-3); müzakeredeki isteğin tavır
etiketini irade'ye iletir (Adım 3; `core/mind/will.note_reply`); araç çağrılmayan turdaki öfkeyle ret etiketini
duyguya iletir (C3; `soul/veto_gate.note_reply`).
"""
import re
import sys
import threading

from core.jarvis_log import swallowed as _swallowed


# Format work at the speech boundary (not a decision): markdown marks never reach the voice. Bold/italic stars,
# `__`, backticks, and a list dash/bullet or header mark at the start of a line ("- **Flow (C):** ..." -> "Flow (C): ...").
# A dash glued to a number ("-5") is not a list mark and stays.
_MD_SPEECH_RE = re.compile(r"\*+|__|`+|^[ \t]*(?:[-•‣▪]|#{1,6})[ \t]+", re.M)


def speech_form(text) -> str:
    """The sentence as it is spoken: markdown marks removed, whitespace folded; the words are untouched (eval g2)."""
    return " ".join(_MD_SPEECH_RE.sub("", str(text or "")).split())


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


def summarize_for_speech(client, text, instruction=None, fallback=None) -> str:
    """Metni sesli söylenecek konuşma diline çevirir (uzunluğu cevabın kendisi belirler; kesme yok). Moved out of
    `core/brain.Jarvis.summarize_for_speech` unchanged (2026-12-14, brain.py size guardrail); the method delegates here.

    instruction: Modele verilen TALİMAT (ör. "arka plan görevi bitti, haber ver"). Talimat ayrı bir sistem mesajıdır;
    konuşulacak içerik (text) ise veri olarak verilir, böylece talimat cümlesi sese karışmaz. fallback: LLM başarısız
    olursa ya da boş/biçim-only çıktı verirse söylenecek açıkça sağlanmış güvenli cümle; yoksa sessizlik (`""`).
    Ham veri asla yedek olarak seslendirilmez. `client`: the brain's status client (`Jarvis._status_client`)."""
    from core import brain as _b
    from soul import persona as _persona

    raw = (text or "").strip()
    if not raw and not instruction:
        return ""
    # [SESSIZ] sözleşmesi: proaktif hat "konuşmaya değmez" dediyse ses çıkarma.
    if re.search(r"\[\s*sess[İIiıi]z\s*\]", raw, re.IGNORECASE):
        return ""
    if not instruction and len(raw) <= 240 and "```" not in raw and "\n-" not in raw and "\n*" not in raw:
        return raw
    # Sesli okuma hızlı yolu: ek LLM çağrısı yok; yalnız biçim temizliği (cevap kesilmez, uzunluğu Lucy seçer).
    if not instruction:
        return _b._voice_short(raw)

    # CT1 B1 tek ses: kimlik + duygu + ortak bağlam live_voice'tan (ayrı "asistan" istemi yok); talimat ve biçim
    # kuralları bunun üstüne eklenir. (Talimatsız yol yukarıda LLM'siz döner.)
    from core import live_voice

    system = (
        live_voice.speech_system() + "\n" + instruction.strip() + " "
        "Sana verilen talimatı veya görev tanımını kelimesi kelimesine OKUMA ve tekrar etme; yalnızca "
        + _persona.user_name() + "'a söylenecek cümleleri yaz. Markdown, yıldız, kod, dosya yolu, araç ya da "
        "fonksiyon adı veya uzun sayı listesi okuma; işi kendi sözünle anlat. Akıcı, samimi Türkçe konuşma "
        "diliyle, özü kısa ve yerinde söyle; cümleleri mutlaka tamamla."
    )
    user_content = f"[VERİ]\n{raw[:2500] or '(içerik yok)'}"
    safe_fallback = fallback if fallback is not None else ""

    def _without_fenced_code(value: str) -> str:
        """Markdown fenced kod bloklarını (``` / ~~~, açık kapanmamış olanlar dahil) atar; çevresindeki düz metin kalır."""
        value = re.sub(r"(`{3,}|~{3,})[^\n]*?\1", " ", value)   # aynı satırdaki fenced blok
        kept = []
        fence_char, fence_len = "", 0
        for line in value.splitlines(keepends=True):
            body = line.lstrip(" \t")
            if not fence_char:
                m = re.search(r"(`{3,}|~{3,})", line)
                if m:
                    before = line[:m.start()]
                    if before.strip():
                        kept.append(before if before.endswith((" ", "\t", "\n")) else before + " ")
                    fence_char, fence_len = m.group(1)[0], len(m.group(1))
                else:
                    kept.append(line)
                continue
            if re.match(rf"{re.escape(fence_char)}{{{fence_len},}}[ \t]*(?:\r?\n)?$", body):
                fence_char, fence_len = "", 0
        return "".join(kept)

    try:
        resp = client.chat.completions.create(
            model=None,   # the purpose chain picks the model (core/model_policy.py roles)
            temperature=0.5,
            max_tokens=_b._SES_KACAK_TOKEN,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user_content},
            ],
        )
        choice = resp.choices[0]
        content = _without_fenced_code(_b._clean_dsml_leak(choice.message.content or ""))
        if re.search(r"\[\s*sess[İIiıi]z\s*\]", content, re.IGNORECASE):
            return ""
        # Son güvence; özet bitmiş/takılmış işi anlatır → araç adı zamansız ad öbeğine döner (ongoing=False).
        out = live_voice.clean_spoken(content, ongoing=False)
        if out and getattr(choice, "finish_reason", None) == "length":
            out = _b._trim_to_sentence(out)
        return out if out and any(ch.isalnum() for ch in out) else safe_fallback
    except Exception:  # noqa: BLE001 - any failure returns only the explicit safe fallback (or silence)
        return safe_fallback


def inner_voice(jarvis, kind: str, region: str = "", intensity: float = 0.5, extra: str = "", avoid: str = "",
                tags: list | None = None) -> str:
    """Fiziksel temas / spontan an için LLM'den tek kısa iç ses cümlesi üret. Moved out of `core/brain.Jarvis.inner_voice`
    unchanged (2026-12-16, brain.py size guardrail); the method delegates here. `jarvis`: its `_voice_lock`,
    `_voice_context` and `_voice_recent`.

    Statik replik YOK. LLM yoksa/başarısızsa boş döner; çağıran susar. `tags` verilirse modelin yazdığı köşeli
    etiketler (ör. iç sesin isteği `[istek: …]`, Adım 3) temizlenmeden önce buraya eklenir (biçim işi).
    """
    from core import brain as _b

    if not jarvis._voice_lock.acquire(blocking=False):
        return ""
    try:
        system, user = jarvis._voice_context(kind, region, intensity, " ".join(x for x in (extra, avoid) if x).strip())
        from core.llm_gateway import create
        resp = create(
            "live",
            messages=[{"role": "system", "content": system},
                      {"role": "user", "content": user}],
            temperature=0.95,
            max_tokens=_b._SES_KACAK_TOKEN,   # yalnız kaçak sigortası; söz uzunluğu modelin (kısa sınır yok)
            timeout=6,
        )
        choice = resp.choices[0]
        raw = (choice.message.content or "").strip()
        cut = getattr(choice, "finish_reason", None) == "length"
    except Exception:  # noqa: BLE001 - unchanged from the brain method: no line, the caller stays quiet
        return ""
    finally:
        try:
            jarvis._voice_lock.release()
        except Exception:  # noqa: BLE001
            _swallowed()
    if re.search(r"\[\s*sess[İIiıi]z\s*\]", raw, re.IGNORECASE):
        return ""
    if "</think>" in raw:
        raw = raw.split("</think>")[-1].strip()
    if tags is not None:
        tags.extend(re.findall(r"\[[^\[\]\n]{1,200}\]", raw))
    raw = re.sub(r"\[[^\[\]\n]{1,200}\]" if tags is not None else r"\[[^\[\]\n]{1,80}\]", " ", raw)
    line = " ".join(str(raw).strip().strip('"“”').split())
    if cut or len(line) > _b._SES_KACAK_SINIRI:
        # Söz kelimenin ortasında kesilmez: sigortaya takılan söz son tam cümlede biter.
        line = _b._trim_to_sentence(line[:_b._SES_KACAK_SINIRI])
    if not line:
        return ""
    # Tekrar kararı + hafızaya yazma tek yerde: core.mind (VoiceGate/RepeatGuard).
    jarvis._voice_recent.append(line)
    return line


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


def _turn_mood(message, has_understanding):
    from soul import mood as _mood

    try:
        _mood_before = _mood.emotion_axes()
        _mood.tick_turn()
        if not has_understanding:   # A3c: anlam varsa Eray'ın tutumu anlamdan (mind/turn_control._apply_feelings)
            _mood.on_user_message(str(message))
            from soul import repair_loop
            repair_loop.after_user_message(str(message), before=_mood_before)
        try:
            from soul import jealousy_guard
            jealousy_guard.mark_activity()
        except Exception:
            _swallowed()
        from core import emotion_sync
        emotion_sync.push()
    except Exception:
        _swallowed()


def remember_reply(answer, raw=None, acted: bool = False, test: bool = False, answers_him=True) -> None:
    """Lucy'nin geçmişe yazılan cevabı belleğe (`core.mind.remember`); bellek düşerse tur bozulmaz. `raw`: etiketli
    ham cevap (irade etiketleri; verilmezse `answer`). Boş `answer` (yalnız etiket) belleğe yazılmaz. `acted`: bu turda
    Lucy bir araç çağırdı mı (C3: öfkeyle ret `[ret: …]` yalnız araç çağrılmayan turda kayda geçer).

    Tur 11 R11-3: yalnız kullanıcı turu çağırır; denetim düzeltme turu (`skip_critic`) kaydetmez, hatırlamaz.
    `test`: Claude test turn (`core/claudetest`) — no memory, will stance or anger-refusal record; the body tag
    (`[yuru: …]`, an action) still goes through.
    `answers_him` (review W1 MF1): were the words this reply answers clearly said to her — a bool or a zero-argument callable
    (`chat_escape.said_to_her`, evaluated only when a hold tag exists). A reply to a guest's / the TV's / unclear words, or to
    an understanding that never arrived, keeps her hold tags quarantined (`rapport.note_reply`); the default is the old one."""
    text = str(answer if raw is None else raw or "")
    try:   # her raw reply (tags included) at debug level: what she wrote is the evidence for what her hands did (secrets are redacted by the log)
        from core.system_log import system_log
        system_log("debug", "cevap_ham", f"{text[:500]!r}", echo_console=False)
    except Exception:  # noqa: BLE001 — a log line must never break the turn
        _swallowed()
    if test:
        from core import claudetest
        claudetest.note("reply memory / will stance / veto record")
    else:
        from core import thin_core
        if not thin_core.defer(_remember_personal, answer, text, acted, answers_him):
            _remember_personal(answer, text, acted, answers_him)
    try:
        # Y1 (söz = eylem, §2.16): cevabın `[yuru: hedef]` etiketi → yürüyüş (core/mind/initiative.note_reply; arka plan).
        from core.mind import initiative
        initiative.note_reply(text)
    except (ImportError, OSError, ValueError, TypeError, KeyError, RuntimeError):
        _swallowed()


def _remember_personal(answer, text, acted, answers_him=True) -> None:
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
        # 6g: Lucy'nin cevabındaki `[sitem: kimlik]` işareti = kırgınlığı gerçekten dile getirdi (kelime eşleşmesi yok).
        from soul import mood
        mood.note_voiced(text)
    except (ImportError, OSError, ValueError, TypeError, KeyError):
        _swallowed()
    try:
        # C3 (öfkeyle ret): Lucy'nin kararı; kayıt yalnız araç çağrılmayan turda (soul/veto_gate.note_reply). Kilit
        # tutulmadan çağrılır (veto_gate → state_manager / mood).
        from soul import veto_gate
        veto_gate.note_reply(text, acted=bool(acted))
    except (ImportError, OSError, ValueError, TypeError, KeyError):
        _swallowed()
    try:
        # 2026-12-12: `[birak: kimlik — neden]` / `[tut: söz]` — her holds. A chat reply answers Eray's message; rapport
        # applies the tags only if nothing from outside entered this turn (else quarantined).
        from core.mind import rapport
        rapport.note_reply(text, answers_him=answers_him)
    except (ImportError, OSError, ValueError, TypeError, KeyError, RuntimeError):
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

    class _Requested:
        """The asked body actions of this turn (called per sentence), once the understanding landed (empty before). With her clip
        tag as her hand (`beden.anlama_oynatir` off) playback never waits for this verdict: it only tells whether Eray asked
        (his own clip is not interrupted by an unasked one, his off-list override); the rollback's dice read it as before."""

        def __call__(self) -> frozenset:
            if not anlam_box or not anlam_box.get("ev") or not anlam_box["ev"].is_set():
                return frozenset()
            return gesture.requested_from(anlam_box.get("anlam"))

    return _Requested()


_PROBE = threading.local()


def set_gate_probe(fn) -> None:
    """The turn's gate for a reply that is ONLY tags (`on_sentence.gate_probe`, see `_wrap_directives`), registered on the turn's
    own thread: the brain wraps the sink for its latency clock (`brain.ask`), which hides the sink's attributes, so a silent
    reply ("otur ve sus" -> `[anim: sit]` and no sentence) never reached the gate and her tag never acted (rehearsal wave2c).
    Read once, when the sink is wrapped (the same thread runs `ask`). None clears it."""
    _PROBE.fn = fn


def _wrap_directives(on_sentence, requested=frozenset(), spoken: bool = False):
    """on_sentence'i sarar: [anim:..]/[ifade:..] etiketlerini ayıkla, duygu + jest gönder.

    `[anim]` yalnız öneridir; oynatılacak jesti core.mind.gesture o anki duyguya göre seçer. `requested`: the body
    actions Eray asked for, from Understanding (`gesture.requested_from(anlam)`; ADR-043) — a frozenset or a
    zero-argument callable read per sentence (Understanding may land after the reply starts streaming). Body tags act AFTER
    `on_sentence(clean)` returned and only if it did not return False (its turn gate said no): see `_speaker`.
    İrade etiketi (`[tavir:`, `[teklif:`, `[istek:`, `[ret:`; tek liste `will.IRADE_ETIKETLERI`) görülünce o noktadan sonra bu turda HİÇBİR şey seslendirilmez:
    etiketler sözleşme gereği cevabın sonundadır; akış bölücüsü etiketin içinden cümle bölse de ("… söz. Gerçekten!]")
    parçası okunmaz (Adım 3, fix 1).
    `spoken` (voice mode): every sentence, in any lane, reaches the sink in spoken form (`speech_form`)."""
    muted = {"on": False}
    # Body tags (emotion, gesture, posture) act only AFTER the sentence they ride on passed the turn gate (`on_sentence`:
    # the dialog loop's addressee / turn gate returns False for a turn that is not for her, sleep / quit / quick, a cut
    # turn): a reply drafted before the understanding landed must not sit / stand her for words that were never hers or
    # for a line that is never spoken (review W2A M1). A tag-only part queues until a sentence is taken.
    pending: list[tuple] = []
    gate = {"taken": False, "blocked": False}
    probe_fn = getattr(on_sentence, "gate_probe", None) or getattr(_PROBE, "fn", None)

    def _requested() -> frozenset:
        try:
            got = requested() if callable(requested) else requested
            return frozenset(got or ())
        except (TypeError, ValueError, KeyError, AttributeError):
            _swallowed()
            return frozenset()

    def _act_body(action, emotion, clean) -> None:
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
                    own_pose = why == gesture.WHY_OWN_POSTURE   # her posture tag = her own decision: source "self"
                    if own_pose:
                        src = "self"
                    if src == "user":
                        # A posture he asked for is entered as her own (`self`, like `soul/self_control`): his word
                        # stays a hold she weighs, never a seat marked his that she cannot leave (ADR-072).
                        from core import posture
                        if posture.posture_for_action(str(chosen)):
                            src = "self"
                    sent = jarvis_bridge.send_action(chosen, {}, source=src)
                    if not sent:
                        gesture.not_played(chosen)   # refused by the body: not in her "what I just did" memory
                    if own_pose:   # the body's true outcome (the refusal is in the ledger already) for the holds of this exchange
                        gesture.note_posture_act(chosen, bool(sent), str(getattr(sent, "reason", "") or ""))
                    else:   # the same for a clip she wrote: Eray's request for it (`gesture.body_request_line`) reads the outcome
                        gesture.note_clip_act(chosen, bool(sent), str(getattr(sent, "reason", "") or ""))
                else:
                    gesture.note_clip_act(str(action), False, why)
        except Exception:
            _swallowed()

    def _flush() -> None:
        queued = list(pending)
        pending.clear()
        for action, emotion, text in queued:
            _act_body(action, emotion, text)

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
        if spoken and clean:
            clean = speech_form(clean)
        if action or emotion:   # debug evidence: which tag rode on which stream sentence, and whether the turn gate had a sentence to ask
            try:
                from core.system_log import system_log
                system_log("debug", "etiket_akis", f"anim={action} ifade={emotion} cümle={'var' if clean else 'yok'}", echo_console=False)
            except Exception:  # noqa: BLE001
                _swallowed()
        if (action or emotion) and not gate["blocked"]:
            pending.append((action, emotion, clean))
        if clean:
            taken = True
            try:
                taken = on_sentence(clean) is not False   # the sentence's turn gate says no -> False (None = no gate)
            except Exception:
                _swallowed()
            if not taken:
                gate["blocked"] = True
                pending.clear()
                return
            gate["taken"] = True
        elif pending and not gate["taken"] and not gate["blocked"]:
            # A reply that is only tags ("sus" asked, she sits and says nothing): no sentence will ever ask the gate, so the
            # sink's own probe does (`on_sentence.gate_probe`: the turn is hers and not cut). No probe = the tags wait.
            probe = probe_fn
            if callable(probe):
                try:
                    ok = probe() is not False
                except Exception:
                    _swallowed()
                    ok = False
                gate["taken" if ok else "blocked"] = True
                if not ok:
                    pending.clear()
                    return
        if pending and gate["taken"] and not gate["blocked"]:
            _flush()

    def _prefetch(sentence) -> None:
        """The sentence is HELD at the lane gate (core/turn/lane.py): buy its clip now under the text `_speaker` would hand
        on, so a released sentence starts sounding sooner. Never speaks, acts no tag, asks no gate."""
        if muted["on"] or gate["blocked"]:
            return
        cut = _will_tag_at(sentence)
        text = str(sentence)[:cut] if cut >= 0 else str(sentence)
        try:
            from core.lucy_presence import parse_directives
            text = parse_directives(text)[0]
        except Exception:  # noqa: BLE001
            _swallowed()
            return
        if spoken and text:   # the clip is bought for the text `_speaker` will hand on
            text = speech_form(text)
        mod = sys.modules.get("voice.speaker")   # no voice loaded in this process = nothing to buy
        fn = getattr(mod, "prefetch_held", None)
        if text and str(text).strip() and callable(fn):
            fn(text)

    setattr(_speaker, "prefetch", _prefetch)   # noqa: B010 - a function attribute (mypy: typed signature)
    return _speaker
