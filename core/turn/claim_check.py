"""Tool-lane claim check (live session 1, 2026-11-22): principle 11, "a command is not proof of success", for the
tool lane's FINAL answer.

The model answered "Kapattım." with zero tool calls and Notepad stayed open. When the tool lane ends with an action
claim while no tool ran this turn, the draft is NOT spoken; the model is told nothing was done and either calls the
tool now or says honestly that it did not do it. The decision stays the model's; this only refuses to voice an
unbacked claim. No canned line (ADR-010).

NOTE (2026-11-30): the claim is still read with `core.mind.claims.claims_action`, a word list. The chat-lane gate that
shared it was removed (ADR-043; the lane is the understanding's call). This tool-lane net is the remaining word
reading of her own speech: it never changes a lane (worst case one extra correction round), but it is a debt to
replace with a model-layer check (open follow-up, 2026-11-30).
"""
from __future__ import annotations

from dataclasses import dataclass

from core.mind.claims import claims_action

# Engineering limit (not behaviour, ADR-044): corrective rounds of ONE turn. Round 1 keeps the tools open (do it or
# say so); round 2 closes them (say so); after that unbacked claim sentences are dropped, never voiced.
_MAX_CORRECTIONS = 2


@dataclass
class Review:
    answer: str                 # the text to use when `message` is None
    message: dict | None = None  # a system note to append, then ask the model again
    close_tools: bool = False    # the next round gets tool_choice none


class ToolLaneClaims:
    """One per tool-lane turn. `review()` is called on each final (tool-less) answer of the loop."""

    def __init__(self):
        self.corrections = 0
        self.claim = ""

    def review(self, answer: str, *, acted: bool, can_use_tools: bool, uncertain: bool = False) -> Review:
        text = str(answer or "")
        hit = "" if acted else claims_action(text)
        if not hit:
            return Review(text)
        self.claim = hit
        _log(f"araç şeridi: doğrulanmamış eylem iddiası ({hit!r}), düzeltme {self.corrections + 1}")
        if self.corrections < _MAX_CORRECTIONS:
            self.corrections += 1
            open_round = (not uncertain) and can_use_tools and self.corrections == 1
            return Review(text, _note(hit, open_round, uncertain=uncertain),
                          close_tools=uncertain or not open_round)
        return Review(strip_claims(text), close_tools=uncertain)


def _note(hit: str, open_round: bool, uncertain: bool = False) -> dict:
    if uncertain:
        head = (f"[DOĞRULAMA] Taslak cevabın bilgisayarda bir iş yaptığını söylüyor ({hit!r}), ama bu turdaki "
                "işin sonucu doğrulanamadı; yani işin yapıldığına dair kanıt yok. Taslak Eray'a söylenmedi.")
        tail = (" Bu turda araçlar kapatıldı. Eylemi TEKRARLAMA; yalnız elindeki doğrulanmış sonucu/kanıtı "
                "dürüstçe, kendi sözünle Eray'a bildir; doğrulanmamış bir işi yapıldı diye söyleme.")
        return {"role": "system", "content": head + tail}
    head = (f"[DOĞRULAMA] Taslak cevabın bilgisayarda bir iş yaptığını söylüyor ({hit!r}), ama bu turda hiçbir araç "
            "çalışmadı; yani o iş yapılmadı. Taslak Eray'a söylenmedi.")
    if open_round:
        tail = (" Eray'ın istediği işi yapacaksan ŞİMDİ ilgili aracı çağır. Yapamıyorsan ya da yapmamayı seçtiysen "
                "bunu dürüstçe söyle; yapılmamış bir işi yapıldı diye söyleme.")
    else:
        tail = (" Bu turda araç kullanılamıyor: Eray'a işin yapılmadığını dürüstçe, kendi sözünle söyle; yapıldı "
                "deme.")
    return {"role": "system", "content": head + tail}


def action_verified(round_results, statuses=None) -> bool:
    """True iff a round had at least one non-read call and every result classified `ok`."""
    from core import tool_result
    from core.turn import chain

    if not round_results:
        return False
    status_list = list(statuses) if statuses is not None else None
    if status_list is not None and len(status_list) != len(round_results):
        status_list = None
    acted = False
    for index, (name, args, result_text) in enumerate(round_results):
        status = (status_list[index] if status_list is not None
                  else tool_result.classify(str(result_text or ""), str(name or "")).status)
        if status != "ok":
            return False
        if not chain._reads(name, args):
            acted = True
    return acted


def strip_claims(text: str) -> str:
    """Drop the sentences that still claim an unbacked action (last resort; the rest of the answer stands)."""
    from core.brain import _SENTENCE_SPLIT_RE

    kept = [s.strip() for s in _SENTENCE_SPLIT_RE.split(str(text or "").strip())
            if s.strip() and not claims_action(s)]
    return " ".join(kept)


def _log(msg: str) -> None:
    try:
        from core.system_log import system_log
        system_log("warning", "claims", msg, echo_console=False)
    except (ImportError, OSError):
        pass
