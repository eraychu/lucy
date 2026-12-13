"""Admin personality editor (Eray 2026-11-26): one text block of persona.yaml is replaced as text — comments and every
other value stay byte-identical, a backup is written, broken input leaves the file untouched."""
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

import yaml  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def main():
    tmp = Path(tempfile.mkdtemp(prefix="persona_edit_"))
    (tmp / "config").mkdir()
    target = tmp / "config" / "persona.yaml"
    shutil.copy(ROOT / "config" / "persona.yaml", target)
    from soul import persona, persona_edit
    old_path = persona.PERSONA_PATH
    persona.PERSONA_PATH = target
    try:
        before_raw = target.read_bytes()
        before = yaml.safe_load(before_raw.decode("utf-8"))
        blocks = {b["key"]: b["text"] for b in persona_edit.read_blocks()}
        check({"identity", "irade"} == set(blocks), "iki bölüm okunur (tek ses kaynağı: style.live_system yok)")
        same = persona_edit.write_block("identity", blocks["identity"])
        check(same["ok"] and target.read_bytes() == before_raw, "aynı metin dosyayı değiştirmez")

        yeni = "Sen Lucy'sin.\n\n  Girintili satır: iki nokta, # diyez, {user} ve \"tırnak\" içerir.\nSon satır."
        r = persona_edit.write_block("irade", yeni)
        check(r["ok"] and r["detail"]["changed"], "blok yazılır")
        after = yaml.safe_load(target.read_text(encoding="utf-8"))
        check(after["irade"].rstrip("\n") == yeni, "metin birebir")
        after["irade"] = before["irade"]
        check(after == before, "başka hiçbir değer değişmedi")
        yorum = [ln for ln in before_raw.decode("utf-8").splitlines() if ln.startswith("#")]
        check(all(ln in target.read_text(encoding="utf-8") for ln in yorum), "yorumlar duruyor")
        check((tmp / "backups" / "persona" / r["detail"]["backup"]).read_bytes() == before_raw, "yedek = eski dosya")

        r2 = persona_edit.write_block("identity", "Kısa kimlik.\nİkinci satır.")
        check(r2["ok"] and persona.identity().strip().startswith("Kısa kimlik."), "kimlik değişti ve canlı okunuyor")
        mid = target.read_bytes()
        check(not persona_edit.write_block("identity", "   \n ")["ok"] and target.read_bytes() == mid, "boş metin reddi")
        check(not persona_edit.write_block("ic_dunya", "x")["ok"], "izinli olmayan bölüm reddi")
        check(not persona_edit.write_block("irade", "x" * 50000)["ok"], "çok uzun metin reddi")
    finally:
        persona.PERSONA_PATH = old_path
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"KISILIK DUZENLEME TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
