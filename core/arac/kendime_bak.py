"""`kendime_bak` ("look at myself"): the sense she was missing, how her own body and her own moves look from outside.

She wrote moves she could not see ("görmeden yargılarsın") and could not answer "nasıl görünüyorsun?" from evidence. One
general tool, three things to look at (`ne`):

  klip    a clip (a pack clip by action id / clip key, or her own move by `own_*` id; a draft before a kept move) drawn
          offscreen on her model as ONE contact sheet (a few moments x a few views) that goes to her in the tool turn as a
          picture (`core/turn/eyes`: the screen look's path), plus facts measured from the same render without a model
          (length, the bones that move most, feet off the ground, hips travel, start / end pose, sudden turns).
  beden   her pose now. Her live window is excluded from screen capture on purpose, and the live pose (gaze, breath, a
          running gesture, expression) lives in the browser, so it is NOT reconstructed: she gets the state lines Python
          knows (posture, layer, feeling, last confirmed moves) and, when the avatar has a base clip for the posture
          (`POSE_BASE` in avatar.js, read, not copied), a RE-DRAWING of that base pose from three sides, labelled
          "yeniden çizim" in the picture and in the text. Never presented as a photo.
  liste   her move vocabulary in words: what each looks like (`gesture_catalog`), which are her own, which are switched off
          and why.

The render runs in its OWN process (`tools/own_clip_probe.py --look`: headless Chromium on a free port, software GL, never
Lucy's port or her body window; the process tree is killed on a timeout), one at a time. A failure is told as a plain
fact ("şu an çizemedim: <neden>") and the measurable facts are still given where they exist. The picture is one image per
call like a screen look (about 610 vision tokens for the default clip sheet, at most about 1200 for the largest one: 12
moments x 2 views or 8 x 3, 24 cells of 166 x 230 px; about 290 for a body sheet; plus about 400-700 tokens of text).

The hand takes bounded parameters (defaults = 6 moments x 2 views of the whole clip): `kare` (2-12 moments), `bakis`
(up to 3 of onden / yandan / arkadan / ucceyrek / ustten), `baslangic_sn` / `bitis_sn` (look at a part of the clip: the
moments and a finer measurement cover only that window, so a wave's swings show), `yakin` (tam / ust_beden / eller / yuz:
the camera frames those bones over the window). Besides the picture the facts say what a still cannot show: how often and
how far each hand swings, at what level and offset from the head, whether a hand covers the face from the front, the
fastest hand, the head's nod / shake, torso lean (`core/mind/clip_facts.py`, pure, measured from the same render).
Registered on the brain AND the task-engine channel: the task engine has no picture box (`core/turn/eyes` is opened only
by the brain's tool loop), so there it gets the facts and the plain line that the picture cannot be attached.

Effect class `okuma` (it only reads: her library, the catalogue, state; the temp folder of the render is removed), risk
tier R0. The picture rides the brain's tool loop only (the task engine has no picture box).
"""
from __future__ import annotations

import base64
import json
import math
import re
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from core.arac.kayit import Arac

ROOT = Path(__file__).resolve().parent.parent.parent
_KAN = frozenset({"beyin", "gorev", "yasam"})   # chat brain (picture + facts), the task engine's worker (facts), her life loop (facts only)
RENDER_TIMEOUT_S = 75.0       # engineering: a render takes ~5 s; over this the whole process tree is killed
MAX_B64 = 1_500_000           # engineering: encoded size cap of the picture (the screen look allows 3.5 MB)
FOOT_AIR_M = 0.06             # a foot counts as lifted when it is this far above the clip's lowest foot level
MOVE_MIN_DEG = 8.0            # a bone counts as moving when it turns more than this from its first pose
SAME_POSE_DEG = 10.0          # start and end pose count as the same under this
SNAP_RAD_S = 12.0             # the avatar's own sudden-turn limit (own_clip_probe.SNAP_RAD_S)
LIST_TEXT = 140               # engineering: characters of a description in the list
GECERLI = ("klip", "beden", "liste")
_BAKIS_AD = {"onden": "onden", "on": "onden", "front": "onden", "yandan": "yandan", "yan": "yandan", "side": "yandan",
             "arkadan": "arkadan", "arka": "arkadan", "back": "arkadan", "ucceyrek": "ucceyrek", "ucceyrekten": "ucceyrek",
             "ustten": "ustten", "ust": "ustten", "top": "ustten"}
_YAKIN_AD = {"tam": "tam", "bedentam": "tam", "ustbeden": "ust_beden", "govde": "ust_beden", "eller": "eller", "el": "eller",
             "yuz": "yuz", "yuzu": "yuz"}
_LOCK = threading.Lock()
_ID_RE = re.compile(r"^[A-Za-z0-9_]{1,48}$")


def _kil(x, n: int = LIST_TEXT) -> str:
    return " ".join(str(x or "").split())[:n]


# ----------------------------------------------------------------------------- facts measured from the render (pure)

def _aci(q1, q2) -> float:
    """Rotation angle (deg) between two unit quaternions [x, y, z, w]."""
    d = min(1.0, abs(sum(a * b for a, b in zip(q1, q2))))
    return math.degrees(2.0 * math.acos(d))


def olgular(measure: dict) -> list[str]:
    """Mechanical facts of a sampled clip (`render_look_sheet(measure=True)["measure"]`: frames with `t`, local `q`, world
    `p`, hips travel `r`), as Turkish lines. Pure: no model, no I/O."""
    frames = (measure or {}).get("frames") or []
    if len(frames) < 2:
        return []
    dur = float(measure.get("duration") or frames[-1].get("t") or 0.0)
    out = [f"Süre {dur:.1f} sn ({len(frames)} kareden ölçüldü)."]
    q0, qn = frames[0].get("q") or {}, frames[-1].get("q") or {}
    # the bones that move most (the largest turn away from the first pose)
    rng: dict[str, float] = {}
    for f in frames[1:]:
        for b, q in (f.get("q") or {}).items():
            if b in q0:
                rng[b] = max(rng.get(b, 0.0), _aci(q0[b], q))
    moving = sorted(((v, b) for b, v in rng.items() if v >= MOVE_MIN_DEG), reverse=True)[:4]
    out.append("En çok oynayan kemikler (ilk duruşundan en çok ne kadar dönüyor): "
               + (", ".join(f"{b} {v:.0f}°" for v, b in moving) if moving else "hiçbiri belirgin oynamıyor (hepsi < "
                                                                               f"{MOVE_MIN_DEG:.0f}°)") + ".")
    # feet: lift above the clip's own lowest foot level; both off the floor at once is airborne
    ly = [f["p"]["leftFoot"][1] for f in frames if "leftFoot" in (f.get("p") or {}) and "rightFoot" in f["p"]]
    ry = [f["p"]["rightFoot"][1] for f in frames if "leftFoot" in (f.get("p") or {}) and "rightFoot" in f["p"]]
    if ly and ry:
        floor = min(min(ly), min(ry))
        air = sum(1 for a, b in zip(ly, ry) if min(a, b) - floor > FOOT_AIR_M)
        out.append(f"Ayaklar (klibin en alçak ayak seviyesine göre): sol en çok {(max(ly) - floor) * 100:.0f} cm, sağ en çok "
                   f"{(max(ry) - floor) * 100:.0f} cm kalkıyor; ikisi birden havada " + (
                       f"≈{air / (len(ly) - 1) * dur:.1f} sn." if air else "hiç değil (iki ayak yerde ya da biri yerde)."))
    # hips: horizontal travel (the render cancels it to keep her in frame; `r` is what was cancelled) and height
    rr = [f.get("r") for f in frames if isinstance(f.get("r"), list) and len(f["r"]) == 2]
    hy = [f["p"]["hips"][1] for f in frames if "hips" in (f.get("p") or {})]
    parca = []
    if rr:
        parca.append(f"yatayda en çok {max(math.hypot(x, z) for x, z in rr):.2f} m yer değiştiriyor")
    if hy:
        parca.append(f"yüksekliği {min(hy):.2f}–{max(hy):.2f} m arasında")
    if parca:
        out.append("Kalça: " + "; ".join(parca) + ".")
    # start / end pose
    diffs = sorted(((_aci(q0[b], qn[b]), b) for b in q0 if b in qn), reverse=True)
    if diffs:
        out.append("Başlangıç ve bitiş duruşu: " + (
            f"aynı duruşa dönüyor (en çok fark {diffs[0][1]} {diffs[0][0]:.0f}°)." if diffs[0][0] < SAME_POSE_DEG else
            f"farklı: en çok {', '.join(f'{b} {v:.0f}°' for v, b in diffs[:3])} (dönüş yok, başka bir duruşta bitiyor)."))
    # sudden turns and a T-pose showing through (own_clip_probe's measures)
    try:
        from tools.own_clip_probe import snap_stats, tpose_frames

        sn = snap_stats(frames, limit=SNAP_RAD_S)
        out.append(f"Ani dönüş: en hızlı {sn['peak_bone'] or '-'} {sn['peak_rad_s']} rad/sn; {SNAP_RAD_S:.0f} üstü "
                   f"{sn['snaps']} kare. T-pozu görünen kare: {tpose_frames(frames)}.")
    except (ImportError, KeyError, TypeError, ValueError):
        pass
    return out


# ----------------------------------------------------------------------------- the render (its own process)

def _cizici(istek: dict) -> dict:
    """Run one look in its own process and return `render_look_sheet`'s dict (picture as bytes under "png"). Bounded by
    `RENDER_TIMEOUT_S` (the process tree is killed), one at a time, the temp folder is removed. Never raises: a failure
    is `{"ok": False, "error": <reason>}`."""
    if not _LOCK.acquire(timeout=5.0):
        return {"ok": False, "error": "başka bir çizim sürüyor"}
    try:
        from core import proc_handles

        with tempfile.TemporaryDirectory(prefix="lucy_bak_") as d:
            req, res = Path(d) / "req.json", Path(d) / "res.json"
            req.write_text(json.dumps(istek), encoding="utf-8")
            argv = [sys.executable, str(ROOT / "tools" / "own_clip_probe.py"), "--look", str(req), str(res)]
            nowin = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            try:
                p = subprocess.Popen(argv, cwd=str(ROOT), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,  # noqa: S603
                                     creationflags=nowin)
            except OSError as exc:
                return {"ok": False, "error": f"çizim süreci başlamadı ({type(exc).__name__})"}
            try:
                _o, err = p.communicate(timeout=RENDER_TIMEOUT_S)
            except subprocess.TimeoutExpired:
                proc_handles.kill_tree(p.pid)
                try:
                    p.communicate(timeout=10)
                except (subprocess.TimeoutExpired, OSError):
                    p.kill()
                return {"ok": False, "error": f"{RENDER_TIMEOUT_S:.0f} sn içinde bitmedi, durdurdum"}
            finally:
                if p.poll() is None:
                    proc_handles.kill_tree(p.pid)
            try:
                out = json.loads(res.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                tail = _kil((err or b"").decode("utf-8", "replace")[-300:], 200)
                return {"ok": False, "error": f"çizim süreci sonuç bırakmadan bitti (kod {p.returncode})" + (f": {tail}" if tail else "")}
            png = res.with_suffix(".png")
            out["png"] = png.read_bytes() if out.get("png_file") and png.is_file() else b""
            return out
    except Exception as exc:  # noqa: BLE001 - the look is a convenience: any failure is a plain fact, never an exception
        return {"ok": False, "error": f"{type(exc).__name__}: {_kil(exc, 160)}"}
    finally:
        _LOCK.release()


def _gorsel(png: bytes, w: int, h: int) -> tuple[str, str] | None:
    """(base64, mime) of the picture within the size caps, or None when it cannot be made small enough. The sheets are
    sized to fit the model's limits already; this only guards."""
    from core.turn import eyes

    model = eyes.brain_vision_model()
    fw, fh = eyes.fit_size(w, h, model)
    b64 = base64.b64encode(png).decode("ascii")
    if (fw, fh) == (w, h) and len(b64) <= MAX_B64:
        return b64, "image/png"
    try:
        import io

        from PIL import Image

        im = Image.open(io.BytesIO(png)).convert("RGB").resize((fw, fh))
        for q in (88, 75, 60, 45):
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=q)
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            if len(b64) <= MAX_B64:
                return b64, "image/jpeg"
    except (ImportError, OSError, ValueError):
        return None
    return None


def _ekle(sonuc: dict) -> str:
    """Hand the picture to the tool loop. -> one sentence about what happened to it."""
    from core.turn import eyes

    png = sonuc.get("png") or b""
    if not png:
        return "Görüntü üretilemedi."
    if not eyes.armed() or not eyes.brain_vision_model():
        return "Görüntüyü bu turda sana ekleyemiyorum (görüntü yalnız konuşma turunun araç döngüsünde ve görüntü alan beyin modelinde eklenir)."
    g = _gorsel(png, int(sonuc.get("width") or 0), int(sonuc.get("height") or 0))
    if g is None:
        return "Görüntü boyut sınırına sığmadı, eklenmedi."
    return "Görüntü bu sonuca ekli; kendi gözünle bak." if eyes.give(*g) else "Görüntüyü ekleyemedim."


def _gorunebilir() -> bool:
    try:
        from core.turn import eyes

        return bool(eyes.armed() and eyes.brain_vision_model())
    except Exception:  # noqa: BLE001
        return False


# ----------------------------------------------------------------------------- what to look at

def _kayitli_klipler() -> dict[str, str]:
    """Pack clip key -> action id, for every clip the avatar plays (action id -> clip key from avatar.js) or the catalogue
    describes."""
    from core.mind import gesture_catalog

    out: dict[str, str] = {}
    try:
        for aid, key in gesture_catalog.frontend_map().items():
            out.setdefault(key, aid)
    except (OSError, UnicodeDecodeError):
        pass
    for key in (gesture_catalog.raw_catalog().get("clips") or {}):
        out.setdefault(str(key), "")
    return out


def _coz(ad: str) -> tuple[dict | None, str]:
    """-> (look request, plain label for the caption) or (None, HATA line)."""
    from core.mind import gesture_catalog, move_clip, own_moves

    if move_clip.ID_RE.match(ad):
        taslak, kept = own_moves.draft(ad), own_moves.get(ad)
        clip = taslak or kept          # like try_move: the newest draft, else the kept move
        if clip is None:
            return None, f"HATA: '{ad}' diye bir hareketin yok (ne=liste ile bak)."
        rev = int(clip.get("rev") or 0)
        c = own_moves.compiled(ad, rev)
        if c is None:
            return None, f"HATA: '{ad}' r{rev} çizilecek biçime çevrilemedi."
        durum = "taslak" if taslak and int(taslak.get("rev") or 0) == rev else "saklı"
        taban = {"sit": ", oturur duruşun üstünde çizildi", "lie": ", yatar duruşun üstünde çizildi"}.get(c.get("base"), "")
        if c.get("blend") == "additive":
            taban += ", üstüne-ekler (additive) hareket: ayakta duruşun üstünde çizildi"
        if c.get("loop"):
            taban += f", döngü {c['loop']['cycles']} tur"
        etiket = f"{ad} r{rev} ({durum}, senin hareketin, {c.get('layer')} katmanı{taban})"
        if clip.get("author") != "import":
            kisa = _kil((clip.get("meaning") or {}).get("short"), 120)
            etiket += f" — «{kisa}»" if kisa else ""
        return {"compiled": c}, etiket
    anahtarlar = _kayitli_klipler()
    key = ad if ad in anahtarlar else next((k for k, a in anahtarlar.items() if a == ad), "")
    if not key:
        return None, f"HATA: '{ad}' diye bir klip ya da hareket tanımıyorum (ne=liste ile bak)."
    e = gesture_catalog.entry(ad) or {}
    kisa = _kil(e.get("short") or e.get("does"), 120)
    return {"clip_key": key}, f"{ad or key} (hazır klip: {key})" + (f" — katalogda: «{kisa}»" if kisa else "")


def _duz(x) -> str:
    """Lower-case ASCII letters only (`Üç Çeyrek` -> `ucceyrek`): the names she may write a few ways."""
    return re.sub(r"[^a-z]", "", str(x or "").strip().lower().translate(str.maketrans("öüçşğı", "oucsgi")))


def _sayi(x):
    """(value | None, bad): a number the hand gave, None when absent; bad when it is not a finite number."""
    if x is None or x == "":
        return None, False
    if isinstance(x, bool):
        return None, True
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None, True
    return (v, False) if math.isfinite(v) else (None, True)


def bak_parametreleri(a: dict) -> tuple[dict, list[str], str]:
    """The look's parameters from her arguments -> (request additions, notes about what was bounded, error line or ""). Pure.
    Every bound is told, never silent: too many moments / views are cut to the sheet's limits and the text says so."""
    from tools.own_clip_probe import CLOSEUPS, LOOK_FRAMES, LOOK_MAX_CELLS, LOOK_MAX_FRAMES, LOOK_MAX_VIEWS, VIEW_NAMES, clamp_look

    ek: dict = {}
    notlar: list[str] = []
    kare, bad = _sayi(a.get("kare"))
    if bad:
        return {}, [], "HATA: `kare` bir sayı olmalı (2-%d arası)." % LOOK_MAX_FRAMES
    ham = a.get("bakis")
    if isinstance(ham, str):
        ham = [x for x in re.split(r"[,;/]", ham) if x.strip()]
    gorunumler: list[str] = []
    for x in (ham if isinstance(ham, (list, tuple)) else []):
        ad = _BAKIS_AD.get(_duz(x))
        if ad is None:
            return {}, [], f"HATA: bilinmeyen bakış '{_kil(x, 30)}'; geçerli olanlar: {', '.join(VIEW_NAMES)}."
        if ad not in gorunumler:
            gorunumler.append(ad)
    if len(gorunumler) > LOOK_MAX_VIEWS:
        notlar.append(f"{len(gorunumler)} bakıştan ilk {LOOK_MAX_VIEWS}'ünü çizdim (bir görüntüde en çok {LOOK_MAX_VIEWS} bakış)")
        gorunumler = gorunumler[:LOOK_MAX_VIEWS]
    if gorunumler:
        ek["view_names"] = gorunumler
    n_bakis = len(gorunumler) or 2
    istenen = LOOK_FRAMES if kare is None else int(round(kare))
    var = clamp_look(istenen, n_bakis)
    if kare is not None and var != istenen:
        notlar.append(f"{istenen} an yerine {var} an çizdim (bir görüntüde en çok {LOOK_MAX_FRAMES} an ve {LOOK_MAX_CELLS} resim: an × bakış)")
    ek["frames"] = var
    ba, bad1 = _sayi(a.get("baslangic_sn"))
    bi, bad2 = _sayi(a.get("bitis_sn"))
    if bad1 or bad2:
        return {}, [], "HATA: `baslangic_sn` ve `bitis_sn` saniye cinsinden sayı olmalı."
    if ba is not None or bi is not None:
        ba = max(0.0, ba if ba is not None else 0.0)
        bi = bi if bi is not None else 1e6        # no end given: to the end of the clip (the renderer clamps it)
        if bi <= ba:
            return {}, [], "HATA: `bitis_sn`, `baslangic_sn`'den büyük olmalı."
        ek["window"] = [ba, bi]
    yk = str(a.get("yakin") or "").strip()
    if yk:
        ad = _YAKIN_AD.get(_duz(yk))
        if ad is None:
            return {}, [], f"HATA: bilinmeyen `yakin` '{_kil(yk, 30)}'; geçerli olanlar: {', '.join(CLOSEUPS)}."
        if ad != "tam":
            ek["closeup"] = ad
    return ek, notlar, ""


def _sayfa_satiri(r: dict, istek: dict) -> str:
    """One sentence that says how the picture is laid out (rows, columns, wrapped moments)."""
    times = r.get("times") or []
    views = r.get("views") or []
    from tools.own_clip_probe import per_row_for

    per = per_row_for(len(times)) if times else 0
    sira = (f"her bakışın anları soldan sağa, {per} anı geçenler altındaki satırda sürüyor" if per and len(times) > per
            else "sütun = an")
    return (f"Görüntü {r.get('width')}x{r.get('height')} px: satır = bakış ({', '.join(views)}), {sira} "
            f"(sn: {', '.join(str(t) for t in times)}); her karede saniyesi yazar.")


def _klip(ad: str, a: dict | None = None) -> str:
    if not ad:
        return "HATA: `ad` yok (hangi klibe bakacaksın? ne=liste ile hareketlerine bak)."
    if not _ID_RE.match(ad) and not ad.startswith("animations/"):
        return "HATA: `ad` bir hareket kimliği (own_… ya da hazır hareketin adı) olmalı."
    ek, notlar, hata = bak_parametreleri(a or {})
    if hata:
        return hata
    istek, etiket = _coz(ad)
    if istek is None:
        return etiket
    istek.update(ek)
    istek["measure"] = True
    r = _cizici(istek)
    if not r.get("ok"):
        return (f"DOĞRULANAMADI: şu an çizemedim: {_kil(r.get('error') or 'neden bilinmiyor', 240)}. "
                f"Klip: {etiket}. Nasıl göründüğünü görmedin; görmüş gibi anlatma.")
    parca = ["[KENDİME BAKIŞ — YENİDEN ÇİZİM, kamera görüntüsü değil: klibin verisi senin modelinde ekran dışında çizildi; "
             "canlı bedeninin kaydı değil]",
             f"Klip: {etiket}.",
             _sayfa_satiri(r, istek)]
    win = r.get("window")
    if win:
        parca.append(f"Pencere: klibin {win[0]:g}–{win[1]:g} sn arası (anlar yalnız bu aralıktan"
                     + (f"; yakın çekim: {ek['closeup']}, kamera bu aralıkta o uzuvların gittiği yere sabit" if ek.get("closeup") else "") + ").")
    elif ek.get("window"):
        parca.append("Pencere klibin dışında ya da çok kısa kaldı; tüm klibi çizdim.")
    if ek.get("closeup") and not win:
        parca.append(f"Yakın çekim: {ek['closeup']} (kamera tüm klipte o uzuvların gittiği yere sabit).")
    parca += [f"Not: {x}." for x in notlar]
    from core.mind import clip_facts as KO     # lazy: core/arac modules import only kayit / stdlib at the top level

    olc = r.get("measure") or {}
    parca += ["Ölçüler (çizimden hesaplandı, model yorumu değil):"] + ["- " + x for x in olgular(olc)]
    zemin = KO.zemin_y(olc.get("frames") or [])
    mw = r.get("measure_window")
    if win and mw:
        hs = KO.hareket_ozeti(mw, zemin=zemin)
        baslik = f"{win[0]:g}–{win[1]:g} sn arasındaki hareket (saniyede ≈{len(mw.get('frames') or []) / max(0.05, win[1] - win[0]):.0f} ölçüm; görüntünün gösteremediği salınımlar):"
    else:
        hs = KO.hareket_ozeti(olc, zemin=zemin)
        baslik = "Uzuvların hareketi (tüm klip; görüntünün gösteremediği salınımlar):"
    if hs:
        parca += [baslik] + ["- " + x for x in hs[:8]]
    dur = float(olc.get("duration") or 0.0)
    fr_n = len(olc.get("frames") or [])
    if not win and dur > 0 and fr_n / dur < 10:
        parca.append(f"Not: klip uzun ({dur:.0f} sn), saniyede ≈{fr_n / dur:.0f} ölçüm var; hızlı salınımlar (el sallama) seyrek "
                     "ölçüldü. Bir kısmına yakından bakmak için baslangic_sn / bitis_sn ver.")
    if r.get("error"):
        parca.append("Çizim notu: " + _kil(r["error"], 240))
    parca.append(_ekle(r))
    parca.append("Bu çizim klibin verisinden; bedeninde nasıl oynadığının kanıtı try_move'un DOĞRULANDI'sıdır.")
    return "\n".join(parca)


def _taban_klip(poz: str) -> str:
    """The base clip the avatar itself shows for a posture: its own `POSE_BASE` table (read, not copied: one truth)."""
    from core.mind import gesture_catalog

    try:
        src = Path(gesture_catalog.AVATAR_JS).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""
    m = re.search(r"const POSE_BASE\s*=\s*\{(.*?)\};", src, re.S)
    return dict(re.findall(r"(\w+)\s*:\s*'([^']+)'", m.group(1))).get(poz, "") if m else ""


def _durum_satirlari() -> tuple[list[str], str]:
    """(state lines, posture). Facts Python holds; each section fails soft."""
    from core.jarvis_log import swallowed as _swallowed

    satir: list[str] = []
    poz = ""
    try:
        from core.posture.machine import get_machine

        s = get_machine().snapshot()
        poz = str(s.get("base") or "")
        satir.append(f"Duruş: {poz}" + (" (oturuyor/yatıyor)" if s.get("seated") else "") + f"; üst katman: {s.get('overlay')}"
                     + ("; duruş kilitli" if s.get("locked") else "") + ".")
    except Exception:  # noqa: BLE001
        satir.append("Duruş okunamadı.")
    try:
        from core import self_state

        d = self_state.get()
        satir.append(f"Duygu (kayıtlı): {_kil(d.get('emotion') or '-', 40)}; en son oynayan klip kaydı: {_kil(d.get('animation') or '-', 60)}.")
        son = [f"{_kil(a.get('action'), 40)} ({_kil(a.get('ts'), 25)})" for a in (d.get("last_actions") or [])[-3:]]
        if son:
            satir.append("Son doğrulanan hareketler: " + ", ".join(son) + ".")
    except Exception:  # noqa: BLE001
        _swallowed()
    try:
        from core.mind import action_ledger

        sn = action_ledger.snapshot()
        if sn.get("pending"):
            satir.append("Bedene gönderilmiş, henüz bildirilmemiş: " + ", ".join(sn["pending"][:4]) + ".")
    except Exception:  # noqa: BLE001
        _swallowed()
    return satir, poz


def _beden() -> str:
    satir, poz = _durum_satirlari()
    klip = _taban_klip(poz) if poz else ""
    ust = ["[BEDENİM — durum satırları Python'un bildiği gerçekler; canlı bedenin fotoğrafı yok: penceresi ekran görüntüsüne bilerek "
           "çıkmaz ve canlı duruşu (bakış, nefes, çalışan jest, ifade) tarayıcıdadır, buradan okunamaz]"] + ["- " + x for x in satir]
    if not klip:
        return "\n".join(ust + [f"Bu duruşun ({poz or '?'}) çizebileceğim bir taban klibi yok; çizemedim, yalnız yukarıdaki satırlar var."])
    if not _gorunebilir():
        return "\n".join(ust + ["Görüntüyü bu turda sana ekleyemiyorum (görüntü yalnız konuşma turunun araç döngüsünde ve görüntü alan "
                                "beyin modelinde eklenir); çizmedim."])
    r = _cizici({"clip_key": klip, "views": "body", "cell": [230, 330], "fracs": [0.0], "across": True,
                 "note": "yeniden çizim"})
    if not r.get("ok"):
        return "\n".join(ust + [f"DOĞRULANAMADI: şu an çizemedim: {_kil(r.get('error') or 'neden bilinmiyor', 240)}."])
    ust += [f"YENİDEN ÇİZİM (her karede yazar): bu duruşun taban klibinin ({klip.rsplit('/', 1)[-1]}) ilk karesi modelinde "
            f"{', '.join(r.get('views') or [])} bakışlarıyla çizildi; {r.get('width')}x{r.get('height')} px.",
            "Çizimde OLMAYANLAR: üstündeki jest ya da konuşma katmanı, bakışın, nefesin, ifaden, saç/giysi sallanman, ekrandaki yerin. "
            "Yani kıyafetini ve genel duruşunu görürsün; şu anki anlık hâlini değil. Zemin ızgarası yalnız referans: oturma ve yatma "
            "duruşlarında canlı beden kendini yere oturtur, çizimde havada kalır."]
    if r.get("error"):
        ust.append("Çizim notu: " + _kil(r["error"], 240))
    ust.append(_ekle(r))
    return "\n".join(ust)


def _liste() -> str:
    from core.mind import gesture_catalog

    out: list[str] = []
    try:
        cur = gesture_catalog.current()
    except Exception:  # noqa: BLE001
        cur = {}
    try:
        off = gesture_catalog.off_list()
    except Exception:  # noqa: BLE001
        off = {}
    hazir = sorted(g for g, e in cur.items() if not e.get("own"))
    if hazir:
        out.append("Hazır hareketlerin (ne yaptığı katalogda bakılarak yazıldı, adından değil):")
        for g in hazir:
            e = cur[g]
            try:
                sure = f", {float(e['duration']):.1f} sn"
            except (KeyError, TypeError, ValueError):
                sure = ""
            out.append(f"- {g}{sure}: {_kil(e.get('does') or e.get('short'))}")
    try:
        from core.mind import own_moves

        rows = own_moves.list()
    except Exception:  # noqa: BLE001
        rows = []
    if rows:
        out.append("Kendi hareketlerin:")
        for r in rows:
            e = cur.get(r.get("id")) or {}
            if r.get("kept"):
                durum = "saklı" + (", jest havuzunda" if e else ", jest havuzunda değil" + (" (kapalı)" if r.get("id") in off else ""))
            else:
                durum = "taslak"
            kisa = "" if r.get("author") == "import" else _kil((r.get("meaning") or {}).get("short"), 100)
            out.append(f"- {r.get('id')} r{r.get('rev')} [{durum}] {r.get('duration_s')} sn, yazar {r.get('author')}"
                       + (f": {kisa}" if kisa else " (içe aktarılmış: ne yaptığı yazılı değil, kendime_bak ile bak)"))
    elif not hazir:
        out.append("Katalog okunamadı ve kendi hareketin yok.")
    if off:
        out.append("Kapalı olanlar (Eray'ın kapattığı; kendiliğinden seçilmez, sen istersen yine bakabilirsin):")
        for k, why in sorted(off.items()):
            out.append(f"- {k}: {_kil(why, 160)}")
    try:
        kayitsiz = sorted(a for a in gesture_catalog.frontend_map() if a not in cur and a not in off)
        if kayitsiz:
            out.append("Bedeninde oynayan ama katalogda güncel betimi olmayan: " + ", ".join(kayitsiz[:20]) + ".")
    except (OSError, UnicodeDecodeError):
        pass
    out.append("Birine bakmak için kendime_bak(ne='klip', ad=<kimlik>).")
    return "\n".join(out)


def _kendime_bak(args: dict, b) -> str:
    del b
    a = args or {}
    ne = str(a.get("ne") or "klip").strip().lower()
    if ne == "liste":
        return _liste()
    if ne == "beden":
        return _beden()
    if ne == "klip":
        return _klip(str(a.get("ad") or "").strip(), a)
    return f"HATA: bilinmeyen `ne` ({_kil(ne, 40)}); geçerli olanlar: {', '.join(GECERLI)}."


def _sabit_risk(r: str):
    return lambda _a, _c: r


ARACLAR = (
    Arac(
        ad="kendime_bak",
        tarif=("Kendi bedenine ve hareketlerine DIŞARIDAN bakarsın. ne='klip' + ad: bir klibi (hazır hareketin adı ya da kendi "
               "uydurduğun own_… kimliği; taslak da olur) birkaç an × birkaç bakış açısıyla çizilmiş TEK görüntü olarak görürsün; "
               "yanında ölçüler gelir (süre, en çok oynayan kemikler, ayaklar yerden kalkıyor mu, kalça yer değiştiriyor mu, "
               "başlangıç-bitiş duruşu, ani dönüşler; ayrıca durağan bir görüntünün gösteremediği şeyler: her elin hangi "
               "yükseklikte kaç kez kaç cm sağa-sola/yukarı-aşağı gidip geldiği, elin önden bakışta yüzü örtüp örtmediği, en "
               "hızlı an, başın eğilip dönmesi, gövde eğimi). Vermezsen 6 an × 2 bakış, tüm klip; istersen kare (2-12), bakis "
               "(onden, yandan, arkadan, ucceyrek, ustten; en çok 3), baslangic_sn/bitis_sn (klibin yalnız bir kısmına: hızlı "
               "salınımlar için dar aralık + çok kare) ve yakin (tam, ust_beden, eller, yuz) verirsin. ne='beden': şu anki duruşunun durum satırları ve o duruşun taban "
               "klibinin üç yönden YENİDEN ÇİZİMİ. ne='liste': hareket dağarcığın, her birinin ne yaptığı, hangilerinin senin "
               "olduğu, hangilerinin kapalı olduğu ve nedeni. Görüntü bir KAMERA değil yeniden çizimdir (canlı bedenin "
               "penceresi ekran görüntüsüne bilerek çıkmaz; canlı duruşun bakış, nefes, jest ve ifadesi çizilmez); metin "
               "bunu her seferinde söyler. Uydurduğun hareketi saklamadan önce, bir klip tuhaf görünüyorsa ya da kendi "
               "görünüşün sorulunca tahmin etmek yerine bununla bak. Çizemezse nedenini söyler: görmediğini görmüş gibi anlatma. "
               "Yalnız okur; her bakış bir görüntü kadar maliyetlidir. Görev motorunda görüntü eklenemez, yalnız ölçüler gelir."),
        sema={"type": "object",
              "properties": {"ne": {"type": "string", "enum": list(GECERLI),
                                    "description": "klip: bir klibin çizimi + ölçüleri (ad ister); beden: şu anki duruşun; liste: hareket dağarcığın."},
                             "ad": {"type": "string",
                                    "description": "klip: bakılacak klibin kimliği (liste'de yazar; kendi hareketin own_… ile başlar)."},
                             "kare": {"type": "integer", "minimum": 2, "maximum": 12,
                                      "description": "klip: görüntüdeki an sayısı (varsayılan 6; kare × bakış en çok 24)."},
                             "bakis": {"type": "array", "maxItems": 3,
                                       "items": {"type": "string", "enum": ["onden", "yandan", "arkadan", "ucceyrek", "ustten"]},
                                       "description": "klip: hangi yönlerden (varsayılan: önden + hareketin ağırlıklı kolunun yanı)."},
                             "baslangic_sn": {"type": "number", "minimum": 0,
                                              "description": "klip: bakılacak aralığın başı (sn); anlar ve ince ölçüm yalnız bu aralığı kapsar."},
                             "bitis_sn": {"type": "number", "minimum": 0,
                                          "description": "klip: bakılacak aralığın sonu (sn)."},
                             "yakin": {"type": "string", "enum": ["tam", "ust_beden", "eller", "yuz"],
                                       "description": "klip: kamera neyi çerçeveler (varsayılan tam beden)."}},
              "required": ["ne"]},
        yurut=_kendime_bak,
        etki="okuma",
        aileler=("hareket",),
        kanallar=_KAN, grup="yeni", sira=3900, kendi_cikti=True,   # appended at the very end (golden prefix intact)
        eski_risk=_sabit_risk("R0"),
    ),
)
