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


BLOCK_MAX = 3000  # prompt bloğu üst sınırı (karakter) = prompt.section_cap_chars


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
            f"- Beden: duruş={self.pose} | yüz ifaden={r.get('emotion') or self.emotion_label}",
        ]
        ledge_title = _ledge_if_sitting(self.pose, r)
        if ledge_title:
            lines.append(f"- Şu an oturduğun pencere kenarı: {ledge_title}")
        if self.lucy_activity:
            from core import activity

            act_line = activity.prompt_line(self.lucy_activity)
            if act_line:
                lines.append(act_line)
        # Sıra = kırpma önceliği: Lucy'nin etkinliği, Eray'ın hali/ortam ve duygular önce; uzun listeler
        # sonda (eskiden kırpmada "Ortam" satırı düşüyor, Lucy video izlerken "sana bakıyorum" diyordu).
        if r.get("activity"):
            # Ekran Durumu varsa ortam (ön plan, monitörler, medya) oradan ayrı ve kırpılmayan satırla gelir (ADR-043
            # A4); burada yalnız Omni kapalıyken ön plan başlığı kalır. Eskiden ham sözlük basılıyordu (kopya).
            from perception import screen_state

            if not screen_state.snapshot().ts:
                lines.append(f"- Ortam: ön planda «{r['activity'].get('foreground', '')}»")
        try:
            from core.mind import initiative

            lines.append(initiative.prompt_line())
        except Exception:
            _swallowed()
        try:
            from core.mind import rapport   # Eray'a verdiği sözler + Eray hakkındaki izlenimleri (ADR-044)

            bond = rapport.prompt_line()
            if bond:
                lines.append(bond)
        except Exception:  # noqa: BLE001 — ilişki satırı okunamazsa blok yine kurulur
            _swallowed()
        if self.mood_line:
            lines.append(self.mood_line)
        try:
            from core.mind import initiative, private_voice, will

            if initiative.canlilik_acik():
                # Söylemediği düşünceler + ukdeler: doğal söner; bölüm kendi sınırında (private_voice.BOLUM_SINIRI).
                lines.extend(private_voice.prompt_lines())
                # İrade: içindeki / önerdiği / müzakeredeki istekler (will.BOLUM_SINIRI; ukdeler yukarıdaki satırda).
                desire_line = will.prompt_line()
                if desire_line:
                    lines.append(desire_line)
        except (ImportError, KeyError, TypeError, ValueError, OSError):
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
            from core.mind import actions

            fails = actions.recent_failures(300)
            if fails:
                lines.append("- YAPAMADIĞIN son eylemler (yaptım DEME, nedenini dürüstçe söyle): "
                             + "; ".join(f"{f['id']} → {f['reason']}" for f in fails[-3:]))
        except Exception:
            _swallowed()
        try:
            from core import self_state

            snippet = self_state.snippet()
            if snippet:
                lines.append(snippet)
        except Exception:
            _swallowed()
        # Beden/dürüstlük kuralları ÖNCE, uzun cümle listeleri SONA: BLOCK_MAX sınırı yalnız listeyi
        # kısaltır (eskiden "yapamadığın eylemler" satırı kesilip düşüyordu).
        head = "\n".join(lines)
        inner = " / ".join(self.inner_lines) if self.inner_lines else "yok"
        tail = [f"- Son iç seslerin: {inner}",
                f"- Son cümlelerin, yeniden eskiye (BUNLARI ASLA TEKRAR ETME): {self.recent_block()}"]
        return (head + "\n" + "\n".join(tail))[:BLOCK_MAX]

    def recent_block(self, n: int = 10, cap: int = 120) -> str:
        """Son `n` cümle, EN YENİ önce (guard.recent eskiden yeniye döner; eskiden ilk 10 = en eski 10'du)."""
        items = [str(x)[:cap] for x in list(self.recent_lines)[-n:]][::-1]
        return " / ".join(items) if items else "yok"

    def inner_voice_context(self, kind: str, region: str = "", intensity: float = 0.5,
                            extra: str = "") -> tuple[str, str]:
        """Fiziksel temas/spontan an için kısa iç ses istemi (router/critic yok)."""
        r = self.raw
        recent = self.recent_block()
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
        state_line = f"duruş={self.pose} | son 2 dk temaslar: {contacts or 'yok'}"
        ledge_title = _ledge_if_sitting(self.pose, r)
        if ledge_title:
            state_line += f" | oturduğun pencere={ledge_title}"
        reg = self_state.REGION_TR.get(str(region or "").lower(), "")
        inten = float(intensity or 0.5)
        strength = "hafif" if inten < 0.4 else ("sert" if inten > 0.75 else "orta")
        user = (
            f"Olay (ŞU AN, kanıtlı): {event_tr}{' | bölge: ' + reg if reg else ''} | şiddet: {strength}\n"
            f"{self.mood_line or ''}\n"
            f"Şu anki gerçek durumun: {state_line}\n"
            f"Son 10 cümlen (bunları ASLA tekrar etme): {recent}\n"
            f"{extra}\n"
            "Şimdi kendi içinden geçeni yaz. Dışarıdan biriyle uzun sohbet etme; bir anın tepkisi kadar, "
            "uzunluğunu o an ne hissettiğin belirler. Ruh halini etiketleme; tonunla ve kelime seçiminle belli et. "
            "Aynı kalıbı/kelimeyi tekrar etme. Söyleyecek gerçek bir şeyin yoksa SADECE [SESSIZ] yaz."
        )
        system = (
            "Sen Lucy'sin; Eray'ın masaüstünde yaşayan, kedi kulaklı 3D karakterisin. "
            "Şu an dışarıdan biriyle değil, kendi içinden konuşuyorsun. "
            "Samimi, doğal, kısa Türkçe; emoji ve tırnak yok. "
            "Kırgınken kısa/serin, utanınca nazlı, keyifliyken muzip ol. "
            "Yapmadığın bir şeyi söyleme; sadece o anki hissini/düşünceni dışa vur."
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
    """Kısayol: anlık görüntünün prompt bloğunu döndür."""
    return snapshot().prompt_block()


def inner_voice_context(kind: str, region: str = "", intensity: float = 0.5,
                        extra: str = "") -> tuple[str, str]:
    """Kısayol: anlık görüntüden iç ses istemi üret."""
    return snapshot().inner_voice_context(kind, region, intensity, extra)