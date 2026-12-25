"""The executor's driver hand as a REGISTERED tool, so every Cua Driver call passes the same gate as any other hand.

`cua(tool, args)` runs ONE Cua Driver call (`core/hands/cua.py`): a read (`get_window_state`...), an action, or a whole
`run_steps` batch / `run_script`. A batch is ONE call and so ONE red-line check: `core/redline/cua.py` reads every step's
target, typed text and keys as facts of that call, and ordinary GUI steps ride the fast path (`kirmizi_cizgi.gui_hizli`)
while a confirmation surface, a payment field, an Explorer delete or a terminal line is still judged.

Module condition (`KOSUL`, like `play_session`): offered on NO channel. The executor model never sees this tool: it gets
the driver's own function tools and `core/hands/executor.py` runs each of its calls through `brain._execute_tool("cua",
...)`, which is what makes the gate (kill switch, Esc, loop guards, red line, audit) apply unchanged.
Effect class: reads `okuma`, everything else `gui`. Results are Turkish facts or the driver's own text, never orders.
"""
from __future__ import annotations

from core.arac.kayit import Arac

_TOOLS_HINT = ("list_windows list_apps launch_app get_window_state run_steps run_script invoke_menu verify_state zoom "
               "get_desktop_state clipboard_read click type_text press_key hotkey set_value drag scroll bring_to_front")


def KOSUL() -> bool:  # noqa: N802 - registry contract name (core/arac/kayit.py)
    return False


def _etki(args: dict) -> str:
    from core.hands import cua

    a = args if isinstance(args, dict) else {}
    return "okuma" if str(a.get("tool") or "") in cua.READ_ONLY else "gui"


def _yurut(args: dict, b) -> str:
    from core.hands import cua_run

    return cua_run.execute(args if isinstance(args, dict) else {}, cancel_event=getattr(b, "cancel_event", None))


ARACLAR = (
    Arac(
        ad='cua',
        tarif=("Cua Driver'ın TEK çağrısı (yürütücünün elleri): tool = " + _TOOLS_HINT + "; args = o aracın bağımsız "
               "değişkenleri. run_steps bir adım listesini tek çağrıda yürütür (tek kırmızı çizgi denetimi)."),
        sema={'type': 'object',
              'properties': {'tool': {'type': 'string', 'description': 'Sürücü aracının adı.'},
                             'args': {'type': 'object', 'description': 'O aracın bağımsız değişkenleri.'}},
              'required': ['tool']},
        yurut=_yurut,
        etki=_etki,
        etki_ust='gui',
        kanallar=frozenset({'beyin'}), grup='yeni', sira=2150,
    ),
)
