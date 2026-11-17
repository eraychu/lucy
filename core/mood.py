"""VEKİL — modül `soul/mood.py`'ye taşındı (Faz 1 / Phase D).

`import core.mood` / `from core import mood` / `patch("core.mood.ad")` AYNI modül nesnesini verir
(sys.modules takası): yıldızlı import kopyası değil, eski ve yeni yol tek modül. Yeni kod `soul.mood` kullansın.
"""
import sys

from soul import mood as _real

sys.modules[__name__] = _real
