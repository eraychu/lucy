"""Yaşam simülasyonu (Y1 Task 0, ADR-058): Lucy'nin kendiliğinden davranışını sahte saatle, tohumlu ölçer.

Konuşma, gezinme, düşünme ve kıpırdanma sıklığı istatistiksel bir iç durumdur; Y1'in ölçütleri bugünün (hakemsiz)
taban çizgisine göre yazılır. Bu araç gerçek `initiative`, `urges`, `presence`, `voice_gate`, `soul/mood` (geçici
dosyada) ile çalışır; dünya (Eray'ın penceresi, girdisi, sohbeti, ekrandaki sahneler) senaryodan gelir. Ses, LLM, ağ,
masaüstü yoktur: söz VoiceGate'ten sahte üretim/teslimle geçer, beden kabuğu her isteği kabul eder.

Veri yalıtımı (KAPALI-GÜVENLİ): bu modül içe aktarılırken depoların ortam değişkenleri geçici bir klasöre yazılır
(`config.settings` `.env`'i `override=True` ile yüklediği için ondan SONRA); her koşudan önce `will`, `rapport`,
`commitments`, `mood`, `state_manager`, `absence` (ve varsa `life`) depolarının geçici klasörde olduğu doğrulanır;
değilse koşu başlamaz (`YalitimHatasi`). Gerçek `data/` dosyalarına dokunulmaz.

Kullanım:
    python -m tools.life_sim                       # hizli yapılandırma, özet yazdırır
    python -m tools.life_sim --tam                 # tam yapılandırma (uzun)
    python -m tools.life_sim --taban               # hizli + tam → tests/data/life_sim_taban.json
"""
from __future__ import annotations

import argparse
import contextlib
import json
import math
import os
import random
import socket
import statistics
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# .env önce yüklenir (override=True): yalıtım değişkenleri ondan SONRA yazılmalı.
import config.settings  # noqa: E402,F401

TMP = Path(os.environ.get("JARVIS_LIFE_SIM_TMP") or tempfile.mkdtemp(prefix="life_sim_"))
TMP.mkdir(parents=True, exist_ok=True)
_ENV = {
    "JARVIS_LIFE_FILE": "life.json",
    "JARVIS_WILL_FILE": "will.json",
    "JARVIS_RAPPORT_FILE": "rapport.json",
    "JARVIS_COMMITMENTS_FILE": "commitments.json",
    "JARVIS_ABSENCE_FILE": "absence.json",
    "JARVIS_ACTIVITY_FILE": "activity.json",
    "JARVIS_LUCY_STATE_FILE": "lucy_state.json",
}
for _k, _v in _ENV.items():
    os.environ[_k] = str(TMP / _v)
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))

SENARYOLAR = ("bosta", "lucy_ile", "kod", "oyun", "video", "anlatim", "kus", "yok", "eray_konusuyor", "gorusme",
              "ritim")
# C5 V1 (watching-together body): the `video` world plus a fake two-monitor geometry and a fake shell that puts her on
# the seat `body/destinations` scores. Not in SENARYOLAR (the Y1 baseline file has no row for it).
IZLE_SENARYOLARI = ("video_together",)
# Söz niyeti → özet anahtarı (VoiceGate niyetleri; kanal adlarıyla).
_NIYET_ANAHTAR = {"watch": "yorum", "narration": "anlatim", "inner_monologue": "ic_ses", "callout": "seslenme",
                  "proposal": "oneri", "jealousy": "kiskanclik"}
# Yapılandırmalar (mühendislik: koşu süresi). `hizli` test süresi < 150 sn içindir (D16); `tam` yalnız bu araçta.
YAPILANDIRMA = {
    "hizli": {"tohumlar": 4, "dakika": 60.0, "adim_sn": 5.0, "ritim_gun": 2, "ritim_adim_sn": 30.0},
    "tam": {"tohumlar": 8, "dakika": 120.0, "adim_sn": 5.0, "ritim_gun": 3, "ritim_adim_sn": 30.0},
}
TABAN = ROOT / "tests" / "data" / "life_sim_taban.json"
_BASLANGIC = (2026, 11, 2)   # sahte takvim: yerel saatle bu günün 00:00'ı (ritim) / 14:00'ı (diğerleri)


class YalitimHatasi(RuntimeError):
    """Bir depo geçici klasör dışını gösteriyor: koşu başlamaz (gerçek veri korunur)."""


class AgCagrisi(RuntimeError):
    """Simülasyonda ağ / model / görme çağrısı denendi."""


# ---------------------------------------------------------------- yalıtım
def _under_tmp(p) -> bool:
    try:
        Path(p).resolve().relative_to(TMP.resolve())
        return True
    except (ValueError, OSError, TypeError):
        return False


def depo_yollari() -> dict:
    """Simülasyonun dokunabileceği depoların çözülmüş yolları (`life` henüz yoksa listede değildir)."""
    from core import state_manager
    from core.mind import commitments, rapport, will
    from core.presence import absence
    from soul import mood

    out = {"will": will.STORE, "rapport": rapport.STORE, "commitments": commitments.STORE, "mood": mood.MOOD_PATH,
           "lucy_state": state_manager.STATE_PATH, "absence": absence._store()}
    try:
        from core.mind import life

        out["life"] = getattr(life, "STORE", None) or Path(os.environ["JARVIS_LIFE_FILE"])
    except ImportError:
        pass
    return out


def yalitim_denetle() -> dict:
    """Her depo geçici klasörde mi? Değilse `YalitimHatasi` (koşu başlamaz)."""
    from soul import mood

    if not _under_tmp(mood.MOOD_PATH):
        # Ruh halinin ortam değişkeni yok: yol burada geçici klasöre çevrilir. Gerçek yola yazılmayı bekleyen bir durum
        # varsa yazılmaz, atılır (kapalı-güvenli).
        with mood._WRITE_LOCK:
            mood._PENDING = None
        mood.MOOD_PATH = TMP / "mood.json"
    yollar = depo_yollari()
    kotu = {k: str(v) for k, v in yollar.items() if not _under_tmp(v)}
    if kotu:
        raise YalitimHatasi(f"depo geçici klasör dışında, simülasyon durdu: {kotu}")
    return yollar


def veri_damgasi() -> dict:
    """Gerçek `data/*.json` dosyalarının değişim zamanları (koşu öncesi/sonrası karşılaştırma için)."""
    d = ROOT / "data"
    return {p.name: p.stat().st_mtime_ns for p in sorted(d.glob("*.json"))} if d.is_dir() else {}


# ---------------------------------------------------------------- dünya
class Dunya:
    """Senaryonun o anki dünyası: Eray'ın penceresi, girdisi, sesi, sohbeti, ekrandaki sahneler."""

    def __init__(self, ad: str, rng: random.Random):
        self.ad, self.rng = ad, rng
        self.title, self.full, self.audio = "", False, 0.0
        self.idle = 0.0
        self.dokunma_ort: float | None = 20.0   # Eray'ın girdi aralığının ortalaması (sn); None = dokunmuyor
        self.sohbet_ort: float | None = None    # Eray'ın Lucy'ye söz aralığı ortalaması (sn)
        self.sahne_ort: float | None = None     # yeni sahne aralığı (izleme döngüsü)
        self.ilginc_ort: float | None = None    # Omni'nin ilginç an aralığı
        self.ekran_ort: float | None = None     # Ekran Durumu sayfa değişimi aralığı (anlatım)
        self.zemin_sabit = ""                   # "eray": Eray hep konuşuyor
        self.bos_monitor = False
        self.sira = ""                          # sohbet sırası: "eray" → "lucy" → "bos"

    def kur(self, ad: str) -> None:
        """Etkinlik dünyası (ritim gün içinde değiştirir)."""
        self.zemin_sabit, self.sohbet_ort, self.sahne_ort, self.ilginc_ort, self.ekran_ort = "", None, None, None, None
        self.full, self.audio, self.bos_monitor, self.dokunma_ort = False, 0.0, False, 20.0
        if ad == "bosta":
            self.title, self.dokunma_ort, self.bos_monitor = "Masaüstü", 240.0, True
        elif ad == "lucy_ile":
            self.title, self.dokunma_ort, self.sohbet_ort, self.bos_monitor = "Masaüstü", 30.0, 45.0, True
        elif ad == "kod":
            self.title, self.dokunma_ort = "life.py - Jarvis - Visual Studio Code", 6.0
        elif ad == "oyun":
            self.title, self.full, self.audio, self.dokunma_ort = "VALORANT", True, 0.05, 1.0
        elif ad in ("video", "anlatim"):
            self.title, self.audio, self.dokunma_ort = "Kedi belgeseli - YouTube - Google Chrome", 0.03, 150.0
            self.sahne_ort, self.ilginc_ort = 15.0, 120.0
            if ad == "anlatim":
                self.ekran_ort = 40.0
        elif ad == "kus":
            self.title, self.dokunma_ort = "Haberler - Google Chrome", 20.0
        elif ad == "yok":
            self.title, self.dokunma_ort = "Masaüstü", None
            self.idle = max(self.idle, 600.0)
        elif ad == "eray_konusuyor":
            self.title, self.dokunma_ort, self.zemin_sabit = "Masaüstü", 30.0, "eray"
        elif ad == "gorusme":
            self.title, self.audio, self.dokunma_ort = "Zoom Meeting", 0.03, 30.0
        else:
            raise ValueError(f"bilinmeyen dünya: {ad}")

    def olur(self, ort: float | None, dt: float) -> bool:
        """Ortalama aralığı `ort` olan Poisson olayı bu adımda oldu mu? (dünyanın zarı; Lucy'nin değil)"""
        return bool(ort) and self.rng.random() < 1.0 - math.exp(-dt / float(ort))


def _ritim_dunyasi(saat: int) -> str:
    """Eray'ın günü (ritim senaryosu): 09–12 kod, 21–24 oyun, 00–09 yok (uyku), geri kalanı boşta."""
    if 9 <= saat < 12:
        return "kod"
    if saat >= 21:
        return "oyun"
    if saat < 9:
        return "yok"
    return "bosta"


# ---------------------------------------------------------------- sahte yan etkiler
_HECELER = ("ka", "le", "mi", "ro", "su", "ta", "ne", "bi", "do", "ya", "zu", "fe", "gö", "çi", "şa", "pa", "lu", "ve")


def _cumle(rng: random.Random) -> str:
    """Tekrar bekçisine takılmayan anlamsız tohumlu cümle (sözün içeriği ölçülmez)."""
    return " ".join("".join(rng.choice(_HECELER) for _ in range(3)) for _ in range(6)) + "."


@contextlib.contextmanager
def _ag_bekcisi(sayac: list):
    """LLM, görme ve soket çağrıları sayılır ve hata verir (simülasyon ağa çıkmaz)."""
    def _yasak(ad: str) -> Callable:
        def _f(*_a, **_k):
            sayac.append(ad)
            raise AgCagrisi(ad)
        return _f

    with contextlib.ExitStack() as st:
        st.enter_context(patch.object(socket.socket, "connect", _yasak("socket.connect")))
        st.enter_context(patch.object(socket, "create_connection", _yasak("socket.create_connection")))
        try:
            from core import llm_gateway

            st.enter_context(patch.object(llm_gateway, "create", _yasak("llm_gateway.create")))
        except ImportError:
            pass
        try:
            from tools import vision

            for ad in [a for a in dir(vision) if a.startswith("analyze")]:
                if callable(getattr(vision, ad)):
                    st.enter_context(patch.object(vision, ad, _yasak(f"vision.{ad}")))
        except ImportError:
            pass
        yield


def _taze_durum(tohum: int) -> None:
    """Modüllerin RAM durumu ve tohumları (ct1 yalıtım kümesi)."""
    from core import posture
    from core.mind import autonomy, commitments, initiative, private_voice, rapport, repeat_guard, urges, will
    from core import inner_monologue, narration
    from soul import mood

    initiative.reset_for_tests(load=False)          # presence da sıfırlanır
    initiative._RNG.seed(f"life_sim:initiative:{tohum}")
    urges.reset_for_tests()
    urges.set_seed_for_tests("life_sim")            # günlük kayma sabit; zar tohuma göre
    urges._RNG.seed(f"life_sim:urges:{tohum}")
    rapport.reset_for_tests(str(TMP / "rapport.json"))
    commitments.reset_for_tests(str(TMP / "commitments.json"))
    will.reset_for_tests(str(TMP / "will.json"))
    private_voice.reset_for_tests()
    autonomy.reset_for_tests()
    posture.reset_machine()
    from core.mind import body_fiils

    body_fiils.reset_for_tests()
    repeat_guard._GUARD = repeat_guard.RepeatGuard()
    inner_monologue._RNG.seed(f"life_sim:inner:{tohum}")
    narration._STATE.update(kip="", note="", origin="", anchor="", stopped_at=0.0)
    mood.flush()
    mood.MOOD_PATH = TMP / "mood.json"
    mood.reset()
    try:
        from core.mind import life

        if hasattr(life, "reset_for_tests"):
            # `life.reset_for_tests` keeps the file: without this every run would inherit the likings, satiation and
            # rhythm of the runs before it (same seed, different decisions; `--taban` would bake that in).
            if (ROOT / "data").resolve() not in (TMP.resolve(), *TMP.resolve().parents):
                for eski in TMP.glob("life.json*"):
                    eski.unlink()
            life.reset_for_tests(str(TMP / "life.json"))
    except ImportError:
        pass
    try:
        from core.mind import arbiter

        if hasattr(arbiter, "reset_for_tests"):
            arbiter.reset_for_tests()
        arbiter._RNG.seed(f"life_sim:arbiter:{tohum}")   # the decision dice vary per seed like the others
    except ImportError:
        pass


def _yerel_baslangic(saat: int) -> float:
    y, m, d = _BASLANGIC
    return time.mktime((y, m, d, saat, 0, 0, 0, 0, -1))


# ---------------------------------------------------------------- koşu
def run(senaryo: str, tohum: int, dakika: float = 60.0, adim_sn: float = 5.0, gun: int = 1) -> dict:
    """Bir senaryoyu sahte saatle koşar (`dakika × gun` dakika, `adim_sn` adımla `initiative.tick`).

    Döner: `{"soz": [(t, niyet)], "gezinme": [t], "dusunce": [t], "kipirti": [t], "hatirlama": [t],
    "kararlar": [dict], "el": [t], "hic": int, "istek_yasam": int, "ag": [ad], "saat": float, "senaryo", "tohum"}`
    (t = başlangıçtan saniye; `kararlar`/`hic` hakem yokken boş/0)."""
    if senaryo not in SENARYOLAR and senaryo not in IZLE_SENARYOLARI:
        raise ValueError(f"bilinmeyen senaryo: {senaryo}")
    dunya = "video" if senaryo in IZLE_SENARYOLARI else senaryo
    yalitim_denetle()
    from core import bus, narration, presence, state_manager
    from core import inner_monologue as im
    from core.mind import autonomy, body_urge, initiative as I, private_voice, urges, voice_gate, will
    from core.presence import absence
    from soul import mood

    dunya_rng = random.Random(f"life_sim:dunya:{senaryo}:{tohum}")
    soz_rng = random.Random(f"life_sim:soz:{tohum}")
    w = Dunya(dunya, dunya_rng)
    t0 = _yerel_baslangic(0 if senaryo == "ritim" else 14)
    clock = [t0]
    out: dict = {"senaryo": senaryo, "tohum": tohum, "soz": [], "gezinme": [], "dusunce": [], "kipirti": [],
                 "hatirlama": [], "kararlar": [], "el": [], "hic": 0, "istek_yasam": 0, "ag": []}

    def rel() -> float:
        return round(clock[0] - t0, 3)

    def _deliver_for(niyet: str):
        def _deliver(_line: str) -> bool:
            out["soz"].append((rel(), niyet))
            return True
        return _deliver

    def _say(niyet: str) -> bool:
        res = voice_gate.say(niyet, lambda _avoid: _cumle(soz_rng), _deliver_for(niyet))
        return bool(res.spoken)

    def f_speak(intent: str = "inner_monologue", extra: str = "") -> bool:
        chosen = private_voice.strongest_unspoken() if intent == "inner_monologue" else None
        ok = _say(intent)
        if ok and chosen:
            private_voice.mark_spoken(str(chosen["id"]))
        return ok

    def f_think(neden: str = "", novelty: float = 1.0) -> str:
        if not im._wants_to_think(novelty):
            return ""
        guc = im._thought_strength()
        metin = _cumle(soz_rng)
        private_voice.note_thought(metin, "dusunce", guc)
        I.feed_event("ic_ses", "dusunce", scale=guc, reason=f"düşünce: {neden[:40]}")
        out["dusunce"].append(rel())
        return metin

    def f_roam(hedef=None) -> bool:
        out["gezinme"].append(rel())
        return True

    def f_fidget(*_a, **_k) -> bool:
        out["kipirti"].append(rel())
        return True

    def f_recall(*_a, **_k) -> bool:
        out["hatirlama"].append(rel())
        return True

    def f_anlat(_screen_version=None) -> bool:   # narration._attempt yerine: aynı VoiceGate kapısı
        return narration.narrating() and _say("narration")

    def f_start(*_a, **_k):   # G-SEC: özerklik kapalı; hiçbir iş başlamaz, deneme sayılır
        out["el"].append(rel())
        return None

    real_desire = will.desire

    def f_desire(*a, **k):
        if str(k.get("kaynak") or (a[2] if len(a) > 2 else "")) == "yasam":
            out["istek_yasam"] += 1
        return real_desire(*a, **k)

    real_localtime = time.localtime

    def f_localtime(secs=None):
        return real_localtime(clock[0] if secs is None else secs)

    karar_konu = getattr(bus, "YASAM_KARAR", None)

    def f_karar(**p) -> None:
        out["kararlar"].append(dict(p))
        if str(p.get("tur") or "") == "hic":
            out["hic"] += 1

    with contextlib.ExitStack() as st:
        st.enter_context(_ag_bekcisi(out["ag"]))
        st.enter_context(patch.object(time, "time", lambda: clock[0]))
        st.enter_context(patch.object(time, "localtime", f_localtime))
        st.enter_context(patch.object(I, "_foreground", lambda: (w.title, w.full)))
        st.enter_context(patch.object(I, "_idle_seconds", lambda: w.idle))
        st.enter_context(patch.object(I, "_audio_level", lambda: w.audio))
        st.enter_context(patch.object(body_urge, "empty_monitor", lambda: w.bos_monitor))
        st.enter_context(patch.object(state_manager, "can", lambda action, now=None: True))
        st.enter_context(patch.object(narration, "_attempt", f_anlat))
        st.enter_context(patch.object(autonomy, "enabled", lambda: False))
        st.enter_context(patch.object(autonomy, "start", f_start))
        st.enter_context(patch.object(will, "desire", f_desire))
        st.enter_context(patch.object(absence, "_enabled", lambda: False))
        _taze_durum(tohum)
        # `field(default_factory=time.time)` gerçek saati sınıf tanımında yakalar (yama ona ulaşmaz): sahte saate çek.
        I._S.last_engagement = clock[0]
        presence._M.since = clock[0]
        yalitim_denetle()
        I.register(speak=f_speak, think=f_think, roam=f_roam, jest=f_fidget, audible=lambda: False,
                   recall=f_recall)
        beden = _izle_beden_kur(st, tohum) if senaryo in IZLE_SENARYOLARI else None
        if karar_konu:
            bus.subscribe(karar_konu, f_karar, module="life_sim")
        try:
            _kos(dunya, w, clock, t0, dakika, adim_sn, gun, out, mood, I, presence, narration, urges)
            if beden is not None:
                out["izle"] = _izle_sonu(beden)
        finally:
            if karar_konu:
                bus.unsubscribe(karar_konu, f_karar)
            mood.flush()
            I.reset_for_tests(load=False)
    out["saat"] = (clock[0] - t0) / 3600.0
    return out


def _kos(senaryo, w, clock, t0, dakika, adim_sn, gun, out, mood, I, presence, narration, urges) -> None:
    from core.mind import private_voice

    kurulu = ""
    if senaryo != "ritim":
        w.kur(senaryo)
        kurulu = senaryo
    if senaryo == "anlatim":
        # Anlatım kipi açık (Lucy kendisi açtı; rica yazılmaz): `narration.start`'ın kip durumu ve ilk istek beslemesi.
        narration._STATE.update(kip="anlatim", origin="self", anchor="", started_at=clock[0], stopped_at=0.0,
                                gen=int(narration._STATE.get("gen") or 0) + 1)
        I.feed_event("anlatim", "anlatim_istegi", reason="anlatmak istedim")
    if senaryo == "kus":
        # Eray kırıcı konuştu (Anlama'nın tutumu: hakaret); Lucy küs, içinde kırgın bir düşünce var.
        for _ in range(2):
            I.note_user_chat()
            mood.on_user_message("...", signals=[{"tur": "hakaret", "siddet": 0.9}])
        guc = 0.8
        private_voice.note_thought("Eray bana kırıcı bir şey söyledi.", "dusunce", guc)
        I.feed_event("ic_ses", "dusunce", scale=guc, reason="kırgın düşünce")
        out["kus_bas"] = mood.label()
    adimlar = int(round(float(dakika) * float(gun) * 60.0 / float(adim_sn)))
    dt = float(adim_sn)
    for _ in range(adimlar):
        clock[0] += dt
        if senaryo == "ritim":
            yeni = _ritim_dunyasi(time.localtime(clock[0]).tm_hour)
            if yeni != kurulu:
                w.kur(yeni)
                kurulu = yeni
        _dunya_adimi(w, dt, I, presence, narration, urges)
        I.tick()


def _izle_beden_kur(st, tohum: int) -> dict:
    """C5 V1: the watched picture (odd seeds fullscreen on the left monitor, even seeds a player window), the body
    verbs' shell (seat scored by `body/destinations`, posture through the real machine) and the watch target."""
    from body import destinations
    from core import posture
    from core.mind import body_fiils

    rng = random.Random(f"life_sim:beden:{tohum}")
    mons = [{"ad": "ana monitör", "geom": (0, 0, 1920, 1032)}, {"ad": "monitör 2", "geom": (1920, 0, 1920, 1032)}]
    tam = tohum % 2 == 1
    if tam:
        rect = (0, 0, 1920, 1080)
    else:
        gw, gh = rng.randint(800, 1300), rng.randint(450, 650)
        sol, ust = rng.randint(0, 1920 - gw), rng.randint(250, 1032 - gh - 20)
        rect = (sol, ust, sol + gw, ust + gh)
    pencereler = [{"hwnd": 7, "left": rect[0], "top": rect[1], "right": rect[2], "bottom": rect[3], "active": True}]
    pet = {"x": rng.choice((200, 2600)), "w": 300, "h": 450}
    yer: dict = {"rect": rect, "tam": tam, "koltuk": None, "komut": [], "mons": mons, "pet": pet}

    def komut(cmd: dict) -> bool:
        op = str(cmd.get("op") or "")
        yer["komut"].append(op if op != "izle_yer" else f"izle_yer:{cmd.get('kip')}")
        if op == "pose":
            posture.gate(str(cmd.get("pose") or "standing"), "self", "life_sim")
            return True
        if op != "izle_yer":
            return False
        istek = str(cmd.get("istek") or "")
        seats = destinations.watch_seats(rect, mons, pencereler, pet, kip=str(cmd.get("kip")),
                                         fullscreen=cmd.get("fullscreen"),
                                         sevgi=float(0.5 if cmd.get("sevgi") is None else cmd.get("sevgi")),
                                         yorgunluk=float(cmd.get("yorgunluk") or 0.0))
        pick = destinations.pick_seat(seats, rng)
        if pick is None:
            body_fiils.note_yer(istek, "yer_yok")
            return True
        pet["x"] = int(pick["x"]) - pet["w"] // 2
        yer["koltuk"] = pick
        body_fiils.note_yer(istek, "yola_cikti", pick)
        if pick["tur"] == "kenar":
            posture.gate("ledge_sitting", "self", "life_sim")     # the seat's posture event proves the arrival
        else:
            if pick["otur"]:
                posture.gate("sitting", "self", "life_sim")
            body_fiils.note_yer(istek, "vardi", pick)
        return True

    st.enter_context(patch.object(body_fiils, "_komut", komut))
    st.enter_context(patch.object(body_fiils, "_izlenen", lambda: {
        "rect": rect, "monitor": "ana monitör", "etkinlik": body_fiils.VARSAYILAN_ETKINLIK, "fullscreen": None,
        "kaynak": "izle"}))
    body_fiils.sync()   # the watch begins: a body decision moment
    return yer


def _izle_sonu(yer: dict) -> dict:
    """Where the body ended: near / on the picture (gap ≤ her height) and covering it or not."""
    from core import posture

    k = yer["koltuk"] or {}
    return {"tam": yer["tam"], "tur": k.get("tur"), "kendi": bool(k.get("kendi")), "ortme": float(k.get("ortme") or 0),
            "gorus": float(k.get("gorus") or 0), "yakin": bool(k) and float(k.get("gorus") or 0) >= 0.5,
            "durus": posture.current(), "komut": list(yer["komut"])}


def _dunya_adimi(w: Dunya, dt: float, I, presence, narration, urges) -> None:
    """Dünyanın bir adımı: girdi, sohbet sırası, zemin, ekrandaki sahneler (Lucy'nin tick'inden önce)."""
    if w.dokunma_ort is not None and w.olur(w.dokunma_ort, dt):
        w.idle = 0.0
    else:
        w.idle += dt
    if w.zemin_sabit:
        I.floor_input(holder=w.zemin_sabit, turn=w.zemin_sabit if w.olur(10.0, dt) else None)
        presence.note_voice()
    elif w.sira == "eray":
        I.floor_input(holder="lucy", turn="lucy")   # Lucy'nin cevap sırası
        w.sira = "lucy"
    elif w.sira == "lucy":
        I.floor_input(holder="bos")
        w.sira = ""
    elif w.olur(w.sohbet_ort, dt):
        I.floor_input(holder="eray", turn="eray")
        I.note_user_chat()
        presence.note_voice()
        w.sira = "eray"
    if w.olur(w.ilginc_ort, dt):
        # Omni'nin ilginç anı (perception/attention): dürtüyü besler, ön kontrol, sahte VLM, sonra söz kapısı.
        I.note_interest(0.6 + 0.4 * w.rng.random(), ("sahne",))
        ok, _why = I.allows_speech("watch")
        if ok:
            if w.rng.random() < 0.4:
                I.note_spoken("watch", "silent")   # VLM sıradan dedi
            else:
                _sahte_say(w)("watch")
    if w.olur(w.sahne_ort, dt):
        # İzleme döngüsünün yeni sahnesi (core/watch_react, Omni dışı): fark² ya da ses patlaması kadar besler.
        d, spike = w.rng.random(), w.rng.random() < 0.1
        if narration.narrating():
            narration.on_scene(scene="sahne", diff=d, spike=spike)
        else:
            I.feed_event("yorum", "sahne", scale=max(d * d, 1.0 if spike else 0.0), reason="sahne")
            _sahte_say(w)("watch")
    if w.olur(w.ekran_ort, dt):
        narration._on_screen_state(kind="page_changed", page_title="sayfa")


def _sahte_say(w: Dunya) -> Callable[[str], bool]:
    """Kayıtlı `speak` geri çağrısıyla aynı VoiceGate kapısı (izleme yorumu tick dışından gelir)."""
    from core.mind import initiative as I

    def _f(niyet: str) -> bool:
        with I._LOCK:
            fn = I._S.callbacks.get("speak")
        return bool(fn(niyet, "")) if fn is not None else False
    return _f


# ---------------------------------------------------------------- tarama + özet
def sweep(senaryo: str, tohumlar=range(8), **kw) -> list[dict]:
    return [run(senaryo, int(s), **kw) for s in tohumlar]


def _oran(xs: list, saat: float) -> float:
    return len(xs) / saat if saat > 0 else 0.0


def ozet(sonuclar: list[dict]) -> dict:
    """Senaryo başına tohum ortalamaları (saatte): söz, gezinme, düşünce, kıpırdanma ve niyet bazında söz."""
    gruplar: dict[str, list[dict]] = {}
    for r in sonuclar:
        gruplar.setdefault(r["senaryo"], []).append(r)
    out = {}
    for ad, rs in gruplar.items():
        def ort(f) -> float:
            return round(statistics.mean(f(r) for r in rs), 4)
        satir = {
            "n": len(rs),
            "soz_sa": ort(lambda r: _oran(r["soz"], r["saat"])),
            "gezinme_sa": ort(lambda r: _oran(r["gezinme"], r["saat"])),
            "dusunce_sa": ort(lambda r: _oran(r["dusunce"], r["saat"])),
            "kipirti_sa": ort(lambda r: _oran(r["kipirti"], r["saat"])),
            "el_sa": ort(lambda r: _oran(r["el"], r["saat"])),
            "hic_sa": ort(lambda r: r["hic"] / r["saat"] if r["saat"] else 0.0),
        }
        for niyet, anahtar in _NIYET_ANAHTAR.items():
            satir[f"{anahtar}_sa"] = ort(lambda r, n=niyet: _oran([x for x in r["soz"] if x[1] == n], r["saat"]))
        out[ad] = satir
    return out


def kos_yapilandirma(ad: str = "hizli", senaryolar=SENARYOLAR) -> dict:
    """Bir yapılandırmanın tüm senaryolarını koşar; `{"yapilandirma": {...}, "senaryolar": ozet}`."""
    y = YAPILANDIRMA[ad]
    tohumlar = range(int(y["tohumlar"]))
    sonuclar: list[dict] = []
    for s in senaryolar:
        if s == "ritim":
            sonuclar += sweep(s, tohumlar, dakika=1440.0, adim_sn=float(y["ritim_adim_sn"]), gun=int(y["ritim_gun"]))
        else:
            sonuclar += sweep(s, tohumlar, dakika=float(y["dakika"]), adim_sn=float(y["adim_sn"]))
    ag = sum(len(r["ag"]) for r in sonuclar)
    if ag:
        raise AgCagrisi(f"simülasyonda {ag} ağ çağrısı")
    return {"yapilandirma": dict(y), "senaryolar": ozet(sonuclar)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Lucy yaşam simülasyonu (Y1)")
    ap.add_argument("--tam", action="store_true", help="tam yapılandırma")
    ap.add_argument("--taban", action="store_true", help="hizli + tam koş, tests/data/life_sim_taban.json yaz")
    ap.add_argument("--senaryo", action="append", help="yalnız bu senaryo(lar)")
    a = ap.parse_args(argv)
    once = veri_damgasi()
    senaryolar = tuple(a.senaryo or SENARYOLAR)
    if a.taban:
        veri = {"not": "Y1 Task 0 taban çizgisi: hakemsiz (bugünkü) kod; saatte ortalamalar, tohum ortalaması.",
                "hizli": kos_yapilandirma("hizli", senaryolar), "tam": kos_yapilandirma("tam", senaryolar)}
        TABAN.parent.mkdir(parents=True, exist_ok=True)
        TABAN.write_text(json.dumps(veri, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"yazıldı: {TABAN}")
    else:
        veri = kos_yapilandirma("tam" if a.tam else "hizli", senaryolar)
    print(json.dumps(veri, ensure_ascii=False, indent=1))
    if veri_damgasi() != once:
        print("UYARI: data/*.json değişti", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
