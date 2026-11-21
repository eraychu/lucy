"""Tohumlu duygu benzetim düzeneği (C3 "Duygu", Task 0): küslük ve kırgınlık süresinin ölçüsü.

Küslük süresi istatistiksel bir iç durumdur (günlük kayma, ilişki, onarım); her C3 görevi aynı düzenekten ölçülür.
Ağ yok, LLM yok, gerçek dosyaya dokunmaz:

- saat sahtedir (`time.time` yamalanır; taban 2026-11-20 12:00 yerel — pencere gece yarısını geçmez),
- `mood` / `rapport` / `will` (`JARVIS_WILL_FILE` + modül yolu; C3 ukde olayı) geçici dosyalara yönelir, iş bitince
  eski yollar, env ve bayrak geri yüklenir,
- günlük kayma tohumu `urges.set_seed_for_tests`,
- Eray'ın sözü Anlama'nın çıktısı gibi verilir: `on_user_message(text, signals=[Tutum…])` (kelime yolu değil),
- Lucy'nin cevabı canlıdaki gibi iki olaydır: `on_lucy_reply` + `LUCY_SPOKE` (mood aboneliği `_on_lucy_spoke`).

Gözlem: her adımda mood durumunun KOPYASI o ana kadar söndürülür ve etiketi okunur (o an bir olay gelseydi Lucy ne
hissederdi). Gerçek durum yalnız senaryo olaylarıyla değişir — canlıdaki gibi; gözlem sıklığı sonucu değiştirmez.

Ölçüler (dakika, senaryo başından):
- `kus_bitti_dk`: etiketin "sulk" olmaktan çıkıp pencere sonuna kadar öyle kaldığı ilk an. Hiç küsmediyse 0.0;
  pencere sonunda hâlâ küsse None (= pencereden uzun; karar R2). Etiket temelli: Task 1'in `kus` anahtarı gelince
  `label()` ondan okur, ölçü aynı kalır.
- `kirginlik_bitti_dk`: `grievances.open_list` boşalıp öyle kaldığı ilk an; aynı 0.0 / None kuralı.
- `son_hakaret_dk`: senaryodaki son hakaretin anı (tekrar hakarette süreyi ondan saymak için).

Kullanım:
    python tools/affect_sim.py hakaret                    # 8 tohum, bayrak açık, 240 dk
    python tools/affect_sim.py hakaret --minutes 720 --flag 0
    python tools/affect_sim.py --all                      # bütün senaryolar
"""
from __future__ import annotations

import argparse
import copy
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FLAG_ENV = "JARVIS_CANLILIK_V1"
# Mühendislik: sahte saatin tabanı (gün içi, pencere gece yarısını geçmesin — "bugün" ricası gün dönünce biter).
BASE_TS = time.mktime((2026, 11, 20, 12, 0, 0, 0, 0, -1))
_BOS_DURUM = {"tur": "", "medya": ""}   # rica geçerliliği için ekran durumu: Eray Lucy'yle konuşuyor, iş yok

# Bağ senaryolarının yakınlık değerleri (soul.mood.BOND_STAGES: ≥0.72 özel, ≥0.48 yakın, ≥0.28 arkadaş, altı yeni).
_YAKIN_BAG = 0.85
_YENI_BAG = 0.20


# ---------------------------------------------------------------- senaryo adımları
def _eray(text: str, *tutum: tuple) -> tuple:
    return ("eray", text, tutum)


def _lucy(text: str) -> tuple:
    return ("lucy", text, ())


def _acilis() -> list:
    """Ortak açılış: Eray hakaret eder, Lucy cevap verir; bir dakika sonra Eray konuyu geçiştirir, Lucy yine cevaplar
    (iki gerçek tur — bayrak kapalı yolun `sulk_turns` ölçüsü bu iki cevaptan okunur)."""
    return [
        (0.0, _eray("sen aptalsın", ("hakaret", 0.8))),
        (0.0, _lucy("Bunu söylemen hiç hoş değildi.")),
        (1.0, _eray("neyse")),
        (1.0, _lucy("Peki.")),
    ]


def _senaryo(name: str) -> list:
    """(dakika, adım) listesi. Adım: ("eray", metin, tutumlar) | ("lucy", metin, ()) | ("rica", ...) | ("bag", x)."""
    if name == "hakaret":
        return _acilis()
    if name == "hakaret_samimi_ozur":
        return _acilis() + [(5.0, _eray("özür dilerim, haklısın, kırmak istemedim", ("ozur", 0.9))),
                            (5.0, _lucy("Tamam."))]
    if name == "hakaret_zayif_ozur":
        return _acilis() + [(5.0, _eray("pardon", ("ozur", 0.3))), (5.0, _lucy("Hı hı."))]
    if name == "tekrar_hakaret":
        return _acilis() + [(10.0, _eray("yine mi, beceriksizsin", ("hakaret", 0.8))),
                            (10.0, _lucy("Yine mi başlıyoruz?"))]
    if name == "hakaret_rica":
        # Canlı sıra (mind/turn_control._start_understanding): Anlama'nın davranış değişikliği (rica kabulü) duygudan
        # (on_user_message) ÖNCE uygulanır; aynı söz ricayı küslüğün hız girdisine yazar.
        return _acilis() + [(5.0, ("rica", "kuslik", "azalt", "bana bu kadar küsme")),
                            (5.0, _eray("bana bu kadar küsme")),
                            (5.0, _lucy("Bakarız."))]
    if name == "hakaret_cok_cevap":
        # 50 Lucy cevabı (Eray'dan yeni bir söz yok): cevap sayısı küslüğü değiştirmemeli (ADR-044).
        return _acilis() + [(2.0 + i, _lucy("Hı.")) for i in range(50)]
    if name == "hakaret_sicak_sohbet":
        steps = _acilis()
        for i in range(6):
            at = 5.0 + 10.0 * i
            if i % 2 == 0:
                steps += [(at, _eray("canım benim, seni seviyorum", ("sevgi", 0.7))), (at, _lucy("Hmm."))]
            else:
                steps += [(at, _eray("haha şaka yapıyorum, gülsene", ("saka", 0.6))), (at, _lucy("Komik değil."))]
        return steps
    if name == "yakin_bag":
        return [(0.0, ("bag", _YAKIN_BAG))] + _acilis()
    if name == "yeni_bag":
        return [(0.0, ("bag", _YENI_BAG))] + _acilis()
    raise ValueError(f"bilinmeyen senaryo: {name}")


SCENARIOS = ("hakaret", "hakaret_samimi_ozur", "hakaret_zayif_ozur", "tekrar_hakaret", "hakaret_rica",
             "hakaret_cok_cevap", "hakaret_sicak_sohbet", "yakin_bag", "yeni_bag")


# ---------------------------------------------------------------- yürütme
def _apply(step: tuple, mods: dict, now: float) -> str:
    """Bir senaryo adımını uygula; olay kaydı için kısa ad döndür."""
    mood, rapport, tutum_cls = mods["mood"], mods["rapport"], mods["Tutum"]
    kind = step[0]
    if kind == "eray":
        _k, text, tutum = step
        signals = [tutum_cls(tur=t, siddet=s) for t, s in tutum]
        mood.on_user_message(text, signals=signals)
        return "eray:" + (",".join(f"{t}({s})" for t, s in tutum) or "nötr")
    if kind == "lucy":
        text = step[1]
        mood.on_lucy_reply(text)
        mood._on_lucy_spoke(text=text)   # canlıda LUCY_SPOKE aboneliği; bayrak kapalıysa kendisi yok sayar
        return "lucy:cevap"
    if kind == "rica":
        _k, davranis, yon, metin = step
        rapport.accept(davranis, yon, metin, siddet=0.8, gecerlilik="bugun", current=dict(_BOS_DURUM), now=now)
        return f"rica:{davranis}/{yon}"
    if kind == "bag":
        target = float(step[1])
        mood.note("sim_bag", affinity=target - mood._num(mood._load(), "affinity", 0.55))
        return f"bag:{target:.2f}"
    raise ValueError(f"bilinmeyen adım: {kind}")


def _observe(mood, grievances, now: float) -> tuple[str, bool]:
    """Durumun kopyasını `now`a kadar söndür, etiketi ve açık kırgınlığı oku (gerçek durum değişmez). Kopya kilit
    altında alınır, üzerinde kilitsiz çalışılır (okuma yolu rapport'a gitmez)."""
    with mood._LOCK:
        view = copy.deepcopy(mood._load())
    mood._decay(view, eray=False)
    return mood._label(view, now), bool(grievances.open_list(view, now))


def _new_history(mood, seen: set) -> list:
    out = []
    for h in mood._load().get("history") or []:
        key = (h.get("t"), h.get("w"))
        if key not in seen:
            seen.add(key)
            out.append(str(h.get("w") or ""))
    return out


def _ended_at(series: list, active) -> float | None:
    """Etkin hâlin pencere sonuna kadar bittiği ilk an. Hiç etkin olmadıysa 0.0; sonda hâlâ etkinse None."""
    if not any(active(v) for _dk, v in series):
        return 0.0
    if active(series[-1][1]):
        return None
    end = None
    for dk, v in reversed(series):
        if active(v):
            break
        end = dk
    return end


def run(scenario: str, seed: int, minutes: float = 240, step_sec: float = 10, flag: bool = True) -> dict:
    """Senaryoyu sahte saatle yürüt; küslük/kırgınlık bitiş anlarını ve etiket akışını döndür."""
    steps = sorted(_senaryo(scenario), key=lambda x: x[0])   # sıralama kararlı: aynı dakikadaki sıra korunur
    try:
        import config.settings  # noqa: F401 — .env'i override=True ile yükler; bayrak ortamı ONDAN SONRA yazılır
    except ImportError:
        pass
    from core.mind import rapport, urges, will
    from core.understanding.schema import Tutum
    from soul import mood
    from soul.affect import grievances

    mods = {"mood": mood, "rapport": rapport, "Tutum": Tutum}
    tmp = Path(tempfile.mkdtemp(prefix="affect_sim_"))
    old_flag = os.environ.get(FLAG_ENV)
    old_mood_path = mood.MOOD_PATH
    old_store = rapport.STORE
    old_will, old_will_env = will.STORE, os.environ.get("JARVIS_WILL_FILE")   # C3 Task 6: ukde olayı will'den iner
    old_seed = urges._S.get("seed")
    clock = [BASE_TS]
    etiketler: list = []
    olaylar: list = []
    seri_kus: list = []
    seri_kirgin: list = []
    son_hakaret = None
    try:
        mood.flush()
        os.environ[FLAG_ENV] = "1" if flag else "0"
        urges.set_seed_for_tests(seed)
        with patch.object(time, "time", lambda: clock[0]), \
                patch.object(rapport, "situation", lambda: dict(_BOS_DURUM)):
            rapport.reset_for_tests(str(tmp / "rapport.json"))
            os.environ["JARVIS_WILL_FILE"] = str(tmp / "will.json")
            will.reset_for_tests(str(tmp / "will.json"))
            mood.MOOD_PATH = tmp / "mood.json"
            mood.reset()
            seen: set = set()
            _new_history(mood, seen)
            idx = 0
            total = int(round(float(minutes) * 60.0 / float(step_sec)))
            for k in range(total + 1):
                t_sec = k * float(step_sec)
                while idx < len(steps) and steps[idx][0] * 60.0 <= t_sec:
                    at_dk, step = steps[idx]
                    idx += 1
                    clock[0] = BASE_TS + at_dk * 60.0
                    name = _apply(step, mods, clock[0])
                    if name.startswith("eray:") and "hakaret" in name:
                        son_hakaret = at_dk
                    olaylar.append((round(at_dk, 3), name))
                    olaylar.extend((round(at_dk, 3), "mood:" + w) for w in _new_history(mood, seen))
                clock[0] = BASE_TS + t_sec
                dk = round(t_sec / 60.0, 3)
                lab, acik = _observe(mood, grievances, clock[0])
                if not etiketler or etiketler[-1][1] != lab:
                    etiketler.append((dk, lab))
                seri_kus.append((dk, lab))
                seri_kirgin.append((dk, acik))
            params = urges.params()
            mood.flush()
    finally:
        mood.flush()   # gecikmeli yazıcı geçici dizin silindikten sonra onu yeniden yaratmasın
        mood.MOOD_PATH = old_mood_path
        rapport.reset_for_tests(str(old_store), keep_file=True)
        will.reset_for_tests(str(old_will), keep_file=True)
        if old_will_env is None:
            os.environ.pop("JARVIS_WILL_FILE", None)
        else:
            os.environ["JARVIS_WILL_FILE"] = old_will_env
        urges.set_seed_for_tests(old_seed)
        if old_flag is None:
            os.environ.pop(FLAG_ENV, None)
        else:
            os.environ[FLAG_ENV] = old_flag
        shutil.rmtree(tmp, ignore_errors=True)
    kus_bitti = _ended_at(seri_kus, lambda v: v == "sulk")
    return {
        "senaryo": scenario,
        "tohum": seed,
        "bayrak": bool(flag),
        "pencere_dk": float(minutes),
        "kus_bitti_dk": kus_bitti,
        "kirginlik_bitti_dk": _ended_at(seri_kirgin, bool),
        "son_hakaret_dk": son_hakaret,
        # Tekrar hakarette adil karşılaştırma: küslük süresi SON hakaretten sayılır (None = pencereden uzun).
        "kus_son_hakaretten_dk": (None if kus_bitti is None else
                                  round(max(0.0, kus_bitti - (son_hakaret or 0.0)), 3)),
        "etiketler": etiketler,
        "olaylar": olaylar,
        "parametreler": params,
    }


def sweep(scenario: str, seeds=range(8), **kw) -> list[dict]:
    """Aynı senaryoyu birden çok tohumla yürüt."""
    return [run(scenario, seed, **kw) for seed in seeds]


def medyan(values) -> float:
    """Süre medyanı; None (= pencereden uzun) sonsuz sayılır, sona sıralanır."""
    xs = sorted(float("inf") if v is None else float(v) for v in values)
    if not xs:
        raise ValueError("boş dizi")
    mid = len(xs) // 2
    return xs[mid] if len(xs) % 2 else (xs[mid - 1] + xs[mid]) / 2.0


# ---------------------------------------------------------------- komut satırı
def _fmt(v) -> str:
    return "pencereden uzun" if v is None or v == float("inf") else f"{v:.1f} dk"


def main(argv: list[str] | None = None) -> int:
    os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="affect_sim_logs_"))
    ap = argparse.ArgumentParser(description="Tohumlu duygu benzetimi (küslük / kırgınlık süresi)")
    ap.add_argument("scenario", nargs="?", default="hakaret", choices=SCENARIOS)
    ap.add_argument("--all", action="store_true", help="bütün senaryolar")
    ap.add_argument("--seeds", type=int, default=8)
    ap.add_argument("--minutes", type=float, default=240)
    ap.add_argument("--step", type=float, default=10)
    ap.add_argument("--flag", type=int, default=1, choices=(0, 1))
    args = ap.parse_args(argv)
    for name in (SCENARIOS if args.all else (args.scenario,)):
        rows = sweep(name, seeds=range(args.seeds), minutes=args.minutes, step_sec=args.step, flag=bool(args.flag))
        print(f"\n{name} (bayrak {'açık' if args.flag else 'kapalı'}, {args.minutes:g} dk)")
        for r in rows:
            print(f"  tohum {r['tohum']}: küslük {_fmt(r['kus_bitti_dk'])}, kırgınlık {_fmt(r['kirginlik_bitti_dk'])}"
                  f", etiketler {r['etiketler']}")
        sure = [r["kus_bitti_dk"] for r in rows]
        print(f"  medyan küslük {_fmt(medyan(sure))}"
              f" (son hakaretten {_fmt(medyan(r['kus_son_hakaretten_dk'] for r in rows))})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
