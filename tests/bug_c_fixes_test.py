"""Hata avı C (2026-11-20) düzeltmeleri — algı (Ekran Durumu, görme, dikkat), ricalar, izlerken dinleme.

Her bölüm bir bulguyu (bug-c-findings C1–C12; C5 tests/browser_tabs_test.py'de) yeniden üretir. Ağ ya da işletim
sistemi yan etkisi yok: pencere/ekran/ses/görme çağrıları sahte; rica deposu geçici dosyada.
"""
import io
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
TMP = Path(tempfile.mkdtemp(prefix="bugc_fix_"))
os.environ.setdefault("JARVIS_RAPPORT_FILE", str(TMP / "rapport.json"))

RESULTS: list[str] = []
FAILS: list[str] = []

VID = "Elraenn GTA VI BÖLÜM 2 - YouTube - Opera GX"
CODING = {"tur": "odaklı_iş", "medya": ""}
GAME = {"tur": "oyun", "medya": ""}


def check(cond, msg):
    line = f"[{'PASS' if cond else 'FAIL'}] {msg}"
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def _mons(fg):
    return [("ana monitör", fg), ("diğer monitör", VID)]


# ---------------------------------------------------------------- C1
def c1_focus_change_keeps_page():
    from perception import screen_state as S, screen_vision as V
    from core.mind import voice_gate

    S.reset_for_tests()
    S.update(now=1000.0, fg="main.py - Visual Studio Code", monitors=_mons("main.py - Visual Studio Code"),
             audio_level=0.05)
    pv = S.snapshot().page_version
    ev = S.update(now=1001.0, fg="Claude", monitors=_mons("Claude"), audio_level=0.05)
    check(not S.stale(pv), f"C1: video 2. monitörde aynıyken yalnız odak değişimi sayfayı bayatlatmaz ({ev})")
    check("page_changed" not in ev, f"C1: odak değişimi sayfa değişimi değildir: {ev}")
    check(S.set_visual("Karakter kaçıyor", pv, now=1001.5), "C1: odak değişse de aynı videonun sahnesi yazılır")
    with patch("core.mind.voice_gate._proactive_allowed", return_value=(True, "")):
        res = voice_gate.say("watch", lambda a: "Bu sahne komik.", lambda t: True, screen_version=pv)
    check(res.spoken, f"C1: izleme yorumu odak değişimi yüzünden 'bayat' sayılmaz: {res}")

    S.reset_for_tests()
    V.reset_for_tests()
    looks = []
    spin = "⠂⠄⠆⠇"
    with patch.object(V, "look", side_effect=lambda reason, now=None: looks.append(reason) or True), \
            patch.object(V, "_allowed", return_value=True):
        for i in range(8):
            fg = f"{spin[i % 4]} Claude Code"
            S.update(now=2000.0 + i, fg=fg, monitors=_mons(fg), audio_level=0.05)
            V.tick(now=2000.0 + i + 0.5)
    check(bool(looks), f"C1: başlığı sürekli değişen ön plan penceresi videoya bakmayı engellemez: {looks}")

    pv2 = S.snapshot().page_version
    other = "Komik kedi derlemesi - YouTube - Opera GX"
    ev = S.update(now=2100.0, fg="Claude", monitors=[("ana monitör", "Claude"), ("diğer monitör", other)],
                  audio_level=0.05)
    check(S.stale(pv2) and "page_changed" in ev, f"C1: medya sayfası gerçekten değişince sürüm artar: {ev}")


# ---------------------------------------------------------------- C2
def c2_paused_background_smtc():
    from perception import screen_state as S
    from core.mind import rapport as R

    old = {"title": "YILLARCA BU ANI BEKLEDİK | GTA VI | BÖLÜM 1", "status": "duraklatildi", "app": "Opera GX",
           "at": 3000.0}
    S.reset_for_tests()
    S.update(now=3000.0, fg="Claude", monitors=[("ana monitör", "Gemini - Opera GX"), ("diğer monitör", "Claude")],
             audio_level=0.0, smtc=old)
    m = S.snapshot().medya
    check(m.durum != "duraklatildi" and m.kaynak != "smtc",
          f"C2: görünür medya penceresi yokken arka plandaki duraklatılmış oturum 'ekrandaki medya' sayılmaz: {m}")
    with patch("core.mind.initiative.current_activity", return_value="geziniyor"):
        sit = R.situation()
    check(sit == {"tur": "geziniyor", "medya": ""}, f"C2: durum 'izliyor' değil, gerçek etkinlik: {sit}")

    R.reset_for_tests(str(TMP / "c2.json"))
    with patch("core.mind.initiative.current_activity", return_value="geziniyor"):
        R.accept("konusma", "azalt", "bu iş sürdükçe sus", siddet=0.9, gecerlilik="bu_etkinlik", now=3001.0)
        check(R.active(current=GAME, now=3002.0) == [], "C2: arka plan sekmesine çapalanmayan rica iş değişince biter")

    S.reset_for_tests()
    vlc = "film.mkv - VLC media player"
    ev = S.update(now=3100.0, fg=vlc, monitors=[("ana monitör", vlc)], audio_level=0.05, smtc=dict(old, at=3100.0))
    m = S.snapshot().medya
    check(m.durum == "oynuyor" and "playback_started" in ev,
          f"C2: SMTC'siz oynatıcı sesle oynarken başka uygulamanın duraklatılmış oturumu kazanmaz: {m} {ev}")

    S.reset_for_tests()
    S.update(now=3200.0, fg="Claude", monitors=[("ana monitör", "Claude")], audio_level=0.0,
             smtc={"title": "Şarkı A", "status": "oynuyor", "app": "Spotify", "at": 3200.0})
    check(S.snapshot().medya.durum == "oynuyor", "C2: SMTC 'oynuyor' güvenilir kanıt olarak kalır")


# ---------------------------------------------------------------- C3
def c3_rica_during_chat():
    from perception import screen_state as S
    from core.mind import initiative as I, rapport as R

    S.reset_for_tests()
    R.reset_for_tests(str(TMP / "c3.json"))
    I.reset_for_tests()
    with patch.object(I, "_foreground", return_value=("main.py - Visual Studio Code", False)), \
            patch.object(I, "_idle_seconds", return_value=0.0), patch.object(I, "_audio_level", return_value=0.0):
        check(I.sense().activity == "odaklı_iş", "C3: önce kod yazıyor")
        I.note_user_chat()
        check(I.sense().activity == "lucy_ile", "C3: Lucy'yle konuşurken lucy_ile")
        r = R.accept("konusma", "azalt", "kod yazarken sus", siddet=0.9, gecerlilik="bu_etkinlik", now=1000.0)
    check((r.durum_baglami or {}).get("tur") == "odaklı_iş",
          f"C3: sohbet sırasında verilen rica sohbetten önceki işe çapalanır: {r.durum_baglami}")
    check(bool(R.active(current={"tur": "lucy_ile", "medya": ""}, now=1001.0)), "C3: sohbet sürerken rica sürer")
    check(bool(R.active(current=CODING, now=1100.0)), "C3: aynı iş sürdükçe rica sürer")
    check(R.active(current=GAME, now=1200.0) == [], "C3: başka işe geçince rica biter (kalıcı olmaz)")

    # Daha önce hiçbir iş görülmediyse: ilk gerçek işe çapalanır, o iş değişince biter.
    R.reset_for_tests(str(TMP / "c3b.json"))
    I.reset_for_tests()
    R.accept("konusma", "azalt", "bu iş boyunca sus", siddet=0.9, gecerlilik="bu_etkinlik",
             current={"tur": "lucy_ile", "medya": ""}, now=2000.0)
    check(bool(R.active(current=CODING, now=2100.0)), "C3: ilk görülen iş ricayı bitirmez (ona çapalanır)")
    check(R.active(current=GAME, now=2200.0) == [], "C3: sonra iş değişince biter")
    # No stated duration (belirsiz): no coded ending any more (2026-12-12) — it shows as a hold and she decides.
    R.reset_for_tests(str(TMP / "c3b2.json"))
    R.accept("konusma", "azalt", "sus", siddet=0.9, gecerlilik="belirsiz", current={"tur": "lucy_ile", "medya": ""},
             now=2000.0)
    R.active(current=CODING, now=2100.0)
    check(bool(R.active(current=GAME, now=2200.0)), "C3: süre söylenmediyse (belirsiz) kod bitirmez; Lucy bırakır")

    # Video izlerken Lucy'yle konuşup "bu video boyunca sus" → başka video / iş → biter.
    R.reset_for_tests(str(TMP / "c3c.json"))
    I.reset_for_tests()
    S.reset_for_tests()
    S.update(now=time.time(), fg=VID, monitors=[("ana monitör", VID)], audio_level=0.05)
    with patch.object(I, "_foreground", return_value=(VID, False)), \
            patch.object(I, "_idle_seconds", return_value=0.0), patch.object(I, "_audio_level", return_value=0.0):
        I.sense()
        I.note_user_chat()
        I.sense()
        R.accept("konusma", "azalt", "bu video boyunca sus", siddet=0.9, gecerlilik="bu_etkinlik")
    check(bool(R.active()), "C3: video sürerken rica sürer")
    other = "Komik kedi derlemesi - YouTube - Opera GX"
    S.update(now=time.time(), fg=other, monitors=[("ana monitör", other)], audio_level=0.05)
    check(R.active() == [], "C3: başka videoya geçince 'bu video boyunca' biter")

    # Eski kayıt göçü: "her yerde" (*) kısıtlaması kalıcı söze dönüşmez.
    from core import state_manager as sm
    sm.reset()
    sm.set_restraint({"level": 0.7, "activity": "*", "at": time.time() - 60, "reason": "eski sessiz mod kaydı"})
    R.reset_for_tests(str(TMP / "c3d.json"))
    I.reset_for_tests(load=True)
    with patch.object(R, "situation", return_value={"tur": "odaklı_iş", "medya": ""}):
        I.restraint_level()
    migrated = [x for x in R.all_requests() if x.metin == "eski sessiz mod kaydı"]
    check(bool(migrated) and migrated[0].gecerlilik == "bugun",
          f"C3: göç edilen '*' kısıtlaması somut bir kapsam alır (bugün): {[x.gecerlilik for x in migrated]}")


# ---------------------------------------------------------------- C4
class _Rec:
    def __init__(self, level=0.05, seconds=6.0):
        import numpy as np

        self.level = level
        self._audio = (np.random.RandomState(1).randn(int(16000 * seconds)) * 0.05).astype(np.float32)

    def buffered_seconds(self):
        return 10.0

    def take(self):
        return self._audio.copy()

    def stop(self):
        pass


def _run_worker(rec, until, timeout=6.0):
    from tools import video

    stop = threading.Event()
    video._state.update(started=time.monotonic(), shared=True, chunks=0, speech=0)
    th = threading.Thread(target=video._worker, args=(stop, rec), daemon=True)
    th.start()
    end = time.monotonic() + timeout
    while time.monotonic() < end and not until():
        time.sleep(0.05)
    stop.set()
    th.join(3.0)


def c4_listening_follows_media():
    from perception import screen_state as S
    from tools import video
    from core import activity

    S.reset_for_tests()
    S.update(now=time.time(), fg="Valorant", monitors=[("ana monitör", "Valorant")], audio_level=0.01)
    started = []
    with patch.object(activity, "touch", return_value=False), \
            patch.object(activity, "start", side_effect=lambda *a, **k: started.append(k.get("label"))):
        video._note_audio(_Rec(level=0.01))
        check(started == [], f"C4: ekranda medya yokken (oyun sesi) 'video izliyorum' başlamaz: {started}")
        S.update(now=time.time(), fg=VID, monitors=[("ana monitör", VID)], audio_level=0.05)
        video._note_audio(_Rec(level=0.05))
        check(len(started) == 1, f"C4: medya oynarken izleme etkinliği başlar: {started}")

    from perception import omni_watch
    sent = []
    old_paused = omni_watch._state.get("paused", "")
    omni_watch._state["paused"] = "görüşme"
    try:
        with patch("tools.video_audio.transcribe", side_effect=lambda a: sent.append(len(a)) or "merhaba"), \
                patch.object(activity, "touch", return_value=True), patch.object(activity, "start"), \
                patch.object(activity, "end"):
            _run_worker(_Rec(), until=lambda: bool(sent), timeout=2.5)
    finally:
        omni_watch._state["paused"] = old_paused
    check(sent == [], f"C4: Omni görüşme için durduğunda hoparlör sesi yazıya dökülmez: {sent}")

    # Medya bitince (kısa bekleme sonrası) kendiliğinden başlayan dinleme durur.
    S.reset_for_tests()
    grace = float(getattr(omni_watch, "LISTEN_GRACE_SEC", 30.0))
    stops = []
    t0 = 5000.0
    mons = [("ana monitör", "main.py - Visual Studio Code")]
    old_origin = video._state.get("origin")
    video._state["origin"] = "self"
    try:
        with patch("tools.window_state.visible_by_monitor", return_value=mons), \
                patch.object(S, "smtc_now", return_value=None), \
                patch.object(video, "is_listening", return_value=True), \
                patch.object(video, "stop_listening", side_effect=lambda: stops.append(1) or "ok"):
            omni_watch._update_screen("main.py - Visual Studio Code", now=t0)
            omni_watch._update_screen("main.py - Visual Studio Code", now=t0 + grace / 2)
            check(stops == [], "C4: kısa duraklamada dinleme hemen kesilmez")
            omni_watch._update_screen("main.py - Visual Studio Code", now=t0 + grace + 1.0)
            check(stops == [1], f"C4: medya gidince bekleme sonrası dinleme durur: {stops}")
            video._state["origin"] = "user"
            stops.clear()
            for k in range(3):
                omni_watch._update_screen("main.py - Visual Studio Code", now=t0 + 100.0 + k * grace)
            check(stops == [], "C4: Eray'ın istediği dinleme kendiliğinden kesilmez")
    finally:
        video._state["origin"] = old_origin


# ---------------------------------------------------------------- C6
def c6_collage_only_current_page():
    from PIL import Image
    from perception import screen_state as S, attention as A
    from perception.frame_ring import RING, Frame
    from core import bus
    from tools import vision

    def jpg():
        b = io.BytesIO()
        Image.new("RGB", (64, 36), (10, 10, 10)).save(b, format="JPEG")
        return b.getvalue()

    OLD, NEW = "Eski video - YouTube - Opera", "Yeni video - YouTube - Opera"
    now = time.time()

    class Res:
        parts = {"ses": 0.0}
        score = 0.9
        reasons = ()

    def run(new_frames):
        S.reset_for_tests()
        RING.clear()
        S.update(now=now - 20, fg=OLD, monitors=[("ana monitör", OLD)], audio_level=0.05)
        for i in range(12):
            RING.add(Frame(ts=now - 20 + i, jpeg=jpg(), thumb=b"", dhash=i, title=OLD, diff=0.2))
        S.update(now=now - 8, fg=NEW, monitors=[("ana monitör", NEW)], audio_level=0.05)
        for i in range(new_frames):
            RING.add(Frame(ts=now - 3 + i, jpeg=jpg(), thumb=b"", dhash=100 + i, title=NEW, diff=0.2))
        used, pub = [], []
        with patch.object(vision, "analyze_frame_fast", return_value='{"ne": "kolaj sahnesi", "ilginc": 3}'), \
                patch.object(A, "_transcribe_recent", return_value=""), \
                patch.object(A, "build_collage", side_effect=lambda fr: used.extend(fr) or b"jpeg"), \
                patch.object(bus, "publish", side_effect=lambda topic, **k: pub.append(topic)):
            A._state["busy"] = False
            A._consider(now, Res(), NEW)
        return used, pub

    used, pub = run(2)
    titles = {f.title for f in used}
    check(titles == {NEW}, f"C6: kolaj yalnız şu anki sayfanın karelerinden: {sorted(titles)}")
    used, pub = run(1)
    check(pub == [] and S.snapshot().gorsel is None,
          f"C6: yeni sayfadan yeterli kare yoksa eski sayfanın sahnesi yayınlanmaz: {pub}")
    RING.clear()


# ---------------------------------------------------------------- C7
def c7_grab_window_normalized():
    from perception import screen_vision as V
    from tools import video

    class R:
        left, top, right, bottom = 1920, 0, 2560, 360

    class Raw:
        size = (640, 360)
        bgra = bytes(640 * 360 * 4)

    class Sct:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def grab(self, region):
            return Raw()

    primary = []
    raw_title = "Komik  anlar   derlemesi - YouTube - Opera"
    stored = " ".join(raw_title.split())
    with patch("tools.window_state.list_windows", return_value={111: raw_title}), \
            patch("body.pet_windows.get_window_rect", return_value=R()), \
            patch("mss.mss", return_value=Sct()), patch.object(video, "_mask_own_windows"), \
            patch.object(video, "_grab_screen", side_effect=lambda *a: primary.append(1)):
        img = V.grab_window(stored)
        check(img is not None and primary == [] and img.size == (640, 360),
              f"C7: çift boşluklu başlıklı pencere bulunur (ana monitöre düşülmez): {primary}")
        with patch("tools.window_state.list_windows", return_value={222: "Başka pencere"}):
            img2 = V.grab_window(stored)
        check(img2 is None and primary == [],
              "C7: medya penceresi bulunamazsa bakış yok (ana monitör medya sahnesi diye yazılmaz)")


# ---------------------------------------------------------------- C8
def c8_failed_look_retried():
    from PIL import Image
    from perception import screen_state as S, screen_vision as V

    S.reset_for_tests()
    V.reset_for_tests()
    S.update(now=900.0, fg=VID, monitors=[("ana monitör", VID)], audio_level=0.0)   # bilinmiyor (ses yok)
    with patch.object(V, "grab_window", return_value=Image.new("RGB", (64, 64))), \
            patch("tools.vision.analyze_frame_fast", side_effect=TimeoutError("VLM zaman aşımı")):
        check(not V.look("sayfa değişti", now=902.0), "C8: bakış başarısız")
    snap = S.snapshot()
    check(V.due(902.5, snap, V._STATE, None) == "", "C8: hata sonrası hemen tekrar tekrar bakılmaz")
    check(V.due(902.0 + 600.0, snap, V._STATE, None) == "",
          "C4: başarısız bakış zamanlayıcıyla yeniden denenmez (yeniden bakmak merakın işi)")


# ---------------------------------------------------------------- C9
def c9_rapport_load_safe():
    from core.mind import rapport as R

    path = TMP / "c9.json"
    data = {"ricalar": [{"id": "r1", "metin": "daha çok yorum", "davranis": "yorum", "yon": "artir", "siddet": 0.7,
                         "gecerlilik": "kalici", "yeni_alan": 1}],
            "izlenimler": [{"id": "i1", "metin": "oyunda laf atınca sinirleniyor", "guven": 0.7},
                           {"metin": "eksik alanlı kayıt"}]}
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    R.reset_for_tests(str(path), keep_file=True)
    imps = R.impressions()
    check([i.id for i in imps] == ["i1"], f"C9: bilinmeyen alanlı kayıt okunur, bozuk kayıt tek başına atlanır: {imps}")
    check([r.id for r in R.all_requests()] == ["r1"], "C9: ricalar da okunur")
    R.note_impression("yeni izlenim", now=10.0)
    saved = json.loads(path.read_text(encoding="utf-8"))
    check({i["id"] for i in saved["izlenimler"]} >= {"i1"}, "C9: kayıttan sonra eski izlenim silinmez")
    backups = list(TMP.glob("c9.json.*bak*"))
    check(bool(backups) and any("eksik alanlı kayıt" in b.read_text(encoding="utf-8") for b in backups),
          f"C9: kayıpla okunan dosyanın yedeği alınır: {backups}")

    path2 = TMP / "c9b.json"
    path2.write_text("null", encoding="utf-8")
    R.reset_for_tests(str(path2), keep_file=True)
    try:
        R.active(current=CODING, now=20.0)
        R.accept("yorum", "azalt", "az yorum", current=CODING, now=21.0)
        ok = True
    except Exception as exc:  # noqa: BLE001
        ok = False
        check(False, f"C9: geçersiz dosya istisna fırlatmaz: {exc!r}")
    check(ok and any(b.read_text(encoding="utf-8") == "null" for b in TMP.glob("c9b.json.*bak*")),
          "C9: geçersiz dosya üzerine yazılmadan önce yedeklenir")


# ---------------------------------------------------------------- C10
def c10_track_change_while_playing():
    from perception import screen_state as S

    S.reset_for_tests()
    S.update(now=1.0, fg="Claude", monitors=[("ana monitör", "Claude")], audio_level=0.0,
             smtc={"title": "Şarkı A", "status": "oynuyor", "app": "Spotify", "at": 1.0})
    ev = S.update(now=2.0, fg="Claude", monitors=[("ana monitör", "Claude")], audio_level=0.0,
                  smtc={"title": "Şarkı B", "status": "oynuyor", "app": "Spotify", "at": 2.0})
    check("playback_paused" not in ev and "media_changed" in ev,
          f"C10: oynarken parça değişimi 'duraklatıldı' değil, medya değişimi: {ev}")


# ---------------------------------------------------------------- C11
def c11_overlap_dedup():
    from tools import video, video_audio
    from core import activity

    check(video_audio.drop_overlap("ve sonra eve döndük", "eve döndük ama kapı kilitliydi") == "ama kapı kilitliydi",
          "C11: örtüşmede tekrar eden baş kelimeler atılır")
    check(video_audio.drop_overlap("bir iki", "üç dört") == "üç dört", "C11: örtüşme yoksa metin aynen kalır")
    check(video_audio.drop_overlap("", "Merhaba.") == "Merhaba.", "C11: önceki metin yoksa aynen")

    replies = iter(["bir iki üç dört", "Üç dört, beş altı"])
    sent = []
    with video._lock:
        video._transcript.clear()
    with patch("tools.video_audio.transcribe", side_effect=lambda a: sent.append(1) or next(replies, "")), \
            patch.object(activity, "touch", return_value=True), patch.object(activity, "start"), \
            patch.object(activity, "end"):
        _run_worker(_Rec(), until=lambda: len(sent) >= 2, timeout=5.0)
    with video._lock:
        texts = [t for _ts, t in video._transcript]
    check(texts[:2] == ["bir iki üç dört", "beş altı"], f"C11: döküm sınırda kelime tekrarlamaz: {texts}")


# ---------------------------------------------------------------- C12
def c12_media_line_without_omni():
    from perception import screen_state as S
    from tools import video

    S.reset_for_tests()
    with patch("tools.window_state.foreground_title", return_value="Komik video - YouTube - Opera"), \
            patch("tools.window_state.monitors_line",
                  return_value="Monitörlerde görünen: ana monitör: Komik video; diğer monitör: Claude."):
        line = video._media_line()
    check("Komik video" in line and "Monitörlerde" in line and "henüz hazır değil" not in line,
          f"C12: Omni kapalıyken medya satırı ön plan + monitörlerden: {line}")


# ================================================================ Tur 2 (round2-x-findings N1–N6 + D-2)
def n1_anchor_follows_activity_during_chat():
    """N1: sohbet sırasında açılan oyun, ricanın çapası olur (sohbetten önceki iş değil)."""
    from perception import screen_state as S
    from core.mind import initiative as I, rapport as R

    S.reset_for_tests()
    R.reset_for_tests(str(TMP / "n1.json"))
    I.reset_for_tests()
    fg = {"t": ("main.py - Visual Studio Code", False)}
    with patch.object(I, "_foreground", side_effect=lambda: fg["t"]), \
            patch.object(I, "_idle_seconds", return_value=0.0), patch.object(I, "_audio_level", return_value=0.0):
        I.sense()
        I.note_user_chat()
        fg["t"] = ("VALORANT", True)
        check(I.sense().activity == "lucy_ile", "N1: sohbet sürerken etkinlik lucy_ile")
        check(I.work_activity() == "oyun", f"N1: sohbet sırasında ekrandaki gerçek iş izlenir: {I.work_activity()}")
        r = R.accept("konusma", "azalt", "oyun oynarken sus", siddet=0.9, gecerlilik="bu_etkinlik", now=1000.0)
    check((r.durum_baglami or {}).get("tur") == "oyun", f"N1: rica sohbet sırasında açılan oyuna çapalanır: "
                                                         f"{r.durum_baglami}")
    check(bool(R.active(current=GAME, now=1200.0)), "N1: sohbet bitince hâlâ oyundayken rica sürer")


def _fake_listen_env():
    """start_listening'in iş parçacıkları ve dış yan etkileri sahte (gerçek ses aygıtı / köprü yok)."""
    from tools import video

    class Rec:
        level, error = 0.0, ""

        def start(self):
            return True

        def stop(self):
            pass

        def buffered_seconds(self):
            return 0.0

        def take(self):
            return b""

    def worker(stop, rec):
        stop.wait(5.0)

    import types
    bridge = types.SimpleNamespace(send_status=lambda *_a, **_k: None)
    return Rec, [patch.object(video, "_worker", worker), patch.object(video, "_vision_worker", lambda stop: None),
                 patch.object(video_audio_mod(), "LoopbackRecorder", Rec),
                 patch.dict(sys.modules, {"jarvis_bridge": bridge})]


def video_audio_mod():
    from tools import video_audio

    return video_audio


def _stop_video():
    from tools import video

    video.stop_listening()
    th = video._state.get("thread")
    if th is not None:
        th.join(3.0)


def n2_listen_origin_explicit():
    """N2: Lucy'nin kendi `watch_context` aracı dinlemeyi "user" kökenli başlatmaz; Eray'ın açık isteği yükseltir."""
    from contextlib import ExitStack
    from tools import video

    Rec, patches = _fake_listen_env()
    with ExitStack() as st:
        for p in patches:
            st.enter_context(p)
        st.enter_context(patch.object(video, "_media_line", return_value="Medya: bilinmiyor"))
        st.enter_context(patch.object(video, "_scene_line", return_value=""))
        _stop_video()
        video.get_watch_context()
        check(video.is_listening() and video._state.get("origin") == "self",
              f"N2: watch_context aracıyla başlayan dinleme Lucy'nin kendi dinlemesidir: {video._state.get('origin')}")
        _stop_video()
        video.start_listening(existing_recorder=Rec())
        check(video._state.get("origin") == "self", "N2: oto-izleme 'self'")
        video.start_listening(origin="user")
        check(video._state.get("origin") == "user",
              f"N2: Eray'ın açık yorum isteği süren kendiliğinden dinlemeyi 'user'a yükseltir: "
              f"{video._state.get('origin')}")
        video.get_watch_context()
        check(video._state.get("origin") == "user", "N2: watch_context Eray'ın istediği dinlemeyi düşürmez")
        _stop_video()


def n3_attention_stamp_foreground_aware():
    """N3: 2. monitörde video sürerken ana monitörün kolajı videonun sahnesi sayılmaz; odak değişince bayatlar."""
    from PIL import Image
    from perception import screen_state as S, attention as A
    from perception.frame_ring import RING, Frame
    from core import bus
    from tools import vision

    def jpg():
        b = io.BytesIO()
        Image.new("RGB", (64, 36), (10, 10, 10)).save(b, format="JPEG")
        return b.getvalue()

    CODE = "main.py - Visual Studio Code"
    now = time.time()

    class Res:
        parts = {"ses": 0.0}
        score = 0.9
        reasons = ()

    def run(primary, during_vlm=None):
        S.reset_for_tests()
        RING.clear()
        mons = [("ana monitör", primary), ("diğer monitör", VID if primary != VID else CODE)]
        S.update(now=now - 20, fg=CODE, monitors=mons, audio_level=0.05)
        for i in range(10):
            RING.add(Frame(ts=now - 10 + i, jpeg=jpg(), thumb=b"", dhash=i, title=CODE, diff=0.2))
        pub = []

        def vlm(*_a, **_k):
            if during_vlm:
                during_vlm()
            return '{"ne": "VS Code ekranında kırmızı bir Traceback", "ilginc": 3}'

        with patch.object(vision, "analyze_frame_fast", side_effect=vlm), \
                patch.object(A, "_transcribe_recent", return_value=""), \
                patch.object(A, "build_collage", return_value=b"jpeg"), \
                patch.object(bus, "publish", side_effect=lambda topic, **k: pub.append((topic, k))):
            A._state.update(busy=False, last_scene="")
            A._consider(now, Res(), CODE)
        return [k for t, k in pub if t == bus.SCENE_OBSERVED]

    def focus_claude():
        S.update(now=now + 1, fg="Claude", monitors=[("ana monitör", "Claude"), ("diğer monitör", VID)],
                 audio_level=0.05)

    seen = run(CODE)
    check(S.snapshot().gorsel is None,
          f"N3: ana monitördeki VS Code kolajı 2. monitördeki videonun 'görülen sahnesi' olmaz: {S.snapshot().gorsel}")
    check(len(seen) == 1, f"N3: sahne yine de yayınlanır: {seen}")
    sv = seen[0].get("screen_version") if seen else None
    focus_claude()
    check(S.stale(sv), f"N3: Eray o ekrandan ayrılınca bu gözleme dayanan yorum bayattır: {sv}")
    seen = run(CODE, during_vlm=focus_claude)
    check(seen == [], f"N3: bakarken odak değiştiyse sahne yayınlanmaz: {seen}")

    seen = run(VID)   # video ana monitörde (kareler videoyu gösterir), odak 2. monitörde VS Code
    check(S.snapshot().gorsel is not None, "N3: kareler medya sayfasını gösteriyorsa sahne o sayfaya yazılır")
    sv = seen[0].get("screen_version") if seen else None
    S.update(now=now + 1, fg="Claude", monitors=[("ana monitör", VID), ("diğer monitör", "Claude")],
             audio_level=0.05)
    check(seen and not S.stale(sv), "N3: medya sayfası aynıyken odak değişimi videonun sahnesini bayatlatmaz (C1)")
    RING.clear()


def n5_listening_level_triggered():
    """N5: medya oynuyor ve dinleme yoksa (ör. durdurma/yeniden başlama yarışı) bir sonraki tick'te başlar."""
    from perception import screen_state as S, omni_watch
    from tools import video
    from core import presence

    S.reset_for_tests()
    mons = [("ana monitör", VID)]
    S.update(now=100.0, fg=VID, monitors=mons, audio_level=0.05)
    check(S.snapshot().medya.durum == "oynuyor", "N5: hazırlık: video oynuyor")
    started = []

    class Rec:
        level = 0.05

    old_rec = omni_watch._state.get("recorder")
    omni_watch._state["recorder"] = Rec()
    try:
        with patch("tools.window_state.visible_by_monitor", return_value=mons), \
                patch.object(S, "smtc_now", return_value=None), \
                patch.object(presence, "is_away", return_value=False), \
                patch.object(video, "is_listening", return_value=False), \
                patch.object(video, "start_listening", side_effect=lambda **k: started.append(k) or "ok"):
            ev = omni_watch._update_screen(VID, now=101.0)
    finally:
        omni_watch._state["recorder"] = old_rec
    check(len(started) == 1 and started[0].get("existing_recorder") is not None,
          f"N5: 'playback_started' kenarı olmadan da oynayan medya dinlenir: {started} {ev}")

    # Aynı sayfada kendiliğinden yeniden başlayan dinleme önceki dökümü silmez; başka sayfada siler.
    Rec2, patches = _fake_listen_env()
    from contextlib import ExitStack
    with ExitStack() as st:
        for p in patches:
            st.enter_context(p)
        _stop_video()
        video.start_listening(existing_recorder=Rec2())
        with video._lock:
            video._transcript.append((time.monotonic(), "önceki cümle"))
        _stop_video()
        video.start_listening(existing_recorder=Rec2())
        with video._lock:
            kept = [t for _ts, t in video._transcript]
        check(kept == ["önceki cümle"], f"N5: aynı videoda yeniden başlayan dinleme dökümü korur: {kept}")
        _stop_video()
        S.update(now=200.0, fg="Başka video - YouTube - Opera", monitors=[("ana monitör", "Başka video - YouTube - Opera")],
                 audio_level=0.05)
        video.start_listening(existing_recorder=Rec2())
        with video._lock:
            kept = [t for _ts, t in video._transcript]
        check(kept == [], f"N5: başka sayfada döküm sıfırlanır: {kept}")
        _stop_video()


def n6_rapport_transient_read_error():
    """N6: geçici okuma hatası (antivirüs kilidi) depoyu süreç boyunca salt-okunur yapmaz."""
    from core.mind import rapport as R

    path = TMP / "n6.json"
    path.write_text(json.dumps({"ricalar": [{"id": "r1", "metin": "oyunda az yorum", "davranis": "yorum",
                                              "yon": "azalt", "siddet": 0.7, "gecerlilik": "kalici"}],
                                "izlenimler": []}, ensure_ascii=False), encoding="utf-8")
    R.reset_for_tests(str(path), keep_file=True)
    orig = Path.read_text
    calls = {"n": 0}

    def flaky(self, *a, **k):
        if Path(self) == path and calls["n"] == 0:
            calls["n"] += 1
            raise PermissionError(32, "dosya başka bir işlem tarafından kullanılıyor")
        return orig(self, *a, **k)

    with patch.object(Path, "read_text", flaky):
        R.active(current=GAME, now=10.0)
        R.accept("konusma", "azalt", "bugün az konuş", siddet=0.8, gecerlilik="bugun", current=GAME, now=11.0)
        texts = sorted(r.metin for r in R.active(current=GAME, now=12.0))
    check(texts == ["bugün az konuş", "oyunda az yorum"],
          f"N6: kilit kalkınca kayıtlı ricalar okunur, arada verilen rica kaybolmaz: {texts}")
    on_disk = sorted(r["metin"] for r in json.loads(path.read_text(encoding="utf-8"))["ricalar"])
    check(on_disk == ["bugün az konuş", "oyunda az yorum"], f"N6: diske ikisi de yazılır: {on_disk}")


def r3_3_rapport_unread_ops_replayed():
    """Tur 3 #3: dosya okunamazken verilen "bırak / eski haline dön / yeni rica" kararları, dosya okununca
    dosyadaki eski ricalara da uygulanır (Eray'ın son sözü geçerli; çelişen iki rica birlikte kalmaz)."""
    from core.mind import rapport as R

    path = TMP / "r3_3.json"
    old = {"ricalar": [{"id": "r1", "metin": "oyunda az yorum yap", "davranis": "yorum", "yon": "azalt",
                        "siddet": 0.8, "gecerlilik": "kalici"}],
           "izlenimler": [{"id": "i1", "metin": "oyunda laf atınca sinirleniyor", "davranis": "yorum", "yon": "azalt",
                           "baglam": "oyun"}]}
    orig = Path.read_text
    lock = {"on": True}

    def locked(self, *a, **k):
        if Path(self) == path and lock["on"]:
            raise PermissionError(32, "dosya başka bir işlem tarafından kullanılıyor")
        return orig(self, *a, **k)

    def scenario(during):
        path.write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
        R.reset_for_tests(str(path), keep_file=True)
        lock["on"] = True
        with patch.object(Path, "read_text", locked):
            during()
            lock["on"] = False
            act = [(r.metin, r.yon) for r in R.active(current=GAME, now=20.0)]
            tilt = R.tilt("yorum", current=GAME, now=21.0)
        disk = {r["metin"]: r.get("durum", "gecerli") for r in json.loads(orig(path, encoding="utf-8"))["ricalar"]}
        return act, tilt, disk

    # A) Kilitliyken "konuşabilirsin, yorum yap" (release): dosyadaki kısma ricası geri gelmez.
    act, tilt, disk = scenario(lambda: R.release("yorum", now=10.0))
    # (tilt'i artık yalnız Lucy'nin kendi izlenimi belirler: -0.5; ricanın -0.8'i geri gelmez.)
    check(act == [] and tilt > -0.8 and disk.get("oyunda az yorum yap") == "bitti",
          f"#3A: okunamazken bırakılan rica dosya okununca dirilmez: {act} tilt={tilt} disk={disk}")

    # B) Kilitliyken aynı davranışa yeni (zıt) rica: en yenisi geçerli, eskisi biter.
    act, tilt, disk = scenario(lambda: R.accept("yorum", "artir", "bol bol yorum yap", siddet=0.7,
                                                gecerlilik="kalici", current=GAME, now=10.0))
    check(act == [("bol bol yorum yap", "artir")] and tilt > 0 and disk.get("oyunda az yorum yap") == "bitti",
          f"#3B: aynı davranışa yeni rica eskisini bitirir (çelişen iki rica kalmaz): {act} tilt={tilt} disk={disk}")

    # C) Kilitliyken "eski haline dön" (reset): dosyadaki ricalar biter, izlenimler bırakılır.
    act, _tilt, disk = scenario(lambda: R.reset("Eray eski haline dönmemi istedi", now=10.0))
    check(act == [] and disk.get("oyunda az yorum yap") == "bitti" and R.impressions() == [],
          f"#3C: okunamazken yapılan sıfırlama dosyadakilere de uygulanır: {act} {disk} {R.impressions()}")

    # D) Kilitliyken yapılan değişiklikten SONRA verilen rica korunur (sıra: önce sıfırlama, sonra yeni rica).
    def reset_then_accept():
        R.reset("sıfırla", now=10.0)
        R.accept("konusma", "azalt", "bugün az konuş", siddet=0.8, gecerlilik="bugun", current=GAME, now=11.0)

    act, _tilt, disk = scenario(reset_then_accept)
    check(act == [("bugün az konuş", "azalt")] and disk.get("bugün az konuş") == "gecerli",
          f"#3D: sıfırlamadan sonra verilen rica geçerli kalır: {act} {disk}")


def d2_own_window_identity():
    """D-2: görme istemi ve ekran satırı Lucy'nin kendi penceresini tanıtır; başka YZ uygulamaları Lucy değildir."""
    from tools import vision
    from perception import screen_state as S

    p = vision.VISION_PROMPT.format(monitor_summary="M", question="Q")
    low = p.casefold()
    check("jarvis 3d" in low and "claude" in low and "chatgpt" in low and "değil" in low,
          f"D-2: görme istemi kendi penceresini ve başka YZ pencerelerinin Lucy olmadığını söyler: {p[-400:]}")
    S.reset_for_tests()
    # Tur 3 #2: başka YZ uygulaması pencere BAŞLIĞINDAKİ kelimeyle değil, sürecinin kimliğiyle (claude.exe…) tanınır.
    S.update(now=10.0, fg="Claude", monitors=[("ana monitör", "Claude"), ("diğer monitör", VID)], audio_level=0.0,
             ai_windows=("Claude",))
    line = S.prompt_line(now=11.0).casefold()
    check("sen değilsin" in line or "lucy değil" in line,
          f"D-2: ekranda başka bir YZ penceresi varken ekran satırı bunun Lucy olmadığını söyler: {line[-300:]}")
    S.update(now=20.0, fg="main.py - Visual Studio Code", monitors=[("ana monitör", "main.py - Visual Studio Code")],
             audio_level=0.0)
    line = S.prompt_line(now=21.0).casefold()
    check("sen değilsin" not in line and "lucy değil" not in line, "D-2: YZ penceresi yokken satır uzamaz")
    for fg, other in (("CLAUDE.md - Jarvis - Visual Studio Code", "ChatGPT vs Gemini: hangisi daha iyi? - YouTube - Opera"),
                      ("DeepSeek ve Copilot karşılaştırması.docx - Word", "Claude")):
        S.update(now=30.0, fg=fg, monitors=[("ana monitör", fg), ("diğer monitör", other)], audio_level=0.0)
        line = S.prompt_line(now=31.0).casefold()
        check("sen değilsin" not in line and "yapay zekâ uygulamasının" not in line,
              f"#2: başlığında YZ adı geçen sıradan pencere YZ uygulaması sayılmaz (kimlik süreçten): {line[-260:]}")
    check(not hasattr(S, "_OTHER_AI_RE"), "#2: başlık kelimesiyle YZ sınıflandırması kaldırıldı (ADR-043)")


def r3_2_other_ai_by_process():
    """Tur 3 #2: pencere sahibi süreç (claude.exe, chatgpt.exe…) başka bir YZ uygulamasıdır; başlık kelimesi değil."""
    from perception import screen_state as S, omni_watch
    from tools import window_state as W

    rows = [(11, "CLAUDE.md - Jarvis - Visual Studio Code"), (12, "Claude"), (13, "ChatGPT vs Gemini - YouTube - Opera"),
            (14, "Yeni sohbet")]
    procs = {11: "code.exe", 12: "claude.exe", 13: "opera.exe", 14: "chatgpt.exe"}
    got = W._ai_titles(rows, lambda h: procs.get(h, ""))
    check(got == ("Yeni sohbet",), f"#2: yalnız rakip YZ uygulaması süreçlerinin pencereleri (Claude değil): {got}")
    check(W._ai_titles([(15, "Claude")], lambda h: "") == (), "#2: süreç bilinmiyorsa başlık tek başına yetmez")

    S.reset_for_tests()

    class Rec:
        level = 0.0

    old_rec = omni_watch._state.get("recorder")
    omni_watch._state["recorder"] = Rec()
    try:
        with patch("tools.window_state.visible_by_monitor", return_value=[("ana monitör", "Yeni sohbet")]), \
                patch("tools.window_state.other_ai_titles", return_value=("Yeni sohbet",)), \
                patch.object(S, "smtc_now", return_value=None):
            omni_watch._update_screen("Yeni sohbet", now=50.0)
    finally:
        omni_watch._state["recorder"] = old_rec
    check(S.snapshot().ai_windows == ("Yeni sohbet",), f"#2: Omni tick'i süreç kimliğini Ekran Durumu'na yazar: "
                                                  f"{S.snapshot().ai_windows}")
    check("sen değilsin" in S.prompt_line(now=51.0), "#2: süreçten tanınan YZ penceresi satırda söylenir")


def main():
    for fn in (c1_focus_change_keeps_page, c2_paused_background_smtc, c3_rica_during_chat,
               c4_listening_follows_media, c6_collage_only_current_page, c7_grab_window_normalized,
               c8_failed_look_retried, c9_rapport_load_safe, c10_track_change_while_playing, c11_overlap_dedup,
               c12_media_line_without_omni, n1_anchor_follows_activity_during_chat, n2_listen_origin_explicit,
               n3_attention_stamp_foreground_aware, n5_listening_level_triggered, n6_rapport_transient_read_error,
               r3_3_rapport_unread_ops_replayed, d2_own_window_identity, r3_2_other_ai_by_process):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 — bir bölüm çökse de diğerleri koşsun (RED görünür)
            import traceback

            check(False, f"{fn.__name__} çöktü: {type(exc).__name__}: {exc}\n{traceback.format_exc()[-600:]}")
    for line in RESULTS:
        print(line)
    if FAILS:
        print(f"\nHATA AVI C TESTI BASARISIZ ({len(FAILS)}/{len(RESULTS)})")
        raise SystemExit(1)
    print(f"HATA AVI C TESTI GECTI ({len(RESULTS)} kontrol)")


if __name__ == "__main__":
    main()
