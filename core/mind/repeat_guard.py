"""RepeatGuard — Lucy'nin kendini tekrar etmesini engelleyen TEK filtre.

Eskiden 5 ayrı benzerlik filtresi vardı (consciousness, watch_react,
inner_monologue, brain.inner_voice, lucy_presence) ve her biri yalnız kendi
listesini görüyordu. Şimdi Lucy'nin söylediği HER cümle (sohbet cevabı, iç
ses, izleme yorumu, temas tepkisi) tek hafızaya girer.

Bir cümle şu durumlarda tekrar sayılır (son `window` cümleye göre):
  * aynı metin (normalize),
  * kelime örtüşmesi >= 0.6,
  * son `opening_window` cümleden biriyle aynı iki kelimelik açılış,
  * kelime üçlülerinin (trigram) yarısı tekrar.
"""
from __future__ import annotations

import re
import threading
import time
from collections import deque
from dataclasses import dataclass

from core.mind.will import TAG_RE as _WILL_TAG_RE

# Jest/ses etiketleri: [pause], [whisper], [anim: eğil, ifade: utangaç], [Arka Plan Özeti]…
# Eski sınır 24 karakterdi → uzun [anim: …] etiketleri temizlenmiyor, geçmişe/tekrar hafızasına
# ham giriyor ve model kendi etiket kalıbını kopyalıyordu (röntgen 2026-11-18).
_TAG_RE = re.compile(r"\[[^\[\]\n]{1,80}\]")
# İrade etiketleri (`_WILL_TAG_RE`; Adım 3, C3 `ret` dahil): tek liste core/mind/will.IRADE_ETIKETLERI — uzunluktan
# bağımsız, kapanmamışsa sonuna kadar.
_WORD_RE = re.compile(r"[0-9a-zçğıöşü]+")


def strip_tags(text: str) -> str:
    """Etiketleri atar, boşlukları sadeleştirir (kesmez). Saklama/karşılaştırma için tek kaynak."""
    return " ".join(_TAG_RE.sub(" ", _WILL_TAG_RE.sub(" ", str(text or ""))).split())


def clean(text: str) -> str:
    return strip_tags(text).strip(" \"“”")[:220]


def _norm(text: str) -> str:
    return clean(text).replace("İ", "i").replace("I", "ı").casefold()


def _tokens(text: str) -> list[str]:
    return _WORD_RE.findall(_norm(text))


def _content_words(text: str) -> set[str]:
    return {w for w in _tokens(text) if len(w) > 2}


def opening(text: str, n: int = 2) -> str:
    return " ".join(_tokens(text)[:n])


def _trigrams(text: str) -> set[tuple]:
    t = _tokens(text)
    return {tuple(t[i:i + 3]) for i in range(len(t) - 2)}


@dataclass(frozen=True)
class Verdict:
    ok: bool
    reason: str = ""
    matched: str = ""
    matched_at: float = 0.0   # epoch of the matched line (0 = unknown); lets the caller say how long ago she said it


class RepeatGuard:
    def __init__(self, window: int = 15, opening_window: int = 5, overlap: float = 0.6):
        self.window = window
        self.opening_window = opening_window
        self.overlap = overlap
        self._lines: deque[tuple[float, str, str]] = deque(maxlen=max(window, 40))
        self._lock = threading.Lock()

    # ---- hafıza ----
    def remember(self, text: str, source: str = "") -> None:
        t = clean(text)
        if not t:
            return
        with self._lock:
            if self._lines and _norm(self._lines[-1][1]) == _norm(t):
                return
            self._lines.append((time.time(), t, str(source or "")))

    def seed(self, lines: list[tuple[float, str, str]]) -> int:
        """Lines she said in an EARLIER process (the persistent chat tail, oldest first as `(epoch, text, source)`):
        the memory of this process starts empty, a restart must not make her forget what she said a few minutes ago.
        They go BEFORE anything this process remembered, keep their own times, and a line already known is not
        added twice. Returns how many were added."""
        known = {_norm(t) for _ts, t, _src in self._lines}
        fresh: list[tuple[float, str, str]] = []
        for ts, text, src in sorted(lines, key=lambda x: float(x[0] or 0.0)):
            t = clean(text)
            if t and _norm(t) not in known:
                known.add(_norm(t))
                fresh.append((float(ts or 0.0), t, str(src or "")))
        with self._lock:
            cap = max(self.window, 40)
            merged = fresh + list(self._lines)
            self._lines = deque(merged[-cap:], maxlen=cap)
        return len(fresh)

    def recent(self, n: int | None = None) -> list[str]:
        with self._lock:
            items = [line for _ts, line, _src in self._lines]
        return items[-(n or self.window):]

    def when(self, text: str) -> float:
        """Epoch the remembered line `text` was said (0.0 when unknown)."""
        key = _norm(text)
        with self._lock:
            for ts, line, _src in reversed(self._lines):
                if _norm(line) == key:
                    return float(ts)
        return 0.0

    def openings(self, n: int | None = None) -> list[str]:
        seen, out = set(), []
        for line in self.recent(n or self.opening_window):
            o = opening(line)
            if o and o not in seen:
                seen.add(o)
                out.append(o)
        return out

    def clear(self) -> None:
        with self._lock:
            self._lines.clear()

    # ---- karar ----
    def check(self, text: str) -> Verdict:
        t = clean(text)
        if not t:
            return Verdict(False, "boş")
        nt = _norm(t)
        words = _content_words(t)
        tri = _trigrams(t)
        op = opening(t)
        recent = self.recent()
        for old in reversed(recent):
            if _norm(old) == nt:
                return Verdict(False, "aynı cümle", old, self.when(old))
            ow = _content_words(old)
            if words and ow and len(words & ow) / max(1, min(len(words), len(ow))) >= self.overlap:
                return Verdict(False, "kelime örtüşmesi", old, self.when(old))
            ot = _trigrams(old)
            if tri and ot and len(tri & ot) / max(1, min(len(tri), len(ot))) >= 0.5:
                return Verdict(False, "üçlü tekrar", old, self.when(old))
        if op and len(_tokens(t)) >= 3:
            for old in recent[-self.opening_window:]:
                if opening(old) == op:
                    return Verdict(False, f"aynı açılış '{op}'", old, self.when(old))
        return Verdict(True)

    def avoid_hint(self, extra: list[str] | None = None) -> str:
        """Yeniden üretim için LLM'e eklenecek yasak listesi."""
        ops = self.openings()
        lines = (extra or []) + self.recent(5)
        parts = []
        if ops:
            parts.append("Şu açılışlarla BAŞLAMA: " + ", ".join(f"'{o}'" for o in ops))
        if lines:
            parts.append("Şu cümlelere benzeme: " + " / ".join(lines[-5:]))
        return ". ".join(parts)


_GUARD = RepeatGuard()


def guard() -> RepeatGuard:
    return _GUARD
