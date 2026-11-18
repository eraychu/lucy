import json, os, re, subprocess, sys
from datetime import datetime
from config.settings import DEEPSEEK_API_KEY
from core.llm_gateway import make_client

_GEN_DIR = os.path.join("tools", "generated")
_REG_PATH = os.path.join("data", "synthesized_tools.json")
_ds = make_client("planner", timeout=20.0) if DEEPSEEK_API_KEY else None  # geçit: yedek zincir + metrik

def _load_registry() -> list[dict]:
    if not os.path.exists(_REG_PATH):
        return []
    try:
        with open(_REG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []

def _save_registry(items: list[dict]) -> None:
    os.makedirs(os.path.dirname(_REG_PATH), exist_ok=True)
    with open(_REG_PATH, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)

def synthesize_and_run(task_description: str, save_name: str = "") -> dict:
    # G-SEC (b) kapalı-güvenli koruma: bayrak kapalıysa hiçbir çağıran bu yoldan kod çalıştıramaz.
    from core.worker_agent import synthesis_enabled
    if not synthesis_enabled():
        return {"ok": False, "summary": "Onaysız kod üretip çalıştırma güvenlik nedeniyle kapalı (G-SEC)."}
    if not _ds:
        return {"ok": False, "summary": "Kod üretici API anahtarı bulunamadı."}

    sys_p = (
        "Sen Windows üzerinde çalışan uzman bir Python otomasyon mühendisisin. "
        "Kullanıcının istediği görevi yerine getiren temiz, bağımsız, standart kütüphane ağırlıklı bir Python betiği yaz. "
        "SADECE geçerli JSON döndür: {\"slug\": \"kisa_dosya_adi\", \"code\": \"python kodu\", \"summary_prompt\": \"çıktıyı 1 cümlede özetle\"}. "
        "Kod çalıştığında sonucu print() ile kısa ve net Türkçe olarak ekrana basmalı. "
        "Asla input() kullanma, sistemi bozacak yıkıcı komutlar (format, del /s C:\\ vb.) yazma."
    )
    try:
        r = _ds.chat.completions.create(
            model="deepseek-chat",
            messages=[{"role": "system", "content": sys_p}, {"role": "user", "content": task_description}],
            response_format={"type": "json_object"},
            temperature=0.1,
            max_tokens=1400,
        )
        obj = json.loads(r.choices[0].message.content or "{}")
        slug = re.sub(r"[^a-z0-9_]", "_", (save_name or obj.get("slug") or "auto_task").lower()).strip("_")[:40]
        code = (obj.get("code") or "").strip()
        if not code:
            return {"ok": False, "summary": "Görev için çalıştırılabilir kod üretilemedi."}

        os.makedirs(_GEN_DIR, exist_ok=True)
        script_path = os.path.join(_GEN_DIR, f"{slug}_{datetime.now().strftime('%H%M%S')}.py")
        with open(script_path, "w", encoding="utf-8") as f:
            f.write(code)

        proc = subprocess.run(
            [sys.executable, script_path],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=25,
        )
        out = (proc.stdout or "").strip()
        err = (proc.stderr or "").strip()

        if proc.returncode != 0:
            # Hata aldıysa 1 kez otomatik onarım dene
            fix_r = _ds.chat.completions.create(
                model="deepseek-chat",
                messages=[
                    {"role": "system", "content": sys_p},
                    {"role": "user", "content": f"Görev: {task_description}\nÖnceki kod hata verdi:\n{err}\nKodu düzeltip tekrar JSON döndür."},
                ],
                response_format={"type": "json_object"},
                temperature=0.1,
                max_tokens=1400,
            )
            fix_obj = json.loads(fix_r.choices[0].message.content or "{}")
            fixed_code = (fix_obj.get("code") or "").strip()
            if fixed_code:
                with open(script_path, "w", encoding="utf-8") as f:
                    f.write(fixed_code)
                proc = subprocess.run([sys.executable, script_path], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=25)
                out = (proc.stdout or "").strip()
                err = (proc.stderr or "").strip()

        if proc.returncode == 0:
            reg = _load_registry()
            reg.append({
                "slug": slug,
                "task": task_description,
                "script": script_path,
                "created_at": datetime.now().isoformat(timespec="seconds"),
            })
            _save_registry(reg[-30:])
            return {"ok": True, "script": script_path, "output": out[:600], "summary": out[:280] or "Görev başarıyla tamamlandı."}

        return {"ok": False, "script": script_path, "output": err[:400], "summary": f"Betik hata verdi: {err.splitlines()[-1] if err else 'Bilinmeyen hata'}"}
    except Exception as e:
        return {"ok": False, "summary": f"Araç üretimi başarısız oldu: {e}"}