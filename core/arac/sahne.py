"""Stage tool: she shows something beside her (note, table, code, image, her own HTML page, a web page) and takes it away;
she can also switch subtitles on/off (core/stage is the single authority; implementation tools/stage.py).

Effect class `gezinme`: it only changes Lucy's own visible UI (reversible, nothing written, nothing sent anywhere); the
file she names is read for display like `read_file` (secrets / repo internals are refused inside). A web address is
fetched by the viewer's own page, displayed to Eray, never fed to her prompt (external content is data).
"""
from __future__ import annotations

from core.arac.kayit import Arac


def _goster(args: dict, b) -> str:
    del b
    from tools import stage

    return stage.run(args)


ARACLAR = (
    Arac(
        ad='show_beside',
        tarif=("Yanında Eray'a bir yüzey gösterir (not/liste/tablo, kod, resim, kendi HTML sayfan, web sayfası); "
               "action=hide kaldırır. Tek yüzey var, yenisi eskisinin yerine geçer. subtitles konuşmayı altyazı yapar; "
               "yalnız Eray isterse."),
        sema={'type': 'object',
              'properties': {
                  'action': {'type': 'string', 'enum': ['show', 'hide']},
                  'kind': {'type': 'string', 'enum': ['markdown', 'text', 'code', 'image', 'html', 'url'],
                           'description': 'Boşsa url varsa url, yoksa markdown.'},
                  'title': {'type': 'string'},
                  'content': {'type': 'string',
                              'description': 'Metin/markdown/kod ya da (html) sayfanın kendisi.'},
                  'path': {'type': 'string',
                           'description': 'Resim/HTML/metin dosyası yolu.'},
                  'url': {'type': 'string'},
                  'language': {'type': 'string'},
                  'subtitles': {'type': 'boolean'}},
              'required': []},
        yurut=_goster,
        etki='gezinme',
        aileler=('uygulama', 'dosya'),
        kanallar=frozenset({"beyin"}), grup='yeni', sira=2400,
    ),
)
