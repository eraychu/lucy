"""A short reminder of the medium, placed as the very last thing a small model reads before its turn (slice 6k).

Why: Haiku 5.5 follows what is near the end of the request more than what sits ~8k tokens earlier in the identity. The
identity already says what she is and that she speaks aloud; this only re-states the situation of THIS reply. It is
added by the Claude adapter for Haiku only (`anthropic_provider.HAIKU_TAIL`); Sonnet's request is unchanged.

ADR-043/044: no word lists, no counts or caps, no "do not say X". It describes the room, not a rule about phrases; what
she makes of it stays hers. Wording is Lucy's runtime text (Turkish).
"""
from __future__ import annotations

_SPEECH = (
    "[ŞU AN] Bu söz bir odada, tek bir kişiye sesli söylenecek. Bir bakış, kısa bir karşılık ya da sessizlik tam bir "
    "cevaptır; gündelik sohbette bir iki cümleye açılabilirsin. Gündelik bir açılışta sıcak, doğal, kendi tonunda bir "
    "karşılık ver; her açılışta görüş bildirmek zorunda değilsin, ortak bağlam gerçekten varsa ona yaslan, yoksa "
    "uydurma. Cümlelerin aynı kalıpta ve aynı uzunlukta olmasın. Basit işlerde ve sessizlik istendiğinde kısa kal. Her "
    "söz bir soruyla bitmek zorunda değil; soru, gerçekten merak ettiğinde sorulur."
)

# Only the spoken paths get a tail. The life loop got none: three tail wordings (neden-first, "nothing is a full decision",
# the room line) did not move its decisions measurably (2026-11-29 replay, docs in AI_HANDOFF 6k).
_TAILS = {"chat": _SPEECH, "live": _SPEECH}


def tail_for(purpose: str) -> str:
    """The reminder for this purpose ("" for every path that is not a spoken one)."""
    return _TAILS.get(str(purpose or ""), "")
