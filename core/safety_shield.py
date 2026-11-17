"""VEKİL — modül `soul/safety_shield.py`'ye taşındı (Faz 1 / Phase D).

`import core.safety_shield` / `from core import safety_shield` / `patch("core.safety_shield.ad")` AYNI modül nesnesini verir
(sys.modules takası): yıldızlı import kopyası değil, eski ve yeni yol tek modül. Yeni kod `soul.safety_shield` kullansın.
"""
import sys

from soul import safety_shield as _real

sys.modules[__name__] = _real
