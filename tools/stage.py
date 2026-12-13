"""`show_beside`: the implementation behind the stage tool (declaration: core/arac/sahne.py; authority: core/stage.py).

She puts something beside her (a note, a table, code, an image, an HTML page she made, a web page) or takes it away, and
can switch subtitles. Success is reported only on evidence: "shown" needs a view's report of the rendered rev
(`stage.wait_shown`); without it the answer says plainly that no view confirmed (a command is not proof of success)."""
from __future__ import annotations

from core import stage

WAIT_SHOWN_SEC = 8.0   # engineering: how long the call waits for a view to report the surface before saying "not confirmed"


def _subtitles(on: bool) -> str:
    res = stage.set_subtitles(on)
    if res["ok"]:
        return "Altyazı AÇIK: konuştuğum cümleler yanımda görünecek." if on else "Altyazı KAPALI."
    if res["source"] == "env":
        return f"OLMADI: altyazı ayarı ortam değişkeniyle sabitlenmiş (şu an {'açık' if res['on'] else 'kapalı'})."
    return f"DOĞRULANAMADI: altyazı ayarı yazılamadı (şu an {'açık' if res['on'] else 'kapalı'})."


def run(args: dict) -> str:
    args = args or {}
    action = str(args.get("action") or "").strip().lower()
    sub = args.get("subtitles")
    lines: list[str] = []
    if sub is not None:
        lines.append(_subtitles(bool(sub)))
    has_content = any(str(args.get(k) or "").strip() for k in ("content", "path", "url"))
    if action in ("hide", "kapat", "close"):
        lines.append("Yüzey kaldırıldı." if stage.hide("lucy") else "Yanında gösterilen bir şey yoktu.")
        return " ".join(lines)
    if action not in ("", "show", "goster", "göster") and not has_content:
        return " ".join(lines + [f"OLMADI: bilinmeyen action «{action}» (show | hide)."])
    if not has_content:
        if lines:   # only a subtitles switch
            return " ".join(lines)
        return "OLMADI: göstermek için content, path ya da url ver; kaldırmak için action=hide."
    kind = str(args.get("kind") or "").strip().lower()
    if not kind:
        kind = "url" if str(args.get("url") or "").strip() else "markdown"
    res = stage.show(kind, str(args.get("title") or ""), content=str(args.get("content") or ""),
                     path=str(args.get("path") or ""), url=str(args.get("url") or ""),
                     language=str(args.get("language") or ""))
    if not res["ok"]:
        return " ".join(lines + [f"OLMADI: {res['detail']}."])
    if stage.wait_shown(res["rev"], WAIT_SHOWN_SEC):
        lines.append(f"Yanımda gösteriliyor: «{stage.public_state()['title']}» (ekranda göründüğü bir görünüm tarafından "
                     "doğrulandı). Eray kapatabilir; sen action=hide ile kaldırabilirsin.")
    else:
        lines.append("DOĞRULANAMADI: yüzey hazırlandı ama hiçbir görünüm ekrana çizdiğini bildirmedi (beden penceresi "
                     "hazır olmayabilir); 'gösterdim' deme.")
    if kind == "url":
        lines.append("Not: bazı siteler çerçeve içinde açılmayı reddeder; boş görünürse Eray'daki «uygulamada aç» "
                     "düğmesi ya da open_target ile tarayıcıda aç.")
    return " ".join(lines)
