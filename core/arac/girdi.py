"""General input hands: keyboard and mouse at the level a person has (shortcuts, held keys, text, relative mouse, a
bounded timed sequence), so Lucy can use any program including games.

Registry declarations only; the implementation is `tools/input_hands.py` (imported lazily in the executors). Effect class
`gui` like the other screen hands (`screen_click`, `type_into_ui_element`): the red-line gate reads the structure of the
call through `core.redline.gui` (which window has the focus, what is typed, which keys).
"""
from __future__ import annotations

from core.arac.kayit import Arac

_BEYIN = frozenset({"beyin"})
_AILELER = ('sekme', 'tarayici', 'uygulama', 'video')   # the families `screen_click` joins: a "use this app" turn sees them
_PENCERE_KISA = {'type': 'string', 'description': 'Hedef pencere (başlık parçası/0x tutamaç).'}
_PENCERE = {'type': 'string',
            'description': 'Hedef pencere (başlık parçası/0x tutamaç): öne alınır, alınamazsa girdi gitmez.'}


def _hazir(fn: str, izinli: tuple):
    """Executor: lazy import of `tools.input_hands`; only the declared arguments reach it (a stray `_gerekce` or a
    model's extra field is dropped) and the turn's cancel event rides along."""
    def yurut(args: dict, b) -> str:
        from tools import input_hands

        kw = {k: v for k, v in (args or {}).items() if k in izinli}
        own_esc = _sends_escape(kw)
        if own_esc:   # her own Escape must not read as Eray's emergency stop (core/brain_util._is_esc_pressed)
            from core.brain_util import note_own_escape

            note_own_escape()
        try:
            return getattr(input_hands, fn)(**kw, cancel_event=getattr(b, "cancel_event", None))
        finally:
            if own_esc:
                note_own_escape()
    return yurut


def _sends_escape(kw: dict) -> bool:
    """Do these arguments press Escape (`keys` of press_keys, a key/hold/down step of input_sequence)? Name recognition
    of her own call, not a decision."""
    from tools import input_hands

    def has(v) -> bool:
        combos, err = input_hands.parse_combos(v)
        return not err and any(k.name == "escape" for c in combos for k in c.keys)

    if "keys" in kw and has(kw["keys"]):
        return True
    steps = kw.get("steps")
    if isinstance(steps, str):
        import json

        try:
            steps = json.loads(steps)
        except ValueError:
            return False
    return isinstance(steps, list) and any(isinstance(s, dict) and any(k in s and has(s[k]) for k in ("key", "hold", "down"))
                                           for s in steps)


ARACLAR = (
    Arac(
        ad='press_keys',
        tarif=("Klavyede tuş/kısayol basar ('ctrl+s', 'alt+tab', 'escape'); boşlukla ayrılmış dizi sırayla basılır "
               "('ctrl+a ctrl+c'). hold_sec basılı tutar (en çok 20 sn); action=down basılı bırakır, up bırakır."),
        sema={'type': 'object',
              'properties': {'keys': {'type': 'string', 'description': "Tuş/birleşim(ler): 'ctrl+shift+s', 'w'."},
                             'hold_sec': {'type': 'number', 'description': 'sn, ≤20.'},
                             'action': {'type': 'string', 'enum': ['press', 'down', 'up']},
                             'window': _PENCERE},
              'required': ['keys']},
        yurut=_hazir('press_keys', ('keys', 'hold_sec', 'action', 'window')),
        etki='gui',
        aileler=_AILELER,
        kanallar=_BEYIN, grup='yeni', sira=2100,
    ),
    Arac(
        ad='type_text',
        tarif="Odaktaki pencereye metin yazar (satır sonu Enter olur). Adlı kutu için type_into_ui_element.",
        sema={'type': 'object',
              'properties': {'text': {'type': 'string', 'description': 'En çok 1500 karakter.'},
                             'press_enter': {'type': 'boolean'},
                             'window': _PENCERE_KISA},
              'required': ['text']},
        yurut=_hazir('type_text', ('text', 'press_enter', 'window')),
        etki='gui',
        aileler=_AILELER,
        kanallar=_BEYIN, grup='yeni', sira=2110,
    ),
    Arac(
        ad='mouse',
        tarif=("Fare: move (x,y mutlak ya da dx,dy ham göreli = oyun kamerası), click, double, down/up (basılı "
               "bırak/bırak), scroll (amount: yukarı +). x,y yoksa imleç olduğu yerde. x,y'li tıkta imleç hemen eski "
               "yerine döner (fare Eray'la ortak); stay=true: imleç ve ön pencere tıkladığın yerde kalır."),
        sema={'type': 'object',
              'properties': {'action': {'type': 'string',
                                        'enum': ['move', 'click', 'double', 'down', 'up', 'scroll']},
                             'x': {'type': 'integer', 'description': 'see_screen koordinatı.'},
                             'y': {'type': 'integer'},
                             'dx': {'type': 'integer'},
                             'dy': {'type': 'integer'},
                             'button': {'type': 'string', 'enum': ['left', 'right', 'middle', 'x1', 'x2']},
                             'amount': {'type': 'integer'},
                             'sec': {'type': 'number', 'description': 'move: yumuşak süre; click: basılı tutma.'},
                             'horizontal': {'type': 'boolean'},
                             'stay': {'type': 'boolean'},
                             'window': _PENCERE_KISA},
              'required': ['action']},
        yurut=_hazir('mouse', ('action', 'x', 'y', 'dx', 'dy', 'button', 'amount', 'sec', 'horizontal', 'stay',
                               'window')),
        etki='gui',
        aileler=_AILELER,
        kanallar=_BEYIN, grup='yeni', sira=2120,
    ),
    Arac(
        ad='input_sequence',
        tarif=("Kısa oyun/girdi dizisini TEK çağrıda yürütür (toplam ≤30 sn, ≤64 adım; sonda basılı her şey "
               "bırakılır). Adım = tek eylemli nesne: {key:'e'}, {hold:'w',sec:3}, {down:'w'}, {up:'w'}, "
               "{move:[dx,dy],sec:0.3} (ham göreli fare), {to:[x,y]}, {click:'left'|'right'|'double',sec?}, "
               "{mouse_down:'left'}, {mouse_up:'left'}, {scroll:n}, {text:'...'}, {wait:sec}."),
        sema={'type': 'object',
              'properties': {'steps': {'type': 'array', 'items': {'type': 'object'},
                                       'description': 'Adım nesneleri.'},
                             'window': _PENCERE_KISA,
                             'dur': {'type': 'object',
                                     'description': ("İsteğe bağlı durma koşulu; verilmezse dizi sonuna kadar gider. "
                                                     "Koşul, bir tuştan sonra bir wait içinde alınan pencere değişim "
                                                     "okumasına bakılır; sağlanınca kalan adımlar gönderilmez, basılı "
                                                     "tuşlar bırakılır ve sonuç hangi tuştan sonra durduğunu söyler. "
                                                     "degismezse: true = okuma gürültü tabanında ya da altındaysa; "
                                                     "degisim_ustu: yüzde = okuma bu yüzdenin üstündeyse."),
                                     'properties': {'degismezse': {'type': 'boolean'},
                                                    'degisim_ustu': {'type': 'number'}}}},
              'required': ['steps']},
        yurut=_hazir('input_sequence', ('steps', 'window', 'dur')),
        etki='gui',
        aileler=_AILELER,
        kanallar=_BEYIN, grup='yeni', sira=2130,
    ),
)
