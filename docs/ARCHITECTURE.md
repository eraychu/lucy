# 🏗️ Lucy Mimarisi — Biyolojik Modüler Anatomi

> Son güncelleme: 2026-11-17
> Bu dosya mimari büyük resim ve veri akışını belgeler.
> "X nasıl çalışıyor?" → bu dosya. "X hangi dosyada?" → MODULE_MAP.md

## Organ Haritası

| Organ | Dizin | Sorumluluk | Ana Dosyalar |
|:---|:---|:---|:---|
| ⚡ Sinir Sistemi | `core/nervous_system/` | EventBus (14 olay) + Tekil Bilinç Otoritesi (RAM) | `event_bus.py`, `consciousness.py` |
| ❤️ Ruh | `soul/` ✅ (`core/X.py` = aynı-nesne vekili) | Kimlik + Duygu + Bağ + Veto + Barışma | `mood.py`, `persona.py`, `jealousy_guard.py`, `repair_loop.py`, `self_control.py`, `veto_gate.py`, `safety_shield.py`, `addressee.py` |
| 🧠 Zihin | `core/mind/` | Sohbet + İç Ses + Tekrar Engeli + Konuşma Kapısı + İnisiyatif | `repeat_guard.py`, `voice_gate.py`, `initiative.py`, `action_ledger.py` |
| 👁️ Algı | `perception/` ✅ | Ekran + Ses (Omni-Watch, halkalar, ilginçlik, dikkat) | `omni_watch.py`, `attention.py`, `interest.py`, `audio_ring.py`, `frame_ring.py` |
| 💃 Beden | `body/` ✅ (+ kilitli `core/posture/`) | Duruş Otoritesi + Fizik + Lokomasyon + Pencere davranışları | `core/posture/machine.py`, `body/pet_physics.py`, `body/pet_windows.py`, `body/{geometry,bridge,touch,locomotion,ledge}.py` |
| 🎮 Eylem | `tools/` (bilinçli yerinde; bkz. AI_HANDOFF Phase D) | Bilgisayar Kontrolü + Web + Vizyon + MCP | `tools/computer.py`, `tools/browser.py`, `tools/web.py`, `tools/vision.py` |
| 🔄 Tur | `core/turn/` + `mind/dialog_loop.py` (B.4) | Sohbet Turu + Barge-In + Intent Router | `core/turn/pipeline.py`, `core/turn/state.py`, `core/turn/intent_router.py` |

## Veri Akışı

```
[Algı: screen_watcher, voice_listener, clipboard_watcher]
        ↓ EventBus (SCREEN_CHANGED, USER_ACTIVITY, PHYSICAL_CONTACT, AUDIO_SPIKE, USER_GAZE...)
[Zihin: inner_monologue, watch_react, interaction_react, fast_reflex]
        ↓ EventBus (AUTONOMOUS_IMPULSE, LUCY_SPOKE, CHAT_ACTIVE, POSTURE_CHANGED...)
[Beden: posture/machine, locomotion, ledge_physics]
        ↓ WebSocket (state, emotion, action, lip_sync, pose, status)
[Frontend: Three.js/VRM renderer — karar vermez, sadece çizer]
        ↑ WebSocket (interaction: poke/headpat/grab/drop, character-state)
[Algı] ← geri bildirim döngüsü
```

Merkezde `core/nervous_system/consciousness.py` → `ConsciousnessSnapshot` (12 alanlı frozen dataclass)
tüm organların okuyabileceği TEK RAM doğruluk kaynağıdır (0ms, disksiz).
Her tur bir kez `snapshot()` ile üretilir; `prompt_block()` ile LLM sistem bağlamına,
`inner_voice_context()` ile iç ses istemine dönüştürülür.

## Olay Kataloğu (14 olay)

Tüm olaylar `core/nervous_system/event_bus.py` içinde tanımlıdır. Yeni olay eklemek için `TOPICS` frozenset'ine bir satır eklenir.

| # | Topic | Payload | Yayıncı(lar) | Abone(ler) |
|:--|:---|:---|:---|:---|
| 1 | `user.activity` | `{text}` | `mind/dialog_loop.py` (yazılı giriş), `voice/listener.py` (STT çıktısı) | `inner_monologue`, `turn/pipeline` |
| 2 | `chat.active` | `{hold_sec}` | `turn/pipeline` (sohbet kilidi başladı) | `voice_gate`, `fast_reflex` (barge-in) |
| 3 | `lucy.spoke` | `{text, source}` | `mind/dialog_loop.py`, `inner_monologue` (çıkış anı) | `repeat_guard`, `action_ledger`, `mood` |
| 4 | `screen.changed` | `{event}` | `screen_watcher` (ekran/pencere değişimi) | `watch_react`, `inner_monologue` |
| 5 | `scene.observed` | `{scene, prev, diff, media, heard, spike, self_window}` | `screen_watcher` (VLM sahne analizi) | `watch_react`, `inner_monologue` |
| 6 | `heartbeat.tick` | `{dt, mode}` | `run_jarvis3d.py` (adaptive döngü) | `posture/machine`, `inner_monologue`, `initiative` |
| 7 | `autonomous.impulse` | `{action, context}` | `initiative` (otonom karar) | `posture/machine`, `inner_monologue`, `turn/pipeline` |
| 8 | `user.gaze` | `{inside, nx, ny}` | `frontend/js/vrm/gazeController.js` → WS → `jarvis_bridge.py` | `inner_monologue`, `mood` |
| 9 | `audio.spike` | `{rms, threshold}` | `tools/video_audio.py` (WASAPI loopback) | `watch_react`, `inner_monologue` |
| 10 | `bond.changed` | `{from, to, up}` | `mood` (bağ aşaması değişti) | `inner_monologue`, `persona` |
| 11 | `reconciliation.event` | `{stage, trigger}` | `repair_loop` (barışma aşaması) | `mood`, `inner_monologue` |
| 12 | `affection.pulse` | `{value, delta}` | `mood` (sevgi seviyesi değişimi) | `inner_monologue`, `self_state` |
| 13 | `posture.changed` | `{old, new, source}` | `posture/machine` (duruş değişti) | `frontend` (WS üzerinden), `inner_monologue`, `self_state` |
| 14 | `physical.contact` | `{kind, region, intensity, deliver}` | `run_jarvis3d.py` (Qt eventFilter: poke/headpat/grab/drop) | `interaction_react`, `fast_reflex`, `mood`, `posture/machine` |

### Olay haberleşme prensipleri

- **Tipli:** `publish("bilinmeyen_topic")` → `ValueError`. Yazım hatası sessizce kaybolmaz.
- **Abone hatası yutulmaz:** Tek hata kanalına (`errors()`) ve `system_log("bus")` kategorisine yazılır.
- **Eşzamanlı dağıtım:** Uzun iş yapan abone kendi thread'ini açar.
- **Tekrarlı abonelik engeli:** Aynı modül+handler ikinci kez kaydedilmez.
- **Abonelikten çıkış:** `subscribe()` bir lambda döner; çağırınca abonelik kalkar.

## Mevcut Durum (Faz 1 — Omurga İnşası)

- ✅ EventBus (14 olay) — `core/nervous_system/event_bus.py`
- ✅ `core/bus.py` → geriye uyum proxy'si
- ✅ ConsciousnessSnapshot (RAM bilinç otoritesi, 12 alan) — `core/nervous_system/consciousness.py`
- ✅ `core/consciousness.py` → geriye uyum proxy'si
- ✅ PostureMachine (duruş otoritesi) — `core/posture/machine.py`
- ✅ RepeatGuard + VoiceGate (konuşma kalitesi) — `core/mind/`
- ✅ ARCHITECTURE.md + MODULE_MAP.md — `docs/`
- ✅ `main.py` parçalama (diyalog döngüsü → `mind/dialog_loop.py`, B.4); sıradaki: `run_voice_mode` → `VoiceSession`
- ⬜ `run_jarvis3d.py` parçalama (lokomasyon, ledge, dokunma) → `body/`
- ⬜ Organ göçü: `soul/`, `perception/`, `body/`, `action/` dizinlerine taşıma (import proxy'leriyle)

## Değişmez İlkeler

1. **Her durumun tek otoritesi var.** PostureMachine duruşun, ConsciousnessSnapshot bilincin, `mood.py` duygunun tek kaynağı.
2. **Organlar birbirinin iç koduna erişemez.** Sadece EventBus ve public API üzerinden haberleşir.
3. **Frontend karar vermez.** Sadece backend'den gelen komutları çizer.
4. **Her ses çıkışı RepeatGuard'a girer.** Stream dahil.
5. **Yeni özellik kapalı doğar.** Özellik bayrağı arkasında, test edilerek açılır.
6. **Gecikmeli callback'lerde durumu callback anında TEKRAR oku.** Eski snapshot'ı kaydetme.
7. **Her verinin TEK KAYNAĞI (Single Source of Truth) olmalı.** Kopya/alias/takma ad yasak.
8. **Fiziksel olaylarda debounce şart.** Aynı tür olay 0.8 sn içinde ikinci kez gelirse yoksay.
9. **Çift kopya dosya/import yasak.** Refaktör sonrası eski kopyayı sil.
10. **Hatalı girdi sessizce varsayılan davranışa düşmemeli.** Logla ve yoksay.

## Faz 1 / Dalga Planı

| Dalga | İçerik | Durum |
|:---|:---|:---|
| Dalga 1 | EventBus (14 olay) + ConsciousnessSnapshot (RAM bilinç) + ARCHITECTURE.md + MODULE_MAP.md | ✅ TAMAMLANDI |
| Dalga 2 | `soul/`, `perception/`, `body/`, `action/` dizinlerine taşıma (import proxy'leriyle) | ⬜ Bekliyor |
| Dalga 3 | `main.py` → `mind/dialog_loop.py` (B.4) + `run_jarvis3d.py` → `body/` mixin'leri (Phase C) | ✅ |