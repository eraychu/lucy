"""The play call's tool schemas (design s.2 "Act" / s.7).

The input hands are NOT redefined: their schemas and descriptions come from `core.arac.girdi.ARACLAR` by name, so what she
sees in the play call equals what the brain's hands are (one source). The session's own hands are added here: `bak`,
`bekle`, `oyun_notu`, `soyle`, `birak`. Every tool also gets two optional fields: `_gerekce` (her intent line for this
step, logged and shown in the history) and `derinlik` (her own lasting choice of how deeply the decide calls think).

The four input hands also carry a required `para_yuzeyi` (bool): her own report of whether this frame shows a real-money
surface. It never reaches the hand (`split_args` strips it); the session reads it (`confirming`): anything but `false` means no
click, typed text, `input_sequence` or Enter/Space is sent (a hard limit made of her honesty, Eray 2026-12-13).

Descriptions are Turkish runtime text: facts about what a hand does, never orders. These are hands, not a menu of moves.
"""
from __future__ import annotations

import copy

INPUT_NAMES = ("press_keys", "type_text", "mouse", "input_sequence")   # taken from core.arac.girdi by name
OWN_NAMES = ("bak", "bekle", "oyun_notu", "soyle", "birak")
NAMES = INPUT_NAMES + OWN_NAMES
GEREKCE = "_gerekce"
DERINLIK = "derinlik"
PARA = "para_yuzeyi"
DEPTHS = ("az", "orta", "derin")   # the same words as `core.turn.effort.DEPTH` (az=low, orta=medium, derin=high)
_EXTRA_FIELDS = {
    GEREKCE: {"type": "string", "description": "Bu adımdaki niyetin, kısaca; kayda ve geçmişe girer."},
    DERINLIK: {"type": "string", "enum": list(DEPTHS),
               "description": "Karar çağrılarının düşünme derinliği: az | orta | derin. Senin seçimin; her çağrıda vermen gerekmez, "
                              "sen değiştirene kadar aynı kalır. Daha derin düşünmek adımı uzatır ve daha pahalıdır."},
}


_PARA_FIELD = {"type": "boolean",
               "description": "Bu karede gerçek parayla ilgili bir yüzey var mı: gerçek para biriminde fiyat, kart, ödeme ya da "
                              "cüzdan yetkilendirmesi? true ya da false. false dışındaki ya da eksik değerde tık, yazı, "
                              "input_sequence ve Enter/Space gönderilmez; Esc, yön tuşları, fare hareketi ve kaydırma gider."}


def _fn(name: str, description: str, properties: dict, required: list | None = None) -> dict:
    params: dict = {"type": "object", "properties": properties}
    if required:
        params["required"] = list(required)
    return {"type": "function", "function": {"name": name, "description": description, "parameters": params}}


def _own() -> list[dict]:
    return [
        _fn("bak", "Gördüğün karenin bir bölgesini kendi çözünürlüğünde gösterir (küçük yazılar için); bir çağrı daha harcar. "
                   "bolge yoksa kareyi yeniden alır.",
            {"bolge": {"type": "array", "items": {"type": "integer"}, "minItems": 4, "maxItems": 4,
                       "description": "[x, y, genişlik, yükseklik]; karenin pikselinde."}}),
        _fn("bekle", "Girdi göndermeden bekler; ekranda kendi son hareketinin üstünde bir değişim olursa erken biter.",
            {"sn": {"type": "number", "description": "Saniye; üst sınırı yapılandırmadadır."}}, ["sn"]),
        _fn("oyun_notu", "Bu oyun için kendi sayfana yazar ya da sayfanı okur. yaz: sayfa yenilenir; ekle: tarihli bir "
                         "satır eklenir; oku: sayfanın tamamı gösterilir. Koda ait hiçbir şey oraya yazılmaz.",
            {"eylem": {"type": "string", "enum": ["yaz", "ekle", "oku"]},
             "baslik": {"type": "string", "description": "Sayfanın adı (ilk yazışta)."},
             "metin": {"type": "string"}}, ["eylem"]),
        _fn("soyle", "Eray'a sesli ya da yazıyla bir şey söyler (sesin kapıdan geçer; susmak da bir seçimdir).",
            {"metin": {"type": "string"}}, ["metin"]),
        _fn("birak", "Oyun oturumunu bitirir; basılı tuşlar ve tuşlar bırakılır.",
            {"neden": {"type": "string", "description": "Kısa, kendi sözlerinle."}}, ["neden"]),
    ]


def _with_extras(defn: dict) -> dict:
    d = copy.deepcopy(defn)
    props = d["function"]["parameters"].setdefault("properties", {})
    for k, v in _EXTRA_FIELDS.items():
        props.setdefault(k, dict(v))
    return d


def input_defs() -> list[dict]:
    """The four input hands, straight from the registry (same schema and description as the brain's)."""
    from core.arac import girdi

    by_name = {a.ad: a for a in girdi.ARACLAR}
    out = []
    for n in INPUT_NAMES:
        a = by_name.get(n)
        if a is None:
            raise KeyError(f"girdi eli kayıtta yok: {n}")
        tarif = a.tarif() if callable(a.tarif) else a.tarif
        params = copy.deepcopy(a.sema)
        params.setdefault("properties", {})[PARA] = dict(_PARA_FIELD)
        params["required"] = list(params.get("required") or []) + [PARA]
        out.append({"type": "function", "function": {"name": a.ad, "description": tarif, "parameters": params}})
    return out


def tool_defs() -> list[dict]:
    """The play call's tools, in a fixed order (stable bytes for the prompt cache)."""
    return [_with_extras(d) for d in input_defs() + _own()]


def is_input(name: str) -> bool:
    return name in INPUT_NAMES


def split_args(args: dict | None) -> tuple[dict, str, str, bool | None]:
    """(hand arguments without the session's extra fields, her intent line, her depth choice: one of `DEPTHS` or "" when she
    did not name one on this call, her `para_yuzeyi` report: the bool she gave, None when it is missing or not a bool)."""
    a = dict(args or {})
    gerekce = str(a.pop(GEREKCE, "") or "").strip()
    raw = str(a.pop(DERINLIK, "") or "").strip().lower()
    para = a.pop(PARA, None)
    return a, gerekce, raw if raw in DEPTHS else "", para if isinstance(para, bool) else None


def confirming(name: str, args: dict | None) -> bool:
    """Does this input call click, type text, run an `input_sequence` or press Enter / Space (the keys that confirm a
    purchase)? Releases (`up`), mouse moves and scrolls do not; Esc, arrows and every other key do not. Key names are read
    with the hands' own parser (`tools.input_hands.parse_combos`), not word lists. An unreadable key list is not sent by the
    hand either."""
    a = args if isinstance(args, dict) else {}
    if name in ("type_text", "input_sequence"):
        return True
    if name == "mouse":
        return str(a.get("action") or "click").casefold() in ("click", "double", "down")
    if name == "press_keys":
        if str(a.get("action") or "press").casefold() == "up":
            return False
        from tools import input_hands

        combos, err = input_hands.parse_combos(a.get("keys"))
        return not err and any(k.name in ("enter", "space") for c in combos for k in c.keys)
    return False


def to_desktop_args(name: str, args: dict, frame) -> dict:
    """Convert the coordinates she read off the frame into desktop pixels BEFORE the call reaches the gate (the judge
    sees real coordinates): `mouse` x,y and the `to:[x,y]` steps of `input_sequence`. Relative raw moves (dx,dy /
    move:[dx,dy]) are not positions and stay as they are."""
    from core.play import frame as fr

    out = copy.deepcopy(args or {})
    if name == "mouse" and out.get("x") is not None and out.get("y") is not None:
        out["x"], out["y"] = fr.to_desktop(frame, out["x"], out["y"])
    elif name == "input_sequence" and isinstance(out.get("steps"), list):
        for st in out["steps"]:
            to = st.get("to") if isinstance(st, dict) else None
            if isinstance(to, (list, tuple)) and len(to) == 2:
                try:
                    st["to"] = list(fr.to_desktop(frame, float(to[0]), float(to[1])))
                except (TypeError, ValueError):
                    pass
    return out
