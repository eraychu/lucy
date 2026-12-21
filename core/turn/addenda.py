"""Ek kutusu — koşan kullanıcı turuna araya giren ek söz (CT1 B5, 2026-11-20; ADR-049: yeni hedef ≠ eskiyi iptal).

Canlı test 1 (20:07): "ekran kartı fiyatlarını araştırır mısın?" + ARA "Not al sonra bunu." → araştırma öldü. Doğrusu:
ek söz koşan işe EKLENİR. Döngü (ses ve yazılı yol, `mind/turn_control._add_to_turn`; tek yazar) sözü kesilen
kullanıcı turunun kimliğiyle (`lane.turn_task(worker)`) kutuya koyar; beyin her ajan turunun başında kendi turunun
kutusunu boşaltır (`drain_messages`: aynı `lane.turn_task`, beynin iş parçacığından) ve sözü modele verir. Beyin son
cevabını verdikten sonra gelen ek kaybolmaz: döngü turu kapatırken tüketilmeyeni alır (`leftover`), sonraki tur yapar.
Defterdeki karşılığı `commitments.extend`. Yalnız RAM; karar vermez (ek mi, vazgeç mi: Anlama → `decide_interruption`).
"""
from __future__ import annotations

import sqlite3
import threading
import time
from typing import Callable

# ara: iş sürerken araya giren söz; onay: onay cevabındaki ek hedef (Task 5); durum: iş sürerken söylenen, anlamanın yeni bir
# istek olarak OKUMADIĞI söz (security fix round 1, 2026-12-08: bir durum sorusu / yorum işin isteğini genişletmez)
KAYNAKLAR = ("ara", "onay", "durum", "belirsiz")
_PREFIX = {"ara": "(Eray sen çalışırken ekledi)",
           # T10-2 (2026-12-12): words heard while she worked whose ADDRESSEE the understanding left unclear (a TV, a guest, a
           # call, or Eray): the label must not claim "Eray added this". A fact about the words; what to do is hers. They are
           # not part of his request and widen no authority (like "durum"), but unlike "durum" they may be a request for her.
           "belirsiz": "(Sen çalışırken şu söz duyuldu; anlama katmanı kime söylendiğini belirleyemedi: Eray'ın sana söylediği "
                       "bir istek olabilir, başkasına söylenmiş ya da arkadan gelen bir ses de olabilir. Eray'ın isteğine ve "
                       "yetkine eklenmedi)",
           # A fact about the words, not an instruction: they were said to her while she worked, the understanding layer did
           # not read them as a new request, so they are NOT part of his request (no `provenance.extend`, scope unchanged).
           "durum": "(Eray sen çalışırken şunu söyledi; anlama katmanı bunu yeni bir iş isteği olarak okumadı, yani "
                    "isteğine ve yetkine eklenmedi)",
           # CT1 final: onay cevabının tamamı ek olur; model onu onaylanan işin tekrarı sanıp işi ikiletmesin.
           # Ret + ek ("Hayır, yazma. Opera'yı kapat."): onay kararı beyne ayrıca gider; ek, reddedilen işi yaptırmaz.
           "onay": "(Eray onay cevabında ekledi — onay sorduğun işin kendisi değil; onun kararı sana ayrıca iletildi, "
                   "reddettiyse o işi yeniden deneme. Burada ondan FARKLI yeni bir istek varsa yalnız onu yap)"}

_LOCK = threading.Lock()
_BOXES: dict[str, list[dict]] = {}


def _door_of(said: str) -> str:
    from core.turn import provenance

    return provenance._kanal_of(said)


def push(turn_task: str, text: str, kaynak: str = "ara", aileler=None, karsilik: str = "", belirsiz: bool = False, *, steering: bool = False) -> None:
    """Kesilen kullanıcı turunun (`lane.turn_task(worker)`) kutusuna ek söz. Kimliksiz tur ya da boş söz girmez.
    `aileler` (Adım 4 Görev 8, isteğe bağlı): sözün anlaşılan yetenek aileleri — verilirse turun kapsamına eklenir;
    verilmezse kapsam bilinmez olur (`provenance.extend`).
    `karsilik` (2026-12-08): the live line she already said aloud to this interjection. It is HER sentence: the job's
    model sees it next to his words, but it is neither saved to the history as his message nor counted as his words
    by the derivation check.
    `belirsiz` (W2-4b SHOULD-1): a "durum" note whose words the understanding did not read as clearly said to her: the job sees
    the truthful "addressee unclear" label (never "Eray said"), the words are traced as outside content and are no history row."""
    if kaynak not in KAYNAKLAR:
        raise ValueError(f"bilinmeyen ek kaynağı: {kaynak}")
    key, said = str(turn_task or ""), " ".join(str(text or "").split())
    if not key or not said:
        return
    e = {"text": said, "kaynak": kaynak, "t": time.time()}
    if steering and kaynak == "ara" and not belirsiz:
        e["steering"] = True
    if aileler:
        e["aileler"] = tuple(str(a) for a in aileler)
    said_aloud = " ".join(str(karsilik or "").split())
    if said_aloud:
        e["karsilik"] = said_aloud
    if belirsiz:
        e["belirsiz"] = True
    if kaynak != "durum":   # the door it came in by: the turn that reads it keeps the stricter door (`provenance.extend`)
        door = _door_of(said)
        if door != "ses":
            e["kanal"] = door
    with _LOCK:
        _BOXES.setdefault(key, []).append(e)


def drain(turn_task: str) -> list[dict]:
    """Turun kutusundaki ekler (geliş sırasıyla) — okunanlar kutudan çıkar."""
    with _LOCK:
        return _BOXES.pop(str(turn_task or ""), [])


def pending_steering(turn_task: str) -> tuple[str, ...]:
    """Preview only explicit corrections. The brain still owns history, provenance and draining."""
    with _LOCK:
        return tuple(e["text"] for e in _BOXES.get(turn_task, ())
                     if e.get("steering") and not is_unclear(e))


def leftover(turn_task: str) -> list[dict]:
    """Tur bitti: beynin tüketmediği ekler (kutu temizlenir). Döngü bunları sonraki tur yapar. "durum" notları burada
    GELMEZ (review 2026-12-08 SHOULD 1): bir `ekle` sözü aynı turun anahtarını `ek_keys`e yazdıysa, notlar da bu anahtardan
    yeni tur olarak geri dönerdi — ikinci cevap. Onları `settle_notes` kapatır."""
    key = str(turn_task or "")
    with _LOCK:
        mine = [e for e in _BOXES.get(key, []) if e.get("kaynak") != "durum"]
        rest = [e for e in _BOXES.get(key, []) if e.get("kaynak") == "durum"]
        if rest:
            _BOXES[key] = rest
        else:
            _BOXES.pop(key, None)
    return mine


def settle_notes(turn_task: str) -> list[dict]:
    """The turn is over and the loop that pushed "durum" notes closes it: every "durum" note of the turn leaves the box (they
    are notes to the RUNNING turn, never registered in the loop's `ek_keys`; left behind they would stay for good, review
    2026-12-08 #13). Returned: the notes the job NEVER READ (the brain's `drain_messages` removes what it reads) — the
    loop decides what becomes of them: one the live voice answered aloud (`karsilik`) is simply dropped, one nobody
    answered becomes the next turn. Entries of the other kaynak stay for `leftover`."""
    key = str(turn_task or "")
    with _LOCK:
        mine = [e for e in _BOXES.get(key, []) if e.get("kaynak") == "durum"]
        rest = [e for e in _BOXES.get(key, []) if e.get("kaynak") != "durum"]
        if rest:
            _BOXES[key] = rest
        else:
            _BOXES.pop(key, None)
    return mine


def is_unclear(e: dict) -> bool:
    """Words whose addressee the understanding left unclear: a "belirsiz" addendum or a "durum" note flagged so (`push`)."""
    return e.get("kaynak") == "belirsiz" or bool(e.get("belirsiz"))


def _prefix(e: dict) -> str:
    """The label of an entry; words of unclear addressee always carry the truthful one, whatever their kaynak."""
    if is_unclear(e):
        return _PREFIX["belirsiz"]
    return _PREFIX.get(str(e.get("kaynak") or ""), _PREFIX["ara"])


def _said_aloud_fact(e: dict) -> str:
    """The live line she already said to this interjection, as a FACT beside his words and set apart from them: a header
    that says whose sentence it is. The message role is "user" (a trailing assistant row would be read as a prefill), so
    without the header her own sentence looked like part of what he said (security review 2026-12-08 #11)."""
    line = str(e.get("karsilik") or "").strip()
    if not line:
        return ""
    return ("\n[SENİN KENDİ SÖZÜN — Eray'ın değil] Eray'ın bu sözüne sesli olarak sen şunu dedin ve o duydu: "
            f"«{line}».")


def extend_plan(messages: list, updates: list, revisions: list[str]) -> None:
    """Keep the reminder out of user history, provenance and the progress signature."""
    messages.extend(updates)
    if revisions:
        messages.append({"role": "system", "content": (
            "Yalnız açıkça düzeltilen kısmı değiştir. İlk istekten geçerli hedef, yasak ve "
            "korunacakları sürdür. Eski sonucu yeni hedefe sayma. Önce mevcut etkiyi kontrol et. "
            "Ekran işini devrediyorsan geçerli kullanıcı düzeltmelerini, önceki isabetsiz hamleyi ve "
            "korunacak sekmeyi alt göreve açıkça aktar. Belirsizlik sonucu değiştiriyorsa tek kısa soru sor."
        )})


def review_goal(original: str, revisions: list[str]) -> str:
    """Keep the newest direction first even in the critic's truncated preview."""
    if not revisions:
        return original
    return ("Güncel talimat (çelişirse öncelikli): " + revisions[-1]
            + "".join("\nÖnceki ek: " + line for line in reversed(revisions[:-1]))
            + "\nİlk istek: " + original)


def drain_messages(save: Callable[[str, str], object] | None = None, *,
                   revisions: list[str] | None = None) -> list[dict]:
    """Beyin: bu iş parçacığının kullanıcı turunun ekleri model mesajı olarak (ajan turu başında; tur yoksa boş).
    `save`: beynin geçmiş kaydı (`save_message`) — beynin OKUDUĞU ek Eray'ın sözü olarak konuşma geçmişine bir kez
    yazılır (sonraki turda "notu aldın mı?" bağlamı kaybolmaz). Okunmayan ek burada yazılmaz: sonraki tur olur ve o
    tur kendini yazar; birleşik tur tam metni yazar (çift kayıt yok).
    Adım 4 Görev 8: okunan ek Eray'ın isteğidir — turun yetkisine eklenir (`provenance.extend`; beynin, yani turun iş
    parçacığında): türeme denetimi ek sözü de Eray'ın sözü sayar, anlaşılan aileler kapsama girer. İSTİSNA kaynak
    "durum": anlamanın istek olarak okumadığı söz (TV / yan konuşma olabilir) isteğe EKLENMEZ; geçmişe yine bir kez yazılır.
    "belirsiz" (T10-2): kime söylendiği belirsiz söz — isteğe / yetkiye EKLENMEZ ve Eray'ın geçmiş satırı da OLMAZ."""
    from core.turn import lane, provenance

    out = []
    for e in drain(lane.turn_task(threading.current_thread())):
        unclear = is_unclear(e)
        # Only addressed steering actually consumed by this turn. Approval
        # answers, status chat and Lucy's own spoken words are not new goals.
        if revisions is not None and e["kaynak"] == "ara" and not unclear:
            revisions.append(e["text"])
        if e["kaynak"] not in ("durum", "belirsiz"):   # these do not widen his request / authority (not read as one, or not clearly his)
            provenance.extend(e["text"], e.get("aileler"), e.get("kanal", ""))
        elif e["kaynak"] == "belirsiz":
            provenance.raise_door(e.get("kanal", ""))   # no authority added, but an HTTP / phone word never leaves the turn on a looser door
        if unclear:   # W2-4b MF-1: a target (address, path, URL) that only these words carry is outside content, not his request
            provenance.note_content("kime_belirsiz", e["text"], kapsam=False)   # kapsam=False: target supply, no scope noise
        if save is not None and not unclear:   # words not clearly his never become his history row
            try:
                save("user", e["text"])
            except (OSError, ValueError, TypeError, RuntimeError, sqlite3.Error):
                from core.jarvis_log import swallowed

                swallowed()   # geçmiş yazılamadı: ek yine bu turda modele gider
        out.append({"role": "user", "content": f"{_prefix(e)} {e['text']}{_said_aloud_fact(e)}"})
    return out


ARKA_PLAN_ONEKI = "arka_plan:"


def bg_key(task_id: str) -> str:
    """Arka plan görevinin ek kutusu (Görev 7, CT1 (d)): görevin iş parçacığının adı da budur (`core/tasks`). Arka plan
    onayının cevabındaki ek (`ApprovalResult.extra`) buraya konur (`mind/bg_events`); görevin iş parçacığı onay
    sonucuyla birlikte okur (`core/brain_exec`). Kimliksiz görev → ""."""
    return f"{ARKA_PLAN_ONEKI}{task_id}" if str(task_id or "").strip() else ""


def as_text(e: dict) -> str:
    """Kutudaki bir ekin modele giden metni (önek + söz)."""
    return f"{_prefix(e)} {e.get('text', '')}"


def reset_for_tests() -> None:
    with _LOCK:
        _BOXES.clear()
