"""VEKİL — modül `soul/jealousy_guard.py`'ye taşındı (Faz 1 / Phase D).

`import core.jealousy_guard` / `from core import jealousy_guard` / `patch("core.jealousy_guard.ad")` AYNI modül nesnesini verir
(sys.modules takası): yıldızlı import kopyası değil, eski ve yeni yol tek modül. Yeni kod `soul.jealousy_guard` kullansın.
"""
import sys

from soul import jealousy_guard as _real

sys.modules[__name__] = _real
