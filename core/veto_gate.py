"""VEKİL — modül `soul/veto_gate.py`'ye taşındı (Faz 1 / Phase D).

`import core.veto_gate` / `from core import veto_gate` / `patch("core.veto_gate.ad")` AYNI modül nesnesini verir
(sys.modules takası): yıldızlı import kopyası değil, eski ve yeni yol tek modül. Yeni kod `soul.veto_gate` kullansın.
"""
import sys

from soul import veto_gate as _real

sys.modules[__name__] = _real
