# 🗺️ Lucy Modül Keşif Haritası

> Son güncelleme: 2026-11-18 (Beden bölümü `body/*`'a göre düzeltildi; eksik modüller eklendi)
> Durum/hedef için `docs/ARCHITECTURE.md`; ★ planlı bileşenler burada yer almaz (henüz dosyaları yok).
> "X özelliğini değiştirmek veya eklemek için doğrudan şu dosyaya git."

## Ruh (Kişilik & Duygu)

| Değiştirilecek / Eklenecek | Dosya |
|:---|:---|
| Lucy'nin konuşma tonu / kişiliği / kimliği | `soul/persona.py` → `config/persona.yaml` |
| Duygu tetikleyicileri (övgü/hakaret/özür algılama) | `soul/mood.py` (tetikleyici regex'leri) |
| Bağ aşamaları (new→friend→close→partner) | `soul/mood.py` (bond_stages) |
| Kıskançlık / AI penceresi algılama | `soul/jealousy_guard.py` |
| Barışma aşamaları (cold_break→softening→peace) | `soul/repair_loop.py` |
| Kullanıcı kuralı ("sus", "konuşma") | `soul/self_control.py` |
| Veto / trip atma mekaniği | `soul/veto_gate.py` |
| Güvenlik kill switch | `soul/safety_shield.py` |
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
| **Bilgisayar kullanımı ölçümü** (gerçek masaüstü; 14 alanda 69 istek; bağımsız kontrol; varsayılan yalnız listeler, `--run` ile çalışır; ADR-040 CU-1a) | `tools/computer_eval.py` + derlem `tools/computer_eval_cases.py` → `logs/eval/computer_*` |
| Lint kapısı + dişli (tavanlar yalnız aşağı) + mypy hedefleri | `tools/lint.py`, `pyproject.toml` |
| Bağımlılık kilidi üret/denetle | `tools/freeze_deps.py` → `requirements.lock` |
| pre-commit kancası (lint + hızlı testler) | `.githooks/pre-commit` (`git config core.hooksPath .githooks`) |
| Hitap algılama ("Jarvis/Lucy" diye seslenme) | `soul/addressee.py` |
| Takılma izni + konuşma çeşitliliği (bilinç bloğu satırları) | `soul/conversation.py` |
| **Duygu NEDENLERİ** (olay → etki + Türkçe neden), `affect.changed` | `soul/affect/appraisal.py` (+ çekirdek `soul/mood.py` `apply_touch` / `apply_absence` / `on_user_message`) |
| Kırgınlık defteri (neden, şiddet, onarım; özür kısmen onarır) | `soul/affect/grievances.py` |
| Duygunun prompt bloğu / ses tonu + kazanç / avatar ifadesi (tek okuma) | `soul/affect/snapshot.py` (`prompt_block`, `expression`) |

## Zihin (Düşünce & Konuşma)

| Değiştirilecek / Eklenecek | Dosya |
|:---|:---|
| Kendi kendine konuşma (iç ses) sıklığı | `core/inner_monologue.py` |
| İnisiyatif / otonom davranış kararları | `core/mind/initiative.py` |
| **Lucy'nin kanıtlı etkinliği** (ne yapıyorum: odak / duraklatılan / arka plan), `activity.changed` olayı | `core/activity/__init__.py` (kapı), `core/activity/machine.py` (kurallar) |
| Yeni etkinlik türü eklemek (okuma, araştırma, kodlama…) | `core/activity/registry.py` (`register_kind`) + kanıt besleyicisi `activity.start(...)` |
| Video izleme kanıtı (ses + medya penceresi → `watching`) | `core/activity/feeders/media.py` (Omni döngüsü besler) |
| **Eray burada mı / ne zamandır yok / döndü mü**, `presence.changed` | `core/presence/__init__.py` |
| Onay sorusu + onay ayrıştırıcı (ret kazanır) | `mind/approval.py` |
| Uygulama/pencere kapatma (onaysız R1 + doğrulama) | `tools/close_app.py` |
| Araç sonucu ok/hata/ret/engel sınıflandırması | `core/tool_result.py` |
| Gizli bilgi kalıpları (pano süzgeci + tarayıcı tek kaynak) | `core/secret_filter.py` |
| Commit'te / geçmişte gizli bilgi taraması | `tools/secret_scan.py` (`.githooks/pre-commit`) |
| Animasyon kataloğu (klip rolü, poz, katman) | `frontend/animations/catalog.json` ← `tools/anim_catalog_build.py`; okuyucu `core/anim_catalog.py` |
| Bellek depoları ölçümü | `tools/memory_measure.py` |
| Onaysız kod üretme bayrağı (G-SEC b) | `core/worker_agent.py` `synthesis_enabled` (`agents.code_synthesis`) |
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
| Gerçek gülme algısı (YAMNet, gölge mod) + kalibrasyon aracı | `perception/laughter.py`, `tools/laugh_probe.py` |
| Lucy pencerelerini ekran yakalamadan dışlama | `body/pet_windows.py` (`exclude_from_capture`) |
| Ekran değişim algılama (Omni kapalıyken) | `core/screen_watcher.py` |
| Pano (clipboard) izleme | **KALDIRILDI** (2026-11-19, Eray kararı; ekran algısı yeterli). `clipboard_history` tablosu saklama süresiyle silinir |
| Anlatım otoritesi (sürekli anlatım açık mı / garantili durdurma) | `core/narration.py` |
| Geri dönüşüm kutusundan geri getirme (R1, doğrulamalı) | `tools/local.py` `restore_file` |
| Ses algılama / mikrofon / STT | `voice/listener.py` |
| Seslendirme / TTS | `voice/speaker.py` |
| Telefon STT | `voice/phone_stt.py` |
| Canlı tepki ses üretimi | `core/live_voice.py` |
| Video/medya oynatma algılama | `tools/video.py` |
| Sistem sesi algılama | `tools/video_audio.py` |
| Aktif pencere takibi | `tools/window_state.py` |
| UI erişilebilirlik ağacı | `tools/ui_tree.py` |
| Dokunma kanıt kapısı (sahte sallama/hayalet dürtme reddi) | `perception/touch_gate.py` |

## Beden (Fizik & Görünüm)

| Değiştirilecek / Eklenecek | Dosya |
|:---|:---|
| Duruş otoritesi (hangi poz, ne zaman) | `core/posture/machine.py`, `core/posture/__init__.py` |
| Yürüme / derinlik / düşme fiziği | `body/locomotion.py` (`_pump_moves`, `_start_drop`), komut kuyruğu `body/bridge.py` (`_handle_cmd`) |
| Pencere kenarı oturma fiziği | `body/ledge.py` (`_tick_sitting`, `_sit_on_ledge`) |
| Tutma / sürükleme / poke / drop | `body/touch.py` (`eventFilter`, `_begin_grab`) |
| Pencere algılama (ledge detection) | `body/pet_windows.py` |
| Fizik parametreleri (hız, derinlik) | `body/pet_physics.py` |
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
| Qt pencere yönetimi | `run_jarvis3d.py` (`DesktopPetWindow.__init__`) + `body/*` mixin'leri |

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
| MCP araç yöneticisi | `tools/mcp_manager.py` (**kullanılmıyor**; beyin `ComputerMCP`'yi doğrudan kullanır) |
| Bilgisayar kontrolü MCP sunucusu (tıklama/klavye/pencere) | harici üçüncü taraf repo `C:\Users\Eraychu\open-code-computer-use-win` (yol: `tools/computer.py`) |
| Araç şemaları / dağıtım / izin listeleri | `core/brain_tools.py`, `core/brain_exec.py`, `core/brain_policy.py`, `core/tool_policy.py` |
| **Görev Motoru** — tek istekten çok adımlı iş: plan → adım → kanıtla doğrulama → yeniden plan (ADR-041; **kapalı bayrak, canlı yola bağlı değil**) | `core/task_engine/` (`engine.py` yönetici, `planner.py`, `step_runner.py`, `verify.py` doğrulayıcı kaydı, `ws_tools.py` proje araçları, `workspace.py`, `proc.py`, `scan.py`, `mission.py`, `voice.py`, `env_probe.py`) |
| Araç kaydı (ToolSpec: şema, alan, risk, işleyici) — yeni yetenek = bir kayıt | `core/tool_registry.py` |
| Çok amaçlı ajan planı: yetenek kataloğu, `yetenek_ac`, `ise_gec`, risk sınıfları, CU-1…CU-7 (**planlı**; ADR-040) | katalog `core/tool_policy.py`; yeni araçlar **planlı**: `tools/apps.py` (`open_app`, CU-1d), `tools/windows_ctl.py` (`window_manage`, CU-1e) |
| Araç sonucu denetimi (gözlemci / critic / kurtarma) | `core/agents/observer.py`, `core/agents/critic.py`, `core/agents/recovery.py` |
| LLM'in yazıp çalıştırdığı betikler (**doğrulanmamış; G-SEC açık çelişki**, ADR-013) | `core/tool_synthesizer.py` → `tools/generated/` (STAGING adayı) |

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
| Kişilik / kimlik tanımı | `soul/persona.py` |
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