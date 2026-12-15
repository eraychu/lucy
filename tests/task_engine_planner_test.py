"""ADR-041 S2 — ortam yoklaması ve planlayıcı (sahte modelle; ağ yok)."""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


GOOD = {
    "understanding": "İki kişilik, ekranda oynanan basit satranç.",
    "assumptions": ["İki kişi aynı bilgisayarda oynar", "Rok ve geçerken alma sonraya"],
    "blocking_questions": [],
    "methods": [{"name": "Python + pygame", "pro": "pygame kurulu, hata çıktısı okunur", "con": "pencere gerekir"},
                {"name": "HTML + JS", "pro": "tarayıcıda açılır", "con": "hata okumak zor"}],
    "chosen": {"name": "Python + pygame", "why": "kurulu ve hatalar terminalde görünür"},
    "success_criteria": [{"kind": "py_compiles", "params": {}, "desc": "kod derleniyor"},
                         {"kind": "process_survives", "params": {"cmd": ["python", "main.py"], "secs": 5,
                                                                 "env": {"SDL_VIDEODRIVER": "dummy"}}}],
    "steps": [
        {"title": "Tahta ve taşlar", "intent": "main.py içinde 8x8 tahta çiz", "tool_hints": ["proje_yaz"],
         "checks": [{"kind": "file_exists", "params": {"path": "main.py"}}]},
        {"title": "Hamle kuralları", "intent": "kurallar.py'de geçerli hamleler", "tool_hints": ["proje_yaz"],
         "checks": [{"kind": "py_compiles", "params": {"glob": "*.py"}}]},
        {"title": "VS Code'da aç", "intent": "projeyi VS Code'da aç", "tool_hints": ["proje_editorde_ac"],
         "checks": [{"kind": "window_title", "params": {"contains": "satranc"}}]},
    ],
}


def env_probe():
    from core.task_engine import env_probe as E

    env = E.probe(refresh=True)
    check(env.python.startswith("3.") and env.python_exe, "Python bilgisi")
    check(set(E.PACKAGES) <= set(env.packages) and env.packages.get("pygame") in (True, False), "paket yoklaması")
    check({"code", "node", "git"} <= set(env.tools), "araç yoklaması")
    s = env.summary()
    check("Python" in s and "code" in s and "Klasörler" in s, "planlayıcı özeti")
    check(E.probe() is env, "önbellek")


def planning():
    from core.task_engine import planner as P
    from core.task_engine.mission import Mission, Step

    calls = []

    def llm_seq(*answers):
        it = iter(answers)

        def llm(messages):
            calls.append(messages)
            return next(it)
        return llm

    r = P.make_plan("basit bir satranç oyunu yap", env_text="- Python 3.12; pygame var", tools_text="proje_yaz",
                    llm=llm_seq(json.dumps(GOOD, ensure_ascii=False)))
    check(r.plan is not None and r.calls == 1 and not r.error, f"geçerli plan tek çağrı: {r.error}")
    user = calls[-1][-1]["content"]
    check("pygame var" in user and "DOĞRULAYICILAR" in user and "process_survives" in user,
          "planlayıcı gerçek ortamı ve doğrulayıcıları görür")
    r = P.make_plan("x", env_text="-", tools_text="-", llm=llm_seq("```json\n" + json.dumps(GOOD) + "\n```"))
    check(r.plan is not None, "kod bloğuna sarılı JSON okunur")
    bad = dict(GOOD, success_criteria=[])
    r = P.make_plan("x", env_text="-", tools_text="-", llm=llm_seq("bu bir plan değil", json.dumps(GOOD)))
    check(r.plan is not None and r.calls == 2, "bozuk cevap bir kez onarılır")
    check("geçersiz" in calls[-1][-1]["content"], "onarım isteği hataları söyler")
    r = P.make_plan("x", env_text="-", tools_text="-", llm=llm_seq(json.dumps(bad), json.dumps(bad), json.dumps(bad)))
    check(r.plan is None and "success_criteria" in r.error and r.calls == 3, f"ölçütsüz plan reddedilir: {r.error}")
    # Re-ask loop: schema errors are fed back, the model fixes its own output (fake model, no network).
    r = P.make_plan("x", env_text="-", tools_text="-", llm=llm_seq(json.dumps(bad), json.dumps(GOOD)))
    check(r.plan is not None and r.calls == 2, "geçersiz şema bir kez düzeltilir")
    check("success_criteria" in calls[-1][-1]["content"], "düzeltme isteği şema hatasını söyler")
    r = P.make_plan("x", env_text="-", tools_text="-", llm=llm_seq("düz yazı", json.dumps(bad), json.dumps(GOOD)))
    check(r.plan is not None and r.calls == 3, "önce düz yazı, sonra şema hatası, sonra geçerli plan")
    r = P.make_plan("x", env_text="-", tools_text="-", llm=llm_seq("{\"understanding\": \"yarım", json.dumps(GOOD)))
    check(r.plan is not None and "yarım kalmış" in calls[-1][-1]["content"], "kesik JSON adlandırılır ve yeniden istenir")
    r = P.make_plan("x", env_text="-", tools_text="-", llm=llm_seq("a", "b", "c"))
    check(r.plan is None and r.calls == 3 and "JSON nesnesi yok" in r.error and "3 denemede" in r.error,
          f"kalıcı çöp: açıklayıcı hata: {r.error}")
    errs = P.validate(dict(GOOD, steps=[{"title": "a", "intent": "b", "checks": [{"kind": "uydur"}]}]))
    check(any("bilinmeyen doğrulayıcı" in e for e in errs), "bilinmeyen doğrulayıcı yakalanır")
    errs = P.validate(dict(GOOD, steps=[{"title": "a", "intent": "b",
                                         "checks": [{"kind": "file_exists", "params": {"yol": "x"}}]}]))
    check(any("parametreleri hatalı" in e for e in errs), "yanlış parametre yakalanır")
    check(any("en az bir kontrol" in e for e in P.validate(dict(GOOD, steps=[{"title": "a", "intent": "b"}]))),
          "kontrolsüz adım reddedilir")
    msgs = P.build_messages("x", env_text="-", tools_text="-", notes=("tahta kenarında harfler",),
                            replan_context="adım 2 derlenmedi")
    check("ERAY'IN EK İSTEKLERİ" in msgs[-1]["content"] and "YENİDEN PLAN" in msgs[-1]["content"],
          "notlar ve başarısızlık bağlamı plana girer")

    m = Mission(id="M1", goal="satranç")
    P.apply_plan(m, GOOD)
    check(len(m.steps) == 3 and m.cursor == 0 and m.method["chosen"] == "Python + pygame", "plan göreve yazılır")
    check(len(m.method["alternatives"]) == 2 and m.assumptions and not m.open_questions,
          "yöntem seçenekleri ve varsayımlar; engelleyici soru yok")
    check(m.steps[1].checks[0].kind == "py_compiles" and len(m.success_criteria) == 2, "kontroller Check nesnesi")
    m.steps[0].status = "doğrulandı"
    re_plan = dict(GOOD, steps=[{"title": "Kurallar (tkinter ile)", "intent": "yeniden", "checks": GOOD["steps"][1]["checks"]}])
    P.apply_plan(m, re_plan, keep_done=True)
    check([s.title for s in m.steps] == ["Tahta ve taşlar", "Kurallar (tkinter ile)"] and m.cursor == 1
          and [s.idx for s in m.steps] == [0, 1], "yeniden planda doğrulanmış adım korunur, kalan değişir")
    check(isinstance(m.steps[0], Step), "adım tipi korunur")
    m2 = Mission(id="M2", goal="site")
    P.apply_plan(m2, dict(GOOD, blocking_questions=["Hangi renk?"]))
    check(m2.open_questions == ["Hangi renk?"], "engelleyici soru ayrı tutulur")


def roles():
    from core import model_policy

    # Model-switch design: mission purposes are role "cheap" -> the backup pool (cheap model first), no per-purpose Opus/Sonnet.
    chain = model_policy.chain_for("mission_planner")
    check(model_policy.role_of("mission_planner") == "cheap" and chain[0] == model_policy.cheap_pairs()[0],
          "planlayıcı cheap model ile başlar (purpose tablosu yok)")
    deep = model_policy.chain_for("mission_planner_deep")
    check(deep and deep[0] == model_policy.cheap_pairs()[0], "derin planlayıcı da aynı havuzdan (Opus seçimi kalktı)")
    check(not any("8b" in (m or "").lower() for _, m in chain), "planlayıcı zincirinde zayıf 8b model yok")
    check(len(model_policy.chain_for("mission_worker")) >= 2, "işçi rolü yedekli")


def main():
    env_probe()
    planning()
    roles()
    print(f"GOREV MOTORU S2 TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
