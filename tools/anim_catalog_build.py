"""Animasyon kataloğu üretici — Aşama 5a, ADR-021 adım 1 (SALT OKUNUR türetme; davranış değişmez).

87 klip tek `frontend/animations/animations.pak` içinde; üst bilgi yalnız ad/süre/izler. Kategori, döngü,
katman, başlangıç/bitiş pozu hiçbir yerde yoktu; JS tabloları dağınık sabit yollar tutuyordu. Bu araç:

- pak'tan: süre, kök hareket, kemik kümesi (tam / üst gövde), kalça Y başlangıç/bitiş → poz tahmini,
- klasörden: kaynak ailesi,
- JS kaynak METNİNDEN (değiştirmeden): hangi tablolarda kullanıldığı → anlam kategorisi, döngü, katman,
- rapor: kopya şüphesi, hiç kullanılmayan klipler,

türetip `frontend/animations/catalog.json` yazar. Pak özeti (sha256) saklanır: pak değişip katalog yenilenmezse
test yakalar. JS'in kataloğu okuması (ADR-021 adım 2) kilitli `frontend/js/vrm/*` dosyalarına dokunur; ayrı iş.

Kullanım:  python -m tools.anim_catalog_build [--check]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.anim_pack_inspect import PACK, hips_y, load  # noqa: E402

CATALOG = ROOT / "frontend" / "animations" / "catalog.json"
JS_SOURCES = ["frontend/js/avatar.js", "frontend/js/vrm/idleChoreography.js", "frontend/js/vrm/speechGesture.js",
              "frontend/js/vrm/interactionController.js", "frontend/js/debugPanel.js"]
LEG_BONES = {"leftUpperLeg", "rightUpperLeg", "leftLowerLeg", "rightLowerLeg", "leftFoot", "rightFoot"}
# JS tablosu → (anlam kategorisi, döngü, katman). Katman "auto" ise kemik kümesinden.
TABLE_ROLES = {
    "POSE_BASE": ("poz tabanı", True, "full"),
    "CLIPS": ("eylem", False, "auto"),
    "ACTION_CLIPS": ("eylem", False, "auto"),
    "BEHAVIORS": ("boşta koreografi", False, "full"),
    "POOLS": ("konuşma jesti", False, "upper"),
    "PET_POOL_LOVE": ("etkileşim", False, "upper"),
    "PET_POOL_ANGRY": ("etkileşim", False, "upper"),
    "MOOD_HAPPY_POOL": ("etkileşim", False, "upper"),
    "ACTIONS": ("hata ayıklama paneli", False, "auto"),
}


def family(key: str) -> str:
    if "/Gestures Pack Basic/" in key:
        return "mixamo jest paketi"
    if "/female_locomotion_pack/" in key:
        return "mixamo hareket paketi"
    if key.startswith("animations/vrma_gen/mixamo/"):
        return "mixamo"
    if key.startswith("animations/vrma_xr/"):
        return "xr"
    return "el yapımı (vrma)"


def pose_of(h: float | None) -> str:
    if h is None:
        return "bilinmiyor"
    if h >= 0.8:
        return "ayakta"
    if h >= 0.35:
        return "oturuyor"
    return "yerde/yatıyor"


def js_usages() -> dict[str, list[str]]:
    """{klip anahtarı: ["dosya:TABLO", ...]} — kaynak metinden; sabit önek + 'ad.vrma' birleştirmesi çözülür."""
    out: dict[str, list[str]] = {}
    for rel in JS_SOURCES:
        path = ROOT / rel
        if not path.exists():
            continue
        src = path.read_text(encoding="utf-8")
        prefixes = dict(re.findall(r"const\s+(\w+)\s*=\s*'(animations/[^']*/)'", src))
        # Yardımcı fonksiyon: const G = (n) => BASE + n + '.vrma'  →  G('ad')
        helpers = {f: prefixes[b] for f, b in
                   re.findall(r"const\s+(\w+)\s*=\s*\(\w+\)\s*=>\s*(\w+)\s*\+\s*\w+\s*\+\s*'\.vrma'", src)
                   if b in prefixes}
        table = "?"
        for line in src.splitlines():
            m = re.match(r"\s*(?:export\s+)?const\s+(\w+)\s*=\s*[\[{]", line)
            if m:
                table = m.group(1)
            found = re.findall(r"'(animations/[^']+\.vrma)'", line)
            found += [prefixes[p] + name for p, name in re.findall(r"\b(\w+)\s*\+\s*'([^']+\.vrma)'", line)
                      if p in prefixes]
            found += [helpers[f] + name + ".vrma" for f, name in re.findall(r"(?<![\w.])(\w+)\('([^']+)'\)", line)
                      if f in helpers]
            for key in found:
                tag = f"{Path(rel).name}:{table}"
                if tag not in out.setdefault(key, []):
                    out[key].append(tag)
    return out


def build() -> dict:
    raw, index, base = load()
    clips = index.get("clips", {})
    hh = float(index.get("hipsHeight") or 1.0)
    uses = js_usages()
    items = {}
    for key in sorted(clips):
        c = clips[key]
        ys = hips_y(raw, base, c, hh)
        bones = set((c.get("r") or {}).keys())
        upper_only = not (bones & LEG_BONES)
        roles: list[str] = []
        loop = False
        upper_use = False
        for tag in uses.get(key, []):
            role, lp, ly = TABLE_ROLES.get(tag.split(":", 1)[1], ("diğer", False, "auto"))
            if role not in roles:
                roles.append(role)
            loop = loop or lp
            upper_use = upper_use or ly == "upper"
        # Katman: klip yalnız üst gövde kemiği taşıyorsa ya da üst gövde katmanında oynatılıyorsa "upper".
        layer = "upper" if (upper_only or upper_use) else "full"
        items[key] = {
            "name": Path(key).stem,
            "duration": round(float(c.get("d") or 0.0), 3),
            "family": family(key),
            "roles": roles,
            "loop": loop,
            "layer": layer,
            "root_motion": bool(c.get("p")),
            "bones": len(bones),
            "pose_start": pose_of(ys[0] if ys else None),
            "pose_end": pose_of(ys[-1] if ys else None),
            "hips_start": round(ys[0], 3) if ys else None,
            "hips_end": round(ys[-1], 3) if ys else None,
            "used_in": uses.get(key, []),
        }
    dupes: dict[tuple, list[str]] = {}
    for key, it in items.items():
        # Aynı süre + aynı kalça izi uçları + aynı kemik sayısı; sol/sağ ayna çiftleri kopya sayılmaz.
        stem = re.sub(r"(?:^|\s)(left|right)(?:\s|$)", " ", it["name"].lower()).strip()
        sig = (it["duration"], it["hips_start"], it["hips_end"], it["bones"], it["name"].lower() if stem != it["name"].lower() else "")
        dupes.setdefault(sig, []).append(key)
    return {
        "version": 1,
        "pak_sha256": hashlib.sha256(PACK.read_bytes()).hexdigest(),
        "clip_count": len(items),
        "unused": sorted(k for k, it in items.items() if not it["used_in"]),
        "duplicate_suspects": sorted([v for v in dupes.values() if len(v) > 1]),
        "unknown_refs": sorted(k for k in uses if k not in clips),
        "clips": items,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="yazma; katalog güncel mi kontrol et")
    args = ap.parse_args(argv)
    cat = build()
    text = json.dumps(cat, ensure_ascii=False, indent=1) + "\n"
    if args.check:
        same = CATALOG.exists() and CATALOG.read_text(encoding="utf-8") == text
        print("KATALOG GÜNCEL" if same else "KATALOG BAYAT: python -m tools.anim_catalog_build")
        return 0 if same else 1
    CATALOG.write_text(text, encoding="utf-8", newline="\n")
    print(f"{cat['clip_count']} klip | kullanılmayan {len(cat['unused'])} | kopya şüphesi "
          f"{len(cat['duplicate_suspects'])} grup | bilinmeyen JS yolu {len(cat['unknown_refs'])} → {CATALOG}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
