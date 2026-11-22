"""Tool-lane claim check (live session 1, 2026-11-22): principle 11, "a command is not proof of success", for the
tool lane's FINAL answer.

The chat-lane `ClaimGate` (core/mind/claims.py) catches an action claim with no tool ("kapattım") and re-runs the turn
in the tool lane. That lane's final answer was not checked: the model answered "Kapattım." with zero tool calls and
Notepad stayed open. Here the same `claims_action` reading is reused (no new verb list, ADR-043): when the tool lane
ends with an action claim while no tool ran this turn, the draft is NOT spoken; the model is told nothing was done and
either calls the tool now or says honestly that it did not do it. The decision stays the model's; this only refuses
to voice an unbacked claim. No canned line (ADR-010).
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

    def review(self, answer: str, *, acted: bool, can_use_tools: bool) -> Review:
        text = str(answer or "")
        hit = "" if acted else claims_action(text)
        if not hit:
            return Review(text)
        self.claim = hit
        _log(f"araç şeridi: araçsız eylem iddiası ({hit!r}), düzeltme {self.corrections + 1}")
        if self.corrections < _MAX_CORRECTIONS:
            self.corrections += 1
            open_round = can_use_tools and self.corrections == 1
            return Review(text, _note(hit, open_round), close_tools=not open_round)
        return Review(strip_claims(text))


def _note(hit: str, open_round: bool) -> dict:
    head = (f"[DOĞRULAMA] Taslak cevabın bilgisayarda bir iş yaptığını söylüyor ({hit!r}), ama bu turda hiçbir araç "
            "çalışmadı; yani o iş yapılmadı. Taslak Eray'a söylenmedi.")
    if open_round:
        tail = (" Eray'ın istediği işi yapacaksan ŞİMDİ ilgili aracı çağır. Yapamıyorsan ya da yapmamayı seçtiysen "
                "bunu dürüstçe söyle; yapılmamış bir işi yapıldı diye söyleme.")
    else:
        tail = (" Bu turda araç kullanılamıyor: Eray'a işin yapılmadığını dürüstçe, kendi sözünle söyle; yapıldı "
                "deme.")
    return {"role": "system", "content": head + tail}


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
