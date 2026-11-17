"""VEKİL — modül `soul/self_control.py`'ye taşındı (Faz 1 / Phase D).

`import core.self_control` / `from core import self_control` / `patch("core.self_control.ad")` AYNI modül nesnesini verir
(sys.modules takası): yıldızlı import kopyası değil, eski ve yeni yol tek modül. Yeni kod `soul.self_control` kullansın.
"""
import sys

from soul import self_control as _real

sys.modules[__name__] = _real
