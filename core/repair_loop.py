"""VEKİL — modül `soul/repair_loop.py`'ye taşındı (Faz 1 / Phase D).

`import core.repair_loop` / `from core import repair_loop` / `patch("core.repair_loop.ad")` AYNI modül nesnesini verir
(sys.modules takası): yıldızlı import kopyası değil, eski ve yeni yol tek modül. Yeni kod `soul.repair_loop` kullansın.
"""
import sys

from soul import repair_loop as _real

sys.modules[__name__] = _real
