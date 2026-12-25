"""Lucy'nin yetenek kataloğu — anlaşılan hedeften şerit + araçlar + ipucu (ADR-043 A3b; plan §6D).

Eskiden Eray'ın sözüne hangi şeritte ve hangi araçlarla karşılık verileceğine kelime sistemleri karar veriyordu
(`fast_lane` fiil kalıbı, router JSON + kalıp yedeği, `tool_policy` kuralları). Şimdi anlama katmanı her hedefin
hangi YETENEK ailesiyle yapılacağını söyler (`Hedef.yetenek`); bu katalog aileyi Lucy'nin araçlarına bağlar.
Katalog bir arayüzdür, anlamı sınırlamaz: bilinmeyen iş `diger`'dir ve beyne tüm araçlar verilir (model seçer).

Yeni yetenek = buraya bir aile (ve `schema.YETENEKLER`'e adı) ya da var olan aileye araç. Saf modül: durum yazmaz.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from core.jarvis_log import swallowed as _swallowed


def _kayit():
    """Araç kaydı (`core/arac`; spec 2026-11-22 §5): aileye/çekirdeğe kendini bildiren çekirdek araçlar. Aileler
    kendiliğinden kaydolmaz (anlama şeması kavramı: `schema.YETENEKLER`)."""
    try:
        from core.arac import kayit

        return kayit
    except ImportError:
        return None

# Her araç turunda görünür kalan çekirdek (eskiden `tool_policy.ALWAYS`; tek kaynak artık burası).
# windows/ui_tree/read_text bilinçli YOK: "ekranda ne var" gibi sorularda gereksiz zincir kuruyordu.
# A2: sekme ve video bulma her zaman sunulur ("videoyu kapat" eskiden close_app kuralına düşüyordu).
CORE_TOOLS = frozenset({
    "open_target", "run_powershell", "get_active_context",
    "see_screen", "watch_context", "media_control",
    "web_search", "list_dir", "read_file", "write_file", "edit_file",
    "youtube_find", "browser_tab",
}) | (_kayit().cekirdek_araclar() if _kayit() is not None else frozenset())

_MANAGE = frozenset({"schedule_job", "list_scheduled_jobs", "cancel_scheduled_job", "list_background_tasks",
                     "cancel_background_task", "stop_video_commentary"})   # core.brain_policy.MANAGE_TOOL_NAMES


@dataclass(frozen=True)
class Yetenek:
    ad: str
    tanim: str                 # anlama istemine girer (modelin aileyi seçmesi için)
    serit: str                 # "tool" | "chat" | "manage"
    araclar: frozenset | None  # None → tüm araçlar (model seçer); boş → araç gerekmez
    ipucu: str = ""            # beyne kullanım ipucu (eskiden tool_policy kurallarındaydı)


def _y(ad, tanim, serit, araclar, ipucu=""):
    return ad, Yetenek(ad, tanim, serit, None if araclar is None else frozenset(araclar), ipucu)


def _kirmizi_cizgi_v1() -> bool:
    """Adım 4 Görev 7: onay anlatımı bayrağa bağlı (süreç boyunca sabit; istem öneki önbelleği korunur)."""
    try:
        from core import config

        return bool(config.get("kirmizi_cizgi.v1"))
    except (ImportError, KeyError, ValueError):
        return False


def silme_ipucu(v1: bool) -> str:
    """`silme` ailesinin ipucu; `v1` açıkken kalıcı silmenin çizgi onayını sistemin sorduğu eklenir."""
    base = ("Silmek için `delete_file` (geri dönüşüm kutusu; geri alınabilir). Dosya bulunamazsa tahminle başka dosya "
            "silme; `list_dir` ile benzerlerine bakıp Eray'a hangisi olduğunu sor.")
    return base + (" Çöpe silme onaysızdır; kalıcı silme gerekirse sistem çizgi onayı sorar." if v1 else "")


CATALOG: dict[str, Yetenek] = dict([
    _y("video", "YouTube'da video bulmak, açmak, izletmek", "tool",
       {"youtube_find", "browser_tab", "watch_context", "media_control", "page_state", "screen_click"},
       "`youtube_find` ile adaylara bak (kanal doğru adla; güncel istekte siralama='yeni'), Eray'ın isteğine uyanı SEÇ "
       "ve `browser_tab` ile aç (öncekinin yerine ise nerede='ayni')."),
    _y("sekme", "tarayıcı sekmesini ya da sekmede açık videoyu/sayfayı açmak, kapatmak, değiştirmek", "tool",
       {"browser_tab", "open_target", "page_state", "screen_click"},
       "Sekme işleri için `browser_tab` (ac/kapat/durum); tarayıcının tamamını kapatma. Sonuç 'DOĞRULANAMADI' ise "
       "'kapattım' deme."),
    _y("uygulama", "bir programı ya da pencereyi açmak, kapatmak ve içinde işlem yapmak, tıklamak, yazı yazmak", "tool",
       {"open_target", "close_app", "browser_close", "browser_tab", "get_active_context", "page_state",
        "screen_click", "inspect_ui_tree", "click_ui_element", "type_into_ui_element"},
       "Açmak için `open_target`. Bir sekmeyi/videoyu kapatmak için `browser_tab` (eylem='kapat'); uygulamanın TAMAMI "
       "için `close_app` (run_powershell Stop-Process ya da tıklama DEĞİL). Sonuç 'DOĞRULANAMADI' ise 'kapattım' deme. "
       "Uygulama içinde 3-vites hız sırası: (1) Standart Windows uygulamalarında (Not Defteri, Ayarlar, dosya gezgini vb.) "
       "önce hızlı UIA/doğrudan girdi araçlarını kullan (`type_text`, `press_keys`, `type_into_ui_element`, "
       "`click_ui_element`, gerekirse `inspect_ui_tree`; hedef pencereyi `window` parametresiyle ver); "
       "(2) UIA'nın göremediği sabit görsel arayüzlerde varsa `ekranda_yap`, hareketli hedeflerde `live_control`; "
       "(3) 3B/gerçek zamanlı oyunlarda `live_control`."),
    _y("medya", "çalan müziği/videoyu oynatmak, duraklatmak, sonraki/önceki, çalan şeyin (müzik, video, oyun) ya da bilgisayarın ses düzeyi (kapatmak değil)", "tool",
       {"media_control"},
       "Medya işleri için `media_control` kullan; pencere/ekran araçlarıyla dolaşma."),
    _y("ekran", "ekranda ne olduğuna bakmak, ekrandaki yazıyı/hatayı okumak; Eray ekrandaki bir şeyi (ayar, seçenek, menü) gösterip ona göre cevap istiyorsa o şeye bakmak", "tool", {"see_screen", "watch_context"},
       "Ekli güncel görüntüyü kullan. Yoksa, yetersizse veya ekran değiştiyse `see_screen` (gerekirse monitor=2), izlenen içerik için `watch_context`. Gördüğün dışında uydurma; "
       "göremiyorsan bunu söyle. Bir penceredeki öğeleri numaralı GPU çapalarıyla canlı incelemek için `live_control` "
       "(action='inspect') kullanılabilir."),
    # 2026-12-13 (QUARANTINE_RC F4): handing her a game is its own goal, not a screen look (a screen family taints the turn
    # with the automatic look and puts `play_session` outside the understood scope). `play_session` and `window_control` join via `aileler`.
    _y("oyun", "Eray'ın bir oyunu Lucy'ye devretmesi: oyunu onun oynamasını istemesi (\"şu oyunu sen oyna\", \"ben "
       "gelene kadar oyna\", \"oyunu sana bırakıyorum\"); oyunu yalnız açmak ya da kapatmak değil", "tool",
       {"get_active_context"},
       "Oyunu canlı görmek ve oynamak için doğrudan `live_control` (action='run', seconds=90, window=..., goal=...) "
       "kullan. Hedefi, yasakları ve bitiş ölçütünü aktar. Strateji gerekiyorsa strategic=true seç (gereksiz inspect veya "
       "tuş basma ile vakit kaybetme). Kanıtsız bitişte otomatik yeniden başlatma. Durdurmak için action='stop'. Oturum başlamadan oynadığını söyleme."),
    _y("anlatim", "izlenen videoyu sürekli anlatmak/yorumlamak ya da bunu bırakmak", "tool",
       {"start_video_commentary", "stop_video_commentary", "watch_context", "see_screen"},
       "Sürekli anlatım için `start_video_commentary` (mode=\"anlatim\"); anlatım yalnız `watch_context`/`see_screen` "
       "kanıtına dayanır, görmediğini anlatma."),
    _y("dosya", "dosya/klasör okumak, yazmak, düzenlemek, listelemek, taşımak; not almak, bir şeyi yazıya geçirmek",
       "tool",
       {"list_dir", "read_file", "write_file", "edit_file", "search_files", "run_powershell"},
       "Dosya yolları biliniyorsa doğrudan oku veya yaz. Sadece dosya işinde tarayıcı ya da ekran gerekmez."),
    # run_powershell: kalıcı silme onunla yapılır (araç istemi "Remove-Item"); Adım 4 Görev 8 kapsam denetimi aile
    # araç kümesine bakar (çekirdek araç kümesine zaten giriyordu — modelin gördüğü araçlar değişmez).
    _y("silme", "dosya ya da klasör silmek", "tool", {"delete_file", "list_dir", "search_files", "run_powershell"},
       silme_ipucu(_kirmizi_cizgi_v1())),
    _y("geri_getirme", "silinmiş bir şeyi geri dönüşüm kutusundan geri getirmek", "tool", {"restore_file", "list_dir"},
       "Geri getirmek için `restore_file` (ad yeter; özgün yerine döner, doğrular). Birden fazla eşleşme ya da BULUNAMADI "
       "dönerse tahmin etme, Eray'a sor."),
    _y("web", "internette güncel bilgi aramak (haber, kur, hava, skor, fiyat, yeni çıkan şeyler)", "tool",
       {"web_search"}, "Güncel bilgi için `web_search` kullan; tarayıcı otomasyonuna gerek yok."),
    _y("tarayici", "verilen adresleri okumak, karşılaştırmak, bir sitede gezinmek, tıklamak, form doldurmak, giriş yapmak, indirmek", "tool",
       {"browser_open", "browser_state", "browser_click", "browser_type", "browser_scroll", "browser_back",
        "browser_close", "browser_tab", "page_state", "screen_click"},
       "Verilen birden çok adresi okumak için tek `browser_compare` çağrısı yeterli. "
       "`browser_open`, tıklama, yazma ve kaydırma güncel sayfayı da döndürür. Sonuçtaki numaralarla devam et. "
       "`browser_state` yalnız yeniden bakmak gerektiğinde."),
    _y("zamanlama", "hatırlatma, alarm, ileri bir zamana iş kurmak", "tool",
       {"schedule_job", "list_scheduled_jobs", "cancel_scheduled_job"},
       "Zamanlama için `schedule_job` (veya liste/iptal) kullan."),
    _y("is_yonetimi", "bekleyen/çalışan bir iş ya da hatırlatma hakkında durum, iptal, değişiklik", "manage", _MANAGE,
       "Bekleyen işler ve hatırlatmalar için listele/iptal/değiştir araçlarını kullan."),
    _y("arka_plan", "uzun sürecek, çok adımlı ve Eray'ın ek bilgisi beklemeden tamamlanana kadar kendi kendine sürecek "
       "bir işi arka planda yürütmek (dosya, komut, tarayıcı ya da birkaç uygulamayı kapsayan işler dahil)", "tool",
       {"start_background_task"},
       "İş uzun sürecek ve çok adımlı, kendiliğinden tamamlanacak: doğrudan tek adımlık dosya/komut/tarayıcı eylemi "
       "yapma; `start_background_task` ile arka plana at, ön yüzde sohbeti kesme."),
    _y("bellek", "Lucy'nin bir şeyi yalnız kendi aklında tutması, tek bir şeyi unutması ya da birlikte geçmişte ne "
       "yaptık/konuştuk sorusunu (dün, geçen hafta) kayıtlarından hatırlaması (bilgisayarda iş yok). "
       "'Not al', 'not et', 'bir yere yaz' → bellek DEĞİL, dosya (Eray yazılı not ister)", "tool", set(),
       # T6: tool lane so the remember/lookup hands (core/arac/bellek.py, joined via `aileler`) are reachable; "kept
       # in mind" is said only on a verified write (it used to be a chat turn that relied on the learner).
       "Aklında tutman istenen şeyi `remember_fact` ile kaydet; kayıt numarası dönmeden 'aklımda tuttum' deme. "
       "Aklından çıkan bir ayrıntıyı tahmin etme, `memory_lookup` ile ara."),
    _y("unutma", "Lucy'nin BÜTÜN belleğini (konuşmalar, öğrendikleri) kalıcı olarak silmek", "tool",
       {"forget_all_memory"},
       "`forget_all_memory` geri alınamaz ve her zaman Eray'ın onayıyla çalışır; onay sorusunu sistem sorar. Sonuçtaki "
       "silinen kayıt sayısını dürüstçe söyle."),
    # Health slice C2 (2026-11-22): Lucy's own code / version / what changed in her. The tool joins via its
    # `aileler` declaration (core/arac/sistem.py), so the catalog set itself stays empty.
    _y("oz_kod", "Lucy'nin kendi kodunda/sürümünde/yeteneklerinde neyin değiştiğine, kendinde yeni ne olduğuna bakmak",
       "tool", set(),
       "Kendi kodundaki değişiklikleri `inspect_own_code_changes` ile oku; rapordakini anlat, tahmin etme."),
    # 2026-12-12: her own moves; the tools join through their `aileler` declaration (core/arac/hareket.py).
    _y("hareket", "Lucy'nin kendi bedeni için yeni hareket/jest/dans uydurması, denemesi, düzeltmesi, saklaması, silmesi "
       "ya da uydurduğu hareketi göstermesi ya da kendi hareketine/görünüşüne dışarıdan bakması "
       "(hazır hareket isteği hizli_eylem beden'dir)", "tool", set(),
       "Yeni hareket için `create_move` (script vermeden çağırırsan yazı kılavuzu gelir; ilk seferde oku), `try_move` ile "
       "bedeninde dene, beğenirsen `keep_move`. 'Oynattım' yalnız `try_move` 'DOĞRULANDI' derse. Kendi saklı hareketini "
       "göstermek için `list_moves` ile id'ye bak, `try_move` ile oynat. Bir hareketin ya da şu anki duruşunun dışarıdan "
       "nasıl göründüğüne `kendime_bak` ile bak; tahmin etme."),
    _y("sistem", "PowerShell/komut, program kurmak/güncellemek, kod çalıştırmak, sistem ayarı; Lucy'nin KENDİ konuşma "
       "sesinin düzeyini ayarlamak (Eray düzeyi açıkça isterse: \"sesini biraz kıs\", \"%70 yap\"); Lucy'nin KENDİ "
       "bedeninin ekran paylaşımında, yayında ve ekran kaydında görünmesini açmak ya da kapatmak (\"yayında görün\", "
       "\"yayında gizlen\", \"kayıtta çıkma\"); bilgisayarda az önce "
       "ne açıldı/başladı/kapandı (süreç geçmişi) sorusu", "tool", None,
       "Bilgisayarda az önce ne açılıp kapandığı sorulursa `recent_processes` ile süreç halkasına bak; konuşma "
       "belleğinden tahmin etme. Kendi konuşma sesinin düzeyi `system_settings` action=voice ile ayarlanır "
       "(Windows sesine dokunmaz). Bedeninin yayında/kayıtta görünmesi `capture_visibility` ile açılıp kapanır; sonucu "
       "araç doğrular."),
    _y("diger", "yukarıdakilerin hiçbiri ya da emin değilsin", "tool", None),
])


def _kayit_aileleri(cat: dict) -> dict:
    """Kayıt araçları bildirdikleri ailelerin araç kümesine katılır (birleşim; aynı adlar → birebir eski katalog)."""
    k = _kayit()
    if k is None:
        return cat
    out = {}
    for ad, y in cat.items():
        ek = k.aile_araclari(ad) if y.araclar is not None else frozenset()
        out[ad] = replace(y, araclar=y.araclar | ek) if ek - (y.araclar or frozenset()) else y
    return out


CATALOG = _kayit_aileleri(CATALOG)

# Hızlı işler tam turda yapılırsa (telefon/klavye yolu ya da güvenli liste dışı uygulama) hangi aileyle yapılır.
HIZLI_AILE = {"medya_sonraki": "medya", "medya_onceki": "medya", "medya_oynat_duraklat": "medya", "ses_ac": "medya",
               "ses_kis": "medya", "uygulama_ac": "uygulama"}


def prompt_lines() -> str:
    """Anlama istemi için aile listesi (tek kaynak)."""
    return "; ".join(f"{y.ad}={y.tanim}" for y in CATALOG.values())


@dataclass(frozen=True)
class Plan:
    lane: str                  # "chat" | "tool" | "manage"
    families: tuple
    tools: frozenset | None    # None → tüm araçlar
    hint: str
    prefetch: dict | None
    query: str
    continuing: bool = False   # A3c: Lucy'nin netleştirme sorusuna cevap → açık işin devamı
    job_id: str = ""           # tur 7: devam edilen işin defterdeki kimliği (yeni iş açılmaz; sonuç bu işe yazılır)
    order: tuple = ()          # MM5: understood start order, ((sonra_is_id, oncelik), ...) per job goal that has one
    no_job: bool = False       # the turn opens no ledger job (a report on a job control that did not happen)
    kanal: str = ""            # follow-up of a clarification: the door the first request came in by (the turn keeps the stricter)

    def as_policy(self) -> dict:
        """Beynin araç politikası biçimi (eski `tool_policy.advice` ile aynı alanlar)."""
        hint = (f"Anlaşılan istek: {self.query}. " if self.query else "") + self.hint
        return {"rule": "anlam:" + ",".join(self.families), "tools": set(self.tools) if self.tools else None,
                "hint": hint.strip(), "prefetch": self.prefetch, "families": tuple(self.families)}

    def route_info(self) -> dict:
        from core.router import IntentType

        if self.lane == "chat":
            intent = IntentType.CHAT
        elif set(self.families) <= {"ekran"}:
            intent = IntentType.VISION
        elif set(self.families) <= {"web"}:
            intent = IntentType.WEB_SEARCH
        else:
            intent = IntentType.COMPUTER_TASK
        return {"intent": intent, "needs_tools": self.lane != "chat", "query": self.query}


def followup_plan(goal: str, extra: str, base: Plan | None, job_id: str = "", kanal: str = "") -> Plan:
    """Açık işin devamı (Eray netleştirme sorusunu cevapladı): işin kendisi (defter kimliğiyle) + Eray'ın bilgisi,
    araç şeridi. `kanal`: the door the first request came in by (`lane.note_followup_door` raises the turn's door to it)."""
    query = f"{goal} — Eray'ın ek bilgisi: {extra}"
    hint = f"Açık işin devamı: «{goal}». Eray'ın ek bilgisi: {extra}. İşi şimdi yap ya da yapamazsan dürüstçe söyle."
    if base is not None and base.lane != "chat":
        return Plan(lane=base.lane, families=base.families, tools=base.tools, hint=(hint + " " + base.hint).strip(),
                    prefetch=base.prefetch, query=query, continuing=True, job_id=job_id, order=base.order, kanal=kanal)
    return Plan(lane="tool", families=("diger",), tools=None, hint=hint, prefetch=None, query=query, continuing=True,
                job_id=job_id, kanal=kanal)


def resume_plan(item: dict) -> Plan:
    """Eray told Lucy to carry on with one of his open jobs and nothing resumed it (no mission behind it: it was an
    inline turn that ended failed / open / cut short). The turn is the job's own work again: tool lane, the same ledger
    item (no duplicate), with the goal and her last report in front of her. The hint is a fact + the way to be honest;
    what to try is hers."""
    goal = " ".join(str(item.get("goal") or "").split())
    last = " ".join(str(item.get("last") or "").split())
    hint = (f"Eray açık işine devam etmeni istedi: «{goal}»."
            + (f" Bu işte son durumun: «{last}»." if last else "")
            + " İşi şimdi gerçekten yap: önceki denemede yapılamayanı başka bir yoldan dene; kendi sonucunu kendin "
              "doğrula. Yapamazsan nedenini dürüstçe söyle. Yapmadan «yapıyorum» ya da «yaptım» deme.")
    return Plan(lane="tool", families=("diger",), tools=None, hint=hint, prefetch=None, query=goal, continuing=True,
                job_id=str(item.get("id") or ""))


def resume_choice_plan(items: list) -> Plan:
    """«devam et» with no job named, nothing of hers cut off mid-sentence, and several of Eray's open jobs a tool turn
    could carry on. Which one he means is Lucy's judgement (a work turn with the list), not a chat guess; the turn opens
    no job of its own (the one she picks keeps its own ledger line)."""
    lines = []
    for it in items[:4]:
        goal = " ".join(str(it.get("goal") or "").split())[:100]
        last = " ".join(str(it.get("last") or "").split())[:100]
        lines.append(f"«{goal}» ({it.get('status')}" + (f"; son durum: {last}" if last else "") + ")")
    hint = ("Eray «devam et» dedi ama hangi işi kastettiği belli değil; kestiğin bir cümle de yok. Açık işlerin: "
            + "; ".join(lines) + ". Hangisi olduğu belliyse onu şimdi gerçekten yap; belli değilse hangisini kastettiğini "
            "sor. Yapmadan «yapıyorum» ya da «yaptım» deme.")
    return Plan(lane="tool", families=("diger",), tools=None, hint=hint, prefetch=None, query="açık işe devam",
                continuing=False, no_job=True)


def control_plan(anlam) -> Plan | None:
    """A job control Eray asked for that did not happen and has no job to pick up (beklet; devam_et / oncele of a job
    the engine does not own or that is closed). The honest outcome must reach whichever model speaks, and a chat-lane
    plan's hint never reaches the brain: so it is a tool-lane turn (the job-management hands are there to look) that
    carries `_control_hints`. Opens no ledger job. None when there is no such control."""
    from core.turn.interruption import unmet_controls

    if not unmet_controls(anlam):
        return None
    hints = _control_hints(anlam) or ["Eray bir işi denetlemek istedi ama hangi iş olduğu doğrulanamadı; hiçbir işe "
                                      "dokunmadın."]
    tools =frozenset(CORE_TOOLS) | _MANAGE
    return Plan(lane="tool", families=("is_yonetimi",), tools=tools,
                hint=" ".join(hints + ["İş istenmişti: yapılmadıysa «yapıyorum» deme; ne yapabildiğini gerçek durumla söyle."]),
                prefetch=None, query=anlam.anlam, no_job=True)


def _zincir_bagli() -> bool:
    """Is the chained start real right now? Only the task engine (G-SEC flag) orders background jobs."""
    try:
        from core import task_engine

        return bool(task_engine.enabled())
    except (ImportError, AttributeError):
        return False


def _order_hints(anlam) -> list[str]:
    """v11: the order Eray gave for a new job (`Hedef.sonra_is_id` / `oncelik`), told to Lucy's brain as facts. The
    chained start itself belongs to the task engine (hooks.start after=/oncelik=, MM5); nothing here starts a job."""
    out: list[str] = []
    for h in getattr(anlam, "hedefler", ()) or ():
        ne = " ".join(p for p in (h.eylem, h.nesne) if p)[:80]
        if h.sonra_is_id and _zincir_bagli():
            # MM5: start_background_task chains it for real (brain_exec passes the understood order to hooks.start).
            out.append(f"Eray «{ne}» işini {h.sonra_is_id} işi bittikten sonra istiyor; kendin çalıştırma, "
                       f"start_background_task ile ver: görev motoru onu o iş kanıtla bitince başlatır.")
        elif h.sonra_is_id:   # engine off: the legacy background runner has no order
            out.append(f"Eray «{ne}» işini {h.sonra_is_id} işi bittikten sonra istiyor; o iş bitmeden başlatma. "
                       f"Sıralı başlatma şu an bağlı değil: bitince kendiliğinden başlatacağına söz verme.")
        elif h.sonra_is_id_gecersiz:
            out.append(f"Eray «{ne}» işini başka bir iş bitince istiyor ama hangi iş olduğu anlaşılmadı; başlatmadan "
                       f"önce ona hangi işi kastettiğini sor.")
        if h.oncelik == "hemen":
            out.append(f"Eray «{ne}» işini sıradaki işlerden önce, hemen istiyor.")
    return out


def _control_hints(anlam) -> list[str]:
    """v11/MM5: a job control Eray asked for (beklet/devam_et/oncele with is_id) in a turn that also carries work.
    The hint is the REAL outcome `apply_changes` got from `hooks.kontrol` for this Anlam (`interruption.control_result`):
    done -> say it was done; not done / not applied -> quote the honest text, never claim it. Tool-lane turns only (a
    chat-lane plan's hint never reaches the brain); a control alone is answered by turn_control
    `_reply_if_only_change`."""
    from core.turn.interruption import control_result

    out: list[str] = []
    for d in anlam.changes():
        if d.tur not in ("beklet", "devam_et", "oncele") or not d.is_id:
            continue
        r = control_result(anlam, d)
        sonuc = " ".join(str((r or {}).get("sonuc") or "").split())[:200]
        if r is not None and r.get("ok") is True:
            out.append(f"Eray {d.is_id} işi için «{d.tur}» istedi; görev denetimi uyguladı: {sonuc} "
                       f"Bunu kendi sözünle kısaca söyle; fazlasını ekleme.")
        elif r is not None:
            out.append(f"Eray {d.is_id} işi için «{d.tur}» istedi; görev denetimi bunu uygulamadı ({sonuc}): yaptım "
                       f"deme, yapamadığını kendi sözünle söyle.")
        else:
            out.append(f"Eray {d.is_id} işi için «{d.tur}» istedi; görev denetimi bunu uygulamadı: yaptım deme, "
                       f"henüz yapamadığını kendi sözünle söyle.")
    return out


def control_facts(anlam) -> list[str]:
    """The real job-control outcomes of this Anlam (`_control_hints`) for any lane: the brain's dynamic block and the
    critic's evidence (eval 2026-12-13 i2: a chat-lane turn that reached for its hands never heard that the `beklet` it
    was asked for was not applied, and said "erteledim"). Never raises."""
    try:
        return _control_hints(anlam) if anlam is not None else []
    except (AttributeError, TypeError, ValueError, KeyError, ImportError):
        _swallowed()
        return []


def _chat(query: str = "") -> Plan:
    return Plan(lane="chat", families=(), tools=frozenset(), hint="", prefetch=None, query=query)


def plan_for(anlam) -> Plan | None:
    """Anlamdan tur planı. Anlam yoksa None: beyin sözü kendisi anlar (kelime yedeği yok)."""
    if anlam is None:
        return None
    from core.understanding.turn import decide_turn

    query = "; ".join(
        " ".join(p for p in (h.eylem, h.nesne, f"({', '.join(h.kisitlar)})" if h.kisitlar else "") if p)
        for h in anlam.hedefler) or ""
    # Söz Lucy'ye değilse, yalnız geri bildirimse ya da uyku/kapanma/devamsa araç yok (ses döngüsü turu yönetir).
    if decide_turn(anlam) not in ("cevap", "hizli"):
        return _chat(query)
    families: list[str] = []
    for h in anlam.hedefler:
        fam = h.yetenek if h.yetenek in CATALOG else "diger"
        if fam not in families:
            families.append(fam)
    for q in anlam.hizli_eylem:
        fam = HIZLI_AILE.get(q.ad)
        if fam and fam in CATALOG and fam not in families:
            families.append(fam)
    if anlam.guncel_bilgi_gerekir and "web" not in families:
        families.append("web")
    work = [f for f in families if CATALOG[f].serit != "chat"]
    if not work:
        return _chat(query)
    lane = "manage" if all(CATALOG[f].serit == "manage" for f in work) else "tool"
    tools: frozenset | None = frozenset(CORE_TOOLS)
    for f in work:
        extra = CATALOG[f].araclar
        tools = None if (tools is None or extra is None) else tools | extra
    hints: list[str] = []
    for f in work:
        if CATALOG[f].ipucu and CATALOG[f].ipucu not in hints:
            hints.append(CATALOG[f].ipucu)
    k = _kayit()
    if k is not None:   # araç başına ipucu (kayıt sırasıyla), aile ipuçlarının ardından
        aile_araclari: set = set()
        for f in work:
            aile_araclari |= k.aile_araclari(f)
        hints += [h for h in k.ipuclari(aile_araclari) if h not in hints]
    from core.understanding.turn import held_drop

    if held_drop(anlam):   # tur 7 R7-3: açık hedef yapılır; belirsiz vazgec bekler — Lucy hangi işi diye sorar
        hints.append(f"Eray bir işinden vazgeçtiğini de söyledi ama hangisi belli değil; hiçbir işi kapatmadın. "
                     f"Ona sor: {anlam.netlestir}")
    for goal in anlam.hedefler:
        if goal.kisitlar:
            hints.append("Bu hedefin sınırları (kullanıcı sözüyle karşılaştır): "
                         + " / ".join(str(k)[:140] for k in goal.kisitlar[:6]))
    hints += _order_hints(anlam) + _control_hints(anlam)
    prefetch = None
    if len(anlam.hedefler) == 1 and anlam.hedefler[0].yetenek == "video" and anlam.hedefler[0].nesne:
        h = anlam.hedefler[0]
        # Yalnız ADAY arar (R0); seçip açmayı Lucy yapar.
        prefetch = {"name": "youtube_find", "args": {
            "sorgu": h.nesne, "siralama": "yeni" if (h.guncel or anlam.guncel_bilgi_gerekir) else "alaka"}}
    order = tuple((str(h.sonra_is_id or ""), "hemen" if h.oncelik == "hemen" else "")
                  for h in anlam.hedefler if h.sonra_is_id or h.oncelik == "hemen")
    return Plan(lane=lane, families=tuple(work), tools=tools, hint=" ".join(hints), prefetch=prefetch,
                query=query or anlam.anlam, order=order)
