# Lucy — Masaüstü Pet Fiziği (ayak teması, belden tutma, sallanma, derinlik)

Bu belge, pet penceresinin fiziksel davranışını ve ayarlarını açıklar.
Değişiklikler: `frontend/js/avatar.js`, `frontend/js/vrm/{heldPhysics,physicsStates,springBoneTuner}.js`,
`run_jarvis3d.py`, `body/pet_physics.py`, `server.py`, `frontend/js/debugPanel.js`.

## 1) Ayaklar görev çubuğuna değiyor (boşluk yok)

Kamera pencereye **sığdırılır** ve ayaklar alt kenara sabitlenir:

```
d_v = H·(1+pad) / (2·tan(fov/2))        # dikey sığdırma
d_h = W·(1+pad) / (2·tan(fov/2)·aspect) # yatay sığdırma (çok dar pencerede)
d   = max(d_v, d_h) · distScale
vh  = 2·d·tan(fov/2)
camY = minY + vh·(0.5 − (1+lift)/h)      # ayak = alt kenardan 1 px
```

* `pad = 0.008` (pet) → karakterin piksel boyu **px = h / 1.008**.
* Yerleşim: `_place_bottom_right()` alt kenarı `screenUnderWindow.availableGeometry().bottom()`
  ile hizalar (eski 20 px marj kaldırıldı).
* Ölçüm: `window.__lucy.debug.frameMetrics()` → `feetGapPx`, `headGapPx`, `charPxHeight`.

## 2) İleri/geri yürüme = pencere büyür/küçülür

Kamera pencereye sığdırdığı için **genişlik** büyütmek boyutu değiştirmez; **yükseklik**
büyütmek karakteri orantılı büyütür. Bu yüzden yaklaşma/uzaklaşma pencere yüksekliğiyle yapılır:

| Komut | Etki |
|---|---|
| `walk_dir → forward` | `depth: 1.0 → 1.22`, pencere `450 → 549 px` (px boy `446 → 545`) |
| `walk_dir → back` | `depth: 1.0 → 0.86`, pencere `450 → 387 px` (px boy `446 → 384`) |
| `walk_dir → left/right` | mevcut yükseklikte yatay yürüme |

* Alt kenar her zaman sabit: `move(x, screen_bottom − h)`.
* Hız: `DEPTH_RATE = 0.16/s` (~1.2 s geçiş), uçlarda yumuşak oturma; resize ≤ 30 Hz, adım ≥ 1 px.
* Yön: `forward` → yaw 0 (yüzü izleyiciye), `back` → yaw π (sırtı dönük).
* Bilinmeyen yön **yoksayılır** ve `[locomotion]` uyarısı yazılır (eskiden sessizce sağa yürüyordu).
* Panel modunda (`/desktop`) derinlik kapalıdır.
* Titreme olursa: `run_jarvis3d.py` içinde `DEPTH_MODE = "headroom"` → pencere sabit 549 px,
  derinlik kamera ile verilir (`maxDepth/depth`), alt kenar yine sabit.

## 3) "Belinden tutulmuş" pozu (ölçülmüş eksenler)

`tools/pet_bone_probe.py` canlı VRM'de T-pozunu ölçtü (tahmin değil):

| Ölçüm | Sonuç |
|---|---|
| T-pozu el | (±0.505, 1.341), kalça 0.964 → kol boyu ~0.40 m |
| `upperArm.z = ∓1.57` | kollar tamamen aşağı sarkar (el kalça hizası) |
| `lowerArm.y = −0.40 / +0.40` | dirsek bükülür, eller hafif öne gelir (x etkisiz) |
| `upperLeg.z = +δ` | iki ayak da +X (~0.8 m/rad) |
| `lowerLeg.x = +0.38` | diz bükülür, ayak yukarı/geri (sarkık bacak) |
| `hips.z = +0.2` | baş −0.097 X → +z eğilme = gövde −X'e yatar |

Poz: kalça hafif öne (bel = kavrama noktası), `spine/chest/upperChest` ~14° öne eğilir,
kollar sarkar, dizler bükülür; **baş** serbest bırakılır (VRM lookAt imlece bakar).
Ağırlık `0→1` yumuşak karışır (T-pozuna sıçrama yok); iniş çömelmesi ayrıdır.

## 4) Taşınırken sallanma (gerçek yay fiziği)

Pencere hızı her 30 Hz'de JS'e gönderilir (`window.__lucy.setMotion(vx, vy)`, +y yukarı).
`HeldPhysics` sönümlü harmonik osilatörün **kapalı-form** çözümünü kullanır (kare hızından
bağımsız): `lean/pitch/arm/leg/neck` kanalları `ω≈2.6–4.0`, `ζ≈0.24–0.45`.

* +X taşımada gövde **−X'e yatar** (lean +), bacaklar geride kalır (z −);
* Durgunken bile hafif sarkaç (0.014 rad) → donuk poz yok;
* Durunca ~1–2 s'de söner (ölçüm: 4 s sonra < 0.02 rad);
* Tutulurken kamera `distScale 1.12` (uzaklaş) + `lift 18 px` (ayaklar yerden kesilir).

## 5) Kumaş/saç tepkisi

`springTuner.setExternalAccel(-a_x, -a_y, 0)` → `gravityDir = normalize(rüzgar + sözde kuvvet)`.
İşaret: pencere aşağı hızlanırsa **saç yukarı** savrulur (sözde kuvvet = −ivme).
Tutulurken profil: `stiffness ×0.75, gravity ×1.35, drag ×1.10` (yumuşak geçişli).

## 6) Bırakma ve iniş

* Bırakma momentumu: yatay hızın %50'si korunur, sürtünme `e^(−3t)`.
* Düşerken `setMotion(0, −v)` → saç/etek yukarı; inişte `setMotion(0, +v)` → aşağı savrulma.
* İniş: `landing` pozu + çömelme; 750 ms sonra `standing` (Python kaydeder).

## 7) Telemetri / poz sahipliği

> **Düzeltme (2026-11-18):** Aşağıdaki "tek sahip `run_jarvis3d.py`" notu bayattır. Duruşun tek otoritesi artık
> `core/posture/` (PostureMachine); kabuk (`body/bridge.py`) kararı `posture.gate()` ile alır. Bkz.
> `docs/ARCHITECTURE.md` §2.

* Pozun **tek sahibi** `run_jarvis3d.py`; frontend artık `pose` POST etmiyor
  (eskiden "landing" takılı kalıyordu).
* `_report_screen()` artık `record_position` da yazıyor (önceden JSON'da konum hep 0'dı).
* Debug paneli rüzgarı `/api/character-state`'e yazar (`wind` alanı).
* Log kategorileri: `[locomotion]` (`[depth]`, watchdog), `[hold]` (grab/release/landed/drag),
  `[spring]`, `[collider]`, `[gaze]`, `[touch]`, `[mood]`, `[ledge]` (frontend logları
  `system.log`'a `[web.*]` önekiyle düşer).

## 9) Çoklu kemik sarkaç (2026-11 sürümü)

`heldPhysics.js` artık tüm gövdeyi tek `lean` kanalından türetmiyor. Her karede
pencere hızı `(vx, vy)` ve ivmesi `(ax, ay)` `deltaTime` ile hesaplanır; ayrı
sönümlü yaylar çalışır:

| Kanal | ω | ζ | Görev |
|---|---|---|---|
| `hips` | 8.0 | 0.44 | kavrama noktası yanal |
| `spine` | 7.2 | 0.32 | ana gövde salınımı |
| `chest` / `upperChest` | 6.4 / 5.8 | 0.29 / 0.26 | kademeli gecikme |
| `neck` | 9.2 | 0.48 | baş stabilizasyonu |
| `armL/R` | 5.2 | 0.26 | kollar geride sallanır |
| `upperLegL/R` | 4.6 | 0.20 | **ters yönlü** bacak savrulması |
| `lowerLegL/R` | 3.8 | 0.17 | diz gecikmesi |
| `footL/R` | 3.4 | 0.18 | ayak ucu savrulması |

* **Tutma bölgesi ağırlıkları:** `setGrabRegion(head|shoulder|chest|waist|legs)`.
  Kafadan tutunca bacak ağırlığı `1.38`, belden tutunca `0.72` → kafa tutuşunda
  bacaklar belirgin şekilde daha çok savrulur.
* **Jerk impulsu:** ani yön değişiminde yaylara hız impulsu eklenir; "hantal"
  yavaş açılma biter.
* **Kök döndürme yok:** tüm eğilme kemik seviyesindedir; `rootGroup.rotation.z`
  sadece rüzgar testinde kullanılır.

## 10) 60 Hz girdi + dinamik SpringBone

* `MOTION_HZ = 60`; Python drag EMA'sı `0.35/0.65` (eski `0.6/0.4`).
* `springBoneTuner.js` her karede `energy/fast` hesaplar (hız + ivme):

| Profil | stiffness | gravity | drag |
|---|---|---|---|
| normal | 1.00 | 1.00 | 1.00 |
| held | 1.06 | 0.95 | 0.62 |
| held + fast | 1.22 | 0.70 | **0.42** |

* `dragForce` alt sınırı `0.06`; saç/etek anında tepki verir. Savrulma çarpanı
  `sway = 1 + 0.8·fast`; dış ivme kazanımı `1 + 0.85·fast`.
* Log: `[spring] dynamic profile=held/fast ... drag=x0.42 sway=x1.80 skirtDrag=...`

## 11) Runtime etek-bacak collider'ları

`springColliders.js` çalışma anında iki üst bacak kemiğine 3'er küre ekler
(offset `0.045/0.125/0.205 m`, radius `0.042/0.046/0.042 m` — çömelmede eteği
öne itmemesi için küçültüldü) ve 104 etek joint'ine bağlar
(`three-vrm` `VRMSpringBoneCollider`). Log:

`[collider] runtime collider: 2 grup / 6 küre → 104 etek joint`

### 11.1 Etek ağırlığı ve çömelme bias'ı

* Skirt preset: **stiffness 0.48 / gravityPower 0.38 / dragForce 0.42**
  (eski 0.40/0.20/0.35 — neredeyse ağırlıksızdı).
* `springBoneTuner.setCrouch(0..1)`: iniş çömelmesi veya `Posture` pozunda 1'e
  çıkar; `gravityDir`'e **-Z (arkaya) 0.55·crouch** bias eklenir. Böylece
  çömelmede bacak collider'ları eteği kameraya (+Z) doğru açamaz; etek
  bacakların üstüne/arkasına dökülür.
* `physicsStates` iniş çömelmesi uyluk açısı `-0.58 → -0.44` (daha az öne itme).

## 12) Göz/baş imleç takibi

* `window.__setCursor(nx, ny, pressed, inside)` Python'dan 30 Hz gelir.
* `gazeController.js`: baş kemiği NDC projeksiyonu ile yakınlık (`< 1.15`);
  `idle/listening` ve tutulmuyorken aktif; `look` λ≈4.5, ağırlık λ≈6.
* Yüze çok yakın (`proximity < 0.45`) → `shy`: `blink≈0.58`, `blush≈0.38`.
* `window.__lucy.debug.gazeState()` canlı ölçüm verir.

## 13) Headpat / poke / ruh hali

* **Hit test performansı:** SkinnedMesh raycast'i (100k+ köşe) ölçüldü:
  **82.8 ms/çağrı → 4.8 FPS**. Artık kemiklere bağlı görünmez **proxy kürelere**
  raycast yapılır (`head/chest/shoulder/waist/legs`, 8×6 segment):
  `hitTest ≈ 0.04 ms` (≈2000× hızlı), okşama sırasında FPS tabanla aynı (canlı
  prob: ratio 0.99). Proxy'ler her karede kemik dünya konumuna hizalanır.
* `interactionController.js` raycast'i **90 ms** throttle ile yalnızca imleç
  hareket ettiğinde çalıştırır (~11 Hz); maliyet O(1).
* **Headpat:** tıklamadan kafa/kulak/yanak bölgesinde yatay gezdirme
  (`travel > 0.12`, en az 1 yön değişimi). Gözler kapanır, baş ele yaslanır,
  `affection` artar; 250 ms raycast boşluğu toleransı vardır.
* **Okşanma klibi (Faz 2.1):** `happy hand gesture` (el jesti) havuzdan
  çıkarıldı. Gerçek tepki klipleri (6 sn cooldown, pakette doğrulandı):
  `vrma/headpat1.vrma` (3.7 s), `vrma_xr/headpat_cover.vrma` (4.07 s),
  `vrma_xr/touch_ears.vrma` (4.77 s). `annoyance > 0.55` iken:
  `vrma_xr/headpat_swat.vrma`, `vrma_xr/stop_it.vrma`.
  Affection jestleri: `mixamo/Happy.vrma`, `mixamo/Bashful.vrma`.
* **Poke:** ≤290 ms hızlı tıklama; bölgeye göre irkilme/utanma/gülme/kızma.
  3 s içinde 3 poke → `annoyance` sıçrar, `angry` tavır.
* Sert sallama yüksek ivme + yön değişimiyle `annoyance` artırır.
* Tüm olaylar `POST /api/character-state` ile `data/character_state.json`'a
  yazılır: `affection`, `annoyance`, `mood`, `physical.headpats/pokes/shakes`,
  `last_contacts`, `ledge`.
* `core/self_state.record_physical()` ayrıca `core.mood.note()` ile sohbet ruh
  haline yumuşak etki eder; `snippet()` fiziksel hafızayı prompt'a koyar.
* Log: `[touch] headpat start/end ...`, `[touch] petting clip → ...`,
  `[touch] hit proxy: 10 küre`, `[touch] poke region=...`, `[mood] ...`.

## 14) Pencere kenarına oturma (Window Ledge Sitting)

* `body/pet_windows.py`: `EnumWindows` + `GetWindowRect` + DWM cloaked filtresi;
  görünmez/simge durumundaki/araç pencereleri elenir.
* **Kalça hizası (Faz 2.1):** `Sitting_idle.vrma` bir sandalye oturmasıdır
  (paket analizi: kalça ayaklardan ~0.52 m yukarıda, uyluk -86.5°, baldır +83.4°).
  Üç `Sitting_idle` dosyası birebir aynıdır; bu yüzden hizalama Python tarafında
  yapılır: `LEDGE_SIT_DROP_RATIO = 0.29` → `follow_ledge(..., seat_drop=...)`
  pencereyi **ledge + 130 px** aşağı konumlar. Model zemini pencere altına
  hizalandığı için **kalça ledge çizgisine oturur, alt bacaklar aşağı sarkar**.
* Ekran altına taşacaksa `drop` kırpılır (`follow_ledge` içinde).
* Oturmadan `stand` / `pose` komutuyla çıkarken pencere `drop` kadar yukarı
  döner (`_restore_ledge_drop`); düşme/sürüklemede drop sıfırlanır.
* Pencere taşınır veya yeniden boyutlandırılırsa (üst/sol/sağ kenar >4–8 px
  değişirse) kenar kaybolmuş sayılır: `falling` → görev çubuğuna iniş.
  Yalnızca <4 px titreşim kenara yumuşakça oturtulur.
* Kapanır/simge durumuna küçülür/ekran dışına çıkarsa yine `falling` → iniş.
* Log: `[ledge] sit hwnd=... top=... drop=130`, `[ledge] follow ...`,
  `[ledge] restore drop=130 -> (x,y)`, `[ledge] leave reason=...`.
* API: `window.__lucy.setPose('sitting')`; Python `_start_drop` / `_tick_sitting`.
* Klip listesi aracı: `python tools/anim_pack_list.py` (87 klip),
  kemik ölçümü: `python tools/anim_pack_inspect.py "<klip anahtarı>"`.

## 15) Yeni testler / doğrulama

| Komut | Kapsam |
|---|---|
| `python tests/pet_windows_test.py` | `pick_ledge` saf mantık (10) |
| `python tests/pet_ledge_logic_test.py` | sit / follow / lost / off-screen / seat_drop / restore (30) |
| `python tests/anim_pack_test.py` | 87 klip + oturma geometrisi + okşama havuzu (31) |
| `python tests/pet_state_test.py` | state şeması + API + snippet (21) |
| `.venv\Scripts\python.exe tests/pet_visual_test.py` | kadraj/tutma/sallanma/hitTest (23) |
| `.venv\Scripts\python.exe tools/pet_interaction_probe.py` | çoklu kemik, spring, collider, gaze, headpat, poke, sitting (24) |
| `.venv\Scripts\python.exe tools/pet_perf_probe.py` | hitTest süresi + okşama FPS tabanı + klip havuzu (5) |
| `python tools/pet_ledge_probe.py` | gerçek Win32 pencere taşıma/kapama algısı (6) |

Kanıt logları:
`Select-String logs\system.log -Pattern '\[hold\]|\[spring\]|\[touch\]|\[ledge\]|\[gaze\]|\[collider\]'`

## 16) Mevcut testler (korunuyor)

| Komut | Kapsam |
|---|---|
| `python tests/pet_physics_test.py` | derinlik/eşleme/EMA/kritik sönüm (9) |
| `python tests/pet_window_test.py` | yön whitelist, derinlik motoru, watchdog, momentum (26) |
| `python tools/pet_qt_smoke.py` | gerçek Qt penceresi (offscreen): 450→549→387, alt kenar sabit |
| `.venv\Scripts\python.exe tests/pet_visual_test.py` | kadraj, derinlik, tutma, sallanma, yaw, poz (23) |
| `.venv\Scripts\python.exe tools/pet_feature_audit.py` | tüm özellikler PASS/FAIL |

Not: `pet_visual_test`/`pet_feature_audit` çalışan bir sunucu ister
(`python run_jarvis3d.py` veya `python -m uvicorn server:app --port 8765`).
Headless tarayıcı yazılım GL ile ~5–10 fps çalıştığı için ölçümler polling ile yapılır.
