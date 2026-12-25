"""Tool self-registration registry (`core/arac/kayit.py`; spec 2026-11-22-arac-kaydi-design.md §7, R1).

1. cache stability: shuffled declaration order → identical bytes; registry definitions really are the ones the brain
   sees (in place, `_gerekce` the same); the golden prefix test is in `arac_esdegerlik_test.py` (R2);
2. fail closed: malformed declarations are excluded from every schema, `etki_of` / `effects.of` are None and `red_line`
   never says `serbest` (no judge → opaque line); args fn raising → `etki_ust`;
3. duplicates: first kept, error recorded, effect = most dangerous; plugin without `x_` rejected;
4. exactly one binding gate: `red_line` spy over `_execute_tool_inner` for every registry brain tool (fake executor),
   executor runs iff `serbest`; engine path: one `ctx.gate` call, the step runner adds none; source audit of `.yurut(`;
   the ONE Eray-approved exception (2026-12-13): a play session's own window, the four input hands, keyword-only
   `oyun_penceresi` from `core/play/session.real_deps` skips the judge and pins the input instead (`tests/play_lane_test.py`);
5. plugin floor: the declared class only raises the judged class, never lowers it, never classifies alone;
6. freeze: `kaydet` / `eklenti_kaydet` / `topla(yeniden=True)` raise after `dondur()`, schemas unchanged;
7. import hygiene: `core/arac/*.py` top-level imports only `core.arac.kayit` / `__future__` / stdlib; importing the
   registry does not import `core.brain*` / `core.redline`; `topla()` < 50 ms;
8. legacy paths: `kirmizi_cizgi.v1` off → a registry-only tool asks (legacy gate) / does not run (engine);
9. channels and targets: "alt" only for tools that declare it; `hedefler` = {"*"} for unknown / undeclared mutating.

No network, no LLM: judges are fakes or None.
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import random
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config.settings  # noqa: E402,F401 — loads .env with override=True; the test env is written AFTER this

_TMP = tempfile.mkdtemp(prefix="jarvis_test_arac_kayit_")
os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or str(Path(_TMP) / "logs")
os.environ["JARVIS_TOOL_EFFECTS_FILE"] = str(Path(_TMP) / "tool_effects.json")
os.environ["JARVIS_MOVED_PATHS_FILE"] = str(Path(_TMP) / "moved_paths.json")
for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:   # numbered Deploy keys, AWS too
    os.environ.pop(_k, None)
for _k in ("JARVIS_KIRMIZI_CIZGI_V1",):
    os.environ.pop(_k, None)

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" {detail}" if detail and not cond else "")
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def _blob(x) -> str:
    return json.dumps(x, ensure_ascii=False)


def _sha(x) -> str:
    return hashlib.sha256(_blob(x).encode("utf-8")).hexdigest()


def _run_py(code: str, **env) -> str:
    e = dict(os.environ, PYTHONIOENCODING="utf-8", **env)
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                       env=e, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-800:])
    return r.stdout.strip().splitlines()[-1]


def _fake_arac(ad="fake_okur", etki="okuma", **kw):
    from core.arac.kayit import Arac

    ran = kw.pop("ran", None)

    def yurut(args, b):
        if ran is not None:
            ran.append((ad, dict(args)))
        return f"SAHTE: {ad}"

    base = dict(ad=ad, tarif=f"Sahte araç {ad}.", sema={"type": "object", "properties": {}}, yurut=yurut, etki=etki)
    base.update(kw)
    return Arac(**base)


# ---------------------------------------------------------------- 1. cache stability


def test_cache_stability() -> None:
    from core.arac import kayit

    beyanlar, hatalar = kayit._modul_beyanlari()
    check("gerçek bildirimler hatasız toplanır", not hatalar and not kayit.hatalar(), str(kayit.hatalar()))
    a = kayit._derle(list(beyanlar))
    b = kayit._derle(list(reversed(beyanlar)))
    karisik = list(beyanlar)
    random.Random(7).shuffle(karisik)
    c = kayit._derle(karisik)
    for kanal in sorted(kayit.KANALLAR):
        h = [_sha([k.tanim for k in d.kayitlar if kanal in k.arac.kanallar]) for d in (a, b, c)]
        check(f"kanal {kanal}: karışık bildirim sırası → aynı bayt", len(set(h)) == 1)
    check("iki toplama aynı", _sha([k.tanim for k in kayit.topla().kayitlar])
          == _sha([k.tanim for k in kayit._derle(kayit._modul_beyanlari()[0]).kayitlar]))
    sira = [(kayit.GRUP_SIRASI[k.arac.grup], k.arac.sira, k.arac.ad) for k in a.kayitlar]
    check("sıra (grup, sira, ad)", sira == sorted(sira))

    from core import brain_tools as bt

    bt.kur()
    # Registry definitions are the ones the brain sees (replaced by name in place), with `_gerekce` applied the same way.
    by_name = {d["function"]["name"]: d for d in [*bt.BUILTIN_TOOL_DEFINITIONS, bt.SEE_SCREEN_DEF,
                                                  *bt.EXTRA_AUTONOMOUS_DEFS]}
    gr = kayit.gruplu()
    farkli = [d["function"]["name"] for _g, d in gr
              if _blob(bt.with_gerekce([d])[0]) != _blob(by_name.get(d["function"]["name"]))]
    check("kayıt tanımı + _gerekce == beynin gördüğü tanım", not farkli, str(farkli))


def test_inplace_assembly() -> None:
    from core import brain_tools as bt

    leg_b = [{"type": "function", "function": {"name": n, "description": n, "parameters": {"type": "object"}}}
             for n in ("a1", "a2")]
    see = {"type": "function", "function": {"name": "s1", "description": "s", "parameters": {"type": "object"}}}
    leg_e = [{"type": "function", "function": {"name": "e1", "description": "e", "parameters": {"type": "object"}}}]
    yeni = [("yerlesik", {"type": "function", "function": {"name": "a2", "description": "YENI", "parameters": {}}}),
            ("yerlesik", {"type": "function", "function": {"name": "z9", "description": "", "parameters": {}}}),
            ("ekran", {"type": "function", "function": {"name": "k1", "description": "", "parameters": {}}}),
            ("eklenti", {"type": "function", "function": {"name": "x_p", "description": "", "parameters": {}}}),
            ("otonom", {"type": "function", "function": {"name": "o1", "description": "", "parameters": {}}})]
    b, s, e = bt._kayitla(leg_b, see, leg_e, list(yeni))
    check("yerinde değişir + yeni araç kovasının sonunda", [d["function"]["name"] for d in b] == ["a1", "a2", "z9"]
          and b[1]["function"]["description"] == "YENI")
    check("yeni araçlar yalnız EXTRA sonuna (verilen kayıt sırasıyla; önek değişmez)", s is see and
          [d["function"]["name"] for d in e] == ["e1", "k1", "x_p", "o1"], str([d["function"]["name"] for d in e]))


# ---------------------------------------------------------------- 2. fail closed
def test_fail_closed() -> None:
    from core.arac import kayit
    from core.arac.kayit import Olgular
    from core.redline import effects, red_line

    kotu = [
        ("bad_class", _fake_arac("bad_class", etki="cok_iyi")),
        ("bad_callable", _fake_arac("bad_callable", etki=lambda a: "okuma")),
        ("bad_schema", _fake_arac("bad_schema", sema=["type", "object"])),
        ("bad_schema_type", _fake_arac("bad_schema_type", sema={"type": "string"})),
        ("bad_family", _fake_arac("bad_family", aileler=("uydurma_aile",))),
        ("Bad-Name", _fake_arac("Bad-Name")),
        ("bad_tarif", _fake_arac("bad_tarif", tarif=lambda: 1 / 0 and "x")),
        ("bad_kanal", _fake_arac("bad_kanal", kanallar=frozenset({"her_yer"}))),
        ("x_core", _fake_arac("x_core")),
        ("lk_silme", _fake_arac("lk_silme", etki="silme", olgular=Olgular(hedef="lucy_kendi"))),
        ("lk_komut", _fake_arac("lk_komut", etki="komut", olgular=Olgular(hedef="lucy_kendi"))),
        ("lk_args", _fake_arac("lk_args", etki=lambda a: "yerel_yazma", etki_ust="silme",
                               olgular=Olgular(hedef="lucy_kendi"))),
    ]
    eklenti_kotu = [("x_kendi", _fake_arac("x_kendi", olgular=Olgular(hedef="lucy_kendi"), grup="eklenti")),
                    ("no_prefix", _fake_arac("no_prefix", grup="eklenti")),
                    ("x_aile", _fake_arac("x_aile", aileler=("dosya",), grup="eklenti"))]
    with kayit.deneme([a for _n, a in kotu], [a for _n, a in eklenti_kotu]) as d:
        check("bozuk bildirimlerin hepsi hata olarak kayıtlı", len(d.hatalar) == len(kotu) + len(eklenti_kotu),
              str(d.hatalar))
        tum = {d_["function"]["name"] for k in kayit.KANALLAR for d_ in kayit.tanimlar(k, gerekce=False)}
        for ad, _a in kotu + eklenti_kotu:
            check(f"{ad}: hiçbir şemada yok, get/etki_of/of None", ad not in tum and kayit.get(ad) is None
                  and kayit.etki_of(ad, {}) is None and effects.of(ad, {}) is None)
            k = red_line(ad, {}, {"kaynak": "eray_istegi", "istek": "dene"}, {"yargic": None})
            check(f"{ad}: red_line serbest DEĞİL (yargıçsız → opak çizgi)", k.eylem != "serbest", k.eylem)

    # a deletion always reaches the deletion handler (never `[]` from facts); lucy_kendi only for constant yerel_yazma
    with kayit.deneme([_fake_arac("yeni_sil", etki="silme", olgular=Olgular(hedef_alanlari=("path",))),
                       _fake_arac("kendi_yaz", etki="yerel_yazma", olgular=Olgular(hedef="lucy_kendi"))]) as d:
        k1 = red_line("yeni_sil", {}, {"kaynak": "eray_istegi", "istek": "sil"}, {"yargic": None})
        k2 = red_line("kendi_yaz", {}, {"kaynak": "eray_istegi", "istek": "ayarla"}, {"yargic": None})
        check("hedefsiz silme bildirimi → çizgi (hedef_yok), serbest değil",
              k1.eylem != "serbest" and "hedef_yok" in k1.kanit, str((k1.eylem, k1.kanit)))
        check("lucy_kendi + yerel_yazma → yol sahipliği yok (serbest)", k2.eylem == "serbest" and not d.hatalar,
              str((k2.eylem, d.hatalar)))
    with patch("core.arac.kayit._aile_kumesi", lambda: None), \
            kayit.deneme([_fake_arac("aileli", aileler=("dosya",)), _fake_arac("ailesiz")]) as d:
        check("aile listesi okunamazsa yüksek sesle hata + aileli araç dışarıda (sessiz değil)",
              any("schema" in h for h in d.hatalar) and kayit.get("aileli") is None
              and kayit.get("ailesiz") is not None, str(d.hatalar))

    def patlar(a):
        raise ZeroDivisionError("bozuk")

    with kayit.deneme([_fake_arac("args_raise", etki=patlar, etki_ust="silme"),
                       _fake_arac("args_junk", etki=lambda a: "uydurma", etki_ust="komut")]):
        check("args fn istisna → etki_ust", kayit.etki_of("args_raise", {"x": 1}) == "silme"
              and effects.of("args_raise") == "silme")
        check("args fn geçersiz sınıf → etki_ust", kayit.etki_of("args_junk", {}) == "komut")


# ---------------------------------------------------------------- 3. duplicates
def test_duplicates() -> None:
    from core.arac import kayit
    from core.redline import effects

    ilk = _fake_arac("dup_tool", etki="okuma", tarif="ilk")
    ikinci = _fake_arac("dup_tool", etki="silme", tarif="ikinci")
    with kayit.deneme([ilk, ikinci]) as d:
        check("yinelenen ad hata olarak kayıtlı", any("yinelenen" in h for h in d.hatalar), str(d.hatalar))
        check("ilk bildirim tutulur (tek tanım)", kayit.adlar().count("dup_tool") == 1
              and kayit.tarif("dup_tool") == "ilk")
        check("etki = ikisinin tehlikelisi", kayit.etki_of("dup_tool", {}) == "silme"
              and effects.of("dup_tool", {}) == "silme")
    with kayit.deneme([ikinci, ilk]):
        check("ters sırada da aynı etki", kayit.etki_of("dup_tool", {}) == "silme")
    # registry vs legacy (R2 window): overlap takes the more dangerous of the two
    with kayit.deneme([_fake_arac("web_search", etki="komut")]):
        check("kayıt + eski tablo → tehlikelisi (bildirilen sınıf tabandır)", effects.of("web_search") == "komut")
    with kayit.deneme([_fake_arac("read_file", etki="okuma"), _fake_arac("write_file", etki="okuma")]):
        check("kayıt eski sınıfı ZAYIFLATAMAZ", effects.of("write_file") == "yerel_yazma")


# ---------------------------------------------------------------- 4. exactly one binding gate
def _ex():
    from core.brain_exec import ToolExecutorMixin

    class Ex(ToolExecutorMixin):
        mcp_tool_names: set = set()

        def __init__(self):
            self._tool_guard_lock = threading.Lock()
            self._recent_tool_sigs = deque(maxlen=50)
            self._agent_task_id = "t-arac-kayit"
            self.legacy: list = []

        def _dispatch_legacy(self, name, arguments, question="", *, cancel_event=None):
            assert cancel_event is None or isinstance(cancel_event, threading.Event)
            self.legacy.append((name, dict(arguments or {}), question))
            return f"ESKI: {name}"

    return Ex()


def test_exactly_once() -> None:
    from core.arac import kayit
    from core.redline import Karar
    from core.turn import provenance as P

    gercek = kayit.topla()
    beyin = [k.arac for k in gercek.kayitlar if k.arac.kanallar & kayit.BEYIN_KANALLARI]
    for eylem in ("serbest", "yapma", "karantina", "ertele"):
        ran: list = []
        spy: list = []

        def fake_yurut(args, b, _ran=ran):
            _ran.append(b.question)
            return "SAHTE"

        sahte = [replace(a, yurut=fake_yurut) for a in beyin]

        def red(tool, args, yetki, ctx=None, _spy=spy, _e=eylem):
            _spy.append(tool)
            return Karar(cizgi=None if _e == "serbest" else "yikim", eylem=_e, ne="iş", neden="test")

        sorun = []
        with kayit.deneme(sahte), patch("core.redline.red_line", red), \
                patch("builtins.input", side_effect=AssertionError("konsol yok")):
            for a in sahte:
                spy.clear()
                ran.clear()
                P.begin_turn(P.eray("dene"))
                ex = _ex()
                ex._execute_tool_inner(a.ad, {}, question="q", on_approval=lambda *_: False)
                if spy != [a.ad] or len(ran) != (1 if eylem == "serbest" else 0) or ex.legacy:
                    sorun.append((a.ad, list(spy), len(ran)))
        check(f"{eylem}: her kayıt aracında red_line TAM BİR kez, yürütücü yalnız serbestte", not sorun, str(sorun[:5]))

    # onay + "hayır": one decision, nothing runs
    spy2: list = []
    ran2: list = []

    def red_onay(tool, args, yetki, ctx=None):
        spy2.append(tool)
        return Karar(cizgi="yikim", eylem="onay", ne="iş", neden="test")

    with kayit.deneme([_fake_arac("fake_sil", etki="silme", ran=ran2)]), patch("core.redline.red_line", red_onay):
        P.begin_turn(P.eray("dene"))
        _ex()._execute_tool_inner("fake_sil", {}, on_approval=lambda *_: False)
    check("onay → 'hayır': tek karar, çalışmaz", spy2 == ["fake_sil"] and not ran2, str((spy2, ran2)))

    # R2 executors are adapters to the single legacy body: same name/args/question reach `_dispatch_legacy`
    # (42 since step 5 T9 dropped the legacy run_multistep_plan)
    # (tools added after R2 with their own executor, e.g. inspect_own_code_changes, are not legacy adapters)
    ex = _ex()
    r2 = [a for a in beyin if getattr(a.yurut, "__qualname__", "").startswith("_eski.")]
    for a in r2:
        ex._dispatch_tool(a.ad, {"k": 1}, "soru")
    check("R2 beyin yürütücüleri eski gövdeye birebir gider",
          len(r2) >= 42 and ex.legacy == [(a.ad, {"k": 1}, "soru") for a in r2], str(len(r2)))

    # engine path: `_tek_karar_yurut` → ctx.gate exactly once; registry executor after the gate; external adds none
    from core.task_engine import step_runner

    gates: list = []
    ran3: list = []
    ext: list = []

    def gate(risk, name, args):
        gates.append(name)
        return True

    ctx = SimpleNamespace(tek_karar=True, gate=gate, cancel_event=None, tasinan_bekleyen=())
    red_spy: list = []
    with kayit.deneme([_fake_arac("fake_gorev", kanallar=frozenset({"gorev", "gorev_calisma_alani"}), ran=ran3)]), \
            patch("core.redline.red_line", lambda *a, **k: red_spy.append(a[0])):
        r1 = step_runner.execute_tool("fake_gorev", {"_gerekce": "x", "a": 1}, ctx, None)
        r2 = step_runner.execute_tool("dis_arac", {}, ctx, lambda n, a: ext.append(n) or "DIS")
    check("motor: kayıt aracı kapıdan bir kez geçer, sonra yürür (_gerekce araca gitmez)",
          gates[:1] == ["fake_gorev"] and ran3 == [("fake_gorev", {"a": 1})] and r1 == "SAHTE: fake_gorev")
    check("motor: dış araç tek kapı + ham dağıtım (ikinci karar yok)",
          gates == ["fake_gorev", "dis_arac"] and ext == ["dis_arac"] and r2 == "DIS" and not red_spy)
    gates.clear()
    with kayit.deneme([_fake_arac("fake_gorev2", kanallar=frozenset({"gorev"}), ran=ran3)]):
        ok_ctx = SimpleNamespace(tek_karar=True, gate=lambda *a: False, cancel_event=None, tasinan_bekleyen=())
        r3 = step_runner.execute_tool("fake_gorev2", {}, ok_ctx, None)
        from core.tool_registry import REGISTRY

        dis = REGISTRY.get("fake_gorev2") is None
    check("motor: kapı reddi → yürütücü çalışmaz", "onay vermedi" in r3 and len(ran3) == 1, r3)
    check("REGISTRY.get yalnız çalışma alanına hapsedilmiş araç (T4: gorev-yalnız araç dış sayılır)", dis)

    # source audit: `.yurut(` only in the three gated call sites (the third: her life loop's `el`, behind `red_line`)
    izinli = {("core/brain_exec.py", "_dispatch_tool"), ("core/task_engine/step_runner.py", "_tek_karar_yurut"),
              ("core/mind/self_act.py", "_el")}
    bulunan = set()
    for p in ROOT.rglob("*.py"):
        rel = p.relative_to(ROOT).as_posix()
        if rel.split("/")[0] in ("tests", "data", "logs", "model", "backups", "node_modules", ".venv", "frontend") \
                or "/." in "/" + rel:
            continue
        try:
            tree = ast.parse(p.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError, OSError):
            continue
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for n in ast.walk(fn):
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "yurut":
                    bulunan.add((rel, fn.name))
        mod_level = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                     and n.func.attr == "yurut"]
        if mod_level and not any(r == rel for r, _f in bulunan):
            bulunan.add((rel, "<modül>"))
    # nested functions report their outer function too; keep only the innermost names we allow
    check("kaynak denetimi: `.yurut(` yalnız üç kapılı çağrı yerinde", {b for b in bulunan if b not in izinli}
          == set() and izinli <= bulunan, str(sorted(bulunan)))


# ---------------------------------------------------------------- 5. plugin floor
def test_plugin_floor() -> None:
    from core.arac import kayit
    from core.redline import effects, red_line

    with kayit.deneme(eklenti=[_fake_arac("x_okur", etki="okuma", grup="eklenti"),
                               _fake_arac("x_komut", etki="komut", grup="eklenti")]):
        check("eklenti aracı effects.of'ta bilinmez (yargıca gider)", effects.of("x_okur") is None
              and "x_okur" not in effects.known_tools())
        check("bildirilen sınıf tek başına sınıflamaz (yargıç yok → None)",
              effects.declared_floor("x_okur", {}, None) is None)
        check("yargıç 'silme' der, eklenti 'okuma' bildirir → silme",
              effects.declared_floor("x_okur", {}, "silme") == "silme")
        check("yargıç 'okuma' der, eklenti 'komut' bildirir → komut (taban)",
              effects.declared_floor("x_komut", {}, "okuma") == "komut")
        k = red_line("x_okur", {}, {"kaynak": "eray_istegi", "istek": "dene"}, {"yargic": None})
        check("eklenti + yargıç yok → serbest değil", k.eylem != "serbest", k.eylem)
        from core.brain_exec import ToolExecutorMixin

        t = ToolExecutorMixin._arac_tanimi(SimpleNamespace(mcp_tool_names=set(), available_tools=[]), "x_okur")
        check("eklenti tanımı yargıca modelin gördüğüyle aynı (ipuclari yok)",
              t == {"ad": "x_okur", "tarif": "Sahte araç x_okur.", "sema": {"type": "object", "properties": {}},
                    "ipuclari": None}, str(t))
        check("eklenti CORE_TOOLS / aileye giremez", "x_okur" not in kayit.cekirdek_araclar()
              and "x_okur" not in kayit.cekirdek_adlari())
    check("eklenti olmayan araçta taban değişmez", effects.declared_floor("mcp_aracı", {}, "okuma") == "okuma")


# ---------------------------------------------------------------- 6. freeze
def test_freeze() -> None:
    from core.arac import kayit

    onceki = kayit.donuk()
    with kayit.deneme([_fake_arac("freeze_a")]):
        once = _blob(kayit.tanimlar("beyin", gerekce=False))
        kayit.dondur()
        hatalar = []
        for fn, arg in ((kayit.kaydet, _fake_arac("freeze_b")),
                        (kayit.eklenti_kaydet, _fake_arac("x_terfi", grup="eklenti"))):
            try:
                fn(arg)
                hatalar.append(fn.__name__)
            except kayit.KayitDondu:
                pass
        try:
            kayit.topla(yeniden=True)
            hatalar.append("topla")
        except kayit.KayitDondu:
            pass
        check("dondur() sonrası kaydet/eklenti_kaydet/topla(yeniden) hata verir", not hatalar, str(hatalar))
        check("oturum ortası terfi sonrası tanımlar aynı", _blob(kayit.tanimlar("beyin", gerekce=False)) == once
              and kayit.get("x_terfi") is None)
    check("deneme sonrası donma durumu geri gelir", kayit.donuk() == onceki)
    with kayit.deneme([]):
        kayit.kaydet(_fake_arac("pre_freeze"))
        check("dondur() öncesi kaydet eklenir", kayit.get("pre_freeze") is not None)


# ---------------------------------------------------------------- 7. import hygiene
def test_import_hygiene() -> None:
    std = set(sys.stdlib_module_names)
    kotu = []
    for p in sorted((ROOT / "core" / "arac").glob("*.py")):
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for n in tree.body:
            mods = []
            if isinstance(n, ast.Import):
                mods = [a.name for a in n.names]
            elif isinstance(n, ast.ImportFrom):
                mods = [n.module or ""]
            for m in mods:
                if m not in ("core.arac.kayit", "__future__") and m.split(".")[0] not in std:
                    kotu.append(f"{p.name}: {m}")
    check("core/arac/*.py üst düzeyde yalnız kayit/__future__/stdlib içe aktarır", not kotu, str(kotu))
    try:
        out = _run_py("import sys, core.arac.kayit\n"
                      "print([m for m in sys.modules if m.startswith(('core.brain', 'core.redline'))])")
    except (RuntimeError, subprocess.TimeoutExpired) as exc:
        out = f"HATA {exc}"
    check("import core.arac.kayit → core.brain*/core.redline yüklenmez", out == "[]", out)
    from core.arac import kayit

    kayit.topla()
    t = time.perf_counter()
    kayit._derle(kayit._modul_beyanlari()[0])   # = topla() work (the real registry may already be frozen)
    ms = (time.perf_counter() - t) * 1000
    check("topla() < 50 ms", ms < 50, f"{ms:.1f} ms")


# ---------------------------------------------------------------- 8. legacy paths
def test_legacy_paths() -> None:
    from core.arac import kayit
    from core.task_engine import step_runner
    from core.tool_registry import REGISTRY

    with kayit.deneme([_fake_arac("yeni_arac", etki="okuma")]):
        os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = "0"
        try:
            check("kirmizi_cizgi.v1 kapalı (eski kapı): kayıt-yalnız araç onay ister",
                  _ex()._needs_approval("yeni_arac", {}) is True)
        finally:
            os.environ.pop("JARVIS_KIRMIZI_CIZGI_V1", None)
    with kayit.deneme([_fake_arac("gorev_yeni", kanallar=frozenset({"gorev", "gorev_calisma_alani"}))]):
        spec = REGISTRY.get("gorev_yeni")
        r = step_runner.execute_tool("gorev_yeni", {}, SimpleNamespace(tek_karar=False, gate=lambda *a: True), None)
        check("eski motor yolu: kayıt-yalnız araç risk R2 (onaylı) ve çalışmaz (fail-closed)",
              spec is not None and spec.risk({}, None) == "R2" and r.startswith("HATA"), r)


# ---------------------------------------------------------------- 9. channels and targets
def test_channels_targets() -> None:
    from core.arac import kayit
    from core.arac.kayit import Olgular

    gercek = kayit.topla()
    alt = {k.arac.ad for k in gercek.kayitlar if "alt" in k.arac.kanallar}
    check("alt-ajan kanalı yalnız bildiren okuma araçlarını içerir (T7b readers + MM4 web/tarayici/dosya readers)",
          alt == {"web_read", "web_research", "browser_read", "web_search", "youtube_find", "browser_state",
                  "list_dir", "search_files", "read_file"}
          and all(k.arac.etki == "okuma" for k in gercek.kayitlar if k.arac.ad in alt), str(alt))
    with kayit.deneme([_fake_arac("alt_okur", kanallar=frozenset({"beyin", "alt"})), _fake_arac("yalniz_beyin"),
                       _fake_arac("yazar", etki="yerel_yazma",
                                  olgular=Olgular(hedef_alanlari=("path",), okuma_alanlari=("kaynak",))),
                       _fake_arac("bilinmez_yazar", etki="komut")]):
        check("'alt' kanalı yalnız bildirenleri içerir", kayit.adlar("alt") == ("alt_okur",))
        check("okuma aracının hedefi yok", kayit.hedefler("alt_okur", {}) == frozenset())
        check("bildirilen hedef/okuma alanları okunur",
              kayit.hedefler("yazar", {"path": "a.txt"}) == frozenset({"a.txt"})
              and kayit.okunanlar("yazar", {"kaynak": "b.txt"}) == frozenset({"b.txt"}))
        check("boş hedef / bildirilmemiş değiştiren / bilinmeyen araç → {'*'}",
              kayit.hedefler("yazar", {}) == {"*"} and kayit.hedefler("bilinmez_yazar", {"x": 1}) == {"*"}
              and kayit.hedefler("hic_yok", {}) == {"*"})


def main() -> int:
    for fn in (test_cache_stability, test_inplace_assembly, test_fail_closed, test_duplicates, test_exactly_once,
               test_plugin_floor, test_freeze, test_import_hygiene, test_legacy_paths,
               test_channels_targets):
        try:
            fn()
        except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError, IndexError, StopIteration,
                RuntimeError, AssertionError) as exc:
            import traceback

            traceback.print_exc()
            check(f"{fn.__name__} çöktü", False, f"{type(exc).__name__}: {exc}")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    for line in RESULTS:
        print(line)
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} geçti")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
