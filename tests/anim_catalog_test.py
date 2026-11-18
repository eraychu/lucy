"""Aşama 5a — animasyon kataloğu (ADR-021 adım 1): pak ile tutarlı, JS tablolarıyla tutarlı, güncel."""
import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def main():
    from core import anim_catalog as A
    from core.posture.machine import BASE_POSTURES
    from tools.anim_pack_list import read_index
    from tools import anim_catalog_build as B

    cat = A.load()
    pak = read_index().get("clips", {})
    check(set(cat["clips"]) == set(pak) and cat["clip_count"] == len(pak) == 87, "katalog = pak (87 klip)")
    check(all(abs(cat["clips"][k]["duration"] - round(float(pak[k]["d"]), 3)) < 1e-6 for k in pak), "süreler eşit")
    sha = hashlib.sha256((ROOT / "frontend" / "animations" / "animations.pak").read_bytes()).hexdigest()
    check(cat["pak_sha256"] == sha, "katalog güncel (pak değiştiyse: python -m tools.anim_catalog_build)")
    check(B.main(["--check"]) == 0, "yeniden üretim aynı çıktıyı verir (JS tabloları değişmedi)")
    check(cat["unknown_refs"] == [], f"JS'teki her klip yolu pak'ta var: {cat['unknown_refs']}")
    js = (ROOT / "frontend" / "js" / "avatar.js").read_text(encoding="utf-8")
    pose_block = js[js.index("const POSE_BASE"):js.index("};", js.index("const POSE_BASE"))]
    keys = re.findall(r"^\s*(\w+):", pose_block, re.M)
    check(keys and set(keys) <= set(BASE_POSTURES), f"POSE_BASE duruşları PostureMachine'de: {keys}")
    sit = cat["clips"]["animations/vrma_gen/mixamo/Sitting_idle.vrma"]
    check(sit["pose_start"] == sit["pose_end"] == "oturuyor" and sit["loop"], "oturma tabanı: oturuyor + döngü")
    idle = cat["clips"]["animations/vrma_gen/mixamo/Idle.vrma"]
    check(idle["pose_start"] == "ayakta" and "poz tabanı" in idle["roles"], "ayakta tabanı")
    check("animations/vrma_gen/mixamo/female_locomotion_pack/Stand To Sit.vrma" in A.transitions("ayakta", "oturuyor"),
          "geçiş klibi bulunur")
    check(len(A.clips_for(pose="oturuyor")) >= 3 and A.by_role("konuşma jesti"), "sorgular")
    print(f"ANIMASYON KATALOGU TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
