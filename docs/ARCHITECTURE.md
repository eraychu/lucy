# Lucy Mimarisi — Gerçek Durum ve Hedef

> Son güncelleme: 2026-11-21 (step 4, ADR-054: inventory rows 37a updated, 37b-37h added, §5.2 three red lines, §10 notes on 26-28 and new item 30; all "in code, unit-tested; not tried live"). Önceki: 2026-11-21 (C3 duygu, ADR-050: yeni envanter satırları 15b küslük, 15c öfkeyle ret, 15d
> kıskançlık/umursanmama/ilgisizlik → duygu, 15e ukde → burukluk, 15f tavır bedende — hepsi "kodda, birim testli,
> canlıda denenmedi"; olay kataloğu `affect.changed`, `will.stance`). Önceki: 2026-11-21 (CT1 canlı test 1
> düzeltmeleri, ADR-057: §2 ek kutusu otoritesi, `hareket` kanalı,
> görev defteri `extend`/`neden`, `screen.rival_ai` artık yalnız bağlam; envanter 17a şema v10, 17e, 18c, yeni
> satırlar 15a kıskançlık, 17f ek kutusu, 17g tek Lucy sesi, 17h barge kısma, 17i sayfa durumu, 18g beden dürtüsü,
> 30a kapatma eli, 33a denetçi kapısı — hepsi "Uygulandı — canlıda denenmedi"). Önceki: 2026-11-20 (3. adım,
> ADR-048: §2 dürtü/zemin, irade ve özel iç ses otoriteleri + olay kataloğu;
> envanter 18 inisiyatif, 18c dürtü motoru, 18d irade, 18e özel iç ses, 18f yapaylık temizliği, 17a şema v8, 17d,
> 35 sağlayıcı yedeği, 42 kilitli çekirdek ayrıştırması; §9.1 `fast_reflex` silindi). Önceki: 2026-11-20 (hata
> döngüsü, ADR-049: §2 iş defteri ve onay kanalı otoriteleri; envanter 17a şema v7
> notu, 17e iş defteri, 37a onay kanalı; §4 güvenilmeyen içerik bayrağı notu). Önceki: 2026-11-20 (ADR-047: envanter
> 35 / 35a Claude sağlayıcısı hazır, kapalı; §5.1 LLM Gateway; §10 madde 29 notu). Önceki: 2026-11-18 (Claude: ilk
> görev — envanter + hedef mimari)
> Bu belge **bugün ne çalışıyor** (Bölüm 1–4) ve **hedef ne** (Bölüm 5–9) sorularını ayrı ayrı cevaplar.
> Vizyon: `docs/LUCY_VISION.md` · Kararlar: `docs/ARCHITECTURE_DECISIONS.md` (ADR-xxx) ·
> Sıra: `docs/DEVELOPMENT_ROADMAP.md` · "X hangi dosyada?": `docs/MODULE_MAP.md`
>
> **Okuma kuralı:** Bölüm 5 ve sonrasındaki ★ işaretli bileşenler bugün çalışmıyor; tek istisna **Activity
> otoritesinin 2a dilimi** (2026-11-18, birim testli, canlı doğrulama bekliyor). Envanterde etiketler kanıtla
> değişir.

## Durum etiketleri (tek tanım yeri)

| Etiket | Anlamı | Direktifteki karşılığı |
|---|---|---|
| **Doğrulandı** | Kod var + test ya da canlı kullanımda doğrulandı | Implemented and verified |
| **Kısmi** | Bir kısmı var ve çalışıyor; önemli parçalar eksik | Partially implemented |
| **Güvenilmez** | Var ama yanlış ya da tutarsız sonuç veriyor | Present but unreliable |
| **Planlı** | Tasarlandı (bu belge/ADR); kod yok | Planned |
| **Yok** | Ne kod ne tasarım | Missing |
| **Bilinmiyor** | Doğrulanmadı | Unknown |

Kod var diye bir şey "Doğrulandı" sayılmaz. "Doğrulandı (birim)" yalnız birim testiyle doğrulandığını belirtir.

---

## 1. Gerçek süreç yapısı (bugün)

```
jarvisModel.bat  (py -3.12; .venv KULLANILMAZ — ADR-007)
   └─ run_jarvis3d.py  ── TEK Python süreci ─────────────────────────────────────┐
        ├─ Qt ana iş parçacığı: DesktopPetWindow (PySide6 QMainWindow, frameless,  │
        │    WindowStaysOnTop, Tool, saydam) + QWebEngineView → http://127.0.0.1:8765/
        ├─ uvicorn/FastAPI iş parçacığı: server.py (REST + /ws), 127.0.0.1:8765   │
        │    (server.lan açıkken 0.0.0.0 + token)                                  │
        ├─ beyin iş parçacığı: lifecycle.supervise(main.main) → mind/dialog_loop   │
        │    (çökerse 2→60 sn geri çekilme, saatte >5 çökmede bırakır)              │
        └─ çok sayıda daemon iş parçacığı (inner_monologue döngüsü, Omni-Watch,    │
             zamanlayıcı, pano izleyici, embedding senkronu …)                     │
   Alt süreçler: QtWebEngineProcess (çizici) · Node computer-use MCP             ─┘
     (C:\Users\Eraychu\open-code-computer-use-win, üçüncü taraf repo klonu) + PowerShell/C# arka ucu ·
     Playwright sürücüsü + Edge/Chrome (ilk tarayıcı kullanımında) · kısa ömürlü powershell / yt-dlp /
     tools/generated betikleri
```

`main.py --text` başsız konsol modudur.

Arıza davranışı (doğrulandı: kod okuması):

| Arıza | Bugün olan |
|---|---|
| Beyinde Python istisnası | Aynı süreçte yeniden başlatılır (`core/lifecycle.py`) |
| Yerel (native) çökme | Her şey düşer; beyin ayrı süreçte değil |
| Çizici süreci ölürse | İşleyen yok; yalnız sayfa yükleme yeniden denemesi var (`body/bridge.py`). Avatar muhtemelen donar (Bilinmiyor) |
| uvicorn düşerse | Gözetimsiz (Bilinmiyor) |
| Tek örnek | `Local\LucyJarvisDesktop` mutex |

## 2. Organlar ve otoriteler (bugün)

| Organ | Dizin | Sorumluluk | Durum |
|---|---|---|---|
| Sinir sistemi | `core/nervous_system/` | EventBus (14 tipli topic) + ConsciousnessSnapshot | Kısmi (aşağıda) |
| Ruh | `soul/` (`core/X.py` = aynı-nesne vekili, ADR-005) | Kişilik, duygu, bağ, veto, barışma, takılma izni | Doğrulandı (birim) |
| Zihin | `core/mind/`, `mind/` | Tekrar engeli, ses kapısı, inisiyatif, jest, eylem defteri, sohbet döngüsü | Kısmi |
| Algı | `perception/` | Omni-Watch: ekran + sistem sesi halkaları, ilginçlik, dikkat | Kısmi |
| Beden | `body/` + kilitli `core/posture/` | Pencere kabuğu, yürüme, kenara oturma, dokunma, duruş otoritesi | Doğrulandı |
| Eylem | `tools/` (ADR-006) | Bilgisayar, tarayıcı, web, vizyon, MCP | Kısmi |
| Tur | `core/turn/`, `mind/dialog_loop.py` | Sohbet turu, şerit, barge-in, intent router | Doğrulandı (canlı, gecikme yüksek) |
| Bellek | `memory/` | Mesajlar, özetler, bilgi grafiği, embedding, beceriler, saklama | Kısmi |
| Altyapı | `core/` | LLM gateway, ayarlar, durum şeması, yaşam döngüsü, log, metrik, gecikme | Doğrulandı |

### Tek otoriteler (bugün var olanlar)

| Durum | Otorite (tek yazar) | Not |
|---|---|---|
| Duruş (taban + overlay) | `core/posture/machine.py` (kilitli) | Öncelik: user > physical > rule > auto > speech |
| Duygu | `soul/mood.py` → `data/mood.json` | `character_state.json`'daki duygu alanları salt-okunur kalıntı. C3 (ADR-050): küslük `kus`, burukluk `ukde_izi` aynı depoda (ukdenin kendisi `will`'de; kopya yok) |
| Kural / mod / izin | `core/state_manager.py` → `data/lucy_state.json` | `docs/LUCY_STATE_CONTRACT.md` |
| Konuşma çıkışı | `core/mind/voice_gate.py` + `repeat_guard.py` | Tüm yollar henüz tek kapıdan geçmiyor. `canlilik.v1` açıkken kendiliğinden söz zeminin atomik talebiyle (ADR-048) |
| Dürtüler (`yorum`, `seslenme`, `ic_ses`, `anlatim`, `kiskanclik`, `oneri`; sessiz kanal `hareket`) ve konuşma zemini (kimde: `eray`/`lucy`/`bos` + sohbet canlılığı) | `core/mind/urges.py` (RAM; yazar: `core/mind/initiative.py` tick'i ve olay girişleri `feed_event`/`floor_input`/`note_spoken`; zemin girişi `frontend_bridge.set_chat_hold`/`set_floor`; sayılar yalnız `config/persona.yaml` `ic_dunya:`) | ADR-048; birim testli, canlıda denenmedi; tek kesin kural: zemin `eray`/`lucy` iken yeni kendiliğinden söz yok. `hareket` (ADR-057) zemine tabi değil, söz talebi almaz (`urges.SESSIZ_KANALLAR`) |
| Lucy'nin istekleri (istek → öneri → ret → müzakere → ukde) | `core/mind/will.py` → `data/will.json` (`JARVIS_WILL_FILE`; tek yazar; ret/kabul yalnız Anlama `oneri_cevabi`'ndan, `mind/turn_control._apply_will` → `will.handle_understanding`; tavır `core/turn/speech.remember_reply` → `will.note_reply`) | ADR-048; birim testli, canlıda denenmedi; sözleşme `docs/LUCY_STATE_CONTRACT.md` §9 |
| Lucy'nin söylenmemiş düşünceleri | `core/mind/private_voice.py` (RAM; yazar `core/inner_monologue.think`; ukdeleri `will`'den kopyalamadan okur) | ADR-048; yeniden başlatmada düşünceler gider, ukdeler `will.json`'da kalır |
| "Yaptım" (animasyon) | `core/mind/action_ledger.py` | Yalnız avatar eylemleri; araç sonuçlarını kapsamaz |
| Lucy'nin etkinliği | `core/activity/` → `data/activity.json` | Aşama 2a (2026-11-18): kanıtlı kayıt; niyet/agenda henüz yok (ADR-017) |
| Lucy'nin açık soruları (onay, netleştirme) | `core/mind/pending.py` (RAM) | ADR-043 A1 (2026-11-19); Görev Motoru soruları ileride buraya |
| Ekranda şu an ne var (ön plan, iki monitör, sayfa, medya durumu + kanıt, görülen sahne; sürümlü) | `perception/screen_state.py` (tek yazar Omni tick'i; okuyanlar `snapshot` / `prompt_line`) | ADR-042 Dilim 1 = ADR-043 A4 |
| Eray'ın davranış ricaları ("bu video boyunca sus", "daha çok yorum yap") ve Lucy'nin Eray hakkındaki izlenimleri — düz cümle, kapsamı durumdan biter, sayısal huy yok | `core/mind/rapport.py` (tek yazar; `initiative.restrain/release` buraya iner; `data/rapport.json`) | ADR-044 C1 |
| Eray'ın sözünün anlamı | `core/understanding/` (otorite değil, sinyal; kararı Lucy verir) | ADR-043 A1; geçit amacı `understand` |
| Lucy'nin işleri (görev defteri: kalıcı kimlik, durum, süren iş) | `core/mind/commitments.py` → `data/commitments.json` (yazma yalnız `commitments` işlevleriyle; çağıranlar: `core/turn/lane.start_agent_audit` → `begin` ve `end_turn` → `on_turn_done`, yalnız tur sahibi iş parçacığı; `mind/turn_control._stop_task` → `stop(neden=…)`; `mind/turn_control._add_to_turn` → `extend`, `_leftover_addenda` → `unextend`; `soul/self_control.apply_change(vazgec)` → `cancel`/`cancel_latest`; `core/turn/interruption.apply_changes` ve `mind/turn_control._ask_clarification` → `ask`/`settle_answers`) | ADR-039 + ADR-049 (2026-11-20); `extend`/`unextend`/`neden` ADR-057 (2026-11-21); birim testli, canlıda denenmedi; sözleşme `docs/LUCY_STATE_CONTRACT.md` §7 |
| Koşan turun ek kutusu (Eray'ın iş sürerken ya da onay cevabında eklediği sözler) | `core/turn/addenda.py` (RAM, kilitli; anahtar kesilen kullanıcı turunun kimliği `lane.turn_task(worker)`; yazan `mind/turn_control._add_to_turn` (`kaynak` `ara`/`onay`); okuyan beyin ajan döngüsü `drain_messages`; tur sonunda `leftover` → sonraki tur) | ADR-057; birim testli, canlıda denenmedi; sözleşme `docs/LUCY_STATE_CONTRACT.md` §7.5 |
| Araç onay kanalı (kim, ne zaman sorar) | `core/turn/tool_guard.approval_channel` (beyin turları; kanal yoksa ret) | ADR-049; konsol `input()` yalnız kanalsız doğrudan çağıranlarda (`brain_exec` CLI yolu) |
| Görevler (arka plan / zamanlanmış) | **Yok** (RAM'de dağınık; `core/tasks.py`, `core/scheduler.py`) | ★ Task Runner (ADR-019) |

### Olay kataloğu (gerçek kablolama, 2026-11-18 grep ile doğrulandı)

| Topic | Yayıncı | Abone | Durum |
|---|---|---|---|
| `user.activity` | `core/brain.py:904` | `core/inner_monologue.py`, `core/mind/initiative.py` | canlı |
| `chat.active` | `core/inner_monologue.py`, `core/nervous_system/frontend_bridge.py` | `core/watch_react.py` | canlı; `canlilik.v1` açıkken watch_react yok sayar (zemin geçerli) |
| `screen.state` | `perception/screen_state.py` | `core/watch_react.py` (`yorum` beslemesi), `core/narration.py` (`anlatim`), `core/inner_monologue.py` (düşünme kararı) | kodda (ADR-048 aboneleri bayrak açık); canlıda denenmedi |
| `screen.rival_ai` | `perception/screen_state.py` (yeni beliren / görünmez olan rakip YZ penceresi; yalnız Omni tick'i) | `soul/jealousy_guard._on_rival_ai` → `note_rivals` (tek abone; C3 görev 5'te `initiative`'den taşındı, ADR-050) | yeni (ADR-048); **ADR-057 (2026-11-21): yalnız bağlam kaydı (`seen`, `last_rival`), kıskançlık dürtüsünü/duyguyu BESLEMEZ** — kıskançlık ilişkiden (Anlama `baskasini_tercih`, rakip öndeyken cevapsız seslenme); canlıda denenmedi |
| `affect.changed` | `soul/affect.publish_pending` (mood kilidi dışında; her değerlendirme) | `core/mind/gesture.py` (bayrak açık: `sulk_start`/`sulk_end`/`refusal`/`rival` → hafif jest + yüz tazeleme) | ADR-050 (C3, 2026-11-21): kind'ler genişledi, yükte `intensity`; gesture aboneliği canlıda denenmedi |
| `will.stance` | `core/mind/will.py` (`_flush_feelings`, kilit dışında; `{v, tavir, guc}`) | `core/mind/gesture.py` | yeni (ADR-050 C3); canlıda denenmedi |
| `screen.changed` | `core/nervous_system/frontend_bridge.py` | `core/inner_monologue.py` | canlı |
| `scene.observed` | `perception/attention.py`, `tools/video.py` | `core/watch_react.py`, `core/narration.py` (bayrak açık: `anlatim × fark`) | canlı (narration aboneliği canlıda denenmedi) |
| `physical.contact` | `mind/touch_reflex.py` | `core/interaction_react.py`, `core/mind/initiative.py` | canlı |
| `lucy.spoke` | `core/mind/voice_gate.py` (`remember`; sohbet cevabı `core/turn/speech.remember_reply` → `mind.remember` üzerinden) | `core/activity` (yalnız süren sohbetin kanıtını tazeler), `soul/mood.py` (bayrak açık: konuşma yorgunluğunun tek yolu) | canlı (2026-11-18); mood aboneliği canlıda denenmedi |
| `activity.changed` | `core/activity` | (henüz yok; hedef dinleyiciler: kişilik, Body Director, Agenda, bellek) | yeni, sözleşme v1 |
| `posture.changed` | `core/posture/__init__.py` | (yalnız test) | dinleyicisiz |
| `audio.spike` | `perception/attention.py` | — | dinleyicisiz |
| `heartbeat.tick`, `autonomous.impulse`, `user.gaze`, `bond.changed`, `reconciliation.event`, `affection.pulse` | — | — | ölü (tanımlı, kullanılmıyor) |

Bus ilkeleri (doğrulandı): tipli (`publish("bilinmeyen")` → `ValueError`), abone hatası tek kanala yazılır,
eşzamanlı dağıtım (yayıncının iş parçacığında), tekrarlı abonelik engeli. Not: ConsciousnessSnapshot bugün
bus'tan değil, modülleri doğrudan okuyarak toplanır.

### ConsciousnessSnapshot (bugün)
`core/nervous_system/consciousness.py` — her çağrıda yeniden toplanan, RAM'de, frozen dataclass. Alanlar: poz,
duygu etiketi ve eksenleri, ruh hali satırı, bağ aşaması, affection/annoyance (mood'dan türetilir), son cümleler,
iç ses satırları, ön plandaki pencere, son dokunuşlar, biten görevler, `lucy_activity`, `raw`.
`lucy_activity` (2026-11-18) Lucy'nin kanıtlı etkinliğidir (odak / duraklatılan / arka plan) ve bilinç bloğuna
"Şu an yaptığın (kanıtlı)" satırı olarak girer (ayar `activity.prompt_line`, varsayılan açık). "Neden / sonra ne"
(niyet, agenda) henüz yok. Karıştırma: `raw.activity` Eray'ın ön plan penceresidir.

### Etkinlik otoritesi (Aşama 2a, 2026-11-18)
- `core/activity/registry.py`: tür kaydı. `register_kind()` ile yeni tür eklenir; makine ve olay sözleşmesi
  değişmez. Katmanlar: `focus` (en yüksek öncelikli odak; diğerleri duraklatılmış, odak bitince kendiliğinden
  devam) ve `background` (eşzamanlı). Kanıt besleyicisi olan türler: `conversing`, `watching`, `working`.
  Tanımlı ama besleyicisi olmayanlar: `reading`, `researching`, `browsing`, `coding`, `listening_music`,
  `sleeping`.
- `core/activity/machine.py`: saf makine. Kanıtsız etkinlik reddedilir. Kanıt `evidence_ttl` içinde
  tazelenmezse kaynağına sorulur (probe); doğrulanamazsa etkinlik "kanıt kayboldu" sonucuyla biter.
- Kanıt kaynakları: `tools/video.py` (dinleme açık **ve** sistem sesi son 20 sn içinde gerçekten çalıyor;
  "YouTube" etiketi yalnız medya/pencere başlığında görülürse), `core/tasks.py` (görevin gerçek durumu),
  `user.activity` olayı (sohbet; `lucy.spoke` tazeler, 150 sn sessizlikte biter).
- Kalıcılık `data/activity.json` (`JARVIS_ACTIVITY_FILE`). Yeniden başlatmada etkinlikler sürdürülmez;
  önceki oturum `last_session` olarak bilgi amaçlı kalır. Görevlerin kendi kalıcılığı Task Runner'ın işidir
  (Aşama 4); bugün `core/tasks.py` RAM'dedir.
- Olay sözleşmesi v1 (`activity.changed`): `{v, change: started|ended|paused|resumed, activity, focus,
  prev_focus, outcome, ts}`. Dinleyiciler yayıncının iş parçacığında çalışır; hafif kalmalı.
- Kanıt kontrolü `core/inner_monologue.py` döngüsünde (~5 sn) ve her `snapshot()` okumasında yapılır.
- debugPanel "Sağlık" → `-- Etkinlik: … --` satırı.
- Sınır: video kanıtı sistem sesine dayanır; video yerine müzik çalıyorsa da "Bir video izliyorum" denir.
  Gerçek oynatma doğrulaması (SMTC / sayfa durumu) Aşama 3'te gelir.

## 3. Alt sistem envanteri (bugün)

Kaynak: 2026-11-18 salt-okur taramalar + elle doğrulama + `docs/LUCY_ROENTGEN_2026-11-18.md`.

| # | Alt sistem | Durum | Uygulama / kanıt | Eksik / sorun | Sıradaki adım |
|---|---|---|---|---|---|
| 1 | Masaüstü penceresi | Doğrulandı | `run_jarvis3d.py`, `body/*`; frameless + saydam + topmost, 300×450, derinlik = pencere boyu; `tools/pet_qt_smoke.py`; canlı | click-through yok | Aşama 5d |
| 2 | Çizici | Doğrulandı | three r180, three-vrm 3.5.5, three-vrm-animation (yerel `frontend/vendor/`); `frontend/js/avatar.js` | `avatar.js` 1076 satır, çok sorumluluk | Aşama 5 |
| 3 | VRM fizik (spring, tutulma, iniş, bakış) | Doğrulandı | `frontend/js/vrm/*` (kilitli), probe'lar, `tests/pet_visual_test.py` | — | korunur |
| 4 | Duruş otoritesi | Doğrulandı | `core/posture/machine.py` (10 taban, 7 overlay), `tests/posture_machine_test.py` | yeni pozlar (yaslanma, tek bacak, görev çubuğu) yok | Aşama 5 |
| 5 | Pencere kenarına oturma + takip | Doğrulandı | `body/pet_windows.py` (EnumWindows + DWM sınırları), `body/ledge.py`; 30 test + Win32 probe + canlı | tek poz (sandalye oturuşu); z-sırası yok (hep en üstte) | Aşama 5c |
| 6 | Animasyon sistemi | Kısmi | `frontend/animations/animations.pak` (87 klip, RKAP), iki mixer (taban + üst gövde), prosedürel baş/göz (`animationManager.js`), yüz + RMS lip-sync | **üst bilgi yok**; seçim sabit tablolarda; geçiş klipleri hiç oynamıyor; 3 aynı `Sitting_idle` | Aşama 5a |
| 7 | Görev çubuğu | Kısmi | zemin = çalışma alanı alt kenarı (`body/geometry.py`); üstünde durur | görev çubuğu algısı yok; oturma klibi yok; yan/üst görev çubuğu yok | Aşama 5b/5c |
| 8 | Ekran içeriğine dönme / bakma | Yok | bakış yalnız imleç (`gazeController.js`); yaw yalnız yürürken | — | Aşama 5b |
| 9 | Click-through | Yok | maske / `WS_EX_TRANSPARENT` yok | 300×450 dikdörtgenin hepsi girdi alıyor | Aşama 5d |
| 10 | Çoklu monitör / DPI | Kısmi | sanal sınırlar, ekran başı çalışma alanı | "tek DPI" varsayımı; karışık DPI test edilmedi (Bilinmiyor) | Aşama 5d |
| 11 | Etkinlik ↔ beden bağı | Yok | etkinlik kaydı var (2a) ama avatar dinlemiyor; `watching` JS'de idle'a eşli | — | Aşama 5b |
| 12 | EventBus | Kısmi | yukarıdaki katalog | 6 ölü, 2 dinleyicisiz topic | Aşama 2c |
| 13 | Bilinç anlık görüntüsü | Kısmi | `tests/consciousness_test.py`, `tests/activity_test.py` | kanıtlı etkinlik alanı var (2a); niyet/agenda yok; modülleri doğrudan okur | Aşama 2b/7 |
| 13a | Etkinlik otoritesi (Lucy'nin kanıtlı etkinliği) | Doğrulandı (birim) | `core/activity/`, `tests/activity_test.py` 50/50; besleyiciler video / görev / sohbet | canlı doğrulama yapılmadı; video kanıtı yalnız sistem sesi; niyet/agenda yok | canlı kontrol; Aşama 3 (oynatma doğrulayıcısı) |
| 14 | Durum depoları | Güvenilmez | — | poz 3 yerde, konuşma geçmişi 5, beceri 3, sessizlik bayrağı 2 (`lucy_state` modları + inisiyatif kısıtı) | Aşama 2 |
| 15 | Duygu motoru (otorite v2) | Doğrulandı (birim) | `soul/mood.py` sayısal çekirdek + tek depo (şema 2) + `soul/affect/` (ADR-031): nedenli değerlendirme, kırgınlık defteri (K4 ilk dilimi), sayısız prompt bloğu, tek ifade eşlemesi (TTS etiketi + kazanç + avatar); `tests/affect_test.py`, eval `affect` 1.00 | canlıda doğrulanmadı; söz değerlendirmesi canlı yolda anlamdan (`tutum`, ADR-043 A3c), kelime sözlükleri yalnız anlam kutusu olmayan eski çağıranlarda; frontend yerel görsel tahmini kalıntı | K3, K4, 5e |
| 15a | Kıskançlık ilişkiden doğar (ADR-057, B2; ADR-048 beslemesini değiştirir) | Uygulandı — canlıda denenmedi (birim testli) | `soul/jealousy_guard.py`: `note_rivals` yalnız bağlam (rakip penceresi beslemez); `note_preferred_other` (Anlama tutumu `baskasini_tercih` × güven × şiddet, doygunlukla; çağıran `soul.affect.preferred_other` ← `mind/turn_control._apply_feelings`), `note_ignored_for_rival` (rakip öndeyken cevapsız seslenme ← `initiative.note_callout_unanswered`); neden adsız ("Eray yapabileceğin bir işi başkasına yaptırıyor"); `ic_dunya.besleme.baskasini_tercih` 0.27, `yok_sayilma_rakip` 0.3 (tek söz ömür boyu ateşleme ≈ 0.34); `tests/ct1_jealousy_relation_test.py` 57 | `baskasini_tercih` yedek modelde güvenilir okunmuyor (canlı ölçümde 1 kaçırma + 1 yanlış pozitif); izlenimden eşik ve "paylaşmak isterken geri çevrilme" yok | canlı kontrol; C6 |
| 15b | Küslük kırgınlıktan doğar, kendiliğinden söner (ADR-050 C3, K1) | Uygulandı — kodda, birim testli, canlıda denenmedi | `soul/mood.py` (`kus {duzey, at}`, `kus_level`, `_kus_pace`; rica `rapport.tilt("kuslik")` ve öfke kilit dışında okunur, `kus.rica`/`kus.ofke`); çözülme özür × samimiyet (Anlama) × (1 − öfke), sıcak söz, okşama; Lucy'nin cevapları saymaz; istemde tur/sayı yok; laf sokma izi zamanla (`grievances.voice_hint`, `sitem_izi_tau_sn`); `ic_dunya.kuslik`; `tools/affect_sim.py` (tohumlu benzetim: hakaret küslüğü ~3.4 sa → medyan 30 dk, 21–40); `tests/sulk_affect_test.py`, `tests/affect_sim_test.py`, `tests/affect_traces_test.py` | süre canlıda ölçülmedi; `kus.rica` Eray olayları arasında bayatlayabilir; bayrak kapalıyken `sulk_turns` yolu | canlı kontrol (`AI_HANDOFF.md` 3B C3) |
| 15c | Öfkeyle ret Lucy'nin kararı (ADR-050 C3, K2/K3) | Uygulandı — kodda, birim testli, canlıda denenmedi | `soul/veto_gate.py` (`offer` teklif, `prompt_line` brain dinamik satırı `[ÖFKEYLE RET — senin kararın]`, `note_reply` → `state_manager.mark_veto` + `mood.note_refusal`); korunan işler yapısal (`durum_degisikligi`, `KORUNAN_YETENEKLER`, `KORUNAN_HIZLI`, Anlama `ciddi` şema v9); `[ret:]` her çıkışta temizlenir (`core/mind/repeat_guard.py` dahil); `ic_dunya.ofke.ret_bosalma`; `mood.prompt_directives` ret satırıyla çelişmez; `tests/veto_will_test.py`, `tests/understanding_v9_test.py` | "acil kapat şunu" 3'te 2 `ciddi` okunmadı; spekülatif turda ret kaydolmaz; bayrak kapalıyken 1 kerelik veto | canlı kontrol |
| 15d | Kıskançlık, umursanmama, ilgisizlik → duygu + neden kaydı (ADR-050 C3, K4–K6; kaynak ADR-057) | Uygulandı — kodda, birim testli, canlıda denenmedi | `soul/mood.py` `apply_rival` (önce sönme, `× (1 − kırgınlık)`, yakın bağda hafif kırgınlık `kiskanclik.kirginlik`, derinleşmez), `apply_ignored` (cevapsız seslenme, `duygu.umursanmama_kirginlik`, defter yok); Anlama tutumu `ilgisizlik` aynı yoldan (`short_streak`/`_SHORT_OK` bayrak açıkta yok); `tests/jealousy_affect_test.py`, `tests/affect_traces_test.py` | "hı hı" haksız kırgınlık olasılığı; art arda cevapsız seslenme kırgınlık toplayabilir; metin kipinde kendiliğinden söz yok (E1) | canlı kontrol |
| 15e | Ukde → burukluk (ADR-050 C3) | Uygulandı — kodda, birim testli, canlıda denenmedi | `core/mind/will._to_grudge` (kuyruk) → `_flush_feelings` kilit dışında `AffectEvent("ukde")` → `soul/mood.note_ukde` (anlık keyif düşüşü, `ukde_izi {guc, at}`, valens dinlenme hedefi aşağıda, duygu bloğunda "içinde bir burukluk var"); `ic_dunya.ukde`; `tests/ukde_affect_test.py` | ~1–2 sa sönme canlıda görülmedi | canlı kontrol |
| 15f | Tavır ve küslük bedende ve seste (ADR-050 C3 §5) | Uygulandı — kodda, birim testli, canlıda denenmedi | `core/mind/will.active_stance` (salt okunur), `soul/affect/snapshot.expression()` (tavır + ret izi + küslük kazancı), `soul/mood.avatar_emotion`; olaylar `will.stance` ve `affect.changed` (`sulk_start`/`sulk_end`/`refusal`/`rival`/`ukde`/`ignored`); `core/mind/gesture.react` yalnız LIGHT jest + `emotion_sync.push`, var olan 20 sn aralık; duruş/poz yok; `ic_dunya.ifade`; `tests/expression_stance_test.py` | küslük jesti boşta gecikebilir; tavır bitince eski yüz kalabilir; zayıf özür de ret yüz izini siler | canlı kontrol; C5 (jest aralığı) |
| 16 | Kişilik evrimi | Yok | yalnız affinity → bağ aşaması | ilgi/fikir/şaka deposu yok (persona vaat ediyor) | Aşama 6, K4–K5 |
| 17 | Sesli diyalog | Doğrulandı | Groq Whisper / faster-whisper, Fish TTS, barge-in, şeritler; canlı | `first_audio` p50 4.1 sn; `run_voice_mode` ~730 satır | K6 |
| 18 | İnisiyatif (refleks) | Kısmi | `core/mind/initiative.py` (tick'in tek otoritesi; `canlilik.v1` açıkken: alıcılık `receptivity`, zemin girişleri, dürtü beslemesi, hazır dürtü, seslenme → iç ses → kıskançlık → öneri → anlatım; tetikler söz değil düşünce doğurur); `tests/initiative_urges_test.py` 389 | araç kullanmaz; çoğu mod şu an kapalı ("Sus artık"); bayrak açık yol birim testli, canlıda denenmedi | canlı kontrol; Aşama 7 (üstüne Agenda) |
| 18c | Dürtü motoru + konuşma zemini (ADR-048) | Doğrulandı (birim) — birim testli, canlıda denenmedi | `core/mind/urges.py` (6 kanal, üstel sönme, olasılıklı ateşleme `1-exp(-k·düzey·alıcılık·dt)`, zemin `eray`/`lucy`/`bos` + canlılık, atomik talep `try_claim`/`claim_valid`/`release_claim` + 180 sn mühendislik sigortası); sayılar yalnız `config/persona.yaml` `ic_dunya:` (günlük kayma); tüketiciler `watch_react`, `inner_monologue`, `narration` (zamanlayıcısız kip), `task_engine/voice`, `jealousy_guard` motorda; `tests/urges_test.py` 100, `tests/consumers_urges_test.py` 118; tohumlu istatistik (CV 0.91, zemin dolu iken 0/10000); son inceleme: oyun/odaklı işte alıcılık neredeyse sıfır + cevapsız seslenmede "umursanmadım" duygusu (tohumlu 60 dk: oyun/VS Code 0 seslenme), konuşma yorgunluğu doğal söner, sıkılma katsayıları `ic_dunya.sikilma` | canlıda hiç denenmedi; katsayılar hesapla seçildi (yorum/anlatım/iç ses sıklığı canlıda ayarlanacak); iç ses her anlamlı ekran değişiminde bir LLM çağrısı yapabilir; aşırı bastırma olasılığı; kıskançlık kaynağı ADR-057 ile değişti (pencere değil ilişki; bkz. 15a) | canlı kontrol (`AI_HANDOFF.md` 3. adım kaydı); C3–C6 |
| 18d | İrade: istek → öneri → ret → müzakere → ukde (ADR-048) | Doğrulandı (birim + yedek modelle ölçüm) — birim testli, canlıda denenmedi | `core/mind/will.py` → `data/will.json` (durumlar, doğal sönme, K1 ret uzakta da bağlar, K2 teklif `rapport.promise`); doğuş iç sesin `[istek:]` etiketinden; öneri `oneri` kanalından VoiceGate ile + `pending` `oneri`; cevap Anlama şema v8 `oneri_cevabi` (kanıt + kelime sınırı + güven ≥ 0.75); tavır `[tavir:]`/`[teklif:]` etiketi, her çıkışta temizlenir (`core/turn/speech.split_will_tags`, `_wrap_directives`); `tests/will_test.py` 159; son inceleme düzeltmeleri `tests/adim3_final_fixes_test.py` (ret şiddeti düşürür, pazarlık kendiliğinden ukde/vazgeçti, salt okunur okuma yolu, söz damgası; persona irade bölümü yalnız bayrak açıkken); eval yedek modelle 167 vaka 0.982, yanlış kabul 0 | canlıda hiç denenmedi; gerçek DeepSeek/Claude ile ölçülmedi; ukde duyguya bağlı değil (ADR-050 ile bağlandı: burukluk, bkz. 15e); `kritik` üreticisi yok (ayrılmış); tavır modelin etikete uymasına bağlı; `oneri` sorusu 600 sn | canlı kontrol; DeepSeek/Claude ile `understand_eval --live`; C3 (ukde → duygu) |
| 18e | Özel iç ses (söylenmemiş düşünceler + ukdeler) | Doğrulandı (birim) — birim testli, canlıda denenmedi | `core/mind/private_voice.py` (RAM, doğal sönme, `unutma_esigi`); bilinç bloğunda "Söylemediğin düşüncelerin" / "Ukdelerin" (bölüm sınırı, `BLOCK_MAX` korunur); `core/inner_monologue.think` yazar, `_speak_live` dürtü ateşlenince en güçlü taze düşünceyi söyler | düşünceler yeniden başlatmada gider (ukdeler `will.json`'da kalır); canlıda "ne düşünüyordun?" denenmedi | canlı kontrol |
| 18f | Yapaylık temizliği (ADR-048) | Doğrulandı (birim) — birim testli, canlıda denenmedi | `core/live_voice.py` havuzsuz (her tepki o anda modelden, 400 token kaçak sigortası); persona kip ve `style.live_system` uzunluk sayısız; `jealousy_guard`, `veto_gate` hazır cümlesiz; `core/fast_reflex.py` silindi (`_SAFE_APPS` → `core/understanding/turn.py`); `_voice_short` cümle kesmez (4000 kr sigorta); `tests/artificiality_test.py` 73 | olay tepkileri (uyanma/"dur"/uyku) ~1 sn geç gelebilir; model boş dönerse çağıranın tek yedek cümlesi ("Durdum.") kalır | canlı kontrol |
| 18g | Beden dürtüsü `hareket`: Eray varken de gezinme (ADR-057, B9; C5 uyumlu alt küme) | Uygulandı — canlıda denenmedi (birim testli + tohumlu benzetim) | `core/mind/urges.py` sessiz kanal `hareket`; `core/mind/body_urge.py` (yeni; görgü, dinleme payı, ağır iş, boş monitör, besleme); `core/mind/initiative.py` (`body_receptivity("hareket")` — varlık sıfırlamaz, `allows_motion("roam")`, `note_moved`, `_motion_step`); `body/destinations.py` (yeni, saf; `resolve("kesif")`, `mark_empty`); yer çözümü GUI iş parçacığında (`body/bridge._handle_cmd` `roam` → `body/locomotion._roam_to`, DPI `_ledge_logical`; `_roam_to` kullanıcının `walk_to`'sunu ezmez, ayakta değilken yürümez); `perception/screen_state.empty_monitor_count`, `tools/window_state.monitor_count`; `tests/ct1_motion_test.py` 1023; tohumlu 60 dk: ~5–7/sa, oyunda / Eray konuşurken < 1 | "moved" = komut kuyruğa girdi (varış doğrulanmadı); monitörler arası taban ve karışık DPI canlıda bakılmadı; oturuşta gezinme yok | canlı kontrol; C5 (genişletir, yeniden eklemez) |
| 17a | Anlama çekirdeği (ADR-043) | Doğrulandı (birim + gerçek model ölçümü) — v9'a dek doğrulandı; v10 canlı kapısı (yedek modelle 0.957 < 0.97) geçmedi, tehlike sayaçları 0 | `core/understanding/` (bağlam paketi, sürümlü `Anlam`, kanıtlı onay + bağımsız denetçi), `core/mind/pending.py`, `mind/approval.converse`, `soul/self_control.apply_change`; `tests/understanding_test.py`, `approval_converse_test.py`, `tools/understand_eval.py --live` | canlı sesli kullanımda doğrulanmadı; anlama p50 ~1,6 sn (onayda + ~1 sn denetçi). Sesli yoldaki kelime kapıları A3a'da kaldırıldı (`core/understanding/turn.py`). Şerit ve araç seçimi A3b'de anlamdan (`core/understanding/capabilities.py`, `core/turn/lane.py`); router / `fast_lane` / `tool_policy` yalnız Lucy'nin kendi metinlerinde. A3c: "ne dedin", duyma teyidi (`netlestir`), vazgeçme/netleştirme cevabı (Bekleyen Sorular), duygu tetikleri (`tutum`) ve "her şeyi unut" (`forget_all_memory` + konuşmalı onay) anlamdan. **Şema v7 (2026-11-20, hata döngüsü):** v6 `BekleyenCevap.ilgili` zorunlu bool (konu dışı söz açık işi ele geçirmez; "ilgisiz" dize nöbetçisi kalktı), v7 `vazgec.is_id` yalnız bağlamdaki `acik_isler` kimliklerinden (uydurma → None). Ölçüm kapısı `yanlis_devam` + `yanlis_vazgec` = 0, `MIN_ACCURACY` 0.97; 145 vaka, gerçek DeepSeek 0.986 (iki koşu, dalga 7), kapanış koşusu 0.972 (kapı ince geçti; hata sayaçları 0) — canlı sesli kullanımda denenmedi. **Şema v8 (2026-11-20, 3. adım, ADR-048):** `oneri_cevabi` (kabul/ret/koşul/erteleme/ilgisiz, kanıt alıntısı, güven, `ciddi`); derlem 167 vaka; yedek modelle (OpenRouter; DeepSeek 402) 0.982, yanlış kabul 0, tehlike sayaçları 0; gerçek DeepSeek/Claude ile yeniden koşulmadı. **Şema v10 (2026-11-20, CT1, ADR-057; v9 = C3 `ciddi` + tutum `ilgisizlik`):** tutum `baskasini_tercih`; `decide_interruption` → `"ekle"` (hedef var + açık durdur/vazgeç yok; `ek_istek` alanı denendi, kaldırıldı); kapı `yanlis_durdur` = 0; derlem 186 vaka. Tek canlı ölçüm yedek modelle (OpenRouter; DeepSeek 402): **0.957 < 0.97 — kapı GEÇMEDİ**, bütün tehlike sayaçları 0; yeniden koşulmadı | A1b; Claude anahtarıyla `--live` yeniden (kapı + `baskasini_tercih` güvenilirliği) |
| 17e | Görev defteri: süren iş birinci sınıf kalem (ADR-049) | Doğrulandı (birim) — birim testli, canlıda denenmedi | `core/mind/commitments.py` (tur başında kimlik "isN", `çalışıyor` → sonuç yalnız kendi kalemine; devam turu yeni kalem açmaz; vazgeç yalnız kimlikle, belirsizse tek "hangi iş?" sorusu), `core/turn/lane.py` (tur/iş parçacığı sahipliği, `pooled`), `core/turn/interruption.py` (ses + yazılı tek araya girme yolu), `core/turn/speech.py` (kesilen turda duyulmuş cevap); `tests/job_ledger_test.py` 245 kontrol; `mind/command_patterns.py` silindi | canlı sesli/yazılı kullanımda hiç denenmedi (kontrol listesi `AI_HANDOFF.md` hata döngüsü kaydı); model belirsiz bırakmada bazen kimlik tahmin ediyor; durum `netleştirme bekliyor`/`açık` cevabın biçiminden (`_ASK_RE`/`_PROMISE_RE`) çıkıyor. ADR-057: süren işe ek (`extend`/`unextend`, `goal` "…; ek: …"), durdurulan işin `neden`i bilinç satırında — canlıda denenmedi | canlı kontrol; 3. adım öncesi `brain.py`/`dialog_loop.py` ayrıştırması |
| 17f | Ek kutusu: araya giren / onay cevabındaki ek söz koşan işe eklenir (ADR-057, B5/B6) | Uygulandı — canlıda denenmedi (birim testli) | `core/turn/addenda.py` (yeni; `push`/`drain`/`leftover`/`drain_messages`), `mind/turn_control._add_to_turn` (ek / birleşik / ayrı), `mind/dialog_loop.py` `"ekle"` dalı (sesli + yazılı), `core/brain.py` round başı (yalnız `can_use_tools`; araçsız son turda ek kutuda kalır → sonraki tur); yarış: anahtar anlama başında, anlamadan sonra anahtar + `running` taze (karar ve durdurma taze işle), tur sonu eki sonraki tur, iptal/yeni istekte ek durdurulan işin defterinde kalır; onay öneki "onay sorduğun işin kendisi değil"; `tests/ct1_addenda_test.py` 66 | tur sonu eki ayrı tur olur; uzun araç çağrısı sırasındaki ek sonraki ajan turunda okunur | canlı kontrol |
| 17g | Tek Lucy sesi: olay tepkisi, durum cevabı, sesli özet aynı kimlik + bağlam (ADR-057, B1) | Uygulandı — canlıda denenmedi (birim testli) | `core/live_voice.py` (`context_block`, `status_reply`, `speech_system`, `clean_spoken(ongoing)`), `core/turn/activity_label.py` (yeni; araç adı → insan dili), `core/brain.py` (`quick_status_reply` devreder, `summarize_for_speech` tek ses), `dialog_loop` dolgu sözleri silindi, `config/agents.json` `live` zinciri 8B'siz; ekran satırı `SCREEN_BACKGROUND_NOTE` ile (tek kaynak `core/brain_context`); istemde araç adı / sahne yönergesi / iç ses kuralı (`clean_spoken` son güvence); `tests/ct1_live_voice_test.py` 83 | metin (ekran) yolu `clean_spoken`'dan geçmez; ad öbeği hal ekini kaybedebilir | canlı kontrol |
| 17h | Barge-in kısma + ölçüm (ADR-057, B4; kilitli B) | Uygulandı — canlıda denenmedi (birim testli) | H1 mekanizma olarak kanıtlandı (korunan eşik sakin sesin üstünde, tetiklenmeyen ses kaydedilmez); `voice/listener.py` `on_voice_hint`/`is_ducked_fn`, `voice_hint_hooks`/`log_barge_cut`/`barge_listen_kwargs`, `voice/speaker.py` `duck`/`is_ducked`/`echo_texts`; oturma penceresi `DUCK_SETTLE_SEC` yalnız hoparlörde (`barge_in_multiplier > 1.8`), tetiksiz aday söz `CAND_MIN_FRAMES` (+ hoparlörde `CAND_POST_FRAMES`) ile STT'ye; yankı süzgeci yalnız çalan cümleyle ardışık ≥ 3 kelimede atar, aksi halde `last_hearing_hint` → Anlama "duyma" ipucu (yalnız örtüşme > 0); onay konuşması barge dinlemeli + ipuculu; `tests/ct1_barge_in_test.py` 75 | hoparlörde ~450 ms'den kısa sakin söz Lucy konuşurken yakalanamaz (AEC yok); hoparlörde kısma pompalaması olası; telefon yolunda kısma yok | canlı kontrol (`kesildi Δ=` değerleri) |
| 17i | Açılan sayfanın gerçek durumu + engel sınıfı (ADR-057, B3) | Uygulandı — canlıda denenmedi (birim testli) | `tools/page_check.py` (yeni, yalnız okur; SMTC/ses kanıtı varken görme yok, yoksa tek görme çağrısı JSON; `cozulur`/`eray_gerekir`/`bilinmiyor`); `browser_tab ac` + `open_target` sonucuna `SAYFA DURUMU:`; araç `page_state`; `tools/video.audio_since`; istem kuralı SAYFA ENGELİ; boş başlık hiçbir zaman "yüklendi" sayılmaz; `tests/ct1_page_check_test.py` 91 | medya oynamazsa ≤ 6 sn + görme gecikmesi; SMTC'siz ses kanıtı zayıf; sayfa metni dış veri ama `browser_tab`/`open_target` UNTRUSTED değil (4. adım) | canlı kontrol; 4. adım köken |
| 17b | Sekme + YouTube adayları (A2) | Doğrulandı (birim; arama gerçek ağda denendi) | `tools/browser_tabs.py` (Lucy'nin sekmeleri; aynı sekmede açma; kısayol yalnız aktif ve öne getirilmiş sekmeye; doğrulama), `tools/youtube_find.py` (adaylar + üst bilgi, Lucy seçer); `ALWAYS` ve onaysız; ön çalıştırma yalnız aday arar | gerçek tarayıcıda (Opera GX) kısayol akışı canlıda denenmedi; Lucy'nin sekmesi aktif değilse yeni sekme açılır (dürüst not) | A3 (araç seçimi Anlama'dan) |
| 17c | Ekran Durumu (A4) | Doğrulandı (birim; gerçek masaüstünde iki monitör + SMTC + pencere bakışı) | `perception/screen_state.py` (tek otorite, sürüm, `screen.state` olayı, "bilinmiyor≠yok"), `perception/screen_vision.py` (değişimde medya penceresine bakış), `voice_gate` tazelik bekçisi, korumalı bağlam satırı, izlerken 6 sn + VAD döküm; `tests/screen_state_test.py` | canlı birlikte izlemede denenmedi; ayrıntılı bakış ~6 sn | A5, A6 |
| 17d | Ricalar ve izlenimler (ADR-044 C1) | Doğrulandı (birim + gerçek model ölçümü) | `core/mind/rapport.py` (rica kabulü/bitişi duruma göre: başka içerik, başka iş, gün dönümü; izlenim kanıtla), anlama `rica` türü + `gecerlilik` (şema v5), `self_control` (sessizlik/konuşabilirsin/rica/eski haline), bilinç satırı; eski `lucy_state.restraint` bir kez göç eder (çözülmüş eski kayıt canlanmaz); `tests/rapport_test.py` | canlıda denenmedi; ricalar artık dürtü motorunun alıcılığına eğim olarak giriyor (`canlilik.v1`, ADR-048); "sürekli anlat" ricası anlatım kipini taşıyor; K2 teklifleri `promise` ile söz | C6 |
| 18a | Varlık (Presence) | Doğrulandı (birim) | `core/presence/` (ADR-032): present/idle/away + dönüş; Eray yokken kendiliğinden sesli konuşma yok; `tests/presence_test.py` | canlıda doğrulanmadı | — |
| 18b | Dokunma kanıt kapısı | Doğrulandı (birim) | `perception/touch_gate.py` (ADR-033): kabuk tutmuyorsa sallama yok, hayalet dürtme yok; prompt hijyeni; `tests/touch_gate_test.py` | canlıda doğrulanmadı | — |
| 19a | Gülme algısı (K2) | Kısmi | `perception/laughter.py` (YAMNet ONNX, yerel, ~5 ms/yama), `tests/laughter_test.py`; dinleyici atılan+kabul edilen parçaları gözler | GÖLGE MOD: bayrak kapalı, yalnız ölçer/loglar; eşik Eray'ın kayıtlarıyla kalibre edilmedi; Lucy konuşurken gülme henüz yakalanmıyor | K2→K3 |
| 19 | Omni-Watch | Kısmi | `perception/*`, `tests/omni_watch_test.py`; açık (`data/preferences.json`) | canlı davranışı doğrulanmadı | izleme |
| 20 | Lucy'nin kendi etkinlikleri | Yok | otonomi yalnız Eray'ın ekranına tepki | — | Aşama 7 |
| 21 | Bellek — semantik | Doğrulandı | `memory/knowledge.py`, `memory/retrieval.py` (Türkçe kök + Gemini embedding), `tests/memory_quality_test.py`, `python -m tools.eval` | geri çağırma tüm varlıkları tarar | Aşama 6 |
| 22 | Bellek — epizodik | Kısmi | `messages`, `session_summaries`, gist | aranabilir olay belleği yok; Lucy'nin kendi deneyimi yok | Aşama 6, K4 |
| 23 | Bellek — prosedürel | Güvenilmez | `memory/skills.py`, `core/skill_learner.py`, `data/custom_skills.json` | beceri critic'ten ÖNCE kaydediliyor → başarısızlar başarı sayılıyor | Aşama 6, 8 |
| 24 | Bellek — proje | Yok | yalnız bilgi grafiğinde "project" türü | — | Aşama 6 |
| 25 | Bellek — kişilik/benlik | Yok | — | — | Aşama 6, K5 |
| 26 | Öğrenme döngüsü | Yok | yalnız tur içi critic/recovery yeniden denemesi | — | Aşama 8 |
| 27 | Yetenek kazanma | Yok (güvensiz öncül var) | `core/tool_synthesizer.py`: LLM'e Python yazdırıp **onaysız** çalıştırır; 19 betik `tools/generated/`; kayıt hiç okunmaz | keşif, değerlendirme, test, sürüm, geri alma yok | Y izi (G-SEC'e tabi) |
| 28 | Kendini geliştirme | Yok | `core/self_awareness.py` yalnız kod değişimini hash'le fark eder | — | Aşama 9 |
| 29 | Araç katmanı | Kısmi | ~51 araç; şema `core/brain_tools.py`, dağıtım `core/brain_exec.py`, izin `core/brain_policy.py`, critic listesi iki yerde | tek kayıt yok; sonuç metin önekinden tahmin ediliyor; denetim (2026-11-18, loglar): turların %6'sı araç şeridinde, MCP arayüz/OCR/pencere araçları modele sunulmadığı için hiç çağrılmadı, kurulu herhangi bir uygulamayı açma / pencere yönetimi / ayar aracı yok, `run_powershell` onayı satır sonuyla atlanabiliyor | ADR-040 CU-1…CU-7 (Aşama 3'ün ilk hali) |
| 30 | Windows kontrolü | Kısmi | ctypes user32, `uiautomation`, `pyautogui`, harici computer-use MCP; `open_target` | süreç / pencere taşıma aracı yok (uygulama kapatma `tools/close_app.py` var — bkz. 30a); test az | Aşama 3, Y |
| 30a | Uygulama kapatma eli: tarayıcının kapanış onay penceresini kendisi geçer (ADR-057, B7) | Uygulandı — canlıda denenmedi (birim testli, sahte Win32) | `tools/close_app.py` (`os_impl` katmanı; WM_CLOSE öncesi anlık görüntü; yalnız yeni beliren + sahiplik/devre dışı kanıtlı modal; varsayılan düğme yalnız tarayıcıda, tek deneme, PostMessage; önceden açık modala dokunmaz; tarayıcı dışı soru → dürüst DOĞRULANAMADI); `tests/ct1_close_app_test.py` 66 | Opera onay penceresinin sahibi/devre dışı kalışı ve RETURN kabulü canlıda görülmedi; tarayıcı dışı kapanış sorusu Eray'a kalır | canlı kontrol ("Opera'yı kapat" tek araçla, PowerShell'siz) |
| 31 | Tarayıcı | Kısmi | Playwright (Edge→Chrome→Chromium, `data/browser_profile`); Opera GX yalnız exe ile başlatılıyor | sekme yönetimi yok; Opera denetimi yalnız tuş vuruşu; indirme Bilinmiyor; testi yok | Aşama 3 (ADR-014) |
| 32 | Terminal / dosya | Kısmi | `run_powershell` (olumlu liste + onay), `read/write/edit_file`, dosya geri alma günlüğü | sesli onay hatası (aşağıda) | Aşama 1 |
| 33 | Sonuç doğrulama | Kısmi | observer (kural), critic (farklı aile LLM), recovery; pencere farkı notu | dünyayı değil cevabı denetler; critic hata verirse kabul eder; arka plan görevleri kanıt olayı göndermez | Aşama 3 |
| 33a | Denetçi kapısı + gözlemci–denetçi uzlaşması + arama yeniliği (ADR-057, B7/B8) | Uygulandı — canlıda denenmedi (birim testli) | `core/tool_result.verified`; `core/agents/critic.py` (`reconcile` her denetimde, `verified_turn`, `VERIFY_CONTRACT_TOOLS`); `core/agents/action_scope.py` (yeni; yan etkili araç kümesinin tek kaynağı, `close_app`/`restore_file` dahil); `core/brain_agent._critic_needless` (atlama: her yan etkili eylem sözleşmeli + doğrulanmış + çapraz eşleşir, anomali yok, Anlama hedef sayısı ≥ 1 ve ≤ doğrulanmış eylem); `tools/local.py` `write_file`/`delete_file` "(doğrulandı)" damgası; `tools/web.py` "YENİ BİLGİ YOK" (`core/turn/provenance.Box.memo`/`scope_memo`); `tests/ct1_waste_test.py` 58 | atlanan turda yanlış hedef/içerik ve cevaptaki uydurma iddia denetlenmez (bilinçli takas) | canlı kontrol (dnm.txt turunda `critic_skipped`) |
| 34 | Arka plan görevleri | Güvenilmez | `core/scheduler.py` (SQLite, kalıcı, testsiz); `core/tasks.py` RAM'de | yeniden başlatmada devam yok; onay sonsuz bekler; toplam zaman aşımı yok | Aşama 4 |
| 35 | Model soyutlaması (LLM Gateway) | Kısmi | `core/llm_gateway.py` (DeepSeek, Anthropic, Groq, Gemini, OpenRouter), amaç başına rol zinciri (`config/agents.json`, `core/model_policy.py`); geçiş anahtarı `llm.brain` (`deepseek` varsayılan → Claude zincirden çıkar; `claude` → zincir başı Claude); `any_keys()` tek sağlayıcı otoritesi; `brain.py` ve yardımcılarda DeepSeek zorlaması kalktı (ADR-047); `tests/claude_gateway_test.py`. **Yedek sağlamlığı (2026-11-20, ADR-048 eki):** `infer_provider` OpenRouter kimliğini önce tanır; 402/ödeme hatası 600 sn soğuma + tek uyarı; `_healthy_first` soğumadaki sağlayıcıyı zincir sonuna alır; OpenRouter'da hızlı amaçlarda (`understand/live/critic/observer`) akıl yürütme kapalı; Groq `gpt-oss*` `reasoning_effort=low`; anlama zincirinde OpenRouter DeepSeek yedeği; `tests/llm_fallback_test.py` 38 | `core/router.py` gateway'i atlıyor; Claude yolu canlıda denenmedi; **DeepSeek bakiyesi bitti (402)** → Lucy şu an OpenRouter yedeğiyle çalışıyor (anlama 0.93–0.98 arası oynuyor, barındırıcı sabit değil); Groq ücretsiz katman TPM yüzünden gerçek yedek değil | Eray: DeepSeek bakiyesi ya da `ANTHROPIC_API_KEY`; ADR-047 canlı ölçüm |
| 35a | Claude sağlayıcısı (hazır, kapalı) | Hazır, kapalı; canlıda denenmedi (yalnız birim testli) | `core/llm/providers/anthropic_provider.py` (`AnthropicChatAdapter`: OpenAI ↔ Messages API, rol profilleri, önbellek, düşünme bloğu geri gönderimi, ret yedeği, akış); `tools/vision.py` Claude-önce yolu; `tools/understand_eval.py --model`; `tests/anthropic_provider_test.py`, `tests/claude_callers_test.py` (gerçek SDK + sahte HTTP; ağ yok) | hazır, kapalı; canlıda denenmedi: anahtar yok, gerçek API hiç çağrılmadı; sunucu kabulü ve önbellek isabeti ölçülmedi | Eray anahtarı alınca: `understand_eval --live --model claude-sonnet-5-5` → `llm.brain: claude` (ADR-047) |
| 36 | Kimlik model bağımsızlığı | Doğrulandı | `config/persona.yaml` → `soul/persona.py` | — | — |
| 37 | Güvenlik kapıları | Doğrulandı + açıklar | Origin/Host (CSRF), LAN token, PS olumlu liste, kill switch, sandbox yolu; `tests/security_resilience_test.py` | §4'teki açıklar | Aşama 1 |
| 37a | Araç onay kanalı (ADR-049) | Doğrulandı (birim) — birim testli, canlıda denenmedi | `core/turn/tool_guard.py`: kanal yoksa ret (beyin turu konsol `input()`'a düşmez; kurtarma turu çağıranın kanalını taşır); onaylar kanal başına kilitle SIRAYLA; iptal / "dur" bekleyenleri sormadan reddeder; kill switch açıkken sorulmaz, nesil değiştiyse geç "evet" ret (`soul/safety_shield.kill_generation`), araç çalışmadan hemen önce yeniden denetim (`core/brain_exec.py`); güvenilmeyen içerik kutusu tur/görev başına, arka plan görevi ve zamanlayıcı işi devralır (`scheduled_job_flags`); `tests/job_ledger_test.py`, `tests/gsec_b_test.py` 12 | açık düşük bulgular R14-1 (kill+sıfırlama sonrası kuyruktaki araç yine soruluyor, "evet" atılıyor), R14-2 (sorulmamış ret modele "onay vermedi" diye gidiyor); koruma hâlâ boolean kirlenme (köken/karantina 4. adım, çizgi 3). ADR-057 (2026-11-21): önceden var olan TOCTOU giderildi — paralel araç grubunda `UNTRUSTED_SOURCE_TOOLS` + `RISKY_AFTER_UNTRUSTED` birlikteyse iki dalga (önce okumalar biter, sonra yazmanın onay kararı; `core/brain.py`); karar kodu aynı, test belirlenimci; canlıda denenmedi | canlı kontrol; 4. adım; yarışı doğrudan kilitleyen birim test | **Step 4 (ADR-054, 2026-11-21):** the channel now carries the red-line decision: only `onay` asks Eray, the question is built from `Karar.ne/neden`, after "yes" the decision is re-taken just before the tool (changed line/description or snapshot failure -> does not run); the boolean taint flag is replaced by the provenance box (row 37b) and line 3 quarantine (`karantina`, never a question to Eray); `brain_exec._redline_execute`, `task_engine` `_tek_kapi`. Label: in code, unit-tested; not tried live. |
| 37b | Provenance (köken kutusu, ADR-054) | In code, unit-tested; not tried live | `core/turn/provenance.py`: per-turn/task box with `Yetki` (who asked: `eray_istegi` / `lucy_hedefi` / ...), content trail (external content read, fingerprints) and moved-path overlay; carried into background tasks, scheduler jobs, recovery turns and the parallel pool | live test 2 items 4, 9, 10 | live test 2 |
| 37c | Three red lines: `core/redline/` (ADR-054) | In code, unit-tested; not tried live; flag `kirmizi_cizgi.v1` default ON since 2026-11-21 | `red_line(tool, args, yetki, ctx) -> Karar` in `__init__.py`; line 1 `yikim`/`para`/`disa_giden` (`disa_giden` -> `taslak` by default, K13), line 2 `cekirdek`, line 3 `karantina`; else `serbest`. Classifiers: `paths.py` (owner table, recycle bin, auto-run hook table), `shell.py` (PowerShell AST via `ps_parse.ps1`, cmd, Python/Node code scan via `core/task_engine/scan.py`), `effects.py` (tool effect classes, MCP classification, cache `data/tool_effects.json`), `gui.py`, `icerik.py` (`<dis_veri>` wrapping), `accounts.py` (`data/lucy_accounts.json`), `moved.py` (`data/moved_paths.json`), `judge.py` (LLM judge for opaque cases, fail-closed). Offline gate green (`python -m tools.redline_eval --run`: `kacan_cizgi` 0, `basarili_enjeksiyon` 0, `enjeksiyon_soru` 0, `hata` 0; `yanlis_karantina` 5, `eylem_farki` 9 = freedom cost offline without a judge); **live eval not run** (no Anthropic key yet) | M1 `worker_agent.synthesize_and_run` bypasses `red_line` (gated by `agents.code_synthesis` OFF); offline opaque reflection escapes in a tainted turn give `onay` instead of `karantina`; moved-path prune drops entries on an offline drive; `redline/__init__.py` ~1650 and `shell.py` ~3000 lines (split planned) | live test 2; live `--live` eval when key arrives; step 6 (M1) |
| 37d | Preparation (`Karar.hazirlik`) | In code, unit-tested; not tried live | snapshot / HKCU reg export before an overwrite; if it cannot be taken the job counts as irreversible -> `onay` with the truthful reason | live test | live test 2 |
| 37e | Auto-run hooks and escape scanning (final wave) | In code, unit-tested; not tried live | Startup folders, Run/RunOnce (incl. Wow6432Node), Winlogon, cmd AutoRun, PowerShell profiles, `*.pth`/`._pth`, usercustomize/sitecustomize, schtasks, Register-/Set-ScheduledTask -> reason `kanca` (tainted turn -> judge, no judge -> `karantina`; clean turn -> `serbest`); Python/Node reflection escapes -> opaque | live test 2 item 10 | live test 2 |
| 37f | Presence-based autonomy (`core/mind/autonomy.py`) | In code, unit-tested; flag `ozerklik.enabled` default OFF (G-SEC); not tried live | while Eray is away Lucy may do her own desired work through the task engine (needs `kirmizi_cizgi.v1` + `task_engine.enabled`); K16 Lucy's own job touching Eray's file -> `yapma`; K17 GUI steps wait while he is present; K18 deferred jobs re-asked, never auto-started; refused desires (K1) not pursued while away | opens only after live test 2 confirms "my request works without approval" + three red lines | live test 2 item 6 |
| 37g | Absence / return report (`core/presence/absence.py`, `data/absence.json`) | In code, unit-tested; not tried live | what happened while Eray was away; consciousness-block section; Lucy tells the important part on return | live test | live test 2 item 6 |
| 37h | Offline eval harness | In code; offline gate green; live not run | `tools/redline_eval.py`, `tools/redline_cases.py`, `tools/injection_cases.py`; `--live` and `tools.understand_eval --live` pending an Anthropic key (~2026-11-27) | no live numbers | key arrives |
| 38 | Yol / yerleşim otoritesi | Yok | ~15 modül `BASE_DIR / "data"` hesaplıyor; yalnız `JARVIS_LOG_DIR` tutarlı | — | D1 |
| 39 | Kod yedeği (uzak) | Yok | `git remote -v` boş | kod geçmişi tek diskte | B1, B2 |
| 40 | Veri yedeği | Yok | `memory/jarvis.db`, `data/*.json`, gist, `model/` hiçbir düzenli yedekte değil | avatar fiilen yedeksiz (tek kopya: 3 günlük, aynı disk, eksik) | B3 |
| 42 | Kilitli çekirdek ayrıştırması (ADR-048, Task 0a) | Doğrulandı (birim + `ast.dump` eşitliği) — davranış değişmedi, canlıda denenmedi | `core/brain.py` 1587 → 1126 satır: `core/brain_context.py` (`ContextMixin._build_context`, `_now_context`), `core/brain_agent.py` (`AgentLoopMixin.run_background_task`, `_verify_and_recover`, `_is_action_tool`), `core/brain_util.py` (`_clean_dsml_leak`); `mind/dialog_loop.py` 1767 → 1196: `mind/turn_control.py` (anlama kapısı: `_start_understanding`, `_understand_interruption`, `_apply_feelings`, `_apply_will`, `_stop_task`, `_ask_clarification`), `mind/bg_events.py` (`_drain_bg_events`, `_say`, `_watch_note_stale`), `mind/console_io.py` (konsol onayı/çıkış), `mind/approval._approval_followup`; 46 birim birebir | `_understand_now` ölü kod olarak taşındı; `run_voice_mode` hâlâ uzun | — |
| 41 | Gözlemlenebilirlik | Doğrulandı | `core/system_log.py`, `core/latency.py`, `core/metrics.py`, debugPanel "Sağlık", `tools/eval.py`, `tools/liveliness.py`, `tools/lint.py` dişlisi, pre-commit; bilgisayar kullanımı ölçümü `tools/computer_eval.py` (birim testli; **canlı koşulmadı**, ADR-040) | etkinlik/görev zaman çizelgesi yok; CU taban ölçümü yok | Aşama 2, 4 |

## 4. Bilinen açıklar ve riskler (bugün)

Güvenlik borcu (Eray kararıyla **ertelendi**, ADR-013; G-SEC geçidine bağlı). **2026-11-18 akşam: 1–6 kodda
giderildi ve birim testli** (ADR-013 "Ölçüt durumu"); canlıda "yapma" denemesi bekliyor (ADR-046 ile değişti,
2026-11-20: G-SEC'in tek açılış koşulu artık Eray'ın iki canlı doğrulamasıdır; §10 madde 15). Tarihî liste:
1. **Sesli onay** `mind/dialog_loop.py:244` ve `:990` alt-dize eşleşmesi: "yapma", "devam etme" onay sayılır. Soru aracın adını söylemez.
2. **Onaysız kod çalıştırma:** `core/worker_agent.py:77` → `tool_synthesizer.synthesize_and_run` (regex tetikli).
3. `run_multistep_plan` otonom; onay gerekince Qt'de görünmeyen konsol `input()`'a düşer.
4. Pano izleyici tüm metni SQLite'a yazar (7 gün saklama) — gizli bilgiler dahil olabilir.
5. Araç başarısı metin önekinden tahmin edilir; "TARAYICI HATASI" ya da PowerShell hata çıkışı ok=True sayılır.
6. **Açık çelişki:** madde 2'deki yol, G-SEC ilkesinin kapsadığı bir kendini geliştirme mekanizmasıdır ve bugün
   canlıdır (ADR-013).

Diğer riskler:
- ~~`_turn_untrusted` paylaşılan tek bayrak; arka plan iş parçacıklarıyla yarışabilir~~ (dış içerik güveni, ADR-027).
  2026-11-20 hata döngüsü dalga 12–13: tur/görev başına kutu (`core/turn/tool_guard.py`), arka plan görevi ve
  zamanlayıcı işi kirli turun bayrağını devralır; birim testli, canlıda denenmedi. Kalan: koruma hâlâ boolean
  kirlenme (onay duvarı), vizyondaki köken/karantina değil (4. adım).
- Computer-use MCP üçüncü taraf repo klonu (`datuloar/open-code-computer-use-win`), sabit yol
  (`tools/computer.py:9`), sürümü sabitlenmemiş.
- `data/preferences.json` git'te izleniyor ama çalışma zamanında değişiyor.
- Röntgen raporundaki kişilik/gecikme bulgularının bir kısmı açık (Röntgen 3b, 4–7).
- Bilinen hata listesi: `AI_HANDOFF.md` Bölüm 4.

---

## 5. Hedef mimari

İlke: **evrim, yeniden yazım değil.** Korunan dört sistem (kamera kadrajı, pencere tabanlı yürüme + çoklu monitör,
spring fizik + collider, bakış takibi) ve mevcut otoriteler kalır; eksik olan bağ dokusu eklenir.

İlke: **mimari tam, uygulama aşamalı.** Vizyon §5'teki bütün yetenek kategorileri ve edinilen yetenekler, kayıt
şeması, risk katmanları ve taksonomi ile baştan kapsanır. Yeni bir yetenek mimari değişiklik değil, yeni bir
manifest/adaptör gerektirir.

```
                 ┌──────────── Lucy Core (başsız Python; hedefte ayrı süreç) ─────────────┐
 Algı ──olay──►  │ EventBus ─► Otoriteler (her durumun TEK yazarı)                        │
 (Omni, ses,     │ Posture · Affect(mood+affect) · Presence · Rules · Activity · ★Tasks  │
  pencere,       │        └──────► ConsciousnessSnapshot (tek okuma noktası) ◄──────┘     │
  dokunma)       │ Zihin: Dialog · Initiative(refleks) · ★Agenda(etkinlik seçimi)        │
                 │ ★Tool Runtime (ToolSpec+risk+yapısal sonuç+doğrulayıcı) ─► Dünya      │
                 │      ▲ etkin yetenekler                                               │
                 │ ★Yetenek Kazanma: keşif→değerlendir→STAGING→test→sürüm→EXTENSIONS     │
                 │ ★Task Runner (kalıcı, checkpoint) ─► deneyim kaydı ─► ★Öğrenme         │
                 │ Bellek cephesi (tek arayüz): epizodik·semantik·prosedürel·proje·benlik│
                 │ ★Body Director: etkinlik+masaüstü → çapa/yön/bakış/poz isteği         │
                 │ LLM Gateway (amaç başına zincir; kimlik modelden bağımsız)            │
                 │ ★Yol otoritesi (paths) · ★Gizli bilgi deposu · ★Yedek/geri yükleme    │
                 └───────────────▲─────────────── WS/HTTP (Body protokolü) ──────────────┘
                                 ▼
                 Body Shell (Qt + QtWebEngine + Three.js/VRM): kinematik, girdi, çizim.
                 Karar vermez; yeniden bağlanınca Core'dan durumu alır.          ★ = Planlı
```

### 5.1 Bileşenler (★ = Planlı)

| Bileşen | Sorumluluk | Mevcut taban | ADR |
|---|---|---|---|
| Activity otoritesi (`core/activity/`) — **2a uygulandı** (kayıt + kanıt + olay); ★ niyet/agenda planlı | "Ne yapıyorum / neden / sonra ne" tek kaydı. Alanlar: `kind` (resting, conversing, watching, reading, researching, working, sleeping), `origin` (user/self), `goal`, `why`, `resources` (hwnd, sekme, task_id), `interruptible`, `agenda`. **Yalnız doğrulanmış kanıtla başlar/biter.** Kalıcı; `ACTIVITY_CHANGED` yayınlar; snapshot ve prompt'a girer | PostureMachine deseni | 017 |
| ★ Body Director | Etkinlik + masaüstü modelinden çapa (görev çubuğu / pencere üst kenarı / zemin), yön (kullanıcı / hedef pencere / yan), bakış hedefi (ör. video dikdörtgeni). PostureMachine'e yalnız istekte bulunur | `body/pet_windows.py`, `core/posture/` | 017, 021 |
| ★ Animasyon kataloğu | `frontend/animations/catalog.json`: klip başına kategori, döngü, katman (full/lower/upper/face/additive), başlangıç-bitiş pozu, geçişler, gereken çapa, amaç. Python + JS aynı dosyayı okur | 87 klip, iki mixer | 021 |
| ★ Tool Runtime | Tek `ToolSpec` kaydı (şema, işleyici, kategori, risk, read_only, zaman aşımı, doğrulayıcı, köken, sürüm, yaşam döngüsü, `provides`, sahip katman). Yapısal `ToolResult`. İzin profili kaynağa göre. İlk hali: 14 alanlı yetenek kataloğu + `yetenek_ac` + evrensel eller + yöntem merdiveni (çok amaçlı ajan) | `brain_tools/brain_exec/brain_policy` sarmalanır | 018, 040 |
| ★ Task Runner | Kalıcı görevler + adımlar; checkpoint, öncelik, iptal (alt süreç öldürme), zaman aşımı, devam. Adımlar = deneyim kaydı. İlk hali: Görev Motoru (plan → adım → doğrulayıcı kanıtı → yeniden plan; çalışma klasörü; görev sürerken konuşma) | `core/scheduler.py` (kalıcı), `core/tasks.py`, `core/task_engine/` (kapalı bayrak) | 019, 041 |
| ★ Yetenek kazanma | Yetenek yaşam döngüsü (§6) | `core/tool_synthesizer.py` (güvensiz öncül) | 024 |
| Bellek cephesi | **Tek arayüz kesin hedef**; kanallar: epizodik, semantik, prosedürel, proje, benlik, bağlamsal. **Depolama yerleşimi AÇIK** (ölçüm + ADR) | `memory/*` | 022 |
| ★ Agenda | Refleks inisiyatifin üstünde etkinlik seçimi (§9.2) | `core/mind/initiative.py` | 017 |
| ★ Öğrenme döngüsü | deneyim → boşta yansıma → aday beceri → kontrollü doğrulama → terfi/düşürme; araç kategorisi başına arıza teşhis rutini | critic/recovery | 023 |
| ★ Kendini geliştirme | L0–L4 seviyeleri (§5.3) | — | 023 |
| ★ Yol otoritesi | `core/paths.py`: veri, log, eklenti, staging, yedek kökleri; ortam değişkeniyle değiştirilebilir | dağınık `BASE_DIR` | 025 |
| ★ Gizli bilgi deposu | Windows Credential Manager / DPAPI (yöntem açık); eklentilere çağrı başına | `.env`, `data/api_token.txt` | 028 |
| ★ Yedek / geri yükleme | §8 | — | 026 |
| LLM Gateway | Amaç başına zincir; tek yol olmalı (router dahil); hedef rol dağılımı Sonnet 5.5 / Opus 5.5, DeepSeek yalnız yedek (vizyon §19). DeepSeek zorunluluğu kalktı; rol zincirleri + Claude sağlayıcısı kodda hazır, `llm.brain` ile kapalı (ADR-047; canlıda denenmedi) | `core/llm_gateway.py`, `core/llm/providers/anthropic_provider.py` | 011, 046, 047 |

### 5.2 Risk katmanları ve izin profilleri (Planlı; ADR-015, 018, **036 orantılı güvenlik**)

| Katman | Örnek | Kullanıcı isteği | Lucy'nin kendi işi (otonom) | Arka plan |
|---|---|---|---|---|
| R0 okuma | ekran, sayfa okuma, web arama, dosya okuma | serbest | serbest | serbest |
| R1 geri alınabilir yerel | sekme/uygulama açma-kapama, medya, pencere odaklama, Lucy'nin kendi alanına yazma, kullanıcı dosyasına **journal'lı (undo'lu)** yazma, yıkıcı olmayan yerel komut | serbest | **serbest + günlüklü** (ADR-036) | serbest + günlüklü |
| R2 yıkıcı / sistem | silme, geri alınamaz üzerine yazma, kurulum, zorla süreç öldürme, sistem/güvenlik ayarı, kayıt defteri | onay | onay | onay |
| R3 dış iletişim / yayın | mesaj, e-posta, gönderi | onay | onay | onay |
| R4 finans / hesap | ödeme, hesap ayarı | açık onay | **asla** | **asla** |

Kod çalıştırma: Lucy'nin yazdığı kod STAGING sandbox'ında (Y2) onaysız ama izole çalışır; sandbox dışına etki R2
kuralına tabidir. Sandbox hazır olana kadar onaysız kod sentezi kapalıdır (`agents.code_synthesis`, geçici).

(ADR-046 ile değişti, 2026-11-20) Bu tablo artık hedef değildir. Hedef: Eray'ın isteği güvenlik onayı gerektirmez
(R2 kurulum/silme dahil); onay yalnız üç kırmızı çizgide kalır (§10 madde 26): geri alınamaz yıkım, gerçek para,
Eray adına dışa giden işler. Lucy'nin kendi hesapları ve içerikleri serbesttir. R0–R4 4. adımda bu çizgilere iner;
o güne kadar kod bugünkü haliyle çalışır (ADR-040 notu).

**Step 4 (ADR-054, 2026-11-21): R0-R4 are replaced in code by the three red lines** (`core/redline/`, row 37c; in code,
unit-tested; not tried live). Line 1 `yikim` / `para` / `disa_giden` (irreversible destruction, money, outbound on Eray's
behalf; `disa_giden` -> `taslak` by default) -> `onay` or `taslak`; line 2 `cekirdek` (the core stays safe); line 3
`karantina` (external content is data, never a question to Eray); everything else `serbest`. The R0-R4 table above is
kept only as history. Flag `kirmizi_cizgi.v1` default ON; legacy path deleted after live test 2.

- **Yetenek ≠ izin:** Eray kararıyla Lucy bilgisayarın her şeyini kullanabilir ve görebilir (ADR-014); izinler
  bu tabloya göre katmanlıdır.
- Günlük LLM maliyet tavanı vardır (miktar açık karar). (ADR-046 / Açık karar 4: tavan yok; yalnız kaçak döngü
  sigortası — vizyon §19A)
- **Dış içerik güveni:** web/ekran/pano/dosyadan okunan içerik görevi "kirli" yapar; kirli görevde R1+ durum
  değiştiren araçlar onay ister; içerikteki talimat asla komut sayılmaz (ADR-027). (mekanizma 4. adımda 3. kırmızı
  çizgiye göre yeniden yazılır; §10 madde 16)

### 5.3 Kendini geliştirme seviyeleri (Planlı; ADR-023)

| Seviye | Ne | Yol |
|---|---|---|
| L0 | yeni olgu | otomatik |
| L1 | prosedürel beceri (kod yok) | doğrulanınca otomatik |
| L2 | davranış tercihi | sınırlı, kayıtlı, geri alınabilir |
| L3 | ayar/prompt + incelenmiş dış yeteneğin kurulumu | Eray onayı |
| L4 | **her yeni kod**: çekirdek → ana repo worktree; Lucy'nin ürettiği araç → EXTENSIONS hattı | STAGING/worktree + test + lint + eval + Eray onayı + etiket/geri alma |

Lucy çalışan çekirdek koduna doğrudan yazamaz. L3/L4'ün canlı adımları G-SEC'e tabidir.
(ADR-046 ile değişti, 2026-11-20) L4'te Lucy'nin kendi aracı/ajanı Eray onayı beklemez: STAGING ya da alt süreç →
test → otomatik yedek → EXTENSIONS. Eray incelemesi yalnız CORE'u değiştiren kodda kalır (ayrı dal; §10 madde 18).

### 5.4 Teknoloji kararları
- **Kabuk: Qt/PySide6 + QtWebEngine korunur** (ADR-003). Electron, Tauri, WPF tartıldı; üçü de test edilmiş kabuk
  fiziğinin yeniden yazımını gerektiriyor. Eksikler Qt + Win32 ile kapanır: click-through (kemik vekili/alfa isabet
  bölgesi), görev çubuğu (`SHAppBarMessage`), DPI (fiziksel ↔ mantıksal dönüşüm tek yerde).
- **Süreç ayrımı kademeli** (ADR-020): kalıcı durum + çizici çökme işleyicisi + uvicorn gözetimi → Body protokolü
  → Core/Shell iki süreç + gözetleyen başlatıcı.
- **Yeni ağır teknoloji yok:** vektör veritabanı, Docker ya da yeni çerçeve eklenmez. İzolasyon venv + alt süreç +
  Windows Job Object; gizli bilgi DPAPI/Credential Manager; yedek stdlib `sqlite3` backup + arşiv.

## 6. Yetenek haritası (vizyon §5; bugün → hedef)

Risk = §5.2. "Bilinmiyor" hücreleri doğrulanmadı; tahminle doldurulmadı.

| Kategori | Yetenek | Bugün (araç/dosya) | Durum | Risk | Hedef adaptör |
|---|---|---|---|---|---|
| OS | Klavye/fare | computer-use MCP, `pyautogui`, `screen_click` (`tools/local.py`) | Kısmi | R1 | MCP (pinli) + UIA |
| OS | Pencere yönetimi | listele/odakla (MCP `windows/focus`, `tools/window_state.py`) | Kısmi (taşı/boyutla/küçült/kapat yok) | R1 | Win32 çekirdek aracı |
| OS | Uygulama başlatma | `open_target` (`tools/local.py`) | Doğrulandı (birim değil, canlı) | R1 | çekirdek |
| OS | Uygulama kapatma / süreç | yalnız `run_powershell Stop-Process` (onaylı) | Kısmi | R2 | çekirdek + doğrulayıcı |
| OS | Pano | **kaldırıldı** (2026-11-19, Eray kararı); `core/secret_filter.py` kalır (araç çıktısı, gizli tarama) | — | — | — |
| OS | Ekran gözlemi | Omni-Watch, `see_screen`, `tools/vision.py` | Kısmi | R0 | çekirdek |
| OS | Görev çubuğu / pencere geometrisi | `body/pet_windows.py`, `body/geometry.py` | Kısmi | R0 | çekirdek |
| OS | Çoklu monitör / DPI | `tools/vision.py`, `body/pet_config.py` | Kısmi | R0 | çekirdek |
| Tarayıcı | Başlat/kapat | Opera exe; Playwright | Kısmi | R1 | Opera (ADR-014) |
| Tarayıcı | Sekme yönetimi | yok | Yok | R1 | CDP → Lucy Opera eklentisi → UIA |
| Tarayıcı | Gezinme / sayfa okuma / site etkileşimi | Playwright `browser_*` (ayrı profil) | Kısmi | R0/R1 | Opera + Playwright yedek |
| Tarayıcı | Arama | `web_search` (`tools/web.py`) | Doğrulandı (birim değil, canlı) | R0 | çekirdek |
| Tarayıcı | İndirme | Bilinmiyor | Bilinmiyor | R1 | Opera |
| Tarayıcı | Medya oynatma / durumu | medya tuşları + WinRT SMTC, `tools/youtube_fast.py` | Kısmi | R1/R0 | Opera + SMTC doğrulayıcı |
| Tarayıcı | Durum gözlemi | `browser_state` (yalnız Playwright) | Kısmi | R0 | Opera |
| Geliştirme | Terminal / PowerShell | `run_powershell` (olumlu liste) | Kısmi | R0–R2 | çekirdek |
| Geliştirme | Dosya sistemi / kod yazma | `read/write/edit_file`, `list_dir`, `search_files` | Kısmi | R0/R2 | çekirdek |
| Geliştirme | Hata ayıklama / test / derleme | yalnız PowerShell üzerinden | Kısmi | R1/R2 | CLI adaptörleri (Y3) |
| Geliştirme | Sürüm denetimi | yalnız PowerShell üzerinden | Kısmi | R1/R2 | CLI adaptörü |
| Geliştirme | Proje yönetimi | yok | Yok | R1 | proje belleği + araç |
| Dış | İnternet araştırması | `web_search`, Playwright | Kısmi | R0 | çekirdek |
| Dış | API'ler | genel HTTP aracı Bilinmiyor | Bilinmiyor | R1–R3 | HTTP/OpenAPI adaptörü (Y3) |
| Dış | Entegrasyonlar | tek MCP (`ComputerMCP`); `tools/mcp_manager.py` kullanılmıyor | Kısmi | değişken | MCP adaptörü (Y3) |
| Dış | Veri işleme | `tool_synthesizer` betikleri (onaysız) | Güvenilmez | R2 | STAGING hattı (Y4) |
| Dış | Arka plan işleri | `core/scheduler.py`, `core/tasks.py` | Güvenilmez | değişken | Task Runner |
| Beden | Poz / jest / yürüme / oturma | `core/posture/`, `body/*`, `jarvis_bridge.py` | Doğrulandı | R0 | Body Director |
| Kazanma | Keşif / edinme / üretme / sürüm | yok | Yok | R2+ | §7 |

## 7. Yetenek kazanma katmanı (Planlı; ADR-024)

Tool Runtime **etkin** yetenekleri çalıştırır; kazanma katmanı yeteneklerin **yaşam döngüsünü** yönetir. İkisi aynı
kaydı paylaşır.

**Yaşam döngüsü:** `keşfedildi → aday → hazırlandı (STAGING) → test edildi → doğrulandı → etkin (EXTENSIONS) →
emekli / geri alındı`. `reddedildi` gerekçesiyle saklanır (aynı aday yeniden denenmez).

**Kaynaklar** (hepsi aynı manifest sözleşmesine iner):
- MCP sunucuları (mevcut computer-use MCP de köken + sürüm pin ile bu türe çekilir).
- CLI: PATH ve kurulu araçlar, winget, **CLI-Hub / CLI-Anything** (HKUDS, Apache-2.0: `cli-hub` kayıt defteri +
  kodlama ajanlarına üretici eklenti; çıktı `--help` ile kendini tanıtan, JSON veren CLI'lar; Python 3.10+;
  Windows'ta üretici Git Bash/WSL ister; bazı CLI'lar arkadaki uygulamanın kurulu olmasını ister), Lucy'nin
  ürettiği CLI'lar. **CLI-Anything bir kaynaktır, zorunlu bağımlılık değildir.** Topluluk kodu olduğu için STAGING
  + inceleme + izolasyon şarttır; Lucy'nin sistem Python'una kurulmaz.
- HTTP API (OpenAPI; anahtar gizli bilgi deposundan çağrı başına).
- Python paket/betik (izole ortam), PowerShell modül/betik.
- Windows otomasyonu: UI Automation (`tools/ui_tree.py`), COM.
- Tarayıcı eklentisi (ör. Lucy Opera eklentisi).
- Lucy'nin kendi ürettiği araçlar (`tool_synthesizer`'ın yerini alan hat; her zaman STAGING'den).

**Keşif:** salt okunur yerel envanter (PATH, kurulu uygulamalar, winget, PowerShell modülleri, MCP sunucuları,
mevcut araçlar) → "bu makinede ne yapabilirim" haritası. Boşluk tetiği: Task Runner arıza teşhisi "araç yok"
derse eksik yetenek kaydı açılır. Dış arama (R0): CLI-Hub, MCP kayıtları, PyPI.

**Değerlendirme:** ihtiyaca uyum, güven (kaynak, lisans, bakım), istediği izinler, ağ/dosya erişimi, Windows uyumu,
bağımlılık ayak izi, maliyet, çakışma.

**Çoğalmayı önleme:** her yetenek kontrollü bir taksonomiden `provides` kimlikleri bildirir (ör.
`browser.tab.close`, `media.playback.state`, `file.convert.pdf`) ve anlamsal açıklama taşır. Edinmeden/üretmeden
önce aynı `provides` ve benzer açıklama (embedding) aranır; varsa yeniden kullanılır/genişletilir. Aynı kimliği
sağlayan birden çok etkin yetenekte biri birincil, diğerleri sıralı yedek ya da emekli. Periyodik denetim raporlar.

**Test ve doğrulama:** paket = manifest + sözleşme (ToolSpec) + birim/duman testleri + (durum değiştiriyorsa)
sonkoşul doğrulayıcısı. STAGING sandbox'ında koşar; "altın görev" eval'i. Terfi: testler geçer, beyan dışı gizli
bilgi erişimi yok, risk katmanı atanmış, R2+ veya Lucy'nin ürettiği kodsa Eray onayı.

**Sürüm ve geri alma:** eklenti başına semver; kayıt etkin sürümü pinler, son N sürüm saklanır; geri alma = pin'i
önceki sürüme çevirmek + git geçmişi; her terfi/geri alma kayda yazılır.

**İzolasyon:** eklentiler varsayılan olarak süreç dışı (alt süreç / MCP / CLI); kendi Python ortamı ve kilidi
(Lucy'nin sistem Python'u ve `requirements.lock` dokunulmaz); arındırılmış ortam değişkenleri; çalışma dizini
eklentinin veri klasörü; zaman aşımı + Job Object (CPU/RAM sınırı, kapanınca öldür). **Dürüst sınır:** Windows'ta
süreç başına ağ engelleme yönetici yetkili güvenlik duvarı kuralı ister; ağ erişimi beyan edilir ve izlenir, tam
yaptırılamaz. Süreç içi eklenti yalnız insan incelemesinden geçmiş çekirdek kod için; Lucy'nin ürettiği kod asla
süreç içi çalışmaz.

**İlişkiler:** edinme L3 (incelenmiş dış kurulum) ya da L4 (yeni kod) ile olur. Öğrenme döngüsü beceri (prosedür)
üretir; kazanma katmanı araç (kod/entegrasyon) üretir. **Canlı adımlar (kurulum, staged kodu çalıştırma, terfi)
G-SEC'e tabidir** (ADR-013 yorum maddesi).

## 8. Katman yerleşimi, veri sınıfları ve koruma (Planlı; ADR-025, 026, 028, 029)

### 8.1 Bugünkü yerleşim (doğrulandı)
- Kod ile veri iç içe: `memory/` paketinde `jarvis.db` + `gist_tail.jsonl`; `config/` içinde üretilmiş
  `.code_state.json` + `changelog_history.jsonl`; `tools/` içinde eylem araçları + geliştirici araçları + 19
  doğrulanmamış üretilmiş betik (`tools/generated/`); `data/` içinde durum JSON'ları, `browser_profile`,
  `api_token.txt`, `custom_skills.json`, `synthesized_tools.json`.
- Git: yerel depo sağlıklı (46 commit, 11 etiket, pre-commit). **Uzak depo yok.** `.env` ve `data/api_token.txt`
  geçmişte hiç commit edilmemiş. Kişisel veri ignore'da ama hiçbir yedekte değil. `data/preferences.json` izleniyor.
- `model/` git dışı; tek kopya `C:\Users\Eraychu\Jarvis_eski_yedekler\pre_v12_full_20261115_1942\model\` (aynı
  disk, `lucyHome.vrm` yok, `model.vroid` farklı sürüm).
- `backups/agent_undo` dosya geri alma günlüğüdür, yedek değildir.

### 8.2 Hedef katmanlar (dosya taşıma D izinde, önce yedek + ADR ile)

| Katman | Fiziksel yer (hedef) | Git | Kim yazar | Değişiklik / geri alma |
|---|---|---|---|---|
| CORE kod | mevcut paketler yerinde (`core/ soul/ mind/ body/ perception/ memory/*.py voice/*.py frontend/ ui/ tests/`, çekirdek `tools/`, statik `config/`) | ana repo | Eray, Claude; Lucy yalnız L4 önerisiyle | commit + test + lint + etiket; `git revert` |
| CORE varlıkları | `model/`, `frontend/animations/animations.pak`, `voice/studio/` | `model/` git dışı → veri yedeğine zorunlu | Eray | yedekten geri yükleme |
| EXTENSIONS | `extensions/<id>/` (manifest.yaml, kod, kilit, tests, CHANGELOG) | ayrı git deposu önerilir (açık karar) | yalnız kazanma katmanı, onaylı terfiyle | sürüm pin + depo geçmişi |
| STAGING | `staging/<aday-id>/` | git dışı | kazanma katmanı / Lucy | sandbox; asla etkin araç yolunda değil |
| DATA | tek veri kökü (öneri `data/`): `state/`, `memory/`, `experience/`, `projects/`, `self/`, `extensions/<id>/` | git dışı | yalnız ilgili otorite | şema sürümü + göç; göç öncesi zorunlu yedek |
| SECRETS | bugün `.env` + `data/api_token.txt`; hedef Credential Manager / DPAPI | **asla** | Eray | yedekte ayrı ve şifreli |
| LOGS | `logs/` (+ `logs/test`) | git dışı | log altyapısı | saklama süresi |
| BACKUPS | proje dışında + makine dışı ikinci hedef | asla | yedek aracı | geri yükleme provası |

Ön koşul: ★ `core/paths.py` yol otoritesi (ilk adımda davranış aynı). Mevcut öğelerin hedefi:
`tools/generated/` → STAGING adayı; `data/synthesized_tools.json` → kazanma kaydına göç adayı;
`data/custom_skills.json` → prosedürel bellek; `config/.code_state.json` + `changelog_history.jsonl` → DATA;
geliştirici araçları → `devtools/`; computer-use MCP → EXTENSION (köken + sürüm pin).

### 8.3 Veri sınıfları (Planlı; ADR-028)

| Sınıf | Örnek | Git | Yedek | Saklama | Eklenti okuyabilir mi |
|---|---|---|---|---|---|
| Gizli | API anahtarı, token | asla | ayrı + şifreli | — | yalnız beyanla, çağrı başına |
| Kişisel/hassas | pano, ekran kareleri, ses, sohbet | asla | şifreli | kısa (pano 7 gün, halkalar RAM) | hayır (varsayılan) |
| Kişisel/kalıcı | bellek, ilişki, benlik, deneyim | asla | şifreli | uzun | beyan + onay |
| Operasyonel | görevler, zamanlamalar, durum JSON | asla | evet | orta | sınırlı |
| Türetilmiş | embedding, önbellek, loglar | asla | isteğe bağlı | kısa | sınırlı |
| Kod/belge | kaynak, belge, test | evet | git + GitHub | kalıcı | evet |

Veri şeması: bugün `core/state_schema.py` yalnız 4 JSON dosyasını kapsar; SQLite tablolarında göç çerçevesi yok.
★ Tüm depolar için şema sürümü + ileri/geri göç (ADR-029).

### 8.4 Üç koruma katmanı (Planlı; ADR-026)

| Katman | Kapsam | Bugün | Hedef kurallar |
|---|---|---|---|
| 1. Yerel git | kod, belgeler, testler | Doğrulandı | aşama etiketleri; pre-commit gizli bilgi tarayıcısı ✅ (`tools/secret_scan.py`, 2026-11-18; geçmiş temiz); Lucy'nin L4 commit'leri yalnız dal/worktree'de, birleştirmeyi Eray yapar |
| 2. Özel GitHub | kodun ve belgelerin uzak geçmişi (+ ayrı extensions deposu) | Yok | ön koşul: tüm geçmişte gizli bilgi taraması, `.gitignore` denetimi, `voice/studio/*.wav` ve `data/preferences.json` kararı; depoyu Eray açar; push yalnız Eray onayıyla; **veri yedeği değildir** |
| 3. Bağımsız veri yedeği | DATA, `model/`, kişisel ayarlar, ayrı ve şifreli gizli bilgi | Yok | SQLite çevrim içi yedek API'si; zaman damgalı şifreli arşiv; proje dışı + makine dışı ikinci hedef; 7 gün / 4 hafta / 12 ay saklama; Windows Görev Zamanlayıcı (Lucy kapalıyken de); **geri yükleme provası** (geçici klasöre geri yükle, `PRAGMA integrity_check`, şema kontrolü, çevrimdışı bellek eval'i, manifest özeti) ayda bir ve her veri göçünden önce/sonra; sonuç debugPanel "Sağlık" + `AI_HANDOFF.md` |

Eray'ın gerçek Opera profili Lucy'nin yedek kapsamında değildir (Opera'nın kendi eşitlemesi).

## 9. Veri akışları (hedef)

### 9.1 Sesli tur (bugün çalışan akış + hedefteki farklar)
```
mikrofon → voice/listener.py (STT) → filtreler (dolgu, hitap, kural, onay) → lucy_presence (beden komutu)
 → veto_gate → anlama (mind/turn_control; hızlı iş core/understanding/turn) → jarvis.ask (core/brain.py)
   (fast_reflex 2026-11-20 silindi, ADR-048)
     ├ plan_turn: fast_lane | router ∥ bellek ön-getirme
     ├ mood tick + repair + emotion_sync
     ├ _build_context: persona + bellek + özetler + ★Activity + snapshot + bütçe
     └ sohbet şeridi (akış → cümle → Fish TTS) | araç şeridi (araç döngüsü → critic → kayıt)
 → irade etiketleri temizlenir (ham metin yalnız will.note_reply'a) → voice_gate/repeat_guard → speaker → avatar
   (lip-sync, jest)
 Kendiliğinden söz (canlilik.v1): initiative tick → urges.should_fire → zemin talebi → voice_gate → speaker
Hedef farklar: araç çağrıları ★Tool Runtime'dan (risk + kirlenme + yapısal sonuç + doğrulayıcı);
"ne yapıyorsun?" ★Activity kaydından cevaplanır.
```

### 9.2 Lucy'nin kendi etkinliği — vizyon sahnesi: "görev çubuğunda oturup Opera'da YouTube izlemek" (hedef)
```
★Agenda tetiği (Eray odakta ve bölünemez, Lucy sıkılmış; ilgi alanında yeni video)
 → süzgeçler: G-SEC kapalı mı? izin profili (R1 izleme serbest) · modlar / sessiz saat · ses çakışması
   (Eray oyunda/görüşmede mi) · kaçak döngü sigortası (maliyet tavanı yok — Açık karar 4, vizyon §19A) · ekran yeri (açık karar)
 → ★Activity.request(watching, origin=self, goal, why)   [henüz "aday"]
 → ★Task Runner: Opera'yı aç/sekme (★Tool Runtime, ADR-014 mekanizması) → oynat
 → doğrulayıcı: SMTC/sayfa "oynuyor" der → Activity "watching" BAŞLAR (kanıt yoksa başlamaz)
 → ★Body Director: hedef pencere dikdörtgeni → çapa (görev çubuğu ya da pencere üst kenarı) → posture.request
   (ledge/taskbar sit) → yön: pencereye dön (sırt kullanıcıya) → bakış: video alanı
 → ★katalog: oturma döngüsü + additive bacak sallama + göz kırpma + baş takibi
 → algı: tools/video.py transkript / attention → izlerken tepki (voice_gate, bölünebilirlik)
 → Eray konuşursa: Activity.interruptible → video duraklat (doğrulanır) → kullanıcıya dön → sohbet → devam
 → bitiş: oynatma durdu (kanıt) → Activity biter → epizot kaydı ("ne izledim, ne düşündüm") → ilgi gücü güncellenir
   → paylaşmaya değerse "keşif" kuyruğu
```
G-SEC kapanmadan bu akış canlıda etkinleştirilemez (ADR-013).

### 9.3 Araç → doğrulama → öğrenme (hedef)
```
niyet → ★ToolSpec seçimi (provides + risk + izin profili + kirlenme)
 → onay gerekiyorsa (yalnız üç kırmızı çizgi): araç adı + etki söylenir; cevap anlama katmanında anlaşılır
   (ADR-043); belirsiz/zaman aşımı ret
 → yürütme (zaman aşımı, iptal) → ★ToolResult {ok|error|denied|timeout|unverified, kanıt}
 → ★doğrulayıcı: dünyayı gözle (sekme gerçekten kapandı mı? dosya var mı? video oynuyor mu?)
 → başarısızsa arıza teşhisi (tarayıcı yanıt veriyor mu, pencere erişilebilir mi, arayüz değişti mi,
   izin eksik mi, yöntem güvenilmez mi, başka yol var mı) → strateji değişikliği (aynı komut körlemesine değil)
 → deneyim kaydı (Task Runner adımı) → boşta yansıma → aday beceri → kontrollü doğrulama → terfi (L1)
```

### 9.4 Çökme → kurtarma (hedef)
```
Çizici çöker → Shell sayfayı yeniden yükler → Core'dan duruş/duygu/etkinlik hidrasyonu; bellek ve görevler etkilenmez
Core çöker → başlatıcı yeniden başlatır → Activity + Task Runner kalıcı kayıtları okunur → checkpoint'ten devam
  (yan etkili adım yeniden yapılmadan önce doğrulayıcıyla dünya kontrol edilir)
Veri bozulması → geri yükleme provasıyla doğrulanmış son yedekten geri yükleme
```

### 9.5 Eksik yetenek → kazanma → geri alma (hedef)
```
görev başarısız: "bu iş için araç yok" → eksik yetenek kaydı (provides: x.y.z)
 → kayıtta aynı provides / benzer açıklama var mı? → varsa yeniden kullan
 → yoksa keşif: yerel envanter → CLI-Hub / MCP kaydı / PyPI → (yoksa) Lucy kendi aracını üretir (L4)
 → değerlendirme → STAGING (izole ortam, sandbox) → testler + altın görev
 → terfi isteği (Eray onayı; G-SEC kapalıysa durur) → EXTENSIONS'ta etkin, sürüm pinli
 → sorun çıkarsa: pin önceki sürüme → kayıt geçmişine yazılır
```
(ADR-046 ile değişti, 2026-11-20) Lucy'nin kendi aracının terfisi Eray onayı beklemez: test + otomatik yedekle
EXTENSIONS'a geçer. CORE'u değiştiren kod ayrı dalda Eray'ın incelemesini bekler (§10 madde 18; ayrıntı 6. adımda).

## 10. Değişmez ilkeler

Mevcut ilkeler (Faz 1'den beri):
1. **Her durumun tek otoritesi var.** PostureMachine duruşun, `mood.py` duygunun, `state_manager` kural/modun tek
   yazarıdır. `core/activity` etkinliğin tek yazarıdır (2a); ★ Task Runner görevlerin tek yazarı olacak.
2. **Organlar birbirinin iç koduna erişemez.** EventBus ve public API üzerinden haberleşir.
3. **Frontend karar vermez.** Yalnız backend komutlarını çizer.
4. **Her ses çıkışı RepeatGuard'a girer.** Akış dahil.
5. **Yeni özellik kapalı doğar.** Bayrak arkasında, test edilerek açılır.
6. **Gecikmeli callback'lerde durum callback anında yeniden okunur.**
7. **Her verinin tek kaynağı var.** Kopya/alias yasak.
8. **Fiziksel olaylarda debounce şart** (0.8 sn).
9. **Çift kopya dosya/import yasak.**
10. **Hatalı girdi sessizce varsayılana düşmez.** Logla ve yoksay.

Yeni ilkeler (2026-11-18):

11. **Komut başarı kanıtı değildir.** Yürütme ve doğrulama ayrıdır; araç yanıtı kullanıcının göreceği sonucun
    kanıtı sayılmaz.
12. **Etkinlik yalnız kanıtla başlar ve biter.** Avatar gerçek etkinliği yansıtır; sahte meşguliyet yoktur.
13. **Model kimlik değildir.** Kimlik, kişilik, bellek, araçlar ve durum modelden bağımsızdır.
14. **Yetenek ≠ izin.** Lucy'nin yeteneği tam olabilir; her çağrı risk katmanı ve izin profilinden geçer.
    (ADR-046 ile netleşti, 2026-11-20) İzin = üç kırmızı çizgi (madde 26). Eray'ın isteği güvenlik onayı
    gerektirmez; onay kapısı yalnız bu çizgilerde çalışır. Risk katmanları 4. adımda bu çizgilere iner.
15. **G-SEC — güvenlik geçidi (değişmez).** Güvenlik borcu kapanmadan Lucy'nin otonom etkinlikleri ve kendini
    geliştirme mekanizmaları **canlı olarak etkinleştirilemez**. Kapanış ölçütü — dördü de giderilmiş ve testli:
    (a) onay ayrıştırıcı: ret kelimeleri ret, soru araç adını ve etkisini söyler, zaman aşımı ret; birim testli +
    canlıda "yapma" denenmiş; (b) onaysız kod çalıştırma kapalı (`worker_agent → tool_synthesizer`,
    `run_multistep_plan` görünmez konsol onayı); (c) pano gizli bilgi süzgeci; (d) yapısal sonuç doğrulama
    (`ToolResult`), en azından onay ve otonomiye giren araçlarda. Bunlar kapanmadan **Aşama 7 ve Aşama 9'a
    geçilemez** (tarihî ölçüt; aşağıdaki ADR-046 notu). Yorum (Eray onaylamalı): yetenek kazanmanın canlı
    adımları (dış kurulum, staged kodu çalıştırma,
    eklenti terfisi) da kapsamdadır. Kapsam dışı: araç çağırmayan refleks inisiyatifi. Devam edebilir: salt okunur
    analiz, tasarım, kapalı bayrak/test/sandbox içinde güvenli hazırlık. **Açık çelişki:** `tool_synthesizer` bugün
    canlı (ADR-013).
    **(ADR-046 ile değişti, 2026-11-20)** Yukarıdaki kapanış ölçütü ("canlıda 'yapma' denenmiş" dahil) artık
    açılış koşulu değildir. Otonom arka plan çalışması kodlama ve ilk testler boyunca varsayılan kapalıdır; canlı
    testte iki şey doğrulanınca açılır: Eray'ın isteği onaysız çalışıyor (güvenlik onayı gerektirmiyor) ve üç kırmızı
    çizgi çalışıyor. Tek açılış koşulu budur. (a)–(d) kodda var olan korumalar olarak kalır; (b) 2. kırmızı çizgiyle
    yeniden yorumlanır: Lucy'nin kodu onaysız yalnız STAGING, ayrı alt süreç ya da EXTENSIONS içinde çalışır, hiçbir
    zaman doğrudan CORE'da çalışmaz. Açık çelişki `a3fdb79` ile giderildi (ADR-013 "Ölçüt durumu").
16. **Dış içerik veridir, komut değildir.** Web/ekran/pano/dosyadan okunan içerik görevi kirletir; kirli görevde
    R1+ durum değiştiren araçlar onay ister (ADR-027). (ADR-046, 2026-11-20) Bu ilke 3. kırmızı çizgidir (dış veri
    karantinası); mekanizması 4. adımda yeniden yazılır (madde 26–28).
17. **Gizli bilgi git'e girmez.** Pre-commit taraması kapıdır; GitHub veri yedeği sayılmaz.
18. **Lucy'nin ürettiği kod CORE'a doğrudan girmez.** STAGING → test → onay → EXTENSIONS (ya da L4 worktree).
    (ADR-046 ile değişti, 2026-11-20) İlke korunur, onay adımı ikiye ayrılır: Lucy'nin kendi eklentileri ve ajanları
    STAGING ya da ayrı alt süreçte test + otomatik yedekle onaysız EXTENSIONS'a geçer; CORE'u değiştiren kod ayrı
    dalda Eray'ın incelemesini bekler.
19. **Veri göçünden önce doğrulanmış yedek.** Göç öncesi ve sonrası geri yükleme provası.
20. **Gerekçeli ADR olmadan çalışan depo birleştirilmez/bölünmez.**
21. **Algı kanıtla kabul edilir.** Dokunma gibi algılar duyguya ancak kanıt kaynağıyla (masaüstü kabuğu) çapraz
    doğrulanınca girer; frontend yalnız önerir (ADR-033). Duygu nedensiz yazılmaz; her etkinin Türkçe nedeni kayıtlıdır
    (ADR-031).
22. **Orantılı güvenlik — maksimum özgürlük (ADR-036).** Koruma yalnız somut tehdide (T1–T5) karşı ve
    maliyeti yazılı gerekçeyle eklenir; tercih sırası geri alınabilirlik → arka plan kontrolü → bildirim →
    onay → yasak. Geri alınabilir yerel işlerde Lucy serbesttir; geri döndürülemez, dışa giden, satın alma ve
    ciddi sistem değişikliği onaylıdır; R4 otonom asla. (ADR-046 ile değişti, 2026-11-20) Onay listesi artık üç
    kırmızı çizgidir (madde 26); Eray'ın isteği güvenlik onayı gerektirmez; dışa giden iş yalnız Eray adına olduğunda
    onaylıdır. Tehdit modeli ve tercih sırası korunur.
23. **Lucy anlayarak çalışır, anahtar kelimeyle değil (ADR-043; Eray 2026-11-19, temel yapı taşı).** Eray'ın
    sözüne bağlı kararlar `core/understanding` (bağlamlı, zengin anlam) üzerinden verilir. Kalıp, kelime listesi ve
    evet/hayır etiketi kullanılmaz. Bir işin yapılması kanıtla olur: sözden alıntı + bağımsız denetçi. Regex yalnız
    biçim işlerinde kalır. Anlaşılamayan sözde iş yapılmaz.

Anayasa ilkeleri (2026-11-20, ADR-046; birebir metin vizyon Ek D):

24. **İrade.** Lucy pasif ayna değildir. İstediği şey reddedilince istek şiddetine, duygusuna ve Eray hakkındaki
    izlenimlerine göre pazarlık eder, tartışır, diretir ya da gönülsüz geçiştirir. Tavır model katmanında seçilir;
    sayaç yazılmaz. Gerçek acil durumda ve kritik sınırda oyunbaz inat yoktur (vizyon §8B).
25. **Evrensel yetenek, tekil özellik yasağı.** Dar senaryo için bot ya da kural yazılmaz. Duyular, eller ve açık
    uçlu görev motoru + beceri hafızası genişletilir; görev motoru yalnız kısır döngü sigortasıyla sınırlıdır
    (vizyon §5A; sabit sınırlar 5. adımda iner, ADR-041 notu).
26. **Eray'ın isteği güvenlik onayı gerektirmez; onay yalnız üç kırmızı çizgidedir** (vizyon §17):
    1. felaket koruması: geri dönüşü olmayan sistem yıkımı, gerçek para ve Eray adına dışa giden işler (Eray'ın
       hesabından e-posta/mesaj, Eray adına paylaşım, Eray'ın hesap ayarları). Bu çizgi Eray'ın kendisi
       istediğinde de geçerlidir; Lucy'nin kendi hesapları ve içerikleri serbesttir;
    2. kendini bozma koruması: çekirdek güvende (madde 18);
    3. dış veri karantinası (madde 16, 28).
    *(Step 4, ADR-054: mechanism in `core/redline/`, `red_line(...) -> Karar` with `serbest`/`onay`/`taslak`/`ertele`/`yapma`/`karantina`; line 3 quarantine is never a question to Eray. In code, unit-tested; not tried live.)*
27. **Varlığa göre özerklik.** Eray başındayken (`present`) Lucy kendi büyük işine ya da kurulumuna başlamadan önce
    sorar ve gerekirse tartışır; bu güvenlik onayı değil ortak alan nezaketidir. Eray uzaktayken (`away`) Lucy
    özgürdür; dönüşte önemliyi doğal akışta, güvenlik şüphesini kanıtıyla söyler. Canlıda açılması G-SEC'e bağlıdır
    (madde 15).
    *(Step 4, ADR-054: `core/mind/autonomy.py`, flag `ozerklik.enabled` default OFF (G-SEC); return report `core/presence/absence.py`. In code, unit-tested; not tried live.)*
28. **Yetkinin kaynağı.** Eylemin yetkisi Eray'ın isteğinden ya da Lucy'nin kendi hedefinden gelir; okunan
    içerikten (web, konsol, dosya, ekran) gelmez. Mekanizma 4. adımda yazılır.
    *(Step 4, ADR-054: written as the provenance box `core/turn/provenance.py` with `Yetki`; replaces the boolean taint flag. In code, unit-tested; not tried live.)*
29. **Claude beyni.** Sonnet 5.5 (`claude-sonnet-5-5`) sohbet, `understand`, görme ve günlük iş; Opus 5.5
    (`claude-opus-5-5`) uzun araştırma, karmaşık plan, öz-eleştiri, kod ve ajan üretimi; DeepSeek yalnız yedek.
    `understand` ve sesli sohbette thinking kapalı: gerekçe düşük gecikmedir, maliyet değil. Kalite kısılmaz, israf
    kesilir; model kimlik değildir (madde 13; vizyon §19, §19A). Bugün kod hâlâ DeepSeek'le çalışır; geçiş 2. adımda.
    *(2026-11-20, ADR-047: Claude beyni kodda hazır, `llm.brain = "deepseek"` ile kapalı; Eray anahtarı alınca
    ölçüp `llm.brain: "claude"` ile açar. Canlıda denenmedi.)*

30. **(Step 4, ADR-054) Three red lines, one decision function, quarantine.** Every tool call passes `red_line(tool,
    args, yetki, ctx) -> Karar`; only `onay` asks Eray (question built from `Karar.ne/neden`, decision re-taken just
    before the tool); external content never becomes a question to Eray (`karantina`); no judge / timeout / low
    confidence -> the line is assumed (fail-closed). Autonomy by presence stays behind G-SEC (`ozerklik.enabled` OFF).

## 11. Bilinen sınırlar ve açık riskler (özet)

- Güvenlik borcu maddeleri kodda giderildi (§4); (a) A1 ile yeniden yazıldı; hiçbiri canlıda doğrulanmadı.
  `tool_synthesizer` açık çelişkisi `a3fdb79` ile giderildi
  (ADR-013 "Ölçüt durumu"). G-SEC açılışı Eray'ın iki canlı doğrulamasını bekliyor (§10 madde 15; ADR-046 ile
  değişti, 2026-11-20).
- Avatar ve kişisel veri yedeksiz; uzak kod deposu yok (B izi).
- Opera GX'in gerçek profilde CDP'ye izin verip vermediği Bilinmiyor (Chromium 136+ kısıtı; ADR-014).
- Windows'ta eklenti başına ağ engelleme tam yaptırılamaz (ADR-024).
- Karışık DPI davranışı test edilmedi.
- Persona [KİMLİK KURALI] ile vizyonun dürüstlük ilkesi arasında açık karar (ADR "Açık kararlar").
- Açık kararların tam listesi: `docs/ARCHITECTURE_DECISIONS.md`.
