# 🗺️ Lucy Modül Keşif Haritası

> Son güncelleme: 2026-11-17
> "X özelliğini değiştirmek veya eklemek için doğrudan şu dosyaya git."

## Ruh (Kişilik & Duygu)

| Değiştirilecek / Eklenecek | Dosya |
|:---|:---|
| Lucy'nin konuşma tonu / kişiliği / kimliği | `core/persona.py` → `config/persona.yaml` |
| Duygu tetikleyicileri (övgü/hakaret/özür algılama) | `core/mood.py` (tetikleyici regex'leri) |
| Bağ aşamaları (new→friend→close→partner) | `core/mood.py` (bond_stages) |
| Kıskançlık / AI penceresi algılama | `core/jealousy_guard.py` |
| Barışma aşamaları (cold_break→softening→peace) | `core/repair_loop.py` |
| Kullanıcı kuralı ("sus", "konuşma") | `core/self_control.py` |
| Veto / trip atma mekaniği | `core/veto_gate.py` |
| Güvenlik kill switch | `core/safety_shield.py` |
| **API erişim kapısı: Origin/Host (CSRF, WS ele geçirme, DNS rebinding) + LAN token** | `core/api_auth.py` + `server._guard_reason` |
| Araç onay kapısı (PowerShell olumlu liste, betik/başlangıç yazımı, dış içerik sonrası yazma) | `core/brain_exec._needs_approval` + `core/brain_policy.py` |
| Yaşam döngüsü: tek kapanış yolu + beyin süpervizörü + durum | `core/lifecycle.py` |
| **Uçtan uca gecikme (konuşma sonu → ilk ses), p50/p95** | `core/latency.py` (+ `listener.listen_once`, `speaker._play_wav_bytes`, `brain.ask`) |
| Prompt sırası + dinamik bağlam bütçesi | `core/brain.py` (`_fit_budget`, `_sanitize_history`, `_ask_impl` mesaj dizilimi) |
| LLM zaman aşımları (amaç başına, akış ilk parça) + akış usage | `core/llm_gateway.py` (`PURPOSE_TIMEOUT`, `_stream_timeout`) |
| Beyin yardımcıları: bağlam bütçesi, prompt sürümü (`prompt_v`), güvenli araç argümanı | `core/brain_prompt.py` |
| Bellek geri çağırma (Türkçe kök `stem_tr`, arka plan embedding senkronu, devam sorusu bağlamı) | `memory/retrieval.py` |
| Saklama süresi + "her şeyi unut" (iki adımlı onay) | `memory/retention.py` (komut: `core/self_control.apply` başında) |
| **Değerlendirme seti** (çevrimdışı: hitap/etkinlik/bellek/unutma; `--live`: görev/bellek kullanımı/üslup hakemi) | `tools/eval.py` → `logs/eval/` |
| Lint kapısı + dişli (tavanlar yalnız aşağı) + mypy hedefleri | `tools/lint.py`, `pyproject.toml` |
| Bağımlılık kilidi üret/denetle | `tools/freeze_deps.py` → `requirements.lock` |
| pre-commit kancası (lint + hızlı testler) | `.githooks/pre-commit` (`git config core.hooksPath .githooks`) |
| Hitap algılama ("Jarvis/Lucy" diye seslenme) | `core/addressee.py` |

## Zihin (Düşünce & Konuşma)

| Değiştirilecek / Eklenecek | Dosya |
|:---|:---|
| Kendi kendine konuşma (iç ses) sıklığı | `core/inner_monologue.py` |
| İnisiyatif / otonom davranış kararları | `core/mind/initiative.py` |
| Duyguya bağlı jest seçimi (LLM [anim] süzgeci) | `core/mind/gesture.py` |
| Cümle tekrar etme hassasiyeti | `core/mind/repeat_guard.py` |
| Konuşma izni (ne zaman susar) | `core/mind/voice_gate.py` |
| "Yaptım" diyebilme (eylem doğrulama) | `core/mind/action_ledger.py` |
| Jest seçimi (el sallama, eğilme, dans...) | `core/mind/gesture.py` |
| Poke/headpat/grab/drop tepkisi | `core/interaction_react.py` |
| Birlikte izleme yorumları | `core/watch_react.py` |
| Hızlı refleks (router/critic atlamalı) | `core/fast_reflex.py` |
| Sohbet turu yönetimi (şerit, barge-in) | `core/turn/pipeline.py` |
| Intent sınıflandırma (chat/vision/web/computer) | `core/router.py` |
| Sohbet hızlı şerit (LLM'siz sınıflandırma) | `core/fast_lane.py` |
| Bellek / sohbet geçmişi | `memory/database.py` |
| Bilgi tabanı / arama | `memory/retrieval.py`, `memory/embeddings.py` |
| Beceri öğrenme | `memory/learner.py`, `core/skill_learner.py` |
| Zamanlanmış görev / hatırlatıcı | `core/scheduler.py` |

## Algı (Duyular)

| Değiştirilecek / Eklenecek | Dosya |
|:---|:---|
| **Omni-Watch: 7/24 ekran algısı (tek yakalama döngüsü, gizlilik duraklaması, başlık geçmişi)** | `perception/omni_watch.py` |
| Ekran kare halkası (son 3 dk, RAM) | `perception/frame_ring.py` |
| Sistem sesi halkası + ses istatistikleri (son 3 dk, RAM) | `perception/audio_ring.py` |
| 0 token ilginçlik skoru (ağırlıklar, sönümler) | `perception/interest.py` |
| İlginç anda kolaj VLM + istek üzerine transkript | `perception/attention.py` |
| Lucy pencerelerini ekran yakalamadan dışlama | `core/pet_windows.py` (`exclude_from_capture`) |
| Ekran değişim algılama (Omni kapalıyken) | `core/screen_watcher.py` |
| Pano (clipboard) izleme | `core/clipboard_watcher.py` |
| Ses algılama / mikrofon / STT | `voice/listener.py` |
| Seslendirme / TTS | `voice/speaker.py` |
| Telefon STT | `voice/phone_stt.py` |
| Canlı tepki ses üretimi | `core/live_voice.py` |
| Video/medya oynatma algılama | `tools/video.py` |
| Sistem sesi algılama | `tools/video_audio.py` |
| Aktif pencere takibi | `tools/window_state.py` |
| UI erişilebilirlik ağacı | `tools/ui_tree.py` |

## Beden (Fizik & Görünüm)

| Değiştirilecek / Eklenecek | Dosya |
|:---|:---|
| Duruş otoritesi (hangi poz, ne zaman) | `core/posture/machine.py`, `core/posture/__init__.py` |
| Yürüme / derinlik / düşme fiziği | `run_jarvis3d.py` (_pump_moves, _handle_cmd) |
| Pencere kenarı oturma fiziği | `run_jarvis3d.py` (_tick_sitting, _sit_on_ledge) |
| Tutma / sürükleme / poke / drop | `run_jarvis3d.py` (eventFilter, _start_drop) |
| Pencere algılama (ledge detection) | `core/pet_windows.py` |
| Fizik parametreleri (hız, derinlik) | `core/pet_physics.py` |
| Masaüstünde yürüyüp tıklama | `core/physical_tasks.py` |
| Hareket / jest motoru | `frontend/js/vrm/movementController.js` |
| Yüz ifadeleri / lip-sync | `frontend/js/vrm/face.js` |
| Konuşma jestleri (otomatik el/baş) | `frontend/js/vrm/speechGesture.js` |
| Bakış / imleç takibi | `frontend/js/vrm/gazeController.js` |
| SpringBone (saç/etek fiziği, 71 eklem) | `frontend/js/vrm/springBoneTuner.js` |
| Bacak collider fiziği | `frontend/js/vrm/springColliders.js` |
| Tutulma/sallanma çoklu kemik fiziği | `frontend/js/vrm/heldPhysics.js` |
| Boşta kalma koreografisi | `frontend/js/vrm/idleChoreography.js` |
| Fizik pozları (grabbed/falling/landing) | `frontend/js/vrm/physicsStates.js` |
| Animasyon paketi yükleme | `frontend/js/vrm/animationPack.js`, `frontend/js/vrm/packedClips.js` |
| VRM model yükleme | `frontend/js/vrm/vrmLoader.js` |
| Qt pencere yönetimi | `run_jarvis3d.py` (DesktopPetWindow) |

## Eylem (Dijital Dünya)

| Değiştirilecek / Eklenecek | Dosya |
|:---|:---|
| Bilgisayar kontrolü (tıklama, klavye) | `tools/computer.py` |
| Tarayıcı kontrolü | `tools/browser.py` |
| Yerel işlemler (medya, uygulama) | `tools/local.py` |
| Web arama / fetch | `tools/web.py` |
| Görüntü analizi / ekran okuma | `tools/vision.py` |
| Masaüstü ikon algılama | `tools/desktop_icons.py` |
| Ses klonlama (Fish.AI) | `tools/fish_voice.py` |
| YouTube kontrolü | `tools/youtube_fast.py` |
| MCP araç yöneticisi | `tools/mcp_manager.py` |

## Altyapı

| Değiştirilecek / Eklenecek | Dosya |
|:---|:---|
| Tüm olay haberleşmesi | `core/nervous_system/event_bus.py` |
| Tekil bilinç durumu (RAM) | `core/nervous_system/consciousness.py` |
| LLM ağ geçidi | `core/llm_gateway.py` |
| Ayar katmanı | `core/config.py` |
| Durum şeması / migration | `core/state_schema.py` |
| İzin / mod yönetimi | `core/state_manager.py` |
| Modül manifest sistemi | `core/modules.py` |
| Ajan olay sistemi | `core/agent_events.py` |
| Duygu → avatar senkronizasyonu | `core/emotion_sync.py` |
| Karakter fiziksel durumu (disk) | `core/self_state.py` |
| Kişilik / kimlik tanımı | `core/persona.py` |
| Sistem günlüğü | `core/system_log.py`, `core/jarvis_log.py` |
| Metrik / performans | `core/metrics.py` |
| Başlatıcı (mod seçimi, Jarvis kurulumu, lifecycle kayıtları) | `main.py` |
| Masaüstü penceresi: süreç başlatma + `DesktopPetWindow.__init__` | `run_jarvis3d.py` |
| Pencere sabitleri + log yardımcıları + sanal ekran sınırı | `body/pet_config.py` |
| Pencere geometrisi / derinlik (ileri-geri yürüme boyutu) | `body/geometry.py` |
| JS köprüsü, pencere komut kuyruğu (`_handle_cmd`), poz kaydı | `body/bridge.py` |
| Tıklama/sürükleme olayları, tutma/dürtme yoklaması, imleç takibi | `body/touch.py` |
| Yürüme pompası, bırakma fiziği, inisiyatif gezinmesi | `body/locomotion.py` |
| Pencere kenarına/üstüne oturma, takip, kalkma | `body/ledge.py` |
| **Sesli/yazılı sohbet döngüsü** (`run_voice_mode`, `run_text_mode`, arka plan olayları, cevap bekleme) | `mind/dialog_loop.py` |
| Başlatıcı (masaüstü penceresi) | `run_jarvis3d.py` |
| HTTP/WS sunucu | `server.py` |
| Frontend-backend köprüsü | `jarvis_bridge.py` |