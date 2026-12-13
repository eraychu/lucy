"""System tools (open/close apps, PowerShell, Lucy's behavior mode).

arac_kaydi R2 declarations: mirror of the legacy literals (byte-identical schemas, golden-hash tested).
Generated from the legacy tables; `sira` = legacy list index x10. R2 executors are thin adapters to the
legacy implementation (single implementation until R3 moves the bodies here).
"""
from __future__ import annotations

from core.arac.kayit import Arac, Olgular

_BEYIN = frozenset({"beyin"})
_YASAM = frozenset({"yasam"})   # her life loop hands (`el`): read-only
_BEYIN_TAM = frozenset({"beyin_tam"})


def _eski(ad: str):
    """R2: the legacy branch of `ToolExecutorMixin._dispatch_legacy` (same body; reached only via the
    gated `_dispatch_tool`)."""
    def yurut(args: dict, b) -> str:
        return b.beyin._dispatch_legacy(ad, args, b.question)
    return yurut


def _ps_tarifi() -> str:
    """Legacy `core/brain_tools._PS_ONAY` (flag `kirmizi_cizgi.v1`, read once at collection)."""
    try:
        from core import config

        v1 = bool(config.get("kirmizi_cizgi.v1"))
    except (ImportError, KeyError, ValueError):
        v1 = False
    onay = ("Eray'ın isteği onay gerektirmez; sistem yalnız iki çizgide (geri alınamaz yıkım, "
            "para) sorar." if v1 else
            "Yalnızca silme/sistem/şifre/ödeme/dış gönderim onay ister.")
    return ("Windows PowerShell komutu çalıştırır (paket/program kurulumu, python/test çalıştırma, sistem "
            "sorguları). " + onay)


# T6 (spec S5.4): one description for the legacy literal (core/brain_tools.py) and this declaration (golden regen).
_OPEN_TARIF = ("Kurulu herhangi bir uygulamayı adıyla açar (Başlat menüsü, App Paths, PATH ve protokol işleyicilerinden "
               "bulur; liste yok), web URL'ini, protokol adresini (ms-settings:, spotify:) ya da dosya/klasörü "
               "varsayılan programıyla açar ve açılışı yeni pencere/süreçle doğrular. Ad tek bir uygulamaya açıkça "
               "uymuyorsa kurulu adayları döndürür: anlamdan doğrusunu seç ve o TAM adla yeniden çağır, emin değilsen "
               "Eray'a sor. Çalıştırılabilir dosya (.exe, .msi, .bat vb.) bir program çalıştırır. Sonuç "
               "'DOĞRULANAMADI' ise 'açtım' deme. Site/video AÇMAK için bunu kullan (browser_open yalnızca sayfa "
               "içinde tıklama/yazma gerekiyorsa).")
_OPEN_HEDEF = "Uygulama adı, URL, protokol adresi ya da dosya/klasör yolu."


def _open_etki(args: dict) -> str:
    """Effect class of `open_target` from its target (structural: OS executable types; no app list)."""
    from tools.apps import executable_target

    return "komut" if executable_target(str(args.get("target") or "")) else "gezinme"


def _kod_degisiklikleri(args: dict, b) -> str:
    """Executor of `inspect_own_code_changes` (read-only report; bookkeeping goes to Lucy's own state files)."""
    del args, b
    from core.self_awareness import describe_own_code_changes

    rapor = describe_own_code_changes()
    try:   # her run history (how long she was off, test-driver turns): on demand here, not in every turn (audit 2026-12-13)
        from core import self_knowledge

        return rapor + "\n\n" + self_knowledge.run_history()
    except Exception:  # noqa: BLE001 - the code-change report stands without it
        return rapor


ARACLAR = (
    Arac(
        ad='close_app',
        tarif=('Bir uygulamayı ya da pencereyi (Opera, Chrome, Spotify, Not Defteri, oyun vb.) NAZİKÇE kapatır ve '
               'gerçekten kapandığını doğrular. Pencere/uygulama kapatmak için HER ZAMAN bunu kullan; run_powershell '
               'ile Stop-Process/taskkill YAZMA. TEK SEKME kapatmak için KULLANMA (tüm tarayıcı kapanır). Tarayıcının '
               "kapanış onay penceresini (ör. 'sekmeler kapatılsın mı?') araç kendisi geçer; bunun için "
               "see_screen/SendKeys/PowerShell DENEME. Sonuç 'DOĞRULANAMADI' ise 'kapattım' deme."),
        sema={'type': 'object',
              'properties': {'target': {'type': 'string',
                                        'description': 'Uygulama adı ya da pencere başlığından bir parça (ör. '
                                                       "'opera', 'spotify', 'Not Defteri')."},
                             'force': {'type': 'boolean',
                                       'description': 'Nazik kapatma işe yaramazsa zorlamasız taskkill dene (yalnız '
                                                      'Eray açıkça isterse).'}},
              'required': ['target']},
        yurut=_eski('close_app'),
        etki='komut',
        # R3: keeps its own red-line branch (process facts K8/K16/K20).
        olgular=Olgular(hedef="surec"),
        aileler=('uygulama',),
        kanallar=_BEYIN, grup='yerlesik', sira=110,
    ),
    Arac(
        ad='open_target',
        tarif=_OPEN_TARIF,
        sema={'type': 'object',
              'properties': {'target': {'type': 'string', 'description': _OPEN_HEDEF},
                             'browser': {'type': 'string',
                                         'description': "Kullanıcı belirli tarayıcı istediyse: 'opera gx', 'opera', "
                                                        "'edge', 'chrome', 'firefox'. Aksi halde boş bırak; "
                                                        'varsayılan/alışkanlık tarayıcı kullanılır.'}},
              'required': ['target']},
        yurut=_eski('open_target'),
        # T6: args-dependent. Running a program (OS PATHEXT / installer types) is `komut`; an app by name, URL, folder
        # or document stays `gezinme` (reversible visible state). More dangerous than the legacy row wins (effects.of).
        etki=_open_etki, etki_ust='komut',
        aileler=('sekme', 'uygulama'),
        cekirdek=True,
        kanallar=_BEYIN, grup='yerlesik', sira=170,
    ),
    Arac(
        ad='run_powershell',
        tarif=_ps_tarifi,
        sema={'type': 'object',
              'properties': {'command': {'type': 'string', 'description': 'Çalıştırılacak PowerShell komutu.'},
                             'cwd': {'type': 'string', 'description': 'İsteğe bağlı çalışma klasörü.'}},
              'required': ['command']},
        yurut=_eski('run_powershell'),
        etki='komut',
        olgular=Olgular(komut_alani="command", cwd_alani="cwd"),
        aileler=('dosya', 'silme'),
        cekirdek=True,
        kanallar=_BEYIN, grup='yerlesik', sira=210,
    ),
    Arac(
        ad='set_behavior_mode',
        tarif=('Kullanıcının davranış sınırlarını uygular: ekran yorumları, otonom hareket, proaktif sohbet, sessiz '
               "mod ve poz. Kullanıcı 'yorum yapma', 'yürüme', 'yan yat' gibi bir kural söylediğinde çağır."),
        sema={'type': 'object',
              'properties': {'screen_comments': {'type': 'boolean'},
                             'autonomous_movement': {'type': 'boolean'},
                             'proactive_chat': {'type': 'boolean'},
                             'quiet_mode': {'type': 'boolean'},
                             'pose': {'type': 'string',
                                      'enum': ['standing', 'sitting', 'lying_side']}},
              'required': []},
        yurut=_eski('set_behavior_mode'),
        etki='yerel_yazma',
        olgular=Olgular(hedef="lucy_kendi"),
        kanallar=_BEYIN_TAM, grup='otonom', sira=90,   # T9: slot of the dropped run_multistep_plan
    ),
    # CL2 (2026-11-22): new tool, appended after the legacy BUILTIN slots (sira > 300) so the golden prefix stays
    # byte-identical. Replaces the per-turn keyword-gated self-awareness block (ADR-043).
    Arac(
        ad='inspect_own_code_changes',
        tarif=('Kendi kodunu (Lucy\'nin proje dosyaları) okur: son bakıştan bu yana eklenen/değişen/kaldırılan '
               'dosyalar ve fonksiyonlar, daha önce kaydedilen değişiklikler, sürüm ve yetenek envanteri. Yalnız '
               'okur, onaysız. Kendinde neyin değiştiğini, yeni neler yapabildiğini bilmen gerektiğinde kullan.'),
        sema={'type': 'object', 'properties': {}},
        yurut=_kod_degisiklikleri,
        etki='okuma',
        aileler=('oz_kod',),   # reachable: the understanding layer routes "what changed in you" here
        kanallar=_BEYIN | _YASAM, grup='yerlesik', sira=1000, kendi_cikti=True,
    ),
)
