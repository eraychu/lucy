"""In-memory body-knowledge catalogue for tests (core/mind/gesture_catalog.install_for_tests).

Shaped like entries of `config/gesture_catalog.json`; the suitabilities reproduce the family table the body used before
the catalogue existed, so tests of motion memory / urges keep their meaning without depending on the real file (which
is produced by a vision model and changes when the pack changes).
"""
from __future__ import annotations

from core.mind import gesture_catalog as gc


def _fit(**kw: float) -> dict[str, float]:
    return {e: float(kw.get(e, 0.0)) for e in gc.EMOTIONS}


def _e(short: str, you: str, fit: dict, kind: str = "jest", quiet: bool = True, inten: str = "düşük") -> dict:
    return {"does": short + ".", "short": short, "you_did": you, "quiet_desk": quiet, "kind": kind,
            "intensity": inten, "feelings": [], "fit": fit}


CATALOG = {
    "bashful": _e("başını öne eğip yana bakar", "başını öne eğip yana baktın", _fit(shy=1.0, neutral=0.2)),
    "look_away": _e("başını yana çevirip bakışını kaçırır", "başını yana çevirdin",
                    _fit(shy=1.0, smug=0.5, surprised=1.0, angry=0.4, sad=0.7, neutral=0.4)),
    "relieved_sigh": _e("omuzlarını bırakıp derin nefes verir", "omuzlarını bırakıp nefes verdin",
                        _fit(shy=1.0, happy=0.4, relaxed=1.0, sad=1.0, neutral=0.5)),
    "nod": _e("başını iki kez aşağı yukarı sallar", "başını sallayarak onayladın",
              _fit(happy=1.0, relaxed=0.8, smug=1.0, surprised=0.5, neutral=1.0)),
    "wave": _e("sağ elini kaldırıp sallar", "elini kaldırıp salladın", _fit(happy=0.8, neutral=0.3)),
    "greet": _e("elini göğsüne götürüp hafifçe eğilir", "selam verdin", _fit(happy=0.6, neutral=0.3)),
    "celebrate": _e("iki kolunu havaya kaldırıp sevinir", "iki kolunu havaya kaldırıp sevindin",
                    _fit(happy=0.9), inten="orta"),
    "angry_gesture": _e("kollarını kavuşturup sertçe bakar", "kollarını kavuşturup sert baktın", _fit(angry=1.0)),
    "dance": _e("kollarını ve kalçasını oynatarak dans eder", "dans ettin", _fit(happy=0.8), "abartili", False, "yüksek"),
    "jump": _e("iki ayağıyla zıplar", "zıpladın", _fit(happy=0.8), "abartili", False, "yüksek"),
    "flip_forward": _e("öne takla atar", "öne takla attın", _fit(happy=0.6), "abartili", False, "yüksek"),
    "flip_back": _e("geriye takla atar", "geriye takla attın", _fit(happy=0.6), "abartili", False, "yüksek"),
    "cartwheel": _e("yana doğru çarkıfelek atar", "çarkıfelek attın", _fit(happy=0.6), "abartili", False, "yüksek"),
    "bow": _e("öne eğilip yere kapanır", "yere kapandın", _fit(shy=0.5), "abartili", False, "orta"),
    "turn_around": _e("olduğu yerde döner", "kendi etrafında döndün", _fit(happy=0.5), "abartili", False, "orta"),
    "sit": _e("yere oturur", "oturdun", _fit(relaxed=0.6), "durus", False, "orta"),
    "lie_down": _e("yere uzanır", "uzandın", _fit(relaxed=0.5), "durus", False, "orta"),
    "walk": _e("ileri yürür", "yürüdün", _fit(neutral=0.5), "durus", False, "orta"),
}


# One clip per feeling the stance / affect events carry: deterministic expectations for tests of those events.
ONE_PER_FEELING = {
    "bashful": _e("başını öne eğip yana bakar", "başını öne eğip yana baktın", _fit(shy=1.0)),
    "nod": _e("başını iki kez aşağı yukarı sallar", "başını sallayarak onayladın", _fit(smug=1.0, happy=1.0)),
    "angry_gesture": _e("kollarını kavuşturup sertçe bakar", "kollarını kavuşturup sert baktın", _fit(angry=1.0)),
    "relieved_sigh": _e("omuzlarını bırakıp derin nefes verir", "omuzlarını bırakıp nefes verdin",
                        _fit(relaxed=1.0, neutral=1.0)),
    "look_away": _e("başını yana çevirip bakışını kaçırır", "başını yana çevirdin", _fit(sad=1.0, surprised=1.0)),
}


def install(catalog: dict | None = None) -> None:
    gc.install_for_tests(CATALOG if catalog is None else catalog)


def uninstall() -> None:
    gc.install_for_tests(None)
