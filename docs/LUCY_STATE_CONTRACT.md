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

### 6.1a Olaylar (EventBus, sürümlü sözleşme v1)

| Konu | Yük |
|---|---|
| `affect.changed` | `{v: 1, kind, cause, effect}` — her değerlendirmede (dokunma, söz, yokluk) |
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
