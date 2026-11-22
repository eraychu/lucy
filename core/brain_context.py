"""Beyin tur istemi: statik parçalar + dinamik bağlam (`ContextMixin._build_context`), gerçek yerel zaman
(`_now_context`) ve animasyon/ifade direktifi (`DIRECTIVE_INSTRUCTION`).

`core/brain.py`'den BİREBİR taşındı (Task 0, 2026-11-20; C grubu korkuluğu, ast.dump eşitliği doğrulandı).
`self` alanları `Jarvis`'indir: available_tools, mcp_tool_names, tool_definitions, scheduler, tasks.
"""
import datetime as _datetime

from core.jarvis_log import swallowed as _swallowed
from core.self_awareness import format_self_awareness_context, get_runtime_summary
from core.brain_policy import MANAGE_MODE_ADDON
from core.brain_prompt import _fit_budget
from core.brain_prompts import BASE_SYSTEM_PROMPT, TOOL_SYSTEM_ADDON
from core.brain_util import _fmt_when
from memory.sessions import format_session_context
from memory.skills import format_skills_context
from soul import persona as _persona


_TR_DAYS = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")
_TR_MONTHS = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos",
              "Eylül", "Ekim", "Kasım", "Aralık")


def _dis_veri_izi(kaynak: str, metin, kapsam: bool = False) -> bool:
    """Adım 4 Görev 8: beyin istemine giren dış veri turun iz kaydına girer. Pencere/ekran BAŞLIKLARI (her turda var)
    `kapsam=False`: türemeyi görür ama turu tek başına kirletmez (ct1-integration (a); kapsam denetimini her tura yaymak
    özgürlük maliyeti). Üçüncü kişinin konuşması/metni (izlenen videonun sesi) gerçek içeriktir: `kapsam=True`
    (düzeltme turu 1, karar 2). Yalnız `kirmizi_cizgi.v1` açıkken (eski yol aynı). Dönüş: yeni yol açık mı."""
    try:
        from core import config

        if not config.get("kirmizi_cizgi.v1"):
            return False
        if not metin:
            return True
        from core.turn import provenance

        if provenance.box() is not None:   # turun kutusu (kutu yoksa açılmaz)
            provenance.note_content(kaynak, str(metin), kapsam=kapsam)
        return True
    except (ImportError, KeyError, ValueError):
        _swallowed()
        return False


def _now_context():
    """Modelin saati/tarihi uydurmaması için her turda verilen gerçek yerel zaman."""
    n = _datetime.datetime.now()
    return (
        f"[ŞU AN]: {n.day} {_TR_MONTHS[n.month - 1]} {n.year} {_TR_DAYS[n.weekday()]}, {n:%H:%M} (yerel saat). "
        "Hatırlatma ve zamanlamalarda bunu esas al; saat veya tarih uydurma."
    )


# CT1 B2 (canlı test 1): Eray'ın geliştirme penceresi sürekli açık; ekran satırı her turda "yeni" gibi okunup
# cevaplara giriyordu. İlke ekran satırıyla birlikte (kırpılmadan) verilir.
SCREEN_BACKGROUND_NOTE = (
    "Ekran arka plandır: Eray sormadıkça ya da ekranda yeni bir şey olmadıkça ekrandaki pencereleri lafa sokma; "
    "uzun süredir önde olan bir pencere yeni bir şey değildir."
)


# ---- Otonom animasyon/duygu direktifleri + gerçek durum enjeksiyonu ----
DIRECTIVE_INSTRUCTION = (
    "[ANİMASYON & İFADE ETİKETLERİ]: Gerçekten bir şey hissettiğin anda cümlenin BAŞINA tek bir etiket "
    "grubu ekleyebilirsin: [anim: <jest>, ifade: <duygu>]. Çoğu cümlede etiket KULLANMA; ifade etiketi "
    "tek başına da yeterlidir. Jestler (hafif, üst vücut): utan, başını_salla, el_salla, bakışını_kaçır, "
    "iç_çek, sinirlen, selam, kutla. Abartılı hareketler (eğil/yere kapan, takla, dans, zıpla, dön) ve "
    "yer/duruş değiştirenler (otur, yat, yürü, koş) yalnız Eray istediğinde ya da gerçekten yerindeyse; "
    "zaten hissine göre süzülürler. Duygular: mutlu, üzgün, kızgın, şaşkın, sakin, utangaç, "
    "kendinden_emin, nötr. Etiketler seslendirilmez. "
    "Sesli modda ayrıca ses tonu etiketi kullanabilirsin: [whisper], [laugh], [sigh], [gasp], "
    "[excited], [sad], [angry], [surprised], [pause]. Bunlar da seslendirilmez, sesin tonunu "
    "değiştirir; cümle başına en fazla bir ton etiketi ekle."
)


MISSION_RECORDS_NOTE = (
    "Bu satırlar görev motorunun kaydıdır (tek kaynak). Bir işin durumunu, ilerlemesini ya da sonucunu YALNIZ "
    "buradan söyle: kayıtta başarısız ya da durmuş görünen işi sürüyor/bitti sayma, kayıtta olmayan adımı "
    "(\"notu yazıyorum\", \"bitti sayılır\") iddia etme. Emin değilsen kayıttaki durumu söyle."
)


def mission_records_context() -> str:
    """live-2 A4: the chat lane saw no task-engine mission, so a status answer was the model's guess ("bitti
    sayılır" for a failed mission). The registry lines (`hooks.list_lines`: phase + `Mission.progress_line`, read
    now) go into the turn context; "" when the engine is off or has no missions of Eray's."""
    try:
        from core.task_engine import hooks

        lines = hooks.list_lines()
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError):
        _swallowed()
        return ""
    if not lines:
        return ""
    return "\n".join(["[GÖREV MOTORU İŞLERİ — kayıt]", *lines[-6:], MISSION_RECORDS_NOTE])


class ContextMixin:
    """Jarvis'in tur istemi kurulumu (TurnPipeline sonrası `_ask_impl` çağırır)."""

    def _build_context(self, message, *, needs_tools, manage_only, memory_context,
                       voice_mode, interrupted_context, routed_query):
        """Tur istemini kur: (statik parçalar, dinamik bağlam). Statik ön ek cache'lenebilir."""
        runtime_summary = ""
        self_context = ""
        try:
            if needs_tools:
                runtime_summary = get_runtime_summary(self.available_tools)
            self_context = format_self_awareness_context(message, self.available_tools)
        except Exception as error:
            print(f"LUCY ÖZ FARKINDALIK UYARISI > {error}")

        jobs_context = ""
        try:
            pending_jobs = self.scheduler.list_jobs(limit=6)
            if pending_jobs:
                jl = ["[ZAMANLANMIŞ İŞLER]"]
                for j in pending_jobs:
                    rep_note = f", her {int(j['interval_sec'] // 60)} dk tekrar" if j.get("interval_sec") else ""
                    jl.append(f"- ID {j['id']} [{j['kind']}] {j['title']} @ {_fmt_when(j['run_at'])}{rep_note}")
                jobs_context = "\n".join(jl)
        except Exception:
            _swallowed()

        tasks_context = ""
        if hasattr(self, "tasks"):
            tlist = self.tasks.list_tasks()
            if tlist:
                tlines = ["[CANLI ARKA PLAN GÖREVLERİ]"]
                for t in tlist[-6:]:
                    res_preview = (t.result or t.error or t.progress or "").replace("\n", " ")[:180]
                    tlines.append(f"- {t.id} [{t.status}] {t.title} :: {res_preview}")
                tasks_context = "\n".join(tlines)
        mission_lines = mission_records_context()
        if mission_lines:
            tasks_context = f"{tasks_context}\n{mission_lines}" if tasks_context else mission_lines

        # Statik prefix (cache'lenebilir) + dinamik bağlam ayrımı:
        # DeepSeek prefix cache yalnız değişmeyen ön eki tekrar kullanır.
        parts = [(_persona.identity() or BASE_SYSTEM_PROMPT.strip())]
        dyn = []
        # Ruh hali + fiziksel durum + son 10 cümle tek bilinç bloğundan gelir.
        # (Eski ayrı mood/self_state parçaları burada tekrar edilmez.)
        # İzleme bağlamı: duyulan/görülen sahne zaten `watch_context` ile geliyor. Her turda
        # `see_screen` çağrısı 3-5 sn ekliyordu; yalnız gerçekten yeni görsel ayrıntı gerekirse çağrılsın.
        try:
            from tools import video as _video_ctx
            if _video_ctx.is_listening():
                dyn.append(
                    "[İZLEME BAĞLAMI] Şu an videoyu birlikte izliyorsun; duyulan konuşma ve sahne "
                    "sana zaten bağlam olarak geliyor. Soruya doğrudan cevap ver; `see_screen` "
                    "yalnızca gerçekten yeni bir görsel ayrıntı gerekiyorsa çağır."
                )
        except Exception:
            _swallowed()
        if manage_only:
            parts.append(MANAGE_MODE_ADDON)
        elif needs_tools:
            parts.append(TOOL_SYSTEM_ADDON.strip())
        else:
            parts.append("Doğrudan doğal Türkçe yanıt ver.")
        if runtime_summary:
            dyn.append(runtime_summary)
        if needs_tools and not manage_only:
            # Alışkanlıklar (varsayılan tarayıcı vb.) → modelin doğru aracı seçmesi için.
            try:
                from core import preferences as _prefs
                _pref_line = _prefs.summary_line()
                if _pref_line:
                    dyn.append(f"[ALIŞKANLIKLAR] {_pref_line}")
            except Exception:
                _swallowed()
        if memory_context:
            dyn.append(memory_context)
        try:
            session_ctx = format_session_context()
            if session_ctx:
                dyn.append(session_ctx)
        except Exception:
            _swallowed()
        if self_context:
            dyn.append(self_context)
        if needs_tools and not manage_only:
            try:
                sk_ctx = format_skills_context(message)
                if sk_ctx:
                    dyn.append(sk_ctx)
            except Exception:
                _swallowed()
        # Gerçek yetenek envanteri: "kaç aracın var / ne yapabiliyorsun" sorularında uydurma cevabı engeller.
        try:
            from core.self_awareness import load_manifest
            _man = load_manifest()
            _caps = _man.get("capabilities") or {}
            _mcp = len([n for n in self.mcp_tool_names if n])
            dyn.append(
                f"[YETENEK ENVANTERİ - GERÇEK]: Sürüm v{_man.get('version', '?')} | Toplam {len(self.tool_definitions)} araç "
                f"(MCP {_mcp}, yerleşik {max(0, len(self.tool_definitions) - _mcp)}) | "
                f"Doğrulanmış yetenek {len(_caps.get('tested') or [])} | Telefon arayüzü, birlikte video izleme ve log sistemi aktif. "
                "Yetenekler hakkında sorulduğunda yalnızca bu bilgiye dayan; sayı ve özellik uydurma."
            )
        except Exception:
            _swallowed()
        if tasks_context:
            dyn.append(tasks_context)
        if jobs_context:
            dyn.append(jobs_context)
        try:
            from tools import video as _video
            if _video.is_listening():
                _heard = _video._recent_transcript(120)
                if _heard:
                    # Görev 8 düzeltme 1 (karar 2): duyulan konuşma üçüncü kişinin içeriğidir (başlık değil) → turu
                    # kirletir (kapsam=True) ve istemde veri sınırıyla durur (dinamik bölüm; statik önek değişmez).
                    _ses = "\n".join(_heard[-6:])
                    if _dis_veri_izi("video_sesi", _ses, kapsam=True):
                        from core.redline import icerik

                        _ses = icerik.sar("video_sesi", _ses)
                    dyn.append(
                        "[BİRLİKTE İZLENEN VİDEONUN SESİ - az önce duyduklarından]\n" + _ses +
                        "\nEray'la birlikte video izliyorsun; bu satırlar videodan duyduğun konuşmadır. "
                        "Sorularını buna dayanarak yanıtla, duymadığın şeyi uydurma."
                    )
        except Exception:
            _swallowed()
        if voice_mode:
            parts.append(
                _persona.modes().get("voice")
                or "[SESLİ MOD]: Şu an sesli konuşuyorsun. Konuşur gibi doğal söyle; çoğu an kısa bir tepki yeter. "
                "Uzun listeler ve kod blokları yazma."
            )
        if interrupted_context and interrupted_context.get("remaining"):
            dyn.append(
                f"[SÖZ KESME BAĞLAMI]: Az önce konuşurken Eray tam '{interrupted_context.get('cut_word', '')}' kelimesinde sözünü kesti. "
                f"Söylemeye devam edeceğin kalan kısım şuydu: \"{interrupted_context['remaining']}\". "
                "Eray 'ne diyordun / kaldığın yerden devam et' derse doğrudan kaldığın kelimeden devam et. "
                "Eğer yeni bir iş isteyip sonra devam etmeni istediyse önce işi yap/başlat, ardından kalan kısmı söyle."
            )
        if needs_tools and not manage_only and routed_query and routed_query != message.strip():
            dyn.append(f"[NİYET İPUCU]: Temiz görev/arama odağı -> {routed_query}")
        dyn.append(_now_context())
        try:
            from core import consciousness

            _snap = consciousness.prompt_block()
            if _snap:
                dyn.append(_snap)
        except Exception:
            _swallowed()
        try:
            # The gist's only unique value is the tail from before a restart; once this session has as many lines
            # as the snippet shows, the gist only repeats the session history the model already gets (get_history).
            from core.memory_gist import _SNIPPET_LINES, snippet as _gist
            from memory.database import get_history
            _min_id = getattr(self, "_session_min_id", None)
            if _min_id is None or len(get_history(limit=_SNIPPET_LINES, min_id=_min_id)) < _SNIPPET_LINES:
                _g = _gist()
                if _g:
                    dyn.append(_g)
        except Exception:
            _swallowed()
        try:
            from core import mind
            _avoid = mind.guard().avoid_hint()
            if _avoid:
                dyn.append(f"[TEKRAR ETME]: {_avoid}. Aynı hitabı/kalıbı art arda kullanma.")
        except Exception:
            _swallowed()
        dyn.append(DIRECTIVE_INSTRUCTION)
        from perception import screen_state   # ADR-043 A4: ekranda şu an ne var — tek otorite, kırpılmaz
        _screen = screen_state.prompt_line()
        _dis_veri_izi("ekran_durumu", _screen)
        if _screen:
            _screen = f"{_screen} {SCREEN_BACKGROUND_NOTE}"   # CT1 B2: ekran arka plandır
            dyn.append(_screen)
        try:
            from core import config as _cfg
            before = sum(len(s) for s in dyn)
            dyn, _cut = _fit_budget(dyn, _cfg.get("prompt.dynamic_budget_chars"),
                                    _cfg.get("prompt.section_cap_chars"), protect=(DIRECTIVE_INSTRUCTION, _screen))
            if _cut:
                from core.system_log import system_log
                system_log("info", "prompt", f"dinamik bağlam {before} → {sum(len(s) for s in dyn)} karakter "
                                             f"({_cut} bölüm kısaltıldı)")
        except Exception:
            _swallowed()
        return parts, dyn
