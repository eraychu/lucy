# Lucy — Geliştirme Yol Haritası (tek etkin plan)

> Son güncelleme: 2026-11-18
> Bu belge **tek etkin plandır** (ADR-016). `docs/YOL_HARITASI.md` (Faz 0–8) tarihî kayıttır.
> Durum etiketleri `docs/ARCHITECTURE.md`'de tanımlıdır; kararlar `docs/ARCHITECTURE_DECISIONS.md`'dedir.
> "Faz" numaralarıyla karışmasın diye **Aşama** kullanılır. Aşama 0–9 numaraları sabittir. Ek işler ayrı
> izlerdedir: **K** karakter, **B** koruma, **D** düzen/katman, **Y** yetenek kazanma.

## Tamamlananlar (özet)

| Dönem | İçerik | Kayıt |
|---|---|---|
| Faz 0–7 (2026-11-17) | test koşucusu, PostureMachine, TurnPipeline, tipli bus + modül sözleşmesi, `core/mind`, `brain.py` ayrıştırma, ayar/şema, temizlik | `docs/YOL_HARITASI.md`, git etiketleri `faz0-tamam` … `faz7-tamam` |
| Faz 8 Dalga 1–5 | güvenlik kapıları + süpervizör, gecikme ölçümü, bellek geri çağırma + eval, mühendislik hijyeni (lint dişlisi, pre-commit, kilit) | `AI_HANDOFF.md` |
| Omni-Watch | algı organı | `AI_HANDOFF.md` |
| Faz 1 Phase A–D | sinir sistemi, `main.py` ve `run_jarvis3d.py` ayrıştırma, `soul/` + `body/` göçü | `AI_HANDOFF.md` |
| Röntgen Adım 0–3a | ölçüm tabanı, kanama durdurma, gecikme, tek duygu kaynağı (prompt) | `docs/LUCY_ROENTGEN_2026-11-18.md` |
| Karakter Planı Adım 1 | karakter çekirdeği, kademeli barışma, takılma izni | `docs/LUCY_KARAKTER_PLANI.md` |
| Canlı test düzeltmeleri A–C, E | dokunma tepkileri, kibar komutlar, geniş kenar oturma, havada tutma | `AI_HANDOFF.md` |

Röntgen yol haritasının kalan adımları bu plana dağıtıldı: 3b → Aşama 2; 4 → Aşama 6 + K4; 5 → Aşama 2;
6 → K izi (iki vitesli beyin, özel iç ses, `VoiceSession`); 7 → K izi + Aşama 5/7.

## Geçit: G-SEC (değişmez, ADR-013)

Güvenlik borcu (Aşama 1) kapanmadan Lucy'nin otonom etkinlikleri ve kendini geliştirme mekanizmaları **canlı
olarak etkinleştirilemez**. Kapanış ölçütü: onay ayrıştırıcı, onaysız kod çalıştırmanın kapatılması, pano gizli
bilgi süzgeci, yapısal sonuç doğrulama — dördü de giderilmiş ve testli. **G-SEC kapanmadan Aşama 7, Aşama 9,
Y3 canlı kurulum ve Y4 canlı etkinleştirme yapılamaz.** Salt okunur analiz, tasarım ve kapalı bayrak/test/sandbox
içindeki hazırlıklar sürebilir. Açık çelişki: canlı `tool_synthesizer` yolu (ADR-013, Açık karar 13).

## Bağımlılık grafiği

```
Aşama 0 (belgeler) ─┬─► Aşama 2 (Activity + tek gerçeklik) ─┬─► 5b Body Director ─┐
                    │                                        │                     │
                    ├─► D1 yol otoritesi ─┬─► B3 veri yedeği ─┼─► D2 veri göçü      │
                    │                    └─► D3 ext/staging ─┤                     │
                    ├─► B1 gizli bilgi ──► B2 GitHub          │                     │
                    │                                        │                     │
                    ├─► Aşama 3 Tool Runtime ─► Aşama 4 Task Runner ─┬─► Aşama 6 Bellek ─┐
                    │        │                                       │                   │
                    │        └─► Y1 harita ──► Y2 sandbox (4, D3, B3) ┘                   │
                    │                                                                    ▼
                    └─► Aşama 1 güvenlik borcu (ERTELENDİ) ══ G-SEC ══► Aşama 7 Agenda ◄─ 2,3,4,5b,6
                                                                 ╠═══► Y3 canlı, Y4 canlı
                                                                 ╚═══► Aşama 9 (4, 8, Y2)
Aşama 8 öğrenme ◄─ 3, 4, 6          5a katalog, 5d click-through/DPI: bağımsız
K izi: Karakter Planı Adım 2–6; K4/K5 Aşama 6 cephesini kullanır
```

## Aşamalar

Her satır: **neden** gerekli · **neyi mümkün kılar** · **bağımlılık** · **çıkış ölçütü (doğrulama)** · **efor**
(S/M/L) · **kilitli dosya**.

### Aşama 0 — Doğruluk kaynağı ✅ (2026-11-18)
- Neden: dört plan aynı anda yaşıyordu; belgeler bayattı.
- Mümkün kılar: her oturumun aynı vizyon ve durumdan başlaması.
- Çıkış: vizyon, mimari, ADR, roadmap yazıldı; yol denetimi geçti; kod değişmedi. Efor M. Kilitli: yok.

### Aşama 1 — Güvenlik borcu — ⏸ ERTELENDİ (Eray, 2026-11-18); (a)(b)(c)(d) kodda ✅ (2026-11-18, ADR-013 "Ölçüt durumu"), canlı "yapma" denemesi bekliyor → sonra G-SEC kapanır
- İçerik: (a) onay ayrıştırıcı (ret kelimeleri, araç adı + etki, zaman aşımı = ret) — `mind/dialog_loop.py:244`,
  `:990`, `core/brain_exec.py`; (b) `worker_agent → tool_synthesizer` yolunu bayrakla kapat, `run_multistep_plan`
  görünmez konsol onayını kaldır; (c) pano gizli bilgi süzgeci (`core/clipboard_watcher.py`); (d) yapısal sonuç
  (`ToolResult`) en azından onay/otonomiye giren araçlarda (Aşama 3'ün bir parçası).
- Neden: vizyon §17; bugün açık risk.
- Mümkün kılar: G-SEC'in kapanması → Aşama 7, 9, Y3/Y4 canlı.
- Askıdayken: risk açık kalır; `AI_HANDOFF.md` Bölüm 4'te görünür.
- Çıkış: dört ölçüt için birim testleri; canlıda "yapma" denemesi. Efor S–M. Kilitli: `mind/dialog_loop.py`
  (barge-in yakını), `core/brain*` → Eray onayı.

### Aşama 2 — Tek gerçeklik ▶ ETKİN İŞ

Dilimler (Eray, 2026-11-18):
- **2a — Etkinlik otoritesi ✅ (2026-11-18, birim testli; canlı kontrol bekliyor).** `core/activity/` (tür kaydı,
  saf makine, kapı), `activity.changed` sözleşme v1, kanıt besleyicileri: video (`tools/video.py`), görev
  (`core/tasks.py`), sohbet (`user.activity` + `lucy.spoke`), bilinç bloğu satırı, debugPanel "Etkinlik".
  Test: `tests/activity_test.py` 50/50; tam koşu yeşil; lint geçti. Canlı bakılacak: video aç → "izliyor";
  Lucy'ye konuş → video "duraklatıldı", sohbet odak; 150 sn sessizlik → video devam; video kapat → 20 sn içinde
  kayıt düşer; "ne yapıyorsun?" cevabı kayıtla aynı.
- **2b — Durum kopyalarının birleştirilmesi** (kısmen): ✅ duygu (2026-11-18, ADR-031: `character_state` duygu alanları
  salt okunur ayna, nedenli duygu `soul/affect`), ✅ varlık otoritesi `core/presence` (ADR-032), ✅ dokunma kanıt kapısı
  (ADR-033). Kalan: poz, konuşma geçmişi, sessizlik bayrakları, frontend yerel görsel duygu tahmini (Röntgen 3b).
  Canlı test 2 düzeltmeleri commit'leri: `ecef462` (A), `352bd84` (B), `942ae62` (C), `b30260f` (D), `930e97a` (E),
  `4714b29` (F) — **canlı doğrulama bekliyor**.
- **2c — Ölü/dinleyicisiz olay konuları:** kablolama ya da silme.

Aşamanın tamamı:
- İçerik: ★ Activity otoritesi (`core/activity/`, ADR-017) + `ACTIVITY_CHANGED` + snapshot/prompt + kalıcılık; ilk
  besleyiciler: sohbet, video izleme (`tools/video.py`), arka plan görevi, dinlenme. Durum tekilleştirme: poz (3 →
  1), konuşma geçmişi (5 kopya → kaynak + görünümler), sessizlik bayrakları (`lucy_state` modları + inisiyatif
  kısıtı → tek otorite), Röntgen 3b (frontend `interactionController` duyguyu backend'den alır). Ölü/dinleyicisiz
  topic'ler kablolanır ya da silinir.
- Neden: özerklik, avatar senkronu ve görev sistemi "ne yapıyorum" bilgisine dayanır.
- Mümkün kılar: 5b, 7; dürüst "ne yapıyorsun?" cevabı.
- Çıkış: birim testleri; debugPanel "Etkinlik" satırı; canlıda "ne yapıyorsun?" cevabı kayıtla aynı. Efor M–L.
  Kilitli: `core/posture/*` okunur (değişmez); `frontend/js/vrm/interactionController.js` → onay.

### Aşama 3 — Tool Runtime
- İçerik: ★ tek `ToolSpec` kaydı (kazanmaya hazır alanlar: köken, sürüm, yaşam döngüsü, `provides`, sahip katman),
  risk katmanları R0–R4, yapısal `ToolResult`, doğrulayıcılar (pencere kapat/aç, sekme, dosya yaz, medya oynat),
  otonom izin profili + günlük maliyet tavanı (ADR-015), görev başına kirlenme izleme (ADR-027). Gerçek Opera
  erişim denemesi: CDP → Lucy Opera eklentisi → UIA (ADR-014). İlk uçtan uca vaka: Opera sekme kapatma.
- Neden: doğrulanmamış eylem = uydurma etkinlik; öğrenme sonuç verisi ister.
- Mümkün kılar: 4, 6, 7, 8, Y; G-SEC ölçüt (d).
- Çıkış: doğrulayıcı testleri; `python -m tools.eval` görev paketi; Opera denemesinin sonucu ADR-014'e. Efor L.
  Kilitli: `core/brain*` → onay.

### Aşama 4 — Task Runner + dayanıklılık
- İçerik: ★ kalıcı görevler + adımlar (ADR-019), checkpoint, öncelik, iptal (alt süreç öldürme), adım/onay zaman
  aşımı, devam; `BackgroundTaskManager`/`worker_agent`/`task_planner` birleşir; zamanlayıcı kuyruğa yazar.
  Çizici çökme işleyicisi, uvicorn gözetimi; Body protokolü; ardından Core/Shell ayrımı (ADR-020; zamanlama açık).
- Neden: vizyon §16.
- Mümkün kılar: 6 (deneyim verisi), 7, 8, Y2.
- Çıkış: görev ortasında süreç öldürülür → açılışta devam; çizici süreci öldürülür → avatar geri gelir, bellek ve
  görevler etkilenmez. Efor L. Kilitli: `run_jarvis3d.py` → onay.

### Aşama 5 — Beden
- 5a ★ animasyon kataloğu (ADR-021): adım 1 ✅ (2026-11-18: `catalog.json` + `core/anim_catalog.py`, salt okunur);
  adım 2: JS tabloları kataloğa geçer (önce davranış aynı; kilitli dosyalar → onay); geçiş klipleri oynar. Efor M.
- 5b ★ Body Director: etkinlik → çapa / yön / bakış; görev çubuğu algısı (`SHAppBarMessage`); pencereye/ekran
  içeriğine dönme; bakış hedefi = ekran dikdörtgeni. Bağımlılık: Aşama 2. Efor L.
- 5c Yeni klipler: kenarda bacak sallayarak oturma, yaslanma, tek bacak yukarı, arkası dönük izleme, görev
  çubuğunda oturma. Kaynak açık karar 3. Efor M–L.
- 5d Click-through (kemik vekili/alfa isabet bölgesi), karışık DPI düzeltmesi. Bağımsız. Efor M.
- 5e **Tepki projesi — duygu → bedensel karşılık** (Eray, 2026-11-18): art arda gerçekten sallanınca sinirleniyor ama
  bedenle karşılık vermiyor (eli itme, uzaklaşma, sırt dönme, kol kavuşturma, surat asıp oturma). Girdi:
  `AFFECT_CHANGED` + `soul/affect` `expression()` (ADR-031); karar Body Director'da (5b), klipler katalogda (ADR-021).
  Bağımlılık: 5a, 5b, 5c. Kod yok; kayıt.
- Neden: vizyon §2, §3, §12–14.
- Çıkış: `tests/pet_visual_test.py` yeni senaryolar; probe'lar; canlıda "izle" → izleme pozu, Lucy ekrana döner.
- Kilitli: `core/posture/machine.py`, `frontend/js/avatar.js`, `frontend/js/vrm/*` → onay.

### Aşama 6 — Bellek
- İçerik: önce **ölçüm** ✅ (2026-11-18, `tools/memory_measure.py`; sonuç ADR-022; geri çağırma gecikmesi ölçüm
  noktası eksik) → **depolama
  ADR'si** (ADR-022 açık kararı). Sonra ★ bellek cephesi ve kanallar: episodes, relationship, lucy_self, projects,
  beceri durumu (aday/doğrulanmış/emekli). Çalışan depolar ancak ADR ile birleşir/bölünür. Şema göç çerçevesi
  (ADR-029).
- Neden: vizyon §9; K4/K5; öğrenme.
- Bağımlılık: 3, 4, D1; göç varsa B3 + ADR-029.
- Çıkış: ADR kabul; genişletilmiş `tools/eval` bellek paketleri; göç varsa geri yükleme provası. Efor L.

### Aşama 7 — Otonom etkinlik (Agenda) — 🔒 G-SEC
- İçerik: ★ Agenda: aday üreticiler (ilgi, proje, paylaşılacak keşif, dinlenme), süzgeçler (izin profili, modlar,
  sessiz saat, ses çakışması, maliyet, bölünebilirlik), puanlama, etkinlik yaşam döngüsü, keşif paylaşımı.
  İlk iki gerçek etkinlik: Opera'da video izleme (doğrulanmış oynatma + izleme pozu + epizot), bir ilgi konusunu
  araştırıp keşfi paylaşma.
- Bağımlılık: **G-SEC**, 2, 3, 4, 5b, 6.
- Çıkış: eval senaryoları (oyundayken seçmez, boştayken seçer); her etkinliğin doğrulanmış çıktısı var; sahte
  meşguliyet yok. Efor L.

### Aşama 8 — Deneyimden öğrenme
- İçerik: ★ boşta yansıma (ucuz model), aday beceri, kontrollü doğrulama, terfi/düşürme (L1; kod üretmez), araç
  kategorisi başına arıza teşhis rutini.
- Bağımlılık: 3, 4, 6.
- Çıkış: aday → doğrulanmış beceri döngüsü testli; başarısız deneme beceri sayılmaz. Efor M–L.

### Aşama 9 — Kontrollü kendini geliştirme — 🔒 G-SEC
- İçerik: ★ L0–L4 (ADR-023); L4 = worktree + test + lint + eval + Eray onayı + etiket/geri alma.
- Bağımlılık: **G-SEC**, 4, 8, Y2.
- Çıkış: L4 boru hattı testli; geri alma prova edildi. Efor L.

## İzler

### K — Karakter (ayrıntı: `docs/LUCY_KARAKTER_PLANI.md`)
| Adım | İş | Not |
|---|---|---|
| K2 | Gerçek gülme algısı (YAMNet ONNX) | 🟡 gölge mod hazır (2026-11-18): model indirildi (Eray onayı), `perception/laughter.py` + `tools/laugh_probe.py`, bayrak kapalı; **kalibrasyon bekliyor** (Eray'ın gerçek kayıtları, yanlış pozitif < %5) |
| K3 | Şaka defteri | K2 |
| K4 | Ortak anılar + ilişki + özlem | Aşama 6 cephesini kullanır. İlk dilim ✅ (2026-11-18): kırgınlık defteri + dönüşte özlem `soul/affect` (ADR-031), `mood.json` içinde; cephe kurulunca taşınır |
| K5 | Özel iç ses + benlik dosyası | Aşama 6 cephesini kullanır (`lucy_self`) |
| K6 | Gerçek hız (VAD, erken akış) + `run_voice_mode` → `VoiceSession` | Röntgen Adım 6 |

### B — Koruma (ADR-026)
| Adım | İş | Bağımlılık | Çıkış |
|---|---|---|---|
| B1 ✅ | Gizli bilgi hijyeni: tüm geçmişte tarama, `.gitignore` denetimi, pre-commit gizli bilgi kapısı (`tools/secret_scan.py`) | — | tarayıcı testli; geçmiş TEMİZ (2026-11-18) |
| B2 | Özel GitHub deposu (Eray açar) + extensions için ayrı uzak depo | B1 | push Eray onayıyla; README'de "veri yedeği değildir" |
| B3 | Bağımsız şifreli veri yedeği + `model/` varlıkları + zamanlanmış geri yükleme provası | D1 | prova otomatik geçer; makine dışı kopya var |

### D — Düzen / katman (ADR-025, 029)
| Adım | İş | Bağımlılık | Çıkış |
|---|---|---|---|
| D1 | ★ `core/paths.py` yol otoritesi (davranış aynı) | — | tüm testler yeşil; dağınık `BASE_DIR / "data"` kalmadı (grep) |
| D2 | Veri kökü göçü (kod paketlerinden veri çıkar), şema göç çerçevesi, ayar/veri sınıflandırması | D1, B3 | göç öncesi/sonrası prova; geri alma denenmiş |
| D3 | `extensions/` + `staging/` kökleri, manifest şeması; `tools/generated/` → STAGING adayı; geliştirici araçları `devtools/` | D1 | yükleyici yalnız manifestli + etkin eklentileri görür (testli) |

### Y — Yetenek kazanma (ADR-024)
| Adım | İş | Bağımlılık | Çıkış |
|---|---|---|---|
| Y1 | Taksonomi + `provides`, salt okunur yerel yetenek haritası, çakışma denetimi | 3, D3 | harita raporu; çakışma testi |
| Y2 | STAGING sandbox (venv + alt süreç + Job Object + arındırılmış ortam), test koşucusu, sürüm pin + geri alma, extensions git deposu — **kapalı bayrak arkasında geliştirilebilir** | 4, D3, B3 | sandbox kaçış testleri; geri alma provası |
| Y3 | Dış kaynak adaptörleri: MCP, CLI-Hub/CLI-Anything, PyPI, PowerShell, UIA/COM, HTTP API (+ gizli bilgi deposu) | Y2; **canlı kurulum: G-SEC + Eray onayı** | her adaptör türü için bir uçtan uca aday → etkin örneği |
| Y4 | Lucy'nin kendi araçlarını üretmesi (`tool_synthesizer` → STAGING hattı, L4) | Y2, 8; **canlı: G-SEC** | üretilen araç yalnız testli + onaylı terfiyle etkin |

### Bağımsız küçük işler
- `core/router.py` gateway'e alınır; DeepSeek zorunluluğu ayara taşınır; istenirse Anthropic sağlayıcısı eklenir.
- `tests/posture_contract_test.py` grep kontrolleri → davranış testleri (YOL_HARITASI Faz 1 kalanı).

## Önerilen sıra (Eray son sözü söyler)

1. Aşama 2.
2. B1 + D1 + B3 — ucuz ve koruyucu; avatar ve kişisel veri şu an yedeksiz.
3. Aşama 3, Aşama 4.
4. D2/D3, Y1, Y2.
5. Aşama 5 ve 6.
6. G-SEC kapanınca: Aşama 7, Y3, Aşama 8, Aşama 9, Y4.

K izi araya serpiştirilir. Aşama 1 Eray'ın kararıyla ertelendi; G-SEC nedeniyle en geç Aşama 7'den önce açılmalıdır.

## Her adımın sonunda
- `python tests/run_all.py` + `python tools/lint.py` yeşil; ilgiliyse `python -m tools.eval` ve
  `python -m tools.liveliness`.
- `AI_HANDOFF.md` güncellenir; `docs/ARCHITECTURE.md` envanter etiketi değişir; karar değiştiyse ADR eklenir;
  bu belgede adım işaretlenir.
- Canlı test geçmeden "düzeldi" denmez.
