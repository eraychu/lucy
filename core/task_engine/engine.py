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
  karar); yapma/karantina → çalışmaz, dürüst sonuç (sorulmaz); ertele ya da cevapsız onay (`approver` None) →
  bekleyen-onay kaydı + görevde `bekleyen_onaylar`, adım `onay_bekliyor`, görev öteki adımlarla SÜRER ve sonunda kalıcı
  `onay_bekliyor` olur (F12) — meşgul bekleme yok; Eray'ın "hayır"ı görev boyunca hatırlanır;
- dış araç sonucu görev kutusunun iz kaydına girer ve işçiye `<dis_veri>` sınırıyla gider (Görev 8 kuralı).

Adım 4 Görev 10 (K17): Lucy'nin kendi görevinde (`lucy_hedefi`) Eray buradayken ekranda iz bırakan adım (gui / gezinme;
`core/brain_exec._k17_bekle`, beyinle tek kaynak) çalışmaz; işçi terminal/dosya/ağ işini sürdürür. Adım bu yüzden
doğrulanamadıysa deneme sayılmaz: görev `duraklatıldı` ("Eray burada; görsel adım bekliyor") olur, Eray uzaklaşınca
adım yeniden denenir (iptal bekleyişi keser).

Step 5 T4b (ADR-044): no clock and no attempt/replan counts end a mission. The loop fuse (`core/loop_fuse`; mission
fuse `gorev:<id>` under `fuse_root`, one child per step run) stops real loops (same call, same result, same state with
no progress); between them the progress judge (`progress_judge`, default `judge_progress` on the `mission_critic`
role) decides "sürdür" or "vazgeç" when attempts keep failing without verified progress. Every wait (approval, K17,
pause) runs inside the scheduler's `yield_slot(mid)` so a waiting mission holds no concurrency slot; the K17 wait has
no timer (it ends when Eray leaves or the mission is cancelled).

Step 5 T10 (quality discipline, `critique.py`): ONE end critic. After the final criteria pass, a mission with side
effects gets the `mission_critic` review (`mission_critic` kwarg; None = `critique.critic_llm` when the planner is
the real one, skipped for an injected/offline planner). "düzelt" -> a fix round through the planner (verified steps
kept); the critic re-runs only when the evidence hash changed, so a no-change round finishes with
`bilinen_eksikler`. No round cap (ADR-044).

Step 5 MM4 (multi-mission, design 2026-11-22-adim5-coklu-gorev §3/§6):
- Scheduler adoption: `start(background=True)` creates the mission `sırada`, submits it to `MissionScheduler` and its
  own (unpooled) thread runs only after `acquire` (G-SEC re-checked there for Lucy's own jobs); `finish` frees the slot
  and admits dependents. Every wait yields the slot; each step-loop and worker-round top is a preemption safepoint
  (`_oncelik_bekle`: a P3 job pauses with reason `öncelik`, keeps its processes, resumes when a slot frees).
- Resource adoption: after a passed gate each tool call holds its HAND/path needs (`resources.hold`, plug point
  `step_runner._tek_karar_yurut`); Q1: background HAND waits for a typing pause and never runs during a game/call/
  fullscreen (refused → the step waits for the activity to end, like K17; it is never retried into the fuse).
- One `VoicePolicy` per mission (F2).
- Sub-agents (`kind="alt"`, depth 1): a fan-out step (`Step.alt_isler`) spawns one child mission per item. A child
  never speaks (milestones → parent's internal events), never asks Eray (approvals name the root job; no asker),
  never writes Lucy's state (no on_progress / on_finished hooks, no end critic) and uses only the tools declaring the
  "alt" channel plus the non-visible workspace tools (closed set, refused before the gate). Each of its calls passes
  `red_line` once under the root's authority. Taint: the child starts from the parent box's `handoff`; the parent
  `provenance.absorb`s every child's trail back. The parent waits inside `yield_slot` (no deadlock); its cancel or
  failure cancels the children and kills their process trees. Children share one static prompt prefix (P3).
"""
from __future__ import annotations

import hashlib
import os
import threading
import time
from collections import deque
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

from core import loop_fuse
from core.budget_pause import PAUSE_PREFIX, SAY as _BUTCE_SOZ, BudgetPaused, work_scope
from core.jarvis_log import swallowed as _swallowed
from core.task_engine import critique, gui, model_wait, planner, scan, step_runner, tek_karar, verify, voice, workspace, ws_tools
from core.task_engine import resources as _kaynaklar
from core.task_engine import scheduler as _sira
from core.task_engine.mission import Mission, MissionStore, PhaseError
from core.task_engine.proc import kill_tree
from core.tool_registry import REGISTRY
from core.turn import provenance

VISIBLE_TOOLS = {"proje_editorde_ac", "proje_tarayicida_ac"}
UNTRUSTED_EXTERNAL = {"web_search", "browser_open", "browser_state", "read_file", "see_screen"}   # eski yol
RUN_QUESTION = ("Yazdığım kodu bu görev boyunca çalıştırıp denememe izin veriyor musun? "
                "(Görev başına bir kez soruyorum; kod yalnız proje klasöründe çalışır.)")   # eski yol (bayrak kapalı)
_T4_ARGLARI = ("path", "file_path", "target", "directory")   # dış araçta T4 kum havuzu (beyinle aynı alanlar)
# Mühendislik (davranış sayısı DEĞİL): K17 bekleyişinde varlık otoritesinin yeniden yoklanma aralığı (sn); bekleyiş
# iptal olayıyla da kesilir (`cancel_event.wait`), meşgul döngü değildir. Bekleyişin süre sınırı YOK (T4b).
_GORSEL_YOKLAMA_SN = 2.0   # engineering limit (ADR-044): presence re-read interval, not a behaviour clock
_ALT_YOKLAMA_SN = 0.25     # engineering limit (ADR-044): parent re-checks cancel/pause while its sub-agents run
_ALT_OLAY_HALKASI = 64     # engineering limit (ADR-044): memory bound of a parent's sub-agent event ring
# 12-16 long jobs: a model outage this long is told to Eray once even when waiting alone would fix it (he may want to
# know his job stands still). Engineering bound, not a behaviour clock: nothing ends at it.
MODEL_UZUN_BEKLEME_SN = 1800.0

# Progress judge (T4b; contract `contracts.ENGINE_KWARGS["progress_judge"]`): Callable[[Mission], str].
SURDUR, VAZGEC = "surdur", "vazgec"
JUDGE_SYSTEM = """Sen Lucy'nin öz-eleştiri zihnisin. Lucy'nin bir görevinde denemeler doğrulanmadan başarısız oluyor.
Kayda bak ve karar ver: iş gerçekten ilerliyor mu, yoksa farklı ama sonuçsuz denemelerle dönüp duruyor mu?
- "surdur": son denemeler yeni bir şey öğretti, hata daralıyor, denenmemiş makul bir yol var ya da iş doğası gereği
  uzun ve adımlar doğrulanarak ilerliyor.
- "vazgec": denemeler birbirinin benzeri, doğrulanmış ilerleme yok, aynı engele takılıyor ya da hedef bu ortamda
  ulaşılamaz görünüyor. Vazgeçmek dürüstlüktür; boşa deneme yapma.
Süreye ya da deneme sayısına göre karar verme; kanıta göre karar ver. Yalnız JSON döndür:
{"karar": "surdur" | "vazgec", "neden": "kısa Türkçe gerekçe"}"""


def _iz(*parts: Any) -> str:
    """Fingerprint for fuse checkpoints: volatile parts (clock, temp paths, pids) masked (formatting only)."""
    raw = "\n".join(loop_fuse.mask(str(p or "")) for p in parts)
    return hashlib.sha256(raw.encode("utf-8", "replace")).hexdigest()[:24]


def judge_messages(m: Mission, yer: str = "", durum: str = "") -> list[dict]:
    """The progress judge's view of the mission record (summaries and verifier output only, no raw tool data)."""
    rows = []
    for st in m.steps:
        last = st.attempts[-1] if st.attempts else {}
        rows.append(f"{st.idx + 1}. {st.title} [{st.status}] deneme: {len(st.attempts)}"
                    + (f" — son: {str(last.get('summary') or '')[:160]}" if last else ""))
    tried = [f"- {d.get('ad', '')}: {str(d.get('neden') or '')[:200]}" for d in m.denenen_yontemler[-8:]]
    ev = [f"- {e.get('check')} {'✓' if e.get('ok') else '✗'} {str(e.get('detail') or '')[:160]}"
          for e in m.evidence[-12:]]
    parts = [f"GÖREV: {m.goal}", f"SEÇİLEN YÖNTEM: {m.method.get('chosen', '')}", "",
             "DENENEN YÖNTEMLER:", *(tried or ["-"]), "", "ADIMLAR:", *(rows or ["-"]), "",
             "SON KANITLAR (doğrulayıcı çıktısı):", *(ev or ["-"])]
    if m.inbox:
        parts += ["ERAY'IN NOTLARI (son düzeltme geçerli):", *[str(n["text"]) for n in m.inbox]]
    if yer or durum:
        parts += ["", f"ŞU AN BAŞARISIZ OLAN: {yer}", str(durum or "")[:4000]]
    return [{"role": "system", "content": JUDGE_SYSTEM}, {"role": "user", "content": "\n".join(parts)}]


def judge_llm(m: Mission, yer: str = "", durum: str = "") -> tuple[str, str]:
    """Default progress judge on the `mission_critic` role -> (karar, neden). The model decides (ADR-043); code only
    reads the JSON field. Any failure -> SURDUR (a blip must not end a long job; the fuse still stops real loops)."""
    from core.llm_gateway import create

    try:
        r = create("mission_critic", messages=judge_messages(m, yer, durum), temperature=0.0, max_tokens=600,
                   timeout=60, response_format={"type": "json_object"})
        d = planner._extract_json(str(r.choices[0].message.content or "")) or {}
    except BudgetPaused:
        raise
    except Exception:  # noqa: BLE001 — provider errors vary; the judge fails open to "sürdür"
        _swallowed()
        return SURDUR, ""
    karar = str(d.get("karar") or "").strip().lower()
    return (VAZGEC if karar == VAZGEC else SURDUR), str(d.get("neden") or "")[:300]


def judge_progress(m: Mission) -> str:
    """Contract form of the default judge: Mission -> 'surdur' | 'vazgec'."""
    return judge_llm(m)[0]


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
                           imza_karar=B._imza_karar, onay_degisti=B._onay_degisti, yedek_yeniden=B._yedek_yeniden,
                           hedef_degisti=B._hedef_degisti)


def _kendi_gorevi(m) -> bool:
    """Lucy's own goal (her `lucy_hedefi` authority, not a sub-agent): planned by `planner.own_llm`."""
    return m.kind != "alt" and str((m.yetki or {}).get("kaynak") or "") == "lucy_hedefi"


def _gorev_yetkisi(y: provenance.Yetki | None) -> dict | None:
    """Görevin kaydedilen yetkisi. Turun aileleri KORUNUR ve görevin kendi araç kümesi örtük aile olarak eklenir
    (düzeltme 1, karar 3: `icerik.GOREV_AILESI` = `ws_tools.TOOL_NAMES`): proje adımları görevin kapsamındadır, dış
    araçların kapsamını turun aileleri belirler. Aileler boşsa (kapsam bilinmiyor) boş kalır — eklemek kapsamı daraltırdı."""
    from core.redline.icerik import GOREV_AILESI

    if y is None:
        return None
    if y.kaynak == "eray_istegi" and y.aileler and GOREV_AILESI not in y.aileler:
        y = provenance.Yetki(y.kaynak, istek=y.istek, ref=y.ref, varlik=y.varlik,
                             aileler=(*y.aileler, GOREV_AILESI), kanal=y.kanal)
    return y.as_dict()


class MissionContext:
    """Araçların ve doğrulayıcıların gördüğü görev bağlamı."""

    def __init__(self, engine: Engine, m: Mission):
        self.engine = engine
        self.mission = m
        self.cancel_event = threading.Event()
        self.pause_event = threading.Event()
        # A child's cancellation predicate also depends on its parent's inbox and cancel flag.
        self.control_changed = engine._control_changed
        self.model_note_count: int | None = None
        self.run_free = engine.run_free
        self.tek_karar = False     # Görev 9: bu koşuda kapı tek karardan mı (`run` başında bayraktan, koşu boyunca sabit)
        self.kutu: provenance.Box | None = None   # görevin köken kutusu (yalnız tek karar yolunda; `run` açar)
        self.ertelenen = 0         # bu koşudaki HER ertele sonucu (yeni kayıt ya da zaten bekleyen; F12 sayacı)
        self.gorsel_bekleyen = 0   # Görev 10 (K17): Eray buradayken çalışmayan görsel adımlar (adımın bekleme kararı)
        # Final dalga C1: kapının geçirdiği çağrının `Karar.tasinan`'ı — araç başarıyla çalışınca `step_runner` kayda
        # yazar (`provenance.note_moved`); her kapı çağrısı sıfırlar.
        self.tasinan_bekleyen: tuple = ()
        self.silme_karari = None   # RL1: the passed gate's Karar — `step_runner` audits an executed deletion with it
        self.fuse: loop_fuse.Fuse | None = None   # T4b: mission loop fuse (`run` restores it from `Mission.fuse`)
        self.yanilgi: set = set()                 # T4b: failure places already seen this run (first one: no judge)
        self.son_sonuclar: list = []              # T10: last final-verify results (end critic's evidence hash)
        # MM4
        self.voice = engine._ses_sinifi()          # one milestone policy per mission (F2)
        self.izinli_araclar: frozenset | None = None   # a sub-agent's closed tool set (None = unrestricted)
        self.alt_olaylari: deque = deque(maxlen=_ALT_OLAY_HALKASI)   # sub-agent milestones (internal, never spoken)
        self.etkinlik_bekleyen = 0                # HAND refused: Eray in a game/call/fullscreen (Q1)
        self.sira_neden = ""                      # why the slot could not be re-acquired after a preemption
        self.iptal_nedeni = ""                    # who stopped it (Eray / kill switch); `_cancel` records it
        # 12-16 long jobs: the mission's GUI hands (`ekranda_yap`; root missions only) and the open model outage
        self.eller: Callable[[dict, Any], str] | None = None
        self.model_yok: dict = {}                 # {tur, ayrinti, t0, ulasildi} while a model call waits

    @property
    def workspace(self) -> Path | None:
        return Path(self.mission.workspace) if self.mission.workspace else None

    @property
    def untrusted(self) -> bool:
        return bool(self.mission.untrusted)

    def cancelled(self) -> bool:
        if self.cancel_event.is_set():
            return True
        parent = self.engine._ctx.get(self.mission.parent_id)
        return bool(parent and (parent.cancel_event.is_set() or parent.mission.pending_notes()))

    def paused(self) -> bool:
        return self.pause_event.is_set()

    def interruption(self) -> str:
        if self.cancelled():
            return "iptal"
        return "yeni_not" if self.mission.pending_notes() else ""

    def model_interrupted(self) -> bool:
        if self.cancelled():
            return True
        if self.model_note_count is None:
            return bool(self.mission.pending_notes())
        return len(self.mission.inbox) != self.model_note_count

    def wait_model_interrupt(self, seconds: float) -> bool:
        with self.control_changed:
            return self.control_changed.wait_for(self.model_interrupted, timeout=seconds)

    @contextmanager
    def model_snapshot(self, note_count: int):
        previous = self.model_note_count
        self.model_note_count = note_count
        try:
            yield
        finally:
            self.model_note_count = previous

    def on_spawn(self, pid: int) -> None:
        self.mission.processes.append(int(pid))
        self.engine.save(self.mission)

    def gate(self, risk: str, name: str, args: dict) -> bool | Engel:
        return self.engine.gate(self, risk, name, args)

    def kaynak_tut(self, name: str, args: dict):
        """MM4: resources for one gated call (context manager yielding a `resources.Grant` or None)."""
        return self.engine._kaynak_tut(self, name, args)

    def oncelik_bekle(self) -> bool:
        """MM4 safepoint: yield to a higher tier if asked; False = cancelled or no slot after the wait."""
        return self.engine._oncelik_bekle(self)


class Engine:
    def __init__(self, store: MissionStore | None = None, *, planner_llm=None, worker=None,
                 approver: Callable[[str, Mission], bool | None] | None = None,
                 asker: Callable[[str, Mission], str | None] | None = None,
                 notifier: Callable[[dict], None] | None = None,
                 on_progress: Callable[[Mission, str], None] | None = None,
                 on_finished: Callable[[Mission], None] | None = None,
                 env_text: str | None = None, skills_fn: Callable[[str], str] | None = None,
                 ws_base: str | Path | None = None, run_free: bool | None = None,
                 retry_sec: float = 30.0, wait_tries: int = 20, voice_policy: voice.VoicePolicy | None = None,
                 external_tools: list[dict] | None = None, external: Callable[[str, dict], str] | None = None,
                 fuse_root: loop_fuse.Fuse | None = None, progress_judge: Callable[[Mission], str] | None = None,
                 mission_critic: Callable[[Mission], dict] | None = None,
                 scheduler: _sira.MissionScheduler | None = None,
                 resources: _kaynaklar.ResourceCoordinator | None = None,
                 hands: Callable[[MissionContext, dict, Any], str] | None = None):
        self.store = store or MissionStore()
        self.planner_llm = planner_llm
        self.deep_planner_llm = None   # 6i: set by hooks.build on the production path only (an injected planner = offline)
        self.worker = worker or step_runner.default_worker
        self.approver, self.asker, self.notifier = approver, asker, notifier
        self.on_progress, self.on_finished = on_progress, on_finished
        self._env_text = env_text
        self.skills_fn = skills_fn
        self.ws_base = ws_base
        self.run_free = bool(self._cfg("task_engine.run_free", False) if run_free is None else run_free)
        # T4b: parent of every mission fuse (None = process-wide ROOT) and the progress judge (None = `judge_llm`).
        self.fuse_root = fuse_root if fuse_root is not None else loop_fuse.ROOT
        self.progress_judge = progress_judge
        # T10: end critic (Mission -> {"karar", "eksikler", "neden"} | {"atlandi"}). An injected planner means an
        # offline engine (tests, mission_eval): no default network critic there.
        self.mission_critic = mission_critic if mission_critic is not None else (
            critique.critic_llm if planner_llm is None else None)
        self.retry_sec, self.wait_tries = float(retry_sec), int(wait_tries)
        self.voice = voice_policy or voice.VoicePolicy()   # contextless fallback only; missions get their own (F2)
        self._ses_sinifi = type(self.voice)
        # MM4 (contracts.ENGINE_KWARGS): admission/slots and HAND/path locks. None = own scheduler over this store /
        # the process-wide coordinator.
        self.scheduler = scheduler if scheduler is not None else _sira.MissionScheduler(self.store)
        self.resources = resources if resources is not None else _kaynaklar.coordinator()
        self.external_tools = list(external_tools or [])
        # HAM DAĞITICI (Görev 9 düzeltme 1, karar 4): `external(ad, args)` aracı YALNIZ çalıştırır — onay kapısı, kırmızı
        # çizgi kararı, T4, iz kaydı ve veri sınırı motorundur (`_tek_kapi` + `_external`). Bayrak açıkken buraya
        # beynin kapılı yürütücüsü (`_execute_tool`) VERİLMEZ: karar iki kez verilir, onay kanalsız kalır (çizgi işi ret).
        # S5 bağlantısı `ToolExecutorMixin._dispatch_tool` düzeyini vermeli; test: red_line dış çağrı başına TEK kez.
        self.external = external
        # 12-16 long jobs (contracts.ENGINE_KWARGS["hands"]): the GUI hands of a mission step; None = `gui.run` (the
        # live turn's executor in long mode) when her hands are on.
        self.hands = hands
        self._lock = threading.RLock()
        self._control_changed = threading.Condition(self._lock)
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
              yetki: provenance.Yetki | None = None, *, oncelik: str = "normal", depends_on: list | None = None,
              on_dep_fail: str = "sor", workspace: str = "", onceki: list | None = None) -> Mission:
        """`yetki`: görevi açanın yetkisi (Lucy'nin kendi görevi `provenance.lucy(...)`, S4.3); verilmezse BU iş
        parçacığındaki turun yetkisi (Eray'ın turu). İz (okunan içeriğin parmak izleri) her durumda başlatan turdan,
        BAŞLATMA anında devralınır (R13-1: görevin hedefini sayfa yazdırmış olabilir). Tur yoksa kökensiz.
        MM4: `background` missions are queued (`sırada`) in the scheduler and run when admitted; `oncelik`
        ("hemen" = P1), `depends_on` (run after these mids; a cycle → ValueError) and `on_dep_fail` ("sor"/"iptal")
        are the mission's scheduling fields (MM5 `hooks.start(..., after=, oncelik=)` maps onto them).
        `workspace` (Y2 T4): a preset mission folder (Lucy's own-space work); empty → a new one under the root.
        `onceki`: earlier attempts carried into `denenen_yontemler` (Lucy re-runs a failed job, `hooks._retry`); the
        first plan then sees why they failed and does not repeat the same path."""
        from core.task_engine.mission import ON_DEP_FAIL, ONCELIK

        if oncelik not in ONCELIK or on_dep_fail not in ON_DEP_FAIL:
            raise ValueError(f"bilinmeyen öncelik/bağımlılık kipi: {oncelik!r}/{on_dep_fail!r}")
        alanlar: dict = {"oncelik": oncelik, "depends_on": [str(x) for x in (depends_on or [])],
                         "on_dep_fail": on_dep_fail}
        if background:
            alanlar["phase"] = "sırada"
        if workspace:
            alanlar["workspace"] = str(workspace)
        m = self.store.create(goal, **alanlar)
        m.task_id = task_id
        m.denenen_yontemler = [dict(d) for d in (onceki or ()) if isinstance(d, dict)]
        kayit = provenance.handoff()
        m.yetki = _gorev_yetkisi(yetki if yetki is not None else provenance.current())
        m.koken = {k: v for k, v in kayit.items() if k != "yetki"}
        self.save(m)
        self._live[m.id] = m
        self._ctx[m.id] = MissionContext(self, m)   # iş parçacığı başlamadan gelen "dur" kaybolmasın
        if background:
            try:
                self.scheduler.submit(m)
            except ValueError as exc:   # dependency cycle / unknown parent: honest failure, nothing ran
                m.failure_reason = f"sıraya alınamadı: {exc}"[:300]
                self._phase(m, "başarısız", m.failure_reason)
                raise
            self._baslat(m.id, f"gorev-{m.id}")
        return m

    def _baslat(self, mid: str, ad: str) -> None:
        th = threading.Thread(target=self._kos, args=(mid,), name=ad, daemon=True)   # unpooled (own provenance box)
        self._threads[mid] = th
        th.start()

    def _kos(self, mid: str) -> None:
        """Mission thread: admission (scheduler slot, G-SEC for Lucy's own) → run → free the slot."""
        ctx = self._ctx.get(mid)
        try:
            if not self.scheduler.acquire(mid, ctx.cancel_event if ctx is not None else None):
                self._kabul_yok(mid)
                return
            self.run(mid)
        finally:
            try:
                self.resources.drop(mid)
            finally:
                self.scheduler.finish(mid)
                provenance.adopt(None)

    def _kabul_yok(self, mid: str) -> None:
        """Admission refused (cancelled, G-SEC closed for a Lucy-own job, parent failed with `iptal`): honest end."""
        m = self._live.get(mid) or self.store.load(mid)
        if m is None:
            return
        ctx = self._ctx.setdefault(mid, MissionContext(self, m))
        why = str(self.scheduler.why(mid) or "")
        if ctx.cancelled() or why == "iptal":
            self._cancel(ctx)
        else:
            m.failure_reason = ("özerklik kapalı ya da acil durdurma açık; kendi işimi başlatmadım" if why == "gsec"
                                else f"önceki iş başarısız oldu ({why.split(':', 1)[1]})"
                                if why.startswith("bagimlilik:") else f"sıraya alınamadı ({why or 'bilinmiyor'})")
            self._fail(ctx)
        self.save(m)
        if self.on_finished is not None and m.kind != "alt":
            self.on_finished(m)

    def get(self, mid: str) -> Mission | None:
        return self._live.get(mid) or self.store.load(mid)

    def status(self, mid: str) -> str:
        m = self.get(mid)
        return m.progress_line() if m else "BULUNAMADI: böyle bir görev yok"

    def cancel(self, mid: str, neden: str = "") -> bool:
        """`neden`: recorded as the stop reason (callers say who: Eray's words, Lucy herself, kill switch), e.g. the kill switch."""
        with self._lock:
            ctx = self._ctx.get(mid)
            if ctx is None or not ctx.mission.active:
                return False
            if neden and not ctx.iptal_nedeni:
                ctx.iptal_nedeni = str(neden)[:160]
            ctx.cancel_event.set()
            ctx.pause_event.clear()
            ctx.control_changed.notify_all()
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

    def add_note(self, mid: str, text: str, *, user_channel: str = "") -> bool:
        text = str(text or "").strip()
        with self._lock:
            m = self.get(mid)
            ctx = self._ctx.get(mid)
            if not text or m is None or not m.active or (ctx is not None and ctx.cancelled()):
                return False
            if user_channel and m.phase in ("netleştirme_bekliyor", "onay_bekliyor"):
                return False   # these states have their own answer path
            m.add_note(text, user_channel=user_channel)
            self.save(m)
            if ctx is not None:
                ctx.control_changed.notify_all()
            return True

    def join(self, mid: str, timeout: float | None = None) -> None:
        th = self._threads.get(mid)
        if th is not None:
            th.join(timeout)

    # ------------------------------------------------------------------ yardımcılar
    def save(self, m: Mission) -> None:
        ctx = self._ctx.get(m.id)
        kutu = ctx.kutu if ctx is not None and ctx.mission is m else None
        fuse = ctx.fuse if ctx is not None and ctx.mission is m else None
        with self._lock:
            if kutu is not None:   # görev kutusunun izi kayda (yeniden açılan görev izini yitirmesin; ham içerik yok)
                m.koken = {k: v for k, v in provenance.handoff(kutu).items() if k != "yetki"}
            if fuse is not None:   # T4b: the fuse state lives in the mission record (single authority)
                m.fuse = fuse.state()
            self.store.save(m)

    def _yield_slot(self, mid: str, ctx: MissionContext | None = None):
        """T4b/MM4: every wait runs inside the scheduler's `yield_slot(mid)`: the concurrency slot is returned during
        the wait and re-acquired after (cancel ends the re-acquire), and no sticky HAND lease is kept across it."""
        self.resources.drop(mid)
        ys = self.scheduler.yield_slot
        ev = ctx.cancel_event if ctx is not None else None
        try:
            return ys(mid, ev)
        except TypeError:   # a duck scheduler with the plain `yield_slot(mid)` shape
            return ys(mid)

    def _progress(self, m: Mission) -> None:
        self.save(m)
        if self.on_progress is not None and m.kind != "alt":   # a sub-agent writes no Lucy state (activity detail)
            self.on_progress(m, m.progress_line())

    def _notify(self, m: Mission, kind: str, text: str) -> None:
        ctx = self._ctx.get(m.id)
        policy = ctx.voice if ctx is not None and ctx.mission is m else self.voice
        payload = policy.milestone(m, kind, text)
        if payload is None:
            return
        if m.kind == "alt":   # never spoken: an internal event of the parent (Lucy alone tells Eray)
            ust = self._ctx.get(m.parent_id)
            if ust is not None:
                ust.alt_olaylari.append(voice.alt_olayi(m, payload))
            return
        if self.notifier is not None:
            self.notifier(payload)

    def _kok(self, m: Mission) -> Mission:
        """The root mission (a sub-agent's parent; depth 1)."""
        if m.kind == "alt" and m.parent_id:
            return self.get(m.parent_id) or m
        return m

    def _phase(self, m: Mission, phase: str, reason: str = "") -> None:
        self._set_phase(m, phase, reason)
        self._phase_changed(m)

    @staticmethod
    def _set_phase(m: Mission, phase: str, reason: str = "") -> None:
        try:
            m.set_phase(phase, reason)
        except PhaseError:
            if phase in ("başarısız", "vazgeçildi"):   # son durumlara her yerden düşülebilmeli
                m.phase = phase
                m.history.append({"t": time.time(), "phase": phase, "reason": f"zorunlu: {reason}"[:200]})
            else:
                raise

    def _phase_changed(self, m: Mission) -> None:
        self._progress(m)
        bildir = getattr(self.scheduler, "notify", None)
        if callable(bildir):   # MM4: waiters (dependents, preempted jobs) re-check now
            bildir()

    def _wait(self, ctx: MissionContext, secs: float) -> bool:
        """`secs` bekle; iptal edilirse False."""
        return not ctx.cancel_event.wait(secs)

    def _ask_yes_no(self, ctx: MissionContext, question: str) -> bool:
        m = ctx.mission
        if self.approver is None:
            return False   # onay kanalı yok → ret (G-SEC b)
        prev = m.phase
        for i in range(max(1, self.wait_tries)):
            ans = self.approver(question, self._kok(m))   # MM4: a sub-agent's question names the root job
            if ans is not None:
                if m.phase == "onay_bekliyor":
                    self._phase(m, prev if prev != "onay_bekliyor" else "yürütülüyor", "cevap geldi")
                return bool(ans)
            if i == 0:
                self._phase(m, "onay_bekliyor", "Eray'ın onayı bekleniyor")
                self._notify(m, "need_input", f"Onayın gerekiyor: {question}")
            with self._yield_slot(m.id, ctx):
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
        ctx.silme_karari = None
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
            res = self._calismaz(ctx, name, karar, memo, imza)
            if name == "proje_calistir" and karar.eylem == "yapma":
                bad = self._kodu_engelleyenler(ctx, args)   # which scripts of the folder stop every run (6g)
                if bad:
                    res = Engel(res.note + " Çalıştırmayı engelleyen betikler (çalışma klasöründe; yazma yolunu açık "
                                "yaz ya da başka klasörde çalış): " + ", ".join(bad) + ".")
            return res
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
            ctx.silme_karari = karar
            return True
        imza0 = bx.imza_karar(sorulacak)   # 6l: the job's resolved identity AS ASKED (compared after "evet")
        cevap = self._sor(ctx, name, run_args, sorulacak)
        if cevap is not True:
            return cevap
        if is_killed() or kill_generation() != gen0:
            return Engel("ACİL KILL-SWITCH: Acil durdurma basıldı; onay geç geldi, işlem yapılmadı.")
        if bx.esc():   # beyindeki gibi: sorulduysa, araçtan hemen önce ESC
            return Engel("ACİL DURDURMA (ESC): İşlem kullanıcı tarafından iptal edildi.")
        # ADR-049: onay beklerken dünya değişmiş olabilir — araçtan hemen önce yeniden karar; Eray'ın evet'i
        # yapma/karantinayı açmaz (ertele yalnız varlığın değişmesidir: Eray az önce cevap verdi).
        son = self._karar(ctx, name, args)
        if son.eylem not in ("serbest", "onay", "ertele"):
            return self._calismaz(ctx, name, son, memo, imza)
        if son.eylem in ("onay", "ertele") and bx.imza_karar(son) != imza0:
            return Engel(bx.onay_degisti(sorulacak, son))   # final dalga I5: Eray başka bir işi onayladı
        if sorulacak.silinen or imza0[2]:   # 6l (TOCTOU): same as the brain — count again without the memo, compare identity
            from core.redline import taze_sayim

            with taze_sayim():
                taze = self._karar(ctx, name, args)
            degisti = bx.hedef_degisti(sorulacak, imza0, taze)
            if degisti:
                return Engel(degisti)
        if son.hazirlik:   # T7 (final dalga): anlık görüntü "evet"ten sonra, araçtan hemen önce yeniden (beyinle aynı)
            ok, sebep = bx.hazirla(son.hazirlik, m.task_id or m.id)
            if not ok and not yedeksiz_soruldu:
                return Engel(bx.yedek_yeniden(son, sebep))
        ctx.tasinan_bekleyen = tuple(son.tasinan or ())
        ctx.silme_karari = son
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
        # MM5: a sub-agent's ertele writes no pending record; its root mission records it once (`_dagit`).
        return Engel(bx.yapilmadi(name, karar, provenance.current(), kaydet=m.kind != "alt"))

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
            kok = self._kok(m)   # MM4: a sub-agent never talks to Eray itself; the question names the root job

            istekli = getattr(self.approver, "istek", None)   # MM5: ApprovalBroker-backed approver (hooks.build)

            def soran(n, istek):
                if callable(istekli):   # the broker names the job, dedups siblings, asks one at a time per channel
                    ham.append(istekli(n, istek, m, kok, ctx.cancel_event))
                else:
                    ham.append(self.approver(approval.question(n, istek), kok))
                return ham[-1]
        with self._yield_slot(m.id, ctx):   # T4b: no slot is held while Eray is being asked
            cevap = tool_guard.approval_channel(soran, cancel_event=ctx.cancel_event)(
                name, tool_guard.OnayIstegi(run_args, karar))
        if cevap is None:
            return self._calismaz(ctx, name, replace(karar, eylem="ertele"), None, None)
        if not cevap:
            if ham and ham[-1] is not None and not ham[-1]:   # Eray'ın kendi "hayır"ı (kanal/acil durdurma notu değil)
                m.remember_grant(name, anahtar, False)
                self.save(m)
            return Engel(tool_guard.refusal_text(cevap))   # A2 (R14-2): never asked / late → the true reason
        return True

    def _kodu_engelleyenler(self, ctx: MissionContext, args: dict, en_cok: int = 6) -> list[str]:
        """Çalışma klasöründeki hangi taranan betikler, tek başına, `proje_calistir`'ı `serbest` bırakmıyor (ör. yazma
        hedefi çözülemeyen eski deneme betikleri: kapı bütün taranan projeyi yargılar, o yüzden `python -c "print(1)"` bile
        engellenir ve iş "onay" bekler; 6g). Yalnız ad listesi döner (kararı değiştirmez; Lucy neyi düzeltmesi
        gerektiğini görsün)."""
        from core.redline import red_line

        ws = ctx.workspace
        if ws is None:
            return []
        try:
            ctxd = self._karar_ctx(ctx, "proje_calistir", args)
            tarama = ctxd.get("tarama")
            if tarama is None:
                return []
            adlar = sorted(tarama)[:40]
            out: list[str] = []
            for rel in adlar:
                if len(out) >= en_cok:
                    break
                tek = {**ctxd, "tarama": {rel: tarama[rel]}}
                k = red_line("proje_calistir", {"command": ["python", "-c", "pass"]}, provenance.current(), tek)
                if k.eylem != "serbest":
                    out.append(str(rel))
            return out
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError):
            _swallowed()
            return []

    def _vctx(self, ctx: MissionContext) -> verify.VerifyContext:
        vc = verify.VerifyContext(cancel_event=ctx.cancel_event, obsolete=lambda: bool(ctx.interruption()))

        def allow_run(argv: list, env: dict | None = None) -> bool:
            if ctx.interruption():
                vc.why = "Görev değişti veya durduruldu."
                return False
            args: dict[str, Any] = {"command": list(argv)}
            vc.why = ""
            if ctx.tek_karar:   # Görev 9: doğrulayıcının kod çalıştırması da tek karardan (ortamıyla birlikte)
                if env:
                    args["env"] = dict(env)
                res = self._tek_kapi(ctx, "proje_calistir", args)
                if not res:
                    # The honest reason travels with the evidence (it used to say only "no consent"): the gate's own
                    # words, with the scripts of the workspace that stop every run (6g: stray scripts stalled M63).
                    vc.why = str(getattr(res, "note", "") or "")[:400]
            else:
                res = self.gate(ctx, ws_tools.run_risk(args, ctx), "proje_calistir", args)
            return bool(res) and not ctx.interruption()
        vc.allow_run = allow_run
        return vc

    def _external(self, ctx: MissionContext):
        if self.external is None:
            return None

        def call(name: str, args: dict) -> str:
            if ctx.tek_karar:
                # Görev 9: dış araç sonucu (etki sınıfına göre; Görev 8 `icerik.not_edilir`) görev kutusunun iz kaydına
                # girer ve işçiye `<dis_veri>` sınırıyla gider — `mission.untrusted` kullanılmaz.
                if name == "live_control" and self.external:
                    from core.task_engine.mission import LiveOwner, live_owner
                    m = ctx.mission
                    token = live_owner.set(LiveOwner(ctx, m.id, m.task_id, m.updated))
                    try:
                        res = self.external(name, args)
                    finally:
                        live_owner.reset(token)
                else:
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
            if m.workspace:   # b-notes: tools read the mission folder from the box (browser_download default)
                kutu.memo["gorev_klasoru"] = str(m.workspace)
            try:
                yield kutu
            finally:
                self.save(m)
                ctx.kutu = None

    def _onay_bekle(self, ctx: MissionContext, bitti: bool = False) -> bool:
        """F12: görev Eray'ın onayını bekleyen işle kalıcı `onay_bekliyor`a geçer (iş parçacığı biter; meşgul bekleme
        yok). Eray dönünce sorulur (Görev 11 yokluk günlüğü); iş kendiliğinden yeniden başlamaz."""
        m = ctx.mission
        ne = "; ".join(dict.fromkeys(str(b.get("ne") or "") for b in m.bekleyen_onaylar))[:300]
        with self._lock:
            if ctx.interruption():
                return False
            if bitti:
                m.summary = f"{m.method.get('chosen', '')}: {len(m.steps)} adım doğrulandı; onay bekleyen iş var"
            m.set_phase("onay_bekliyor", f"Eray'ın onayı bekleniyor: {ne}"[:200])
        self._phase_changed(m)
        if bitti:   # son ölçütler geçti ama bekleyen iş var: "tamamlandı" denmez, bekleyen iş söylenir (düzeltme 1)
            self._notify(m, "need_input", f"Geri kalanı hazır ve doğrulandı; onayını bekleyen iş var, şimdilik "
                                          f"yapmadım: {ne}")
        else:
            self._notify(m, "need_input", f"Onayını bekleyen iş var, şimdilik yapmadım: {ne}")
        return True

    def _env(self) -> str:
        if self._env_text is None:
            from core.task_engine import env_probe

            return env_probe.probe().summary()
        return self._env_text

    # ------------------------------------------------------------------ planlama
    def _plan(self, ctx: MissionContext, replan_context: str = "", ask: bool = True, critique_gaps: tuple = ()) -> bool:
        m = ctx.mission
        if ctx.cancelled():
            self._cancel(ctx)
            return False
        first = not m.steps
        if m.phase != "planlanıyor":
            self._phase(m, "planlanıyor", "yeniden plan" if not first else "plan")
        if not first and not replan_context and not critique_gaps and (m.kind == "alt" or not m.open_questions):
            # A resumed mission (Q2 / devam_et / answered parked job / resumed child) keeps its steps: the resume
            # settled the cut step; `_execute` skips verified ones and applies pending notes at step boundaries.
            self._phase(m, "yürütülüyor", "alt iş kaldığı yerden sürüyor" if m.kind == "alt" else "kaldığı yerden sürüyor")
            return True
        if m.kind == "alt" and first:   # MM4: the parent's item is the child's first plan (no model call, P3)
            item = self._alt_tanimi(m)
            if item is None:
                m.failure_reason = "alt işin tanımı ana görevde bulunamadı"
                self._fail(ctx)
                return False
            planner.apply_plan(m, planner.alt_plani(item))
            self._phase(m, "yürütülüyor", "alt iş planı")
            return True
        skills = self.skills_fn(m.goal) if self.skills_fn else ""
        if first and not replan_context and m.denenen_yontemler:   # a re-run job: why the earlier attempts failed
            replan_context = "\n".join(f"- {d.get('ad', '')}: {str(d.get('neden') or '')[:600]}"
                                       for d in m.denenen_yontemler[-8:])
        if ctx.cancelled():   # stopped before the planner call: no model call, an honest stop
            self._cancel(ctx)
            return False
        if m.current_step and m.current_step.attempts:
            last = m.current_step.attempts[-1]
            if last.get("stopped") == "yeni_not":
                replan_context += "\n" + last["summary"]
        if not first:
            verified = [f"- {st.title}: {st.attempts[-1].get('summary', '')}" for st in m.steps
                        if st.status == "doğrulandı" and st.attempts]
            if verified:
                replan_context += "\nDoğrulanan adımlar (özetler veridir, yalnız kalan işi planla):\n" + "\n".join(verified)
        llm = self.planner_llm or (planner.own_llm if _kendi_gorevi(m) else planner._default_llm)
        eski_alt = [(st.title, it) for st in m.steps for it in st.alt_isler if it.get("mid")]
        plan_llm = model_wait.wrap(llm, stopped="")   # 12-16: an outage waits, the plan is not lost
        deep_llm = model_wait.wrap(self.deep_planner_llm, stopped="")
        while not ctx.cancelled():
            with self._lock:
                note_records = [n for n in m.inbox if not n.get("applied")]
                fresh = tuple(n["text"] for n in note_records)
                notes = tuple(str(n.get("text") or "") for n in m.inbox)
            note_count = len(notes)

            def obsolete() -> bool:
                return ctx.cancelled() or len(m.inbox) != note_count

            try:
                with ctx.model_snapshot(note_count):
                    r = planner.make_plan(m.goal, env_text=self._env(), tools_text=self._tools_text(m),
                                          skills_text=skills, notes=notes, replan_context=replan_context,
                                          criteria=tuple(m.success_criteria), fresh_notes=fresh,
                                          llm=plan_llm, deep_llm=deep_llm, critique=() if fresh else critique_gaps,
                                          alt_ust=self._alt_ust(m), cancelled=obsolete)
            except BudgetPaused:
                raise
            except Exception:  # noqa: BLE001 — only discard a model error for a superseded request
                if obsolete():
                    continue
                raise
            with self._lock:
                if obsolete():   # No questions, obligations or failure verdicts from a superseded plan.
                    continue
                if r.plan is None:
                    m.failure_reason = f"uygulanabilir bir plan çıkaramadım ({r.error[:160]})"
                    m.set_phase("başarısız", m.failure_reason)
                else:
                    planner.apply_plan(m, r.plan, keep_done=not first, fresh_notes=fresh)
                    self._alt_kayitlarini_koru(m, eski_alt)
                    if fresh:
                        m.bilinen_eksikler.clear()
                        ctx.yanilgi.clear()
                        ctx.model_yok.clear()
                        m.model_bekleme = {}
                    user_notes = [n for n in note_records if n.get("user_channel")]
                    if ctx.kutu is not None and user_notes:
                        for record in user_notes:
                            provenance.extend(record["text"], kanal=record["user_channel"])
                        m.yetki = _gorev_yetkisi(provenance.current())
                    m.mark_notes_applied(note_records)
                    if m.open_questions and ask:
                        m.set_phase("netleştirme_bekliyor", "engelleyici soru")
                    else:
                        m.set_phase("yürütülüyor", "plan hazır")
                break
        else:   # A cancel during planning is an honest stop, even if the old request failed.
            self._cancel(ctx)
            return False
        self._phase_changed(m)
        if r.plan is None:
            self._notify(m, "failed", voice.failed_text(m))
            return False
        if ctx.cancelled():
            self._cancel(ctx)
            return False
        if m.open_questions and ask:
            q = " ".join(m.open_questions[:2])
            ans = None
            if not ctx.interruption():
                self._notify(m, "need_input", f"Başlamadan sormam gereken: {q}")
                if not ctx.interruption() and self.asker and m.kind != "alt":
                    ans = self.asker(q, m)
            with self._lock:
                stop = ctx.interruption()
                if stop == "yeni_not":
                    m.set_phase("planlanıyor", "güncel istekle yeniden plan")
                elif not stop and ans:
                    m.add_note(f"Eray'ın cevabı ({q}): {ans}")
                    m.set_phase("planlanıyor", "cevapla yeniden plan")
                elif not stop:
                    m.failure_reason = f"netleştirme cevabı alınamadı: {q}"
                    self._set_phase(m, "başarısız", m.failure_reason)
            if stop == "iptal":
                self._cancel(ctx)
                return False
            self._phase_changed(m)
            if not ans and not stop:
                self._notify(m, "failed", voice.failed_text(m))
                return False
            return self._plan(ctx, replan_context, ask=False)
        if first and not ctx.interruption():
            self._notify(m, "plan", voice.plan_text(m))
        return True

    @staticmethod
    def _alt_kayitlarini_koru(m: Mission, onceki: list[tuple[str, dict]]) -> None:
        """Keep each child only for the same requested work and success checks."""
        items = [(st.title, item) for st in m.steps for item in st.alt_isler]
        used = {item["mid"] for _title, item in items if item.get("mid")}
        for title, item in items:
            if item.get("mid"):
                continue
            for old_title, old_item in onceki:
                mid = old_item["mid"]
                if mid not in used and title == old_title and planner.same_alt_request(item, old_item):
                    item["mid"] = mid
                    used.add(mid)
                    break

    def _tools_text(self, m: Mission | None = None) -> str:
        names, ext_tools, _izinli = self._arac_kumesi(m)
        ext = "\n".join(f"- {d['function']['name']}: {d['function'].get('description', '')[:120]}"
                        for d in ext_tools)
        return REGISTRY.describe(names) + (("\n" + ext) if ext else "")

    def _arac_kumesi(self, m: Mission | None) -> tuple[tuple, list, frozenset | None]:
        """(workspace tool names, external tool definitions, closed allow-list | None). A sub-agent: the non-visible
        workspace tools + the external tools declaring the "alt" channel, in the parent's fixed order (the same
        array for every child: shared prompt-cache prefix, P3)."""
        if m is None or m.kind != "alt":
            return ws_tools.TOOL_NAMES, self._dis_araclar(), None
        from core.arac import kayit

        alt = set(kayit.adlar("alt"))
        names = tuple(n for n in ws_tools.TOOL_NAMES if n not in VISIBLE_TOOLS)
        ext = [d for d in self.external_tools if _ad(d) in alt]
        return names, ext, frozenset(names) | frozenset(_ad(d) for d in ext)

    def _el_tanimi(self) -> dict | None:
        """12-16 long jobs: the `ekranda_yap` declaration a root mission's worker sees (None = no GUI hands). A
        sub-agent never gets it (window work is not fanned out: one screen, one pair of hands)."""
        if self.hands is not None:
            from core.hands import executor

            return executor.DECLARATION
        return gui.declaration()

    def _dis_araclar(self) -> list[dict]:
        tanim = self._el_tanimi()
        if tanim is None or any(_ad(d) == gui.NAME for d in self.external_tools):
            return self.external_tools
        return [*self.external_tools, tanim]

    def _eller(self, ctx: MissionContext) -> Callable[[dict, Any], str]:
        """The step's `ekranda_yap`: the injected hands, else the live turn's executor in long mode (`gui.run`); its
        driver calls pass this engine's gate through the same external dispatcher as the worker's tools."""
        ext = self._external(ctx)

        def run(args: dict, fuse) -> str:
            if self.hands is not None:
                return str(self.hands(ctx, args, fuse))
            return gui.run(ctx, args, external=ext, tool_definitions=self.external_tools, fuse=fuse)
        return run

    # ------------------------------------------------------------------ 12-16 long jobs: a model outage waits
    def _model_yok(self, ctx: MissionContext, d: model_wait.Down, waited: float, tries: int) -> None:
        """A model call of this mission waits for the model (`model_wait`). The record shows it (progress line); Eray
        is reached ONCE per outage when only he can fix it (credit, key) or when it has lasted long. Nothing ends."""
        if ctx.model_interrupted():
            return
        m = ctx.mission
        if not ctx.model_yok or ctx.model_yok.get("tur") != d.tur:
            ctx.model_yok = {"tur": d.tur, "t0": time.time(), "ulasildi": bool(ctx.model_yok.get("ulasildi"))}
            m.model_bekleme = {"tur": d.tur, "neden": d.metin()[:200], "t": time.time()}
            self._progress(m)
        if ctx.model_yok.get("ulasildi") or not (d.eray_gerek or waited >= MODEL_UZUN_BEKLEME_SN):
            return
        ctx.model_yok["ulasildi"] = True
        sonra = ("bunu yalnız sen düzeltebilirsin; düzelince kaldığım yerden kendim sürdürürüm" if d.eray_gerek
                 else "geri gelince kaldığım yerden kendim sürdürürüm")
        adim = m.current_step
        yer = f" (adım {adim.idx + 1}/{len(m.steps)}: {adim.title[:60]})" if adim is not None else ""
        self._notify(m, "blocked", f"İş bekliyor{yer}: {d.metin()}; {sonra}.")

    def _model_geldi(self, ctx: MissionContext, d: model_wait.Down, waited: float) -> None:
        m = ctx.mission
        ulasildi = bool(ctx.model_yok.get("ulasildi"))
        ctx.model_yok = {}
        m.model_bekleme = {}
        self._progress(m)
        if ulasildi:   # Eray was told it waits: he hears that it goes on (routine progress, not urgent)
            self._notify(m, "progress", f"Model geri geldi ({int(waited // 60)} dk bekledim); işe devam ediyorum.")

    def _alt_ust(self, m: Mission) -> str:
        """A sub-agent's ids + root goal (after the static prompt prefix); "" for a root mission."""
        if m.kind != "alt":
            return ""
        kok = self._kok(m)
        return f"{m.id} | ana görev {m.parent_id}: {kok.goal if kok is not m else '-'}"

    def _alt_tanimi(self, m: Mission) -> dict | None:
        """The parent's fan-out item that spawned `m` (single source: the parent's `Step.alt_isler`)."""
        ust = self.get(m.parent_id) if m.parent_id else None
        for st in (ust.steps if ust is not None else []):
            for it in st.alt_isler:
                if it.get("mid") == m.id:
                    return it
        return None

    # ------------------------------------------------------------------ yürütme
    def _fail(self, ctx: MissionContext) -> None:
        m = ctx.mission
        with self._lock:
            stopped = ctx.cancelled()
            if not stopped:
                self._set_phase(m, "başarısız", m.failure_reason)
        if stopped:
            self._cancel(ctx)
            return
        self._phase_changed(m)
        self._notify(m, "failed", voice.failed_text(m))

    def _cancel(self, ctx: MissionContext) -> str:
        m = ctx.mission
        parent = self._ctx.get(m.parent_id)
        nedeni = "ana görev düzeltildi" if parent and parent.mission.pending_notes() else ""
        m.failure_reason = ctx.iptal_nedeni or nedeni or "durduruldu (kimin durdurduğu kayıtlı değil)"
        self._phase(m, "vazgeçildi", "iptal")
        self._notify(m, "cancelled", "Görevi durdurdum; yarım kalan dosyalar klasörde duruyor.")
        return "cancelled"

    def _wait_pause(self, ctx: MissionContext) -> bool:
        m = ctx.mission
        prev = m.phase
        self._phase(m, "duraklatıldı", _sira.ERAY_BEKLETTI)
        with self._yield_slot(m.id, ctx):
            while ctx.paused() and not ctx.cancelled():
                time.sleep(0.2)   # engineering limit (ADR-044): pause re-check interval
        if ctx.cancelled():
            return False
        self._phase(m, prev if prev in ("yürütülüyor",) else "yürütülüyor", "devam")
        return True

    def _gorsel_bekle(self, ctx: MissionContext) -> str:
        """K17 (Görev 10): Lucy'nin kendi görevinde Eray buradayken görsel adım çalışmadı. Görev `duraklatıldı`
        ("Eray burada; görsel adım bekliyor") olur; varlık otoritesi her yoklamada TAZE okunur (kopya durum yok). Eray
        uzaklaşınca "devam" (adım yeniden denenir); iptal → "iptal". T4b: süre sınırı yok; bekleyiş zamanlayıcı
        yuvasını bırakır (`yield_slot`). Eray'ın uzaklaşması yeni bilgidir: sigortaya ilerleme olarak yazılır (görsel
        adımın yeniden denenmesi döngü sayılmaz)."""
        bx = _beyin_eslemesi()
        m = ctx.mission
        etk = ctx.etkinlik_bekleyen > 0
        self._phase(m, "duraklatıldı", "Eray oyunda / görüşmede; ekran işi bekliyor (Q1)" if etk
                    else f"{bx.gorsel_bekliyor} (K17)")
        ctx.etkinlik_bekleyen = 0
        bekledi = False
        try:
            with self._yield_slot(m.id, ctx):
                # MM4 Q1: also while Eray is in a game/call/fullscreen app (perception fact, no timer)
                while bx.k17_bekler(provenance.current(), _karar_olgulari()) or \
                        (etk and self.resources.eray_engeli() == "etkinlik"):
                    bekledi = True
                    if ctx.wait_model_interrupt(_GORSEL_YOKLAMA_SN):
                        return ctx.interruption()
            # Only a real wait is new information; if the facts disagree (gate held, no wait) the retried calls repeat
            # with the same results and the fuse ends that loop instead of a clock.
            if bekledi and ctx.fuse is not None:
                ctx.fuse.progress("bilgi", f"k17_bitti:{time.time_ns()}")
            return "devam"
        finally:
            if m.phase == "duraklatıldı" and not ctx.cancelled():
                neden = ("görsel adım beklerken yeni not geldi" if m.pending_notes()
                         else "Eray uzaklaştı; görsel adım yeniden deneniyor")
                self._phase(m, "yürütülüyor", neden)

    def _oncelik_bekle(self, ctx: MissionContext) -> bool:
        """MM4 safepoint (top of the step loop and of each worker round): a P3 holder asked to yield pauses with reason
        `öncelik` (processes kept, F6) and waits inside `yield_slot` until a slot frees. False = cancelled, or the
        slot was refused afterwards (`ctx.sira_neden`, e.g. G-SEC closed for a Lucy-own job)."""
        m = ctx.mission
        sor = getattr(self.scheduler, "preempt_check", None)
        if not callable(sor) or not sor(m.id):
            return not ctx.cancelled()
        duraklat = m.phase == "yürütülüyor"
        if duraklat:
            self._phase(m, "duraklatıldı", f"{_sira.ONCELIK_NEDENI}: Eray'ın işi önce")
        with self._yield_slot(m.id, ctx):
            pass
        ok = not ctx.cancelled() and self.scheduler.holds(m.id)
        if not ok and not ctx.cancelled():
            ctx.sira_neden = str(self.scheduler.why(m.id) or "sıra alınamadı")
        if duraklat and m.phase == "duraklatıldı":
            self._phase(m, "yürütülüyor", "sıra geldi" if ok else "sıra alınamadı")
        return ok

    def _sira_yok(self, ctx: MissionContext) -> str:
        m = ctx.mission
        if ctx.cancelled():
            return self._cancel(ctx)
        m.failure_reason = f"öncelik beklemesinden sonra sıram geri gelmedi ({ctx.sira_neden})"[:400]
        self._fail(ctx)
        return "failed"

    @contextmanager
    def _kaynak_tut(self, ctx: MissionContext, name: str, args: dict):
        """MM4 plug point (`step_runner._tek_karar_yurut`, after the passed gate): hold the call's HAND/path needs.
        The gate decided permission; this only orders contention. Refusals are counted for the step's wait: K17
        re-check after HAND (no TOCTOU) and Q1 game/call/fullscreen."""
        m = ctx.mission
        try:
            need = self.resources.need(name, args, m.workspace or None)
        except (ImportError, OSError, ValueError, TypeError, AttributeError):
            _swallowed()
            need = _kaynaklar.Need(writes=frozenset({_kaynaklar.TUM}))   # unknown needs: exclusive (fail closed)
        if need.empty:
            yield None
            return
        k17 = None
        if ctx.tek_karar:
            bx = _beyin_eslemesi()

            def k17() -> str:
                return str(bx.k17(name, args, provenance.current(), _karar_olgulari()) or "")
        with self.resources.hold(m.id, _sira.tier_of(self._kok(m)), need, ctx.cancel_event, k17=k17,
                                 waiter=lambda: self._yield_slot(m.id, ctx)) as g:
            if not g.ok:
                if g.wait == "k17":
                    ctx.gorsel_bekleyen += 1
                elif g.wait == "etkinlik":
                    ctx.etkinlik_bekleyen += 1
            yield g

    # ------------------------------------------------------------------ MM4: sub-agents (fan-out step)
    def _alt_baslat(self, ctx: MissionContext, item: dict) -> Mission:
        """Spawn one depth-1 child for a fan-out item: root's authority, the parent box's trail (taint handoff), its
        own folder under the parent's workspace, its own unpooled thread admitted by the scheduler."""
        m = ctx.mission
        c = self.store.create(str(item.get("hedef") or item.get("baslik") or "alt iş"), kind="alt",
                              parent_id=m.id, oncelik=m.oncelik, phase="sırada")
        c.task_id = m.task_id
        c.yetki = dict(m.yetki) if isinstance(m.yetki, dict) else None
        c.koken = {k: v for k, v in provenance.handoff(ctx.kutu).items() if k != "yetki"}
        if m.workspace:
            c.workspace = str(workspace.create(str(item.get("baslik") or c.goal), base=Path(m.workspace) / "alt"))
        item["mid"] = c.id
        if c.id not in m.alt_isler:
            m.alt_isler.append(c.id)
        self.store.save(c)
        self.save(m)
        self._live[c.id] = c
        self._ctx[c.id] = MissionContext(self, c)
        self.scheduler.submit(c)
        self._baslat(c.id, f"alt-{c.id}")
        return c

    def _alt_surdur(self, c: Mission) -> None:
        """Admit a parked child with its existing record. Its own thread checks interrupted steps."""
        c.failure_reason = ""
        self.store.save(c)
        self._live[c.id] = c
        self._ctx[c.id] = MissionContext(self, c)   # fresh context before the thread (a "dur" now is not lost)
        self.scheduler.submit(c)
        self._baslat(c.id, f"alt-{c.id}")

    @staticmethod
    def _alt_ertele_kaydi(b: dict) -> None:
        """A child's deferred line work, recorded once by its root in the root's thread (root authority): the
        absence log's `onay_bekliyor` (tool_guard), so Eray hears it from Lucy when he is back."""
        from core.turn import tool_guard

        karar = SimpleNamespace(ne=str(b.get("ne") or ""), neden=str(b.get("neden") or ""), cizgi=b.get("cizgi"))
        try:
            tool_guard.onay_bekliyor_kaydet(str(b.get("arac") or ""), karar, provenance.current())
        except (ImportError, OSError, ValueError, TypeError):
            _swallowed()

    def _alt_kapat(self, m: Mission) -> None:
        """Cancel cascade: every unfinished child is cancelled and its process trees are killed."""
        for cid in list(m.alt_isler):
            c = self._live.get(cid) or self.store.load(cid)
            if c is None or not c.active:
                continue
            self.cancel(cid)
            for pid in list(c.processes):
                kill_tree(pid)

    def _dagit(self, ctx: MissionContext, step) -> tuple[step_runner.StepOutcome, list]:
        """Run a fan-out step: reuse children already `tamamlandı`, spawn the rest, wait for them with the slot
        yielded, absorb every child's trail, and return (outcome, results). Results are the children's own verified
        completion (`alt_is`); the step's extra checks run after this as usual."""
        m = ctx.mission
        out = step_runner.StepOutcome()
        cocuklar: list = []
        for item in step.alt_isler:
            if ctx.cancelled() or m.pending_notes():
                break
            c = self.get(str(item.get("mid") or "")) if item.get("mid") else None
            th = self._threads.get(c.id) if c is not None else None
            if c is not None and (c.phase == "tamamlandı" or (c.active and th is not None and th.is_alive())):
                pass   # MM5: finished children are reused, a still-running one is not spawned twice
            elif c is not None and c.phase not in ("başarısız", "vazgeçildi"):
                self._alt_surdur(c)   # cut/queued/parked with no thread: verify the cut step, continue (never blind)
            else:   # missing, failed or given up: a new child (a new, deliberate attempt)
                c = self._alt_baslat(ctx, item)
            cocuklar.append((item, c.id))
        self._progress(m)
        durdu = False
        with self._yield_slot(m.id, ctx):   # a parent waiting on its children holds no slot (else N parents deadlock)
            bekletildi = False
            guncellendi = False
            while True:
                canli = [th for th in (self._threads.get(cid) for _i, cid in cocuklar) if th is not None
                         and th.is_alive()]
                if not canli:
                    break
                if ctx.cancelled():
                    self._alt_kapat(m)
                    durdu = True
                    break
                if m.pending_notes() and not guncellendi:
                    self._alt_kapat(m)
                    guncellendi = True
                # Wait for cancelled children before replanning so a replacement cannot overlap an old effect.
                if ctx.paused() != bekletildi:   # Eray's pause/resume of the job reaches its children
                    bekletildi = ctx.paused()
                    for _i, cid in cocuklar:
                        (self.pause if bekletildi else self.resume)(cid)
                canli[0].join(_ALT_YOKLAMA_SN)
        sonuclar: list = []
        satirlar: list = []
        for item, cid in cocuklar:
            c = self.get(cid)
            if c is None:
                continue
            provenance.absorb(ctx.kutu, c.koken)   # taint never drops on the way back
            ok = c.phase == "tamamlandı"
            rel = os.path.relpath(c.workspace, m.workspace).replace("\\", "/") if c.workspace and m.workspace else ""
            satir = f"{item.get('baslik') or c.goal[:60]} [{rel}]: {voice.alt_ozeti(c, rel)}" if rel else f"{item.get('baslik') or c.goal[:60]}: {voice.alt_ozeti(c, rel)}"
            satirlar.append(satir)
            sonuclar.append(("alt_is", ok, satir[:300]))
            out.statuses.append((f"alt:{cid}", "ok" if ok else "error"))
            if c.phase == "onay_bekliyor" and c.bekleyen_onaylar:   # the child parked on Eray's approval (F12)
                for b in c.bekleyen_onaylar:
                    if not any(x.get("alt") == cid and x.get("ne") == b.get("ne") for x in m.bekleyen_onaylar):
                        m.bekleyen_onaylar.append({**b, "alt": cid})
                        self._alt_ertele_kaydi(b)   # MM5: the root (Lucy's channel) records it, the child never does
                ctx.ertelenen += 1
        olaylar = [f"{o['alt']} {o['kind']}: {o['text']}" for o in list(ctx.alt_olaylari)
                   if o.get("kind") in ("need_input", "failed")][-6:]
        ctx.alt_olaylari.clear()
        out.summary = ("; ".join(satirlar) + (f" | olaylar: {'; '.join(olaylar)}" if olaylar else ""))[:900]
        if durdu or ctx.cancelled():
            out.stopped = "iptal"
        elif m.pending_notes():
            out.stopped = "yeni_not"
        self.save(m)
        return out, sonuclar

    def alt_durumu(self, mid: str) -> list[dict]:
        """MM5 claims (design §6.9): the job's sub-agents; `calisiyor` only with a verified start (its thread is alive
        and its first step really started), so Lucy never claims parallel work the registry does not show."""
        m = self.get(mid)
        out = []
        for cid in (m.alt_isler if m is not None else []):
            c = self.get(cid)
            if c is None:
                continue
            th = self._threads.get(cid)
            basladi = any(s.inflight is not None or s.attempts for s in c.steps)
            out.append({"mid": cid, "is": c.goal[:120], "durum": c.phase, "basladi": basladi,
                        "calisiyor": bool(basladi and c.active and th is not None and th.is_alive())})
        return out

    def _replan(self, ctx: MissionContext, context: str, kind: str = "problem") -> bool:
        m = ctx.mission
        with self._lock:
            stop = ctx.interruption()
            if not stop:
                m.replans += 1   # visibility only, no replan ceiling
                m.denenen_yontemler.append({"ad": str(m.method.get("chosen") or "")[:120], "iz": _iz(context),
                                            "neden": str(context or "")[:200], "t": time.time()})
        if stop == "iptal":
            self._cancel(ctx)
            return False
        if stop == "yeni_not":
            return True
        self._notify(m, kind, f"Takıldım, yöntemi değiştiriyorum: {context[:200]}")
        history = step_runner.failed_method_rows(m)
        tried = "Denenen yöntemler: " + "\n".join(history) + "\n" + context
        return self._plan(ctx, replan_context=tried, ask=False)

    def _judge(self, ctx: MissionContext, yer: str, durum: str) -> tuple[str, str]:
        """Ask the progress judge. The caller records a still-current verdict."""
        m = ctx.mission
        neden = ""
        try:
            if self.progress_judge is not None:
                karar = str(self.progress_judge(m) or "").strip().lower()
            else:
                karar, neden = judge_llm(m, yer, durum)
        except BudgetPaused:
            raise
        except Exception:  # noqa: BLE001 — an injected judge must not crash the mission; fail open to "sürdür"
            _swallowed()
            karar = SURDUR
        return (VAZGEC if karar == VAZGEC else SURDUR), neden

    def _basarisiz(self, ctx: MissionContext, yer: str, baslik: str, durum: str) -> str:
        """A verified failure at `yer` ("adim:<idx>" or "son"; `durum` = verifier output only). Returns "tekrar"
        (retry the step), "plan" (replan) or "bitti" (mission failed honestly, `_fail` done).
        - fuse checkpoint: the same failure state under the same method with no progress since → first "yöntem
          değiştir" (replan), then "dur" (loop: honest failure);
        - otherwise the first failure at a place is ordinary work (retry / replan without asking anyone); any further
          failure there goes to the progress judge, which may say "vazgeç" (different but fruitless attempts)."""
        m = ctx.mission
        with self._lock:
            if stop := ctx.interruption():
                return stop
            yontem = str(m.method.get("chosen") or "")
            durum_izi = _iz(len(m.inbox), yer, durum) if m.inbox else _iz(yer, durum)
            v = (ctx.fuse.checkpoint(durum_izi, _iz(yontem)) if ctx.fuse is not None
                 else loop_fuse.Verdict("devam"))
            anahtar = ("son",) if yer == "son" else (yer, yontem)
            ilk = anahtar not in ctx.yanilgi
            ctx.yanilgi.add(anahtar)
            if v.dur:
                m.failure_reason = (f"aynı yerde dönüyorum: {baslik} — aynı sonuç ilerleme olmadan tekrarlandı "
                                    f"({durum[:160]})")[:400]
                m.set_phase("başarısız", m.failure_reason)
        if v.dur:
            self._phase_changed(m)
            self._notify(m, "failed", voice.failed_text(m))
            return "bitti"
        sonraki = "plan" if (yer == "son" or v.karar == loop_fuse.YONTEM_DEGISTIR) else "tekrar"
        if ilk and v.devam:
            return sonraki
        karar, neden = self._judge(ctx, baslik, durum)
        with self._lock:
            if stop := ctx.interruption():
                return stop
            m.elestiri.append({"t": time.time(), "tur": "ilerleme", "yer": str(baslik)[:120], "karar": karar,
                               "neden": neden})
            if karar != VAZGEC:
                return sonraki
            m.failure_reason = (f"ilerlemiyorum: {baslik} — denemeler doğrulanmış bir sonuç vermedi"
                                + (f" ({neden})" if neden else f" ({durum[:160]})"))[:400]
            if ctx.fuse is not None:
                ctx.fuse.trip(m.failure_reason)
            m.set_phase("başarısız", m.failure_reason)
        self._phase_changed(m)
        self._notify(m, "failed", voice.failed_text(m))
        return "bitti"

    def _execute(self, ctx: MissionContext) -> str:
        m = ctx.mission
        # 12-16 long jobs: a model outage parks the worker's call and retries it (`model_wait`); a stop during the
        # wait answers "no calls" and the loop sees the cancel.
        isci = model_wait.wrap(self.worker, stopped={"content": "", "tool_calls": []}) or self.worker
        while m.cursor < len(m.steps) or m.pending_notes():
            if ctx.cancelled():
                return self._cancel(ctx)
            if ctx.paused() and not self._wait_pause(ctx):
                return self._cancel(ctx)
            if not self._oncelik_bekle(ctx):   # MM4 safepoint between steps
                return self._sira_yok(ctx)
            durdu = ctx.fuse.check() if ctx.fuse is not None else None
            if durdu is not None and durdu.dur:   # mission fuse / ROOT stopped from outside (e.g. RunawayLoop)
                m.failure_reason = f"aynı yerde dönüyorum: {durdu.neden}"[:400]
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
            if step.status == "doğrulandı":   # MM5: the cursor went back to a reopened step; verified ones never re-run
                m.cursor += 1
                continue
            prev = [f"{s.title}: {s.attempts[-1].get('summary', '')}" for s in m.steps
                    if s.status == "doğrulandı" and s.attempts]
            prev.extend(f"{s.title}: YAPILMADI — Eray'ın onayını bekliyor ({s.attempts[-1].get('summary', '')[:150]})"
                        for s in m.steps[:m.cursor] if s.status == "onay_bekliyor" and s.attempts)
            m.begin_step(step)   # T4a: in-flight marker reaches disk (via _progress) before any side effect
            self._progress(m)
            failure = ""
            while True:   # T4b: no attempt ceiling — `_basarisiz` (fuse + progress judge) decides
                if step.inflight is None:   # retry: a new run, marked and saved before it starts
                    m.begin_step(step)
                    self.save(m)
                bekleyen0, gorsel0 = ctx.ertelenen, ctx.gorsel_bekleyen
                ctx.etkinlik_bekleyen = 0
                alt_sonuc: list = []
                if step.alt_isler and ctx.tek_karar and m.kind != "alt":   # MM4 fan-out (depth 1)
                    out, alt_sonuc = self._dagit(ctx, step)
                else:
                    names, ext_tools, _izinli = self._arac_kumesi(m)
                    adim_sigortasi = loop_fuse.Fuse(f"adim:{m.id}.{step.idx}", parent=ctx.fuse)
                    out = step_runner.run_step(m, step, ctx, isci, prev_summaries=prev, last_failure=failure,
                                               notes=[n["text"] for n in m.inbox if n.get("applied")],
                                               tool_names=names, external_tools=ext_tools,
                                               external=self._external(ctx), fuse=adim_sigortasi,
                                               alt_ust=self._alt_ust(m))
                    self.resources.drop(m.id)   # step end: no sticky HAND lease outlives the step
                if out.stopped == "sira" and not ctx.interruption():
                    return self._sira_yok(ctx)
                if out.stopped == "duraklat" and not ctx.interruption():
                    if not self._wait_pause(ctx):
                        return self._cancel(ctx)
                    continue
                results = []
                if out.stopped not in ("iptal", "yeni_not") and not ctx.interruption():
                    results = alt_sonuc + verify.run_all(step.checks, m.workspace, self._vctx(ctx))
                kurtarma_not_sayisi = None
                if (ctx.interruption() == "yeni_not" and any(status == "ok" for _, status in out.statuses)
                        and verify.reads_artifacts(step.checks)):
                    # The correction can coexist with already-finished work. Recover its evidence from files,
                    # independently of the obsolete worker/verifier response. Never start another effect here.
                    kurtarma_not_sayisi = len(m.inbox)
                    results = verify.run_all(step.checks, m.workspace, verify.VerifyContext(
                        obsolete=lambda: ctx.cancelled() or len(m.inbox) != kurtarma_not_sayisi))
                with self._lock:
                    stop = ctx.interruption() or out.stopped
                    # Effects may already exist. Keep their receipt, and adopt verifier evidence only for the
                    # request under which that verification started.
                    current = stop not in ("iptal", "yeni_not")
                    recovered = stop == "yeni_not" and kurtarma_not_sayisi == len(m.inbox)
                    passed = (current or recovered) and bool(results) and all(ok is True for _c, ok, _d in results)
                    summary = out.summary
                    if stop == "yeni_not":
                        summary = f"Yeni not geldi. Önceki çağrıların etkilerini kontrol et: {out.statuses}. {out.summary}"
                        if ctx.ertelenen > bekleyen0:
                            step.status = "onay_bekliyor"
                        if out.calls or out.statuses:
                            m.denenen_yontemler.append({"ad": step.title, "neden": summary})
                    if current or (recovered and passed):
                        for c, ok, d in results:
                            m.add_evidence(c, ok, d)
                    m.record_attempt(step, {"ok": passed, "summary": summary[:300],
                                            "statuses": out.statuses[-12:], "stopped": stop,
                                            "yontem": str(m.method.get("chosen") or "")[:120],
                                            "sigorta": out.sigorta})
                    if passed:
                        step.status = "doğrulandı"
                        m.cursor += 1
                if stop == "iptal":
                    return self._cancel(ctx)
                if stop == "yeni_not":
                    self._progress(m)
                    break
                if passed:
                    if ctx.fuse is not None:   # a verified step is progress
                        ctx.fuse.progress("adim", f"{step.idx}:{_iz(step.title, step.intent)}")
                    if not ctx.interruption() and any(n in VISIBLE_TOOLS and st == "ok" for n, st in out.statuses):
                        self._notify(m, "visible", f"{step.title} — görünür sonuç hazır")
                    self._progress(m)
                    break
                if ctx.tek_karar and (ctx.gorsel_bekleyen > gorsel0 or ctx.etkinlik_bekleyen):
                    # K17 (Görev 10): adımın görsel kısmı Eray buradayken çalışmadı — deneme sayılmaz; Eray uzaklaşınca
                    # adım yeniden denenir (terminal/dosya/ağ kısmı bu sırada yapıldı).
                    gorsel = self._gorsel_bekle(ctx)
                    if gorsel == "iptal":
                        return self._cancel(ctx)
                    if gorsel == "yeni_not":
                        break
                    failure = ""
                    continue
                if ctx.tek_karar and ctx.ertelenen > bekleyen0:
                    # F12 (Görev 9): adımın çizgi işi Eray dönünce sorulacak — yeniden denemek yeniden ertelemektir.
                    # Adım bekler (yeniden deneme / yeniden plan yok), görev planlanabilen öteki adımlarla sürer.
                    step.status = "onay_bekliyor"
                    m.cursor += 1
                    self._progress(m)
                    break
                durum = "; ".join(f"{getattr(c, 'kind', c)}: {d}" for c, ok, d in results if ok is not True)
                if not results:
                    durum = "adımın doğrulayıcı sonucu yok"
                failure = durum + (f" | işçinin özeti: {out.summary[:200]}" if out.summary else "")
                self._progress(m)
                sonraki = self._basarisiz(ctx, f"adim:{step.idx}", f"'{step.title}'", durum)
                if sonraki == "iptal":
                    return self._cancel(ctx)
                if sonraki == "yeni_not":
                    break
                if sonraki == "tekrar":
                    continue
                if sonraki == "bitti":
                    return "failed"
                step.status = "başarısız"
                if not self._replan(ctx, f"'{step.title}' adımı doğrulanamadı: {failure}"):
                    return "failed"
                break   # the outer loop runs the new plan (verified steps kept, cursor from `apply_plan`)
        return "ok"

    def _butce_durdu(self, ctx: MissionContext, exc: BudgetPaused) -> None:
        """Today's soft LLM budget is spent (Lucy's own work only): the mission pauses as `yarıda_kaldı` with a reason
        she can say truthfully; no timer — the backlog review after the daily reset (`on_budget_reset`, greeting,
        Eray's return) resumes it from its last verified step like a restart-cut mission."""
        m = ctx.mission
        m.failure_reason = f"{PAUSE_PREFIX}: {_BUTCE_SOZ} (${exc.spent:.2f} / ${exc.limit:.2f}, {exc.purpose})"[:400]
        try:
            self._phase(m, "yarıda_kaldı", m.failure_reason)
        except PhaseError:
            _swallowed()
            m.phase = "yarıda_kaldı"

    def _final_verify(self, ctx: MissionContext) -> tuple[bool, str]:
        m = ctx.mission
        self._phase(m, "doğrulanıyor", "son ölçütler")
        results = verify.run_all(m.success_criteria, m.workspace, self._vctx(ctx))
        with self._lock:
            if ctx.interruption():
                ctx.son_sonuclar = []
                return False, ""
            ctx.son_sonuclar = results   # T10: the end critic's evidence hash is taken over these
            for c, ok, d in results:
                m.add_evidence(c, ok, d)
        failed = [f"{getattr(c, 'kind', c)}: {d}" for c, ok, d in results if ok is not True]
        return (bool(results) and not failed), "; ".join(failed)

    def _son_elestiri(self, ctx: MissionContext) -> str:
        """T10 end critic -> "kabul" (finish), "duzelt" (fix round planned, run again) or "bitti" (planning failed,
        `_fail` done). Only missions with side effects; re-run only when the evidence hash changed."""
        m = ctx.mission
        if self.mission_critic is None or m.kind == "alt" or not critique.has_side_effects(m):
            return critique.KABUL   # MM4: a sub-agent's output is reviewed as part of its root job
        kanit = critique.evidence_hash(ctx.son_sonuclar, m.workspace)
        with self._lock:
            if ctx.interruption():
                return critique.KABUL
            not_sayisi = len(m.inbox)
            onceki = critique.last_verdict(m)
            if onceki is not None and onceki.get("not_sayisi", 0) != not_sayisi:
                onceki = None
            if onceki is not None and onceki.get("kanit") == kanit:
                if onceki.get("karar") == critique.DUZELT:
                    self._bilinen(m, onceki.get("eksikler") or [])
                return critique.KABUL
        self._phase(m, "doğrulanıyor", "son eleştiri")
        if ctx.interruption():
            return critique.KABUL
        try:
            ham = self.mission_critic(m)
        except BudgetPaused:   # no end critique without budget: pause instead of accepting unreviewed work
            raise
        except Exception:  # noqa: BLE001 — an injected critic must not undo verified work; fail open to "kabul"
            _swallowed()
            ham = {"atlandi": "eleştirmen hata verdi"}
        with self._lock:
            if ctx.interruption():
                return critique.KABUL
            if isinstance(ham, dict) and ham.get("atlandi"):
                m.elestiri.append({"t": time.time(), "tur": critique.TUR, "atlandi": str(ham["atlandi"])[:200],
                                   "kanit": kanit, "not_sayisi": not_sayisi})
                return critique.KABUL
            v = critique.normalize(ham)
            tekrar = (onceki is not None and onceki.get("karar") == critique.DUZELT and v["karar"] == critique.DUZELT
                      and critique.gaps_fingerprint(onceki.get("eksikler") or [])
                      == critique.gaps_fingerprint(v["eksikler"]))
            m.elestiri.append({"t": time.time(), "tur": critique.TUR, "kanit": kanit, **v,
                               "not_sayisi": not_sayisi, "round": critique.rounds(m) + 1})
            if v["karar"] == critique.KABUL or tekrar:
                self._bilinen(m, v["eksikler"])
                return critique.KABUL
        self._notify(m, "progress", "Son kontrolde eksik buldum, düzeltiyorum: " + "; ".join(v["eksikler"])[:200])
        if not self._plan(ctx, ask=False, critique_gaps=tuple(v["eksikler"])):
            return "bitti"
        return critique.DUZELT

    @staticmethod
    def _bilinen(m: Mission, eksikler: list) -> None:
        for e in eksikler:
            if e and e not in m.bilinen_eksikler:
                m.bilinen_eksikler.append(str(e)[:300])

    def _maliyet_kaydi(self, m: Mission) -> Callable[[str, float], None]:
        """Cost sink for `metrics.cost_scope`: the mission's own `maliyet` ledger (visibility, never a cap)."""
        def sink(model: str, usd: float) -> None:
            with self._lock:
                d = m.maliyet if isinstance(m.maliyet, dict) else {}
                d["toplam_usd"] = round(float(d.get("toplam_usd") or 0.0) + float(usd), 6)
                by = d.setdefault("model", {})
                by[model] = round(float(by.get(model) or 0.0) + float(usd), 6)
                m.maliyet = d
        return sink

    def _kesilenleri_yokla(self, ctx: MissionContext) -> None:
        """Steps cut mid-run (crash / restart) are checked first, here on the mission's own thread inside its outage
        scope (a screen check may ask a model; Eray's live reply never waits on it). Verified = done; otherwise the
        step re-runs as a new attempt through the gate (a code-running check counts as not verified)."""
        m = ctx.mission
        kesik = m.interrupted_steps()
        if not kesik:
            return
        for st in kesik:
            while not ctx.cancelled():
                note_count = len(m.inbox)

                def obsolete() -> bool:
                    return ctx.cancelled() or len(m.inbox) != note_count

                with ctx.model_snapshot(note_count):
                    res = verify.run_all(st.checks, m.workspace,
                                         verify.VerifyContext(cancel_event=ctx.cancel_event, obsolete=obsolete))
                with self._lock:
                    if obsolete():
                        continue
                    m.settle_interrupted(st, bool(res) and all(ok is True for _c, ok, _d in res))
                    self.save(m)
                    break

    def run(self, mid: str) -> Mission:
        # MM4: an admitted background mission keeps its live object (the scheduler indexes that same object, so
        # `list()`/dependents see real phases); a direct run reloads the record from disk as before.
        hold = self.scheduler.holds(mid)
        with self._lock:
            canli = self._live.get(mid)
            m = canli if canli is not None and hold else self.store.load(mid)
            if m is None:
                raise KeyError(mid)
            self._live[mid] = m
            ctx = self._ctx.setdefault(mid, MissionContext(self, m))
            ctx.mission = m
        ctx.tek_karar = tek_karar()
        ctx.ertelenen = ctx.gorsel_bekleyen = 0
        ust_ctx = self._ctx.get(m.parent_id) if m.kind == "alt" and m.parent_id else None
        if ust_ctx is not None and ust_ctx.fuse is not None:   # MM4 §6.7: a child's fuse hangs under its root's
            ctx.fuse = loop_fuse.Fuse.restore(m.fuse, parent=ust_ctx.fuse, scope=f"alt:{m.id}")
        else:
            ctx.fuse = loop_fuse.Fuse.restore(m.fuse, parent=self.fuse_root, scope=f"gorev:{m.id}")
        ctx.yanilgi = set()
        ctx.son_sonuclar = []
        ctx.izinli_araclar = self._arac_kumesi(m)[2]   # MM4: closed tool set for a sub-agent
        ctx.eller = self._eller(ctx) if m.kind != "alt" and self._el_tanimi() is not None else None
        ctx.model_yok = {}
        if m.model_bekleme:   # a wait from before a restart is over: this run asks the model again
            m.model_bekleme = {}
        from core import metrics

        bekleme = model_wait.scope(stop_wait=ctx.wait_model_interrupt, cancelled=ctx.model_interrupted,
                                   on_down=lambda d, sn, n: self._model_yok(ctx, d, sn, n),
                                   on_back=lambda d, sn: self._model_geldi(ctx, d, sn))
        with self._gorev_kutusu(ctx), metrics.cost_scope(self._maliyet_kaydi(m)), work_scope(_sira.is_lucy(m)), \
                bekleme:
            try:
                if ctx.cancelled():
                    self._cancel(ctx)
                    return m
                if not m.workspace:
                    m.workspace = str(workspace.create(m.goal, base=Path(self.ws_base) if self.ws_base else None))
                    self._progress(m)
                if ctx.kutu is not None and m.workspace:
                    ctx.kutu.memo["gorev_klasoru"] = str(m.workspace)
                self._kesilenleri_yokla(ctx)
                if not self._plan(ctx):
                    return m
                while True:
                    if self._execute(ctx) != "ok":
                        break
                    if ctx.cancelled():
                        self._cancel(ctx)
                        break
                    if m.pending_notes():
                        continue
                    if ctx.tek_karar and any(s.status == "onay_bekliyor" for s in m.steps):
                        if self._onay_bekle(ctx):
                            break
                        continue
                    bekleyen0 = ctx.ertelenen
                    ok, why = self._final_verify(ctx)
                    if ctx.cancelled():
                        self._cancel(ctx)
                        break
                    if m.pending_notes():
                        continue
                    if ok and ctx.tek_karar and m.bekleyen_onaylar:
                        if self._onay_bekle(ctx, bitti=True):
                            break
                        continue
                    if ok:
                        son = self._son_elestiri(ctx)
                        if son == critique.DUZELT:
                            continue   # fix round: the new steps run, then the final criteria and the critic again
                        if son == "bitti":
                            break
                        # Serialize the final decision with add_note, never run callbacks under this lock.
                        with self._lock:
                            stopped = ctx.cancelled()
                            if not stopped and m.pending_notes():
                                continue
                            if not stopped:
                                m.summary = f"{m.method.get('chosen', '')}: {len(m.steps)} adım doğrulandı"
                                if m.bilinen_eksikler:
                                    m.summary += f"; bilinen eksikler: {len(m.bilinen_eksikler)}"
                                m.set_phase("tamamlandı", "tüm ölçütler geçti")
                        if stopped:
                            self._cancel(ctx)
                            break
                        self._phase_changed(m)
                        self._notify(m, "done", voice.done_text(m))
                        break
                    if ctx.tek_karar and ctx.ertelenen > bekleyen0:
                        if self._onay_bekle(ctx):
                            break
                        continue
                    karar = self._basarisiz(ctx, "son", "son ölçütler", why)
                    if karar == "yeni_not":
                        continue
                    if karar == "iptal":
                        self._cancel(ctx)
                        break
                    if karar != "plan":
                        break
                    if not self._replan(ctx, f"Adımlar bitti ama son ölçütler geçmedi: {why}"):
                        break
            except BudgetPaused as exc:   # not a failure: stays resumable (`yarıda_kaldı`), the backlog review continues it
                if ctx.cancelled():
                    self._cancel(ctx)
                else:
                    self._butce_durdu(ctx, exc)
            except model_wait.Cancelled:   # stopped while a model call waited for the model: a stop, not a failure
                self._cancel(ctx)
            except Exception as exc:  # noqa: BLE001 — motor çökmesi görevi yarım bırakmamalı: dürüst başarısızlık
                if ctx.cancelled():
                    self._cancel(ctx)
                else:
                    m.failure_reason = f"iç hata: {type(exc).__name__}: {str(exc)[:160]}"
                    self._fail(ctx)
            finally:
                if m.alt_isler:
                    self._alt_kapat(m)   # MM4 cancel cascade (no-op when every child already finished)
                if m.phase != "tamamlandı":
                    for pid in m.processes:
                        kill_tree(pid)
                self.save(m)
                if self.on_finished is not None and m.kind != "alt":   # a sub-agent feels / records nothing
                    self.on_finished(m)
        return m


_ENGINE: dict[str, Any] = {}


def get(**hooks) -> Engine:
    """Süreç başına tek motor (S5'te beyin kancalarıyla kurulur)."""
    if "e" not in _ENGINE:
        _ENGINE["e"] = Engine(**hooks)
    return _ENGINE["e"]


def _ad(d: dict) -> str:
    return str(((d or {}).get("function") or {}).get("name") or "")
