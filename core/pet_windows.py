"""VEKİL — modül `body/pet_windows.py`'ye taşındı (Faz 1 / Phase D).

`import core.pet_windows` / `from core import pet_windows` / `patch("core.pet_windows.ad")` AYNI modül nesnesini verir
(sys.modules takası): yıldızlı import kopyası değil, eski ve yeni yol tek modül. Yeni kod `body.pet_windows` kullansın.
"""
import sys

from body import pet_windows as _real

sys.modules[__name__] = _real
