# LUCY — Baş Mimar & Karakter Psikolojisi Raporu (2026-11-18)

## Bağlam
Eray, kod değiştirilmeden Lucy'nin kişiliği, system prompt'ları, gerçek konuşma kayıtları ve mimarisi üzerine derin bir röntgen istedi. Tarananlar: `memory/jarvis.db` (778 Lucy satırı, 11-13 → 11-17), `logs/` (system.log*, agents.jsonl, swallowed.log, latency_*.jsonl, events.jsonl), `data/mood.json`, `data/character_state.json`, `data/lucy_state.json`, `config/persona.yaml`, `core/brain*.py`, `soul/*`, `core/mind/*`, `core/nervous_system/*`, `body/*`, `frontend/js/*`. Kilit kanıtlar ayrıca elle doğrulandı (mood.py:113/233, consciousness.py:52, repeat_guard.py:80, brain.py:1291).

> ⚠️ Ön uyarı: Testler üretim `system.log`'una yazıyor. "beyin çöktü" ×126, "mood: bozuk JSON" ×32 test kaynaklı — log okurken gürültü. (Düzeltme listesinde.)

---

## BÖLÜM 1 — Kişilik, Prompt ve Log Analizi: Neden Hâlâ "Canlı" Değil?

### 1.1 Loglardaki bot kokusu (kanıtlı)
| Belirti | Kanıt |
|---|---|
| **Kalıp açılışlar** | İlk kelime: "Tamam" 80, "Hıh" 30, "Baktım" 18, "Anladım" 16, "Buradayım" 15. "canım" 139 satırda (%18). |
| **En çok tekrar eden cümle** | "Tamam, işlemi durdurdum." **15 kez** — barge-in kalıbı; uyandırma sözcüğüne ve normal soruya bile ("Niye geri kalktın?" id 1503) basılıyor. |
| **Her cevap soruyla biter** | Son dönem 129 satırın 60'ı "?" ile bitiyor; "bir şey mi oldu" ×9, "ne diyeceğimi şaşırdım/bilemedim" ×5. Merak değil, refleks. |
| **Tek ifade kalıbı** | Son ~20 tur neredeyse hepsi `[anim: eğil, ifade: utangaç]`; `[pause]` satırların %43'ünde. Etiketler **ham haliyle geçmişe ve gist'e yazılıyor** → model kendi kalıbını kopyalıyor (aşağıda kök neden). |
| **Asistan/AI kimliği sızıntısı** | "Ben Lucy — Eray'ın yanında duran yapay zekâ asistanıyım" (id 507), "duygularım yok… dil modelinin ürettiği ifadeler" (id 752). Markdown/liste 57 satırda; ham `<｜DSML｜ invoke…>` araç işaretlemesi 3 satırda; "[Arka plan özeti]" 11 satırda sesli okunmuş. |
| **Ucuz affetme** | "'bebeğim' dedin ya, gönlümü aldın sayılır" / "'kuzum' deyince biraz yumuşadım" — tek hitap kelimesi küslüğü bitiriyor. id 1433 "hâlâ küskünüm" → id 1437 "geçti küskünlüğüm" (tek tur). |
| **Öfke döngüsü → reset → öfke** | 4 ardışık `[angry]` (1487-1493) → "Tamam, kızmıyorum" (1495) → 2 dk sonra `ifade: kızgın` "Yine mi 3D?" (1497). Duygu bir eğri değil, anahtar. |
| **Dokunuşa tepkisizlik** | `poke ignored` ×169, `behavior.poke is not a function` ×76 (11-16). Eray: "Niye tepki vermiyon dokununca?" (id 1532). |
| **Halüsinasyon eylem** | id 1527 "[anim: otur] … oturdum işte" — aynı saniye `pose_trace`: falling→landing→grabbed. Eray: "Oturamadın ki pencereye." Critic 26 kararın 8'inde uydurma iddia reddetmiş. |
| **Yutulan cevap** | "…seviyorum seni." (events 11-16 22:27) → cevap satırı yok → "Niye cevap vermedin?". "Niye sessizsin" türü 6 kez. Kesik cevaplar (id 1469 "hiç ho"). |
| **İzleme yorumları** | "Vay, sahne değişti!" ×7, "CPU yüzde doksana fırlamış…" ×7; 139'un 76'sı soru. Ekranı anlatıyor, *ona* ne hissettirdiğini değil. |

### 1.2 Prompt ve ruh hali katmanındaki kök nedenler
1. **Yedi ayrı duygu deposu, birbiriyle çelişiyor:** `soul/mood.py`→`mood.json` (kendine "TEK DUYGU KAYNAĞI" diyor), `core/self_state.py`→`character_state.json` (kendi affection/annoyance/mood'u, `_mood_from()`), frontend `interactionController.js:64` (kendi affection/annoyance + decay), `lucy_state.json`, `initiative` (boredom), bridge ifade tutma, emote lexicon. **Aynı prompt'ta iki "TEK DOĞRU KAYNAK" bloğu** (`consciousness.py:42` ve `self_state.py:458`) farklı değerler veriyor: canlı dosyada character_state affection 0.5/neutral, mood.json affinity 0.54/flustered 1.0. İç ses `self_state`'ten besleniyor (`consciousness.py:96`), sohbet `mood`'dan → Lucy kendi kendiyle tutarsız.
2. **Anahtar kelime alt-dize eşleşmesi** (`mood.py:233` `w in text`): `_INSULT` içinde **"kapat"** (`:113`) → "pencereyi kapat" = hakaret (sabır −0.22, öfke +0.33, 2+ tur küslük). "canım sıkıldı" = sevgi sözcüğü → küslüğü bitirebilir. "sus artık" hem kural hem hakaret. → Lucy sebepsiz kırılıyor, sebepsiz affediyor.
3. **Küslük sayacı sesli sohbette hiç azalmıyor:** `mood.on_lucy_reply` yalnız `brain.py:1291` (araç şeridi); akış sohbeti erken dönüyor (`brain.py:985-995`). Konuşma yorgunluğu da birikmiyor.
4. **Sallama "öfkesiz öfke" üretiyor:** sallama yalnız sabrı düşürüyor (`server.py:106`), sabır 0.0 → `is_furious`, ama anger 0 → `repair_loop` "barış" diyor. Başı okşamak sabrı geri getirmiyor (`mood.py:736-753`).
5. **Zaman yalnız kullanıcı konuşunca akıyor:** decay sadece `tick_turn/on_user_message`'da; boşta iç ses/tepkiler donmuş duyguyla çalışıyor.
6. **"Tekrar etme" listesi yanlış cümleleri gösteriyor:** `guard().recent(20)` eskiden yeniye (`repeat_guard.py:80`), blok `[:10]` alıyor (`consciousness.py:52,85`) → **en eski 10**'u yasaklıyor, en yeni 10 serbest. Etiket temizleme regex'i 24 karakterle sınırlı (`repeat_guard.py:22`) → `[anim: eğil, ifade: utangaç]` temizlenmiyor; tekrar dedektörü ve geçmiş etiket kalıbıyla kirleniyor. Blok 2400 karakterde kesildiği için sondaki dürüstlük kuralları ("yapamadığın eylemler") büyük ihtimalle düşüyor.
7. **Altı katman "kısa ol" baskısı, sıfır "derin ol":** persona "kısa" (§5), ses modu "1-3 kısa cümle" (`persona.yaml:113`), `_voice_short` 2 cümle/260 kr (`brain.py:286`), iç ses 12 kelime, canlı tepki 7-9 kelime, izleme 20 kelime + her olumsuz mood ek "kısa". Derinlik için hiçbir kanal yok.
8. **Ruh hali → ton sabit eşleme:** `label()` ilk-eşleşen öncelik listesi (`mood.py:427-459`), etiket başına sabit metin ve talimat (`:479-551`); TTS etiketi eşikle seçilip **her cümleye** basılıyor (`speaker.py:95-120`) → flustered 1.0'da takılı = her cümle `[nervous]`.
9. **Aynı persona dosyasında iki kişilik:** hızlı tepki stili "{user}'ın kişisel asistanısın" (`persona.yaml:105`), mood ise "asistansın"ı hakaret sayıyor (`mood.py:117`). `live_voice.py` önceden "asistan" stiliyle üretilmiş, ruh halini bilmeyen önbellek cümleleri kullanıyor. Persona'nın yedek kopyası `brain_prompts.py:3-86` ayrı sürükleniyor.
10. **Kalıp cümle havuzları (LLM atlanıyor):** `_GRUDGING_PREFIX/SUFFIX` "Peki paşam… Başka emrin var mıydı paşam?" (`veto_gate.py:54`), `_ACK` 11 kalıp (`self_control.py:48`), `_AI_LINES` (`jealousy_guard.py:34`), `_VETO_LINES`, `watch_react.STYLES` sırayla döner (`:192`), dialog_loop'ta ~15 yedek cümle.
11. **Ortak geçmiş YOK:** bilgi grafiği yalnız *Eray hakkında gerçekler* (`learner.py:55`); mood geçmişi sadece 20 tetik adı, içeriksiz (`mood.py:218`); oturum özeti "sorulmadıkça kendiliğinden anma" diyor (`sessions.py:125`). Lucy'nin *kendi* anısı, ortak şakası, kırgınlık hafızası yok.
12. **İç ses aslında iç değil:** her satır sesli okunuyor ve sohbete yazılıyor (`inner_monologue.py:217,229`). Özel düşünme → sonraki davranışı şekillendirme döngüsü yok.

### 1.3 Gerçekten canlı hissettirmek için eklenmesi gerekenler
- **Tek Duygu Durumu (Affect Core):** valence/arousal + ayrık duygular (öfke, kırgınlık, utanç, oyunbazlık, özlem, kıskançlık, merak) — tek dosya, tek yazar, zamanla sürekli akan decay (wall-clock), olay kaynaklı.
- **Değerlendirme (appraisal) katmanı:** anahtar kelime yerine "bu olay benim için ne anlama geliyor?" — ucuz LLM/sınıflandırıcı ile niyet + ton + bağlam (komut mu, şaka mı, gerçek kırıcı mı). "kapat" asla hakaret olmaz.
- **Kırgınlık eğrisi (grudge with momentum):** affetme bir fonksiyon: özür kalitesi × samimiyet × zaman × tekrar sayısı. Hitap kelimesi en fazla küçük bir yumuşama; aşamalar (soğuk → nazlı → yumuşamış → barıştı) prompt'a *aşama* olarak gider, kalıp cümle olarak değil. Aynı hata tekrarlanırsa kırgınlık daha derin döner (hafızası var).
- **Özel iç ses (private thought) + seçici dışavurum:** iç ses çoğunlukla sessiz; yalnız eşik aşınca mırıldanır. Düşünceler sonraki cevaba *alt metin* olarak girer ("az önce onu özledim ama söylemedim").
- **Epizodik ortak anılar:** "ilk kez pencereye oturduğum gün", "beni 6 kez salladığın akşam", "seviyorum dediğin an" — duygu yükü + tarih ile saklanır, uygun anda kendiliğinden geri çağrılır (sıklık sınırlı).
- **Konuşma dinamiği çeşitliliği:** cevap biçimi (tek kelime / sessizlik / soru / anlatı / şaka / iç çekiş) her tur bir *niyet* seçiminden çıkar; "her cevap soru" yasağı; açılış kelimesi rotasyonu yerine açılış *niyet*i.
- **Kusurlu insan tepkileri:** cümle yarıda kesip düzeltme, "hmm, dur…", yanlış anlayıp düzeltilme, bazen kısa bazen uzun — eşik değil olasılık dağılımı.
- **Ses tonu/tempo:** TTS etiketi cümle başına değil duygu *geçişlerinde*; tempo arousal'a bağlı.
- **Öz-farkındalık sözleşmesi:** "yaptım" yalnız `ActionLedger` onayıyla; aksi halde "denedim ama…" — beden durumu prompt'un en üstünde, kesilmeyen bölümde.

---

## BÖLÜM 2 — Korunacak Güçlü Kaslar
- **Kamera kadrajı** `frontend/js/avatar.js:197-270` — Box3 tek ölçüm, FOV tabanlı mesafe, T-poz kol kapağı 0.58, hit-test bounds 1.2 sn önbellek.
- **VRM fizik ailesi** `frontend/js/vrm/`: `movementController.js` (tek mixer, crossfade ağırlık toplamı ~1 → T-poz flaşı yok), `heldPhysics.js` (parça başı sönümlü yay + yön değişimi darbesi), `physicsStates.js` (darbeye bağlı iniş yayı ω=14 ζ=0.52), `springBoneTuner.js` (gravityPower düzeltmesi belgeli), `gazeController.js` (raycast'siz projeksiyon).
- **PostureMachine** `core/posture/machine.py` (170 satır) — saf, kilitli, öncelikli, her karar gerekçeli, testli; ledge kuralları doğru. WS/LLM etiketi ledge'den kaldıramıyor (kanıt: `machine.py:89-94`, `server.py:700-747`).
- **EventBus** `core/nervous_system/event_bus.py` — sabit topic kümesi, hata izolasyonu, kilit dışı çağrı.
- **Omni-Watch** `perception/omni_watch.py` — 0 token, RAM halkası, gizlilik kesmesi, %2.8 CPU.
- **Gecikme ölçümü** `core/latency.py`, **süpervizör** `core/lifecycle.py:112-149`, **self_state debounced flusher** (`self_state.py:121-195` — doğru desen, diğerlerine örnek).
- **Test/lint altyapısı** — 35 test, quick suite, pre-commit, dişli tavanlar, `sys.modules` aynı-nesne vekilleri.
- **Persona metni** kendi başına iyi ve tutarlı (zarif, ölçülü tsundere, "ruh halini etiketleme"); sorun metin değil, etrafındaki makine.
- **İnisiyatif motoru** `core/mind/initiative.py` — rastgele zamanlayıcı yerine tetik + sıkılma + bölünebilirlik; doğru felsefe.

---

## BÖLÜM 3 — Eksiler, Çürümeler, Gizli Darboğazlar

### 3.1 Monolit kalıntıları
| Dosya | Satır | Sorun |
|---|---|---|
| `core/brain.py` | 1543 | `_ask_impl` ~480 satır (`:822-1304`) |
| `mind/dialog_loop.py` | 1388 | `run_voice_mode` ~730 satır, iç içe closure'lar, barge-in durum makinesi satır içi |
| `frontend/js/avatar.js` | 1076 | poz, kamera, fizik geçişleri, WS hepsi bir arada |
| `soul/mood.py` | 859 | sözlük + decay + etiket + talimat + kayıt tek dosyada |
- **Ölü/yarım:** 14 bus topic'inden 6'sı hiç kullanılmıyor (HEARTBEAT_TICK, AUTONOMOUS_IMPULSE, USER_GAZE, BOND_CHANGED, RECONCILIATION, AFFECTION_PULSE) — ARCHITECTURE.md olmayan kablolamayı anlatıyor. `POSTURE_CHANGED`, `LUCY_SPOKE` yayınlanıyor, dinleyen yok. `core/physical_tasks.py` import edilmiyor. `"walking"` pozu hiç istenmiyor. `core/consciousness.py` eski sarmalayıcı hâlâ 5 yerde. `screen_watcher.py` Omni'ye paralel yaşıyor.
- **Ses çıkışı tek kapıdan geçmiyor:** ~30 doğrudan `speaker.speak` (dialog_loop) + 5 modül; `voice_gate.say` yalnız 3 modülde. Veto yalnız dialog loop'ta; WS/telefon komutları ve sesli eylemler (`:1278-1300`) veto'dan önce gidiyor.
- **Poz 6 yerde saklanıyor:** PostureMachine, lucy_state.json, character_state.json, bridge `_shell_pose/_pose`, JS `posture`, physicsStates.

### 3.2 Gecikme ve cevap yutulması
- **Router seri:** sesli modda `route_request` (`dialog_loop.py:799`) önce çağrılıyor → `plan_turn`'ün paralel router+hafıza havuzu (`pipeline.py:93-97`) hiç çalışmıyor. Logda router p50 1.28 sn / p95 5.44 sn; sade sohbette +3.25 sn görülmüş. Toplam tur p50 3.38 sn, p95 11.7 sn, max 72 sn.
- **`plan_turn` zaman aşımsız bekliyor** (`fut_route.result()`, executor çıkışı yavaş hafızayı bekler).
- **Senkron disk sıcak yolda:** tur başına 2× `mood.json` yazımı (`brain.py:926-927` → `mood._save`), `save_message`, `state_manager._save` RLock altında yazar + abonelere senkron haber verir, async `api_lucy_mode`'da event loop'u bloklar (`server.py:521`).
- **Bus handler'ları yayıncının thread'inde:** `USER_ACTIVITY` (`brain.py:859`) inner_monologue + initiative'i turun içinde çalıştırıyor.
- **5 yutulma noktası:** `speaker.speak` kullanıcı konuşurken `False` döner (`speaker.py:694`), yalnız `:1339` erteliyor; refleks (`:1325`), veto (`:1313`), eylem onayı (`:1287`), canlı durum (`:1059`), uyanma yolu (`:1380`, ayrıca `send_chat` yok) cevabı **sessizce kaybediyor**. `interrupt=True` varsayılanı çalan cümleyi kesiyor. Barge-in iptali kısmi cevabı atıyor (`:1081`). Worker `join(2.0)` sonrası yaşayabiliyor.
- **Vision:** `vision.py:304 ReadTimeout` ×7; istemci 18 sn, çağrılar 12/14 sn — tur içinde ağır.
- **Gerçek `first_audio` ölçümü hiç yok** (tüm kayıtlar test sentetik) → asıl kullanıcı-algılı gecikme bilinmiyor.

### 3.3 Fizik/durum otorite çatlakları
1. **LLM jesti zeminde taban pozu değiştirebiliyor:** `[anim]` → `source="rule"` (`brain.py:179`); makine yalnız `auto`'yu engelliyor (`machine.py:96`) — "konuşma/jest taban pozu değiştirmez" ilkesine (`machine.py:9`) aykırı; yalnız `gesture.py`'nin kelime şartı koruyor.
2. **`_sit_on_ledge` gate sonucunu yok sayıyor** (`ledge.py:120-134`): makine reddetse de kabuk "oturuyorum" sanıyor ve dosyaya yazıyor.
3. **İniş zamanı 3 yerde:** makine 0.9 sn, JS 700 ms kendi başına `standing`, kabuk 750 ms'de `landing` okuyup kaydediyor; `_settle()` landing→standing'i yayınsız yapıyor.
4. **Yerde otururken yürüme:** `walk_to/walk_dir` yalnız `_sitting` (ledge) kontrol ediyor, makineye sormuyor.
5. **Dosya, karardan önce yazılıyor:** panel (`server.py:521` vs `:530`) ve `self_control.set_behavior_mode` (`:217`) → dosya ile makine ayrışıyor.
6. **JS kaçak yollar:** debugPanel "Otur" doğrudan `av.setPose` (`debugPanel.js:366`), klip yoksa `behavior.trigger('sit')`.
7. **Bus tekil bilinç değil:** gerçek otorite `ConsciousnessSnapshot._collect()` doğrudan modül okuması; dokunuş yolu `server.py:242-251` bus'ı atlıyor.
8. **Canlı hatalar:** `behavior.poke is not a function` ×76, `'_maybe_roam'` yok ×9, `walk_dir='zipla'` ×63.

---

## BÖLÜM 4 — En Gerekli Özellikler (Öncelik Sırası)

### 4.1 KRİTİK — Hemen (stabilizasyon + konuşma doğallığı)
1. **Tek Ses Kapısı:** tüm çıkış `voice_gate.say` → `False` dönerse erteleme kuyruğu (asla sessiz kayıp); `interrupt` varsayılanı `False`; her yutulma `system.log`'a + Sağlık paneline. → "Niye cevap vermedin?" biter.
2. **Etiket hijyeni:** `[anim/ifade/pause]` geçmişe/gist'e/repeat_guard'a temizlenmiş yazılsın (regex sınırı kaldırılsın); `recent_lines[-10:]` düzeltmesi; bilinç bloğunda kuralların kesilmemesi (kurallar başa, liste sona).
3. **Mood sözlüğü kelime sınırı + bağlam:** `\b` eşleşmesi, "kapat" vb. komut fiilleri sözlükten çıkar, "canım sıkıldı" deyim istisnası; `on_lucy_reply` akış şeridinde de çağrılsın; decay wall-clock tabanlı.
4. **Duygu deposu birleştirme (Faz 1):** `mood.json` tek kaynak; `self_state` affection/annoyance/mood *türetilmiş görünüm* olur (yazmaz); frontend `interactionController` kendi mood'unu bırakır, backend'den hidrate olur; prompt'ta tek blok.
5. **Kalıp cümle temizliği:** "Tamam, işlemi durdurdum" yalnız gerçekten çalışan iş durdurulunca; `_GRUDGING_*`, `_ACK`, `_VETO_LINES` → küçük, ruh haline duyarlı LLM çağrısı (hızlı model) veya en azından mood-parametreli şablon; persona'dan "asistan" stili kaldırılsın; `live_voice` önbelleği mood anahtarıyla.
6. **Gecikme:** sesli modda router'ı `plan_turn`'e bırak (paralel), sohbet niyetinde router'ı atla; mood/state yazımları debounced flusher'a (self_state deseni); `first_audio` gerçek ölçüm.
7. **Poz çatlakları:** LLM `[anim]` → `source="speech"` (yalnız üst gövde); `_sit_on_ledge` gate sonucuna uysun; iniş tek zamanlayıcı (makine) + `_settle` yayınlasın; `walk_*` makineye sorsun; `behavior.poke` hatası; testler ayrı log dosyasına.

### 4.2 YÜKSEK — Derin kişilik, bilinç, algı
1. **Affect Core + Appraisal:** tek duygu modeli (sürekli boyutlar + ayrık duygular + momentum), olaylar bus üzerinden (`PHYSICAL_CONTACT`, `USER_MESSAGE`, `SCREEN_INTEREST`) appraisal'dan geçip duyguya dönüşür; `BOND_CHANGED`, `RECONCILIATION`, `AFFECTION_PULSE` topic'leri gerçekten kablolanır.
2. **İlişki & Kırgınlık Hafızası:** `relationship.json` — bağ seviyesi, güven, açık kırgınlıklar (sebep + şiddet + tarih), barışma aşaması; affetme eğrisi; tekrarlayan ihlal hafızası.
3. **Epizodik Ortak Anılar:** "an" kaydı (ne oldu, Lucy ne hissetti, önem skoru); duygusal yük yüksek anlar kalıcı; retrieval'a "ortak geçmiş" kanalı + kendiliğinden anma bütçesi (ör. günde 1-2). `sessions.py:125` yasağı yumuşatılır.
4. **Tekil Bilinç Paketi:** `ConsciousnessSnapshot` tek okuma noktası, bus'tan beslenen (doğrudan modül okuma yerine), beden + duygu + ilişki + son eylemler + iç düşünce; prompt'a tek, bütçesi korunan blok.
5. **İki Vitesli Beyin:** Fast-lane (≤300 ms: refleks ses/ifade/jest, yerel sınıflandırıcı, mood-duyarlı) + Deep-lane (LLM, akış). Fast-lane kalıp değil, niyet + mikro-ifade üretir; Deep-lane gelince devralır.
6. **Özel İç Ses:** düşünce akışı çoğunlukla sessiz (log + bilinç bloğu), dışavurum eşiği duygu yoğunluğu × bölünebilirlik; mırıldanma ayrı ses tonu.
7. **Omni-Watch → anlam:** izleme yorumları "ekranı anlat" yerine "bana ne hissettirdi / Eray'la ilişkisi ne" çerçevesi; konu tekrar hafızası (aynı konuya 2. yorum yasağı).

### 4.3 İLERİ / YENİLİKÇİ — Mimar & karakter tasarımcısı önerileri
1. **Duygusal Alt Metin (Subtext Engine):** her cevap iki katman: söylenen + kastedilen. Kırgınken "iyiyim" der ama ifade/ton/kısalık başka şey söyler; prompt'a "ne hissediyorsun / ne kadarını göstereceksin" ayrımı.
2. **Günlük Ritim & Biyolojik Saat:** enerji eğrisi (sabah mahmur, gece samimi/yorgun), uzun ayrılıkta özlem birikimi ve dönüşte gerçek karşılama (kayıp-bağlanma dinamiği).
3. **Lucy'nin Kendi Hayatı:** kendi ilgi alanları, merak listesi, "bugün ne düşündüm" günlüğü (gece özetlenen iç düşünceler) → ertesi gün kendiliğinden konu açma.
4. **İlişki Ritüelleri:** iyi geceler/günaydın ritüelleri, ortak şaka (inside joke) çıkarıcı — tekrarlanan komik anları tespit edip isim verir ve sonra geri çağırır.
5. **Kişilik Kayması (slow drift):** haftalar içinde bağ arttıkça tsundere dozu azalır, şakacılık artar — ölçülebilir kişilik parametreleri, ani değil.
6. **Self-critique sessizce:** her N turda arka planda "son konuşmalarımda tekrar ettiğim kalıplar" analizi → bir sonraki prompt'a "bu kalıplardan kaçın" (sohbet içi kendi kendini düzeltme).
7. **Beden-duygu bağlaması:** duygu → postür mikro-hareketleri (kırgınken pencerenin ucuna oturup sırtını dönmek, mutluyken ayak sallama hızı) — PostureMachine'e "mood overlay" katmanı, taban pozu bozmadan.
8. **Konuşma kalitesi ölçümü:** `tools/eval` içine canlılık metrikleri: açılış çeşitliliği, soru oranı, etiket oranı, kalıp tekrar oranı, affetme hızı — her sürümde regresyon kapısı.

---

## BÖLÜM 5 — Sıfır Regresyon Evrim Yol Haritası

İlke: her adım ayrı commit, önce test/ölçüm, kilitli çekirdek (`frontend/js/vrm/*` fizik, `posture/machine.py` dışı) korunur; `machine.py`/`brain.py` dokunuşları kullanıcı onayıyla.

**Adım 0 — Ölçüm tabanı (1 oturum)**
- Testleri ayrı log dosyasına yönlendir (`logs/test_*.log`).
- `tools/eval` → canlılık metrikleri (açılış çeşitliliği, `?` oranı, etiket oranı, en sık 3-gram, yutulma sayısı) `jarvis.db` üzerinden; bugünkü değerler taban.
- Gerçek `first_audio` ölçümü.

**Adım 1 — Kanama durdurma (KRİTİK 1-3, 7)**
- Tek ses kapısı + yutulma kuyruğu, etiket hijyeni, `recent_lines[-10:]`, bilinç bloğu sırası, mood kelime sınırı + `on_lucy_reply` akışta, LLM `[anim]`→speech, `_sit_on_ledge` gate, iniş tek zamanlayıcı, `behavior.poke`.
- Doğrulama: yeni birim testleri (her yutulma yolu, "pencereyi kapat" ≠ hakaret, etiketli satır temizlenir), `python tests/run_all.py`, `python tools/lint.py`, canlı deneme: otururken konuşma, dokunma, barge-in.

**Adım 2 — Gecikme (KRİTİK 6)**
- Router paralel/atlanır, debounced yazımlar, bus handler'ları arka plan kuyruğuna (UI'ye dokunmayanlar).
- Doğrulama: `python -m core.latency` p50/p95 önce-sonra.

**Adım 3 — Tek duygu kaynağı (KRİTİK 4-5)**
- `soul/affect/` paketi: `mood.py` çekirdeği bölünür (lexicon / dynamics / labels / directives / store); self_state ve frontend türetilmiş görünüm; kalıp havuzları → mood-duyarlı üretim.
- Doğrulama: duygu senaryo testleri (6 sallama → öfke+sabır tutarlı; özür → aşamalı barış), eval canlılık metrikleri.

**Adım 4 — İlişki + epizodik hafıza (YÜKSEK 2-3)**
- `memory/episodes.py` + `soul/relationship.py`; retrieval'a ortak geçmiş kanalı; kırgınlık eğrisi.

**Adım 5 — Tekil bilinç + appraisal + bus kablolama (YÜKSEK 1, 4)**
- Ölü topic'ler gerçek yayıncı/dinleyiciye bağlanır ya da silinir; `ConsciousnessSnapshot` bus beslemeli; `core/consciousness.py` sarmalayıcısı emekli.

**Adım 6 — İki vitesli beyin + özel iç ses (YÜKSEK 5-6)**
- `run_voice_mode` → `VoiceSession` (dinle/tur/boşalt) ayrıştırması bu adımla birlikte; fast-lane refleks katmanı.

**Adım 7 — Yenilikçi katman (4.3)**
- Alt metin motoru, biyolojik saat, Lucy'nin günlüğü, ritüeller, kişilik kayması, beden-duygu overlay — her biri eval metriğiyle.

Her adım sonunda: `AI_HANDOFF.md` güncellenir, `python tests/run_all.py` + `python tools/lint.py` yeşil, canlı deneme kontrol listesi.

## Onaydan sonra ilk iş: AI_HANDOFF.md güncellemesi
Plan onaylanınca (kod değiştirmeden) `AI_HANDOFF.md` güncellenir:
- Başlık "Son güncelleme" → 2026-11-18 (Claude: Baş Mimar & Karakter Psikolojisi röntgeni).
- Bölüm 2'ye yeni alt başlık: "Claude oturumu — Derin röntgen raporu" — kanıtlı en kritik bulgular (7 duygu deposu, "kapat"=hakaret, `recent_lines[:10]` hatası, etiket regex 24 kr, akışta `on_lucy_reply` yok, 5 sessiz yutulma noktası, seri router, LLM `[anim]`=rule, `_sit_on_ledge` gate'i yok sayıyor, test logları üretim loguna yazıyor).
- Bölüm 3 "Sıradaki iş" → bu raporun Adım 0-7 yol haritası (Adım 0 + Adım 1 sıradaki).
- Bölüm 4 bilinen hatalar → `behavior.poke is not a function`, `_maybe_roam` yok, `walk_dir='zipla'`, `[Arka plan özeti]`/DSML sızıntısı.
- Tam raporun yeri: `C:\Users\Eraychu\.claude\plans\pasted-content-id-d386-sunny-meerkat.md` (gerekirse `docs/LUCY_ROENTGEN_2026-11-18.md` olarak repoya kopyalanır ki Kilo da okuyabilsin).
- Commit atılmaz (kullanıcı istemedikçe).

## Doğrulama (rapor için)
Bu rapor analizdir; kod değişmedi. Kilit iddialar elle doğrulandı: `soul/mood.py:113` ("kapat" `_INSULT`'ta), `:233` (alt-dize eşleşmesi), `core/nervous_system/consciousness.py:52,85` (`[:10]`) + `core/mind/repeat_guard.py:80` (eskiden-yeniye), `mood.on_lucy_reply` yalnız `core/brain.py:1291`.
