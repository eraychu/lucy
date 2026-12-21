"""Anlaşılmış davranış değişikliklerinin uygulanması + araya giren sözün süren işi (tur 7, kök neden).

Ses ve yazılı yol AYNI kapıdan geçer (`mind/turn_control._start_understanding` → `apply_changes`). İşler görev
defterinin (`core/mind/commitments.py`) tek otoritesindedir; süren iş de defterdedir (her araç turu başında kimlik
alır). Bu yüzden vazgeçme hedefi yalnız KİMLİKLE seçilir (`commitments.vazgec_targets`): kimliksiz vazgec görev
sürerken süren işi kapatır (eski işi değil), belirsiz vazgec hiçbir işi kapatmaz ve tek "hangi iş?" sorusunu açar,
cevap o soruyu kapatır. Eski nokta düzeltmeleri (`interrupting` atlaması, "süren iş defterde değil" ipucu,
`decide_turn`un her vazgec+netleştirmeyi soruya çevirmesi) bu modelde gereksizdir ve kaldırıldı.
"""
from __future__ import annotations

import dataclasses
import time
from collections import deque

APPLIED: dict = {"text": "", "at": 0.0, "done": [], "keys": [], "controls": {}}
# Job-control results (hooks.kontrol: beklet/devam_et/oncele) of recently understood utterances, by Anlam identity, so
# the tool-lane plan tells Lucy what really happened (capabilities._control_hints). Engineering bound (memory).
_CONTROLS: deque = deque(maxlen=8)
REPEAT_WINDOW_SEC = 20.0   # aynı söz bu süre içinde yeniden anlaşılırsa (araya giren söz yeni tura döndü) tekrar uygulanmaz


def change_key(ch) -> tuple:
    """Değişikliğin kimliği: tür + (rica ise) davranış ve yön + (vazgec ise) işin kimliği — katalog/kimlik alanları.
    Serbest metin (`ayrinti`) anahtara girmez: aynı söz ikinci kez anlaşılınca model onu başka kelimelerle yazabilir."""
    return ch.tur, ch.davranis, ch.yon, str(getattr(ch, "is_id", "") or "")


def apply_changes(anlam, text: str, running: str | None = None) -> list[str]:
    """Anlaşılmış davranış değişikliklerini kesin uygular (`soul/self_control.apply_change`). Dönüş: bu sözde
    uygulanmış olanların hepsi (vazgec'te kapanan işin adıyla).

    `running`: None → Lucy boşta; "" → söz araya girdi ama süren iş yok; "isN" → süren işin kimliği (defterde).
    - Aynı söz kısa sürede ikinci kez anlaşılırsa yalnız zaten uygulanmış değişiklikler yeniden uygulanmaz (ilk
      duyuşta uygulanmamış olan şimdi uygulanır; tek sözdeki iki rica ikisi de uygulanır). Bu söz için bir iş zaten
      kapandıysa hiçbir vazgec yeniden uygulanmaz (kapanan iş listeden düşünce ikinci anlama başka işi yazabilir).
    - vazgec: hangi işler kapanır `commitments.vazgec_targets` (yalnız kimlik); farklı kimlikler her biri bir kez.
      Belirsizse hiçbir iş kapanmaz, tek "hangi iş?" sorusu açılır (`commitments.ask`). Hiçbir iş kapanmadıysa vazgec
      uygulandı sayılmaz (Lucy'ye "sistem doğruladı" denmez).
    - Sözün cevapladığı "hangi iş?" sorusu kapanır (`commitments.settle_answers`; yazılı kısa yolda da).
    """
    from core.mind import commitments
    from soul import self_control

    now = time.monotonic()
    recent = bool(text) and APPLIED["text"] == text and now - APPLIED["at"] < REPEAT_WINDOW_SEC
    seen = {tuple(k) for k in APPLIED["keys"]} if recent else set()
    done = list(APPLIED["done"]) if recent else []
    controls: dict = dict(APPLIED.get("controls") or {}) if recent else {}
    fresh: list[str] = []
    keys: list[tuple] = []
    changes = anlam.changes()
    closed_before = any(k[0] == "vazgec" for k in seen)
    ids, kip = commitments.vazgec_targets(changes, running=running, clarifying=bool(getattr(anlam, "netlestir", "")))
    if closed_before:
        ids, kip = [], ""
    pending_ids = list(ids)   # bu sözde henüz uygulanmamış hedefler (kimliksiz vazgec süren işe çözülür)
    closed = False
    for ch in changes:
        if ch.tur == "vazgec":
            if ch.is_id and ch.is_id in pending_ids:
                target = ch
            elif not ch.is_id and kip == "son":
                kip, target = "", ch   # boşta kimliksiz: en son açık iş (bir kez)
            elif not ch.is_id and running and running in pending_ids:
                target = dataclasses.replace(ch, is_id=running, is_id_gecersiz=False)
            else:
                continue
            pending_ids = [i for i in pending_ids if i != target.is_id]
        else:
            target = ch
        key = change_key(target)
        if key in seen:
            continue
        r = self_control.apply_change(target, text)
        if isinstance(r, dict) and "ok" in r and "sonuc" in r:
            controls[key] = dict(r)   # the real job-control outcome, done or not (Lucy must say which)
        if ch.tur == "vazgec":
            if not (isinstance(r, dict) and r.get("closed")):
                continue   # hiçbir iş kapanmadı (kapanmış işin kimliği / açık iş yok) — uygulandı denmez
            closed = True
        if isinstance(r, dict) and r.get("ok") is False:
            continue   # v11 job control (hooks.kontrol) not done — never reported as applied
        if r:
            label = (r.get("closed") if isinstance(r, dict) and ch.tur == "vazgec" else "") or ch.ayrinti
            fresh.append(ch.tur + (f" ({label})" if label else ""))
            keys.append(key)
    commitments.settle_answers(anlam, closed)
    if kip == "sor":
        commitments.ask(text, f"Eray'ın «{text[:80]}» sözü — hangi iş: {anlam.netlestir[:120]}", istek=False,
                        vazgec=True)
    if fresh or controls:
        APPLIED.update(text=text, at=now, done=done + fresh, keys=sorted(seen | set(keys)), controls=controls)
    if controls:
        _CONTROLS.append((anlam, controls))
    return done + fresh


def control_result(anlam, ch) -> dict | None:
    """The job-control outcome `apply_changes` got for change `ch` of this very Anlam ({kind, is_id, ok, sonuc}), or
    None when it was not applied for it (identity match, not text)."""
    key = change_key(ch)
    for a, controls in reversed(_CONTROLS):
        if a is anlam:
            return controls.get(key)
    return None


JOB_CONTROLS = ("beklet", "devam_et", "oncele")


def unmet_controls(anlam) -> list:
    """Job controls Eray asked for (beklet/devam_et/oncele aimed at a listed job, or at an id that could not be
    verified) that the task engine did NOT do (not applied, or `ok` is not True): [(change, result | None)]. Nothing
    here decides anything; it reads what `apply_changes` really got."""
    out: list = []
    if anlam is None:
        return out
    for d in anlam.changes():
        if d.tur not in JOB_CONTROLS or not (d.is_id or getattr(d, "is_id_gecersiz", False) or d.tur == "oncele"):
            continue
        r = control_result(anlam, d)
        if not (r is not None and r.get("ok") is True):
            out.append((d, r))
    return out


def resume_item(anlam) -> dict | None:
    """The open job Eray told Lucy to carry on with (devam_et / oncele) when no mission took it up: the ledger item an
    ordinary tool turn must pick up again (`commitments.resumable`), else None. An engine that really resumed it (ok)
    never gets here."""
    from core.mind import commitments

    for d, _r in unmet_controls(anlam):
        if d.tur in ("devam_et", "oncele") and d.is_id:
            item = commitments.resumable(d.is_id)
            if item is not None:
                return item
    return None


def doing_now(user_text: str, status: str, running: str, paused: bool = False) -> dict:
    """Araya giren sözün anlama bağlamı için Lucy'nin ŞU AN yaptığı (`lucy_su_an`). Süren iş defterdedir: anlama onu
    acik_isler'de kimliğiyle ("şu an çalışıyor") görür. Süren iş yoksa (spekülatif tur: Lucy söze cevap hazırlıyor, iş
    henüz deftere girmedi) söz yine alıntılanır; yeni sözün ona eklenip eklenmeyeceğini karar katmanı verir (CT1 B5).
    Duraklatıldıysa bunu açıkça söyler: açık bir devam_et gelene kadar bekliyordur."""
    soz = " ".join(str(user_text or "").split())[:120]
    duraklatildi = "; Lucy duraklatıldı, açık bir devam_et gelene kadar bekliyor" if paused else ""
    if running:
        if paused:
            return {"lucy_su_an": f"Eray'ın «{soz}» isteği acik_isler'de {running}{duraklatildi}"}
        durum = " ".join(str(status or "").split())[:80]
        return {"lucy_su_an": f"Eray'ın «{soz}» isteği için şu an bir iş yapıyor (durum: {durum}); bu iş acik_isler'de "
                              f"{running} (şu an çalışıyor)"}
    return {"lucy_su_an": f"Eray'ın «{soz}» sözüne şu an cevap hazırlıyor (süren bir iş yok){duraklatildi}"}
