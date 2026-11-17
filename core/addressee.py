"""VEKİL — modül `soul/addressee.py`'ye taşındı (Faz 1 / Phase D).

`import core.addressee` / `from core import addressee` / `patch("core.addressee.ad")` AYNI modül nesnesini verir
(sys.modules takası): yıldızlı import kopyası değil, eski ve yeni yol tek modül. Yeni kod `soul.addressee` kullansın.
"""
import sys

from soul import addressee as _real

sys.modules[__name__] = _real
