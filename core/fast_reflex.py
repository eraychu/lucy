from core.jarvis_log import swallowed as _swallowed
from core.worker_agent import try_worker_reflex
import re
from core.live_voice import generate_live_reaction, warmup_live_buffers
warmup_live_buffers()
from tools.local import media_control, open_target
from core.skill_learner import handle_skill_utterance

_FOLD = str.maketrans("çğıöşü", "cgiosu")

def _norm(text):
    return (text or "").replace("İ", "i").replace("I", "ı").casefold().strip(" .,!?…").translate(_FOLD)

_MULTI_CLAUSE_RE = re.compile(r"\b(ve\s+sonra|ardindan|bir\s+de|ayrica|ekran|dosya|tarayici|google|arastir|yaz)\b", re.I)
_NEXT_RE = re.compile(r"^(?:(?:lutfen|bir)\s+)?(?:sonraki(?:ne)?|siradaki(?:ne)?|diger(?:ine)?)(?:\s+(?:sarki|parca|muzik)(?:ya|ye|yi)?)?\s*(?:gec|atla|cal)?(?:\s+misin)?$", re.I)
_PREV_RE = re.compile(r"^(?:(?:lutfen|bir)\s+)?(?:onceki(?:ne)?|bir\s+onceki(?:ne)?)(?:\s+(?:sarki|parca|muzik)(?:ya|ye|yi)?)?\s*(?:gec|don|cal)?(?:\s+misin)?$", re.I)
_PAUSE_PLAY_RE = re.compile(r"^(?:muzigi|sarkiyi|videoyu|medyayi)\s*(?:durdur|duraklat|kapat|baslat|devam\s*ettir|cal)$", re.I)
_VOL_UP_RE = re.compile(r"^(?:sesi|muzigin\s+sesini)\s*(?:biraz\s+)?(?:ac|yukselt|artir)$", re.I)
_VOL_DOWN_RE = re.compile(r"^(?:sesi|muzigin\s+sesini)\s*(?:biraz\s+)?(?:kis|azalt|dusur)$", re.I)
_MUTE_RE = re.compile(r"^(?:sesi\s+sustur|sessize\s+al|mute)$", re.I)
_NOW_RE = re.compile(r"^(?:su\s*an\s*)?(?:hangi\s+(?:sarki|parca|muzik)\s+caliyor|ne\s+caliyor|calan\s+sarki\s+ne)$", re.I)
_RESUME_SPEECH_RE = re.compile(r"^(?:(?:az\s+once\s+)?ne\s+diyordun|kaldigin\s+yerden\s+devam\s+et|devam\s+et\s+ne\s+diyordun)$", re.I)
_OPEN_APP_RE = re.compile(r"^(?:(?:lutfen|bana|bir)\s+)?([a-z0-9\s]+?)(?:['’]?(?:i|yi|u|yu|ni|nu|yi))?\s+(?:ac|baslat|calistir)(?:\s+misin)?$", re.I)

_APPS = {
    "spotify": ("spotify", "Spotify"), "chrome": ("chrome", "Chrome"), "google chrome": ("chrome", "Chrome"),
    "opera": ("opera-gx", "Opera GX"), "opera gx": ("opera-gx", "Opera GX"), "operagx": ("opera-gx", "Opera GX"),
    "edge": ("edge", "Edge"), "discord": ("discord", "Discord"), "not defteri": ("not defteri", "Not Defteri"),
    "notepad": ("notepad", "Not Defteri"), "hesap makinesi": ("hesap makinesi", "Hesap Makinesi"),
    "calc": ("calc", "Hesap Makinesi"), "paint": ("paint", "Paint"), "dosya gezgini": ("dosya gezgini", "Dosya Gezgini"),
    "explorer": ("explorer", "Dosya Gezgini"), "vscode": ("vscode", "VS Code"), "vs code": ("vscode", "VS Code"),
    "terminal": ("terminal", "Terminal"), "gorev yoneticisi": ("görev yöneticisi", "Görev Yöneticisi"), "ayarlar": ("ayarlar", "Ayarlar"),
}

def _try_fast_reflex_impl(text, interrupted_context=None):
    _w = try_worker_reflex(text)
    if _w:
        return _w
    raw = (text or "").strip()
    if not raw: return None
    skill_hit = handle_skill_utterance(raw)
    if skill_hit:
        return skill_hit
    if len(raw) > 85: return None
    norm = re.sub(r"^(?:hey\s+|tamam\s+)?(?:jarvis|lucy)[,\s]+", "", _norm(raw)).strip()

    if _RESUME_SPEECH_RE.match(norm) and interrupted_context and interrupted_context.get("remaining"):
        return {"handled": True, "answer": interrupted_context["remaining"], "consume_interrupt": True}
    if _MULTI_CLAUSE_RE.search(norm): return None

    m_app = _OPEN_APP_RE.match(norm)
    if m_app and m_app.group(1).strip() in _APPS:
        alias, name = _APPS[m_app.group(1).strip()]
        from core import tool_result

        if tool_result.is_ok(open_target(alias), "open_target"):   # eskiden "AÇMA HATASI" = açıldı sanılıyordu
            return {"handled": True, "answer": f"{name}: " + generate_live_reaction(f"Eray {name} uygulamasını açmanı istedi, açtın.", "Açtım.", cache_key="app_open")}

    if _NEXT_RE.match(norm):
        media_control("next")
        return {"handled": True, "answer": generate_live_reaction("Eray sıradaki şarkıya geçmeni istedi, geçtin.", "Sıradaki parçaya geçtim.", cache_key="next")}
    if _PREV_RE.match(norm):
        media_control("prev")
        return {"handled": True, "answer": generate_live_reaction("Eray önceki şarkıya dönmeni istedi, döndün.", "Önceki parçaya döndüm.", cache_key="prev")}
    if _PAUSE_PLAY_RE.match(norm):
        media_control("play_pause")
        return {"handled": True, "answer": generate_live_reaction(f"Eray '{raw}' dedi, medyayı duraklattın veya devam ettirdin.", "Hallettim.", cache_key="play_pause")}
    if _VOL_UP_RE.match(norm):
        media_control("volume_up"); media_control("volume_up")
        return {"handled": True, "answer": generate_live_reaction("Eray sesi biraz açmanı istedi, yükselttin.", "Sesi yükselttim.", cache_key="vol_up")}
    if _VOL_DOWN_RE.match(norm):
        media_control("volume_down"); media_control("volume_down")
        return {"handled": True, "answer": generate_live_reaction("Eray sesi biraz kısmanı istedi, alçalttın.", "Sesi kıstım.", cache_key="vol_down")}
    if _MUTE_RE.match(norm):
        media_control("mute")
        return {"handled": True, "answer": generate_live_reaction("Eray sesi susturmanı istedi, sessize aldın.", "Sessize aldım.", cache_key="mute")}
    if _NOW_RE.match(norm):
        info = media_control("now_playing")
        return {"handled": True, "answer": generate_live_reaction(f"Eray şu an ne çaldığını sordu. Bilgi: {info}", info)}
    return None


def try_fast_reflex(text, interrupted_context=None):
    """Faz 2 sarmalayıcı: hızlı yol cevabını ruh haline (grudging) uydurur.

    Veto kararı burada **tüketilmez**; veto kapısı `main` akışında, komutun
    gerçekten uygulanacağı noktada çağrılır (yan etki güvenliği).
    """
    result = _try_fast_reflex_impl(text, interrupted_context)
    if result and result.get("handled"):
        try:
            from soul import veto_gate

            if veto_gate.tone_mode(text) == "grudging":
                result["answer"] = veto_gate.grudging_line(str(result.get("answer") or ""))
                result.setdefault("emotion", "angry")
        except Exception:
            _swallowed()
    return result
