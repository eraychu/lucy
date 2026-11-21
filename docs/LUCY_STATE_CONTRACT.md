# Lucy State & Interaction Contract (Faz 1)

Bu belge Python arka ucu ile şeffaf web arayüzü arasındaki davranış/izin/poz
sözleşmesini tanımlar. Tek doğru kaynak `data/lucy_state.json` dosyasıdır ve
onu yalnızca `core/state_manager.py` yazar.

## 1. `lucy_state.json` (v1)

```json
{
  "version": 1,
  "rev": 42,
  "updated_at": 1763400000.0,
  "pose": "standing",
  "pose_locked": false,
  "modes": {
    "screen_comments": true,
    "autonomous_movement": true,
    "proactive_chat": true,
    "pet_interactions": true,
    "quiet_mode": false,
    "override_lock": false
  },
  "rule": {"text": "", "source": "", "created_at": null, "expires_at": null},
  "quiet_hours": {"enabled": false, "start": "23:30", "end": "08:00"},
  "veto": {"used": false, "used_at": null, "reason": "", "anger_at": 0.0}
}
```

### Modlar

| Mod | Kapalıysa |
|---|---|
| `screen_comments` | `watch_react`, VLM kare yorumları, video commentary işi durur |
| `autonomous_movement` | `_maybe_roam` ve otonom yürüme durur |
| `proactive_chat` | Kendiliğinden sohbet/merak başlatma durur |
| `pet_interactions` | Poke/headpat tepkileri susar (kayıt devam eder) |
| `quiet_mode` | Ekran yorumu + proaktif sohbet kapalı; doğrudan soruya cevap serbest |
| `override_lock` | En az bir proaktif mod kapalı olduğunda otomatik `true` |

`quiet_hours` yalnız proaktif aksiyonları kapatır; kullanıcı sorusuna cevap
engellenmez. Gece yarısını aşan aralıklar desteklenir (`23:30` → `08:00`).

## 2. `can(action)` sözleşmesi

| action | mod |
|---|---|
| `watch`, `screen_comment` | `screen_comments` |
| `roam`, `movement` | `autonomous_movement` |
| `proactive`, `chat` | `proactive_chat` |
| `pet`, `interaction` | `pet_interactions` |
| bilinmeyen | her zaman `true` (kritik işlemler bu kapıya takılmaz) |

## 3. WebSocket mesajları

Mevcut mesajlar korunur: `state`, `emotion`, `action`, `lip_sync`, `chat`,
`status`, `tts`, `tts_stop`.

### Sunucu → istemci

```json
{"type":"lucy_state","version":1,"rev":42,"pose":"sitting","modes":{...}}
{"type":"lucy_event","kind":"poke_ack","text":"Aa! Kafama vurma.","emotion":"surprised","region":"head","intensity":0.6}
{"type":"pose","value":"lying_side"}
```

### İstemci → sunucu

```json
{"type":"interaction","kind":"poke","region":"head","intensity":0.6,"ts":1763400000.0}
{"type":"poke","region":"head"}
```

`poke` geriye uyumludur; sunucu onu `interaction` gibi işler. Headpat
`POST /api/character-state` içindeki `physical.kind="headpat"` ile gelir.

## 4. REST

- `GET /api/lucy/state` → tam durum
- `POST /api/lucy/mode` → `{modes?, pose?, pose_locked?, quiet_hours?}`
- `GET/POST /api/character-state` → mevcut fiziksel telemetri (korunur)

## 5. Pozlar ve taban klipler

| Poz | Klip | groundSnap |
|---|---|---|
| `standing` | `Idle.vrma` | hayır |
| `sitting` | `Sitting_idle.vrma` | evet |
| `lying_side` | `Laying Sleeping.vrma` | evet |
| `sleeping` | `Laying Sleeping.vrma` (0.6x) | evet |
| `sulking` | `Sad Idle.vrma` | evet |
| `grabbed` / `falling` / `landing` | fizik pozu | hayır |

groundSnap: modelin en alt noktası pencere alt kenarına (pencere üstünde
otururken ledge top) hizalanır; ayaklar havada kalmaz.

**Oturma hizası (Faz 2.1):** `Sitting_idle.vrma` sandalye oturmasıdır (kalça
ayaklardan ≈0.52 m yukarıda). Ledge'e otururken pencere `seat_drop = %29·yükseklik`
(≈130 px) aşağı kaydırılır → **kalça ledge çizgisine oturur, alt bacaklar sarkar**.
`follow_ledge(..., seat_drop=...)`; kalkışta `_restore_ledge_drop()` geri alır.

## 6. Faz 2 — Çok eksenli duygu, veto ve onarım sözleşmesi

### 6.1 Tek doğru kaynak

Duygu durumunun tek kaynağı `data/mood.json`'dur (yalnız `soul/mood.py` yazar).
`data/character_state.json` içindeki `affection`/`annoyance`/`mood` alanları
**salt okunur** telemetridir; frontend artık bunları yazmaz
(`interactionController.report` yalnız `physical` gönderir).

`mood.json` içindeki `axes`:

```json
{
  "anger": 0.0, "hurt": 0.0, "flustered": 0.0,
  "playful": 0.0, "energy": 0.72, "speech_fatigue": 0.0,
  "bond_seen": "close", "jealousy_until": 0.0
}
```

`affinity` kalıcıdır (ortalamaya geri sönmez). Bağ aşamaları:
`new` (yeni) → `friend` (arkadaş) → `close` (yakın) → `partner` (özel).

**Şema 2 (2026-11-18, ADR-031)** — aynı dosyaya eklenen alanlar (paralel depo yok; göç öncesi
`data/mood.v1.bak.json` doğrulanmış yedek):

```json
{
  "appraisals": [{"t": 0.0, "kind": "poke", "cause": "göğsüme dürttü (son 1 dk'da 3. kez)", "effect": "sinir", "w": 0.6}],
  "grievances": [{"kind": "shake", "cause": "beni tutup defalarca sarstı", "severity": 0.45, "repaired": 0.2,
                  "repeats": 1, "at": 0.0, "last": 0.0, "voiced": false}],
  "tone": [{"t": 0.0, "tone": "yorgun"}],
  "leave_notice_at": 0.0
}
```

Kırgınlık kalanı eksenlere TABAN olur (`hurt`/`anger` altına inemez). Yazma kapıları: `mood.on_user_message`,
`mood.apply_touch` (yalnız `perception/touch_gate` kabul ettiyse), `mood.apply_absence`, `soul.affect.appraise`.
Tek okuma: `soul.affect.snapshot()` / `prompt_block()` / `expression()`.

**C3 Duygu (2026-11-21, ADR-050; yalnız `canlilik.v1` açık; birim testli, canlıda denenmedi)** — aynı dosyaya eklenen
alanlar (göç yok; eski yol yok sayar):

```json
{
  "kus": {"duzey": 0.0, "at": 0.0, "ofke": 0.0, "rica": 0.0, "kustu": false},
  "kus_hal": false,
  "ukde_izi": {"guc": 0.0, "at": 0.0}
}
```

- `kus` küslüktür, kırgınlık değil: kırgınlık açılınca/derinleşince doğar, üstel söner (`ic_dunya.kuslik`); açık
  kırgınlık yoksa 0. `ofke` ve `rica` son Eray olayında kilit dışında okunup saklanan hız girdileridir (okuma yolları
  rapport'a gitmez). `label() == "sulk"` ⇔ sönmüş düzey ≥ `kuslik.esik`. Bayrak açık yol `sulk_turns`'a yazmaz, okumaz.
- `kus_hal` son kaydedilen hâlin küs olup olmadığı (`_kus_watch`): değişince `sulk_start` / `sulk_end` kaydı.
- `ukde_izi` burukluktur (ukdenin kendisi `data/will.json`'da): `ukde.burukluk_tau_sn` ile söner.
- Yeni yazma kapıları: `mood.apply_rival`, `mood.apply_ignored`, `mood.note_refusal`, `mood.note_ukde` (hepsi
  `soul.affect.appraise` ya da `veto_gate.note_reply` üzerinden). Mood kilidi altında `will` çağrılmaz.

### 6.1a Olaylar (EventBus, sürümlü sözleşme v1)

| Konu | Yük |
|---|---|
| `affect.changed` | `{v: 1, kind, cause, effect, intensity}` — her değerlendirmede (dokunma, söz, yokluk). C3 (ADR-050) kind'leri: `sulk_start`, `sulk_end`, `refusal`, `rival`, `ukde`, `ignored`; mood kilidi dışında yayınlanır; abone `core/mind/gesture` |
| `will.stance` | `{v: 1, tavir, guc}` — müzakerede seçilen tavır (C3, ADR-050); `core/mind/will` kilit dışında yayınlar; abone `core/mind/gesture` |
| `presence.changed` | `{old, new, view: {v: 1, state, for_sec, away_minutes_so_far, returned, return_ago_sec, last_away_minutes}}` |

### 6.2 WebSocket mesajları (yeni)

```json
{"type":"lucy_emotion","anger":0.45,"hurt":0.35,"flustered":0.2,"playful":0.0,
 "energy":0.83,"speech_fatigue":0.0,"label":"sulk","bond":"close",
 "bond_label":"yakın","sulking":true,"ts":1763400000.0}

{"type":"blush","value":0.42}

{"type":"lucy_event","kind":"repair","stage":"softening","text":"…","emotion":"shy"}
{"type":"lucy_event","kind":"jealousy","trigger":"ai_window","text":"…"}
{"type":"lucy_event","kind":"bond","from":"close","to":"partner","up":true,"text":"…"}
```

`lucy_emotion` yayını `core/emotion_sync.py` içinden, **değişim olduğunda**
(350 ms throttle) yapılır. Yeni bağlanan istemci `GET /api/lucy/emotion` ile
anlık görüntüyü alır (WS açılışında ek mesaj gönderilmez; Faz 1 test sözleşmesi
korunur).

### 6.3 Veto kuralları

- `mood.is_furious()` (anger ≥ 0.70 veya patience < 0.22) ve istek **komut** ve
  **kritik değil** ve veto kullanılmamış → istek reddedilir, `state_manager.mark_veto`.
- Aynı istek tekrar gelirse sistem kilitlenmez: **grudging compliance**
  (söylenerek/surat asarak yapılır).
- **Kritik işlemler asla veto edilmez**: bilgisayarı kapat/yeniden başlat,
  format, disk, regedit, powershell/terminal, sil/kaldır, görev yöneticisi...
- Sohbet/soru istekleri veto edilmez → **cold** mod (kısa/soğuk cevap; LLM
  `[RUH HALİ]` direktifiyle uygular).
- `tone_mode()` yan etkisizdir (hızlı yol cevaplarını biçimlendirmek için).
- Veto hakkı tam barışmada (`repair_loop` aşama `peace`) iade edilir.
*(Yukarısı `canlilik.v1` KAPALI yoldur.)*

**`canlilik.v1` açık (C3, ADR-050; birim testli, canlıda denenmedi):** ret Lucy'nin kararıdır, hak sayılmaz.
- `veto_gate.offer(anlam)` yalnız teklif eder: söz Lucy'ye, iş isteyen (`hedefler` / `hizli_eylem`), öfke duygu
  bloğunda en az "belirgin", iş korunan değil. Teklif varsa brain dinamik bloğuna `veto_gate.prompt_line` girer; hızlı iş
  beklemez (`decide_turn` "cevap"). Bir iş çalışırken araya giren istekte teklif oluşmaz (`decide_interruption`).
- **Korunan işler** (yapısal; hiç reddedilmez): her `durum_degisikligi`; aileler `sistem`, `silme`, `unutma`,
  `geri_getirme`, `is_yonetimi`, `zamanlama`, `dosya`, `bellek`, `arka_plan`, `diger`; Anlama `ciddi`; hızlı iş
  `medya_oynat_duraklat`, `ses_kis`. Reddedilebilir: `video`, `sekme`, `uygulama`, `medya`, `ekran`, `anlatim`, `web`,
  `tarayici`.
- Lucy reddederse araç çağırmaz ve cevabın sonuna `[ret: kısa neden]` yazar (her çıkışta temizlenir). `note_reply`
  yalnız araçsız turda kaydeder: `state_manager.mark_veto` (`veto.used` yalnız yazılır, hak olarak okunmaz) +
  `mood.note_refusal` (neden kaydı, öfke × (1 − `ic_dunya.ofke.ret_bosalma`)).
- Teklif yokken `mood.prompt_directives` istenen işin söylenerek de olsa yapılacağını söyler.
- `classify`, `_CRITICAL_RE`, `_CMD_RE`, `is_furious` eşiği ve hak iadesi bu yolda kullanılmaz.

### 6.4 Onarım aşamaları

`cold_break` (öfke ≥ 0.55) → `softening` → `peace` (anger < 0.30, hurt < 0.35,
küslük yok). Sıradan "tamam/ok/hmm" onarım sayılmaz; `mood.apology_quality`
samimiyeti ölçer (hitaplar/hatayı sahiplenme +, "ama/ancak" −).
Baş okşama (`apply_headpat`) öfkeyi/kırgınlığı azaltır, utancı artırır.

### 6.5 Kıskançlık

`soul/jealousy_guard.py`: ChatGPT/Claude/Character.AI/Gemini/Copilot vb. pencere
başlıkları ve 20 dk ilgisizlik tetikler. `state_manager.can("proactive")`,
sessiz saatler ve aktif sohbet kilidi (`watch_react.is_chat_active`) geçerlidir.
Cooldown `mood.json`'dadır (AI 5 dk, ilgisizlik 15 dk). Tarama 60 sn'de bir.
*(Yukarısı `canlilik.v1` KAPALI yoldur.)*

**`canlilik.v1` açık (2026-11-20, ADR-048; birim testli, canlıda denenmedi):** tarama döngüsü, cooldown ve hazır cümle
yoktur. Rakip kimliği süreçten gelir (`tools/window_state.other_ai_titles`; başlıktaki "Claude" kelimesi rakip değildir).
`perception/screen_state.update` yeni beliren / görünmez olan rakipleri `screen.rival_ai` (`{titles, all, gone}`)
olayıyla yayınlar; `core/mind/initiative` `jealousy_guard.note_rivals`'a iletir. Besleme `kiskanclik` dürtüsüne
`yakınlık (affinity) × yenilik`; yenilik rakibin son görüldüğü andan `1 - exp(-görünmezlik / tau_sn)`. Duygu
`mood.apply_jealousy(scale × (1 − hurt))`. Söz dürtü ateşlenince modelden VoiceGate ile çıkar (`speech_hint` yalnız
durum verir). Sınır: girdi yalnız Omni-Watch tick'inden gelir; Omni kapalıyken ya da metin kipinde başlatılmadıysa
kıskançlık beslenmez. *(Bu paragrafın besleme kısmı ADR-057 ile değişti, 2026-11-21 — aşağıda.)*

**`canlilik.v1` açık, ADR-057 (2026-11-21; Eray bulgu 9; birim testli, canlıda denenmedi):** kıskançlık pencere adından
değil **ilişkiden** doğar.
- `screen.rival_ai` / `jealousy_guard.note_rivals` yalnız bağlam kaydı (`seen`, `last_rival`); dürtüyü ve duyguyu
  beslemez, her zaman `0.0` döner.
- **Başkasını tercih:** Anlama tutumu `baskasini_tercih` (şema v10, şiddet 0..1) → `soul.affect.preferred_other(tutum,
  guven)` (çağıran `mind/turn_control._apply_feelings`, `repair_loop.after_user_message`'dan sonra) →
  `jealousy_guard.note_preferred_other(siddet × guven)`. Besleme `kiskanclik` dürtüsüne `yakınlık × siddet × guven ×
  doyum`, doyum `1 − düzey / ic_dunya.besleme.baskasini_tercih` (art arda söz azalan besler; durum, sayaç değil). Duygu
  `affect.appraise(AffectEvent("rival", sub="baskasini_tercih", intensity=yakınlık × siddet × guven))`.
- **Yok sayılma + rakip önde:** `core/mind/initiative.note_callout_unanswered` önceki seslenme cevapsızken ön plan
  (`jealousy_guard.front_rival()`, Ekran Durumu) rakip YZ ise `note_ignored_for_rival(düzey)` → besleme `yakınlık ×
  düzey`; ön plan rakip değilse beslemez. Duygu ayrıca yazılmaz (cevapsız seslenmenin kırgınlığı kendi yolunda).
- Neden ADSIZ: kalıcı neden, kırgınlık defteri (`rival_ai` türü korunur), kökler ve dürtü nedeni "Eray yapabileceğin bir
  işi başkasına yaptırıyor" / "Eray seslenmeni yanıtsız bıraktı, başka bir yapay zekâyla meşguldü". Pencere adı yalnız
  `speech_hint`'te ve yalnız neden yapısal olarak bir pencereye bağlıyken. `speech_hint` önce nedeni verir; neden yoksa
  boş (pencere tek başına söz isteği doğurmaz).
- Miktarlar `config/persona.yaml` `ic_dunya.besleme.baskasini_tercih` (0.27), `yok_sayilma_rakip` (0.3); `rakip_ai`
  kaldırıldı. Tek söz ömür boyu ateşleme olasılığı ≈ 0.34 (tohumlu ölçüm). Bayrak kapalı yol aynen.

**C3 duygusu (ADR-050, 2026-11-21; birim testli, canlıda denenmedi):** `AffectEvent("rival")` → `mood.apply_rival`: önce
zaman sönmesi, sonra eksen etkisi `× (1 − hurt)`, neden kaydı; yalnız yakın / özel bağda hafif kırgınlık
(`ic_dunya.kiskanclik.kirginlik × güç`, birleşmede derinleşmez, gönül almayla onarılır). `screen.rival_ai`'nin tek abonesi
`soul/jealousy_guard._on_rival_ai`'dir (`initiative` aboneliği kalktı; bağlam kaydı). Tutum yolu metin kipinde ve Omni
kapalıyken de çalışır; metin kipinde kendiliğinden söz yoktur (E1), duygu sonraki cevapta görünür. Cevapsız seslenmenin
kırgınlığı `AffectEvent("ignored")` → `mood.apply_ignored` (`duygu.umursanmama_kirginlik`; kırgınlık defterine yazılmaz).

### 6.6 Ledge takip sözleşmesi (Faz 1, korunur)

- Görünür kenar: `DwmGetWindowAttribute(DWMWA_EXTENDED_FRAME_BOUNDS=9)`;
  `GetWindowRect` yalnız fallback.
- Bırakma toleransı: `LEDGE_TOL=70 px`, minimum yatay örtüşme `%35`.
- Otururken: 100 ms poll, 2 px deadzone, maksimum 1400 px/s yumuşak takip.
- Kopma: pencere kapanır/simge olur, ekran dışına çıkar, genişlik < 90 px,
  tek poll'da > 500 px sıçrar veya başlık çubuğu > 220 px zıplarsa düşer.
- Takip sırasında pencere hızı `setMotion(vx, vy)` ile frontend'e gider;
saç/etek doğal salınır.
- Oturma konumu: `follow_ledge` `seat_drop` ile `y = top − height + drop`
  (drop `LEDGE_SIT_DROP_RATIO=0.29`); ekran altına taşarsa kırpılır.
- Hit test (sürükleme/poke/headpat): skinned mesh yerine **kemik proxy küreleri**
  (`head/chest/shoulder/waist/legs`) — `hitTest < 0.1 ms`.

## 7. Görev defteri — `data/commitments.json` (2026-11-20; ADR-039 + ADR-049; ekler ve neden ADR-057, 2026-11-21)

Lucy'nin işlerinin tek otoritesi `core/mind/commitments.py`'dir; dosyayı yalnız bu modül yazar (git dışı; son 1 saat,
en çok 20 iş; süren iş atılmaz). Durum: **birim testli** (`tests/job_ledger_test.py`, `tests/ct1_addenda_test.py`),
**canlıda denenmedi**.

### 7.1 Kayıt ve kimlik

```json
{"items": [{"id": "is7", "goal": "masaüstündeki rapor.txt'yi sil", "created": 1763600000.0,
            "status": "çalışıyor", "updated": 1763600004.0, "task_id": "…", "soru_id": "…",
            "last": "…", "tools": ["ok"]}]}
```

- `id`: kısa, kalıcı iş kimliği `isN` (defterdeki en büyük numara + 1). Tur 5 öncesi kimliksiz kayıtlar yüklenirken
  kimlik alır. Her araç şeridi turu iş kimliğini tur BAŞINDA alır; devam turu (Lucy'nin netleştirme sorusunun
  cevabı) yeni kimlik açmaz, özgün kimliği taşır (plan → beyin → tur sonu).
- `task_id`: iş hangi kullanıcı turunun (yalnız RAM anlamlı; yüklemede silinir). Sonuç yalnız bu tur kimliğiyle
  kendi kalemine yazılır ("en son açık iş" sezgisi yok).
- `soru_id`: işe bağlı açık soru (`core/mind/pending.py`, Bekleyen Sorular).
- `ana`, `ekler` (ADR-057): süren işe Eray'ın eklediği sözler. `extend` asıl isteği `ana`'da saklar, eki `ekler`
  listesine yazar ve `goal`'ü "asıl istek; ek: …" olarak yeniden kurar (≤ 160 karakter; ek görünür kalsın diye
  gerekirse asıl hedef kısalır). `unextend` son ek düşünce `ana`/`ekler` kalkar.
- `neden` (ADR-057): yalnız `durduruldu` işte, neden durdurulduğu (`stop(..., neden=…)`). İş yeniden çalışınca
  (`begin`) ya da durum `durduruldu` dışına geçince (`on_turn_done`) düşer; geç dönen iptal nedeni korur.

### 7.2 Durumlar

| Durum | Anlamı | Açık mı |
|---|---|---|
| `çalışıyor` | Araç turu sürüyor (`begin`). Anlama bağlamında "şu an çalışıyor" | evet (süre penceresinden bağımsız) |
| `netleştirme bekliyor` | Lucy sordu; cevap bu işin devamıdır (soru 5 dk açık) | evet |
| `açık` | Lucy söz verdi ya da devam turu sonuçsuz bitti | evet |
| `başarısız` | Araç sonucu hata/boş/doğrulanmamış/zaman aşımı/engel; ya da critic son kararda reddetti / geri aldı | evet |
| `durduruldu` | Tur kesildi ("dur", Ctrl+C, çıkış, yeni kullanıcı turu) ya da süreç yarıda kapandı (yüklemede `çalışıyor` → `durduruldu`) | evet — Eray sonra bırakabilir ya da sürdürebilir |
| `yapıldı` | Doğrulanmış başarılı araç sonucu (critic reddi yok) | hayır |
| `vazgeçildi` | Eray bu işten vazgeçti (kimlikle) ya da onayı reddetti | hayır |

Açık işler 15 dk (`KEEP_OPEN_SEC`) anlama bağlamında (`acik_isler`) ve bilinç bloğunda görünür; süren iş her zaman.
Kapanmış bir iş, geç biten işçinin sonucuyla yeniden açılmaz.

### 7.3 Kim yazar (tüm yazma `commitments` işlevleriyle)

| Geçiş | Çağıran |
|---|---|
| yeni iş → `çalışıyor` (`begin`); önceki turun hâlâ `çalışıyor` işi → `durduruldu` | `core/turn/lane.start_agent_audit` — yalnız kullanıcı turunun sahibi iş parçacığı, turun ilk denetiminde, araç şeridinde. Arka plan görevi, zamanlayıcı ve critic kurtarma turları iş AÇMAZ |
| `çalışıyor` → sonuç (`on_turn_done`) | `core/turn/lane.end_turn` (en dıştaki `Jarvis.ask` `finally`'si; iptal → `durduruldu`, critic reddi/geri alma → `başarısız`) |
| `çalışıyor` → `durduruldu` hemen (`stop(is_id, now=None, neden="")`) | `mind/turn_control._stop_task` (durdur / yeni istek / kapan / EOF / Ctrl+C); önce defter (nedenle), sonra iptal. Nedenler (ADR-057): "Eray durdurdu: «…»", "Eray'ın araya giren yeni isteği: «…»", "Eray programı kapattı: «…»", "Eray onay sorusunda durdurdu: «…»", "Eray konsoldan durdurdu" (`mind/console_io`), `begin`'in otomatik durdurması "yeni bir isteğe geçildi". `prompt_line` "durduruldu — neden: …" yazar; nedensizse eskisi gibi |
| süren işe ek (`extend(is_id, text)`, yalnız `çalışıyor` iş) / tüketilmeyen eki düşürme (`unextend(is_id, text)`) | `mind/turn_control._add_to_turn` (araya giren söz ve onay cevabındaki ek) / `_leftover_addenda` (tur sonu; ek sonraki tur olur). `prompt_line` ekli işi asıl istek + "Eray'ın ekleri: …" ile yazar |
| → `vazgeçildi` (`cancel(is_id)` ya da boşta kimliksiz `cancel_latest`) | `soul/self_control.apply_change(vazgec)`; hedefi `commitments.vazgec_targets` seçer |
| → `netleştirme bekliyor` + tek "hangi iş?" sorusu (`ask`), soru kapanışı (`settle_answers`) | `mind/turn_control._ask_clarification`, `core/turn/interruption.apply_changes` |

### 7.4 Vazgeçme kuralı (yalnız kimlikle; ADR-043, ADR-049)

Anlama `DurumDegisikligi.is_id` (şema v7) yalnız bağlamdaki `acik_isler` kimliklerinden olabilir; geçersiz → None.
- Kimlik süren işinki ya da görev sürerken kimliksiz (başka iş anılmadan) → görev durur, süren iş kapanır.
- Kimlik başka bir açık işinki → yalnız o kapanır, görev sürer. İkisi birden → ikisi kapanır, görev durur.
- Kimliksiz + netleştirme (belirsiz) → hiçbir iş kapanmaz; süren görev durur ve `durduruldu` kalır; TEK "hangi iş?"
  sorusu açılır; cevap yalnız anılan kimliği kapatır.
- Boşta, kimliksiz, netleştirme yok → en son güncellenen açık iş kapanır (süren iş hariç). Boşta geçersiz kimlik →
  hiçbir şey kapanmaz.
- Aynı söz 20 sn içinde yeniden anlaşılırsa değişiklik ikinci kez uygulanmaz (`core/turn/interruption.APPLIED`).

### 7.5 Araya giren ek söz ve ek kutusu (ADR-057, 2026-11-21; birim testli, canlıda denenmedi)

**Karar (Anlama şema v10):** `core/understanding/turn.decide_interruption` hedef var VE süren işi düşüren açık
durdur/vazgeç yoksa `"ekle"` döner (ilgili/ilgisiz fark etmez; yeni hedef eskiyi iptal etmez). `"yeni_istek"` yalnız
durdur/vazgeç + hedef ("onu bırak, şunu yap") ve C3'ün ret teklifli hızlı işinde. Sıra: başkasına → kapan →
durdur/vazgeç → beklet → devam → yalnız hızlı → hedef (`"ekle"`). Ayrı bir "ek mi?" alanı yoktur (`ek_istek` denendi,
kaldırıldı). Şema v10'un tek yeni alanı tutum türü `baskasini_tercih`tir (§6.5); v9 = C3 `ciddi` + tutum `ilgisizlik`.

**Ek kutusunun tek otoritesi** `core/turn/addenda.py` (RAM, kilitli, kalıcı değil):

| Alan / işlev | Sözleşme |
|---|---|
| Anahtar | Kesilen kullanıcı turunun kimliği `lane.turn_task(worker)` (= `lane._OWNERS[thread.ident]`, defter işini açan tur). Beyin aynı değeri kendi iş parçacığından okur. Kimliksiz tur / boş söz girmez |
| `push(turn_task, text, kaynak)` | `kaynak` ∈ {`ara`, `onay`}; başka değer `ValueError`. Yazan yalnız `mind/turn_control._add_to_turn` (sesli + yazılı araya girme, onay cevabındaki `ApprovalResult.extra`) |
| `drain` / `drain_messages(save)` | Beyin ajan döngüsünde araç kullanılabilen (`can_use_tools`) her round başında okur — araçsız son turda ek kutuda kalır; sıra korunur, okunan çıkar; mesaj `(Eray sen çalışırken ekledi) …` / `(Eray onay cevabında ekledi — onay sorduğun işin kendisi değil; onun kararı sana ayrıca iletildi, reddettiyse o işi yeniden deneme. Burada ondan FARKLI yeni bir istek varsa yalnız onu yap) …`; okunan ek Eray'ın sözü olarak geçmişe bir kez yazılır |
| `leftover(turn_task)` | Tur sonunda tüketilmeyenler; kutuyu temizler. `next_text` yoksa ve iş iptal edilmediyse sonraki tur olur; işin defterinden `unextend` ile düşer (ek kaybolmaz, çift kayıt yok). İş iptal edildiyse (durdur / yeni istek) `unextend` YAPILMAZ: ek durdurulan işin defterinde kalır, "devam et"te kaybolmaz (`_leftover_addenda(keep=…)`) |

- `_add_to_turn` dönüşü: `("ek", anahtar, iş)` — anahtar varsa HER ZAMAN kutuya; `running` (anlamadan SONRA taze) doluysa
  `extend`, iş sürer, duraklatılmış iş duraklatılmış kalır. `("birlesik", "<eski söz> <yeni söz>", "")` — turun defter
  işi/anahtarı yoksa (spekülatif sohbet turu) tur kesilir, birleşik söz yeniden anlaşılır. `("ayri", söz, "")` — salt
  sohbet; söz kendi turunda.
- Yarış: kesilen turun anahtarı anlama BAŞLARKEN kutuya konur (iş anlama sırasında başlasa da ek işe girer; beyin
  anlama sırasında bitse de cevap atılmaz, ek sonraki tur olur). Anlamadan SONRA anahtar ve `running` taze okunur;
  `decide_interruption` ve `_stop_task` taze işle ("onu boşver" iş anlama sırasında başlasa da iş nedeniyle durur).
  Hızlı yol başarısızsa `"ekle"`.
- **"Duyma" ipucu Anlama girdisidir** (`hints={"duyma": …}`; sohbet, araya giren söz ve onay cevabı yolları; onay
  denetçisine de bağlam alanı): düşük STT güveni ve/veya `voice/listener.last_hearing_hint` — söz Lucy konuşurken
  kısık sesle tetiksiz duyulduysa "yankı olabilir" + Lucy'nin sözüyle kelime örtüşmesi (yalnız örtüşme > 0 iken).
  İpucu bilgi taşır, karar vermez: sözün Eray'ın mı Lucy'nin yankısı mı olduğuna model karar verir (ADR-043). Doğrudan
  atma yalnız çalan cümleyle ardışık ≥ 3 kelime eşleşmesinde (biçim işi).
- Onay cevabında durdur + hedef: ek yok (`extra == ()`); hedef `ApprovalResult.next_text` + taşınan anlamla sonraki tur.

## 8. Dürtüler ve konuşma zemini — `core/mind/urges.py` (2026-11-20; ADR-048)

Durum: **birim testli** (`tests/urges_test.py`, `tests/initiative_urges_test.py`, `tests/consumers_urges_test.py`),
**canlıda denenmedi**. Yalnız `canlilik.v1` açıkken etkindir (varsayılan açık; `JARVIS_CANLILIK_V1=0` eski yol).
RAM'dedir; kalıcı değildir (yeniden başlatmada dürtüler sıfırdan başlar).

### 8.1 Otorite ve yazarlar

| Durum | Tek otorite | Yazan | Okuyan |
|---|---|---|---|
| Kanal düzeyi (`yorum`, `seslenme`, `ic_ses`, `anlatim`, `kiskanclik`, `oneri`) | `urges` | `core/mind/initiative` (tick beslemesi: sıkılma, yaşayan istek; olay girişleri `feed_event`, `note_interest`, `drop_urge`; tüketim `note_spoken` → `discharge`). Olay kaynakları: `watch_react`, `narration`, `inner_monologue.think`, `jealousy_guard.note_preferred_other` / `note_ignored_for_rival` (ADR-057; `note_rivals` artık beslemez), `will.desire` — hepsi `initiative` üzerinden | `initiative.allows_speech`, `voice_gate`, debug `snapshot()` |
| Sessiz kanal `hareket` (beden gezinmesi; ADR-057, 2026-11-21) | `urges` (`SESSIZ_KANALLAR`) | `core/mind/initiative._motion_step` her tick (kaynaklar `core/mind/body_urge`: sıkılma, boş monitör); tüketim `note_moved` (`moved` harcar, `stayed` kısmen, `blocked` harcamaz) | `initiative.allows_motion("roam")` (alıcılık `body_receptivity("hareket")`; varlık sıfırlamaz) → kabuk `roam` op |
| Zemin sahibi (`eray` / `lucy` / `bos`) + canlılık | `urges.floor` | `initiative.floor_input` ← `frontend_bridge.set_floor` / `set_chat_hold(floor=…, turn=…)` ← `mind/dialog_loop` (ses başlayınca `eray`, geçerli söz, cevap bitti, döngü başı ve `finally` → `bos`), `mind/touch_reflex`, `mind/turn_control` | `initiative`, `voice_gate`, `watch_react.is_chat_active` (bayrak açık), `inner_monologue` (düşünme sessizliği) |
| Kendiliğinden söz talebi (jeton) | `urges.try_claim` / `claim_valid` / `release_claim` | yalnız `core/mind/voice_gate.say` (`initiative.claim_floor` / `floor_still_mine` / `release_floor`) | — |

- **Tek kesin kural:** zemin `eray` ya da `lucy` iken hiçbir söz kanalı ateşlenmez, talep alınamaz (sessiz kanal
  `hareket` zemine tabi değildir, talep almaz — `try_claim("hareket")` hata; zemin `eray` iken alıcılığı dinleme
  payıyla düşer). Talep sürerken zemin
  `eray`/`lucy` olursa talep düşer ve söz seslendirilmez; `bos` girdisi süren talebe dokunmaz.
- Lucy'nin sesi hâlâ çalıyorsa (`initiative._lucy_audible`: kayıtlı konuşmacının canlı bayrağı; yoksa 30 sn'den taze
  "speaking" yayını) yeni söz bekler.
- Bırakılmayan talep 180 sn sonra düşer (mühendislik sigortası; system_log uyarısı).
- Sayıların tek yeri `config/persona.yaml` `ic_dunya:`; kod yalnız mühendislik yedeklerini taşır (ADR-044).

### 8.2 Tüketim sonucu

| Sonuç | Ne zaman | Etki |
|---|---|---|
| `spoke` | söz teslim edildi | düzey 0, zemin `bos`'a döner + Lucy'nin sözü canlılığa sayılır |
| `silent` | `[SESSIZ]`, boş, tekrar, bayat, teslim hatası, VLM "sıradan" | düzey × (1 − `kismi_tuketim`), hazır durum biter |
| `blocked` | zemin reddi ("zemin dolu", "söz sırası başkasına geçti") | düzey değişmez, istek hazır kalır |

## 9. İrade — `data/will.json` (2026-11-20; ADR-048)

Lucy'nin isteklerinin tek otoritesi `core/mind/will.py`'dir; dosyayı yalnız bu modül yazar (git dışı; env
`JARVIS_WILL_FILE`; atomik tmp + replace; okuma hatası salt-okur yapmaz, okununca birleştirilir; kayıpla okunan dosya
yedeklenir `data/will.json.*.bak`). Durum: **birim testli** (`tests/will_test.py`, `tests/adim3_final_fixes_test.py`),
**canlıda denenmedi**. Bayrak kapalıyken will motoru çalışmaz; persona `irade:` bölümü ve `[tavir:]` sözleşmesi de
isteme girmez (`soul/persona.identity`).

### 9.1 Kayıt

```json
{"istekler": [{"id": "3f9c1a2b7d", "metin": "birlikte bir belgesel izlemek", "istek_siddeti": 0.7,
               "kaynak": "ic_ses", "durum": "muzakere", "at": 0.0, "soru_id": "…", "soz": "…",
               "eray_cevaplari": [{"tur": "ret", "alinti": "hayır şimdi değil", "ciddi": false, "at": 0.0}],
               "reddedildi": true, "kritik": false, "tavir": "yag_cekme", "tavirlar": [{"tavir": "yag_cekme", "at": 0.0}],
               "teklif": "", "bekleyen_tavir": {}, "ukde": "", "ukde_siddet": 0.0, "ukde_at": 0.0,
               "kapanis": "", "son": 0.0}]}
```

- Şiddet `istek_siddeti · exp(-(şimdi − at) / istek_tau_sn)`; `unutma_esigi` altında istek kapanır. Ukde kendi
  `ukde_tau_sn`'siyle söner. Sayılar `ic_dunya.irade` / `ic_dunya.ozel_ses`.
- Ret bir iç olaydır: `on_answer(ret)` şiddeti `1 - ret_etkisi · güven · (0.5 + yakınlık) · (1 - 0.5 · oyunbazlık)`
  payına indirir (`at` = ret anı). Koşul şiddete dokunmaz. Reddedilmiş / müzakeredeki isteğin `desire` tekrarı
  şiddeti yükseltmez, `at`'i sıfırlamaz, öneriyi beslemez.
- Okuma yolu (`prompt_line`, `describe`, `view`) salt okunurdur: sönmeyi uygulamaz, `pending` çözmez, dosya yazmaz.
  Sönme `open_items` → `decay` ile tick'te (`initiative._feed_desires`) yürür.
- Yaşayan kayıtlar (`acik`, `onerildi`, `ertelendi`, `muzakere`, `ukde`) hep saklanır; kapanmışların yalnız sonuncuları
  (mühendislik sınırı).

### 9.2 Durumlar ve geçişler

| Durum | Anlamı | Giren geçiş (çağıran) |
|---|---|---|
| `acik` | İstek içinde yaşıyor, henüz önerilmedi | `desire` (`inner_monologue.think` → `will.desire_from_tags`); cevapsız öneri (`decay`) |
| `onerildi` | Lucy dile getirdi; `pending` `oneri` sorusu açık | `propose` (`initiative._propose`, söz VoiceGate'ten çıktıktan sonra) |
| `kabul` | Eray kabul etti — **yalnız kayıt**, hiçbir iş başlamaz | `on_answer(kabul)` |
| `ertelendi` | "Şimdi olmaz, sonra"; ret değildir, K1 bağlamaz | `on_answer(erteleme)` |
| `muzakere` | Ret ya da koşul; istek silinmez, Lucy tavır seçer | `on_answer(ret/kosul)`; tavır `choose_stance` (`note_reply` ← `remember_reply`) |
| `vazgecti` | Acil/ciddi retle bırakıldı ya da müzakerede unutma eşiğinin altına söndü | `on_answer` (`ciddi` / `kritik`), `decay` |
| `ukde` | Gönülsüz geçiştirme ya da reddedilmiş pazarlığın hevesi söndü (şiddet `muzakere_esigi` altında, unutma eşiği üstünde; açık üsteleme sorusu yokken); içte kalan istek (kalıcı) | `choose_stance(gecistirme)`, `on_answer(ret)` / `decay` (`_settle_negotiation`; koşulda değil) |
| `sondu` | Kendiliğinden söndü (istek ya da ukde) | `decay` |

- **Ret/kabul yalnız Anlama'dan** (`mind/turn_control._apply_will` → `will.handle_understanding` →
  `Anlam.proposal_answer`, şema v8 `oneri_cevabi`): kime `lucy`, soru kimliği eşleşmeli, güven ≥ `ONERI_MIN_CONF`
  (0.75), alıntı sözde kelime sınırında geçmeli. Aksi halde hiçbir şey değişmez. Kelime yedeği yoktur (ADR-043).
- **K1:** `reddedildi` true iken Eray `away` ise öneri yapılmaz; `may_pursue` yalnız `kabul` ve reddedilmemiş istekte
  true. Eray dönünce yeniden sorulabilir; ret yine bağlar.
- **K2:** teklif `rapport.promise(davranis="teklif")` ile söz olur (varsayılan geçerlilik `bugun`).
- **Etiketler:** `[tavir: yag_cekme|tartisma|diretme|gecistirme]`, `[teklif: …]`, `[istek: 0-1 | metin]` — cevabın en
  sonunda. Ses, panel, konsol, DB ve bellek etiketsiz metni görür; ham metin yalnız `will.note_reply`'a gider. Etiket
  yalnız `muzakere`deki isteğe uygulanır; müzakere henüz açılmadıysa `bekleyen_tavir` olarak 20 sn bekler ve yalnız
  cevaplanan söz duyulduktan SONRA yazıldıysa uygulanır (söz damgası `heard_at`, `mind/turn_control`).
- Açık `oneri` sorusu olan `muzakere` kaydı (Lucy üsteledi, cevap bekliyor) yeniden önerilmez ve öneriyi beslemez.
  `oneri` sorusunun ömrü `ic_dunya.irade.oneri_bekleme_sn` (600 sn).
- Bilinç bloğu: `will.prompt_line()` ("açık isteğin …, Eray reddetti: '…', duygun …") ve `private_voice.prompt_lines()`
  ("Söylemediğin düşüncelerin…", "Ukdelerin…" — ukdeler `will.grudges()`'dan okunur, kopya yok).
- Bilinen boşluklar: ukde duyguya bağlı değil; `kritik` üreticisi yok (ayrılmış); 600 sn'den geç gelen cevap öneriye
  bağlanmaz. *(ADR-050 ile, 2026-11-21: ukde artık burukluk bırakır — `_to_grudge` kuyruğa koyar, `_flush_feelings`
  kilit dışında `AffectEvent("ukde")` → `mood.note_ukde` (`ukde_izi`, §6.1). Tavır `active_stance(now)` ile salt okunur; seçilen tavır
  `will.stance` olayıyla yayınlanır (§6.1a). Mood kilidi altında `will` çağrılmaz.)*

## 10. Step 4 authorities — provenance, moved paths, tool effects, Lucy accounts, absence (2026-11-21; ADR-054; in code, unit-tested; not tried live)

All writes go through the owning module's functions; no other module touches the files. Persistence pattern for every
file below (rapport/will pattern): module lock (`RLock`), atomic write (tmp + `os.replace`), a corrupt file is backed up
to a `.bak` before anything overwrites it (no backup -> no overwrite), a transient read error never makes the process
read-only (the next call retries; entries added meanwhile wait in memory). Test paths come from an env variable resolved
at call time.

| State | Single authority | Writer | Reader | Persistence |
|---|---|---|---|---|
| Provenance box (who asked: `Yetki`; content trail with fingerprints; moved-path overlay; `Box.memo` scope) | `core/turn/provenance.py` (`Box`) | turn start (`begin_turn`), `note_content` / `understood` / `extend` / `note_moved` from the tool runner (`core/brain_exec.py`, `core/task_engine/step_runner.py`); inherited via `handoff`/`restore`/`task_scope` by background tasks, scheduler jobs, recovery turns, parallel pool | `core/redline.red_line` (decision), `core/turn/tool_guard.py` | in memory per turn/task; task-engine missions persist the handoff dict with the mission; never shared across turns |
| Moved-path record (path -> owner, e.g. `eray`) | `core/redline/moved.py` | `provenance.note_moved` only after the tool was dispatched and succeeded; pruned when the path no longer exists (no counters/age limits) | `core/redline/paths.py` via the provenance overlay | `data/moved_paths.json` (env `JARVIS_MOVED_PATHS_FILE`); lock, atomic write, `.bak` on corrupt read |
| Tool-effect cache (tool name + summary -> effect class) | `core/redline/effects.py` | `classify_unknown` (MCP tools; name-only classes are never cached) | `effects.of`, `red_line` | `data/tool_effects.json` (env `JARVIS_TOOL_EFFECTS_FILE`); same pattern |
| Lucy's own accounts (platform, account, domains, processes) | `core/redline/accounts.py` | `accounts.add` | `accounts.matches` from `core/redline/__init__.py` (outbound on her own account is free) | `data/lucy_accounts.json` (env `JARVIS_LUCY_ACCOUNTS_FILE`); same pattern |
| Absence log (what happened while Eray was away; told / not told) | `core/presence/absence.py` | `absence.record` from `core/mind/autonomy.py`, `core/turn/tool_guard.py` (deferred approval), `mind/bg_events.py`; `mark_told` after Lucy reports | consciousness block (return-report section), return report on `presence.changed` returned | `data/absence.json` (env `JARVIS_ABSENCE_FILE`); same pattern, backup `absence.<time>.bak.json`; the one model call uses the `understand` role (`agents.donus`) |

- Decision authority: `red_line` returns a `Karar`; it never writes state itself. `onay` is the only outcome that asks
  Eray; after "yes" the decision is re-taken just before the tool runs (`core/brain_exec._redline_execute`, task engine
  `_tek_kapi`). Flags: `kirmizi_cizgi.v1` (default ON), `kirmizi_cizgi.disa_giden` = `taslak`, `ozerklik.enabled`
  (default OFF, G-SEC).
