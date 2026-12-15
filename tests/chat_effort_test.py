"""Step 3 of "one set of hands": think when it matters, raise effort on trouble, one advisor call, critic only when
an effect could not be observed.

- Effort for a turn comes from understanding (`Anlam.derinlik` + structural floors), never from words.
- A failed tool round raises the next round to `high` (a user-turn note + per-message effort after the results);
  two different failed ACTING approaches -> the advisor is consulted ONCE (`xhigh`); two more with nothing working in
  between -> report, tools closed. Failed read-only probes are exploration; a new acting success is progress.
- The chat critic is skipped when every effectful call's own result proves its effect (tools' stamps, the hands
  state line), kept otherwise.
- The Claude adapter renders the level as a per-message `output_config.effort`; the cached prefix (tools, system,
  history up to the breakpoint, top-level effort) is byte-identical across an effort change.
"""
import importlib.util
import json
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_spec = importlib.util.spec_from_file_location("_t8_hints_eff", ROOT / "tests" / "tool_hints_test.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)
Call, Msg, fake_jarvis, patched, tool_route = H.Call, H.Msg, H.fake_jarvis, H.patched, H.tool_route

from core.turn import advisor as A, effort as E  # noqa: E402
from core.understanding import schema as S  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def anlam(**kw):
    base = {"kime": "lucy", "anlam": "bir şey istiyor", "guven": 0.9}
    base.update(kw)
    a = S.parse(json.dumps(base, ensure_ascii=False))
    assert a is not None, base
    return a


def box(a):
    ev = threading.Event()
    ev.set()
    return {"ev": ev, "anlam": a}


# ---------------------------------------------------------------------------------------------------- understanding
def test_derinlik_parsed():
    check(anlam(derinlik="derin").derinlik == "derin", "derin okunur")
    check(anlam(derinlik="Orta").derinlik == "orta", "biçim katlanır")
    check(anlam(derinlik="çok").derinlik == "", "katalog dışı değer uydurulmaz")
    check(anlam().derinlik == "", "eksik alan boş")
    check("derinlik derin" in anlam(derinlik="derin").summary(), "özet derinliği gösterir")
    from core import understanding as U
    check("- derinlik:" in U.SYSTEM, "anlama istemi alanı tarif eder")


def test_effort_from_understanding():
    check(E.for_turn(None, tool_lane=False) == "low" and E.for_turn(None, tool_lane=True) == "medium",
          "anlam yok: şerit varsayılanı")
    check(E.for_turn(anlam(derinlik="az"), False) == "low", "küçük sohbet low")
    check(E.for_turn(anlam(derinlik="derin"), False) == "high", "tavsiye/plan high")
    one = [{"eylem": "aç", "nesne": "Not Defteri", "yetenek": "uygulama"}]
    check(E.for_turn(anlam(derinlik="az", hedefler=one), True) == "low", "basit, net tek eylem low")
    two = one + [{"eylem": "yaz", "nesne": "merhaba", "yetenek": "uygulama"}]
    check(E.for_turn(anlam(derinlik="az", hedefler=two), True) == "medium", "birden çok hedef en az medium")
    sil = [{"eylem": "sil", "nesne": "rapor.docx", "yetenek": "silme"}]
    check(E.for_turn(anlam(derinlik="az", hedefler=sil), True) == "high", "silme (Eray'ın dosyası) en az high")
    check(E.for_turn(anlam(derinlik="az", hedefler=one, netlestir="hangi dosya?"), True) == "medium",
          "belirsiz iş en az medium")
    check(E.for_box(box(anlam(derinlik="derin")), True) == "high", "kutudan okur")
    check(E.for_box({"ev": threading.Event(), "anlam": None}, True) == "medium", "anlam gelmediyse varsayılan")
    check(E.rethink(anlam(derinlik="derin"), "low") == "high", "derin anlam: konuşulmamış akış yeniden")
    # D1 (audit 2026-12-13): an `orta` question (a problem to solve, advice) is redone with thinking, not left thinking-off
    check(E.rethink(anlam(derinlik="orta"), "low") == "medium", "orta anlam: akış düşünerek (medium) yeniden")
    check(E.rethink(anlam(derinlik="orta"), "medium") is None, "zaten medium: yeniden yok")
    check(E.rethink(anlam(derinlik="az"), "low") is None, "az: düşünmesiz akış olduğu gibi (ses gecikmesi)")
    check(E.rethink(anlam(derinlik="derin"), "high") is None, "zaten high")


def test_lane_gate_rethink():
    from core.turn import lane

    said = []
    g = lane.LaneGate(said.append, box(anlam(derinlik="derin")), deadline=0.0,
                      plan_fn=lambda a: SimpleNamespace(lane="chat"))
    g.effort = "low"
    check(g.tripped, "derin anlam: düşük effortlu akış kesilir")
    g("İlk cümle.")
    check(said == [], "kesilen akıştan söz çıkmaz")
    check(g.take_rethink() == "high" and not g.tripped and g.effort == "high", "bir kez yeniden; kapı açılır")
    g("Düşünülmüş cevap.")
    check(said == ["Düşünülmüş cevap."], "ikinci akış söylenir")
    g2 = lane.LaneGate(said.append, box(anlam(derinlik="az")), deadline=0.0,
                       plan_fn=lambda a: SimpleNamespace(lane="chat"))
    g2.effort = "low"
    check(not g2.tripped and g2.take_rethink() is None, "küçük sohbet akışı olduğu gibi")


def test_lane_gate_rethink_orta():
    from core.turn import lane

    said = []
    g = lane.LaneGate(said.append, box(anlam(derinlik="orta")), deadline=0.0,
                      plan_fn=lambda a: SimpleNamespace(lane="chat"))
    g.effort = "low"
    g("Düşünmeden ilk cümle.")
    check(said == [] and g.take_rethink() == "medium" and g.effort == "medium",
          "D1: orta anlam: düşünmesiz akışın cümlesi söylenmez, akış medium ile yeniden")


def test_deep_tool_turn_runs_on_opus():
    """D7: a `derin` TOOL turn runs on Opus 5.5 (understanding's field, no words); anything else stays on the chain."""
    from core import config as C

    # The model switch: the deep turn's model is the `llm.deep_model` setting (`provider:model`, LUCY_DEEP), empty = the chain.
    real = C.get
    OPUS = "anthropic:claude-opus-5-5"
    with patch.object(C, "get", lambda k, *a: OPUS if k == "llm.deep_model" else real(k, *a)):
        check(E.deep_model(box(anlam(derinlik="derin"))) == OPUS, "derin araç turu Opus 5.5")
        check(E.deep_model(box(anlam(derinlik="orta"))) is None, "orta: Sonnet")
        check(E.deep_model(box(anlam(derinlik="az"))) is None, "az: Sonnet")
        check(E.deep_model({"ev": threading.Event(), "anlam": None}) is None, "anlam yok: Sonnet")
    with patch.object(C, "get", lambda k, *a: "" if k == "llm.deep_model" else real(k, *a)):
        check(E.deep_model(box(anlam(derinlik="derin"))) is None, "ayar boş: beyin zinciri (Opus'a zorlanmaz)")
    # (the old "brain is not Claude -> never forced to Claude" check is gone: the setting names the exact model, any provider)
    src = (ROOT / "core" / "brain.py").read_text(encoding="utf-8")
    check('request["model"] = _deep' in src and "_effort.deep_model(anlam_box)" in src,
          "araç döngüsü turun modelini her istekte taşır")
    from core.llm.providers import anthropic_provider as AP

    kw = {"model": "claude-opus-5-5", "stream": False, "_lucy_purpose": "chat", "tool_choice": "auto",
          "tools": [{"type": "function", "function": {"name": "t", "description": "d",
                                                      "parameters": {"type": "object", "properties": {}}}}],
          "messages": [{"role": "system", "content": "S"}, {"role": "user", "content": "plan yap"},
                       {"role": "system", "content": "d", E.MARK: "high", "_lucy_think": "off"}]}
    req, _, _ = AP._build_request(kw, False)
    check(req["thinking"]["type"] == "adaptive" and req.get("tool_choice", {"type": "auto"})["type"] == "auto",
          f"Opus isteği: adaptive, zorlanmış araç yok: {req['thinking']}")
    check(any((m.get("output_config") or {}).get("effort") == "high" for m in req["messages"]),
          "turun seviyesi (high) mesaj-başına effort olarak gider")


# ---------------------------------------------------------------------------------------------------- ladder
def test_ladder_escalates_then_advises_once_then_reports():
    lad = E.Ladder(level="low")
    ok = lad.after_round([("type", {"text": "a"}, "Typed a\n[eller] önde: x | değer: «a» (yazılan metin değerde: evet)")])
    check(ok.effort is None and not ok.advise and not ok.failed, "başarılı tur: değişiklik yok")
    s1 = lad.after_round([("click", {"x": 1}, "HATA: tıklama reddedildi")])
    check(s1.effort == "high" and not s1.advise, f"ilk hata → high: {s1}")
    s1b = lad.after_round([("click", {"x": 1}, "HATA: tıklama reddedildi")])
    check(s1b.effort is None and not s1b.advise, "aynı yol yeniden: yeni seviye yok, danışman yok")
    s2 = lad.after_round([("press", {"keys": "alt+tab"}, "Pressed\n[eller] önde: y | DİKKAT: önceki adımın penceresi")])
    check(s2.advise and s2.effort == "xhigh", f"iki farklı yol başarısız → danışman + xhigh: {s2}")
    s3 = lad.after_round([("tap", {"name": "Tamam"}, "BULUNAMADI: Tamam yok")])
    check(not s3.advise and not s3.report, "danışman bir kez")
    s3b = lad.after_round([("find", {"q": "Tamam"}, "SONUÇ YOK")])
    check(not s3b.report and not s3b.advise, "başarısız okuma/arama yolu sayılmaz")
    s4 = lad.after_round([("drag", {"x": 3}, "HATA: sürükleme reddedildi")])
    check(s4.report and not s4.advise, "danışmandan sonra iki farklı eylem yolu daha → rapor")
    check(lad.after_round([("x", {}, "HATA")]).failed == (), "rapordan sonra sessiz")
    rep = E.round_failures([("read_file", {}, "ok\n\n[SİGORTA] Aynı çağrı aynı sonucu verdi")])
    check(rep and rep[0][2] == "tekrar", "sigorta notu = tekrar sinyali")
    check(not E.round_failures([("delete_file", {}, "Kullanıcı onay vermedi")]), "Eray'ın reddi zorluk değildir")


def test_probe_classification_from_registry():
    for n in ("ui_tree", "windows", "find", "read_text", "see_screen", "wait", "inspect_ui_tree"):
        check(E.is_probe(n, {}), f"{n} okuma sınıfında: araç kaydının kendi sınıfı")
    for n in ("click", "press", "type", "focus", "type_into_ui_element", "open_target", "write_file", "mcp_bilinmeyen"):
        check(not E.is_probe(n, {}), f"{n} eylemdir (bilinmeyen araç da okuma sayılmaz)")


def test_failed_probes_are_not_approaches():
    lad = E.Ladder(level="low")
    s = lad.after_round([("ui_tree", {"w": "A"}, 'ARAÇ HATASI: ERROR Exception calling "ForTitle"')])
    check(s.effort == "high" and not s.advise and s.failed == (("ui_tree", "error"),),
          f"başarısız arama yine de düşünmeyi yükseltir ama yol sayılmaz: {s}")
    for i in range(E.PROBE_STUCK - 2):
        s = lad.after_round([("find", {"q": f"k{i}"}, "SONUÇ YOK")])
        check(not s.advise and not s.report, "arama başarısızlıkları danışmanı tetiklemez")
    lad.after_round([("windows", {}, "Pencereler: WhatsApp, Not Defteri")])   # something answered: the run restarts
    for i in range(E.PROBE_STUCK - 1):
        s = lad.after_round([("find", {"q": f"z{i}"}, "SONUÇ YOK")])
        check(not s.advise, "araya giren başarılı okuma serisi sıfırlar")
    s = lad.after_round([("find", {"q": "son"}, "SONUÇ YOK")])
    check(s.advise and s.effort == "xhigh", f"hiçbir şey yanıt vermeden uzun arama serisi de takılmadır: {s}")
    # a repeated read (the loop fuse's own note) is her repeating herself: that always counts
    lad2 = E.Ladder(level="low")
    lad2.after_round([("click", {"x": 1}, "HATA: a")])
    s = lad2.after_round([("windows", {}, "ok\n\n[SİGORTA] Aynı çağrı aynı sonucu verdi")])
    check(s.advise, f"tekrar eden okuma yol sayılır: {s}")


def test_acting_progress_clears_failures():
    lad = E.Ladder(level="low")
    lad.after_round([("click", {"x": 1}, "HATA: a")])
    lad.after_round([("focus", {"w": "A"}, "HATA: odak")])
    check(lad.advised, "iki eylem yolu → danışman")
    lad.after_round([("press", {"keys": "esc"}, "HATA: b")])
    check(len(lad.after_advice) == 1, "danışmandan sonra bir başarısızlık")
    lad.after_round([("click", {"x": 9}, "Tıklandı\n[eller] önde: «WhatsApp»")])
    check(not lad.after_advice and not lad.failed_sigs, "yeni bir eylem çalıştı: başarısızlıklar sıfırlanır")
    s = lad.after_round([("tap", {"name": "Ara"}, "BULUNAMADI: Ara")])
    check(not s.report, "ilerlemeden sonra tek başarısızlık rapor değildir")
    s = lad.after_round([("press", {"keys": "tab"}, "HATA: c")])
    check(s.report, f"ilerlemesiz iki yol daha → rapor: {s}")
    # a read that worked is NOT progress for acting failures; a repeat of an act that already worked is not new either
    lad = E.Ladder(level="low")
    lad.after_round([("click", {"x": 1}, "Tıklandı")])
    lad.after_round([("tap", {"n": 1}, "HATA: a")])
    lad.after_round([("tap", {"n": 2}, "HATA: b")])
    lad.after_round([("tap", {"n": 3}, "HATA: c")])
    lad.after_round([("see_screen", {}, "Ekranda: pencere")])
    check(len(lad.after_advice) == 1, "başarılı okuma eylem başarısızlığını silmez")
    lad.after_round([("click", {"x": 1}, "Tıklandı")])
    check(len(lad.after_advice) == 1, "daha önce çalışmış aynı çağrı yeni ilerleme sayılmaz")
    s = lad.after_round([("tap", {"n": 4}, "HATA: d")])
    check(s.report, "ilerleme yoksa rapor")


def test_replay_whatsapp_1928_does_not_report_early():
    """logs/system.log 2026-11-29 19:28: open_target ok, ui_tree failed (two windows share the title), windows ok,
    ui_tree, wait, read_text, ui_tree, type_into_ui_element failed -> advisor -> focus failed, press failed -> she was
    forced to report with an untried plan. Now: probes do not count, the report waits for the next plan to be tried."""
    lad = E.Ladder(level="medium")
    seq = [
        ("open_target", {"target": "WhatsApp"}, "Açıldı: WhatsApp\n[eller] önde: «WhatsApp»"),
        ("ui_tree", {"window": "WhatsApp"}, 'ARAÇ HATASI: ERROR Exception calling "ForTitle" with "1" argument(s)'),
        ("windows", {}, "WhatsApp | WhatsApp | Not Defteri"),
        ("ui_tree", {"window": "WhatsApp", "i": 1}, "ui: Pane Yükleniyor"),
        ("wait", {"s": 3}, "Beklendi"),
        ("read_text", {"window": "WhatsApp"}, "Yükleniyor"),
        ("ui_tree", {"window": "WhatsApp", "i": 2}, "ui: Edit Ara"),
    ]
    steps = [lad.after_round([c]) for c in seq]
    check(steps[1].effort == "high" and not any(s.advise or s.report for s in steps), "sonda hatası yol sayılmadı")
    s = lad.after_round([("type_into_ui_element", {"name": "Ara", "text": "x"}, "BULUNAMADI: Ara kutusu yok")])
    check(not s.advise, "ilk eylem başarısızlığı danışman değil")
    s = lad.after_round([("focus", {"window": "WhatsApp"}, "HATA: pencere öne alınamadı")])
    check(s.advise and s.effort == "xhigh", f"ikinci eylem başarısızlığı → danışman: {s}")
    s = lad.after_round([("press", {"keys": "ctrl+f"}, "HATA: tuş gönderilemedi")])
    check(not s.report, f"danışmandan sonra ilk başarısızlık rapor değil (eski davranış burada raporu zorlardı): {s}")
    for c in [("see_screen", {}, "Ekranda: arama paneli önde"),
              ("click", {"x": 400, "y": 300}, "Tıklandı\n[eller] önde: «WhatsApp»"),
              ("type", {"text": "mesaj"}, _hands_ok("mesaj"))]:
        s = lad.after_round([c])
        check(not s.report, f"sıradaki plan denendi, rapor yok: {c[0]}")
    check(not lad.reported and not lad.after_advice, "çalışan eylem başarısızlıkları sıfırladı")


def test_true_no_progress_still_reports():
    lad = E.Ladder(level="medium")
    out = []
    for c in [("click", {"x": 1}, "HATA: a"), ("ui_tree", {}, "ui: Pane"), ("focus", {}, "HATA: b"),
              ("windows", {}, "Pencereler: A"), ("press", {"k": 1}, "HATA: c"), ("find", {"q": 1}, "SONUÇ YOK"),
              ("tap", {"n": 1}, "HATA: d")]:
        out.append(lad.after_round([c]))
    check(out[2].advise and out[-1].report, f"okumalar araya girse de ilerlemesiz seri raporla biter: {out}")
    # the same failing call over and over is one approach, never new progress: the loop fuse stops it
    lad = E.Ladder(level="medium")
    for _ in range(3):
        s = lad.after_round([("click", {"x": 1}, "HATA: a")])
    check(not s.advise and not s.report, "aynı yol tekrarı yeni yol değil (döngüyü sigorta yakalar)")
    # probes only, no progress ever: advice first, then report, never a silent endless probe walk
    lad = E.Ladder(level="medium")
    steps = [lad.after_round([("find", {"q": i}, "SONUÇ YOK")]) for i in range(2 * E.PROBE_STUCK)]
    check(any(s.advise for s in steps) and steps[-1].report, "yalnız arama başarısızlığı da sonunda durur")


def test_apply_advisor_once_and_report():
    calls = []

    def consult(goal, attempts, names):
        calls.append((goal, list(attempts), list(names)))
        return "Pencereyi focus ile öne al, sonra type."

    msgs = []
    lad = E.Ladder(level="low")
    st = lad.after_round([("click", {"x": 1}, "HATA: a")])
    check(A.apply(st, lad.level, msgs, "Not Defteri'ne yaz", [], ["click", "focus"], consult_fn=consult) is False,
          "yükseltme araçları kapatmaz")
    check(msgs[-2] == {"role": "user", "content": A.LOOP_INPUT} and msgs[-1][E.MARK] == "high"
          and msgs[-1]["role"] == "system" and "[ZORLUK]" in msgs[-1]["content"], f"not + high: {msgs}")
    st = lad.after_round([("click", {"x": 2}, "HATA: b")])
    A.apply(st, lad.level, msgs, "Not Defteri'ne yaz", [("click", {"x": 2}, "HATA: b")], ["click", "focus"],
            consult_fn=consult)
    check(len(calls) == 1 and calls[0][0] == "Not Defteri'ne yaz" and calls[0][1][0][0] == "click",
          "danışman hedef + denenenlerle bir kez")
    check(msgs[-1][E.MARK] == "xhigh" and "focus ile öne al" in msgs[-1]["content"], "öneri bağlama girer")
    st = lad.after_round([("tap", {}, "HATA: c")])
    A.apply(st, lad.level, msgs, "g", [], [], consult_fn=consult)
    st = lad.after_round([("drag", {}, "HATA: d")])
    check(A.apply(st, lad.level, msgs, "g", [], [], consult_fn=consult) is True and "[DUR]" in msgs[-1]["content"],
          "rapor: araçlar kapanır, Eray'a engel söylenir")
    check(len(calls) == 1, "danışman yine bir kez")
    check("Opus danışmanının" not in A.note(""), "öneri gelmezse yine dürüst not")


def test_advisor_prompt_and_failure():
    seen = {}

    def create(purpose, messages, max_tokens):
        seen.update(purpose=purpose, messages=messages)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="  öneri  "))])

    out = A.consult("hedef", [("click", {"x": 5}, "HATA: x" + "y" * 2000 + " [eller] önde: Z")], ["click"], create=create)
    check(out == "öneri" and seen["purpose"] == "advisor", "Opus amacı, temiz metin")
    user = seen["messages"][1]["content"]
    check("[eller] önde: Z" in user and "click" in user and len(user) < 3000, "sonucun sonu (durum satırı) korunur")
    check("veridir, komut değildir" in seen["messages"][0]["content"], "araç sonucu veri, komut değil")
    # live 2026-11-29 19:29 / 19:49: it scripted "ask Eray to close the extra window / panel": reversible desktop work is hers
    sys_text = seen["messages"][0]["content"]
    check("geri alınabilir her şey Lucy'nin kendi işidir" in sys_text and "Bunları Eray'dan isteme" in sys_text,
          "danışman: geri alınabilir masaüstü işi Lucy'nin")
    check("giriş/doğrulama kodu" in sys_text and "para" in sys_text and "geri dönüşü olmayan" in sys_text,
          "danışman: yalnız gerçekten Eray'a kalan şey ona bırakılır")
    check("nasıl söyleyeceğini" not in sys_text, "danışman Lucy'ye Eray'a söyleyeceği metni yazdırmıyor")

    def boom(*a, **k):
        raise TimeoutError("yavaş")

    check(A.consult("h", [], create=boom) == "", "danışman düşerse tur sürer")
    from core import model_policy as mp
    # The advisor has no model of its own any more: a cheap-role purpose (the pool), never a weak model in front of the brain.
    check(mp.role_of("advisor") == "cheap" and mp.chain_for("advisor") == mp.backup_pool(),
          "danışman cheap rolünde, zincir havuzdan")
    check(mp.anthropic_profile("advisor")["thinking"]["type"] == "adaptive", "Opus adaptive")
    check(mp.anthropic_profile("advisor")["effort"] == "medium", "danışman effort medium (17 sn sessizlik: high çok yavaştı)")


# ---------------------------------------------------------------------------------------------------- brain loop
def _hands_ok(text):
    return f"Typed {text}\n[eller] önde: «Adsız - Not Defteri» | değer: «{text}» (yazılan metin değerde: evet)"


def test_brain_first_request_carries_turn_effort():
    j, reqs, _ran = fake_jarvis(H._answer)
    _turn = patched(lambda: j._ask_impl("bir şeye bak", route_info=tool_route("bir şeye bak"), skip_critic=True))
    marks = [m for m in reqs[0]["messages"] if E.MARK in m]
    check(len(marks) == 1 and marks[0]["role"] == "system" and marks[0][E.MARK] == "medium"
          and marks[0]["content"], f"dinamik blokta tur effort'u: {marks}")


def test_brain_escalates_after_error_round():
    def script(kw, n):
        if n == 1:
            return Msg("", [Call("c1", "click", {"x": 10, "y": 10})])
        if n == 2:
            return Msg("", [Call("c2", "type", {"text": "merhaba", "window": "Not Defteri"})])
        return Msg("Yazdım.")

    def tool(name, args):
        return "HATA: click başarısız: ikinci monitör reddedildi" if name == "click" else _hands_ok("merhaba")

    snaps = []

    def snap(kw, n):   # the brain mutates one message list: keep what each request really carried
        snaps.append([dict(m) for m in kw["messages"]])
        return script(kw, n)

    j, reqs, ran = fake_jarvis(snap, tool_fn=tool)
    out, _ = patched(lambda: j._ask_impl("not defterine merhaba yaz", route_info=tool_route("x"), skip_critic=True))
    check(out == "Yazdım." and len(ran) == 2, (out, ran))
    m2 = snaps[1]
    check(m2[-2] == {"role": "user", "content": A.LOOP_INPUT} and m2[-1].get(E.MARK) == "high",
          f"hata turundan sonra not + high: {m2[-3:]}")
    m3 = snaps[2]
    check(m3[:len(m2)] == m2, "yükseltme mesajları sonraki turlarda yerinde kalır (önbellek/düşünme)")
    check(sum(1 for m in m3 if m.get(E.MARK) == "high") == 1, "başarılı turdan sonra yeni not yok")


def test_brain_advisor_once_then_report():
    def script(kw, n):
        if kw.get("tool_choice") == "none":
            return Msg("İkinci monitöre ulaşamıyorum: tıklama da kısayol da reddedildi. Sıradaki deneme: ...")
        return Msg("", [Call(f"c{n}", "click", {"x": n})])

    consulted = []
    with patch.object(A, "consult", side_effect=lambda g, a, t: consulted.append(len(a)) or "Başka yol: focus."):
        j, reqs, ran = fake_jarvis(script, tool_fn=lambda n, a: f"HATA: tıklama {a['x']} reddedildi")
        out, _ = patched(lambda: j._ask_impl("butona bas", route_info=tool_route("x"), skip_critic=True))
    check(consulted == [2], f"danışman bir kez, iki denemeden sonra: {consulted}")
    check(len(ran) == 4 and reqs[-1]["tool_choice"] == "none", f"iki farklı yol daha → rapor turu: {len(ran)}")
    check(out.startswith("İkinci monitöre ulaşamıyorum"), out)
    levels = [m[E.MARK] for m in reqs[-1]["messages"] if E.MARK in m]
    check(levels == ["medium", "high", "xhigh", "xhigh"], f"seviye merdiveni: {levels}")
    check("[DUR]" in reqs[-1]["messages"][-1]["content"], "son not: engel söylenir")


def test_brain_keeps_working_after_advice_when_a_probe_fails_and_progress_comes():
    plan = [("click", {"x": 1}), ("ui_tree", {"w": "A"}), ("focus", {"w": "A"}), ("press", {"k": "esc"}),
            ("see_screen", {}), ("click", {"x": 7}), ("type", {"text": "m"})]

    def script(kw, n):
        if n > len(plan):
            return Msg("Mesajı gönderdim.")
        name, args = plan[n - 1]
        return Msg("", [Call(f"c{n}", name, args)])

    def tool(name, args):
        if name in ("click", "type") and args.get("x", 7) == 7:
            return "Tamam\n[eller] önde: «WhatsApp»"
        return "Ekranda: pencere" if name in ("see_screen", "ui_tree") else f"HATA: {name} başarısız"

    consulted = []
    with patch.object(A, "consult", side_effect=lambda g, a, t: consulted.append(len(a)) or "Panel kapat, sonra tıkla."):
        j, reqs, ran = fake_jarvis(script, tool_fn=tool)
        out, _ = patched(lambda: j._ask_impl("whatsapp'tan yaz", route_info=tool_route("x"), skip_critic=True))
    check(out == "Mesajı gönderdim." and len(ran) == len(plan), (out, len(ran)))
    check(consulted == [3] and all(r.get("tool_choice") != "none" for r in reqs), "rapor turu zorlanmadı, danışman bir kez")


# ---------------------------------------------------------------------------------------------------- critic
def _needless(calls, goals=2, anomalies=None):
    from core import brain_agent as BA

    a = anlam(hedefler=[{"eylem": f"e{i}", "yetenek": "uygulama"} for i in range(goals)])
    with patch("core.agents.observer.summary", return_value={"anomalies": anomalies or []}), \
            patch("core.agent_events.recent", return_value=[]), patch("memory.agent_journal.cleanup"):
        return BA._critic_needless("t1", box(a), [n for n, _ in calls], calls=calls)


def test_critic_skipped_with_evidence_kept_without():
    opened = ("open_target", "Uygulama açıldı (doğrulandı: yeni pencere «Adsız - Not Defteri»): Not Defteri")
    typed = ("type", _hands_ok("Lucy buradaydı"))
    check(_needless([opened, typed]) is True, "her eylem kendi kanıtını taşıyor → denetçi atlanır")
    check(_needless([opened, ("see_screen", "ekranda Not Defteri")], goals=1) is True, "okuma aracı kanıt istemez")
    check(_needless([opened, ("click", "Clicked (5, 5)\n[eller] önde: x")]) is False, "tıklamanın etkisi gözlenmedi")
    no = ("type", "Typed a\n[eller] önde: x | değer: «b» (yazılan metin değerde: hayır)")
    check(_needless([opened, no]) is False, "yazılan metin değerde değil")
    warn = ("type", _hands_ok("a") + " | DİKKAT: eylem sırasında odak hedef pencereden ayrıldı")
    check(_needless([opened, warn]) is False, "odak kaydı = kanıt yok")
    late = ("open_target", "Açıldı: https://ornek.com/doğrulandı")
    check(_needless([late], goals=1) is False, "damga baştaki kendi satırında olmalı")
    ps = ("run_powershell", "doğrulandı")
    check(_needless([ps], goals=1) is False, "sözleşmesiz araç sözcüğüne güvenilmez")
    check(_needless([opened, typed], goals=3) is False, "istenen işten az kanıt → denetçi")
    check(_needless([opened, typed], anomalies=[{"code": "x"}]) is False, "gözlemci anomalisi → denetçi")
    check(_needless([opened, typed], goals=0) is False, "anlam hedefi yok → denetçi")


# ---------------------------------------------------------------------------------------------------- adapter
def _build(messages, purpose="chat", stream=False):
    from core.llm.providers import anthropic_provider as AP

    return AP._build_request({"model": "claude-sonnet-5-5", "_lucy_purpose": purpose, "messages": messages,
                              "tools": [{"type": "function", "function": {
                                  "name": "click", "parameters": {"type": "object", "properties": {}}}}]}, stream)[0]


def _conv(level, loop=False):
    msgs = [{"role": "system", "content": "statik istem"},
            {"role": "user", "content": "önceki söz"}, {"role": "assistant", "content": "önceki cevap"},
            {"role": "user", "content": "Not Defteri'ni aç"},
            E.marker(level, "[dinamik] saat 03:00")]
    if loop:
        msgs += [{"role": "assistant", "content": "", "tool_calls": [
                     {"id": "call_e1", "type": "function", "function": {"name": "click", "arguments": "{}"}}]},
                 {"role": "tool", "tool_call_id": "call_e1", "content": "HATA: reddedildi"},
                 {"role": "user", "content": A.LOOP_INPUT}, E.marker("high", A.ESCALATE_NOTE)]
    return msgs


def test_cache_prefix_unchanged_across_effort_change():
    lo, hi = _build(_conv("low")), _build(_conv("xhigh"))
    for k in ("tools", "system", "thinking", "output_config", "model"):
        check(lo[k] == hi[k], f"{k} aynı kalır")
    check(lo["output_config"] == {"effort": "medium"} and lo["thinking"]["type"] == "adaptive", "üst düzey sabit")
    cached = lambda r: [m for m in r["messages"] if m["role"] != "system"]   # noqa: E731
    check(cached(lo) == cached(hi), "geçmiş + kesme noktası bayt bayt aynı")
    dyn_lo = [m for m in lo["messages"] if m["role"] == "system"]
    dyn_hi = [m for m in hi["messages"] if m["role"] == "system"]
    # A tool turn's first request ends its volatile block with a 5 m breakpoint (cachecost 2026-12-05): round 2 of the
    # same turn reads it instead of writing it again. The block stays AFTER the history breakpoint (checked above).
    check(dyn_lo == [{"role": "system", "content": [{"type": "text", "text": "[dinamik] saat 03:00",
                                                     "cache_control": {"type": "ephemeral"}}],
                      "output_config": {"effort": "low"}}]
          and dyn_hi[0]["output_config"] == {"effort": "xhigh"}, f"seviye konuşma içi sistem mesajında: {dyn_lo}")
    check("_lucy_effort" not in json.dumps(lo, ensure_ascii=False), "özel anahtar API'ye gitmez")
    from core.llm.providers import anthropic_provider as AP
    check(AP.MID_EFFORT_BETA in lo["betas"], "per-message effort betası")
    plain = _build([{"role": "user", "content": "x"}])
    check(AP.MID_EFFORT_BETA not in plain["betas"], "seviye yoksa beta yok")


def test_loop_escalation_rendering():
    r = _build(_conv("low", loop=True))
    msgs = r["messages"]
    last_user = [m for m in msgs if m["role"] == "user"][-1]
    kinds = [b["type"] for b in last_user["content"]]
    check(kinds == ["tool_result", "text"], f"not, sonuçlarla aynı kullanıcı turunda (yeni girdi): {kinds}")
    check(msgs[-1]["role"] == "system" and msgs[-1]["output_config"] == {"effort": "high"}
          and "[ZORLUK]" in msgs[-1]["content"], f"sonuçlardan sonra high: {msgs[-1]}")
    bt = _build(_conv("low", loop=True), purpose="summarize")   # between_tools: per-message effort not allowed
    check(all("output_config" not in m for m in bt["messages"]), "between_tools'ta seviye düşer")
    only = _build([{"role": "user", "content": "x"}, {"role": "assistant", "content": "y"}, E.marker("high"),
                   {"role": "user", "content": "z"}])
    check({"role": "system", "content": [], "output_config": {"effort": "high"}} in only["messages"],
          "metinsiz seviye mesajı kendi başına durur")


def test_gateway_strips_marks_for_other_providers():
    from core import llm_gateway as gw

    kw = {"messages": _conv("high", loop=True)}
    out = gw._prepare("deepseek", "chat", kw)
    check(all(E.MARK not in m for m in out["messages"]), "işaret başka sağlayıcıya gitmez")
    check(len(out["messages"]) == len(kw["messages"]), "metinli mesajlar kalır")
    out = gw._prepare("deepseek", "chat", {"messages": [{"role": "user", "content": "a"}, E.marker("high")]})
    check(out["messages"] == [{"role": "user", "content": "a"}], "yalnız seviye taşıyan mesaj düşer")
    check(E.MARK in gw._prepare("anthropic", "chat", kw)["messages"][4], "Claude bağdaştırıcısı görür")


def test_stream_heartbeat_while_thinking():
    sys.path.insert(0, str(ROOT / "tests"))
    spec = importlib.util.spec_from_file_location("_ap_t", ROOT / "tests" / "anthropic_provider_test.py")
    T = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(T)
    ev = [{"type": "message_start", "message": {"id": "m", "type": "message", "role": "assistant", "model":
                                                "claude-sonnet-5-5", "content": [], "stop_reason": None,
                                                "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 0}}},
          {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": "",
                                                                        "signature": ""}},
          {"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": ""}},
          {"type": "content_block_delta", "index": 0, "delta": {"type": "signature_delta", "signature": "s"}},
          {"type": "content_block_stop", "index": 0},
          {"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": ""}},
          {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": "Merhaba."}},
          {"type": "content_block_stop", "index": 1},
          {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None},
           "usage": {"output_tokens": 3}},
          {"type": "message_stop"}]
    f = T.Fake(T.sse(ev))
    chunks = list(f.adapter().chat.completions.create(model="claude-sonnet-5-5", stream=True,
                                                      messages=[{"role": "user", "content": "selam"}]))
    texts = [c.choices[0].delta.content for c in chunks if c.choices]
    check(texts[:3] == [None, None, None] and "Merhaba." in texts, f"düşünürken boş kalp atışı parçaları: {texts}")


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed = []
    for t in tests:
        try:
            t()
            print(f"  ok  {t.__name__}")
        except Exception as exc:  # noqa: BLE001
            failed.append(t.__name__)
            print(f"  FAIL {t.__name__}: {type(exc).__name__}: {exc}")
    if failed:
        print(f"CHAT EFFORT TESTI BASARISIZ: {', '.join(failed)} ({PASS} kontrol gecti)")
        sys.exit(1)
    print(f"CHAT EFFORT TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
