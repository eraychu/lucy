# Lucy — Stabil Çekirdek Yol Haritası

Son güncelleme: 2026-11-17. Bu dosya projenin yeniden yapılandırma planıdır.
Her faz bitiminde "Durum" bölümü güncellenir.

## Nihai vizyon (neyi taşıyacak temel)

Windows masaüstünde, çerçevesiz şeffaf pencerede yaşayan Lucy:

- **Beden:** Masaüstünde yürür, pencere kenarına oturup bacak sallar, tutulup
  sürüklenince fiziğiyle sallanır, dürtülünce/okşanınca tepki verir.
- **Algı:** 7/24, 0 API token ile ekran + sistem sesini (WASAPI loopback) RAM
  halkasında tutar; video/oyun/işe bağlamsal tepki verir (Omni-Watch).
- **Zihin:** İç sesi, kademeli değişen ruh hali, eylem hafızası vardır.
  Yapmadığını "yaptım" demez, kendini tekrar etmez.

Bu vizyonun her parçası bir **otoriteye** oturur:

| Vizyon parçası | Otorite / katman |
|---|---|
| Yürüme, oturma, tutulma, düşme | `posture/` PostureMachine |
| Ruh hali, iç ses, konuşma hakkı, tekrar yasağı | `mind/` Snapshot + VoiceGate + RepeatGuard |
| "Yapmadığını yaptım deme" | `mind/` eylem defteri (yalnız doğrulanmış eylem) |
| Sohbet, barge-in, gecikme | `turn/` TurnPipeline |
| Ekran + ses izleme | `perception/` (ayrı süreç, Omni-Watch) |
| Yeni özellikler | `modules/` (bus + manifest sözleşmesi) |

## Değişmez ilkeler

1. Önce ölç, sonra değiştir.
2. Her adım küçük, ayrı commit, geri alınabilir. Big-bang birleştirme yok.
3. Yeni otorite önce **gölge modda** çalışır; eskiyle sapma sıfırlanınca devreye girer.
4. Korunan dört sistem (kamera kadrajı, pencere tabanlı yürüme + çoklu monitör,
   spring fizik + collider, bakış takibi) yeniden yazılmaz; her fazda test edilir.
5. Büyük değişiklikten önce: ne, hangi dosyalar, neden → onay → uygulama.
6. Canlı test geçmeden "düzeldi" denmez.
7. Faz 0–5 bitene kadar yeni özellik yok. Fikirler `docs/FIKIRLER.md`'ye yazılır.

## Hedef mimari

```
Kabuk (Qt pencere: yalnız kinematik — konum, derinlik, ledge takibi)
   ↕  tek WS kanalı, tipli olaylar
Çekirdek:  bus (süreç içi olay yolu, tipli olaylar, tek hata kanalı)
           ├─ posture/    PostureMachine        → gövde otoritesi
           ├─ mind/       Snapshot, VoiceGate,  → konuşma + ruh hali otoritesi
           │              RepeatGuard, ActionLedger
           ├─ turn/       TurnPipeline          → sohbet turu, barge-in, süre bütçesi
           └─ modules/    takılabilir özellikler (manifest ile)
Algı süreci (ayrı): perception/ → yalnız hafif olay gönderir
Frontend (VRM): karar vermez; tüketir ve çizer
```

Ayrı kalanlar (birleştirilmez, tek kapıdan beslenir): `mood.py` (duygu motoru),
`state_manager.py` (izin/kural), `persona.py` (kimlik), `self_control.py`
(kullanıcı kuralı yorumlayıcı), `safety_shield.py` (kill switch),
`llm_gateway.py`, `pet_physics.py`, `pet_windows.py`.

## Fazlar

Efor: S küçük, M orta, L büyük. Çıkış kriteri karşılanmadan sonraki faza geçilmez.

### Faz 0 — Güvenlik ağı (S–M, davranış değişmez)
- [x] `.gitignore` tamamla; `git init` + `baseline-v0` etiketi.
- [x] `tests/run_all.py`: tüm testleri tek komutla çalıştır, özet + çıkış kodu.
- [x] Mevcut test sonuçlarını baseline olarak kaydet (`docs/BASELINE.md`).
- [x] `pet_visual_test.py`'ye senaryo: `ledge_sitting` + `speaking` + jest →
      poz `ledge_sitting` kalmalı. (Bugün beklenen: hatayı yakalaması.)
- [x] Poz izi (`pose_trace`): Python + JS, `kaynak | eski → yeni | neden`.
- [x] `_swallowed` sayacı debugPanel'de görünür.
- [x] Güvenli temizlik: yedek sonrası yalnız Chromium `Cache` + `Crashpad/*.dmp`.

**Kanıt (2026-11-17):** poz izi oturma bozulmasının iki yolunu gösterdi:
`ws:lucy_state | ledge_sitting -> sitting` (durum mesajı `sitting` ledge'i düşürüyor) ve
`ws:pose | sitting -> standing` (korumasız `{type:'pose'}` Lucy'yi kaldırıyor).
Konuşma, jest ve `lucy_state standing` korumalı. Baseline: 22/23 (`agents_test` kırmızı).

**Çıkış:** Tek komutla test, git baseline, oturma hatasının yolu logda kanıtlı.

### Faz 1 — PostureMachine + alt/üst vücut ayrımı (M–L)
- [x] Saf Python durum makinesi + birim test (`core/posture/machine.py`, `tests/posture_machine_test.py`).
      Öncelik: kullanıcı > fiziksel > kural > otonom > konuşma. `landing` 0,9 sn sonra `standing`.
- [x] Tek kapı `core.posture.request(poz, kaynak, neden)`; kabuk `posture.gate()` ile karar alır,
      kabul edilmeyen poz uygulanmaz. Kabuk yokken `{type:'posture'}` yayını (`server.py`).
- [x] Gölge mod atlandı (kullanıcı kararı, 2026-11-17); doğrudan devreye alındı.
- [x] Frontend karar vermez: yalnız `{type:'posture'}` ve kabuk komutunu çizer.
      `lucy_state.pose` artık çizilmez; korumasız `{type:'pose'}` kaldırıldı.
- [x] Kural yolları otoriteye bağlı: `self_control` (kullanıcı=user, LLM=rule, kilit), `/api/lucy/mode`,
      `jarvis_bridge.set_pose`, açılış/yeniden yükleme (duruş RAM'deki makineden geri çizilir).
- [x] Okuyucular otoriteden: `consciousness` (LLM bilinç bloğu), `interaction_react`.
- [x] `_sit_on_ledge` artık `self_state`'e de `ledge_sitting` yazıyor.
- [x] Faz 0 kenar senaryosu yeşil (`pet_visual_test`), kabuk kenar kararları `pet_ledge_logic_test`'te.
- [x] UpperOverlay: `set_state` ve aksiyonlar makinenin overlay'ini besler; alt vücuda dokunmaz.
- [x] Duruş aksiyonları (`sit`, `lie_down`, `sulk`, `sit_to_stand`, `stand_to_sit`) klip değil duruş isteği:
      `jarvis_bridge.send_action` → `posture.request` (sesli komut=user, LLM direktifi=rule).
      Oturuyken her aksiyon yalnız üst vücut.
- [x] Ledge drop tek alan: `self._ledge_drop` (formül `_ledge_seat_drop_px`); 20 px histerezis mevcut.
- [x] `self_state` LLM özeti duruşu makineden okur; frontend bildirimi pozu yazmaz.
      `state_manager.pose` yalnız kayıtlı kural isteği (açılışta bir kez otoriteye sorulur).
- [ ] Kalan `posture_contract_test.py` grep kontrolleri → davranış testleri.

**Çıkış:** Otururken konuşma/dürtme/okşama/mod değiştirme/reload senaryolarında poz kaymıyor.

### Faz 2 — Kanıtlı küçük düzeltmeler + TurnPipeline iskeleti (S–M, her biri ayrı commit)
- [ ] `core/turn/pipeline.py`: `fast_lane.classify()` turda bir kez; Chat Lane'de router/critic/
      recovery/repair_loop/veto_gate hiç import edilmez; Tool Lane yalnız açık masaüstü görevi.
- [ ] `router.py`: `max_retries=0`, toplam süre sınırı, düşerse yerel rota.
- [ ] Literal örnek kalıpların kaldırılması: `brain.BASE_SYSTEM_PROMPT`
      ("canım/yakışıklı/kuzum", "Hıh, sanki..."), `mood.prompt_line`
      ("paşam"), `self_control.ack_for` ("Hıh." / "Peki canım,").
- [ ] `_is_ack`: Lucy soru sorduysa "evet/tamam" yutulmaz.
- [ ] `fast_lane`: uzun doğal sohbetin gereksiz router'a düşmesini azalt.
- [ ] API güvenliği: `/api/command`, `/api/voice`, `/api/upload`,
      `/api/lucy/mode` için token (telefon akışı korunarak).
- [ ] Bozuk turn-based mod devre dışı.

**Çıkış:** Sohbette router kaynaklı gecikme < 1,5 sn; yetkisiz LAN komutu reddediliyor.

### Faz 3 — Olay yolu + modül sözleşmesi (M)
- [ ] Tipli süreç içi `bus` ve tek hata kanalı (`_swallowed` yerine raporlanan hata).
- [ ] Modül manifesti: okur / yazar / bayrak / yayınladığı olaylar / kapatma yolu.
- [ ] `interaction_react`, `watch_react`, `inner_monologue` bus'a taşınır (davranış aynı).

### Faz 4 — `mind/` (L)
- [ ] `MindSnapshot`: tur başına tek, değişmez anlık görüntü.
- [ ] `VoiceGate.say(intent, snapshot)`: meşgul/sessiz/oran kapısı + üretim + TTS + log.
- [ ] `RepeatGuard`: son 15 cümle, açılış kelimeleri, n-gram; yakalanırsa
      yasak listesiyle bir kez yeniden üret (susmak yerine).
- [ ] `ActionLedger`: eylem frontend `action_done` ile doğrulanınca kaydedilir.
- [ ] Duygu → ifade yolu tek (frontend'deki ayrı affection/annoyance kaldırılır).
- [ ] Geçiş sırası: interaction → inner_monologue → watch → chat cevabı.

**Çıkış:** Benzersiz açılış oranı ölçülerek yükseldi; 4 ayrı benzerlik filtresi tek yola indi.

### Faz 5 — TurnPipeline + `brain.py` ayrıştırma (L)
- [ ] `main.py` barge-in/closure boolean'ları → açık `TurnState` makinesi.
- [ ] `brain.py` (121 KB) bölünür: istem kurulumu, araç kaydı, ask döngüsü.
- [ ] Aşama süre bütçeleri (`metrics.add_stage`); hedef: sohbette ilk ses < ~1,5 sn.
- [ ] `critic`/`recovery` yalnız araç şeridinde.

### Faz 6 — Yapılandırma + durum şeması (M)
- [ ] Tek ayar katmanı; durum dosyalarına sürüm + migration.

### Faz 7 — Temizlik (S–M)
- [ ] Ölü kod: `behavior.js` gait/aksiyon, `avatar_motion.js` fallback, turn-based mod.
- [ ] `backups/` içindeki elle yedekler git geçmişine devredilip arşivlenir.

### Faz 8 — Algı katmanı (ilk yeni modül)
Omni-Watch: ayrı süreç, özellik bayrağı arkasında, CPU/RAM bütçesiyle;
3 dk ekran + WASAPI halkası, 0 token ilginçlik skoru, 3x2 kolaj, VoiceGate onayı.
Pet penceresi yakalamadan dışlanır (`WDA_EXCLUDEFROMCAPTURE`, ayarlanabilir).

## Bozulmayı önleyen mekanizmalar

| Mekanizma | Nasıl |
|---|---|
| Git + faz etiketleri | `baseline-v0`, `faz1-tamam` … tek komutla geri dönüş |
| `tests/run_all.py` | Her değişiklikten sonra; kırmızıysa birleştirme yok |
| `pet_visual_test.py` | Korunan dört sistemin sayısal referansı |
| Gölge mod | Yeni otorite karar vermeden önce yalnız gözlemler |
| Özellik bayrakları | Yeni davranış kapalı doğar |
| Poz izi + hata kanalı | Bozulmanın nedeni logda |

## Yeni özellik şablonu (Faz 8 ve sonrası)

Her özellik eklenmeden önce yazılı cevap verir:
1. Hangi otoriteleri okuyor? 2. Hangilerine yazıyor? 3. Hangi bayrağın arkasında?
4. Hangi olayları yayınlıyor? 5. Testi nasıl, kapatması nasıl?

## Riskler

| Risk | Önlem |
|---|---|
| Gölge modda iki sistemin yarışması | Yeni otorite yalnız gözlemler |
| Grep tabanlı testlerin doğru refaktörü engellemesi | Faz 2'de davranış testine dönüşüm |
| Chromium profilinin silinip oturumların gitmesi | Yalnız Cache + dmp, önce yedek |
| `brain.py` gizli bağımlılıkları | Faz 5 öncesi ayrıntılı inceleme |
| Kapsam kayması | `docs/FIKIRLER.md`, Faz 8'e kadar bekler |

## Durum

- Faz 0: **tamam** (`faz0-tamam`). Git deposu `Jarvis/` içinde; testler sistem Python ile
  (`python tests/run_all.py`). `pet_visual_test` çalışıyor (Playwright kurulu); kenar senaryosu 5 kontrolle kırmızı.
- Sıra değişti: PostureMachine artık Faz 1, küçük düzeltmeler + TurnPipeline Faz 2.
- Faz 1: **PostureMachine devrede** (2026-11-17). Testler 24/25 (yalnız bilinen `agents_test`).
- Faz 1 tamam (`faz1-tamam`). Sıradaki: Faz 2 — TurnPipeline + kanıtlı küçük düzeltmeler.
