"""Beden dürtüsü — Lucy'nin kendiliğinden hareketinin iç dünyası (CT1 B9; C5 beden diliminin alt kümesi).

Eray (canlı test 1, bulgu 11): ağır iş yokken Lucy iki monitörde de gezinebilir, özellikle bir monitör boşken orada
takılabilir; her zaman etrafta. Gezinme Eray'ın yokluğuna ya da bir tetiğe bağlı değildir: `hareket` dürtüsü
(`core/mind/urges`, sessiz kanal — zemine tabi değil) sürekli beslenir ve söner; `initiative.tick` her adımda
yuvarlar (ADR-044: saat, kota, sayaç yok; olasılıklı, iç durumdan).

- **Kaynaklar:** sıkılma (`besleme.hareket_sikilma × sıkılma`) ve boş monitör (`besleme.hareket_bos_ekran`: bir
  monitörde görünen pencere yok — gezinecek boş bir alan var). C5: duygu canlılığı, küslük, merak, durgunluk.
- **Alıcılığın parçaları** (`initiative.body_receptivity` birleştirir): görgü (`ic_dunya.hareket.gorgu`, Eray'ın
  etkinliğine göre karakter verisi; oyunda/odaklı işte gezinmek kabadır), dinleme payı (Eray konuşurken düşük) ve
  ağır iş (Lucy bir iş yapıyorsa ya da beyin turu sürüyorsa 0).
Durum tutmaz: dürtünün tek yazarı `urges` (yalnız `initiative` üstünden), son besleme anı `initiative`'de.
"""
from __future__ import annotations

import math

from core.jarvis_log import swallowed as _swallowed

KANAL = "hareket"
KINDS = ("hareket",)   # C5: "jest"


def gorgu(activity: str) -> float:
    """Eray bu etkinlikteyken Lucy'nin ortalıkta dolaşmasının uygunluğu (0..1; persona `ic_dunya.hareket.gorgu`)."""
    from core.mind import urges

    p = urges.params()["hareket"]
    return float(p["gorgu"].get(str(activity or ""), p["varsayilan"]))


def listening_share(holder: str) -> float:
    """Dinleme payı: Eray konuşurken (zemin `eray`) gezinmek onu dinlememek olur → düşük; diğer durumlarda 1."""
    if holder != "eray":
        return 1.0
    from core.mind import urges

    return float(urges.params()["hareket"]["dinleme_payi"])


def heavy_work(floor: dict | None = None) -> str:
    """Lucy ağır bir iş yapıyor mu? Neden ya da "".

    - Görev defterinde süren iş (`commitments.running_id`): Lucy bir araç turunda.
    - Beyin turu: zemin Lucy'de ve bu bir kendiliğinden söz talebi değil → Eray konuştu, Lucy cevap turunda (sohbet
      döngüsü tur başında `lucy`, cevap bitince `bos` yazar). `core/turn/lane` tur durumu iş parçacığına özeldir;
      iş parçacıkları arası tek kanıt bu zemindir."""
    try:
        from core.mind import commitments

        if commitments.running_id():
            return "Lucy bir iş yapıyor"
    except (ImportError, OSError, ValueError, KeyError, TypeError):
        _swallowed()
    if floor is None:
        from core.mind import urges

        floor = urges.floor_state()
    if floor.get("holder") == "lucy" and not floor.get("talep"):
        return "beyin turu sürüyor"
    return ""


def empty_monitor() -> bool:
    """Bir monitör boş mu (görünen pencere yok ya da yalnız masaüstü/Lucy'nin kendi penceresi)? Ekran Durumu'nun
    monitör bilgisinden (tek otorite: `perception/screen_state`); bilinmiyorsa boş sayılmaz."""
    try:
        from perception import screen_state
        from tools import window_state

        return screen_state.empty_monitor_count(window_state.monitor_count()) > 0
    except (ImportError, OSError, ValueError, TypeError, AttributeError):
        _swallowed()
        return False


def source(boredom: float, empty: bool) -> tuple[float, str]:
    """Saniyedeki besleme (iç dünya akışı) ve nedeni."""
    from core.mind import urges

    b = urges.params()["besleme"]
    rate = b["hareket_sikilma"] * max(0.0, min(1.0, float(boredom)))
    why = [f"sıkılma {boredom:.2f}"]
    if empty:
        rate += b["hareket_bos_ekran"]
        why.append("boş monitör")
    return rate, ", ".join(why)


def feed(last: float, now: float, boredom: float, empty: bool) -> float:
    """Sürekli kaynağın [last, now] aralığındaki katkısı (kesin çözüm `s·τ·(1-e^(-Δ/τ))`; dürtü kendi `tau_sn`'siyle
    söner). Katılan miktar döner."""
    from core.mind import urges

    if not last or now <= last:
        return 0.0
    rate, why = source(boredom, empty)
    if rate <= 0.0:
        return 0.0
    tau = float(urges.params()["kanallar"][KANAL]["tau_sn"])
    amount = rate * tau * (1.0 - math.exp(-(now - last) / tau))
    urges.feed(KANAL, amount, why, now=now)
    return amount
