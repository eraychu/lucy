"""Task-engine project tools (workspace-confined; executors stay in core/task_engine/ws_tools.py).

arac_kaydi R2 declarations: mirror of the legacy literals (byte-identical schemas, golden-hash tested).
Generated from the legacy tables; `sira` = legacy list index x10. R2 executors are thin adapters to the
legacy implementation (single implementation until R3 moves the bodies here).
"""
from __future__ import annotations

from core.arac.kayit import Arac, Olgular

_GOREV = frozenset({"gorev", "gorev_calisma_alani"})


def _ws(ad: str, fn: str):
    """R2 executor = the legacy registered spec's handler (`tool_registry.REGISTRY.eski_spec`; single implementation
    until R3, so a re-registered handler still applies), else the `core/task_engine/ws_tools` function. `b.gorev` = the
    engine's mission ctx (workspace-confined)."""
    def yurut(args: dict, b) -> str:
        from core.task_engine import ws_tools
        from core.tool_registry import REGISTRY

        spec = REGISTRY.eski_spec(ad)
        return (spec.handler if spec is not None else getattr(ws_tools, fn))(args, b.gorev)
    return yurut


def _sabit_risk(r: str):
    return lambda _a, _c: r


def _run_risk(args: dict, ctx) -> str:
    from core.task_engine import ws_tools

    return ws_tools.run_risk(args, ctx)


def _paket_tarifi() -> str:
    from core.task_engine import ws_tools

    return ws_tools._paket_tarifi()


ARACLAR = (
    Arac(
        ad='proje_listele',
        tarif='Çalışma klasöründeki dosyaları listeler.',
        sema={'type': 'object',
              'properties': {'path': {'type': 'string',
                                      'description': 'çalışma klasörüne GÖRELİ yol (ör. main.py, src/tahta.py)'}},
              'required': []},
        yurut=_ws('proje_listele', 'listele'),
        etki='okuma',
        kanallar=_GOREV, grup='yerlesik', sira=0,
        eski_risk=_sabit_risk("R0"),
    ),
    Arac(
        ad='proje_oku',
        tarif='Çalışma klasöründen bir dosyayı okur.',
        sema={'type': 'object',
              'properties': {'path': {'type': 'string',
                                      'description': 'çalışma klasörüne GÖRELİ yol (ör. main.py, src/tahta.py)'}},
              'required': ['path']},
        yurut=_ws('proje_oku', 'oku'),
        etki='okuma',
        kanallar=_GOREV, grup='yerlesik', sira=10,
        eski_risk=_sabit_risk("R0"),
    ),
    Arac(
        ad='proje_yaz',
        tarif='Çalışma klasörüne dosya yazar (yoksa oluşturur; klasörleri de açar) ve geri okuyarak doğrular.',
        sema={'type': 'object',
              'properties': {'path': {'type': 'string',
                                      'description': 'çalışma klasörüne GÖRELİ yol (ör. main.py, src/tahta.py)'},
                             'content': {'type': 'string'},
                             'mode': {'type': 'string', 'enum': ['overwrite', 'append']}},
              'required': ['path', 'content']},
        yurut=_ws('proje_yaz', 'yaz'),
        etki='yerel_yazma',
        olgular=Olgular(hedef_alanlari=("path",), kok="calisma_alani"),
        kanallar=_GOREV, grup='yerlesik', sira=20,
        eski_risk=_sabit_risk("R1"),
    ),
    Arac(
        ad='proje_duzenle',
        tarif='Dosyada benzersiz bir metin parçasını değiştirir (önce oku).',
        sema={'type': 'object',
              'properties': {'path': {'type': 'string',
                                      'description': 'çalışma klasörüne GÖRELİ yol (ör. main.py, src/tahta.py)'},
                             'old_text': {'type': 'string'},
                             'new_text': {'type': 'string'}},
              'required': ['path', 'old_text', 'new_text']},
        yurut=_ws('proje_duzenle', 'duzenle'),
        etki='yerel_yazma',
        # legacy branch passes ustune=None for proje_duzenle; R3 decides (edit = overwrite).
        olgular=Olgular(hedef_alanlari=("path",), kok="calisma_alani", ustune=True),
        kanallar=_GOREV, grup='yerlesik', sira=30,
        eski_risk=_sabit_risk("R1"),
    ),
    Arac(
        ad='proje_calistir',
        tarif=('Çalışma klasöründe python/node ile komut çalıştırır; çıkış kodu ve çıktıyı döndürür. Pencereli '
               'program (oyun) için detached=true: açık kalır, birkaç sn sonra çöktü mü bakılır.'),
        sema={'type': 'object',
              'properties': {'command': {'type': 'array',
                                         'items': {'type': 'string'},
                                         'description': 'ör. ["python", "main.py"]'},
                             'file': {'type': 'string'},
                             'timeout': {'type': 'number'},
                             'detached': {'type': 'boolean'},
                             'env': {'type': 'object'}},
              'required': []},
        yurut=_ws('proje_calistir', 'calistir'),
        etki='komut',
        # R3: keeps its own red-line branch (argv / workspace scan analysis, not a shell string).
        olgular=Olgular(kok="calisma_alani"),
        kanallar=_GOREV, grup='yerlesik', sira=40,
        eski_risk=_run_risk,
    ),
    Arac(
        ad='proje_paket_kur',
        tarif=_paket_tarifi,
        sema={'type': 'object', 'properties': {'package': {'type': 'string'}}, 'required': ['package']},
        yurut=_ws('proje_paket_kur', 'paket_kur'),
        etki='komut',
        kanallar=_GOREV, grup='yerlesik', sira=50,
        eski_risk=_sabit_risk("R2"),
    ),
    Arac(
        ad='proje_editorde_ac',
        tarif="Projeyi VS Code'da açar (Eray görsün) ve pencerenin açıldığını doğrular.",
        sema={'type': 'object',
              'properties': {'path': {'type': 'string',
                                      'description': 'çalışma klasörüne GÖRELİ yol (ör. main.py, src/tahta.py)'}},
              'required': []},
        yurut=_ws('proje_editorde_ac', 'editorde_ac'),
        etki='gezinme',
        kanallar=_GOREV, grup='yerlesik', sira=60,
        eski_risk=_sabit_risk("R1"),
    ),
    Arac(
        ad='proje_tarayicida_ac',
        tarif='Projedeki .html dosyasını varsayılan tarayıcıda açar.',
        sema={'type': 'object',
              'properties': {'path': {'type': 'string',
                                      'description': 'çalışma klasörüne GÖRELİ yol (ör. main.py, src/tahta.py)'}},
              'required': []},
        yurut=_ws('proje_tarayicida_ac', 'tarayicida_ac'),
        etki='gezinme',
        kanallar=_GOREV, grup='yerlesik', sira=70,
        eski_risk=_sabit_risk("R1"),
    ),
)
