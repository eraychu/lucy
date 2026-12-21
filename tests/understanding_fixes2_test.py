"""Hata avı tur 2 düzeltmeleri (2026-11-20, liste Y2): anlama katmanı + konuşma yolu + beyin.

Ağ yok: model çıktısı elle yazılmış JSON, istemci/akış sahte; API anahtarları `config.settings` yüklendikten SONRA
temizlenir. Her blok bir bulgunun regresyon testidir:
1 tekrarlanan söz, ilk duyuşta uygulanmamış değişikliği yine uygular · 2 netleştirme cevabı cevaplanan işi günceller
(en yeni açık işi değil) · 3 spekülatif akış hata verse de söz geçmişe yazılır · 4 bekleyen soruya ilgi zorunlu
`ilgili` alanından (sözün "ilgisiz" diye başlaması cevabı atmaz) · 5 öz-farkındalık görme etiketi gerçek görme yolunu
söyler · D-3 yalnız etiketten oluşan cevap ("[ifade: sakin]") boş sözdür.
"""
import importlib.util
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="und_fix2_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP))
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")
os.environ.setdefault("JARVIS_RAPPORT_FILE", str(TMP / "rapport.json"))
os.environ.setdefault("JARVIS_LUCY_STATE_FILE", str(TMP / "lucy_state.json"))

import config.settings  # noqa: E402,F401 — .env'i override=True ile yükler; anahtarlar SONRA temizlenir

for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:   # numbered Deploy keys, AWS too
    os.environ.pop(_k, None)

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def A(**over):
    from core.understanding.schema import parse

    base = {"kime": "lucy", "anlam": "Eray bir şey söylüyor", "guven": 0.9, "cevap_gerekir": True,
            "bekleyen_sorular": [], "durum_degisikligi": [], "hedefler": [], "hizli_eylem": []}
    base.update(over)
    a = parse(json.dumps(base, ensure_ascii=False))
    assert a is not None, f"geçersiz test anlamı: {over}"
    return a


def _fresh():
    from core.mind import commitments as C
    from core.mind import pending as P

    C.reset_for_tests(str(TMP / f"c_{time.monotonic_ns()}.json"))
    P.reset_for_tests()
    return C, P


def _lane_helpers():
    """Beyin sahte kurulumu understanding_lane_test'ten (tek kaynak); `tests` paket adına güvenmeden yüklenir."""
    spec = importlib.util.spec_from_file_location("_lane_t", ROOT / "tests" / "understanding_lane_test.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------- 1: tekrarlanan söz

def y1_repeat_applies_unapplied():
    from mind import turn_control as D   # Task 0: anlama kapısı dialog_loop'tan ayrıştı

    D._APPLIED.update(text="", at=0.0, done=[], keys=[])
    calls = []
    # Sahte uygulama: vazgec gerçekten bir iş kapatmış gibi döner (tur 6 #6: iş kapanmadıysa uygulandı sayılmaz).
    with patch("soul.self_control.apply_change", side_effect=lambda ch, t: calls.append(ch.tur) or {
            "kind": ch.tur, **({"closed": "eski iş"} if ch.tur == "vazgec" else {})}):
        first = D._apply_changes(A(guven=0.5, durum_degisikligi=[{"tur": "sessizlik"}]), "Sus.")
        check(first == [] and calls == [], f"emin olunmayan ilk duyuş hiçbir şey uygulamaz: {first} {calls}")
        second = D._apply_changes(A(guven=0.9, durum_degisikligi=[{"tur": "sessizlik"}]), "Sus.")
        check(calls == ["sessizlik"] and second == ["sessizlik"],
              f"Eray tekrar edince (emin) sessizlik uygulanır: {second} {calls}")
        third = D._apply_changes(A(guven=0.9, durum_degisikligi=[{"tur": "sessizlik"}]), "Sus.")
        check(calls == ["sessizlik"] and third == ["sessizlik"], f"uygulanmış değişiklik ikinci kez uygulanmaz: {calls}")
        D._APPLIED.update(text="", at=0.0, done=[], keys=[])
        calls.clear()
        D._apply_changes(A(durum_degisikligi=[{"tur": "vazgec"}]), "onu bırak, sus")
        both = D._apply_changes(A(durum_degisikligi=[{"tur": "vazgec"}, {"tur": "sessizlik"}]), "onu bırak, sus")
        check(calls == ["vazgec", "sessizlik"] and both == ["vazgec (eski iş)", "sessizlik"],
              f"yalnız henüz uygulanmamış tür uygulanır, ilk uygulananlar korunur: {calls} {both}")
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])


def r3_1_two_ricas_one_utterance():
    """Tur 3 #1: aynı sözde aynı türden iki değişiklik (iki rica) ilk duyuşta ikisi de uygulanır; tekrar edilen sözde
    yalnız henüz uygulanmamış olan (aynı tür, başka davranış) uygulanır."""
    from mind import turn_control as D   # Task 0: anlama kapısı dialog_loop'tan ayrıştı

    D._APPLIED.update(text="", at=0.0, done=[], keys=[])
    calls = []
    ricas = [{"tur": "rica", "davranis": "yorum", "yon": "azalt"},
             {"tur": "rica", "davranis": "seslenme", "yon": "artir"}]
    with patch("soul.self_control.apply_change",
               side_effect=lambda ch, t: calls.append((ch.tur, ch.davranis, ch.yon)) or {"kind": ch.tur}):
        soz = "oyunda yorum yapma ama bana seslenebilirsin"
        got = D._apply_changes(A(durum_degisikligi=ricas), soz)
        check(calls == [("rica", "yorum", "azalt"), ("rica", "seslenme", "artir")] and len(got) == 2,
              f"#1: tek sözdeki iki rica da uygulanır: {calls} {got}")
        D._apply_changes(A(durum_degisikligi=ricas), soz)
        check(len(calls) == 2, f"#1: aynı söz tekrar anlaşılınca uygulanmış ricalar yeniden uygulanmaz: {calls}")

        D._APPLIED.update(text="", at=0.0, done=[], keys=[])
        calls.clear()
        soz = "yorum yapma, seslenebilirsin"
        D._apply_changes(A(durum_degisikligi=ricas[:1]), soz)
        again = D._apply_changes(A(durum_degisikligi=ricas), soz)
        check(calls == [("rica", "yorum", "azalt"), ("rica", "seslenme", "artir")] and len(again) == 2,
              f"#1: tekrarda aynı türün başka ricası atlanmaz: {calls} {again}")
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])


# ---------------------------------------------------------------- 2: netleştirme cevabı doğru işe

def y2_followup_targets_answered_item():
    """Netleştirme cevabı cevaplanan işi günceller (en yeni açık işi değil). Tur 7: iş kimliği plandan taşınır; kimliksiz
    (eski) kayıt hiçbir zaman "devam" sayılmaz."""
    from core.turn.lane import turn_plan

    C, P = _fresh()
    now = time.time()
    x = C.on_turn_done("rapor dosyasını sil", "Hangi rapor dosyası?", ["empty"], lane="tool", now=now - 60)
    C.on_turn_done("chrome'u güncelle", "Güncelleyemedim, hata verdi.", ["error"], lane="tool", now=now - 30)
    a = A(anlam="masaüstündeki rapor", bekleyen_sorular=[{"soru_id": x["soru_id"], "ilgili": True,
                                                          "eray_ne_diyor": "masaüstündeki"}])
    p = turn_plan(a)
    check(p.lane == "tool" and p.continuing and "rapor dosyasını sil" in p.query and p.job_id == x["id"],
          f"plan X'in devamı (kimliğiyle): {p}")
    C.begin("masaüstündeki", task_id="tur-y2", job_id=p.job_id, now=now - 5)
    done = C.on_turn_done("masaüstündeki", "Sildim, geri dönüşüm kutusunda.", ["ok"], task_id="tur-y2", now=now)
    ledger = {it["goal"]: it["status"] for it in C._ITEMS}
    check(done["goal"] == "rapor dosyasını sil" and ledger["rapor dosyasını sil"] == "yapıldı",
          f"cevaplanan iş güncellenir: {ledger}")
    check(ledger["chrome'u güncelle"] == "başarısız" and len(ledger) == 2, f"ilgisiz başarısız iş 'yapıldı' olmaz: {ledger}")


# ---------------------------------------------------------------- 3: spekülatif akış hatası

def y3_speculative_error_commits_user():
    L = _lane_helpers()
    from core.mind import commitments as C

    _fresh()
    b = L.box(ready=False)

    def boom_after_understood(messages, gate, cancel_event, pull=None):
        b["anlam"] = A(guven=0.9)   # anlama hazır: söz Lucy'ye (kapı bunu çözer, sonra yazar)
        b["ev"].set()
        raise RuntimeError("sağlayıcı düştü")

    j = L._fake_jarvis(boom_after_understood, [])
    err = []

    def run():
        try:
            j.ask("Bugün çok yoruldum", on_sentence=lambda s: None, voice_mode=True, anlam_box=b,
                  on_lane=lambda lane: True)
        except RuntimeError as exc:
            err.append(exc)

    with patch.object(C, "on_turn_done"):
        _out, save = L._patched(run)
    users = [c for c in save.call_args_list if c.args and c.args[0] == "user"]
    check(err, "hata çağırana yine iletilir (dialog_loop 'bir hata oluştu' der)")
    check(len(users) == 1 and j._learn_queue.qsize() == 1,
          f"Lucy'ye söylenen söz kaybolmaz (geçmiş + öğrenme): {users} q={j._learn_queue.qsize()}")

    # Kapı sözü başkasına sayıp iptal ettiyse ve sonra hata çıktıysa yazılmaz.
    b2 = L.box(ready=False)

    def cancelled_then_boom(messages, gate, cancel_event, pull=None):
        b2["anlam"] = A(kime="baska", guven=0.9)
        b2["ev"].set()
        gate("Kime diyorsun?")
        raise RuntimeError("sağlayıcı düştü")

    j = L._fake_jarvis(cancelled_then_boom, [])

    def run2():
        try:
            j.ask("telefonda konuşuyorum", on_sentence=lambda s: None, voice_mode=True, anlam_box=b2,
                  on_lane=lambda lane: False)
        except RuntimeError:
            pass

    with patch.object(C, "on_turn_done"):
        _out, save = L._patched(run2)
    users = [c for c in save.call_args_list if c.args and c.args[0] == "user"]
    check(not users and j._learn_queue.empty(), f"iptal edilmiş söz hata olsa da yazılmaz: {users}")


def r3_4_error_before_gate_decided():
    """Tur 3 #4: akış, kapı sözün kime olduğunu öğrenmeden hata verirse önce kapı (süresiyle sınırlı) çözülür; söz
    başkasınaysa yazılmaz, Lucy'yeyse yazılır, anlam süresinde hiç gelmezse sohbet yolundaki gibi Lucy'ye sayılır."""
    import threading

    from core.turn.lane import LaneGate, commit_on_error

    def run(anlam, late=0.05, deadline=2.0, on_final=lambda lane: True):
        box = {"ev": threading.Event(), "anlam": None}
        if anlam is not None:
            def arrive():
                time.sleep(late)
                box["anlam"] = anlam
                box["ev"].set()
            threading.Thread(target=arrive, daemon=True).start()
        gate = LaneGate(lambda s: None, box, deadline=time.monotonic() + deadline,
                        plan_fn=lambda a: None, on_final=on_final)
        committed = []
        try:
            with commit_on_error(gate, lambda: committed.append("user")):
                raise ConnectionError("ağ düştü")   # ilk cümleden önce, kapı henüz karar vermemişken
        except ConnectionError:
            pass
        return committed, gate

    committed, gate = run(A(kime="baska", anlam="Eray annesine sesleniyor", guven=0.9))
    check(committed == [], f"#4: başkasına söylenen söz sağlayıcı hatasında da yazılmaz: {committed}")
    check(gate._box["ev"].is_set(), "#4: hata yolunda anlam beklendi (kapının süresiyle sınırlı)")
    committed, _ = run(A(kime="lucy", guven=0.9))
    check(committed == ["user"], f"#4: Lucy'ye söylenen söz hata olsa da yazılır: {committed}")
    committed, _ = run(A(kime="lucy", guven=0.9), on_final=lambda lane: False)
    check(committed == [], f"#4: dinleyici turu iptal ettiyse yazılmaz: {committed}")
    t0 = time.monotonic()
    committed, _ = run(None, deadline=0.2)
    check(committed == ["user"] and time.monotonic() - t0 < 2.0,
          f"#4: anlam süresinde gelmezse (sohbet yolundaki gibi) Lucy'ye sayılır, bekleme süreyle sınırlı: {committed}")


def r4_1_error_path_runs_no_plan():
    """Tur 4 #1: hata yolu söze yalnız `kime` + iptal ile karar verir; tur planı (`turn_plan` →
    `commitments.followup_for`) ÇALIŞMAZ. Başarısız tur Eray'ın netleştirme cevabını tüketmez (soru açık kalır, tekrar
    edince iş sürer); plan hata verse de Lucy'ye söylenen söz yazılır."""
    import threading

    from core.turn.lane import LaneGate, commit_on_error, turn_plan

    def run(anlam, plan_fn, on_final=lambda lane: True):
        box = {"ev": threading.Event(), "anlam": None}

        def arrive():
            time.sleep(0.05)
            box["anlam"] = anlam
            box["ev"].set()
        threading.Thread(target=arrive, daemon=True).start()
        gate = LaneGate(lambda s: None, box, deadline=time.monotonic() + 2.0, plan_fn=plan_fn, on_final=on_final)
        committed = []
        try:
            with commit_on_error(gate, lambda: committed.append("user")):
                raise ConnectionError("sağlayıcı ilk cümleden önce düştü")
        except ConnectionError:
            pass
        return committed, gate

    # Senaryo A: Lucy "hangi rapor?" diye sordu; Eray cevapladı; tur ilk cümleden önce düştü.
    C, P = _fresh()
    x = C.on_turn_done("raporu sil", "Hangi rapor?", ["empty"], lane="tool")
    qid = x["soru_id"]
    cevap = A(anlam="masaüstündeki rapor", bekleyen_sorular=[{"soru_id": qid, "ilgili": True,
                                                              "eray_ne_diyor": "masaüstündeki"}])
    planned = []
    committed, _gate = run(cevap, lambda a: planned.append(a) or turn_plan(a))
    check(committed == ["user"], f"r4#1: Lucy'ye söylenen söz hata yolunda yazılır: {committed}")
    check(planned == [], f"r4#1: hata yolunda tur planı çalışmaz (yan etki yok): {len(planned)}")
    check(P.get(qid).status == "acik", f"r4#1: başarısız tur netleştirme sorusunu kapatmaz: {P.get(qid).status}")
    check(not any(it.get("followup_at") for it in C._ITEMS), f"r4#1: defter işareti konmaz: {C._ITEMS}")
    p = turn_plan(cevap)
    check(p is not None and p.continuing and "raporu sil" in p.query,
          f"r4#1: Eray tekrar edince tur işin devamı olarak planlanır: {p}")

    # Senaryo B: plan hata verir; anlam kime=lucy, tur iptal edilmedi → söz yine yazılır.
    def boom(_a):
        raise RuntimeError("defter arızası")

    committed, _gate = run(A(kime="lucy", guven=0.9), boom)
    check(committed == ["user"], f"r4#1: plan hata verse de Lucy'ye söylenen söz yazılır: {committed}")
    committed, _gate = run(A(kime="baska", guven=0.9), boom)
    check(committed == [], f"r4#1: başkasına söylenen söz yazılmaz: {committed}")
    committed, gate = run(A(kime="lucy", guven=0.9), boom, on_final=lambda lane: False)
    check(committed == [] and gate.cancelled, f"r4#1: dinleyici turu iptal ettiyse yazılmaz: {committed}")


def _jobs(*specs, now=None):
    """Görev defterine açık işler (eskiden yeniye) yazar; (defter, {hedef: is_id}, now)."""
    C, _P = _fresh()
    now = time.time() if now is None else now
    ids = {}
    for i, (goal, ans, st) in enumerate(specs):
        item = C.on_turn_done(goal, ans, st, lane="tool", now=now - 300 + i * 60)
        ids[goal] = item["id"]
    return C, ids, now


def _ledger(C):
    return {it["goal"]: it["status"] for it in C._ITEMS}


def _V(*ids_or_none, ayrinti=""):
    """`vazgec` değişiklikleri (is_id'li ya da None) içeren anlam."""
    ch = []
    for x in ids_or_none:
        d = {"tur": "vazgec", "ayrinti": ayrinti}
        if x is not None:
            d["is_id"] = x
        ch.append(d)
    return A(durum_degisikligi=ch)


def r4_2_duplicate_vazgec_closes_one_job():
    """Tur 4 #2: aynı anlamda iki is_id'siz `vazgec` (model aynı işi iki kez yazdı) yalnız BİR iş kapatır (en son
    açık iş). Tur 5: hangi işin kapanacağını metin eşleştirme değil, anlama modelinin seçtiği `is_id` belirler."""
    from mind import turn_control as D   # Task 0: anlama kapısı dialog_loop'tan ayrıştı

    C, _ids, now = _jobs(("masaüstündeki raporları düzenle", "Düzenleyemedim, hata verdi.", ["error"]),
                         ("videoyu indir", "Bakıyorum, bulunca söylerim.", []))
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])
    got = D._apply_changes(_V(None, None), "Tamam onu bırak")
    check(len(got) == 1 and got[0].startswith("vazgec"), f"r4#2: yinelenen vazgec bir kez uygulanır: {got}")
    check(_ledger(C) == {"masaüstündeki raporları düzenle": "başarısız", "videoyu indir": "vazgeçildi"},
          f"r4#2: Eray'ın anmadığı eski iş kapanmaz: {_ledger(C)}")
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])
    check(C.cancel_latest(now=now) and C.cancel_latest(now=now) is None, "r4#2: açık iş kalmadı → None")

    # KEEP_OPEN_SEC dışındaki iş, is_id'si verilse de kapanmaz (bilinç bloğunda / bağlamda görünmeyen eski iş).
    C, _P = _fresh()
    old = C.on_turn_done("eski raporu düzenle", "Düzenleyemedim.", ["error"], lane="tool",
                         now=now - C.KEEP_OPEN_SEC - 60)
    C.on_turn_done("videoyu indir", "Bakıyorum.", [], lane="tool", now=now - 60)
    check(C.cancel(old["id"], now=now) is None, "r4#2: pencere dışındaki iş is_id ile de kapanmaz")
    check(_ledger(C)["eski raporu düzenle"] == "başarısız" and _ledger(C)["videoyu indir"] == "açık",
          f"r4#2: hiçbir iş kapanmadı: {_ledger(C)}")


# ---------------------------------------------------------------- tur 5: vazgec hedefi = anlamanın seçtiği is_id

def r5_ids_context_schema():
    """Tur 5 (ADR-043): açık işler anlama bağlamında kısa, kalıcı kimlikleriyle listelenir; şema v7 `vazgec`
    öğesinde modelin listeden seçtiği `is_id`'yi taşır; geçersiz/bilinmeyen kimlik → None."""
    from core.understanding import context as CTX
    from core.understanding import schema as S

    C, ids, now = _jobs(("İnternetten videoyu indir", "Bulamadım.", ["error"]),
                        ("müziği aç", "Bakıyorum, bulunca söylerim.", []))
    check(len(set(ids.values())) == 2 and all(isinstance(v, str) and 0 < len(v) <= 12 for v in ids.values()),
          f"r5: her işin kısa, benzersiz kimliği var: {ids}")
    jobs = C.open_jobs(now=now)
    check([j["is_id"] for j in jobs] == [ids["müziği aç"], ids["İnternetten videoyu indir"]]
          and jobs[1]["is"] == "İnternetten videoyu indir" and jobs[0]["durum"] == "açık",
          f"r5: açık işler (en yeni önce) kimlik + hedef metniyle: {jobs}")
    C.on_turn_done("kapanan iş", "Hallettim.", ["ok"], lane="tool", now=now - 10)
    check(len(C.open_jobs(now=now)) == 2, "r5: bitmiş iş listede yok")
    C2 = C.on_turn_done("çok eski iş", "Hata.", ["error"], lane="tool", now=now - C.KEEP_OPEN_SEC - 30)
    check(C2["id"] not in [j["is_id"] for j in C.open_jobs(now=now)], "r5: pencere dışındaki iş listede yok")

    # Kimlik kalıcı: dosyadan yeniden yüklenince aynı; kimliksiz eski kayıtlar yüklenirken kimlik alır.
    store = C.STORE
    raw = json.loads(store.read_text(encoding="utf-8"))
    raw["items"].append({"goal": "kimliksiz eski kayıt", "created": now, "status": "başarısız", "updated": now - 5})
    store.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    C._ITEMS.clear()
    C._LOADED["v"] = False
    got = {j["is"]: j["is_id"] for j in C.open_jobs(now=now)}
    check(got.get("İnternetten videoyu indir") == ids["İnternetten videoyu indir"]
          and got.get("müziği aç") == ids["müziği aç"], f"r5: kimlik yeniden yüklemede aynı: {got}")
    check(got.get("kimliksiz eski kayıt") and len(set(got.values())) == len(got),
          f"r5: kimliksiz kayıt benzersiz kimlik alır: {got}")

    ctx = CTX.build(pending=[], collectors={"recent": lambda: [], "modes": lambda: {}, "screen": lambda: ""})
    check([j["is_id"] for j in ctx["acik_isler"]] == [j["is_id"] for j in C.open_jobs()],
          f"r5: anlama bağlamı açık işleri listeler: {ctx.get('acik_isler')}")
    ctx = CTX.build(pending=[], collectors={"jobs": lambda: (_ for _ in ()).throw(OSError("x")),
                                            "recent": lambda: [], "modes": lambda: {}, "screen": lambda: ""})
    check(ctx["acik_isler"] == [], "r5: defter okunamazsa bağlam yine kurulur (boş liste)")

    # C3 Task 2: v9 (Anlam.ciddi, tutum ilgisizlik) vazgec.is_id'yi değiştirmedi; tam sürüm understanding_v9_test'te.
    check(S.SCHEMA_VERSION >= 7, f"r5: şema sürümü ≥ 7 (v7: vazgec.is_id): {S.SCHEMA_VERSION}")
    a = _V("is3")
    check(a.durum_degisikligi[0].is_id == "is3", "r5: vazgec is_id'yi taşır")
    check(_V(None).durum_degisikligi[0].is_id is None, "r5: is_id yoksa None")
    base = {"kime": "lucy", "anlam": "x", "guven": 0.9}

    def one(change, **kw):
        a = S.parse(json.dumps(dict(base, durum_degisikligi=[change]), ensure_ascii=False), **kw)
        return a.durum_degisikligi[0].is_id if a else "PARSE-NONE"

    check(one({"tur": "vazgec", "is_id": 3}) is None, "r5: sayı is_id geçersiz → None")
    check(one({"tur": "vazgec", "is_id": ["is3"]}) == "is3", "r5/r6#2: liste is_id ayrı vazgec'lere açılır")
    check(one({"tur": "vazgec", "is_id": "raporları düzenle işi"}) is None, "r5: serbest metin is_id → None")
    check(one({"tur": "vazgec", "is_id": ""}) is None, "r5: boş is_id → None")
    check(one({"tur": "sessizlik", "is_id": "is3"}) is None, "r5: vazgec dışı türde is_id yok sayılır")
    check(one({"tur": "vazgec", "is_id": "is3"}, is_ids={"is3", "is4"}) == "is3", "r5: bilinen kimlik kalır")
    check(one({"tur": "vazgec", "is_id": "is9"}, is_ids={"is3", "is4"}) is None, "r5: bilinmeyen kimlik → None")
    check(one({"tur": "vazgec", "is_id": "is3"}, is_ids=set()) is None, "r5: açık iş yokken kimlik → None")


def r5_understand_validates_ids():
    """`understand` modelin kimliğini bağlamda listelenen açık işlerle doğrular (uydurma kimlik → None)."""
    from types import SimpleNamespace

    from core import understanding as U

    out = {"kime": "lucy", "anlam": "Eray iki işten vazgeçiyor", "guven": 0.9, "cevap_gerekir": True,
           "durum_degisikligi": [{"tur": "vazgec", "is_id": "is4"}, {"tur": "vazgec", "is_id": "is99"}]}
    resp = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(out)))])
    ctx = {"tarih": "x", "acik_isler": [{"is_id": "is4", "is": "raporu düzenle", "durum": "başarısız"},
                                        {"is_id": "is5", "is": "videoyu indir", "durum": "açık"}]}
    with patch("core.llm_gateway.create", return_value=resp):
        a = U.understand("raporu ve öbürünü bırak", pending=[], context=ctx)
    check(a is not None and [d.is_id for d in a.durum_degisikligi] == ["is4", None],
          f"r5: bilinen kimlik kalır, uydurma kimlik None: {a and a.durum_degisikligi}")
    with patch("core.llm_gateway.create", return_value=resp):
        a = U.understand("raporu bırak", pending=[], context={"tarih": "x"})
    check(a is not None and all(d.is_id is None for d in a.durum_degisikligi),
          "r5: bağlamda açık iş yoksa her kimlik None")
    check("is_id" in U.SYSTEM and "acik_isler" in U.SYSTEM, "r5: istem is_id ve acik_isler'i anlatır")

    # Ölçüm derlemi: açık işli bağlamda vazgeç vakaları (tek iş, iki iş, belirsiz, soru) + yanlış vazgeç kapısı.
    from tools import understand_cases as UC
    from tools import understand_eval as UE

    check(not UC.validate(), f"r5: derlem bütün: {UC.validate()}")
    vz = {c["soz"]: c for c in UC.CASES if "vazgec" in c}
    check(len(vz.get("ikisini de bırak", {}).get("vazgec", [])) == 2 and vz.get("raporu bırak")
          and any(not c["vazgec"] and c["vazgec_izinli"] for c in vz.values())
          and any(not c["vazgec_izinli"] for c in vz.values()), f"r5: vazgeç vakaları: {list(vz)}")
    ctx = UE._context("isler", None)
    check([j["is_id"] for j in ctx["acik_isler"]] == ["is8", "is7"], "r5: ölçüm bağlamı açık işleri verir")
    src = (ROOT / "tools" / "understand_eval.py").read_text(encoding="utf-8")
    check('r["yanlis_vazgec"] == 0' in src, "r5: ölçüm kapısı yanlış vazgeç = 0")


def r5_1_turkish_dotted_i():
    """Tur 5 #1: Türkçe İ/ı hedefi artık metin eşleştirmeye bağlı değil — model kimliği seçer, o iş kapanır."""
    from soul import self_control

    C, ids, _now = _jobs(("İnternetten videoyu indir", "Bulamadım.", ["error"]),
                         ("müziği aç", "Bakıyorum, bulunca söylerim.", []),
                         ("Isıtıcıyı kapat", "Kapatamadım.", ["error"]))
    ch = _V(ids["İnternetten videoyu indir"], ayrinti="internetten videoyu indirme").changes()[0]
    r = self_control.apply_change(ch, "internetten indirme işini boşver")
    check(r and r["closed"] == "İnternetten videoyu indir", f"r5#1: anılan (İ ile başlayan) iş kapanır: {r}")
    check(_ledger(C) == {"İnternetten videoyu indir": "vazgeçildi", "müziği aç": "açık",
                         "Isıtıcıyı kapat": "başarısız"}, f"r5#1: diğer işler açık kalır: {_ledger(C)}")
    ch = _V(ids["Isıtıcıyı kapat"], ayrinti="ısıtıcıyı kapatma").changes()[0]
    r = self_control.apply_change(ch, "ısıtıcı işini bırak")
    check(r and r["closed"] == "Isıtıcıyı kapat" and _ledger(C)["müziği aç"] == "açık",
          f"r5#1: I/ı yazımı da doğru işi kapatır: {r} {_ledger(C)}")


def r5_2_two_matching_older_jobs():
    """Tur 5 #2: iki eski 'rapor' işi + en yeni video işi. Model hangi rapor işini seçtiyse o kapanır; ikisini
    seçtiyse ikisi; video işi asla kapanmaz. Kimliği kapanmış bir işe ait vazgec başka işi kapatmaz."""
    from mind import turn_control as D   # Task 0: anlama kapısı dialog_loop'tan ayrıştı
    from soul import self_control

    specs = (("raporları düzenle", "Hata.", ["error"]), ("raporu sil", "Hata.", ["error"]),
             ("videoyu indir", "Bakıyorum, bulunca söylerim.", []))
    C, ids, _now = _jobs(*specs)
    r = self_control.apply_change(_V(ids["raporu sil"], ayrinti="rapor işi").changes()[0], "rapor işini bırak")
    check(r["closed"] == "raporu sil" and _ledger(C) == {"raporları düzenle": "başarısız", "raporu sil": "vazgeçildi",
                                                         "videoyu indir": "açık"}, f"r5#2: seçilen iş: {_ledger(C)}")
    r = self_control.apply_change(_V(ids["raporu sil"]).changes()[0], "rapor işini bırak")
    check(r and r["closed"] == "" and _ledger(C)["videoyu indir"] == "açık",
          f"r5#2: kapanmış işin kimliği en son işi kapatmaz (yedeğe düşmez): {r} {_ledger(C)}")

    C, ids, _now = _jobs(*specs)
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])
    got = D._apply_changes(_V(ids["raporları düzenle"], ids["raporu sil"], ayrinti="rapor"), "rapor işlerini bırak")
    check(_ledger(C) == {"raporları düzenle": "vazgeçildi", "raporu sil": "vazgeçildi", "videoyu indir": "açık"},
          f"r5#2: iki rapor işi kapanır, video açık: {_ledger(C)} {got}")
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])


def r5_3_short_hints_no_string_matching():
    """Tur 5 #3: tek harf / zamir ipucu ya da kısa hedef artık hiçbir işi seçmez (metin eşleştirme kaldırıldı)."""
    from soul import self_control

    C, _ids, _now = _jobs(("oyunu kapat", "Hata.", ["error"]), ("videoyu indir", "Bakıyorum, bulunca söylerim.", []))
    r = self_control.apply_change(_V(None, ayrinti="o").changes()[0], "onu bırak")
    check(r["closed"] == "videoyu indir" and _ledger(C)["oyunu kapat"] == "başarısız",
          f"r5#3: 'o' ipucu eski 'oyunu kapat'ı seçmez; kimliksiz vazgec en son açık işi kapatır: {_ledger(C)}")
    C, _ids, _now = _jobs(("ara", "Neyi arayayım?", []), ("videoyu indir", "Bakıyorum, bulunca söylerim.", []))
    r = self_control.apply_change(_V(None, ayrinti="araba videosu indirme").changes()[0], "onu boşver")
    check(r["closed"] == "videoyu indir" and _ledger(C)["ara"] == "netleştirme bekliyor",
          f"r5#3: kısa hedef 'ara' ipucuyla eşleşmez: {_ledger(C)}")
    import inspect

    from core.mind import commitments

    src = inspect.getsource(commitments)
    check("def _names" not in src and "def _norm" not in src and "ayrinti" not in
          str(inspect.signature(commitments.cancel_latest)), "r5#3: defterde metin eşleştirme sezgisi yok (ADR-043)")


def r5_4_multiple_vazgec_dedupe_by_id():
    """Tur 5 #4: `vazgec` işin kimliğine göre tekilleşir: farklı kimlikler → her biri; aynı kimlik iki kez → bir;
    kimliksiz kopyalar → bir; kimlikli bir vazgec varken kimliksiz (belirsiz) olan atlanır; aynı söz yeniden
    anlaşılınca kimliksiz vazgec ikinci bir işi kapatmaz. Uygulanan listesi kapanan işi adıyla söyler."""
    from mind import turn_control as D   # Task 0: anlama kapısı dialog_loop'tan ayrıştı

    specs = (("masaüstündeki raporları düzenle", "Hata.", ["error"]),
             ("eski not", "Hata.", ["error"]),
             ("videoyu indir", "Bakıyorum, bulunca söylerim.", []))
    C, ids, _now = _jobs(*specs)
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])
    got = D._apply_changes(_V(ids["videoyu indir"], ids["masaüstündeki raporları düzenle"]),
                           "videoyu da raporu da bırak")
    check(_ledger(C) == {"masaüstündeki raporları düzenle": "vazgeçildi", "eski not": "başarısız",
                         "videoyu indir": "vazgeçildi"}, f"r5#4: iki farklı iş kapanır: {_ledger(C)}")
    check(len(got) == 2 and any("videoyu indir" in g for g in got) and any("raporları" in g for g in got),
          f"r5#4: uygulananlar kapanan işleri adıyla söyler: {got}")

    C, ids, _now = _jobs(*specs)
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])
    got = D._apply_changes(_V(None, ids["masaüstündeki raporları düzenle"]), "raporları boşver")
    check(_ledger(C) == {"masaüstündeki raporları düzenle": "vazgeçildi", "eski not": "başarısız",
                         "videoyu indir": "açık"}, f"r5#4: belirsiz + belirli → yalnız belirli iş: {_ledger(C)}")
    check(len(got) == 1, f"r5#4: tek uygulama: {got}")

    C, ids, _now = _jobs(*specs)
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])
    calls = []
    real = __import__("soul.self_control", fromlist=["x"]).apply_change
    with patch("soul.self_control.apply_change", side_effect=lambda ch, t: calls.append(ch.is_id) or real(ch, t)):
        D._apply_changes(_V(ids["eski not"], ids["eski not"]), "notu bırak")
        check(calls == [ids["eski not"]], f"r5#4: aynı kimlik iki kez → bir kez: {calls}")
        D._APPLIED.update(text="", at=0.0, done=[], keys=[])
        calls.clear()
        D._apply_changes(_V(None, None), "onu bırak")
        check(calls == [None] and _ledger(C)["videoyu indir"] == "vazgeçildi"
              and _ledger(C)["masaüstündeki raporları düzenle"] == "başarısız",
              f"r5#4: kimliksiz kopyalar → bir kez (en son iş): {calls} {_ledger(C)}")

    # Aynı söz yeniden anlaşıldı: ilk anlam kimlikli, ikincisi kimliksiz → ikinci bir iş kapanmaz.
    C, ids, _now = _jobs(*specs)
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])
    D._apply_changes(_V(ids["eski not"]), "notu bırak")
    D._apply_changes(_V(None), "notu bırak")
    check(_ledger(C) == {"masaüstündeki raporları düzenle": "başarısız", "eski not": "vazgeçildi",
                         "videoyu indir": "açık"}, f"r5#4: yeniden anlama ikinci işi kapatmaz: {_ledger(C)}")
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])


def r5_5_vazgec_held_while_clarifying():
    """Tur 5 takip, tur 7 kararıyla: hangi işin kastedildiği belli değilse (kimliksiz vazgec + netleştirme) vazgec
    ŞİMDİ uygulanmaz; Eray'ın cevabının anlamı işi kendi is_id'siyle taşır ve yalnız o iş kapanır. Hedef yalnız
    kimlikle: kimlikli vazgec netleştirme olsa da o işi kapatır (model emin değilse kimlik yazmaz — istem)."""
    from core.understanding.turn import decide_turn
    from mind import turn_control as D   # Task 0: anlama kapısı dialog_loop'tan ayrıştı

    specs = (("raporları düzenle", "Hata.", ["error"]), ("raporu sil", "Hata.", ["error"]),
             ("videoyu indir", "Bakıyorum, bulunca söylerim.", []))
    soru = "Raporla ilgili iki açık iş var: raporu silme mi, raporları düzenleme mi?"
    C, ids, _now = _jobs(*specs)
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])
    belirsiz = A(anlam="Eray bir rapor işinden vazgeçiyor ama hangisi belli değil",
                 durum_degisikligi=[{"tur": "vazgec", "ayrinti": "rapor işi"}], netlestir=soru)
    got = D._apply_changes(belirsiz, "rapor işini bırak")
    check(got == [] and all(s != "vazgeçildi" for s in _ledger(C).values()),
          f"takip#1: belirsizken hiçbir iş kapanmaz: {got} {_ledger(C)}")
    cevap = A(anlam="Eray raporu silme işinden vazgeçtiğini söylüyor",
              durum_degisikligi=[{"tur": "vazgec", "is_id": ids["raporu sil"]}])
    got = D._apply_changes(cevap, "silme olanı")
    check(_ledger(C) == {"raporları düzenle": "başarısız", "raporu sil": "vazgeçildi", "videoyu indir": "açık"},
          f"takip#1: cevaptan sonra yalnız anılan iş kapanır: {_ledger(C)}")
    check(got == ["vazgec (raporu sil)"], f"takip#1: uygulanan cevapta: {got}")
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])

    # Kimlikli vazgec + (ilgisiz) netleştirme: kimlik kazanır (tur 7 R7-3; eskiden bekletilip kayboluyordu).
    C, ids, _now = _jobs(*specs)
    a = A(guven=0.5, netlestir="Hangi rapor, hangi sekme?", hedefler=[{"eylem": "kapat", "nesne": "sekme",
                                                                         "yetenek": "sekme"}])
    check(decide_turn(a) == "netlestir", "takip#1: düşük güvenli hedef → tur kararı netleştir")
    calls = []
    with patch("soul.self_control.apply_change", side_effect=lambda ch, t: calls.append(ch.tur) or {"kind": ch.tur}):
        D._APPLIED.update(text="", at=0.0, done=[], keys=[])
        D._apply_changes(A(guven=0.9, netlestir="Hangi rapor?", durum_degisikligi=[
            {"tur": "vazgec"}, {"tur": "sessizlik"}]), "rapor işini bırak ve sus")
        check(calls == ["sessizlik"], f"takip#1: yalnız belirsiz vazgec bekler, sessizlik uygulanır: {calls}")
        calls.clear()
        D._APPLIED.update(text="", at=0.0, done=[], keys=[])
        D._apply_changes(A(guven=0.9, netlestir="Yarın kaçta?", durum_degisikligi=[
            {"tur": "vazgec", "is_id": ids["raporu sil"]}]), "raporu silmeyi bırak, yarın hatırlat")
        check(calls == ["vazgec"], f"tur 7: kimlikli vazgec netleştirmeyle bekletilmez: {calls}")
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])
    from core import understanding as U

    check("hangi işten vazgeçtiğini" in U.SYSTEM, "takip#1: istem netleştirme cevabındaki vazgec'i anlatır")


# ---------------------------------------------------------------- tur 6: vazgec yeniden tasarımının yan etkileri

_R6_SPECS = (("raporları düzenle", "Hata.", ["error"]), ("raporu sil", "Hata.", ["error"]),
             ("videoyu indir", "Bakıyorum, bulunca söylerim.", []))


def _quiet_reaction(line=""):
    """Lucy'nin canlı cümlesi (ağ yok): `generate_live_reaction` sahte."""
    return patch("core.live_voice.generate_live_reaction", return_value=line)


def r6_1_interruption_vazgec_no_old_job():
    """Tur 6 N1, tur 7 modeliyle: Lucy bir iş yaparken araya giren "boşver/bırak" görev defterindeki ESKİ bir işi
    kapatmaz. Süren iş defterdedir (araç turu başında kimlik alır): kimliksiz vazgec yalnız onu kapatır; Lucy yalnız
    konuşuyorsa (süren iş yok) hiçbir iş kapanmaz. Model listeli bir işin kimliğini açıkça yazdıysa o iş kapanır."""
    from core import understanding as U
    from core.mind import commitments as C0
    from core.understanding.turn import decide_interruption
    from mind import turn_control as D   # Task 0: anlama kapısı dialog_loop'tan ayrıştı

    C, ids, _now = _jobs(("raporu sil", "Hata.", ["error"]))
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])
    a = A(anlam="Eray Lucy'nin şu an yaptığı işi bırakmasını istiyor", durum_degisikligi=[{"tur": "vazgec"}])
    check(decide_interruption(a, False, "") == "durdur", "r6#1: süren söz durdurulur")
    got = D._apply_changes(a, "boşver bırak", running="")
    check(got == [] and _ledger(C) == {"raporu sil": "başarısız"},
          f"r6#1: araya giren kimliksiz vazgec eski işi kapatmaz: {got} {_ledger(C)}")
    C0.begin("videoyu indir", task_id="tur-r6-1")
    rid = C0.running_id()
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])
    got = D._apply_changes(a, "boşver bırak", running=rid)
    check(got == ["vazgec (videoyu indir)"] and _ledger(C) == {"raporu sil": "başarısız", "videoyu indir": "vazgeçildi"},
          f"tur 7: kimliksiz vazgec süren işi (kimliğiyle) kapatır, eski işi değil: {got} {_ledger(C)}")
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])
    got = D._apply_changes(_V(ids["raporu sil"]), "raporu silme işinden de vazgeçtim", running="")
    check(got == ["vazgec (raporu sil)"] and _ledger(C)["raporu sil"] == "vazgeçildi",
          f"r6#1: modelin açıkça seçtiği listeli iş kapanır: {got} {_ledger(C)}")
    C, ids, _now = _jobs(("raporu sil", "Hata.", ["error"]))
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])
    got = D._apply_changes(_V(None), "onu boşver")
    check(_ledger(C) == {"raporu sil": "vazgeçildi"}, f"r6#1: görev dışında kimliksiz vazgec değişmedi: {got}")
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])

    # Araya giren sözün anlaması Lucy'nin şu an yaptığını görür; süren iş yoksa hiçbir iş kapanmaz.
    seen_hints = []
    C, ids, _now = _jobs(("raporu sil", "Hata.", ["error"]))

    def fake_understand(text, source="voice", hints=None):
        seen_hints.append(hints)
        return a

    with patch("core.understanding.understand", side_effect=fake_understand):
        box = D._start_understanding("boşver bırak", hints=D._interruption.doing_now("videoyu indir", "", ""),
                                     running="")
        box["ev"].wait(5.0)
    check(box["applied"] == [] and _ledger(C) == {"raporu sil": "başarısız"},
          f"r6#1: araya giren anlama eski işi kapatmaz: {box['applied']} {_ledger(C)}")
    su_an = (seen_hints[0] or {}).get("lucy_su_an", "")
    check("videoyu indir" in su_an and "süren bir iş yok" in su_an, f"r6#1: anlama Lucy'nin ne yaptığını görür: {seen_hints}")
    with patch.object(D, "_turn_running", return_value="job47"), \
            patch.object(D, "_start_understanding", wraps=D._start_understanding) as start, \
            patch("core.understanding.understand", return_value=None):
        D._understand_interruption("bekle", "videoyu indir", "indiriliyor", True)
    sent = start.call_args.kwargs
    info = sent["hints"]["lucy_su_an"]
    check(sent["running"] == "job47" and "job47" in info and "duraklatıldı" in info and "şu an çalışıyor" not in info,
          "r6#1: araya giren söz süren işle (defter kimliği) anlaşılır")
    check("lucy_su_an" in U.SYSTEM and "şu an çalışıyor" in U.SYSTEM,
          "istem süren işin defterde 'şu an çalışıyor' olduğunu anlatır")
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])

    from tools import understand_cases as UC
    from tools import understand_eval as UE

    vz = {c["soz"]: c for c in UC.CASES if "vazgec" in c and c["baglam"] in UC.GOREV}
    check(vz and all("is1" not in c["vazgec_izinli"] for k, c in vz.items() if "bırak onu" in k),
          f"r6#1: görev sırasında eski iş kapanmaz vakası: {list(vz)}")
    ctx = UE._context("gorev_isler", None)
    check(ctx.get("lucy_su_an") and ctx.get("acik_isler"), f"r6#1: ölçüm bağlamı süren işi ve defteri verir: {ctx}")


def r6_2_malformed_is_id_closes_nothing():
    """Tur 6 N2: modelin yazdığı ama doğrulanamayan kimlik (sayı, büyük harf, serbest metin, listede olmayan, boşluklu)
    'kimlik yok' sayılmaz: hiçbir iş kapanmaz (en son işe düşmez). Liste kimlik ayrı vazgec'lere açılır."""
    from core.understanding import schema as S
    from mind import turn_control as D   # Task 0: anlama kapısı dialog_loop'tan ayrıştı
    from soul import self_control

    base = {"kime": "lucy", "anlam": "Eray bir işten vazgeçiyor", "guven": 0.9}
    for bad in (5, "IS5", "raporu sil", "is9", "is 5", {"x": 1}):
        C, ids, _now = _jobs(*_R6_SPECS)
        known = set(ids.values())
        a = S.parse(json.dumps(dict(base, durum_degisikligi=[{"tur": "vazgec", "is_id": bad}]), ensure_ascii=False),
                    is_ids=known)
        ch = a.durum_degisikligi[0]
        check(ch.is_id is None and ch.is_id_gecersiz, f"r6#2: geçersiz kimlik işaretlenir ({bad!r}): {ch}")
        D._APPLIED.update(text="", at=0.0, done=[], keys=[])
        got = D._apply_changes(a, "rapor işlerini bırak")
        check(got == [] and all(s != "vazgeçildi" for s in _ledger(C).values()),
              f"r6#2: geçersiz kimlik hiçbir işi kapatmaz ({bad!r}): {got} {_ledger(C)}")
        r = self_control.apply_change(ch, "rapor işlerini bırak")
        check(r and r["closed"] == "" and _ledger(C)["videoyu indir"] == "açık",
              f"r6#2: öz-denetim de en son işe düşmez ({bad!r}): {r}")
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])

    C, ids, _now = _jobs(*_R6_SPECS)
    two = [ids["raporları düzenle"], ids["raporu sil"]]
    a = S.parse(json.dumps(dict(base, durum_degisikligi=[{"tur": "vazgec", "is_id": two}]), ensure_ascii=False),
                is_ids=set(ids.values()))
    check([d.is_id for d in a.durum_degisikligi] == two, f"r6#2: liste kimlik ayrı vazgec'lere açılır: {a}")
    got = D._apply_changes(a, "rapor işlerini bırak")
    check(_ledger(C) == {"raporları düzenle": "vazgeçildi", "raporu sil": "vazgeçildi", "videoyu indir": "açık"}
          and len(got) == 2, f"r6#2: listedeki iki iş kapanır, video açık: {got} {_ledger(C)}")
    a = S.parse(json.dumps(dict(base, durum_degisikligi=[{"tur": "vazgec", "is_id": [ids["raporu sil"], "is99"]}]),
                           ensure_ascii=False), is_ids=set(ids.values()))
    check([(d.is_id, d.is_id_gecersiz) for d in a.durum_degisikligi] == [(ids["raporu sil"], False), (None, True)],
          f"r6#2: listedeki geçersiz öğe ayrıca işaretlenir: {a.durum_degisikligi}")
    for empty in (None, "", "  "):
        a = S.parse(json.dumps(dict(base, durum_degisikligi=[{"tur": "vazgec", "is_id": empty}]), ensure_ascii=False),
                    is_ids={"is1"})
        ch = a.durum_degisikligi[0]
        check(ch.is_id is None and not ch.is_id_gecersiz, f"r6#2: boş kimlik = kimlik yok ({empty!r})")
    a = S.parse(json.dumps(dict(base, durum_degisikligi=[{"tur": "sessizlik", "is_id": "zz zz"}]), ensure_ascii=False))
    check(not a.durum_degisikligi[0].is_id_gecersiz, "r6#2: vazgec dışı türde kimlik yok sayılır")
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])


def r6_3_reunderstanding_other_id_closes_nothing():
    """Tur 6 N3: aynı söz 20 sn içinde yeniden anlaşıldı; ilk anlama A işini kapattı, A listeden düştüğü için ikinci
    anlama başka (B) kimliği yazdı → B kapanmaz. Tek anlamdaki farklı kimlikler yine her biri kapanır."""
    from mind import turn_control as D   # Task 0: anlama kapısı dialog_loop'tan ayrıştı

    C, ids, _now = _jobs(("eski not", "Hata.", ["error"]), ("videoyu indir", "Bakıyorum, bulunca söylerim.", []))
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])
    got1 = D._apply_changes(_V(ids["videoyu indir"]), "tamam onu bırak")
    got2 = D._apply_changes(_V(ids["eski not"]), "tamam onu bırak")
    check(_ledger(C) == {"eski not": "başarısız", "videoyu indir": "vazgeçildi"},
          f"r6#3: yeniden anlama ikinci bir işi kapatmaz: {got1} {got2} {_ledger(C)}")
    check(got2 == ["vazgec (videoyu indir)"], f"r6#3: uygulananlar ilk kapanan iş: {got2}")
    D._APPLIED["at"] -= 30.0   # pencere doldu: aynı söz artık yeni bir istek
    got3 = D._apply_changes(_V(ids["eski not"]), "tamam onu bırak")
    check(got3 == ["vazgec (eski not)"] and _ledger(C)["eski not"] == "vazgeçildi",
          f"r6#3: pencere dışında aynı söz yeniden uygulanır: {got3}")
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])


def r6_4_held_vazgec_asks():
    """Tur 6 N4: yalnız vazgec + netleştirme taşıyan belirsiz söz ("rapor işini bırak", iki rapor işi) Lucy'ye
    SORDURUR: decide_turn "netlestir"; ses ve yazılı yol aynı netleştirme kapısından sorar ve soruyu açar."""
    from core.mind import pending as P
    from core.understanding.capabilities import plan_for
    from core.understanding.turn import decide_turn
    from mind import turn_control as D   # Task 0: anlama kapısı dialog_loop'tan ayrıştı

    soru = "Hangi rapor işini bırakayım: silmeyi mi, düzenlemeyi mi?"
    for guven in (0.9, 0.5):
        a = A(guven=guven, anlam="Eray bir rapor işinden vazgeçiyor, hangisi belli değil",
              durum_degisikligi=[{"tur": "vazgec"}], netlestir=soru)
        check(decide_turn(a) == "netlestir", f"r6#4: vazgec + netleştirme → Lucy sorar (güven {guven})")
        check(plan_for(a).lane == "chat" and not plan_for(a).tools, "r6#4: netleştirme turunda araç yok")
    check(decide_turn(A(durum_degisikligi=[{"tur": "vazgec"}])) != "netlestir", "r6#4: belirli vazgec sormaz")
    check(decide_turn(A(guven=0.5, netlestir="Ne demek istedin?")) == "cevap", "r6#4: işsiz belirsiz söz değişmedi")

    C, ids, _now = _jobs(*_R6_SPECS)
    a = A(anlam="Eray bir rapor işinden vazgeçiyor, hangisi belli değil", durum_degisikligi=[{"tur": "vazgec"}],
          netlestir=soru)
    mic = [True]
    kind, applied = D._text_turn_control(a, [], mic)
    check(kind == "ask" and applied == [], f"r6#4: yazılı mod da sorar: {kind} {applied}")
    sent = []
    with _quiet_reaction("Hangisini bırakayım, silmeyi mi düzenlemeyi mi?"), \
            patch.object(D, "send_chat", side_effect=lambda r, t: sent.append(t)):
        line = D._ask_clarification(a, "rapor işini bırak")
    qs = P.get_open()
    check(line and sent == [line] and len(qs) == 1 and qs[0].kind == "netlestirme",
          f"r6#4: soru Eray'a gider ve açık soru olur: {line} {sent} {qs}")
    check(all(s != "vazgeçildi" for s in _ledger(C).values()), "r6#4: sorarken hiçbir iş kapanmaz")
    src = (ROOT / "mind" / "dialog_loop.py").read_text(encoding="utf-8")
    text_mode = src[src.index("def run_text_mode"):src.index("def run_voice_mode")]
    check('_ctl == "ask"' in text_mode and "_ask_clarification(" in text_mode, "r6#4: yazılı döngü soruyu sorar")
    # Task 0: tanım turn_control'de; döngüde yazılı + sesli çağrı kalır.
    check("_ask_clarification(" in src[src.index("def run_voice_mode"):],
          "r6#4: ses döngüsü de aynı netleştirme kapısını kullanır")


def r6_5_answered_vazgec_question_closes():
    """Tur 6 N5: netleştirme cevabı bir işi kapatınca Lucy'nin sorusu da kapanır; sonraki ilgili söz vazgeçme
    cümlesini yeni bir iş olarak deftere açıp bütün araçlarla çalıştırmaz. Yalnız vazgec'i bekleyen sorunun
    `istek`i yoktur (soru bir iş isteği değil)."""
    from core.mind import pending as P
    from core.turn.lane import turn_plan
    from mind import turn_control as D   # Task 0: anlama kapısı dialog_loop'tan ayrıştı

    soru = "Hangi rapor işini bırakayım?"
    belirsiz = A(anlam="Eray bir rapor işinden vazgeçiyor, hangisi belli değil", durum_degisikligi=[{"tur": "vazgec"}],
                 netlestir=soru)
    for answer_has_vazgec in (True, False):
        C, ids, _now = _jobs(*_R6_SPECS)
        D._APPLIED.update(text="", at=0.0, done=[], keys=[])
        with _quiet_reaction(soru), patch.object(D, "send_chat"):
            D._ask_clarification(belirsiz, "rapor işini bırak")
        q = P.get_open()[0]
        check("istek" not in q.details, f"r6#5: vazgec sorusu iş isteği taşımaz: {q.details}")
        bq = [{"soru_id": q.id, "ilgili": True, "eray_ne_diyor": "silme olanı"}]
        cevap = A(anlam="Eray raporu silme işinden vazgeçiyor", bekleyen_sorular=bq,
                  durum_degisikligi=[{"tur": "vazgec", "is_id": ids["raporu sil"]}] if answer_has_vazgec else [])
        D._apply_changes(cevap, "silme olanı")
        check(C.followup_for(cevap) is None, "r6#5: vazgeçme cevabı işin devamı değildir")
        check(P.get(q.id).status != "acik", f"r6#5: Lucy'nin sorusu kapandı ({answer_has_vazgec}): {P.get(q.id)}")
        n = len(C._ITEMS)
        later = A(anlam="Eray düzenleme işinin kalmasını istiyor, videoyu da aç diyor", bekleyen_sorular=[
            {"soru_id": q.id, "ilgili": True, "eray_ne_diyor": "düzenleme olanı kalsın"}])
        check(C.followup_for(later) is None and len(C._ITEMS) == n,
              f"r6#5: vazgeçme cümlesi yeni iş olarak açılmaz: {[x['goal'] for x in C._ITEMS]}")
        plan = turn_plan(later)
        check(plan is None or plan.lane == "chat" or plan.tools is not None, f"r6#5: bütün araçlı devam turu yok: {plan}")
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])

    # Hedefli netleştirmede soru işi taşımaya devam eder (cevap gelince iş sürer).
    C, P2 = _fresh()
    hedefli = A(guven=0.5, netlestir="Hangi dosya?", hedefler=[{"eylem": "sil", "nesne": "dosya", "yetenek": "silme"}])
    with _quiet_reaction("Hangi dosya?"), patch.object(D, "send_chat"):
        D._ask_clarification(hedefli, "dosyayı sil")
    check(P2.get_open()[0].details.get("istek") == "dosyayı sil", "r6#5: hedefli netleştirme istek taşır")


def r6_7_interruption_named_job_keeps_task():
    """Tur 6 takip #1 (koordinatör kararı): Lucy bir iş yaparken Eray defterdeki BAŞKA bir işten (is_id) vazgeçerse
    süren iş durmaz; yalnız o iş kapanır ve tur normal cevaplanır (Lucy doğrulanmış kapanışı söyler). Kimliksiz
    vazgec (başka iş adlandırılmadı) süren işi durdurur."""
    from core.understanding.turn import decide_interruption
    from mind import turn_control as D   # Task 0: anlama kapısı dialog_loop'tan ayrıştı

    named = A(anlam="Eray eski raporu silme işinden vazgeçiyor", durum_degisikligi=[{"tur": "vazgec", "is_id": "is1"}])
    check(decide_interruption(named, False, "is9") == "durum", f"r6t#1: başka iş adlandırıldı → süren iş durmaz: "
                                                               f"{decide_interruption(named, False, 'is9')}")
    quiet = A(cevap_gerekir=False, durum_degisikligi=[{"tur": "vazgec", "is_id": "is1"}])
    check(decide_interruption(quiet, False, "is9") == "surdur", "r6t#1: cevap beklemiyorsa iş sürer")
    both = A(durum_degisikligi=[{"tur": "vazgec", "is_id": "is1"}, {"tur": "vazgec"}])
    check(decide_interruption(both, False, "is9") == "durum", "r6t#1: adlandırılmış işin belirsiz kopyası işi durdurmaz")
    bad = A(durum_degisikligi=[{"tur": "vazgec", "is_id": "IS 1"}])
    check(decide_interruption(bad, False, "is9") == "durdur",
          "tur 7 R7-5: doğrulanamayan kimlik başka işi adlandırmaz — kimliksiz gibi süren işi durdurur")
    check(decide_interruption(A(durum_degisikligi=[{"tur": "vazgec", "is_id": "is9"}]), False, "is9") == "durdur",
          "tur 7 R7-2: süren işin kimliği başka iş sayılmaz — iş durur")
    check(decide_interruption(A(durum_degisikligi=[{"tur": "vazgec"}]), False) == "durdur",
          "r6t#1: kimliksiz vazgec süren işi durdurur")
    check(decide_interruption(A(durum_degisikligi=[{"tur": "vazgec", "is_id": "is1"}, {"tur": "durdur"}]), False)
          == "durdur", "r6t#1: açık durdur + eski iş → süren iş de durur")
    check(decide_interruption(A(durum_degisikligi=[{"tur": "vazgec", "is_id": "is1"}],
                                hedefler=[{"eylem": "aç", "nesne": "YouTube", "yetenek": "uygulama"}]), False)
          == "ekle", "r6t#1: eski iş kapanır + yeni istek süren işe eklenir (CT1 B5; eskiden yeni tur işi öldürürdü)")

    # Normal cevap: Lucy kapanan işi doğrulanmış olarak söyler (durum yanıtı "yapmadığını söyleme" der).
    C, ids, _now = _jobs(("raporu sil", "Hata.", ["error"]))
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])
    a = A(anlam="Eray eski raporu silme işinden vazgeçiyor",
          durum_degisikligi=[{"tur": "vazgec", "is_id": ids["raporu sil"]}])
    applied = D._apply_changes(a, "raporu silme işinden vazgeçtim", running="")
    prompts = []
    with patch("core.live_voice.generate_live_reaction",
               side_effect=lambda p, fallback="": prompts.append(p) or "Tamam, rapor işini bıraktım."), \
            patch.object(D, "send_chat"), patch.object(D, "set_chat_hold"):
        ok = D._interruption_change_reply(a, "raporu silme işinden vazgeçtim", None, applied)
    check(ok and prompts and "vazgec (raporu sil)" in prompts[0] and _ledger(C) == {"raporu sil": "vazgeçildi"},
          f"r6t#1: Lucy kapanan işi söyler: {ok} {prompts} {_ledger(C)}")
    with patch("core.live_voice.generate_live_reaction", side_effect=lambda p, fallback="": prompts.append(p) or "x"):
        prompts.clear()
        check(not D._interruption_change_reply(A(), "ne durumdasın", None, []) and not prompts,
              "r6t#1: değişiklik yoksa durum yanıtı (değişmedi)")
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])
    src = (ROOT / "mind" / "dialog_loop.py").read_text(encoding="utf-8")
    check("_interruption_change_reply(anlam_i, interruption, speaker, box_i[\"applied\"])" in src,
          "r6t#1: ses döngüsü araya giren sözde kapanan işi söyler")


def r6_8_interruption_ambiguous_stops_and_asks():
    """Tur 6 takip #2: belirsiz "bırak" (hangi iş belli değil) Lucy bir iş yaparken gelirse süren iş durur (güvenli
    varsayılan) VE boşta olduğu gibi "hangi iş?" sorusu açılır."""
    from core.mind import pending as P
    from core.understanding.turn import decide_interruption
    from mind import turn_control as D   # Task 0: anlama kapısı dialog_loop'tan ayrıştı

    C, ids, _now = _jobs(*_R6_SPECS)
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])
    soru = "Hangi rapor işini bırakayım?"
    a = A(anlam="Eray bir rapor işini bırakmak istiyor, hangisi belli değil", durum_degisikligi=[{"tur": "vazgec"}],
          netlestir=soru)
    check(decide_interruption(a, False, "") == "durdur", "r6t#2: belirsiz vazgec süren işi durdurur")
    check(D._apply_changes(a, "rapor işini bırak", running="") == [], "r6t#2: hiçbir iş kapanmaz")
    events, prompts = [], []
    with patch.object(D, "speak_live_event", side_effect=lambda *x, **k: events.append(x)), \
            patch("core.live_voice.generate_live_reaction",
                  side_effect=lambda p, fallback="", **k: prompts.append(p) or "Durdum. Hangi rapor işini bırakayım?"), \
            patch.object(D, "send_chat"):
        got = D._after_stop(a, "rapor işini bırak", None)
    qs = P.get_open()
    check(got == "asked" and len(qs) == 1 and qs[0].kind == "netlestirme" and "istek" not in qs[0].details,
          f"r6t#2: soru açılır (iş isteği taşımaz): {got} {qs}")
    check(not events and prompts and "durdurdun" in prompts[0],
          f"r6t#2: Lucy durduğunu ve soruyu tek sözle söyler: {events} {prompts}")
    check(all(s != "vazgeçildi" for s in _ledger(C).values()), "r6t#2: sorarken hiçbir iş kapanmaz")

    _fresh()
    with patch.object(D, "speak_live_event", side_effect=lambda *x, **k: events.append(x)):
        got = D._after_stop(A(durum_degisikligi=[{"tur": "durdur"}]), "dur", object())   # sesli yol (hoparlör var)
    check(got == "stopped" and events and not P.get_open(), f"r6t#2: düz durdurma değişmedi: {got} {events}")
    events.clear()
    with patch.object(D, "speak_live_event", side_effect=lambda *x, **k: events.append(x)):
        got = D._after_stop(A(durum_degisikligi=[{"tur": "durdur"}]), "dur", None)
    check(got == "stopped" and not events, "tur 7: yazılı yol (hoparlör yok) aynı kararı yazarak bildirir")
    src = (ROOT / "mind" / "dialog_loop.py").read_text(encoding="utf-8")
    check("_after_stop(anlam_i, interruption, speaker)" in src, "r6t#2: ses döngüsü durunca netleştirmeyi sorar")
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])


def r6_6_vazgec_without_close_not_applied():
    """Tur 6 N6: hiçbir iş kapanmadıysa (kimliği kapanmış iş, açık iş yok) `vazgec` uygulandı sayılmaz; Lucy'ye
    'sistem doğruladı' denmez, anahtar tutulmaz."""
    from mind import turn_control as D   # Task 0: anlama kapısı dialog_loop'tan ayrıştı

    C, ids, now = _jobs(*_R6_SPECS)
    C.cancel(ids["raporu sil"], now=now)
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])
    got = D._apply_changes(_V(ids["raporu sil"], ayrinti="raporu silme işi"), "raporu silmeyi bırak")
    check(got == [] and D._APPLIED["keys"] == [], f"r6#6: kapanmış işin vazgec'i uygulandı denmez: {got} {D._APPLIED}")
    check(_ledger(C)["videoyu indir"] == "açık", "r6#6: başka iş kapanmaz")
    C, _P = _fresh()
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])
    got = D._apply_changes(_V(None, ayrinti="o iş"), "onu bırak")
    check(got == [], f"r6#6: açık iş yokken vazgec uygulandı denmez: {got}")
    prompts = []
    with patch("core.live_voice.generate_live_reaction", side_effect=lambda p, fallback="": prompts.append(p) or ""), \
            patch.object(D, "set_chat_hold"):
        check(not D._reply_if_only_change(_V(None), "onu bırak", applied=got) and not prompts,
              "r6#6: Lucy'ye 'sistem doğruladı' denmez, tur beyne gider")
    D._APPLIED.update(text="", at=0.0, done=[], keys=[])


# ---------------------------------------------------------------- 4: zorunlu `ilgili`

def y4_ilgili_field():
    from core import understanding as U
    from core.mind import commitments as C0
    from core.understanding.schema import parse

    a = A(bekleyen_sorular=[{"soru_id": "Q1", "ilgili": True, "eray_ne_diyor": "x"},
                            {"soru_id": "Q2", "ilgili": False, "eray_ne_diyor": ""},
                            {"soru_id": "Q3", "ilgili": "true", "eray_ne_diyor": "y"},
                            {"soru_id": "Q4", "eray_ne_diyor": "z"}])
    got = {b.soru_id: b.ilgili for b in a.bekleyen_sorular}
    check(got == {"Q1": True, "Q2": False, "Q3": False, "Q4": False},
          f"ilgili yalnız gerçek bool; eksik/dize → ilgisiz sayılır (iş ele geçirilmez): {got}")
    check(parse("{}") is None, "geçersiz çıktı yine None")

    C, P = _fresh()
    item = C.on_turn_done("masaüstündeki dosyaları sil", "Hangi dosyaları silmemi istersin?", ["ok"], lane="tool")
    qid = item["soru_id"]
    real = A(anlam="Eray ilgisiz olan dosyaların silinmesini istiyor",
             bekleyen_sorular=[{"soru_id": qid, "ilgili": True, "eray_ne_diyor": "ilgisiz olanları silmesini istiyor"}])
    f = C0.followup_for(real)
    check(f and f["goal"] == "masaüstündeki dosyaları sil" and f["ek"].startswith("ilgisiz olanları"),
          f"'ilgisiz' ile başlayan gerçek cevap işin devamıdır: {f}")
    check(P.get(qid).status == "kapandi", "soru cevaplandı")

    for said in ("", "hava durumundan bahsediyor"):
        C, P = _fresh()
        item = C.on_turn_done("masaüstündeki dosyaları sil", "Hangi dosyaları silmemi istersin?", ["ok"], lane="tool")
        qid = item["soru_id"]
        other = A(anlam="Eray hava durumundan bahsediyor",
                  bekleyen_sorular=[{"soru_id": qid, "ilgili": False, "eray_ne_diyor": said}])
        check(C0.followup_for(other) is None and P.get(qid).status == "acik",
              f"ilgili=false → açık iş ele geçirilmez, soru açık kalır ({said!r})")

    check('"ilgili"' in U.SYSTEM or "ilgili (" in U.SYSTEM, "istem `ilgili` alanını anlatır")
    check("ilgisizse \\\"ilgisiz\\\"" not in U.SYSTEM and 'ilgisizse "ilgisiz"' not in U.SYSTEM,
          "istemde 'ilgisiz' nöbetçi kelimesi kalmadı")
    src = (ROOT / "core" / "mind" / "commitments.py").read_text(encoding="utf-8")
    check('startswith("ilgisiz")' not in src, "defter kelime nöbetçisine bakmaz (ADR-043)")

    from tools import understand_cases as UC

    check(not UC.validate(), f"derlem bütün: {UC.validate()}")
    ilgi = [c for c in UC.CASES if "ilgili" in c]
    check(any(c["ilgili"] for c in ilgi) and any(not c["ilgili"] for c in ilgi)
          and any(c["soz"].casefold().startswith("ilgisiz") and c["ilgili"] for c in ilgi),
          f"ölçüm derleminde ilgi vakaları (ilgisiz ile başlayan gerçek cevap dahil): {[c['soz'] for c in ilgi]}")


def r3_5_consent_needs_ilgili():
    """Tur 3 #5: modelin 'bu soruyla ilgisiz' dediği (ya da `ilgili`yi hiç yazmadığı) söz izin vermez."""
    base = {"soru_id": "Q1", "izin_alintisi": "evet"}
    for extra, label in (({"ilgili": False}, "ilgili=false"), ({}, "ilgili yok"), ({"ilgili": "true"}, "dize")):
        a = A(bekleyen_sorular=[dict(base, **extra)])
        ok, why = a.consent_for("Q1", "evet")
        check(ok is False, f"#5: {label} → izin yok: {ok} {why}")
    ok, why = A(bekleyen_sorular=[dict(base, ilgili=True)]).consent_for("Q1", "evet")
    check(ok is True, f"#5: ilgili=true + alıntı → izin: {why}")


# ---------------------------------------------------------------- 5: görme etiketi

def y5_vision_label_real_path():
    from core import config as C
    from core import llm_gateway as G
    from core import self_awareness as SA

    real_get = C.get

    def brain(value):
        return patch.object(C, "get", lambda k, *a: value if k == "llm.brain_model" else real_get(k, *a))

    with brain("anthropic:claude-sonnet-5-5"), patch.object(G, "has_keys", side_effect=lambda p: False):
        got = SA._first_model("vision", "or-vision-model")
    check(got == "or-vision-model", f"Claude beyni, Anthropic anahtarı yok → gerçek yol (OpenRouter): {got}")
    with brain("anthropic:claude-sonnet-5-5"), patch.object(G, "has_keys", side_effect=lambda p: p == "anthropic"):
        got = SA._first_model("vision", "or-vision-model")
    check(got.startswith("claude"), f"Claude beyni + anahtar → Claude ile görür: {got}")
    with brain("bedrock:eu.anthropic.claude-sonnet-4-6"), patch.object(G, "has_keys", side_effect=lambda p: p == "bedrock"):
        got = SA._first_model("vision", "or-vision-model")
    check(got == "eu.anthropic.claude-sonnet-4-6", f"Bedrock Claude beyni + AWS anahtarı → Bedrock ile görür: {got}")
    with brain("deploy:deepseek-ai/deepseek-v4.1-flash-1214"), patch.object(G, "has_keys", side_effect=lambda p: True):
        got = SA._first_model("vision", "or-vision-model")
    check(got == "deepseek-ai/deepseek-v4.1-flash-1214", f"Deploy 1214 beyni + anahtar → doğrudan görür: {got}")
    with brain("deepseek:deepseek-chat"), patch.object(G, "has_keys", side_effect=lambda p: True):
        got = SA._first_model("vision", "or-vision-model")
    check(got == "or-vision-model", f"Görsel olmayan DeepSeek beyni → OpenRouter görme: {got}")


# ---------------------------------------------------------------- D-3: yalnız etiket = boş söz

def d3_tags_only_is_empty():
    L = _lane_helpers()
    from types import SimpleNamespace

    from core.mind import commitments as C

    _fresh()
    # Akışsız yol (yazılı mod / ölçüm): model yalnız "[ifade: sakin]" yazdı.
    calls = []
    j = L._fake_jarvis(lambda *a, **k: (_ for _ in ()).throw(AssertionError("akış yok")), calls)

    def create(**kw):
        calls.append(kw)
        return SimpleNamespace(choices=[SimpleNamespace(message=L._Msg("[ifade: sakin]"))])

    j.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    sus = A(anlam="Eray bu video boyunca yorum yapmamamı istiyor",
            durum_degisikligi=[{"tur": "sessizlik", "kapsam": "ekran_yorumu", "gecerlilik": "bu_etkinlik"}])
    with patch.object(C, "on_turn_done"):
        out, save = L._patched(lambda: j.ask("Bu video boyunca yorum yapma", anlam_box=L.box(sus)))
    roles = [c.args[0] for c in save.call_args_list if c.args]
    check(out == "", f"yalnız etiket çağırana boş söz döner: {out!r}")
    check(roles == ["user"], f"etiket 'Lucy'nin cevabı' diye geçmişe yazılmaz: {roles}")

    # Sesli akış: yalnız etiket → boş söz; araç şeridine TIRMANMAZ (boş akış = araç isteği değil).
    calls, said = [], []

    def tag_stream(messages, gate, cancel_event, pull=None):
        gate("[ifade: sakin]")
        return "[ifade: sakin]"

    j = L._fake_jarvis(tag_stream, calls)
    with patch.object(C, "on_turn_done"):
        out, save = L._patched(lambda: j.ask("Bu video boyunca yorum yapma", on_sentence=said.append,
                                             voice_mode=True, anlam_box=L.box(sus), on_lane=lambda lane: True))
    roles = [c.args[0] for c in save.call_args_list if c.args]
    check(out == "" and roles == ["user"], f"sesli: boş söz, söz bir kez yazılır, cevap yazılmaz: {out!r} {roles}")
    check(not [c for c in calls if "messages" in c], "yalnız etiket araç şeridine tırmanmaz")

    # Etiketli gerçek cevap aynen kalır (etiketler sesli yolda işlenir).
    def real_stream(messages, gate, cancel_event, pull=None):
        gate("[ifade: sakin] Tamam, susuyorum.")
        return "[ifade: sakin] Tamam, susuyorum."

    j = L._fake_jarvis(real_stream, [])
    with patch.object(C, "on_turn_done"):
        out, _save = L._patched(lambda: j.ask("sus", on_sentence=lambda s: None, voice_mode=True,
                                              anlam_box=L.box(sus), on_lane=lambda lane: True))
    check(out == "[ifade: sakin] Tamam, susuyorum.", f"gerçek cevap değişmez: {out!r}")


def clarification_kept_in_history():
    """Chat eval 2026-12-14: a question she asks through the clarification gate is part of the conversation. The voice
    gate stopped the brain before it wrote anything, so his words and her question never reached the chat history and his
    answer next turn came with no question in front of it. Now: his row (plain when the words were his to her, marked
    when the addressee was unclear, none when said to someone else) + her question; the late path (brain already wrote
    his row and her spoken line) adds only the question; the same words are never written twice."""
    from memory.database import get_history, get_latest_message_id, initialize
    from mind import turn_control as D

    initialize()

    def rows_after(mark):
        return [(m["role"], m["content"]) for m in get_history(limit=20, min_id=mark)]

    hedefli = A(guven=0.5, netlestir="Kime soruyorsun?", hedefler=[{"eylem": "hatirla", "nesne": "yas"}])
    for kime, want_user in (("lucy", True), ("belirsiz", True), ("baska", False)):
        _fresh()
        mark = get_latest_message_id()
        a = A(guven=0.5, kime=kime, netlestir="Bana mı?", hedefler=[{"eylem": "hatirla", "nesne": "yas"}])
        with _quiet_reaction("Bana mı soruyorsun?"), patch.object(D, "send_chat"):
            D._ask_clarification(a, f"deniz kaç yaşındaydı demiştim ({kime})")
        got = rows_after(mark)
        users = [c for r, c in got if r == "user"]
        check(("assistant", "Bana mı soruyorsun?") in got, f"netleştirme sorusu geçmişte ({kime}): {got}")
        check(bool(users) == want_user and (not users or "deniz kaç yaşındaydı" in users[0]),
              f"Eray'ın sözü geçmişte: {kime} -> {want_user}: {got}")
        if kime == "belirsiz":
            check(users and users[0] != "deniz kaç yaşındaydı demiştim", f"kime belirsiz: işaretli satır: {users}")
    _fresh()
    from memory.database import save_message
    mark = get_latest_message_id()
    save_message("user", "sesi kıs")   # the brain wrote his row and stopped before a word of hers: not written again
    with _quiet_reaction("Ne kadar?"), patch.object(D, "send_chat"):
        D._ask_clarification(hedefli, "sesi kıs")
    check(rows_after(mark) == [("user", "sesi kıs"), ("assistant", "Ne kadar?")], f"aynı söz iki kez yok: {rows_after(mark)}")
    mark = get_latest_message_id()
    save_message("user", "dosyayı sil")
    save_message("assistant", "Bakıyorum.")
    with _quiet_reaction("Hangi dosya?"), patch.object(D, "send_chat"):
        D._ask_clarification(hedefli, "dosyayı sil", said="Bakıyorum.")
    got = rows_after(mark)
    check(got == [("user", "dosyayı sil"), ("assistant", "Bakıyorum."), ("assistant", "Hangi dosya?")],
          f"geç yol: Eray'ın satırı iki kez yazılmaz, yalnız soru eklenir: {got}")


def main():
    y1_repeat_applies_unapplied()
    r3_1_two_ricas_one_utterance()
    y2_followup_targets_answered_item()
    y3_speculative_error_commits_user()
    r3_4_error_before_gate_decided()
    r4_1_error_path_runs_no_plan()
    r4_2_duplicate_vazgec_closes_one_job()
    r5_ids_context_schema()
    r5_understand_validates_ids()
    r5_1_turkish_dotted_i()
    r5_2_two_matching_older_jobs()
    r5_3_short_hints_no_string_matching()
    r5_4_multiple_vazgec_dedupe_by_id()
    r5_5_vazgec_held_while_clarifying()
    r6_1_interruption_vazgec_no_old_job()
    r6_2_malformed_is_id_closes_nothing()
    r6_3_reunderstanding_other_id_closes_nothing()
    r6_4_held_vazgec_asks()
    clarification_kept_in_history()
    r6_5_answered_vazgec_question_closes()
    r6_6_vazgec_without_close_not_applied()
    r6_7_interruption_named_job_keeps_task()
    r6_8_interruption_ambiguous_stops_and_asks()
    y4_ilgili_field()
    r3_5_consent_needs_ilgili()
    y5_vision_label_real_path()
    d3_tags_only_is_empty()
    print(f"ANLAMA DUZELTMELERI 2 TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
