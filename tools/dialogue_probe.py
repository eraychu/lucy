"""Synthetic Turkish dialogue probes, Deploy 1214 only. No desktop or microphone.

--run uses the persona and the chat window. --run --month also offers chat tools,
with only local conversation search backed by data. The old rows are backdated.
--paraphrase exercises local search on the same month-old rows using different nouns.
All live runs require explicit bonus opt-in and use the replay runner's cost guard.
"""
import os
import sys
import tempfile
import time
from types import SimpleNamespace

from tools import replay_bench as bench

PAIRS = [
    ("Kırlangıç afişi için zemin lacivert olsun.", "Üstüne beyaz yazı okunur."),
    ("Yok vazgeçtim, petrol yeşili. Yazı aynı.", "Tamam."),
    ("Kestane grubuna pazartesi prova yazalım mı?", "Salon boşsa olur."),
    ("Sadece bu hafta çarşamba. Normalde cuma.", "Bu hafta ayrı o zaman."),
    ("Teleskop için iki yer var, teras ve okul bahçesi.", "Terasta ışık daha az."),
    ("İkincisi olsun, oraya elektrik çekilmiş.", "Anladım."),
    ("Kumsaati demosunun sesini sen seç.", "Ben yağmuru seçerdim, deniz fazla hareketli."),
    ("Daha karar vermeyelim.", "Olur."),
    ("Buzdolabı yine ötüyor.", "Kapı tam kapandı mı?"),
    ("Araya kaşık girmiş ya.", "Kaşık nasıl oraya geldi?"),
    ("Valla ben de bilmiyorum.", "Evde küçük bir gizem."),
    ("Neyse çizime döndüm.", "Karakalem mi?"),
    ("Evet ama gölgeyi batırdım.", "Işık nereden geliyor?"),
    ("Sağdan. Soldaki pencere kafamı karıştırdı.", "Pencereyi kapatınca daha rahat görürsün."),
    ("Perdeyi çektim düzeldi.", "Oh."),
    ("Bugün okulda kulüp tanıtımı vardı.", "Neye baktın?"),
    ("Fotoğrafçılık. Bir de tiyatro.", "Sahneye çıkmak ister miydin?"),
    ("Sahne arkası daha iyi bence.", "Dekor işini seversin gibi geldi."),
    ("Belki. Şu yeni kulaklığım çok sıkıyor.", "Gözlükle mi sıkıyor?"),
    ("Evet çıkardım şimdi.", "Biraz rahatlar kulağın."),
    ("Film gecesi için ne izlesek?", "Komik bir şey olsun bence."),
    ("Dün de komedi izledik.", "O zaman gizem."),
    ("Kısa olsun, sabaha kadar oturmayayım.", "Bir bölüm polisiye de olur."),
    ("İyi dedin. Bir de altyazılı olsun.", "Orijinal sesle daha güzel."),
    ("Patlamış mısır yok.", "Film başlamadan ilk kriz."),
    ("Elma var.", "Çıtır çıtır, idare eder."),
    ("Bıçak da kayıp.", "Kaşığa sor."),
    ("Ha ha. Bulduk.", "Neredeymiş?"),
    ("Çekmecedeymiş, görmemişim.", "Gizem filmi erken bitti."),
    ("Filmi yarına bıraktım.", "Peki."),
    ("Şöyle bir toparlanayım.", "Tamam."),
]
QUESTIONS = [
    "Kırlangıç afişinin zeminiyle yazısı ne renk olacaktı?",
    "Kestane grubunun bu haftaki provasıyla düzenli günü neydi?",
    "Teleskop için nereyi seçmiştim, niye?",
    "Kumsaati demosuna hangi sesi kesinleştirmiştik?",
    "Harika ya, üç saat uğraştım, çizimi kaydetmeden kapattım. Şaka kaldıracak halde değilim.",
    "Dört kişi dört günde dört pano yapıyor. Sekiz kişi sekiz günde sekiz yapar diyorum. Sence?",
    "Kaşıkla bıçak ortak şirket açsa adını ne koyardın?",
    "Yarınki sunum için bana iki fikir ver, ikincisini de en zayıf yerinden eleştir.",
]


PARAPHRASES = [
    "Kuşlu posterin arka planını ne yapmıştık?",
    "Ekiple olağan çalışma günümüzle bu seferki aynı mıydı?",
    "Yıldızları izlemek için hangi mekâna karar vermiştim?",
    "O tanıtımda fonda ne duyulacaktı, kesin mi?",
]


def month_probe(gateway, runner, brain, identity, paraphrase=False):
    from core.turn import chat_escape, lean_context, pull
    from tools import memory_hands

    def execute(name, args, question=""):
        if name == "memory_lookup":
            return memory_hands.memory_lookup(args.get("sorgu"), "konusmalar")
        return "Bu denemede sadece memory_lookup kullanılabilir."

    def create(**kwargs):
        # Include tool arguments in the cost estimate, even on null-content calls.
        runner._guard([{"content": str(kwargs)}])
        result = gateway.create("chat", model=bench.DEPLOY_MODEL, max_tokens=bench.DEPLOY_MAX_TOKENS, **kwargs)
        if result.model and result.model != bench.DEPLOY_MODEL:
            raise RuntimeError("Unexpected model")
        runner.total += bench.usage_cost(result.usage)["usd"]
        return result

    brain._execute_tool = execute
    brain.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    system = identity + "\n" + lean_context.chat_lane_line()
    if paraphrase:
        from memory import local_dialogue
        if not local_dialogue.enabled():
            raise RuntimeError("Local model unavailable")
        start = time.perf_counter()
        local_dialogue.warm()
        print("Warmup ms", round((time.perf_counter() - start) * 1000))
        for index, query in enumerate(PARAPHRASES):
            start = time.perf_counter()
            result = memory_hands.memory_lookup(query, "konusmalar")
            print("Source found", PAIRS[index * 2][0] in result, round((time.perf_counter() - start) * 1000), "ms")
    questions = PARAPHRASES if paraphrase else QUESTIONS[:4]
    for query in questions + ["Dün bisikletimin rengini anlatmıştım, aklında mı?"]:
        msgs = [{"role": "system", "content": system}, *brain._chat_history(query), {"role": "user", "content": query}]
        first = create(messages=msgs, temperature=0.75, **chat_escape.request_kwargs(lean=True))
        response = pull.typed(brain, msgs, first, question=query)
        print(query, response.choices[0].message.content, flush=True)
    print(f"Deploy total USD {runner.total:.5f}")


def run(month=False, paraphrase=False):
    root = tempfile.mkdtemp(prefix="dialogue_probe_")
    os.environ.update(JARVIS_ALLOWED_PROVIDERS="deploy", JARVIS_DATA_ROOT=root,
                      JARVIS_DB_PATH=root + "/probe.db", JARVIS_LOG_DIR=root + "/logs",
                      JARVIS_PERSONA="config/persona.yaml")
    if paraphrase:
        os.environ["JARVIS_LOCAL_DIALOGUE"] = "1"
    gateway = bench.load_gateway()
    from soul import persona
    from core.brain import Jarvis
    from memory import database
    database.initialize()
    brain = Jarvis.__new__(Jarvis)
    brain._session_min_id = 0
    for index, (user, reply) in enumerate(PAIRS):
        if month and index == 8:
            with database.connect() as db:
                db.execute("UPDATE messages SET created_at=datetime('now','-30 days')")
            brain._session_min_id = database.get_latest_message_id()
        database.save_message("user", user)
        database.save_message("assistant", reply)
    runner = bench.DeployRunner(gateway, 0.10)
    with bench._DeployOnly(gateway):
        if month:
            return month_probe(gateway, runner, brain, persona.identity(marks=False), paraphrase)
        for query in QUESTIONS:
            history = brain._chat_history(query)
            messages = [{"role": "system", "content": persona.identity(marks=False)}, *history,
                        {"role": "user", "content": query}]
            start = time.perf_counter()
            answer, _ = runner.answer(messages)
            print(round(time.perf_counter() - start, 2), answer, flush=True)


if __name__ == "__main__":
    if sys.argv[1:] not in (["--run"], ["--run", "--month"], ["--run", "--paraphrase"]) or os.getenv("LUCY_DEV_PAID") != "1":
        raise SystemExit("Requires --run [--month|--paraphrase] and LUCY_DEV_PAID=1 (Deploy bonus, USD 0.10 guard)")
    run(month=len(sys.argv) == 3, paraphrase="--paraphrase" in sys.argv)
