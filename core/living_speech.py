"""Living speech: her decision while a spoken line is still running (PLAN_NEXT A1, `LIVING_SPEECH_DESIGN.md`).

The screen changed materially (`perception/scene_since`) while she was speaking. This module turns that into FACTS (what she
already said, the sentence being said, what is still unsaid, what changed, how the screen has been moving), asks her once
(`live_voice.mid_line_full`, the `live` speech path) and hands back HER answer. Code never picks the outcome (ADR-073):

- she writes the unsaid text back as it stands -> the speaker goes on with the same clips,
- she writes nothing / `[SESSIZ]` -> the speaker stops after the current sentence,
- anything else -> that is what she says instead of the rest.

`split_kept` reads her answer that way (format work only: a normalised comparison of text, no word list, ADR-043). The
speaker (`voice/speaker`) holds and applies; the prompt below has no canned line and no instruction that decides for her.
"""
from __future__ import annotations

import base64
import re
import unicodedata
from dataclasses import dataclass

from core.jarvis_log import swallowed as _swallowed

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])(?<!\.\.)\s+|\n+")   # the speaker's own boundary (voice/speaker.py)
_TAG_RE = re.compile(r"\[[^\]]*\]")                                # Fish / control tags are not words
_SILENT_RE = re.compile(r"\[\s*sess[İIiıi]z\s*\]", re.IGNORECASE)


@dataclass(frozen=True)
class Decision:
    text: str      # what she says instead, control tags removed; "" = she wrote nothing (or [SESSIZ])
    usd: float     # estimated price of the call (the usage ledger holds the real one)
    sec: float     # wall-clock seconds of the call
    model: str
    raw: str       # her answer with her control tags still in it (`live_voice._note_tags(raw)` when it is voiced)


# ---------------------------------------------------------------- facts
def _join(parts) -> str:
    if isinstance(parts, str):
        return " ".join(parts.split())
    return " ".join(" ".join(str(p or "").split()) for p in (parts or ()) if str(p or "").strip())


def _sec(x: float) -> str:
    x = max(0.0, float(x))
    return f"{x:.0f}" if x >= 10 else f"{x:.1f}".replace(".", ",")


def _pct(frac: float) -> str:
    v = max(0.0, float(frac)) * 100
    return f"%{round(v)}" if v >= 1 else "%" + f"{v:.1f}".replace(".", ",")


def facts(spoken, current, unsaid, change, pace=None, unsaid_sec=None, scene=None) -> str:
    """The Turkish facts of one mid-line decision; only the lines that exist. `spoken` / `unsaid`: a string or a list of
    sentences; `current`: the sentence being said (it is said to its end); `change`: `scene_since.Change`; `pace`:
    `scene_since.Pace`; `unsaid_sec`: an estimate of how long the unsaid text takes aloud; `scene`: `watch_react.last_scene()`."""
    spoken, current, unsaid = _join(spoken), _join(current), _join(unsaid)
    out = ["Şu an sesli konuşuyorsun; sözün sürerken ekran değişti."]
    if spoken:
        out.append(f"Söylediğin (duyuldu): «{spoken}»")
    if current:
        out.append(f"Şu an söylemekte olduğun cümle (sonuna kadar söylenecek): «{current}»")
    if unsaid:
        out.append(f"Sırada, henüz söylenmedi: «{unsaid}»")
    images = False
    if change is not None:
        out.append(f"Bu sözü kurduğundan beri geçen: {_sec(change.age_s)} sn.")
        if change.frac is not None:
            out.append(f"Ekran o andan beri: görüntünün {_pct(change.frac)} kadarı farklı.")
        elif change.black:
            out.append("Ekranın görüntüsü alınamıyor (siyah); yalnız başlığı biliniyor.")
        if change.title_then != change.title_now and (change.title_then or change.title_now):
            out.append(f"Pencere başlığı değişti: «{change.title_then}» → «{change.title_now}».")
        images = bool(change.basis_jpeg and change.now_jpeg)
    if scene and str(scene.get("sahne") or "").strip() and (change is None or float(scene.get("yas_sn") or 0.0) < change.age_s):
        out.append(f"Gözlerinin son gördüğü ({_sec(scene.get('yas_sn') or 0.0)} sn önce): «{' '.join(str(scene['sahne']).split())}»")
    if unsaid and unsaid_sec is not None:
        out.append(f"Sırada kalan sözün sesli yaklaşık {_sec(unsaid_sec)} sn sürer.")
    if pace is not None:
        if pace.n > 0 and pace.last_sec_ago is not None:
            out.append(f"Ekran son {_sec(pace.window_sec)} sn'de {pace.n} kez belirgin değişti; son değişim {_sec(pace.last_sec_ago)} sn önce.")
        else:
            out.append(f"Ekran son {_sec(pace.window_sec)} sn'de belirgin değişmedi.")
    if images:
        out.append("1. resim: sözü kurduğun andaki ekran. 2. resim: şimdiki ekran.")
    if unsaid:
        out.append("Bu cümleden sonra sesli ne söylersin? Yalnız söyleyeceğin sözü yaz. Sıradaki sözü aynen yazarsan o söylenir; "
                   "hiçbir şey yazmazsan susarsın.")
    else:
        out.append("Bu cümleden sonra sesli ne söylersin? Yalnız söyleyeceğin sözü yaz; hiçbir şey yazmazsan susarsın.")
    return "\n".join(out)


def _data_uri(jpeg: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")


def user_content(text: str, change) -> list[dict]:
    """The one user message: the facts, then (when both frames exist) the frame she composed against and the current one."""
    parts: list[dict] = [{"type": "text", "text": text}]
    if change is not None and change.basis_jpeg and change.now_jpeg:
        for jpeg in (change.basis_jpeg, change.now_jpeg):
            parts.append({"type": "image_url", "image_url": {"url": _data_uri(jpeg)}})
    return parts


# ---------------------------------------------------------------- her answer
def decide(spoken, current, unsaid, change, pace=None, unsaid_sec=None, scene=None, timeout: float | None = None):
    """Ask her (one `live` call). A `Decision`, or None when no answer came (error / timeout / no key): then nothing
    changes and the queue goes on as it is."""
    try:
        from core import live_voice

        got = live_voice.mid_line_full(user_content(facts(spoken, current, unsaid, change, pace, unsaid_sec, scene), change),
                                       timeout=timeout)
        if got is None:
            return None
        raw = got.text or ""
        silent = bool(_SILENT_RE.search(raw))
        text = "" if silent else " ".join(live_voice._untagged(raw).split())
        return Decision(text=text, usd=float(got.usd), sec=float(got.sec), model=str(got.model), raw=raw)
    except Exception:  # noqa: BLE001 — a decision that failed is no decision
        _swallowed()
        return None


def _pieces(text: str):
    """(index, comparison form) per character of `text` (format work): tags masked, Turkish-aware lower case, letters and
    digits only (punctuation and spaces give "")."""
    masked = _TAG_RE.sub(lambda m: " " * len(m.group()), str(text or ""))
    for i, ch in enumerate(masked):
        c = unicodedata.normalize("NFKC", ch).replace("İ", "i").replace("I", "ı").lower()
        yield i, "".join(x for x in c if x.isalnum())


def _norm(s: str) -> str:
    return "".join(c for _i, c in _pieces(s))


def split_sentences(text: str) -> list[str]:
    return [p.strip() for p in _SENTENCE_SPLIT_RE.split(str(text or "")) if p and p.strip()]


def split_kept(unsaid: list[str], her_text: str) -> tuple[int, list[str]]:
    """Read her answer against what was still unsaid: `(keep_n, new_sentences)`. `keep_n` = how many LEADING unsaid
    sentences her text repeats verbatim (case, spacing, punctuation and tags aside), so their clips are reused; the rest of
    her text is new (split into sentences). Empty text or `[SESSIZ]` -> `(0, [])`: she stops after the current sentence.
    Her text that repeats none of them -> `(0, her sentences)`."""
    text = str(her_text or "")
    if not text.strip() or _SILENT_RE.search(text) or not _norm(text):
        return 0, []
    pieces = list(_pieces(text))
    want = "".join(c for _i, c in pieces)
    ends, total = [], 0   # ends[k]: index in `text` just past the k-th normalised character
    for i, c in pieces:
        for _ in c:
            total += 1
            ends.append(i + 1)
    pos, keep, cut = 0, 0, 0
    for sentence in unsaid or ():
        n = _norm(sentence)
        if not n or want[pos:pos + len(n)] != n:
            break
        end = ends[pos + len(n) - 1]
        if end < len(text) and text[end].isalnum():   # she went on inside the word: not a repeat of this sentence
            break
        pos += len(n)
        keep += 1
        cut = end
    if keep == 0:
        return 0, split_sentences(text)
    rest = text[cut:].lstrip(" \t\r\n.,;:!?…-–—\"'“”)")
    return keep, split_sentences(rest) if _norm(rest) else []
