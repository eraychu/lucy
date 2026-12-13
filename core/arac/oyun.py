"""Play session tool (PLAY_LOOP_DESIGN s.1 / s.7): `play_session(action=start|stop|status, window, niyet)`.

The tool only starts, ends and reports a session (`core/play`, the single authority); the playing itself is a separate
decision loop whose every hand goes through the brain's normal gated executor. Effect class `gorev`: the call starts a long
job and sends no input of its own (a `gui` class would make the gate read the focused window's UI and ask the judge about a
click that is not there); each input hand inside the session is judged on its own, as any input hand is.

Module condition (`KOSUL`, like the G-SEC tools): offered on NO channel while `play.enabled` is off (no schema; the
tool-definition golden stays byte-identical). The list is built at start-up, so flipping the setting needs a restart; a stray
call while it is off is refused here as a fact. Results are Turkish facts, never orders.
"""
from __future__ import annotations

from core.arac.kayit import Arac

_ACTIONS = ("start", "stop", "status")


def KOSUL() -> bool:  # noqa: N802 — registry contract name (core/arac/kayit.py)
    from core import config

    return bool(config.get("play.enabled"))


def _yurut(args: dict, b) -> str:
    from core import config, play
    from core.turn import provenance

    a = args or {}
    action = str(a.get("action") or "").strip().lower()
    if action not in _ACTIONS:
        return "YAPILMADI — action start, stop ya da status olabilir; bir şey yapılmadı."
    if not config.get("play.enabled"):
        return "YAPILMADI — oyun oturumu kapalı (play.enabled); bir şey yapılmadı."
    if action == "status":
        return play.status_text()
    if action == "stop":
        return play.stop(str(a.get("niyet") or ""))
    return play.start(str(a.get("window") or ""), str(a.get("niyet") or ""), getattr(b, "beyin", None),
                      provenance.handoff())


ARACLAR = (
    Arac(
        ad='play_session',
        tarif=("Oyun oturumu: Eray bir oyunu sana devrettiğinde start ile başlar; oturum ayrı bir karar döngüsü olarak sürer, "
               "her adımda oyun penceresinin karesini görür ve tek bir girdi eli kullanır, kendi oyun notlarını tutar. "
               "stop oturumu bitirir ve basılı tuşları bırakır; status oturumun durumunu verir. Çekirdek hile korumalı bir "
               "oyun açıkken oturum başlamaz. Sonuç yalnız olgulardır."),
        sema={'type': 'object',
              'properties': {'action': {'type': 'string', 'enum': list(_ACTIONS)},
                             'window': {'type': 'string',
                                        'description': 'start için oyun penceresi (başlık parçası ya da 0x tutamaç).'},
                             'niyet': {'type': 'string',
                                       'description': 'Kendi sözlerinle: Eray ne istedi, ne deneyeceksin (stop için: nedeni).'}},
              'required': ['action']},
        yurut=_yurut,
        etki='gorev',
        aileler=('oyun', 'uygulama'),
        kanallar=frozenset({'beyin'}), grup='yeni', sira=2140,
    ),
)
