# Kilo Code — Lucy Projesi Zorunlu Protokol

## GÖREVE BAŞLARKEN

1. **`AI_HANDOFF.md` dosyasını oku.** Güncel durum, sıradaki iş ve bilinen hatalar burada.
2. **`MODULE_MAP.md` dosyasını oku.** "X özelliğini değiştir" → hangi dosya, tek satırda.
3. **`ARCHITECTURE.md` dosyasını oku.** Mimari büyük resim ve veri akışı.
4. **Tüm projeyi ASLA tarama.** `data/browser_profile`, `.venv`, `model`, `logs`, `node_modules`, `__pycache__` gibi ağır klasörleri listeleme. Sadece ihtiyacın olan dosyaları hedefli oku.

## GÖREVİ BİTİRİRKEN (VEYA LİMİT BİTERKEN)

1. **`AI_HANDOFF.md` dosyasını güncelle.**
   - Bölüm 2'ye: Hangi dosyaları değiştirdiğini yaz.
   - Bölüm 3'e: Sıradaki adımı yaz (Next Immediate Action).
   - Bölüm 1'e: Güncel faz/durum değiştiyse güncelle.
   - Bölüm 4'e: Yeni bir hata keşfettiysen veya canlı test yapıldıysa ekle.
2. **Testleri çalıştır:** `python tests/run_all.py` — kırmızı varsa AI_HANDOFF.md'ye yaz.
3. **Lint:** `python tools/lint.py` — commit'te `.githooks/pre-commit` otomatik çalışır (lint + hızlı testler).
   Dişli tavanlarını (tools/lint.py CEILINGS) ASLA yükseltme; yeni `except Exception: pass` yerine `_swallowed()`.

## CLAUDE DESKTOP İLE EŞGÜDÜM

Bu projede Claude Desktop (Filesystem MCP) ile dönüşümlü çalışıyoruz.
- `AI_HANDOFF.md` ortak hafızamızdır.
- `CLAUDE.md` Claude'un bağlam dosyasıdır.
- Birbirinizin değişikliklerini ezmemek için her göreve handoff dosyasını okuyarak başlayın.

## KİLİTLİ ÇEKİRDEK (FAZ 1 BOYUNCA DOKUNMA)

Şu dosyalar Faz 1 boyunca değiştirilmez (AI_HANDOFF.md Bölüm 5'teki tam liste):
- `frontend/js/vrm/springBoneTuner.js`, `springColliders.js`, `gazeController.js`, `heldPhysics.js`
- `core/posture/machine.py`, `core/posture/__init__.py`
- `core/mind/repeat_guard.py`, `core/mind/voice_gate.py`
- `core/brain.py` + `brain_*.py`
- `main.py`, `run_jarvis3d.py`
- Sadece `import` yolu proxy'si eklenebilir, iç mantık değiştirilmez.