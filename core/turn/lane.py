"""Spekülatif sohbet akışının şerit kapısı (ADR-043 A3b; plan §6D).

Sesli turda anlama (~1,6 sn) beyinle PARALEL çalışır. Anlam hazır değilken beyin turu sohbet şeridinde akmaya başlar
(sohbet turunda ek gecikme yok). Bu kapı akışın cümle sarmalayıcısıdır:
- Anlam gelir ve araç / iş yönetimi gerektirirse akış hiçbir cümle söylenmeden kesilir (`escalate`); beyin aynı turu
  araç şeridinde sürdürür (mevcut "araçsız eylem iddiası → araç şeridi" geçişiyle aynı yol).
- Anlam sohbet derse ilk cümle anlamı bekledikten sonra geçer; şerit dinleyiciye bir kez bildirilir (`on_final`).
  Dinleyici turu iptal ederse (söz Lucy'ye değil, yalnız geri bildirim…) hiçbir şey söylenmez (`cancelled`).
- Anlam süresinde gelmezse sohbet sürer; içteki kapı (ör. `ClaimGate`) güvenlik tabanı olarak çalışmaya devam eder.
Kapı karar vermez; kararı `plan_fn` (yetenek kataloğu) verir. Durum yazmaz.
"""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from typing import Callable, Iterator


class LaneGate:
    def __init__(self, inner: Callable[[str], None], anlam_box: dict, *, deadline: float,
                 plan_fn: Callable, on_final: Callable[[str], bool] | None = None):
        self._inner = inner
        self._box = anlam_box
        self._deadline = deadline
        self._plan_fn = plan_fn
        self._on_final = on_final
        self.decided = False
        self.plan = None
        self.lane = "chat"
        self.escalate = False
        self.cancelled = False
        self.passed = 0

    def _resolve(self, wait: bool) -> None:
        if self.decided:
            return
        ev = self._box["ev"]
        if not ev.is_set():
            if not wait:
                return
            ev.wait(max(0.0, self._deadline - time.monotonic()))
        anlam = self._box.get("anlam") if ev.is_set() else None
        self.plan = self._plan_fn(anlam) if anlam is not None else None
        self.lane = self.plan.lane if self.plan is not None else "chat"
        self.decided = True
        if self.lane != "chat":
            self.escalate = True     # araç şeridini beyin bildirir (geçişten sonra)
            return
        if self._on_final is not None and self._on_final("chat") is False:
            self.cancelled = True

    @property
    def tripped(self) -> bool:
        """Akış kesilmeli mi? (`_stream_completion` her parçada bakar.) Anlam geldiyse hemen karar verilir."""
        if not self.decided and self._box["ev"].is_set():
            self._resolve(wait=False)
        return self.escalate or self.cancelled or bool(getattr(self._inner, "tripped", False))

    def __call__(self, sentence: str) -> None:
        if self.tripped:
            return
        self._resolve(wait=True)
        if self.escalate or self.cancelled:
            return
        self._inner(sentence)
        if not getattr(self._inner, "tripped", False):
            self.passed += 1


SPEAK_WAIT_SEC = 3.0   # sesli tur: ilk cümle anlamı en fazla bu kadar bekler (ses döngüsünün kapısıyla aynı)
TEXT_WAIT_SEC = 4.0    # akışsız yol (yazılı/telefon): şerit kararı için anlam en fazla bu kadar beklenir


def turn_plan(anlam, peek: bool = False):
    """Anlamdan tur planı: yetenek kataloğu + açık işin devamı (Lucy'nin netleştirme sorusu cevaplandıysa; işin
    defter kimliği planda taşınır). `peek`: yan etkisiz bakış (soru kapanmaz; yazılı modun şerit seçimi)."""
    from core.mind import commitments
    from core.understanding.capabilities import followup_plan, plan_for

    base = plan_for(anlam)
    follow = commitments.followup_for(anlam, peek=peek) if base is not None else None
    if follow is None:
        return base
    return followup_plan(str(follow.get("goal") or ""), str(follow.get("ek") or ""), base,
                         job_id=str(follow.get("id") or ""))


def wrap_speculative(gate, plan, anlam_box, on_lane):
    """Plan spekülatifse (anlam henüz yok) akış kapısını `LaneGate` ile sarar; değilse kapı aynen döner."""
    if anlam_box is None or not getattr(plan, "speculative", False):
        return gate
    t0 = time.monotonic() - float(getattr(plan, "secs", 0.0) or 0.0)
    return LaneGate(gate, anlam_box, deadline=t0 + SPEAK_WAIT_SEC, plan_fn=turn_plan, on_final=on_lane)


def escalated_plan(plan, gate):
    """Sohbet akışı araç şeridine geçti (anlam araç dedi ya da araçsız eylem iddiası): tur planı da güncellenir.
    Görev defteri işi bu plandan açar (`start_agent_audit` → `commitments.begin`; devam edilen işin kimliği
    `capability.job_id`); eskiden spekülatif sohbet planı kalıyordu ve tırmanan sesli araç turları deftere yazılmıyordu."""
    import dataclasses

    cap = gate.plan if getattr(gate, "escalate", False) and getattr(gate, "plan", None) is not None else None
    notes = tuple(plan.notes)
    if cap is not None and cap.continuing:
        notes += (f"açık işin devamı: {cap.query[:60]}",)
    return dataclasses.replace(plan, lane=cap.lane if cap is not None else "tool", speculative=False,
                               capability=cap if cap is not None else plan.capability, notes=notes)


@contextmanager
def commit_on_error(gate, commit_user: Callable[[], None]) -> Iterator[None]:
    """Sohbet akışını sarar. Sağlayıcı hata verirse (düşme, zaman aşımı, kaçak döngü sigortası) ve kapı sözü iptal
    etmediyse söz Lucy'yeydi: spekülatif turda da geçmişe/öğrenmeye yazılır (hata avı Y2-3; eskiden kayboluyordu,
    "duydun mu?" dediğinde Lucy'nin kaydı yoktu). Hata çağırana aynen iletilir."""
    try:
        yield
    except BaseException:
        if _addressed_to_lucy(gate):
            commit_user()
        raise


def _addressed_to_lucy(gate) -> bool:
    """Hata yolunda söz Lucy'ye miydi? Tur 3 #4: sağlayıcı ilk cümleden önce düşerse spekülatif kapı henüz karar
    vermemiştir; anlam beklenir (kapının kendi süresiyle sınırlı). Karar YALNIZ `kime` + iptalden: anlam sözü başkasına
    sayıyorsa ya da dinleyici turu iptal ettiyse yazılmaz ("başkasına söylenen yazılmaz"); anlam süresinde gelmezse
    sohbet yolundaki gibi söz Lucy'ye sayılır. Tur 4 #1: tur planı (`plan_fn` → `commitments.followup_for`) burada
    ÇALIŞMAZ — başarısız tur Eray'ın netleştirme cevabını tüketmesin (soru açık kalır, tekrar edince iş sürer) ve plan
    hatası Lucy'ye söylenen sözü düşürmesin. Dinleyiciye (`on_final`, döngünün tur kararı; plan değil) bir kez sorulur."""
    if isinstance(gate, LaneGate):
        ev = gate._box["ev"]
        if not gate.decided and not ev.is_set():
            ev.wait(max(0.0, gate._deadline - time.monotonic()))
        if not gate.decided and not gate.cancelled and gate._on_final is not None:
            try:
                if gate._on_final("chat") is False:
                    gate.cancelled = True
            except Exception:  # noqa: BLE001 — dinleyici yanıt veremedi: karar `kime`den
                from core.jarvis_log import swallowed

                swallowed()
        anlam = gate._box.get("anlam") if ev.is_set() else None
        if anlam is not None and getattr(anlam, "kime", "lucy") != "lucy":
            return False
    return not getattr(gate, "cancelled", False)


def tags_only(answer) -> bool:
    """Cevap yalnız etiketlerden mi oluşuyor ("[ifade: sakin]", "[SESSIZ]")? Lucy susmayı seçti: boş söz (D-3).
    Biçim işi (etiket temizliği), anlam yorumu değil."""
    from core.mind.repeat_guard import strip_tags

    text = str(answer or "")
    return bool(text.strip()) and not strip_tags(text)


def tool_policy(message: str, capability, anlam_box) -> tuple[dict | None, bool]:
    """Turun araç İPUCU planı ve kaynağı: (plan, kelimeden_mi). Step 5 T8: plan asla araç listesini süzmez (her
    şerit aynı tam listeyi gönderir, §19A); yalnız geç ipucu mesajına (`tool_policy.hint_block`) ve anlamdan gelen ön
    çalıştırmaya (`prefetch`) kaynak olur. Anlamdan (A3b) → (plan, False); anlam alınamadıysa (None, False) (beyin
    kendisi anlar, kelime kuralı yok); anlam kutusu olmayan eski çağıranlar (Lucy'nin kendi metinleri) → kelime ipucu,
    (advice, True): kelime yolu hiçbir aracı çalıştırmaz (ön çalıştırma yok).

    Adım 4 köken: araç döngüsü bu noktadan, ilk araçtan önce başlar ve plan artık kesindir (sesli turda anlam beyinle
    paralel netleşir, tur başında yoktu). Kullanıcı turunun SAHİBİ iş parçacığında turun Eray yetkisine anlaşılan istek
    ve aileler eklenir (`provenance.understood`; Lucy'nin / kökensiz tura yetki eklenmez)."""
    if capability is not None:
        st = getattr(_TURN, "state", None)
        if st is not None and st["owner"] == threading.get_ident():
            from core.turn import provenance

            provenance.understood(str(getattr(capability, "query", "") or ""),
                                  tuple(getattr(capability, "families", ()) or ()))
        return capability.as_policy(), False
    if anlam_box is not None:
        return None, False
    from core import tool_policy as _tpol

    return _tpol.advice(message), True


# Bir kullanıcı turunun (beyin `ask`) görev defteri işi: tur başında açılır, `ask` dönünce bir kez kapanır. Beynin iç
# düzeltme turları (`_ask_impl` özyinelemesi) aynı işin parçasıdır: yeni iş açmaz, araç sonuçları bu işe sayılır.
# Tur 8 N1: tur durumu (`_TURN.state`) YALNIZ `ask` sarmalayıcısında kurulur (`begin_turn`). `ask`'sız iş parçacıkları
# (arka plan görevi, zamanlayıcı ve onların düzeltme turları) iş açmaz, süren kullanıcı işini düşürmez. Paralel araç
# havuzu turun durumunu taşır (`pooled`) ama sahibi değildir. `_OWNERS`: iş parçacığı → turun defter işi (tur kimliği).
_TURN = threading.local()
_OWNERS: dict[int, str] = {}


def begin_turn() -> bool:
    """Kullanıcı turu (beyin `ask`) başladı: bu iş parçacığı turun sahibi olur. Aynı iş parçacığında iç içe `ask`
    (aynı tur) sahip değildir → False; `end_turn`'e `owner` olarak verilir."""
    if getattr(_TURN, "state", None) is not None:
        return False
    _TURN.state = {"owner": threading.get_ident(), "job_tid": "", "tids": []}
    return True


def in_user_turn() -> bool:
    """Bu iş parçacığı bir kullanıcı turunun (beyin `ask`, ya da onun paralel araç havuzu) içinde mi? Arka plan
    görevi / zamanlayıcı iş parçacıklarında False: oradaki araç çağrısı Eray'ın isteği sayılmaz."""
    return getattr(_TURN, "state", None) is not None


def turn_task(thread) -> str:
    """O iş parçacığındaki kullanıcı turunun defter işinin tur kimliği ya da "". Araya giren söz süren işi kesilen
    turun KENDİ işinden bulur (`commitments.running_id(task_id)`), "en yeni çalışıyor" işinden değil."""
    ident = getattr(thread, "ident", None)
    return _OWNERS.get(ident, "") if ident is not None else ""


def cancel_set(args, kwargs) -> bool:
    """Tur iptal edildi mi: DURUM olarak (`cancel_event`, `_ask_impl`'in 4. konumsal argümanı), cevap metniyle değil.
    Tur 8 N2: denetim notu eklenince cevap `CANCEL_LINE`e eşit olmuyordu, durdurulan iş "yapıldı" yazılıyordu."""
    ev = kwargs.get("cancel_event", args[3] if len(args) > 3 else None)
    return bool(ev is not None and ev.is_set())


def pooled(fn, jarvis):
    """Paralel araç havuzu: havuz iş parçacığı turun denetim kimliğini ve kullanıcı turunu taşır (tur 8 N3: kimlik
    thread-local olduğundan havuzda boştu; araç sonuçları işe sayılmıyor, tur başında açılan iş siliniyordu). Havuz
    turun sahibi değildir: iş açmaz, turu kapatmaz. Tur 12 R12-2: dış içerik korumasının kutusu da taşınır (havuzda
    okunan web/dosya içeriği turun sonraki riskli yazmalarına onay sordurur). Adım 4: taşınan kutu köken kutusudur
    (`provenance`: turun yetkisi + havuzda okunan içeriğin izi tura yazılır)."""
    from core.turn import provenance

    tid, state, guard = getattr(jarvis, "_agent_task_id", ""), getattr(_TURN, "state", None), provenance.carry()

    def run(arg):
        jarvis._agent_task_id, _TURN.state = tid, state
        provenance.adopt(guard)
        try:
            return fn(arg)
        finally:
            jarvis._agent_task_id, _TURN.state = "", None
            provenance.adopt(None)

    return run


def start_agent_audit(message: str, voice_mode: bool, plan=None) -> str:
    """Araç şeridinde ajan denetimi (observer + tur kimliği). Tur kimliği ya da "" döner.

    Tur 7: araç şeridi turu BAŞINDA görev defterine iş açılır (`commitments.begin`; devam turunda planın taşıdığı
    asıl işin kimliğiyle — yeni iş açılmaz). Sonuç tur bitince bu işin tur kimliğiyle yazılır (`end_turn`). Tur 8:
    iş YALNIZ kullanıcı turunun sahibi iş parçacığında ve turun ilk denetiminde açılır (iç düzeltme turu, havuz,
    arka plan görevi açmaz)."""
    try:
        from core import agent_events
        from core.agents import observer

        observer.attach()
        task_id = agent_events.new_task_id("turn")
        agent_events.emit("task_started", task_id=task_id, goal=str(message)[:200], voice=bool(voice_mode))
    except Exception:  # noqa: BLE001 — denetim kurulamazsa tur yine yürür
        from core.jarvis_log import swallowed

        swallowed()
        return ""
    st = getattr(_TURN, "state", None)
    if st is None:   # kullanıcı turu değil (arka plan / zamanlayıcı): defter işi yok
        return task_id
    first = not st["tids"]
    st["tids"].append(task_id)
    if first and getattr(plan, "lane", "") == "tool" and st["owner"] == threading.get_ident():
        from core.mind import commitments

        cap = getattr(plan, "capability", None)
        if commitments.begin(str(message), task_id=task_id, job_id=str(getattr(cap, "job_id", "") or "")):
            st["job_tid"] = task_id
            _OWNERS[st["owner"]] = task_id
    return task_id


def _verdict_statuses(agent_events, tids: list) -> list[str]:
    """Denetimin son kararı reddettiyse ya da değişiklik geri alındıysa sonuç doğrulanmamıştır (tur 8 N2)."""
    ids = set(tids)
    verdicts = [e for e in agent_events.recent(200, kind="critic_verdict") if e.get("task_id") in ids]
    out = []
    if verdicts and not verdicts[-1].get("accepted", True) and not verdicts[-1].get("skipped"):
        out.append("unverified")
    if any(e.get("task_id") in ids for e in agent_events.recent(200, kind="recovery_rollback")):
        out.append("unverified")
    return out


def end_turn(answer, ok: bool, cancelled: bool = False, owner: bool = True) -> None:
    """Kullanıcı turu bitti (beyin `ask` her çıkış yolu; `owner`: `begin_turn` sonucu, iç `ask` kapatmaz): tur başında
    açılan iş sonucuyla kapanır — tur kimliğiyle, YALNIZ o iş. Sonuç: cevap + turdaki (iç düzeltme turları dahil) araç
    sonuçları + denetim kararı; hata → başarısız; iptal → durduruldu. "çalışıyor"da iş kalmaz."""
    if not owner:
        return
    st = getattr(_TURN, "state", None)
    _TURN.state = None
    if st is None:
        return
    _OWNERS.pop(st["owner"], None)
    tid, tids = st["job_tid"], list(st["tids"])
    if not tid:
        return
    try:
        from core import agent_events
        from core.mind import commitments

        statuses = [str(e.get("status") or ("ok" if e.get("ok") else "error"))
                    for t in tids for e in agent_events.recent(50, task_id=t, kind="tool_finished")]
        statuses += _verdict_statuses(agent_events, tids)
        commitments.on_turn_done("", str(answer or ""), statuses + ([] if ok else ["error"]), task_id=tid,
                                 cancelled=cancelled)
    except Exception:  # noqa: BLE001 — defter yazılamazsa (ya da hata yolunda) asıl sonuç/hata örtülmesin
        from core.jarvis_log import swallowed

        swallowed()
