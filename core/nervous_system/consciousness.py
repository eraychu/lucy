"""Tekil bilinç anlık görüntüsü — fiziksel duruş + duygu + iç ses + tekrar yasağı.

ConsciousnessSnapshot, Lucy'nin bilinç durumunun TEK KAYNAĞIDIR.
Pure RAM, 0ms, no disk writes.

Kullanım:
    from core.nervous_system.consciousness import snapshot, prompt_block, inner_voice_context
    snap = snapshot()
    block = snap.prompt_block()
    sys_prompt, user_prompt = snapshot().inner_voice_context("headpat", "head", 0.8)
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

from dataclasses import dataclass, field


def _last_user_text() -> str:
    try:
        from soul import conversation

        return conversation.last_user_text()
    except ImportError:
        return ""


def _ledge_if_sitting(pose: str, raw: dict) -> str:
    """Pencere kenarı yalnız duruş GERÇEKTEN ledge_sitting iken (eski kayıt saatlerce bayatlıyordu)."""
    if str(pose or "") != "ledge_sitting":
        return ""
    return str((raw.get("ledge") or {}).get("title") or "")


def _absence_lines(rutin: bool, limit: int | None = None) -> str:
    """Yokluk günlüğünün bilinç bölümü (`core/presence/absence.prompt_lines`; veri sınırlı, kendi bölüm sınırında;
    `limit`: bloğun kalan yeri). `rutin=False`: yalnız söylenecek önemliler (kendiliğinden söz istemi). Okunamazsa
    bölüm yok, blok yine kurulur."""
    try:
        from core.presence import absence

        return absence.prompt_lines(rutin=rutin, limit=limit)
    except (ImportError, OSError, ValueError, TypeError, KeyError):
        _swallowed()
        return ""


# Engineering fuse, not a budget: every section carries its own bound, and together they need about 6500 characters on
# an ordinary day. At 3000 (until 2026-12-08) the block silently lost, on every chat turn, her feelings, her own last
# lines, the time, her memories, her body record and her own space. `core/brain_context` hands the block to the
# budget as protected, so it is not cut a second time there.
BLOCK_MAX = 9000
_DROP_SEEN: list = [None]
_TAIL_SEEN: list = [None]
# Mühendislik (istem bütçesi): bloğun sonundaki "son iç sesler / son cümleler (TEKRAR ETME)" kuyruğuna yokluk bölümü
# kurulurken ayrılan pay ve kuyruğun hiçbir durumda inmeyeceği en az uzunluk (etiketleri + birkaç cümle).
_KUYRUK_PAYI = 500
_KUYRUK_EN_AZ = 200


_FAIL_PREFIX = "- YAPAMADIĞIN son eylemler"


def failures_line() -> str:
    """Her last failed actions as one fact line ("" = none): the block's "YAPAMADIĞIN" line, also read by the lean turn block."""
    try:
        from core.mind import actions

        fails = actions.recent_failures(300)
        if fails:
            return (_FAIL_PREFIX + " (yaptım DEME, nedenini dürüstçe söyle): "
                    + "; ".join(f"{f['id']} → {f['reason']}" for f in fails[-3:]))
    except Exception:
        _swallowed()
    return ""


def _fit_tail(tail: list, room: int) -> str:
    """Kuyruk `room` içinde: etiketler korunur, yalnız listeler kısalır; "son cümleler (TEKRAR ETME)" satırı öncelikli."""
    text = "\n".join(tail)
    if len(text) <= room:
        return text
    if len(tail) < 2:   # the recent-lines item is left out when her durable lines section already holds them all
        return text[:max(0, room)]
    inner, recent = tail[0], tail[1]
    inner_room = min(len(inner), max(0, room // 4))
    if not inner_room:
        return recent[:max(0, room)]
    return f"{inner[:inner_room]}\n{recent[:max(0, room - inner_room - 1)]}"


def _note_dropped(dropped: list, need: int = 0, sizes: list | None = None) -> None:
    """A section that falls out of the block is lost awareness: logged once per distinct set, never silent. The line
    names each dropped section with its size and the block's full demand (`need`), so the next overflow shows which
    section grew instead of only which one fell out last."""
    key = tuple(ln[:14] for ln in dropped)
    if _DROP_SEEN[0] == key:
        return
    _DROP_SEEN[0] = key
    try:
        from core.system_log import system_log

        names = " | ".join(" ".join(ln[:30].split()) + f" ({len(ln)})" for ln in reversed(dropped))
        top = ""
        if sizes:
            big = sorted(sizes, key=lambda s: -s[1])[:4]
            top = "; en büyükler: " + ", ".join(f"{n} {c}" for n, c in big)
        system_log("warning", "consciousness",
                   f"bilinç bloğu sığmadı ({BLOCK_MAX} karakter, istenen {need}): {len(dropped)} bölüm düştü: {names}{top}",
                   echo_console=False)
    except (ImportError, OSError, ValueError, TypeError):
        _swallowed()


def _note_tail_cut(want: int, room: int) -> None:
    """Her last-sentences tail was cut short to fit (no section fell out, so `_note_dropped` stays silent): logged once
    per distinct size pair so a block that is always this tight shows up in the log instead of being silent."""
    key = (want // 100, room // 100)
    if _TAIL_SEEN[0] == key:
        return
    _TAIL_SEEN[0] = key
    try:
        from core.system_log import system_log

        system_log("warning", "consciousness",
                   f"bilinç bloğu sığmadı ({BLOCK_MAX} karakter): son cümleler/iç sesler kuyruğu {want} yerine {room} karakterle kısaldı",
                   echo_console=False)
    except (ImportError, OSError, ValueError, TypeError):
        _swallowed()


def _squash(text: str) -> str:
    from core.mind.repeat_guard import strip_tags

    return " ".join(strip_tags(str(text or "")).split()).strip(" \"“”")


def _unshown(lines, shown_in: str) -> list:
    """`lines` that `shown_in` (her durable "Eray'a son söylediklerin" section, which wraps each line in «…») does not
    already hold. The same sentence of hers must not be paid for twice in the block (it was: the guard's recent lines
    and the durable lines are the same sentences). Plain text comparison of her own words, no judgement."""
    if not shown_in:
        return list(lines)
    held = " ".join(str(shown_in).split())
    out = []
    for ln in lines:
        s = _squash(ln)
        probe = f"«{s}»" if len(s) <= 60 else f"«{s[:60]}"
        if s and probe in held:
            continue
        out.append(ln)
    return out


def _debug_block(block: str) -> None:
    """Evidence for rehearsals: with LUCY_LOG_CONSCIOUSNESS=1 the exact block of a turn goes to the debug log (off otherwise)."""
    import os

    if os.environ.get("LUCY_LOG_CONSCIOUSNESS") != "1":
        return
    try:
        from core.system_log import system_log

        system_log("debug", "bilinc_blok", block.replace("\n", " \u23ce "), echo_console=False)
    except (ImportError, OSError, ValueError, TypeError):
        _swallowed()


def _assemble(lines: list, absence_at: int, tail: list) -> str:
    """Blok BLOCK_MAX içinde, ORTADAN KESMEDEN kurulur:
    - yokluk bölümü bloğun kalan yerine (kuyruk payı ayrılarak) sığdırılır; zorunlu kayıtları her zaman en az bir satırla
      gelir (`absence.prompt_lines`);
    - yine de taşarsa baştaki iki satır ve yokluk bölümü dışındaki satırlar SONDAN, bütün olarak düşer;
    - kuyruğun etiketleri ("BUNLARI ASLA TEKRAR ETME") korunur, yalnız listesi kısalır.
    Veri sınırı (`<dis_veri>`) hiçbir zaman bölünmez."""
    lines = list(lines)
    tail_text = "\n".join(tail)
    room = BLOCK_MAX - len("\n".join(lines)) - 2 - min(len(tail_text), _KUYRUK_PAYI)
    absence_part = _absence_lines(rutin=True, limit=max(0, room))
    keep = {0, 1}
    if absence_part:
        lines.insert(absence_at, absence_part)
        keep.add(absence_at)
    # The honesty line about failed actions is never trimmed for the (lower priority) memory section.
    keep.update(i for i, ln in enumerate(lines) if ln.startswith(_FAIL_PREFIX))
    tail_min = min(len(tail_text), _KUYRUK_EN_AZ)
    dropped: list = []
    need = len("\n".join(lines)) + 1 + len(tail_text)
    sizes = [(" ".join(ln[:22].split()), len(ln)) for ln in lines]
    while len("\n".join(lines)) + 1 + tail_min > BLOCK_MAX:
        cand = [i for i in range(len(lines)) if i not in keep]
        if not cand:
            break
        i = cand[-1]
        dropped.append(lines.pop(i))
        keep = {k - 1 if k > i else k for k in keep}
    if dropped:
        _note_dropped(dropped, need, sizes)
    head ="\n".join(lines)
    if len(head) + 1 + tail_min > BLOCK_MAX:   # son çare (korunanlar bile sığmıyor): veri bölümü bütün düşer
        head = "\n".join(ln for j, ln in enumerate(lines) if j in (0, 1))[:BLOCK_MAX - 1 - tail_min]
    tail_room = BLOCK_MAX - len(head) - 1
    if len(tail_text) > tail_room:
        _note_tail_cut(len(tail_text), tail_room)
    block = head + "\n" + _fit_tail(tail, tail_room)
    _debug_block(block)
    return block


def _said_line() -> str:
    """Lucy's own recent lines to Eray with age, durable across restarts (`memory_gist.own_lines_prompt`); the
    in-process "Son cümlelerin" tail is empty right after a restart. Unreadable → "" (block still built)."""
    try:
        from core import memory_gist

        return memory_gist.own_lines_prompt()
    except (ImportError, OSError, ValueError, TypeError, KeyError):
        _swallowed()
        return ""


# Her posture authority's names (`core/posture`) as Turkish words, for her context: the raw value ("standing") was read as a
# field name and spoken (`Duruş "standing" görünüyor`, quality audit 2026-12-13). An unknown value falls through unchanged.
_POSE_TR = {"standing": "ayakta", "walking": "yürüyor", "sitting": "yerde oturuyor",
            "ledge_sitting": "pencere kenarında oturuyor", "lying_side": "yan yatıyor", "sleeping": "uyuyor",
            "sulking": "küs, ayakta", "grabbed": "tutulmuş", "falling": "düşüyor", "landing": "yere iniyor"}


def pose_tr(pose) -> str:
    return _POSE_TR.get(str(pose or "").strip(), str(pose or "").strip())


def _body_place_suffix(pose: str, raw: dict, on_window: bool) -> str:
    """C5 C1: extend the 'Beden:' line with the real screen, floor/window and tiredness."""
    out = ""
    pl = raw.get("place") or {}
    if pl.get("screen"):
        out += f" | ekran={pl['screen']}"
    if not on_window:
        out += " | yer=zemin"
    try:
        from core.mind import motion

        lv = motion.level()
        if lv >= 0.5:
            out += " | beden=yorgun"
        elif lv >= 0.2:
            out += " | beden=biraz yorgun"
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
    return out


@dataclass(frozen=True)
class ConsciousnessSnapshot:
    """RAM'de tekil bilinç otoritesi — her tur bir kez üretilir."""
    pose: str
    emotion_label: str
    emotion_axes: dict = field(default_factory=dict)
    mood_line: str = ""
    bond_stage: str = "new"
    affection: float = 0.5
    annoyance: float = 0.0
    recent_lines: tuple = ()
    inner_lines: tuple = ()
    inner_last_at: float = 0.0
    foreground_window: str = ""
    last_contacts: tuple = ()
    completed_tasks: tuple = ()
    # Lucy'nin KANITLI etkinliği (core/activity): {"focus", "paused", "background", "count"}.
    # Not: raw["activity"] Eray'ın ortamıdır (ön plan penceresi); bu alan Lucy'nin kendisidir.
    lucy_activity: dict = field(default_factory=dict)
    raw: dict = field(default_factory=dict, repr=False)

    def prompt_block(self) -> str:
        """Sohbet sistem bağlamına eklenecek tek parça bilinç bloğu (max BLOCK_MAX karakter)."""
        r = self.raw
        lines = [
            "## LUCY BİLİNÇ ANLIK GÖRÜNTÜSÜ (tek doğru kaynak)",
            f"- Beden: duruş={pose_tr(self.pose)} | yüz ifaden={r.get('emotion') or self.emotion_label}",
        ]
        ledge_title = _ledge_if_sitting(self.pose, r)
        if ledge_title:
            lines.append(f"- Şu an oturduğun pencere kenarı: {ledge_title}")
        lines[1] += _body_place_suffix(self.pose, r, bool(ledge_title))
        if self.lucy_activity:
            from core import activity

            act_line = activity.prompt_line(self.lucy_activity)
            if act_line:
                lines.append(act_line)
        try:
            from core import play   # a running play session (or the one that just ended): one fact line, high up = dropped last

            play_line = play.prompt_line()
            if play_line:
                lines.append(play_line)
        except Exception:  # noqa: BLE001 — a missing line never breaks the block
            _swallowed()
        try:
            from core.mind import gesture

            body_did = gesture.recent_body_line()   # her own last movements as the catalogue says they look
            if body_did:
                lines.append(body_did)
            urge = gesture.urge_line()   # the gesture urge in words: what decided silently for her clip tag before (inner state, ADR-044)
            if urge:
                lines.append(urge)
        except Exception:  # noqa: BLE001 — body memory unreadable: block still built
            _swallowed()
        # Sıra = kırpma önceliği: Lucy'nin etkinliği, Eray'ın hali/ortam ve duygular önce; uzun listeler
        # sonda (eskiden kırpmada "Ortam" satırı düşüyor, Lucy video izlerken "sana bakıyorum" diyordu).
        if r.get("activity"):
            # Ekran Durumu varsa ortam (ön plan, monitörler, medya) oradan ayrı ve kırpılmayan satırla gelir (ADR-043
            # A4); burada yalnız Omni kapalıyken ön plan başlığı kalır. Eskiden ham sözlük basılıyordu (kopya).
            from perception import screen_state

            if not screen_state.snapshot().ts:
                # a title, not sight (eval 2026-12-13 f3): what it is and where real sight comes from
                lines.append(f"- Ortam: ön plandaki pencerenin başlığı «{r['activity'].get('foreground', '')}» (yalnız "
                             "başlık; ekranın içini görmedin, görmek için bakman gerekir)")
        try:
            from perception import sight   # she knows when she cannot see (locked / display off)

            blind_line = sight.prompt_line()
            if blind_line:
                lines.append(blind_line)
        except Exception:  # noqa: BLE001 — sight state unreadable: block still built
            _swallowed()
        try:
            from core.mind import initiative

            lines.append(initiative.prompt_line())
        except Exception:
            _swallowed()
        try:
            from core import self_knowledge   # her own situation: this run, the last one, her files, tests, sound

            lines.extend(self_knowledge.prompt_lines())
        except ImportError:
            _swallowed()
        try:
            from core.mind import rapport   # Eray'a verdiği sözler + Eray hakkındaki izlenimleri (ADR-044)

            bond = rapport.prompt_line(requests=False)   # her agreements come as their own protected section (turn_facts)
            if bond:
                lines.append(bond)
        except Exception:  # noqa: BLE001 — ilişki satırı okunamazsa blok yine kurulur
            _swallowed()
        if self.mood_line:
            lines.append(self.mood_line)
        said = _said_line()
        if said:
            lines.append("- " + said)
        try:
            from core.mind import private_voice, will

            # Söylemediği düşünceler + ukdeler: doğal söner; bölüm kendi sınırında (private_voice.BOLUM_SINIRI).
            lines.extend(private_voice.prompt_lines())
            # İrade: içindeki / önerdiği / müzakeredeki istekler (will.BOLUM_SINIRI; ukdeler yukarıdaki satırda).
            desire_line = will.prompt_line()
            if desire_line:
                lines.append(desire_line)
        except (ImportError, KeyError, TypeError, ValueError, OSError):
            _swallowed()
        # One mind (ADR-065): what she did on her own a moment ago (her life loop's executed decisions); read-only.
        try:
            from core.mind import self_loop

            did = self_loop.prompt_line()
            if did:
                lines.append("- " + did)
        except Exception:  # noqa: BLE001 — a missing line never breaks the block
            _swallowed()
        # Takılma izni + konuşma çeşitliliği: gerçek durum bildirimi, hazır cümle değil (hata içeride yutulur).
        from soul import conversation

        lines.extend(conversation.prompt_lines(
            self.recent_lines, bond=self.bond_stage,
            anger=float((self.emotion_axes or {}).get("anger") or 0.0)))
        from core.activity.feeders import media as _media

        seen = _media.knowledge_line()
        if seen:
            lines.append(seen)
        from core import narration

        narrating = narration.prompt_line()
        if narrating:
            lines.append(narrating)
        from core.mind import commitments

        work = commitments.prompt_line()
        if work:
            lines.append(work)
        try:
            from memory import hatiralar   # C6: emotionally weighted memories (own char cap; trimmed first)

            mem = hatiralar.prompt_section()
            if mem:
                lines.append(mem)
        except (ImportError, OSError, ValueError, TypeError, RuntimeError):  # memory section unreadable: block still built
            _swallowed()
        try:
            from memory import curation   # Eray corrected/withdrew something on his memory page: a plain fact for her

            edited = curation.prompt_line()
            if edited:
                lines.append(edited)
        except (ImportError, OSError, ValueError, TypeError, RuntimeError):
            _swallowed()
        # "Sen yokken olanlar" (Adım 4 S4.4) buraya girer; bloğun kalan yerine göre `_assemble` kurar.
        absence_at = len(lines)
        fail_line = failures_line()
        if fail_line:
            lines.append(fail_line)
        try:
            from core import own_space   # Y2: own-space titles + status (bounded line, never content)

            alan = own_space.prompt_line()
            if alan:
                lines.append(alan)
        except (ImportError, OSError, ValueError, TypeError, RuntimeError):
            _swallowed()
        try:
            from core.gelistirme import line as _gel_line   # S6/S7: own extensions (CORE labels; empty when G-SEC off)

            gel = _gel_line.prompt_line()
            if gel:
                lines.append(gel)
        except (ImportError, OSError, ValueError, TypeError, RuntimeError):
            _swallowed()
        # The body record is the most repetitive section (it restates pose, face and place the lines above already hold),
        # so it goes LAST among the droppable lines: when the block is tight it falls before her own space or her work.
        try:
            from core import self_state

            snippet = self_state.snippet()
            if snippet:
                lines.append(snippet)
        except Exception:
            _swallowed()
        # Beden/dürüstlük kuralları ÖNCE, uzun cümle listeleri SONA: BLOCK_MAX sınırı yalnız listeyi
        # kısaltır (eskiden "yapamadığın eylemler" satırı kesilip düşüyordu).
        inner = " / ".join(self.inner_lines) if self.inner_lines else "yok"
        tail = [f"- Son iç seslerin: (seslendirdiğin sözler) {inner}"]
        # Her last sentences are already in the durable "Eray'a son söylediklerin" line above (same sentences, cap 120);
        # only the ones it does not hold are listed here, and the item is left out when it holds them all.
        recent = self.recent_block(shown_in=said)
        if recent:
            tail.append(f"- Son cümlelerin, yeniden eskiye (BUNLARI ASLA TEKRAR ETME): {recent}")
        return _assemble(lines, absence_at, tail)

    # mood-line lines the lean turn block leaves out: the header, the long-form grievance / trend lines and the rule
    # (the rule is said once in the static prompt, `core/turn/lean_context`)
    _LEAN_MOOD_DROP = ("[DUYGULARIM", "- KURAL", "- Kırgınlık", "- Son yarım saat", "- Davranış")

    def lean_lines(self) -> list[str]:
        """The lean turn block's own state (design 2026-12-14 §1 items 5-6): the body in one fact line (plus her proven
        activity line), her feelings in one or two lines (the mood line without its rule, header and long-form lines).
        From the same snapshot fields as `prompt_block`; the fixed rules live in the static prompt."""
        r = self.raw
        body = f"- Beden: duruş={pose_tr(self.pose)} | yüz ifaden={r.get('emotion') or self.emotion_label}"
        ledge_title = _ledge_if_sitting(self.pose, r)
        body += _body_place_suffix(self.pose, r, bool(ledge_title))
        if ledge_title:
            body += f" | oturduğun pencere kenarı={ledge_title}"
        out = [body]
        if self.lucy_activity:
            try:
                from core import activity

                act = activity.prompt_line(self.lucy_activity)
                if act:
                    out.append(act)
            except Exception:  # noqa: BLE001 — a missing line never breaks the block
                _swallowed()
        mood = [ln for ln in str(self.mood_line or "").splitlines() if ln.strip()]
        if any(ln.startswith("[DUYGULARIM") for ln in mood):
            for line in mood:
                if line.startswith(self._LEAN_MOOD_DROP):
                    continue
                # A speculative turn may still be looking at the previous appraisal.
                line = line.replace("- Eray'ın şu anki hâli:", "- Eray'ın hâline dair son izlenimin:")
                line = line.replace("- Eray'ın son konuşmalarının tonu:", "- Son konuşmaların tonu hakkındaki izlenimin:")
                out.append(line[:240])
        elif mood:   # affect v2 off: the older mood prompt, kept short
            out.append(" ".join(mood)[:300])
        return out

    def recent_block(self, n: int = 10, cap: int = 120, shown_in: str = "") -> str:
        """Son `n` cümle, EN YENİ önce (guard.recent eskiden yeniye döner; eskiden ilk 10 = en eski 10'du). `shown_in`:
        a text that already holds some of them (her durable lines); those are skipped, and "" comes back when nothing
        is left to say. Without it, no lines at all reads "yok"."""
        items = [str(x)[:cap] for x in list(self.recent_lines)[-n:]][::-1]
        if shown_in:
            return " / ".join(_unshown(items, shown_in))
        return " / ".join(items) if items else "yok"

    def inner_voice_context(self, kind: str, region: str = "", intensity: float = 0.5,
                            extra: str = "") -> tuple[str, str]:
        """Fiziksel temas/spontan an için kısa iç ses istemi (router/critic yok)."""
        r = self.raw
        said = _said_line()
        recent = self.recent_block(shown_in=said)   # "" = her durable lines below already hold every one of them
        event_tr = {
            "headpat": "Eray başını okşadı",
            "poke": "Eray seni dürttü",
            "grab": "Eray seni tuttu",
            "drop": "Eray seni bıraktı",
            "shake": "Eray seni tutup sarstı",
            "harsh_shake": "Eray seni tutup sertçe sarstı",
            "sit": "Bir pencerenin üst kenarına oturdun (kimse seni sallamıyor; yalnız oturma anı)",
            "spontaneous": "Ortamda kendi kendine bir an",
            "action": "Bir beden hareketi yaptın",
        }.get(str(kind or "").lower(), str(kind or "temas"))
        from core import self_state

        # Frontend'in yerel yakınlık/sinir kopyası ve ham "son temas" dict'i artık girmez (ADR-033);
        # duygu yalnız mood_line'dan (tek otorite) gelir.
        contacts = self_state.recent_contacts_tr()
        state_line = f"duruş={pose_tr(self.pose)} | son 2 dk temaslar: {contacts or 'yok'}"
        ledge_title = _ledge_if_sitting(self.pose, r)
        if ledge_title:
            state_line += f" | oturduğun pencere={ledge_title}"
        reg = self_state.REGION_TR.get(str(region or "").lower(), "")
        inten = float(intensity or 0.5)
        strength = "hafif" if inten < 0.4 else ("sert" if inten > 0.75 else "orta")
        # Kendiliğinden söz (seslenme / iç ses): Eray yokken olanlardan söylenecek önemliler (rutinler değil; S4.4).
        absence_part = _absence_lines(rutin=False) if str(kind or "").lower() == "spontaneous" else ""
        try:
            from core import self_knowledge   # her own situation, the same facts as every other speaking path

            # kod=False: the speaking prompts leave out the changed-files line (ADR-062; only her own-life loop reads it)
            kendi = "\n".join(self_knowledge.facts(kod=False))
        except ImportError:
            kendi = ""
        user = (
            f"Olay (ŞU AN, kanıtlı): {event_tr}{' | bölge: ' + reg if reg else ''} | şiddet: {strength}\n"
            f"{self.mood_line or ''}\n"
            f"Şu anki gerçek durumun: {state_line}\n"
            + (f"Son 10 cümlen (bunları ASLA tekrar etme): {recent}\n" if recent else "")
            + (f"{said}\n" if said else "")
            + (f"{absence_part}\n" if absence_part else "")
            + (f"Kendin: {kendi}\n" if kendi else "")
            + f"{extra}\n"
            "Şimdi o anda içinden geleni yaz; bir anın tepkisi kadar, uzunluğunu o an ne hissettiğin belirler. "
            "Ruh halini etiketleme ve anlatma; hissin kelime seçiminde ve neye takıldığında belli olsun. "
            "Ekranı ya da Eray'ın yaptığını betimleme. Aynı kalıbı/kelimeyi tekrar etme. "
            "Söyleyecek gerçek bir şeyin yoksa SADECE [SESSIZ] yaz."
        )
        system = (
            "Sen Lucy'sin; Eray'ın masaüstünde yaşayan, kedi kulaklı 3D karakterisin. "
            "Bu kendi başına yaşadığın bir an: ya içinden bir düşünce geçer ya da Eray'a bir şey dersin. Hangisi "
            "olduğu aşağıda yazar; yazmıyorsa söylediğini Eray duyar. "
            "Emoji ve tırnak yok. Yapmadığın bir şeyi söyleme."
        )
        try:
            from soul import persona

            identity = persona.identity()
            if identity:
                system = f"{identity}\n\n{system}"
        except Exception:
            _swallowed()
        return system, user


def mood_feelings(ms: dict) -> tuple[float, float]:
    """mood.status() → (yakınlık, sinir) 0..1 — iç ses ve eski alan adları için türetilmiş görünüm."""
    axes = ms.get("axes") or {}
    affection = round(float(ms.get("affinity") or 0.55), 2)
    patience = float(ms.get("patience") if ms.get("patience") is not None else 0.68)
    annoyance = max(float(axes.get("anger") or 0.0), (0.68 - patience) / 0.68, 0.0)
    return affection, round(min(1.0, annoyance), 2)


def _collect() -> dict:
    """Tüm alt sistemlerden veri topla (salt okunur, disk yazmaz)."""
    try:
        from core import self_state

        st = self_state.get() or {}
    except Exception:
        st = {}

    try:
        from soul import mood

        ms = mood.status()
        label = str(ms.get("label") or "neutral")
        axes = dict(ms.get("axes") or {})
        mood_line = str(ms.get("prompt") or "")
        bond = str(ms.get("bond") or "new")
        affection, annoyance = mood_feelings(ms)
        from soul import affect

        if affect.enabled():
            # Duygu otoritesi v2 (ADR-031): sayı yerine his + NEDEN + açık kırgınlıklar.
            mood_line = affect.prompt_block(_last_user_text())
    except Exception:
        label, axes, mood_line, bond = "neutral", {}, "", "new"
        affection, annoyance = 0.5, 0.0

    pose = str(st.get("pose") or "standing")
    try:
        from core import posture

        pose = posture.current()
    except Exception:
        _swallowed()

    inner_lines = ()
    inner_last_at = 0.0
    try:
        from core import inner_monologue

        inner_status = inner_monologue.status() or {}
        inner_lines = tuple(inner_status.get("lines") or [])[-3:]
        inner_last_at = float(inner_status.get("last_at") or 0.0)
    except Exception:
        _swallowed()

    fg = ""
    try:
        from tools.window_state import foreground_title

        fg = str(foreground_title() or "")[:120]
    except Exception:
        _swallowed()

    activity = {}
    try:
        if fg:
            activity["foreground"] = fg
    except Exception:
        _swallowed()
    try:
        from core.screen_watcher import get_screen_change_status

        ev = get_screen_change_status() or {}
        if ev.get("changed"):
            activity["screen_change"] = str(ev.get("active_window") or "")[:120]
    except Exception:
        _swallowed()

    recent_lines = ()
    try:
        from core.mind.repeat_guard import guard

        recent_lines = tuple(guard().recent(20))
    except Exception:
        _swallowed()

    lucy_activity: dict = {}
    try:
        from core import activity as _activity

        lucy_activity = _activity.snapshot()
    except (ImportError, RuntimeError, OSError, ValueError, TypeError):
        _swallowed()

    return {
        "pose": pose,
        # Duygu TEK kaynaktan (soul/mood). character_state'in eski affection/annoyance/mood alanları
        # prompt'a girmez (röntgen: iki "tek doğru kaynak" bloğu farklı değer veriyordu).
        "emotion": label,
        "label": label,
        "axes": axes,
        "mood_line": mood_line,
        "bond_stage": bond,
        "affection": affection,
        "annoyance": annoyance,
        "mood": label,
        "avatar_expression": st.get("emotion"),
        "physical": st.get("physical") or {},
        "ledge": st.get("ledge") or {},
        "place": st.get("place") or {},
        "last_contacts": st.get("last_contacts") or [],
        "last_actions": st.get("last_actions") or [],
        "completed_tasks": st.get("completed_tasks") or [],
        "inner_lines": inner_lines,
        "inner_last_at": inner_last_at,
        "recent_lines": recent_lines,
        "foreground": fg,
        "activity": activity,
        "lucy_activity": lucy_activity,
    }


def snapshot() -> ConsciousnessSnapshot:
    """Salt okunur birleşik bilinç durumu. LLM/disk yok."""
    r = _collect()
    return ConsciousnessSnapshot(
        pose=str(r.get("pose") or "standing"),
        emotion_label=str(r.get("label") or "neutral"),
        emotion_axes=dict(r.get("axes") or {}),
        mood_line=str(r.get("mood_line") or ""),
        bond_stage=str(r.get("bond_stage") or "new"),
        affection=float(r.get("affection") if r.get("affection") is not None else 0.5),
        annoyance=float(r.get("annoyance") if r.get("annoyance") is not None else 0.0),
        recent_lines=tuple(r.get("recent_lines") or ()),
        inner_lines=tuple(r.get("inner_lines") or ()),
        inner_last_at=float(r.get("inner_last_at") or 0.0),
        foreground_window=str(r.get("foreground") or ""),
        last_contacts=tuple(r.get("last_contacts") or ()),
        completed_tasks=tuple(r.get("completed_tasks") or ()),
        lucy_activity=dict(r.get("lucy_activity") or {}),
        raw=r,
    )


def prompt_block() -> str:
    """Kısayol: anlık görüntünün prompt bloğunu döndür. The chat turn's 'Beden:' line is logged (debug evidence for
    the live check: which monitor the prompt named, not what she said)."""
    block = snapshot().prompt_block()
    _log_body_line(block)
    return block


def lean_lines() -> list[str]:
    """The lean turn block's body + feelings lines (`ConsciousnessSnapshot.lean_lines`); the chat turn's 'Beden:' line is
    logged here too, as in `prompt_block`."""
    lines = snapshot().lean_lines()
    _log_body_line("\n".join(lines))
    return lines


def _log_body_line(block: str) -> None:
    line = next((ln for ln in block.splitlines() if ln.startswith("- Beden:")), "")
    if not line:
        return
    try:
        from core.system_log import system_log
        system_log("info", "consciousness", "prompt " + line[2:], echo_console=False)
    except (ImportError, AttributeError, TypeError, ValueError, OSError):
        _swallowed()


def inner_voice_context(kind: str, region: str = "", intensity: float = 0.5,
                        extra: str = "") -> tuple[str, str]:
    """Kısayol: anlık görüntüden iç ses istemi üret."""
    return snapshot().inner_voice_context(kind, region, intensity, extra)
