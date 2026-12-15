# Lucy — Stabil Çekirdek Yol Haritası

> **TARİHÎ BELGE (2026-11-18).** Faz 0–8 tamamlandı. Etkin plan artık `docs/DEVELOPMENT_ROADMAP.md`
> (ADR-016). Bu dosya geçmiş kararların kaydı olarak korunur; değişmez ilkeleri `docs/ARCHITECTURE.md` §10'a
> taşındı.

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

### Faz 2 — TurnPipeline + kanıtlı küçük düzeltmeler ✅ (`faz2-tamam`)
- [x] `core/turn/pipeline.py`: şerit (chat/tool/manage) turda BİR KEZ; sohbette router/critic/observer yok.
- [x] Gönül alma (`repair_loop`) her şeritte (LLM'siz) — önceden sohbette özür işlenmiyordu.
- [x] `router.py`: `max_retries=0`, toplam 1,8 sn bütçe (önceden ~11 sn'ye kadar), yerel rota.
- [x] Birebir kopyalanan kalıplar ("canım/kuzum/yakışıklı", "Hıh, sanki…", "paşam", "Hıh."/"Peki canım") → davranış tarifi.
- [x] Lucy soru sorduysa "evet/tamam" cevap olarak işlenir (180 sn pencere).
- [x] LAN token (`core/api_auth.py`): komut/ses/dosya/mod/sohbet geçmişi uzaktan token ister; localhost serbest.
      Telefon linki açılışta logda: `http://<ip>:8765/mobile?token=…`.
- [x] Bozuk turn-based ses modu kaldırıldı.

### Faz 3 — Olay yolu + modül sözleşmesi ✅ (`faz3-tamam`)
- [x] `core/bus.py`: tipli konular, abone hatası tek kanala raporlanır (yutulmaz).
- [x] `core/modules.py`: Manifest (okur/yazar/dinler/yayınlar/bayrak/kapatma), `JARVIS_MODULE_<AD>=0`.
- [x] `inner_monologue`, `watch_react`, `interaction_react` olaylara taşındı (davranış aynı).

### Faz 4 — `core/mind/` ✅ (`faz4-tamam`)
- [x] RepeatGuard: 5 ayrı benzerlik filtresi tek hafızaya (sohbet cevapları dahil).
- [x] VoiceGate (`mind.say`): sessiz mod → üretim → tekrar ise yasak listesiyle bir kez yeniden üretim → teslim.
- [x] ActionLedger: "yaptım" yalnız frontend `action_done` doğrulayınca.
- [x] MindSnapshot: tur başına değişmez zihin durumu.
- [ ] Frontend'in yerel affection/annoyance tahmini hâlâ var (backend'den beslenir; yalnız anlık tepki için).

### Faz 5 — `brain.py` ayrıştırma + TurnState ✅ (`faz5-tamam`)
- [x] `brain.py` 2658 → ~1490 satır: `brain_prompts`, `brain_tools`, `brain_policy`, `brain_util`,
      `brain_exec.ToolExecutorMixin`; `ask` içinden `_build_context`.
- [x] `main.py` `barge_state` sözlüğü → `core/turn/state.TurnState` (geçiş + neden geçmişi).
- [x] Hata: metin modunda araç görevleri `last_interrupt` NameError ile çöküyordu.
- [ ] `ask` hâlâ ~480 satır: araç döngüsü ayrı metoda çıkarılabilir.

### Faz 6 — Ayar katmanı + durum şeması ✅ (`faz6-tamam`)
- [x] `core/config.py`: tek ayar tablosu; ortam > preferences.json > varsayılan.
- [x] `core/state_schema.py`: 4 durum dosyasına `schema` + migration; bozuk JSON yedeklenir.

### Faz 7 — Temizlik ✅ (`faz7-tamam`)
- [x] 146 satır ölü fonksiyon silindi (eski `self_state.record_*`, router sarmalayıcıları, worker önbelleği…).
- [x] `backups/` (227 MB) proje dışına taşındı: `C:\Users\Eraychu\Jarvis_eski_yedekler`.
- [x] `behavior.js` / `avatar_motion.js` BİLEREK korundu: animasyon paketi yüklenemezse yedek motor.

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

- Faz 0–7 tamam (2026-11-17). Etiketler: `baseline-v0`, `faz0-tamam` … `faz7-tamam`.
- Testler: `python tests/run_all.py` (sistem Python 3.12); görsel test için sunucu açık olmalı.
- Sıradaki: Faz 8 — yeni özellikler (`docs/FIKIRLER.md`), her biri "Yeni özellik şablonu" ile.
