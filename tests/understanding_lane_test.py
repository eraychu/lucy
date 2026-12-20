"""A3b — şerit ve araç seçimi ANLAMDAN (ADR-043; docs/archive/plans-2026-11/PLAN_ANLAYAN_LUCY_2026-11-19.md §6D).

Eskiden Eray'ın sözüne hangi şeritte ve hangi araçlarla karşılık verileceğine kelime sistemleri karar veriyordu:
`fast_lane` fiil kalıbı ("kod", "ekran", "kapat" geçen her cümle komut), router (Groq/Gemini JSON + kalıp yedeği) ve
`tool_policy` kuralları ("videoyu kapat" → `close_app` kuralı → sekme aracı sunulmadı). Şimdi aynı Anlam'dan:
yetenek kataloğu (`core/understanding/capabilities.py`) → şerit + araçlar + ipucu. Sohbet turunda gecikme eklenmez:
tur spekülatif olarak sohbette akar, anlam araç diyorsa hiçbir cümle söylenmeden aynı tur araç şeridine geçer.
"""
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def A(**over):
    from core.understanding.schema import parse

    base = {"kime": "lucy", "anlam": "Eray bir şey istiyor", "guven": 0.9, "cevap_gerekir": True,
            "bekleyen_sorular": [], "durum_degisikligi": [], "hedefler": [], "hizli_eylem": []}
    base.update(over)
    a = parse(json.dumps(base, ensure_ascii=False))
    assert a is not None, f"geçersiz test anlamı: {over}"
    return a


def H(yetenek, eylem="yap", nesne="", guncel=False, kisitlar=()):
    return {"eylem": eylem, "nesne": nesne, "yetenek": yetenek, "guncel": guncel, "kisitlar": list(kisitlar)}


def box(anlam=None, ready=True):
    b = {"ev": threading.Event(), "anlam": anlam}
    if ready:
        b["ev"].set()
    return b


def schema_v3():
    from core.understanding import schema as S

    check(S.SCHEMA_VERSION >= 3, "şema sürümü ≥ 3 (A3b alanları)")
    a = A(hedefler=[H("video", "aç", "Elraenn GTA 6 oynanış", guncel=True, kisitlar=["bugünkü"])])
    h = a.hedefler[0]
    check(h.yetenek == "video" and h.guncel is True and h.kisitlar == ("bugünkü",), f"hedefin yeteneği okunur: {h}")
    check(A(hedefler=[{"eylem": "bir şey yap"}]).hedefler[0].yetenek == "diger", "yetenek yoksa 'diger'")
    bad = json.dumps({"kime": "lucy", "anlam": "x", "guven": 0.9, "hedefler": [H("uzaya_git")]})
    check(S.parse(bad) is None, "katalogda olmayan yetenek uydurulmaz")
    check(A(hedefler=[H("web", guncel="evet")]).hedefler[0].guncel is False, "yalnız gerçek true 'güncel' sayılır")


def catalog():
    from core.understanding import capabilities as C
    from core.understanding.schema import YETENEKLER

    check(set(C.CATALOG) == set(YETENEKLER), "katalog ile şema aynı aileleri tanır")
    import re
    known = set(re.findall(r'"name":\s*"([a-z_]+)"', (ROOT / "core" / "brain_tools.py").read_text(encoding="utf-8")))
    from core.arac import kayit
    known |= set(kayit.adlar())   # tools declared in the registry (core/arac) are real too
    for ad, y in C.CATALOG.items():
        check(y.tanim and y.serit in ("tool", "chat", "manage"), f"{ad}: tanım ve şerit")
        if y.araclar:
            check(set(y.araclar) <= known, f"{ad}: araçlar gerçek ({set(y.araclar) - known})")
    check(set(C.CORE_TOOLS) <= known and {"browser_tab", "youtube_find"} <= set(C.CORE_TOOLS), "çekirdek araçlar")
    from core import tool_policy
    check(set(tool_policy.ALWAYS) == set(C.CORE_TOOLS), "tool_policy çekirdeği katalogdan okur (tek kaynak)")
    text = C.prompt_lines()
    check(all(ad in text for ad in YETENEKLER), "anlama istemi aileleri katalogdan alır")
    # QUARANTINE_RC F4: handing her a game is family `oyun`, not a screen look (no look-ahead, play_session in scope).
    from core.understanding.schema import Anlam, Hedef
    from core.turn import look_ahead
    from core.redline import icerik
    plan = C.plan_for(Anlam(kime="lucy", anlam="Eray oyunu devrediyor", guven=0.9,
                            hedefler=(Hedef(eylem="oyna", nesne="oyun", yetenek="oyun"),)))
    check(plan is not None and plan.lane == "tool" and plan.families == ("oyun",), "oyun devri: araç şeridi, aile oyun")
    check(not look_ahead.wanted(plan), "oyun devri ekrana önden bakmayı tetiklemez (tur dış içerikle kirlenmez)")
    check({"get_active_context", "window_control"} <= set(C.CATALOG["oyun"].araclar), "oyun ailesi pencere olgularını taşır")
    check(not icerik.kapsam_disi("window_control", ["oyun"]), "window_control oyun kapsamında")


def plan_for():
    from core.understanding.capabilities import CORE_TOOLS, plan_for

    check(plan_for(None) is None, "anlam yok → plan yok (beyin kendisi anlar)")
    chat = plan_for(A(anlam="Eray ne yaptığını anlatıyor: kod yazıyor"))
    check(chat.lane == "chat" and not chat.tools and chat.prefetch is None, "'Bu kod yazıyorum' sohbet (eskiden araç)")

    p = plan_for(A(hedefler=[H("video", "aç", "Elraenn GTA 6 oynanış", guncel=True)]))
    check(p.lane == "tool" and {"youtube_find", "browser_tab"} <= set(p.tools) and set(CORE_TOOLS) <= set(p.tools),
          f"video: araç şeridi, çekirdek + video araçları: {p.tools}")
    check(p.prefetch == {"name": "youtube_find", "args": {"sorgu": "Elraenn GTA 6 oynanış", "siralama": "yeni"}},
          f"tek video hedefi → adaylar önceden aranır, güncel → tarih sırası: {p.prefetch}")
    check("Elraenn" in p.query and "Elraenn" in p.as_policy()["hint"], "anlaşılan istek beyne ipucu olarak gider")
    p2 = plan_for(A(hedefler=[H("video", "aç", "komik kedi videosu")]))
    check(p2.prefetch["args"]["siralama"] == "alaka", "güncellik istenmiyorsa alaka sırası")
    p3 = plan_for(A(hedefler=[H("video", "aç", "x"), H("dosya", "kaydet", "y")]))
    check(p3.prefetch is None and {"youtube_find", "write_file"} <= set(p3.tools), "çok hedef: ön çalıştırma yok, birleşim")

    close = plan_for(A(hedefler=[H("sekme", "kapat", "video sekmesi")]))
    check("browser_tab" in close.tools and "browser_tab" in close.as_policy()["hint"], "sekme kapatma: sekme aracı")
    app = plan_for(A(hedefler=[H("uygulama", "kapat", "Opera")]))
    check({"close_app", "browser_tab", "inspect_ui_tree", "click_ui_element", "type_into_ui_element",
           "type_text", "press_keys", "live_control"} <= set(app.tools) and "close_app" in app.as_policy()["hint"]
          and "3-vites" in app.as_policy()["hint"],
          "uygulama kapatma: close_app + 3-vites UIA/girdi/live_control ipucu")

    check(plan_for(A(hedefler=[H("sistem", "kur", "VLC")])).tools is None, "sistem işi → tüm araçlar (model seçer)")
    check(plan_for(A(hedefler=[H("diger", "bir şey")])).tools is None, "bilinmeyen aile → tüm araçlar")
    check(plan_for(A(hedefler=[H("is_yonetimi", "iptal et", "hatırlatma")])).lane == "manage", "iş yönetimi şeridi")
    mixed = plan_for(A(hedefler=[H("is_yonetimi", "iptal et"), H("zamanlama", "kur", "alarm")]))
    check(mixed.lane == "tool" and {"cancel_scheduled_job", "schedule_job"} <= set(mixed.tools), "karma → araç şeridi")
    bel = plan_for(A(hedefler=[H("bellek", "aklında tut", "annemin doğum günü")]))
    check(bel.lane == "tool" and {"remember_fact", "memory_lookup"} <= set(bel.tools),
          "bellek isteği araç şeridinde (T6: doğrulanmış remember_fact kaydı)")
    web = plan_for(A(guncel_bilgi_gerekir="bugünkü dolar kuru"))
    check(web.lane == "tool" and "web_search" in web.tools, "güncel bilgi gerekiyorsa web")

    other = plan_for(A(kime="baska", guven=0.9, hedefler=[H("uygulama", "aç", "kapı")]))
    check(other.lane == "chat" and not other.tools, "başkasına söylenen söz iş yaptıramaz (araç yok)")
    check(plan_for(A(cevap_gerekir=False)).lane == "chat", "geri bildirim sohbet (ses döngüsü turu kapatır)")
    quick = plan_for(A(hizli_eylem=[{"ad": "ses_kis"}]))
    check(quick.lane == "tool" and "media_control" in quick.tools, "hızlı iş tam turda da yapılabilir (telefon yolu)")


def pipeline():
    from core.turn import plan_turn

    def boom(*a, **k):
        raise AssertionError("anlam varken kelime yönlendiricisi çağrılmamalı")

    kw = dict(route_fn=boom, classify_fn=boom, memory_fn=lambda m: "bellek", wants_job_management=boom)
    p = plan_turn("Elraenn GTA 6 videosu aç", [], anlam_box=box(A(hedefler=[H("video", "aç", "Elraenn GTA 6")])), **kw)
    check(p.lane == "tool" and p.capability is not None and not p.used_router and not p.speculative
          and p.classified == "anlam" and p.memory_context == "bellek", f"şerit anlamdan: {p}")
    p = plan_turn("Bu kod yazıyorum.", [], anlam_box=box(A()), **kw)
    check(p.lane == "chat" and not p.speculative, "anlam sohbet diyor → sohbet")
    pending = box(ready=False)
    t = time.monotonic()
    p = plan_turn("selam", [], anlam_box=pending, anlam_wait=0.0, **kw)
    check(p.lane == "chat" and p.speculative and time.monotonic() - t < 0.5, "anlam hazır değil → spekülatif sohbet")
    late = box(ready=False)
    threading.Timer(0.1, lambda: (late.update(anlam=A(hedefler=[H("silme", "sil", "x.txt")])), late["ev"].set())).start()
    p = plan_turn("x.txt'yi sil", [], anlam_box=late, anlam_wait=2.0, **kw)
    check(p.lane == "tool" and not p.speculative and "delete_file" in p.capability.tools, "yazılı yol anlamı bekler")
    p = plan_turn("x", [], anlam_box=box(None), **kw)
    check(p.lane == "chat" and not p.speculative and p.classified == "anlam_yok",
          "anlam alınamadı → sohbet (kelime yedeği yok; sohbet istemi elin olmadığını söyler)")
    given = {"intent": None, "needs_tools": True, "query": "x"}
    check(plan_turn("x", [], route_info=given, anlam_box=box(A()), **kw).lane == "tool", "verilmiş rota korunur")


def lane_gate():
    from core.understanding.capabilities import plan_for
    from core.turn.lane import LaneGate

    said, lanes = [], []
    b = box(ready=False)
    g = LaneGate(said.append, b, deadline=time.monotonic() + 2.0, plan_fn=plan_for,
                 on_final=lambda lane: lanes.append(lane) or True)
    check(not g.tripped, "anlam yokken akış sürer")
    b["anlam"] = A(hedefler=[H("uygulama", "aç", "Spotify")])
    b["ev"].set()
    check(g.tripped and g.escalate and g.plan.lane == "tool", "araç anlamı gelince akış ilk cümleden ÖNCE kesilir")
    g("Tamam, açıyorum.")
    check(said == [] and lanes == [], "hiçbir cümle söylenmez; araç şeridini beyin bildirir")

    said, lanes = [], []
    b = box(ready=False)
    g = LaneGate(said.append, b, deadline=time.monotonic() + 2.0, plan_fn=plan_for,
                 on_final=lambda lane: lanes.append(lane) or True)
    threading.Timer(0.1, lambda: (b.update(anlam=A()), b["ev"].set())).start()
    g("Merhaba Eray.")
    g("Nasılsın?")
    check(said == ["Merhaba Eray.", "Nasılsın?"] and lanes == ["chat"] and not g.tripped and g.passed == 2,
          "sohbet anlamı: ilk cümle anlamı bekler, sonra akar; şerit bir kez bildirilir")

    said = []
    g = LaneGate(said.append, box(ready=False), deadline=time.monotonic() + 0.05, plan_fn=plan_for,
                 on_final=lambda lane: True)
    g("Buradayım.")
    check(said == ["Buradayım."] and g.lane == "chat", "anlam süresinde gelmezse sohbet sürer")

    said = []
    g = LaneGate(said.append, box(A(kime="baska", guven=0.9, cevap_gerekir=False)), deadline=time.monotonic() + 1,
                 plan_fn=plan_for, on_final=lambda lane: False)
    g("Tamam.")
    check(said == [] and g.cancelled and g.tripped, "tur Lucy'ye değilse (dinleyici iptal etti) hiçbir şey söylenmez")

    # ADR-043 (2026-11-30): a word in her reply never flips the lane. The understanding said chat, so the sentence
    # (here with the old regex's trigger verbs) passes; the chat prompt, not a word list, keeps her from claiming work.
    from core.turn.lane import OpenGate
    said = []
    g = LaneGate(OpenGate(said.append), box(A()), deadline=time.monotonic() + 1, plan_fn=plan_for,
                 on_final=lambda lane: True)
    g("Kapı açıldı.")
    g("Dosyayı sildim.")
    check(not g.tripped and not g.escalate and said == ["Kapı açıldı.", "Dosyayı sildim."],
          f"sohbet anlamı: cümledeki fiil şeridi çevirmez: {said}")
    check(not OpenGate(print).tripped, "OpenGate akışı hiçbir zaman kesmez")


class _Msg:
    def __init__(self, content):
        self.content = content
        self.tool_calls = None


def _fake_jarvis(stream_fn, calls):
    from core import brain as B
    import queue

    j = object.__new__(B.Jarvis)
    j._agent_local = threading.local()
    j._session_min_id = 0
    j._learn_queue = queue.Queue()
    j.available_tools = []
    j.mcp_tool_names = set()
    from core.brain_tools import BUILTIN_TOOL_DEFINITIONS, EXTRA_AUTONOMOUS_DEFS
    j.tool_definitions = list(BUILTIN_TOOL_DEFINITIONS) + list(EXTRA_AUTONOMOUS_DEFS)
    j.scheduler = SimpleNamespace(list_jobs=lambda limit=6: [])
    j.tasks = SimpleNamespace(list_tasks=lambda: [])
    j._wants_job_management = lambda message: (_ for _ in ()).throw(AssertionError("kelime yönetim kapısı"))
    j._stream_completion = stream_fn

    def create(**kw):
        calls.append(kw)
        return SimpleNamespace(choices=[SimpleNamespace(message=_Msg("Açtım, bak bakalım."))])

    j.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    j._execute_tool = lambda name, args, question="": (calls.append({"prefetch": name, "args": args})
                                                       or "1. Elraenn — GTA VI BÖLÜM 2 (bugün)")
    return j


def _patched(fn):
    from core import brain as B
    from core import brain_agent as BA, brain_context as BC   # Task 0: istem kurulumu + arka plan ajanı mixin'lerde

    with patch.object(B, "route_request", side_effect=AssertionError("router çağrılmamalı")), \
         patch("core.fast_lane.classify", side_effect=AssertionError("fast_lane çağrılmamalı")), \
         patch("core.tool_policy.advice", side_effect=AssertionError("kelime araç kuralı çağrılmamalı")), \
         patch.object(B, "get_history", return_value=[]), \
         patch.object(B, "save_message") as save, \
         patch.object(BA, "save_message", save), \
         patch.object(B, "format_memory_context", return_value=""), \
         patch.object(BC, "format_self_awareness_context", return_value=""), \
         patch.object(BC, "get_runtime_summary", return_value=""), \
         patch.object(B._mood, "tick_turn"), \
         patch.object(B._mood, "on_user_message", return_value={}), \
         patch.object(B._mood, "emotion_axes", return_value={}), \
         patch.object(B._mood, "on_lucy_reply"), \
         patch("core.emotion_sync.push"), \
         patch("core.agents.critic.evaluate"), \
         patch("core.agents.observer.attach"), \
         patch("core.agent_events.emit"), \
         patch("core.hands.computer_tool.brain_model", return_value=""), \
         patch("core.hands.computer_tool.enabled", return_value=False):   # screen-tools path (covered separately by Hands tests)
        out = fn()
        return out, save


def brain_integration():
    # 1) Anlam hazır, araç işi: sohbet akışı hiç başlamaz; araçlar katalogdan, ön çalıştırma adaylar.
    calls, lanes = [], []
    j = _fake_jarvis(lambda *a, **k: (_ for _ in ()).throw(AssertionError("sohbet akışı başlamamalı")), calls)
    anlam = A(hedefler=[H("video", "aç", "Elraenn GTA 6 oynanış", guncel=True)])
    out, _save = _patched(lambda: j.ask("Elraenn GTA 6 videosu aç", on_sentence=lambda s: None, voice_mode=True,
                                        anlam_box=box(anlam), on_lane=lambda lane: lanes.append(lane) or True))
    req = [c for c in calls if "messages" in c]
    names = {t["function"]["name"] for t in (req[0].get("tools") or [])} if req else set()
    # Step 5 T8: the full fixed list on every lane (prompt-prefix cache); the focus is a late hint, not a filter.
    check(lanes == ["tool"] and {"youtube_find", "browser_tab"} <= names and len(names) == len(j.tool_definitions),
          f"araç şeridi anlamdan, tam liste: {sorted(names)}")
    check(any(c.get("prefetch") == "youtube_find" and c["args"]["siralama"] == "yeni" for c in calls),
          "tek video hedefi: adaylar önceden")
    blob = json.dumps(req[0]["messages"], ensure_ascii=False)
    check("Elraenn GTA 6 oynanış" in blob, "anlaşılan istek beynin bağlamında")

    # 2) Anlam henüz yok: sohbet spekülatif akar; anlam araç deyince söylenmeden aynı tur araç şeridine geçer.
    calls, lanes, said = [], [], []
    b = box(ready=False)

    def stream(messages, gate, cancel_event, pull=None):
        b["anlam"] = A(hedefler=[H("silme", "sil", "x.txt")])
        b["ev"].set()
        gate("Tamam, siliyorum.")
        return "Tamam, siliyorum."

    j = _fake_jarvis(stream, calls)
    out, save = _patched(lambda: j.ask("masaüstündeki x.txt'yi sil", on_sentence=said.append, voice_mode=True,
                                       anlam_box=b, on_lane=lambda lane: lanes.append(lane) or True))
    req = [c for c in calls if "messages" in c]
    names = {t["function"]["name"] for t in (req[0].get("tools") or [])} if req else set()
    check(said == [] or "siliyorum" not in " ".join(said), f"spekülatif cümle söylenmedi: {said}")
    check(lanes == ["tool"] and "delete_file" in names, f"aynı tur araç şeridinde, silme aracıyla: {sorted(names)}")
    users = [c for c in save.call_args_list if c.args and c.args[0] == "user"]
    check(len(users) == 1, f"söz geçmişe bir kez yazıldı ({len(users)})")

    # 3) Tur Lucy'ye değil: dinleyici iptal eder → hiçbir araç/model çağrısı yok.
    calls = []
    j = _fake_jarvis(lambda *a, **k: (_ for _ in ()).throw(AssertionError("akış başlamamalı")), calls)
    out, _save = _patched(lambda: j.ask("Anne kapıyı aç", on_sentence=lambda s: None, voice_mode=True,
                                        anlam_box=box(A(kime="baska", guven=0.9, hedefler=[H("uygulama", "aç")])),
                                        on_lane=lambda lane: False))
    check(out == "" and not [c for c in calls if "messages" in c], "başkasına söylenen söz hiçbir şey yaptırmaz")

    # 4) Sohbet anlamı: akış normal; araç çağrısı yok.
    calls, said = [], []

    def chat_stream(messages, gate, cancel_event, pull=None):
        gate("Kolay gelsin.")
        return "Kolay gelsin."

    j = _fake_jarvis(chat_stream, calls)
    out, _save = _patched(lambda: j.ask("Bu kod yazıyorum.", on_sentence=said.append, voice_mode=True,
                                        anlam_box=box(A()), on_lane=lambda lane: True))
    check(out == "Kolay gelsin." and said == ["Kolay gelsin."] and not calls, "sohbet anlamı: akış, araç yok")


def escalation_ledger_and_history():
    """Hata avı B1 + B6 (2026-11-20): tırmanan tur defterde araç turudur; söz geçmişe/öğrenmeye yalnız kapı geçince."""
    from core.mind import commitments as C
    from core.mind import pending as P

    C.reset_for_tests(tempfile.mkdtemp(prefix="lane_fix_") + "/commitments.json")
    P.reset_for_tests()
    done = []

    def run(stream, msg, b, on_lane=lambda lane: True):
        calls = []
        j = _fake_jarvis(stream, calls)
        with patch.object(C, "on_turn_done", side_effect=lambda *a, **k: done.append(k)):
            out, save = _patched(lambda: j.ask(msg, on_sentence=lambda s: None, voice_mode=True, anlam_box=b,
                                               on_lane=on_lane))
        users = [c for c in save.call_args_list if c.args and c.args[0] == "user"]
        return j, out, users

    # B1: spekülatif sohbet → anlam "silme" der → araç şeridi; defter araç turunu görür.
    b = box(ready=False)
    seen = []

    def stream(messages, gate, cancel_event, pull=None):
        seen.append([m["content"] for m in messages if m.get("role") == "user"])
        b["anlam"] = A(hedefler=[H("silme", "sil", "x.txt")])
        b["ev"].set()
        gate("Tamam, siliyorum.")
        return "Tamam, siliyorum."

    j, out, users = run(stream, "masaüstündeki x.txt'yi sil", b)
    check(j._turn_plan.lane == "tool" and not j._turn_plan.speculative, f"tırmanan tur planı: {j._turn_plan}")
    check(done and done[-1].get("task_id") and C.running_id() and C._ITEMS[-1]["goal"] == "masaüstündeki x.txt'yi sil",
          f"tırmanan tur defterde araç işi açar (tur başında), sonuç tur kimliğiyle yazılır: {done} {C._ITEMS}")
    check(seen and "masaüstündeki x.txt'yi sil" in seen[0], f"model sözü görür (henüz kaydedilmemiş olsa da): {seen}")
    check(len(users) == 1, f"tırmanan turda söz bir kez yazılır ({len(users)})")

    # B1: tırmanan tur Lucy'nin netleştirme sorusunun cevabıysa "açık işin devamı" deftere ulaşır.
    done.clear()
    it = C.on_turn_done("masaüstündeki dosyayı sil", "Hangi dosyayı silmemi istersin?", ["empty"], lane="tool")
    b = box(ready=False)

    def stream2(messages, gate, cancel_event, pull=None):
        b["anlam"] = A(bekleyen_sorular=[{"soru_id": it["soru_id"], "ilgili": True, "eray_ne_diyor": "rapor.txt olanı"}])
        b["ev"].set()
        gate("Peki.")
        return "Peki."

    j, out, users = run(stream2, "rapor.txt olanı", b)
    check(j._turn_plan.lane == "tool" and any("açık işin devamı" in n for n in j._turn_plan.notes),
          f"devam notu tırmanan planda: {j._turn_plan.notes}")
    check(done and C._ITEMS[-1]["id"] == it["id"] and C._ITEMS[-1]["task_id"] == done[-1].get("task_id")
          and len(C._ITEMS) == 2, f"defter devamı: asıl iş tur kimliğiyle çalışıyor, yeni iş yok: {done} {C._ITEMS}")

    # ADR-043 (2026-11-30, system.log 14:37:12): «Nasıl fark ettin geldiğimi?» is chat (understanding = chat); her answer
    # contains "açıldı" in an innocent sense. The old regex gate pushed the turn to the tool lane; now the lane stays chat
    # and the answer is voiced and saved, with no tool-lane re-run.
    done.clear()

    def innocent(messages, gate, cancel_event, pull=None):
        gate("Kapı açıldı, ayak sesini duydum.")
        return "Kapı açıldı, ayak sesini duydum."

    j, out, users = run(innocent, "Nasıl fark ettin geldiğimi?", box(A(anlam="Eray, geldiğini nasıl fark ettiğini soruyor")))
    check(j._turn_plan.lane == "chat" and out == "Kapı açıldı, ayak sesini duydum.",
          f"sohbet cevabındaki 'açıldı' şeridi çevirmez: {j._turn_plan.lane} {out!r}")
    check(len(users) == 1, f"söz bir kez yazıldı: {len(users)}")

    # The understanding says work: the tool lane is reached through it, whatever words the first chat sentence used.
    done.clear()
    b = box(ready=False)

    def plain_words(messages, gate, cancel_event, pull=None):
        b["anlam"] = A(hedefler=[H("uygulama", "kapat", "Not Defteri")])
        b["ev"].set()
        gate("Bir bakayım.")
        return "Bir bakayım."

    j, out, users = run(plain_words, "Not Defteri'ni kapat", b)
    check(j._turn_plan.lane == "tool" and not j._turn_plan.speculative,
          f"iş anlamı kelimesiz cümlede de araç şeridi: {j._turn_plan.lane}")

    # B6: başkasına söylenen söz (dinleyici iptal) → geçmişe ve öğrenmeye yazılmaz.
    calls = []
    j = _fake_jarvis(lambda *a, **k: (_ for _ in ()).throw(AssertionError("akış başlamamalı")), calls)
    out, save = _patched(lambda: j.ask("Anne kapıyı aç", on_sentence=lambda s: None, voice_mode=True,
                                       anlam_box=box(A(kime="baska", guven=0.9)), on_lane=lambda lane: False))
    users = [c for c in save.call_args_list if c.args and c.args[0] == "user"]
    check(out == "" and not users and j._learn_queue.empty(), f"iptal edilen söz yazılmaz: {users}")

    # B6: spekülatif akışta anlam "başkasına" der → cevap söylenmez, söz yazılmaz.
    b = box(ready=False)

    def other(messages, gate, cancel_event, pull=None):
        b["anlam"] = A(kime="baska", guven=0.9)
        b["ev"].set()
        gate("Kime diyorsun?")
        return "Kime diyorsun?"

    j, out, users = run(other, "telefonda konuşuyorum", b, on_lane=lambda lane: False)
    check(out == "" and not users and j._learn_queue.empty(), f"spekülatif iptal yazılmaz: {out!r} {users}")

    # B6: sohbet cevabı → söz bir kez yazılır, öğrenmeye bir kez gider.
    def chat(messages, gate, cancel_event, pull=None):
        gate("Kolay gelsin.")
        return "Kolay gelsin."

    j, out, users = run(chat, "Bu kod yazıyorum.", box(A()))
    check(out == "Kolay gelsin." and len(users) == 1 and j._learn_queue.qsize() == 1,
          f"geçen söz bir kez yazılır: {users} q={j._learn_queue.qsize()}")


def voice_loop_wiring():
    src = (ROOT / "mind" / "dialog_loop.py").read_text(encoding="utf-8")
    body = src[src.index("def run_voice_mode"):]
    for old in ("route_request(", "fast_lane.classify(", "fast_lane=fast_lane_chat", "route_info=route_info"):
        check(old not in body, f"sesli yolda kelime yönlendiricisi yok: {old}")
    check("anlam_box=anlam_box" in body and "on_lane=on_lane" in body, "sesli tur anlamı ve şerit geri çağrısını geçirir")
    text = src[src.index("def run_text_mode") if "def run_text_mode" in src else 0:src.index("def run_voice_mode")]
    check("route_request(" not in text and "fast_lane.classify(" not in text, "yazılı yolda da kelime yönlendiricisi yok")


def main():
    schema_v3()
    catalog()
    plan_for()
    pipeline()
    lane_gate()
    brain_integration()
    escalation_ledger_and_history()
    voice_loop_wiring()
    print(f"ANLAMA SERIT TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
