import sqlite3
from core.jarvis_log import swallowed as _swallowed
import hashlib
from pathlib import Path

_JARVIS_DB = Path(__file__).resolve().parent.parent / "memory" / "jarvis.db"

def _init_worker_db():
    try:
        with sqlite3.connect(_JARVIS_DB, timeout=10.0) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS worker_cache (
                    task_hash TEXT PRIMARY KEY,
                    task_text TEXT NOT NULL,
                    last_result TEXT NOT NULL,
                    hit_count INTEGER DEFAULT 1,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
    except Exception:
        _swallowed()

def _get_cached_worker_result(task_text: str):
    try:
        _init_worker_db()
        h = hashlib.sha256(task_text.strip().lower().encode("utf-8")).hexdigest()[:24]
        with sqlite3.connect(_JARVIS_DB, timeout=10.0) as db:
            row = db.execute("SELECT last_result FROM worker_cache WHERE task_hash = ?", (h,)).fetchone()
            if row:
                db.execute("UPDATE worker_cache SET hit_count = hit_count + 1, updated_at = CURRENT_TIMESTAMP WHERE task_hash = ?", (h,))
                return row[0]
    except Exception:
        _swallowed()
    return None

def _save_worker_to_db(task_text: str, result_text: str):
    try:
        _init_worker_db()
        h = hashlib.sha256(task_text.strip().lower().encode("utf-8")).hexdigest()[:24]
        with sqlite3.connect(_JARVIS_DB, timeout=10.0) as db:
            db.execute("""
                INSERT INTO worker_cache (task_hash, task_text, last_result, hit_count, updated_at)
                VALUES (?, ?, ?, 1, CURRENT_TIMESTAMP)
                ON CONFLICT(task_hash) DO UPDATE SET
                    last_result = excluded.last_result,
                    hit_count = worker_cache.hit_count + 1,
                    updated_at = CURRENT_TIMESTAMP
            """, (h, task_text.strip(), result_text.strip()))
        from memory.database import save_message
        save_message("system", f"[Arka Plan İşçi Raporu - {task_text.strip()}]: {result_text.strip()}")
    except Exception:
        _swallowed()
import random
import time
from collections import deque
from datetime import datetime
import re, threading, uuid
from core.live_voice import generate_live_reaction
from core.tool_synthesizer import synthesize_and_run

_TASKS: dict[str, dict] = {}
_COMPLETED_QUEUE: deque[dict] = deque(maxlen=20)  # tüketim: main._drain_bg_events
_LOCK = threading.Lock()
_SPEAKER_REF = None

_BG_TRIGGER_RE = re.compile(
    r"\b(arka\s+planda\s+(?:yap|baslat|calistir|hallet|halle|kur|olustur|incele)|betik\s+yaz|kod\s+yaz\s+ve\s+calistir|otomasyon\s+yap|arac\s+yaz|hesapla\s+ve\s+bildir|dosyalari\s+duzenle|tarama\s+yap)\b",
    re.I,
)
_STATUS_RE = re.compile(
    r"^(?:arka\s+plan\s+(?:durumu|gorevleri)|isci\s+ajan\s+durumu|gorevler\s+ne\s+durumda|biten\s+gorev\s+var\s+mi)$",
    re.I,
)
# Durum sorusu ("arka planda çalışan görev var mı?") görev başlatma değildir;
# reflex'ten None dönüp beyin (job_management) yanıtlar.
_STATUS_QUERY_RE = re.compile(
    r"\b(?:arka\s+planda|isci\s+ajan)\b.*\b(?:gorev|is)\b.*\b(?:var\s*mi|ne\s*durumda|durum|ne)\b",
    re.I,
)


def bind_worker_speaker(speaker) -> None:
    global _SPEAKER_REF
    _SPEAKER_REF = speaker

def pop_completed_notifications() -> list[dict]:
    items = []
    with _LOCK:
        while _COMPLETED_QUEUE:
            items.append(_COMPLETED_QUEUE.popleft())
    return items

def spawn_background_task(task_text: str, speaker=None) -> dict:
    task_id = uuid.uuid4().hex[:6]
    active_speaker = speaker or _SPEAKER_REF
    with _LOCK:
        _TASKS[task_id] = {
            "id": task_id,
            "task": task_text,
            "status": "running",
            "started_at": datetime.now().strftime("%H:%M:%S"),
            "result": None,
        }

    def _worker():
        res = synthesize_and_run(task_text)
        summary = res.get("summary") or "İşlem tamamlandı."
        spoken = generate_live_reaction(
            f"Arka planda verdiğin '{task_text}' görevi bitti. Sonuç: {summary}. Bunu Eray'a kısa, doğal ve duygulu şekilde bildir.",
            f"Arka plan görevi tamamlandı... {summary}",
        )
        with _LOCK:
            _TASKS[task_id]["status"] = "done" if res.get("ok") else "error"
            _TASKS[task_id]["result"] = summary
            _COMPLETED_QUEUE.append({"id": task_id, "task": task_text, "spoken": spoken, "raw": res})

        print(f"\n[İŞÇİ AJAN #{task_id} BİTTİ] > {spoken}")
        if active_speaker is not None:
            try:
                if hasattr(active_speaker, "is_speaking") and active_speaker.is_speaking():
                    waited = 0.0
                    while active_speaker.is_speaking() and waited < 1.2:
                        time.sleep(0.05)
                        waited += 0.05

                    if active_speaker.is_speaking():
                        start_idx = getattr(active_speaker, "_spoken_word_idx", getattr(active_speaker, "_word_index", None))
                        word_wait = 0.0
                        if start_idx is not None:
                            while active_speaker.is_speaking() and word_wait < 0.65:
                                cur_idx = getattr(active_speaker, "_spoken_word_idx", getattr(active_speaker, "_word_index", start_idx))
                                if cur_idx != start_idx:
                                    break
                                time.sleep(0.005)
                                word_wait += 0.005
                        else:
                            time.sleep(0.32)

                        # Kelime bittiği milisaniyede sıfır gecikmeyle kes
                        active_speaker.stop()
                        wait_stop = 0.0
                        while active_speaker.is_speaking() and wait_stop < 1.2:
                            time.sleep(0.04)
                            wait_stop += 0.04
                        time.sleep(0.18)

                        for attr in ("_stop_event", "_interrupt_event"):
                            ev = getattr(active_speaker, attr, None)
                            if ev is not None and hasattr(ev, "clear"):
                                ev.clear()

                        intr = active_speaker.get_last_interrupt() if hasattr(active_speaker, "get_last_interrupt") else None
                        rem = (intr.get("remaining") or "").strip() if intr else ""
                        parts = rem.split(None, 1)
                        clean_rem = parts[1].strip() if len(parts) > 1 and len(parts[0]) <= 3 else rem
                        # generate_live_reaction modül başında import edilir; burada
                        # yerel import yapmak Python'da adı local yapıp satır 108'de
                        # UnboundLocalError'a yol açıyordu.
                        _intro = generate_live_reaction(
                            "Konuşurken arka plandaki görev sonucu geldi, Eray'ın sözünü bölmeden nazikçe araya giriyorsun.",
                            fallback="Aa, tam bu sırada...",
                            cache_key="worker_intro"
                        )
                        if len(clean_rem) > 8:
                            _resume = generate_live_reaction(
                                "Az önce araya girdin, şimdi yarım kalan önceki cümlene geri dönüyorsun.",
                                fallback="Nerede kalmıştık, ha...",
                                cache_key="worker_resume"
                            )
                            spoken = f"{_intro} {spoken.rstrip('.!')}! {_resume} {clean_rem}"
                        else:
                            spoken = f"{_intro} {spoken}"

                active_speaker.speak(spoken, block=True, interrupt=False)
            except Exception as _sp_err:
                print(f"[İŞÇİ AJAN SES HATASI] > {_sp_err}")

    threading.Thread(target=_worker, daemon=True).start()
    ack = generate_live_reaction(
        f"Eray arka planda '{task_text}' görevini başlattı. Sohbete devam edebileceğini, bitince haber vereceğini söyle.",
        "Tamamdır, arka planda başlattım... bitince hemen haber vereceğim!",
        cache_key="app_open",
    )
    return {"handled": True, "task_id": task_id, "answer": ack}

def try_worker_reflex(raw_text: str) -> dict | None:
    raw = (raw_text or "").strip()
    if not raw:
        return None
    low = raw.replace("İ", "i").replace("I", "ı").casefold().translate(str.maketrans("çğıöşü", "cgiosu"))

    if _STATUS_RE.match(low.strip(" .,!?")):
        with _LOCK:
            running = [t for t in _TASKS.values() if t["status"] == "running"]
            done = [t for t in _TASKS.values() if t["status"] != "running"]
        if running:
            return {"handled": True, "answer": f"Şu an arka planda {len(running)} görev çalışıyor... bitince hemen söyleyeceğim."}
        if done:
            last = done[-1]
            return {"handled": True, "answer": f"Aktif görev yok; en son '{last['task']}' tamamlandı: {last['result']}"}
        return {"handled": True, "answer": "Şu an arka planda çalışan bir işçi ajan görevi yok."}

    # Durum sorusu: görev başlatma değil, beyin yanıtlasın.
    if _STATUS_QUERY_RE.search(low):
        return None


    if _BG_TRIGGER_RE.search(low):
        return spawn_background_task(raw)

    return None