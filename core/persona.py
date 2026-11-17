"""VEKİL — modül `soul/persona.py`'ye taşındı (Faz 1 / Phase D).

`import core.persona` / `from core import persona` / `patch("core.persona.ad")` AYNI modül nesnesini verir
(sys.modules takası): yıldızlı import kopyası değil, eski ve yeni yol tek modül. Yeni kod `soul.persona` kullansın.
"""
import sys

from soul import persona as _real

sys.modules[__name__] = _real
