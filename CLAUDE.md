# CLAUDE.md — Lucy Projesi (Claude Desktop Bağlam Dosyası)

> Son güncelleme: 2026-11-17
> Bu dosya Claude Desktop (Filesystem MCP) tarafından otomatik okunur.

## Proje
Lucy, Windows masaüstünde yaşayan, VRM model tabanlı, otonom 3D AI Companion.
Python backend + Three.js/VRM frontend + Qt şeffaf pencere.

## Göreve Başlarken (ZORUNLU)
1. `AI_HANDOFF.md` dosyasını oku — güncel durum ve sıradaki iş burada.
2. `MODULE_MAP.md` dosyasını oku — hangi özellik hangi dosyada.
3. `ARCHITECTURE.md` dosyasını oku — mimari büyük resim.
4. **Tüm projeyi tarama.** Ağır klasörleri (`data/browser_profile`, `.venv`, `model`, `logs`, `node_modules`) asla listeleme.

## Görevi Bitirirken (ZORUNLU)
1. `AI_HANDOFF.md` dosyasını güncelle.
2. Hangi dosyaları değiştirdiğini, sıradaki adımı yaz.
3. Testleri çalıştırmayı unutma: `python tests/run_all.py`
4. Lint: `python tools/lint.py` (commit kancası da çalıştırır; dişli tavanlarını yükseltme).

## Kilo Code ile Eşgüdüm
Bu projede Kilo Code ile dönüşümlü çalışıyoruz. `AI_HANDOFF.md` ortak hafızamızdır.
Birbirimizin değişikliklerini ezmeyin; önce handoff dosyasını okuyun.

## Önemli Dosyalar
- `docs/YOL_HARITASI.md` — Faz planı ve değişmez ilkeler
- `docs/LUCY_STATE_CONTRACT.md` — Poz/duygu/izin sözleşmesi
- `main.py` — Başlatıcı (62 satır); sohbet döngüsü `mind/dialog_loop.py`
- `run_jarvis3d.py` — süreç başlatma + pencere kabuğu (270 satır); davranışlar `body/` mixin'lerinde
- `core/brain.py` — Merkezi beyin (Faz 2'ye kadar dokunma)
- `core/posture/` — Duruş otoritesi (dokunma)
- `core/mind/` — Zihin katmanı (dokunma)
- `frontend/js/vrm/` — VRM motoru (Faz 2'ye kadar dokunma)