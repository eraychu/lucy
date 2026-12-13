"""Görev Motoru — tek bir istekten çok adımlı işi planlayıp kanıtla bitirme (ADR-041; ADR-019 Task Runner'ın ilk hali).

"Basit bir satranç oyunu yap" gibi bir görevde Lucy: anlar (varsayımını söyler, yalnız sonucu belirgin değiştirecekse
sorar) → yöntemleri karşılaştırıp seçer → doğrulanabilir başarı ölçütleri koyar → adım adım uygular → her adımı ve
sonu YALNIZ doğrulayıcı kanıtıyla kabul eder → takılınca başka yöntemle yeniden planlar → kanıtla bildirir → öğrenir.

Parçalar (her biri tek sorumluluk; yeni iş türü = araç kaydı + doğrulayıcı + tarif, motor değişmez):
    mission.py    görev/adım veri yapısı, durum makinesi, JSON deposu
    workspace.py  çalışma klasörü (Belgeler\\LucyProjeleri), klasör dışı/CORE yolu koruması
    proc.py       süreç çalıştırma (süre sınırı, iptal, süreç ağacını öldürme)
    verify.py     doğrulayıcı kaydı (başarının TEK kaynağı)
    env_probe.py  ortam bilgisi (Python, paketler, VS Code, klasörler)
    planner.py    plan üretimi (`mission_planner` rolü; şema denetimli JSON)
    scan.py       çalıştırılacak kodun statik risk taraması
    ws_tools.py   proje araçları (yaz/oku/düzenle/listele/çalıştır/editörde aç)
    step_runner.py adım başına araç döngüsü
    engine.py     yönetici: planla → yürüt → doğrula → yeniden planla → bildir
    voice.py      neyin ne zaman söyleneceği (kilometre taşları)

Bayrak `task_engine.enabled` (varsayılan KAPALI; G-SEC: yalnız ortamdan açılır): canlı yol YALNIZ `hooks.py`'den girer
(Step 5 T9 — `hooks.ensure` bayrak kapalıyken motor kurmaz; `start_background_task` eski arka plan yoluna gider).
    hooks.py      canlı bağlantı: tek motor, Eray'ın görevi + iş defteri, `kontrol`, netleştirme → pending, Q2

Adım 4 Görev 9 (`kirmizi_cizgi.v1`, varsayılan KAPALI): kapı tek kırmızı çizgi kararından (`core.redline.red_line`;
beyinle aynı otorite) — RUN/R2 soruları yok, yalnız iki çizgi sorulur; kapalıyken eski RUN/R2 yolu birebir.
"""
from __future__ import annotations


def enabled() -> bool:
    try:
        from core import config

        return bool(config.get("task_engine.enabled"))
    except ImportError:
        return False


def tek_karar() -> bool:
    """`kirmizi_cizgi.v1`: görev motoru kapısı tek kırmızı çizgi kararından (Görev 9); kapalıyken eski RUN/R2 yolu."""
    try:
        from core import config

        return bool(config.get("kirmizi_cizgi.v1"))
    except (ImportError, KeyError, ValueError):
        return False
