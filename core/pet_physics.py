"""VEKİL — modül `body/pet_physics.py`'ye taşındı (Faz 1 / Phase D).

`import core.pet_physics` / `from core import pet_physics` / `patch("core.pet_physics.ad")` AYNI modül nesnesini verir
(sys.modules takası): yıldızlı import kopyası değil, eski ve yeni yol tek modül. Yeni kod `body.pet_physics` kullansın.
"""
import sys

from body import pet_physics as _real

sys.modules[__name__] = _real
