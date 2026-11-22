"""Görev Motoru yöneticisi: planla → yürüt → adım doğrula → (2. deneme → yeniden plan) → son doğrulama → bildir.

ADR-041 S4. Dış dünya bağlantıları kanca olarak verilir (S5/S6'da gerçek ses kanalına bağlanır; testte sahte):
    approver(soru, görev) -> True/False/None   None = şu an cevap yok (Eray yok/sessiz) → görev bekler, ret SAYILMAZ
    external(ad, args) -> str                 dış (beyin) araçlarının HAM dağıtıcısı — kapı motorda (Görev 9)
    asker(soru, görev) -> str|None            netleştirme sorusu
    notifier(yük)                             kilometre taşı (voice.VoicePolicy süzer)
    on_progress(görev, satır)                 tek satırlık durum (TaskRecord.progress / etkinlik ayrıntısı)
    on_finished(görev)                        öğrenme/özet/duygu (S7)
Onay kanalı hiç yoksa (approver=None) korunan işler REDDEDİLİR (G-SEC ölçüt b).

Başarı yalnız doğrulayıcı kanıtıyla: adım kontrolleri ve son başarı ölçütleri `verify.py`'den geçmeden hiçbir şey
"tamamlandı" olmaz; işçinin cümlesi kanıt sayılmaz.

Adım 4 Görev 9 (`kirmizi_cizgi.v1`; E10, F12) — TEK KARAR OTORİTESİ: bayrak açıkken adımın her araç çağrısı (proje
araçları + dış/beyin araçları) ve doğrulayıcının kod çalıştırması `core.redline.red_line(araç, argümanlar, görevin
yetkisi, ctx)`'ten geçer (`_tek_kapi`); RUN/R2 soruları, `RUN_QUESTION` ve `mission.untrusted` bu yolda YOK:
- çizgi dışı iş (proje kodu çalıştırma, projeye paket kurma K15, dosya yazma) SORULMAZ (ADR-036);
- `ctx`: çalışma klasörü (`cwd`), proje taraması (`tarama`: kişisel yolu silen kod → yıkım), görev kutusunun taşıma
  örtüsü (`tasinan`) ve iz kutusu (`kutu`); görevin yetkisi + izi `Mission.yetki`/`koken`'den görev kutusuna
  (`provenance.task_scope`) — başlatan turdan BAŞLATMA anında devralınır (R13-1);
- kararın sonucu beyinle aynı eşlemeyle (`core/brain_exec`): onay → `approver` (soru `mind/approval` ile `Karar.ne`'den;
  ADR-049 kanal kuralları `tool_guard.approval_channel`: kanal yok → ret, acil durdurma, iptal; evet sonrası yeniden
  karar); taslak/yapma/karantina → çalışmaz, dürüst sonuç (sorulmaz); ertele ya da cevapsız onay (`approver` None) →
  bekleyen-onay kaydı + görevde `bekleyen_onaylar`, adım `onay_bekliyor`, görev öteki adımlarla SÜRER ve sonunda kalıcı
  `onay_bekliyor` olur (F12) — meşgul bekleme yok; Eray'ın "hayır"ı görev boyunca hatırlanır;
- dış araç sonucu görev kutusunun iz kaydına girer ve işçiye `<dis_veri>` sınırıyla gider (Görev 8 kuralı).

Adım 4 Görev 10 (K17): Lucy'nin kendi görevinde (`lucy_hedefi`) Eray buradayken ekranda iz bırakan adım (gui / gezinme;
`core/brain_exec._k17_bekle`, beyinle tek kaynak) çalışmaz; işçi terminal/dosya/ağ işini sürdürür. Adım bu yüzden
doğrulanamadıysa deneme sayılmaz: görev `duraklatıldı` ("Eray burada; görsel adım bekliyor") olur, Eray uzaklaşınca
adım yeniden denenir (iptal ve görevin süresi bekleyişi keser).
"""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

from core.task_engine import planner, scan, step_runner, tek_karar, verify, voice, workspace, ws_tools
from core.task_engine.mission import MAX_REPLANS, MAX_STEP_ATTEMPTS, Mission, MissionStore, PhaseError
from core.task_engine.proc import kill_tree
from core.tool_registry import REGISTRY
from core.turn import provenance

VISIBLE_TOOLS = {"proje_editorde_ac", "proje_tarayicida_ac"}
UNTRUSTED_EXTERNAL = {"web_search", "browser_open", "browser_state", "read_file", "see_screen"}   # eski yol
RUN_QUESTION = ("Yazdığım kodu bu görev boyunca çalıştırıp denememe izin veriyor musun? "
                "(Görev başına bir kez soruyorum; kod yalnız proje klasöründe çalışır.)")   # eski yol (bayrak kapalı)
_T4_ARGLARI = ("path", "file_path", "target", "directory")   # dış araçta T4 kum havuzu (beyinle aynı alanlar)
# Mühendislik (davranış sayısı DEĞİL): K17 bekleyişinde varlık otoritesinin yeniden yoklanma aralığı (sn); bekleyiş
# iptal olayıyla da kesilir (`cancel_event.wait`), meşgul döngü değildir.
_GORSEL_YOKLAMA_SN = 2.0


def _karar_olgulari() -> dict:
    """`red_line` kararının ek olguları: üretimde boş (gerçek makine, salt okunur yoklama; varlık `presence`'tan,
    yargıç `judge.enabled()` ise). Testler varlığı ve yargıcı verir (`core/brain_exec._redline_facts` ile aynı kalıp)."""
    return {}


class Engel:
    """Kapının çalıştırmama sonucu: bool gibi False + `note` (işçiye giden dürüst araç sonucu)."""
    __slots__ = ("note",)

    def __init__(self, note: str):
        self.note = str(note or "")

    def __bool__(self) -> bool:
        return False


def _beyin_eslemesi() -> SimpleNamespace:
    """Karar → sonuç eşlemesi beyinle TEK kaynaktan (`core/brain_exec`, Görev 7/8; kopya yok): dürüst "YAPILMADI"
    sonuçları (`_yapilmadi`; ertele → `tool_guard` bekleyen-onay kaydı), dış sonucun iz kaydı + veri sınırı
    (`_icerik_sonucu`), hazırlık (anlık görüntü / HKCU reg export: `ToolExecutorMixin._hazirla`, görev kimliğiyle),
    tekrar imzası (`_imza`, `_gerekce` hariç) ve karantina imzalarının kutu anahtarı. Geç içe aktarılır: bayrak
    kapalıyken görev motoru beyni yüklemez."""
    from core import brain_exec as B
    from core.brain_util import _REPEAT_GUARD_LIMIT

    def hazirla(adimlar, kimlik: str) -> tuple:
        vekil: Any = SimpleNamespace(_agent_task_id=str(kimlik or ""))   # `_hazirla` yalnız görev kimliğini okur
        return B.ToolExecutorMixin._hazirla(vekil, adimlar)

    return SimpleNamespace(yapilmadi=B._yapilmadi, icerik=B._icerik_sonucu, imza=B.ToolExecutorMixin._imza,
                           hazirla=hazirla, karantina_anahtari=B._KARANTINA_IMZALARI, yedek_notu=B._YEDEK_NOTU,
                           tekrar_siniri=_REPEAT_GUARD_LIMIT, esc=B._is_esc_pressed,
                           k17=B._k17_bekle, k17_bekler=B._k17_bekler, gorsel_bekliyor=B.GORSEL_BEKLIYOR,
                           imza_karar=B._imza_karar, onay_degisti=B._onay_degisti, yedek_yeniden=B._yedek_yeniden)


def _gorev_yetkisi(y: provenance.Yetki | None) -> dict | None:
    """Görevin kaydedilen yetkisi. Turun aileleri KORUNUR ve görevin kendi araç kümesi örtük aile olarak eklenir
    (düzeltme 1, karar 3: `icerik.GOREV_AILESI` = `ws_tools.TOOL_NAMES`): proje adımları görevin kapsamındadır, dış
    araçların kapsamını turun aileleri belirler. Aileler boşsa (kapsam bilinmiyor) boş kalır — eklemek kapsamı daraltırdı."""
    from core.redline.icerik import GOREV_AILESI

    if y is None:
        return None
    if y.kaynak == "eray_istegi" and y.aileler and GOREV_AILESI not in y.aileler:
        y = provenance.Yetki(y.kaynak, istek=y.istek, ref=y.ref, varlik=y.varlik,
                             aileler=(*y.aileler, GOREV_AILESI))
    return y.as_dict()


class MissionContext:
    """Araçların ve doğrulayıcıların gördüğü görev bağlamı."""

    def __init__(self, engine: Engine, m: Mission):
        self.engine = engine
        self.mission = m
        self.cancel_event = threading.Event()
        self.pause_event = threading.Event()
        self.run_free = engine.run_free
        self.tek_karar = False     # Görev 9: bu koşuda kapı tek karardan mı (`run` başında bayraktan, koşu boyunca sabit)
        self.kutu: provenance.Box | None = None   # görevin köken kutusu (yalnız tek karar yolunda; `run` açar)
        self.ertelenen = 0         # bu koşudaki HER ertele sonucu (yeni kayıt ya da zaten bekleyen; F12 sayacı)
        self.gorsel_bekleyen = 0   # Görev 10 (K17): Eray buradayken çalışmayan görsel adımlar (adımın bekleme kararı)
        # Final dalga C1: kapının geçirdiği çağrının `Karar.tasinan`'ı — araç başarıyla çalışınca `step_runner` kayda
        # yazar (`provenance.note_moved`); her kapı çağrısı sıfırlar.
        self.tasinan_bekleyen: tuple = ()

    @property
    def workspace(self) -> Path | None:
        return Path(self.mission.workspace) if self.mission.workspace else None

    @property
    def untrusted(self) -> bool:
        return bool(self.mission.untrusted)

    def cancelled(self) -> bool:
        return self.cancel_event.is_set()

    def paused(self) -> bool:
        return self.pause_event.is_set()

    def on_spawn(self, pid: int) -> None:
        self.mission.processes.append(int(pid))
        self.engine.save(self.mission)

    def gate(self, risk: str, name: str, args: dict) -> bool | Engel:
        return self.engine.gate(self, risk, name, args)


class Engine:
    def __init__(self, store: MissionStore | None = None, *, planner_llm=None, worker=None,
                 approver: Callable[[str, Mission], bool | None] | None = None,
                 asker: Callable[[str, Mission], str | None] | None = None,
                 notifier: Callable[[dict], None] | None = None,
                 on_progress: Callable[[Mission, str], None] | None = None,
                 on_finished: Callable[[Mission], None] | None = None,
                 env_text: str | None = None, skills_fn: Callable[[str], str] | None = None,
                 ws_base: str | Path | None = None, run_free: bool | None = None, max_minutes: float | None = None,
                 retry_sec: float = 30.0, wait_tries: int = 20, voice_policy: voice.VoicePolicy | None = None,
                 external_tools: list[dict] | None = None, external: Callable[[str, dict], str] | None = None):
        self.store = store or MissionStore()
        self.planner_llm = planner_llm
        self.worker = worker or step_runner.default_worker
        self.approver, self.asker, self.notifier = approver, asker, notifier
        self.on_progress, self.on_finished = on_progress, on_finished
        self._env_text = env_text
        self.skills_fn = skills_fn
        self.ws_base = ws_base
        self.run_free = bool(self._cfg("task_engine.run_free", False) if run_free is None else run_free)
        self.max_minutes = float(max_minutes if max_minutes is not None else self._cfg("task_engine.max_minutes", 30.0))
        self.retry_sec, self.wait_tries = float(retry_sec), int(wait_tries)
        self.voice = voice_policy or voice.VoicePolicy()
        self.external_tools = list(external_tools or [])
        # HAM DAĞITICI (Görev 9 düzeltme 1, karar 4): `external(ad, args)` aracı YALNIZ çalıştırır — onay kapısı, kırmızı
        # çizgi kararı, T4, iz kaydı ve veri sınırı motorundur (`_tek_kapi` + `_external`). Bayrak açıkken buraya
        # beynin kapılı yürütücüsü (`_execute_tool`) VERİLMEZ: karar iki kez verilir, onay kanalsız kalır (çizgi işi ret).
        # S5 bağlantısı `ToolExecutorMixin._dispatch_tool` düzeyini vermeli; test: red_line dış çağrı başına TEK kez.
        self.external = external
        self._lock = threading.RLock()
        self._live: dict[str, Mission] = {}
        self._ctx: dict[str, MissionContext] = {}
        self._threads: dict[str, threading.Thread] = {}

    @staticmethod
    def _cfg(key: str, default):
        try:
            from core import config

            v = config.get(key)
            return default if v is None else v
        except ImportError:
            return default

    # ------------------------------------------------------------------ dış arayüz
    def start(self, goal: str, task_id: str = "", background: bool = True,
              yetki: provenance.Yetki | None = None) -> Mission:
        """`yetki`: görevi açanın yetkisi (Lucy'nin kendi görevi `provenance.lucy(...)`, S4.3); verilmezse BU iş
        parçacığındaki turun yetkisi (Eray'ın turu). İz (okunan içeriğin parmak izleri) her durumda başlatan turdan,
        BAŞLATMA anında devralınır (R13-1: görevin hedefini sayfa yazdırmış olabilir). Tur yoksa kökensiz."""
        m = self.store.create(goal)
        m.task_id = task_id
        kayit = provenance.handoff()
        m.yetki = _gorev_yetkisi(yetki if yetki is not None else provenance.current())
        m.koken = {k: v for k, v in kayit.items() if k != "yetki"}
        self.save(m)
        self._live[m.id] = m
        self._ctx[m.id] = MissionContext(self, m)   # iş parçacığı başlamadan gelen "dur" kaybolmasın
        if background:
            th = threading.Thread(target=self.run, args=(m.id,), name=f"gorev-{m.id}", daemon=True)
            self._threads[m.id] = th
            th.start()
        return m

    def get(self, mid: str) -> Mission | None:
        return self._live.get(mid) or self.store.load(mid)

    def status(self, mid: str) -> str:
        m = self.get(mid)
        return m.progress_line() if m else "BULUNAMADI: böyle bir görev yok"

    def cancel(self, mid: str) -> bool:
        ctx = self._ctx.get(mid)
        if ctx is None:
            return False
        ctx.cancel_event.set()
        ctx.pause_event.clear()
        return True

    def pause(self, mid: str) -> bool:
        ctx = self._ctx.get(mid)
        if ctx is None:
            return False
        ctx.pause_event.set()
        return True

    def resume(self, mid: str) -> bool:
        ctx = self._ctx.get(mid)
        if ctx is None:
            return False
        ctx.pause_event.clear()
        return True

    def add_note(self, mid: str, text: str) -> bool:
        with self._lock:
            m = self.get(mid)
            if m is None or not m.active:
                return False
            m.add_note(text)
            self.save(m)
            return True

    def join(self, mid: str, timeout: float | None = None) -> None:
        th = self._threads.get(mid)
        if th is not None:
            th.join(timeout)

    # ------------------------------------------------------------------ yardımcılar
    def save(self, m: Mission) -> None:
        ctx = self._ctx.get(m.id)
        kutu = ctx.kutu if ctx is not None and ctx.mission is m else None
        with self._lock:
            if kutu is not None:   # görev kutusunun izi kayda (yeniden açılan görev izini yitirmesin; ham içerik yok)
                m.koken = {k: v for k, v in provenance.handoff(kutu).items() if k != "yetki"}
            self.store.save(m)

    def _progress(self, m: Mission) -> None:
        self.save(m)
        if self.on_progress is not None:
            self.on_progress(m, m.progress_line())

    def _notify(self, m: Mission, kind: str, text: str) -> None:
        payload = self.voice.milestone(m, kind, text)
        if payload is not None and self.notifier is not None:
            self.notifier(payload)

    def _phase(self, m: Mission, phase: str, reason: str = "") -> None:
        try:
            m.set_phase(phase, reason)
        except PhaseError:
            if phase in ("başarısız", "vazgeçildi"):   # son durumlara her yerden düşülebilmeli
                m.phase = phase
                m.history.append({"t": time.time(), "phase": phase, "reason": f"zorunlu: {reason}"[:200]})
            else:
                raise
        self._progress(m)

    def _wait(self, ctx: MissionContext, secs: float) -> bool:
        """`secs` bekle; iptal edilirse False."""
        return not ctx.cancel_event.wait(secs)

    def _ask_yes_no(self, ctx: MissionContext, question: str) -> bool:
        m = ctx.mission
        if self.approver is None:
            return False   # onay kanalı yok → ret (G-SEC b)
        prev = m.phase
        for i in range(max(1, self.wait_tries)):
            ans = self.approver(question, m)
            if ans is not None:
                if m.phase == "onay_bekliyor":
                    self._phase(m, prev if prev != "onay_bekliyor" else "yürütülüyor", "cevap geldi")
                return bool(ans)
            if i == 0:
                self._phase(m, "onay_bekliyor", "Eray'ın onayı bekleniyor")
                self._notify(m, "need_input", f"Onayın gerekiyor: {question}")
            if not self._wait(ctx, self.retry_sec):
                return False
        return False

    def gate(self, ctx: MissionContext, risk: str, name: str, args: dict) -> bool | Engel:
        if getattr(ctx, "tek_karar", False):
            return self._tek_kapi(ctx, name, args)   # Görev 9: tek karar (risk sınıfı kullanılmaz)
        # Aşağısı eski yol (kirmizi_cizgi.v1 kapalı) — canlı test 2 sonrası silinecek.
        m = ctx.mission
        if risk in ("R0", "R1"):
            return True
        if risk == "RUN":
            prior = m.granted("calistir", "*")
            if prior is not None:
                return prior
            ok = self._ask_yes_no(ctx, RUN_QUESTION)
            m.remember_grant("calistir", "*", ok)
            self.save(m)
            return ok
        if risk == "R2":
            target = str(args.get("package") or args.get("file") or " ".join(map(str, args.get("command") or []))
                         or name)[:80]
            if m.granted(name, target) is False:
                return False   # ret hatırlanır; başka sözcüklerle yeniden sorulmaz
            why = ws_tools.run_reason(ctx, args) if name == "proje_calistir" else ""
            what = {"proje_paket_kur": f"'{target}' paketini bu projeye indirip kurmak",
                    "proje_calistir": f"kodu çalıştırmak ({target})"}.get(name, f"{name} ({target})")
            ok = self._ask_yes_no(ctx, f"{what} istiyorum{f' — {why}' if why else ''}. Onaylıyor musun?")
            if not ok:
                m.remember_grant(name, target, False)
                self.save(m)
            return ok
        return False   # R3/R4 görev motorunda yok

    # ------------------------------------------------------------------ Adım 4 Görev 9: tek karar kapısı
    def _karar_ctx(self, ctx: MissionContext, name: str, args: dict | None = None) -> dict:
        """`red_line` bağlamı: ek olgular + görev kutusunun taşıma örtüsü ve iz kutusu + çalışma klasörü; proje kodu
        çalıştırmada projenin O ANKİ taraması (kodun ne yapacağı; göreli yollar proje kökünden) ve sürecin GERÇEK
        ortamı (`ortam`; düzeltme 2 N1: `os.environ['X']`, `Path.home()` Lucy'nin ortamıyla değil çalıştırmanınkiyle)."""
        out = {**_karar_olgulari(), "tasinan": provenance.moved(), "kutu": provenance.box()}
        ws = ctx.workspace
        if ws is not None:
            out["cwd"] = str(ws)
            if name == "proje_calistir":
                ortam = ws_tools.calisma_ortami(ws, (args or {}).get("env"))
                out["ortam"] = ortam
                # Paket klasörü çalıştırmada PYTHONPATH'tedir: oradaki başlangıç kancası her çalıştırmada yüklenir.
                out["tarama"] = scan.analyze_workspace(ws, env=ortam, cwd=str(ws),
                                                       baslangic_klasorleri=(ws_tools.paket_klasoru(ws),))
        return out

    def _karar(self, ctx: MissionContext, name: str, args: dict):
        from core.redline import red_line

        return red_line(str(name or ""), args, provenance.current(), self._karar_ctx(ctx, name, args))

    def _tek_kapi(self, ctx: MissionContext, name: str, args: dict) -> bool | Engel:
        """Bayrak açık kapı: True (çalışır) ya da `Engel` (çalışmaz; `note` işçiye giden dürüst sonuç). Akış beyinle
        aynı (`core/brain_exec._redline_execute`): karar → çalışmayan eylem → hazırlık → onay (yalnız çizgi) → acil
        durdurma → yeniden karar (başka çizgi işi → çalışmaz; hazırlık yeniden) → `ctx.tasinan_bekleyen` (araç başarıyla
        çalışınca `step_runner` taşıma kaydına yazar; final dalga C1)."""
        from soul.safety_shield import check_sandbox_path, is_killed, kill_generation

        bx = _beyin_eslemesi()
        m = ctx.mission
        args = dict(args) if isinstance(args, dict) else {}
        run_args = {k: v for k, v in args.items() if k != "_gerekce"}
        ctx.tasinan_bekleyen = ()
        if is_killed():
            return Engel("ACİL KILL-SWITCH AKTİF: Tüm otonom işlemler durduruldu. Devam etmek için Eray'ın yeni komutu "
                         "gerekir.")
        bekle = bx.k17(name, run_args, provenance.current(), _karar_olgulari())   # Görev 10: K17 (Lucy'nin görevi)
        if bekle:
            ctx.gorsel_bekleyen += 1
            return Engel(bekle)
        if REGISTRY.get(name) is None:   # dış (beyin) aracı: T4 kum havuzu beyindeki gibi
            for k in _T4_ARGLARI:
                if args.get(k):
                    ok_sb, msg_sb = check_sandbox_path(str(args.get(k)))
                    if not ok_sb:
                        return Engel(msg_sb)
        imza = (str(name or "").strip().lower(), bx.imza(run_args))
        memo = provenance.scope_memo(bx.karantina_anahtari, list)
        if memo is not None and sum(1 for x in memo if tuple(x) == imza) >= bx.tekrar_siniri:
            return Engel(f"repeat_loop: '{name}' aynı argümanla tekrar tekrar karantinaya düştü. Aynı çağrıyı tekrar "
                         "etme; adımın özetinde yapamadığını dürüstçe söyle.")
        gen0 = kill_generation()
        karar = self._karar(ctx, name, args)
        if karar.eylem not in ("serbest", "onay"):
            return self._calismaz(ctx, name, karar, memo, imza)
        if (karar.eylem == "onay" or karar.hazirlik) and self._bekliyor_mu(m, name, karar, bx.yedek_notu):
            # Zaten Eray'ın onayını bekleyen iş: yeniden sorulmaz, anlık görüntüsü de alınmaz (düzeltme 1).
            return self._calismaz(ctx, name, replace(karar, eylem="ertele"), memo, imza)
        sorulacak = karar if karar.eylem == "onay" else None
        yedeksiz_soruldu = False
        if karar.hazirlik:
            ok, sebep = bx.hazirla(karar.hazirlik, m.task_id or m.id)
            if not ok:   # yedeksiz iş geri alınamaz sayılır → çizgi onayı (beyinle aynı)
                yedek = f"önce yedeğini alacaktım ama alınamadı ({sebep}); bu değişiklik geri alınamaz olabilir"
                sorulacak = replace(karar, eylem="onay", cizgi=karar.cizgi or "yikim",
                                    ne=karar.ne.replace(bx.yedek_notu, ""),
                                    neden="; ".join(x for x in ((karar.neden if sorulacak else ""), yedek) if x))
                yedeksiz_soruldu = True
        if sorulacak is None:
            ctx.tasinan_bekleyen = tuple(karar.tasinan or ())   # C1: araç başarıyla çalışınca kayda (step_runner)
            return True
        cevap = self._sor(ctx, name, run_args, sorulacak)
        if cevap is not True:
            return cevap
        if is_killed() or kill_generation() != gen0:
            return Engel("ACİL KILL-SWITCH: Acil durdurma basıldı; onay geç geldi, işlem yapılmadı.")
        if bx.esc():   # beyindeki gibi: sorulduysa, araçtan hemen önce ESC
            return Engel("ACİL DURDURMA (ESC): İşlem kullanıcı tarafından iptal edildi.")
        # ADR-049: onay beklerken dünya değişmiş olabilir — araçtan hemen önce yeniden karar; Eray'ın evet'i
        # taslak/yapma/karantinayı açmaz (ertele yalnız varlığın değişmesidir: Eray az önce cevap verdi).
        son = self._karar(ctx, name, args)
        if son.eylem not in ("serbest", "onay", "ertele"):
            return self._calismaz(ctx, name, son, memo, imza)
        if son.eylem in ("onay", "ertele") and bx.imza_karar(son) != bx.imza_karar(sorulacak):
            return Engel(bx.onay_degisti(sorulacak, son))   # final dalga I5: Eray başka bir işi onayladı
        if son.hazirlik:   # T7 (final dalga): anlık görüntü "evet"ten sonra, araçtan hemen önce yeniden (beyinle aynı)
            ok, sebep = bx.hazirla(son.hazirlik, m.task_id or m.id)
            if not ok and not yedeksiz_soruldu:
                return Engel(bx.yedek_yeniden(son, sebep))
        ctx.tasinan_bekleyen = tuple(son.tasinan or ())
        return True

    @staticmethod
    def _bekliyor_mu(m: Mission, name: str, karar, yedek_notu: str = "") -> bool:
        """Bu iş bu görevde zaten Eray'ın onayını bekliyor mu (aynı araç + aynı insan dili betim; yedeği alınamadığı
        için yedek notu düşmüş betim de aynı iştir): yeniden sorulmaz."""
        ne = str(karar.ne or "")
        adaylar = {ne[:200], ne.replace(yedek_notu, "")[:200]} if yedek_notu else {ne[:200]}
        return any(b.get("arac") == name and b.get("ne") in adaylar for b in m.bekleyen_onaylar)

    def _calismaz(self, ctx: MissionContext, name: str, karar, memo, imza) -> Engel:
        """Çalışmayan kararın dürüst sonucu (Eray'a sorulmaz). Ertele → bekleyen-onay kaydı (`tool_guard`; Görev 11
        yokluk günlüğüne bağlar) + görevin kalıcı `bekleyen_onaylar` kaydı; aynı iş ikinci kez kaydedilmez. HER ertele
        sonucu (yeni ya da zaten bekleyen) `ctx.ertelenen`'i artırır — adım/görev bekleme kararı bu sayaçtan (F12)."""
        bx = _beyin_eslemesi()
        m = ctx.mission
        if karar.eylem == "karantina" and memo is not None:
            memo.append(imza)
        if karar.eylem == "ertele":
            ctx.ertelenen += 1
            if self._bekliyor_mu(m, name, karar, bx.yedek_notu):
                return Engel(f"YAPILMADI — ertelendi: {karar.ne}. Bu iş zaten Eray'ın onayını bekliyor; yeniden deneme, "
                             "planlanabilen öteki işi sürdür.")
            step = m.current_step
            m.bekleyen_onaylar.append({"t": time.time(), "adim": step.title[:120] if step else "", "arac": str(name),
                                       "ne": str(karar.ne or "")[:200], "neden": str(karar.neden or "")[:200],
                                       "cizgi": karar.cizgi})
            self.save(m)
        return Engel(bx.yapilmadi(name, karar, provenance.current()))

    def _sor(self, ctx: MissionContext, name: str, run_args: dict, karar) -> bool | Engel:
        """Çizgi işinin TEK sorusu (`mind/approval.question`: `Karar.ne`'den, kısa ve kesin). Kanal kuralları ADR-049
        (`tool_guard.approval_channel`): kanal yok → ret (G-SEC b), acil durdurma açıkken / görev iptal edildiyse
        sorulmaz, geç "evet" ret. Cevap yok (None: Eray yok/sessiz) → ret DEĞİL, ertele (F12; meşgul bekleme yok).
        Eray'ın "hayır"ı görev boyunca hatırlanır (aynı iş yeniden sorulmaz)."""
        from mind import approval
        from core.turn import tool_guard

        m = ctx.mission
        anahtar = str(karar.ne or name)[:200]
        if m.granted(name, anahtar) is False:
            return Engel("Kullanıcı onay vermedi. İşlem gerçekleştirilmedi. (Eray bu işi bu görevde zaten reddetti; "
                         "yeniden sorma, başka yol dene ya da özetinde söyle.)")
        ham: list = []
        soran = None
        if self.approver is not None:
            def soran(n, istek):
                ham.append(self.approver(approval.question(n, istek), m))
                return ham[-1]
        cevap = tool_guard.approval_channel(soran, cancel_event=ctx.cancel_event)(
            name, tool_guard.OnayIstegi(run_args, karar))
        if cevap is None:
            return self._calismaz(ctx, name, replace(karar, eylem="ertele"), None, None)
        if not cevap:
            if ham and ham[-1] is not None and not ham[-1]:   # Eray'ın kendi "hayır"ı (kanal/acil durdurma notu değil)
                m.remember_grant(name, anahtar, False)
                self.save(m)
            note = str(getattr(cevap, "note", "") or "")
            return Engel("Kullanıcı onay vermedi. İşlem gerçekleştirilmedi." + (f" {note}" if note else ""))
        return True

    def _vctx(self, ctx: MissionContext) -> verify.VerifyContext:
        def allow_run(argv: list, env: dict | None = None) -> bool:
            args: dict[str, Any] = {"command": list(argv)}
            if ctx.tek_karar:   # Görev 9: doğrulayıcının kod çalıştırması da tek karardan (ortamıyla birlikte)
                if env:
                    args["env"] = dict(env)
                return bool(self._tek_kapi(ctx, "proje_calistir", args))
            return bool(self.gate(ctx, ws_tools.run_risk(args, ctx), "proje_calistir", args))
        return verify.VerifyContext(allow_run=allow_run, cancel_event=ctx.cancel_event, on_spawn=lambda _p: None)

    def _external(self, ctx: MissionContext):
        if self.external is None:
            return None

        def call(name: str, args: dict) -> str:
            if ctx.tek_karar:
                # Görev 9: dış araç sonucu (etki sınıfına göre; Görev 8 `icerik.not_edilir`) görev kutusunun iz kaydına
                # girer ve işçiye `<dis_veri>` sınırıyla gider — `mission.untrusted` kullanılmaz.
                res = self.external(name, args) if self.external else ""
                return _beyin_eslemesi().icerik(name, args, res)
            if name in UNTRUSTED_EXTERNAL:
                ctx.mission.untrusted = True   # eski yol: dış içerik okundu → bu görevde kod çalıştırma R2
            return self.external(name, args) if self.external else ""
        return call

    @contextmanager
    def _gorev_kutusu(self, ctx: MissionContext):
        """Tek karar yolunda görevin köken kutusu: yetki + iz görev kaydından (`Mission.yetki`/`koken`), görevin tam
        kendi yetkisi (kökensiz görev başka turun yetkisini devralmaz). Görevin okuduğu tura geri sayılır
        (`task_scope`). Bayrak kapalıyken kutu açılmaz (eski yol birebir)."""
        if not ctx.tek_karar:
            yield None
            return
        m = ctx.mission
        kayit = {**(m.koken or {}), "yetki": m.yetki}
        devralinan = provenance.restore(kayit)
        with provenance.task_scope(devralinan.yetki, inherited=devralinan) as kutu:
            kutu.yetki = devralinan.yetki
            ctx.kutu = kutu
            try:
                yield kutu
            finally:
                self.save(m)
                ctx.kutu = None

    def _onay_bekle(self, ctx: MissionContext, bitti: bool = False) -> None:
        """F12: görev Eray'ın onayını bekleyen işle kalıcı `onay_bekliyor`a geçer (iş parçacığı biter; meşgul bekleme
        yok). Eray dönünce sorulur (Görev 11 yokluk günlüğü); iş kendiliğinden yeniden başlamaz."""
        m = ctx.mission
        ne = "; ".join(dict.fromkeys(str(b.get("ne") or "") for b in m.bekleyen_onaylar))[:300]
        self._phase(m, "onay_bekliyor", f"Eray'ın onayı bekleniyor: {ne}"[:200])
        if bitti:   # son ölçütler geçti ama bekleyen iş var: "tamamlandı" denmez, bekleyen iş söylenir (düzeltme 1)
            self._notify(m, "need_input", f"Geri kalanı hazır ve doğrulandı; onayını bekleyen iş var, şimdilik "
                                          f"yapmadım: {ne}")
        else:
            self._notify(m, "need_input", f"Onayını bekleyen iş var, şimdilik yapmadım: {ne}")

    def _env(self) -> str:
        if self._env_text is None:
            from core.task_engine import env_probe

            return env_probe.probe().summary()
        return self._env_text

    # ------------------------------------------------------------------ planlama
    def _plan(self, ctx: MissionContext, replan_context: str = "", ask: bool = True) -> bool:
        m = ctx.mission
        first = not m.steps
        if m.phase != "planlanıyor":
            self._phase(m, "planlanıyor", "yeniden plan" if not first else "plan")
        skills = self.skills_fn(m.goal) if self.skills_fn else ""
        r = planner.make_plan(m.goal, env_text=self._env(), tools_text=self._tools_text(), skills_text=skills,
                              notes=tuple(m.pending_notes()), replan_context=replan_context, llm=self.planner_llm)
        if r.plan is None:
            m.failure_reason = f"uygulanabilir bir plan çıkaramadım ({r.error[:160]})"
            self._fail(ctx)
            return False
        planner.apply_plan(m, r.plan, keep_done=not first)
        m.mark_notes_applied()
        if m.open_questions and ask:
            self._phase(m, "netleştirme_bekliyor", "engelleyici soru")
            q = " ".join(m.open_questions[:2])
            self._notify(m, "need_input", f"Başlamadan sormam gereken: {q}")
            ans = self.asker(q, m) if self.asker else None
            if not ans:
                m.failure_reason = f"netleştirme cevabı alınamadı: {q}"
                self._fail(ctx)
                return False
            m.add_note(f"Eray'ın cevabı ({q}): {ans}")
            self._phase(m, "planlanıyor", "cevapla yeniden plan")
            m.steps = []
            return self._plan(ctx, replan_context, ask=False)
        self._phase(m, "yürütülüyor", "plan hazır")
        if first:
            self._notify(m, "plan", voice.plan_text(m))
        return True

    def _tools_text(self) -> str:
        from core.tool_registry import REGISTRY

        ext = "\n".join(f"- {d['function']['name']}: {d['function'].get('description', '')[:120]}"
                        for d in self.external_tools)
        return REGISTRY.describe(ws_tools.TOOL_NAMES) + (("\n" + ext) if ext else "")

    # ------------------------------------------------------------------ yürütme
    def _fail(self, ctx: MissionContext) -> None:
        m = ctx.mission
        self._phase(m, "başarısız", m.failure_reason)
        self._notify(m, "failed", voice.failed_text(m))

    def _cancel(self, ctx: MissionContext) -> str:
        m = ctx.mission
        m.failure_reason = "Eray durdurdu"
        self._phase(m, "vazgeçildi", "iptal")
        self._notify(m, "cancelled", "Görevi durdurdum; yarım kalan dosyalar klasörde duruyor.")
        return "cancelled"

    def _wait_pause(self, ctx: MissionContext) -> bool:
        m = ctx.mission
        prev = m.phase
        self._phase(m, "duraklatıldı", "Eray bekletti")
        while ctx.paused() and not ctx.cancelled():
            time.sleep(0.2)
        if ctx.cancelled():
            return False
        self._phase(m, prev if prev in ("yürütülüyor",) else "yürütülüyor", "devam")
        return True

    def _gorsel_bekle(self, ctx: MissionContext, deadline: float) -> str:
        """K17 (Görev 10): Lucy'nin kendi görevinde Eray buradayken görsel adım çalışmadı. Görev `duraklatıldı`
        ("Eray burada; görsel adım bekliyor") olur; varlık otoritesi her yoklamada TAZE okunur (kopya durum yok). Eray
        uzaklaşınca "devam" (adım yeniden denenir); iptal → "iptal"; görevin süresi dolarsa "sure"."""
        bx = _beyin_eslemesi()
        m = ctx.mission
        self._phase(m, "duraklatıldı", f"{bx.gorsel_bekliyor} (K17)")
        try:
            while bx.k17_bekler(provenance.current(), _karar_olgulari()):
                if time.monotonic() > deadline:
                    return "sure"
                if ctx.cancel_event.wait(_GORSEL_YOKLAMA_SN):
                    return "iptal"
            return "devam"
        finally:
            if m.phase == "duraklatıldı":
                self._phase(m, "yürütülüyor", "Eray uzaklaştı; görsel adım yeniden deneniyor")

    def _replan(self, ctx: MissionContext, context: str, kind: str = "problem") -> bool:
        m = ctx.mission
        m.replans += 1
        self._notify(m, kind, f"Takıldım, yöntemi değiştiriyorum: {context[:200]}")
        tried = f"Denenen yöntem: {m.method.get('chosen', '')}. " + context
        return self._plan(ctx, replan_context=tried, ask=False)

    def _execute(self, ctx: MissionContext, deadline: float) -> str:
        m = ctx.mission
        prev = [f"{s.title}: {s.attempts[-1].get('summary', '')}" for s in m.steps
                if s.status == "doğrulandı" and s.attempts]
        while m.cursor < len(m.steps):
            if ctx.cancelled():
                return self._cancel(ctx)
            if ctx.paused() and not self._wait_pause(ctx):
                return self._cancel(ctx)
            if time.monotonic() > deadline:
                m.failure_reason = f"süre doldu ({self.max_minutes:g} dk)"
                self._fail(ctx)
                return "failed"
            if m.pending_notes():   # Eray'ın ek isteği: adım sınırında plana katılır
                if not self._plan(ctx, replan_context="Eray yeni istek ekledi (aşağıdaki notlar).", ask=False):
                    return "failed"
                self._notify(m, "progress", "Eklediğin isteği plana kattım.")
                continue
            step = m.current_step
            if step is None:
                break
            m.begin_step(step)   # T4a: in-flight marker reaches disk (via _progress) before any side effect
            self._progress(m)
            failure, attempt = "", 0
            while attempt < MAX_STEP_ATTEMPTS:
                if step.inflight is None:   # retry: a new run, marked and saved before it starts
                    m.begin_step(step)
                    self.save(m)
                bekleyen0, gorsel0 = ctx.ertelenen, ctx.gorsel_bekleyen
                out = step_runner.run_step(m, step, ctx, self.worker, prev_summaries=prev, last_failure=failure,
                                           tool_names=ws_tools.TOOL_NAMES, external_tools=self.external_tools,
                                           external=self._external(ctx))
                if out.stopped == "iptal" or ctx.cancelled():
                    return self._cancel(ctx)
                if out.stopped == "duraklat":
                    if not self._wait_pause(ctx):
                        return self._cancel(ctx)
                    continue
                attempt += 1
                results = verify.run_all(step.checks, m.workspace, self._vctx(ctx))
                for c, ok, d in results:
                    m.add_evidence(c, ok, d)
                passed = bool(results) and all(ok is True for _c, ok, _d in results)
                m.record_attempt(step, {"ok": passed, "summary": out.summary[:300],
                                        "statuses": out.statuses[-12:], "stopped": out.stopped})
                if passed:
                    step.status = "doğrulandı"
                    prev.append(f"{step.title}: {out.summary[:200]}")
                    if any(n in VISIBLE_TOOLS and st == "ok" for n, st in out.statuses):
                        self._notify(m, "visible", f"{step.title} — görünür sonuç hazır")
                    m.cursor += 1
                    self._progress(m)
                    break
                if ctx.tek_karar and ctx.gorsel_bekleyen > gorsel0:
                    # K17 (Görev 10): adımın görsel kısmı Eray buradayken çalışmadı — deneme sayılmaz; Eray uzaklaşınca
                    # adım yeniden denenir (terminal/dosya/ağ kısmı bu sırada yapıldı).
                    sonuc = self._gorsel_bekle(ctx, deadline)
                    if sonuc == "iptal":
                        return self._cancel(ctx)
                    if sonuc == "sure":
                        m.failure_reason = (f"süre doldu ({self.max_minutes:g} dk; Eray buradayken görsel adım "
                                            "bekledi)")
                        self._fail(ctx)
                        return "failed"
                    attempt -= 1
                    failure = ""
                    continue
                if ctx.tek_karar and ctx.ertelenen > bekleyen0:
                    # F12 (Görev 9): adımın çizgi işi Eray dönünce sorulacak — yeniden denemek yeniden ertelemektir.
                    # Adım bekler (yeniden deneme / yeniden plan yok), görev planlanabilen öteki adımlarla sürer.
                    step.status = "onay_bekliyor"
                    prev.append(f"{step.title}: YAPILMADI — Eray'ın onayını bekliyor ({out.summary[:150]})")
                    m.cursor += 1
                    self._progress(m)
                    break
                failure = "; ".join(f"{getattr(c, 'kind', c)}: {d}" for c, ok, d in results if ok is not True)
                if out.summary:
                    failure += f" | işçinin özeti: {out.summary[:200]}"
                self._progress(m)
            else:
                step.status = "başarısız"
                if m.replans < MAX_REPLANS:
                    if not self._replan(ctx, f"'{step.title}' adımı {MAX_STEP_ATTEMPTS} denemede doğrulanamadı: {failure}"):
                        return "failed"
                    continue
                m.failure_reason = f"'{step.title}' adımı doğrulanamadı ({failure[:200]})"
                self._fail(ctx)
                return "failed"
        return "ok"

    def _final_verify(self, ctx: MissionContext) -> tuple[bool, str]:
        m = ctx.mission
        self._phase(m, "doğrulanıyor", "son ölçütler")
        results = verify.run_all(m.success_criteria, m.workspace, self._vctx(ctx))
        for c, ok, d in results:
            m.add_evidence(c, ok, d)
        failed = [f"{getattr(c, 'kind', c)}: {d}" for c, ok, d in results if ok is not True]
        return (bool(results) and not failed), "; ".join(failed)

    def run(self, mid: str) -> Mission:
        m = self.store.load(mid)
        if m is None:
            raise KeyError(mid)
        self._live[mid] = m
        ctx = self._ctx.setdefault(mid, MissionContext(self, m))
        ctx.mission = m
        ctx.tek_karar = tek_karar()
        ctx.ertelenen = ctx.gorsel_bekleyen = 0
        deadline = time.monotonic() + self.max_minutes * 60.0
        with self._gorev_kutusu(ctx):
            try:
                if not m.workspace:
                    m.workspace = str(workspace.create(m.goal, base=Path(self.ws_base) if self.ws_base else None))
                    self._progress(m)
                if not self._plan(ctx):
                    return m
                while True:
                    if self._execute(ctx, deadline) != "ok":
                        break
                    if ctx.tek_karar and any(s.status == "onay_bekliyor" for s in m.steps):
                        self._onay_bekle(ctx)   # F12: bekleyen adım varken görev tamamlanamaz; kalıcı bekler
                        break
                    bekleyen0 = ctx.ertelenen
                    ok, why = self._final_verify(ctx)
                    if ok and ctx.tek_karar and m.bekleyen_onaylar:
                        # Ölçütler geçti ama Eray'ın onayını bekleyen iş var: görev "tamamlandı" demez, bekler.
                        m.summary = f"{m.method.get('chosen', '')}: {len(m.steps)} adım doğrulandı; onay bekleyen iş var"
                        self._onay_bekle(ctx, bitti=True)
                        break
                    if ok:
                        m.summary = f"{m.method.get('chosen', '')}: {len(m.steps)} adım doğrulandı"
                        self._phase(m, "tamamlandı", "tüm ölçütler geçti")
                        self._notify(m, "done", voice.done_text(m))
                        break
                    if ctx.tek_karar and ctx.ertelenen > bekleyen0:
                        self._onay_bekle(ctx)   # son kontrolün kod çalıştırması ertelendi: yeniden plan değil, bekle
                        break
                    if m.replans >= MAX_REPLANS:
                        m.failure_reason = f"son kontroller geçmedi ({why[:200]})"
                        self._fail(ctx)
                        break
                    if not self._replan(ctx, f"Adımlar bitti ama son ölçütler geçmedi: {why}"):
                        break
            except Exception as exc:  # noqa: BLE001 — motor çökmesi görevi yarım bırakmamalı: dürüst başarısızlık
                m.failure_reason = f"iç hata: {type(exc).__name__}: {str(exc)[:160]}"
                self._fail(ctx)
            finally:
                if m.phase != "tamamlandı":
                    for pid in m.processes:
                        kill_tree(pid)
                self.save(m)
                if self.on_finished is not None:
                    self.on_finished(m)
        return m


_ENGINE: dict[str, Any] = {}


def get(**hooks) -> Engine:
    """Süreç başına tek motor (S5'te beyin kancalarıyla kurulur)."""
    if "e" not in _ENGINE:
        _ENGINE["e"] = Engine(**hooks)
    return _ENGINE["e"]
