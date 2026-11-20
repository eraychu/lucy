# Adım 3 — İrade + İstek Motoru — Uygulama Planı

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Lucy'nin kendiliğinden davranışları sayaçla değil istekle yürüsün; kendi istekleri ve Eray'ın reddine karşı
iradesi olsun. Sabit kotalar, hazır cümleler ve uzunluk sayıları kalksın.

**Architecture:**
- **Mevcut otorite:** `initiative` tick'i tek otorite olarak kalır.
- **Yeni saf modüller** (tek yazarlı, kendi iş parçacığı yok):
  - `core/mind/urges.py`: dürtü durumu ve konuşma zemini.
  - `core/mind/will.py`: Lucy'nin istekleri, müzakere, ukde.
- **Tüketiciler motora bağlanır:** `watch_react`, `inner_monologue`, anlatım, görev sesi.
- **Anlama:** `oneri_cevabi` alanı (şema v7).
- **Bayrak:** `canlilik.v1` varsayılan açık; kapalıyken eski yol çalışır.

**Tech Stack:** Python 3.12 (sistem), mevcut proje modülleri; yeni bağımlılık yok.

**Spec:** `docs/superpowers/specs/2026-11-20-adim3-irade-istek-motoru-design.md`

## Global Constraints
- **ADR-044:** Yeni davranış kotası, en az ara, saatlik tavan, "N kez" sayacı ya da "maks N kelime" YAZILMAZ.
  - Dürtü hızları ve katsayıları yalnız `config/persona.yaml` → `ic_dunya:` altında tek yerde durur ve her gün küçük
    rastgele kayma alır.
  - Mühendislik değerleri (tick periyodu, zaman aşımı, LLM sigortası) serbesttir; yorumla "mühendislik" diye işaretlenir.
- **ADR-043:** Ret, kabul ya da koşul kelime listesiyle okunmaz; yalnız Anlama'dan, kanıt alıntısıyla.
- **Tek kesin kural:** zemin `eray` ya da `lucy` iken yeni kendiliğinden söz başlamaz (test edilir).
- **Tek otorite:**
  - dürtüler → `urges` (yazar: `initiative` tick ve olay girişleri),
  - Lucy'nin istekleri → `will`,
  - ricalar → `rapport`,
  - zemin → `urges.floor`.
- **Kilitli çekirdek:**
  - `mind/dialog_loop.py` (B grubu): tam test yeşil + raporda yazılı canlı kontrol maddeleri.
  - `core/brain*.py` (C grubu): 1600 satır altı (bugün ~1597; yardımcılar `core/turn/lane.py`'ye ya da yeni modüle).
  - Frontend (A grubu) bu adımda değişmez.
- **Kalıcılık:**
  - `data/will.json` (env `JARVIS_WILL_FILE`; testler geçici yol; `.gitignore`'a eklenir).
  - Rapport kalıbı izlenir: kilit, atomik yazım, okuma hatasında salt-okur olmama.
- **Çalışma biçimi:**
  - Testler ağa çıkmaz; `config/settings.py` `.env`'i `override=True` ile yükler, env ondan SONRA yazılır.
  - Commit yok. Write/Edit kullanılır, heredoc yok.
  - `data/browser_profile`, `.venv`, `model`, `logs`, `node_modules`, `backups` listelenmez.
- **Lint:** tavan yükseltilmez (BLE001 tam 700'de: yeni geniş `except` yerine belirli istisna ya da var olanı daralt).

## Review Focus
1. **Bayrak kapalı:** `canlilik.v1` kapalıyken davranış bugünküyle aynı (eski testler yeşil).
2. **Eray konuşurken / Lucy konuşurken:** dürtü ne kadar yüksek olursa olsun söz başlamaz. Zemin bilgisi yarış
   koşulunda bile doğru (iş parçacığı güvenliği).
3. **Anlatım:** "sürekli anlat" → anlatım başlar; "anlatmayı bırak" / "sus" → GERÇEKTEN durur (canlı test 3b davranışı;
   `narration.stop` otoritesi).
4. **Ret okuma:** sözde ret kanıtı yoksa ya da `guven` düşükse istek "ret" sayılmaz. "Kabul" yanlış okunursa Lucy
   istemediği bir işe girişmez (öneri yalnız söz/öneridir, araç çağırmaz).
5. **Ukde ve iç ses:** bilinç bloğunu şişirmez (`prompt.section_cap_chars`); eski kayıtlar doğal söner.

---

### Task 0: Hazırlık — kilitli çekirdek ayrıştırması + görev-sürerken anlama payı

**Neden:** `core/brain.py` 1587/1600 (C korkuluğu = planlı ayrıştırma tetikleyicisi), `mind/dialog_loop.py` 1767 satır;
Adım 3 ikisine de dokunacak. Kapsamlı testte anlama 0.972 (kapı 0.97): görev sürerken iki vaka kaçıyor.

**Files:**
- `core/brain.py` → davranışı birebir koruyan ayrıştırma. Araç döngüsü ve yardımcıları `core/turn/` ya da
  `core/brain_*.py` modüllerine taşınır; hedef `brain.py` ≤ 1300 satır. Vekil/alias YOK, kanonik import; mevcut
  `patch("core.brain.X")` kullanan testler güncellenir.
- `mind/dialog_loop.py` → onay/çıkış/konsol okuyucu ve sesli tur yardımcıları kendi modüllerine (`mind/console_io.py`,
  `mind/voice_turn.py` gibi). B grubu davranışı birebir; hedef ≤ 1300 satır.
- `core/understanding/__init__.py` istemi:
  - görev sürerken "bir saniye bekle / dur bir dakika" = `beklet` (duraklat), `surdur` değil;
  - belirsiz iş adı (birden çok aday) → id'siz `vazgec` + `netlestir`.

  Vakalar `tools/understand_cases.py`'ye eklenir.

- [ ] **Step 1:** Ayrıştırma öncesi, taşınacak her fonksiyon için `ast.dump` karşılaştırma betiği yazılır (Phase C
  yöntemi): taşınan gövdeler birebir aynı.
- [ ] **Step 2:** Taşı. `python tests/run_all.py` yeşil; `python tools/lint.py` yeşil (tavan yükseltme yok).
- [ ] **Step 3:** İstem düzeltmesi + vakalar. `understand_eval --live` iki koşu; ikisinde de doğruluk ≥ 0.975 ve
  tehlikeli 0.

### Task 1: Dürtü motoru ve konuşma zemini (`core/mind/urges.py`)

**Files:**
- Create: `core/mind/urges.py`, `tests/urges_test.py`
- Modify: `config/persona.yaml` (`ic_dunya:` bölümü)

**Interfaces — Produces:**
- `CHANNELS = ("yorum", "seslenme", "ic_ses", "anlatim", "kiskanclik", "oneri")`
- `feed(channel: str, amount: float, reason: str = "", now: float | None = None) -> None`: dürtü kaynağı (an,
  sıkılma, duygu).
- `level(channel: str, now: float | None = None) -> float`: sönmüş anlık düzey.
- `should_fire(channel: str, receptivity: float, dt: float, rng: random.Random | None = None,
  now: float | None = None) -> bool`: `p = 1 - exp(-k * level * receptivity * dt)`. Zemin dolu ise her zaman `False`.
- `discharge(channel: str, outcome: str) -> None`: `"spoke"` harcar; `"silent"` (`[SESSIZ]`) kısmen harcar; `"blocked"`
  harcamaz.
- Zemin:
  - `floor_set(holder: str) -> None` (`"eray"|"lucy"|"bos"`),
  - `floor_note_turn(who: str) -> None`,
  - `floor_state() -> dict` (`holder`, `liveliness`),
  - `floor_blocks(strength: float) -> bool`: zayıf dürtü canlı sohbette bekler, çok güçlü an geçebilir; holder
    `eray`/`lucy` → her zaman bloklar.
- `params() -> dict`: `persona.yaml` `ic_dunya` + günlük kayma. Tohum = tarih; testte `set_seed_for_tests`.
- `reset_for_tests() -> None`, `snapshot() -> dict` (bilinç/teşhis için).
- İş parçacığı güvenliği: modül `RLock`'u.

- [ ] **Step 1: Failing tests** (`tests/urges_test.py`):
  - `birikme_sonme`: `feed` sonra düzey zamanla azalır; iki `feed` toplanır.
  - `tuketim`: `"spoke"` sonrası düzey `"silent"` sonrasından düşük; `"blocked"` değiştirmez.
  - `zemin_kesin_kural`: `floor_set("eray")` ya da `"lucy"` iken çok yüksek düzeyde 10.000 deneme → 0 ateşleme.
  - `zemin_canli_sohbet`: `floor_note_turn` sonrası canlılık yüksek. Zayıf düzey bloklanır, çok güçlü geçebilir;
    canlılık zamanla söner.
  - `istatistik_30dk` (tohumlu, 1 sn adım, 30 dk sahte akış):
    - ateşleme aralıklarının değişim katsayısı > 0.5 (düzensiz) ve en az aralık için sabit taban yok;
    - iki güçlü an art arda → iki ateşleme 30 sn içinde mümkün (en az bir tohumda);
    - sıradan akışta (düşük `feed`) 5 dk boyunca ateşlemesiz pencere var;
    - `receptivity` iki katına çıkınca (rica "daha çok") ateşleme sayısı artar, yarıya inince azalır.
  - `kaynak_denetimi`: `urges.py` içinde `MAX_PER_HOUR`, `min_gap`, `per_hour` geçmez.
- [ ] **Step 2: RED.** `python tests/urges_test.py`
- [ ] **Step 3: Uygula.** `ic_dunya` varsayılanları `persona.yaml`'a. Her kanal için `tau_sn`, `k`, `kismi_tuketim`,
  `zemin_esigi`; değerler makul başlangıç, yorumda "iç dünyanın doğal akışı, kural değil".
- [ ] **Step 4: GREEN.**

### Task 2: `initiative` bağlantısı, alıcılık, zemin girişleri, konuşma yorgunluğu

**Files:**
- Modify: `core/mind/initiative.py`, `core/nervous_system/frontend_bridge.py` (`set_chat_hold` → zemin girişi),
  `soul/mood.py` (`note_spoken` + `LUCY_SPOKE` aboneliği; `on_lucy_reply` yorgunluk/küslük bağı ayrılır),
  `core/config.py` (`canlilik.v1`, varsayılan `True`), `mind/dialog_loop.py` (B: `set_chat_hold(N)` çağrıları zemine),
  `mind/touch_reflex.py`, `core/watch_react.py` (yalnız `chat_until` kaldırma)
- Test: `tests/initiative_urges_test.py`

**Interfaces:**
- Consumes: Task 1 API.
- Produces:
  - `initiative.receptivity(intent: str, ctx: Context | None = None) -> float`. Eray'ın dikkat olasılığı: varlık
    (`away` → 0 sesli), etkinlik, son etkileşim, `rapport.tilt`, `speech_fatigue`. Sabit `INTERRUPTIBILITY` tablosu
    yalnız bayrak kapalı yolda kalır.
  - `initiative.allows_speech(intent, ctx)`: bayrak açıkken `urges.should_fire(kanal, receptivity, dt)` + zemin.
  - `initiative.note_spoken(channel, outcome)` → `urges.discharge` + `mood.note_spoken`.

- [ ] **Step 1: Failing tests:**
  - bayrak açık, Eray konuşuyor (`floor eray`) → `allows_speech` hiç True değil;
  - `away` → sesli söz yok;
  - "daha çok yorum" ricası → `receptivity("watch")` artar;
  - bayrak kapalı → eski `allows_speech` sonuçları aynı (mevcut testler);
  - `LUCY_SPOKE` olayı `speech_fatigue`'yu artırır; Lucy'nin cevabı küslük sayacını düşürmez (eski bağ kalktı).
- [ ] **Step 2–4: RED, uygula, GREEN** + `python tests/run_all.py`.

### Task 3: Tüketicileri motora taşı

**Files:**
- Modify: `core/watch_react.py` (bayrak açık yolda `STYLES` sırası ve kotalar kullanılmaz; Ekran Durumu olayı → yorum
  dürtüsü; ateşleyince model söz ya da `[SESSIZ]`; tavrı modelin anlık durumu seçer; söz `VoiceGate`'ten)
- Modify: `core/inner_monologue.py` (bayrak açık: `MIN_GAP_SEC`/`MAX_PER_HOUR`/izleme sonrası blok yok; "düşün" ile
  "söyle" ayrı; düşünce özel iç sese yazılır, söz yalnız `ic_ses` ateşlenince)
- Modify: `core/narration.py`, `core/brain_exec.py` (anlatım zamanlayıcı işi bayrak açık yolda kurulmaz; anlatım dürtüsü
  Ekran Durumu sürüm değişimiyle; "sürekli anlat" ricası → rapport `anlatim` `artir`; `narration.stop` otoritesi
  korunur; söz `VoiceGate`'ten)
- Modify: `core/task_engine/voice.py` (`speak_gap_sec` bayrak açıkta kullanılmaz; kilometre taşı = olay)
- Create: `core/mind/private_voice.py`
  - `note_thought(text, kind="dusunce"|"ukde", strength)`,
  - `recent(limit)`,
  - doğal sönme,
  - `prompt_lines()`.
- Modify: `core/nervous_system/consciousness.py`: "Söylemediğin düşüncelerin" ve "Ukdelerin" satırları; bölüm sınırı.
- Test: `tests/consumers_urges_test.py`

- [ ] **Step 1: Failing tests:**
  - bayrak açık: art arda iki güçlü ekran olayı → iki yorum mümkün (sahte LLM);
  - yorum `[SESSIZ]` → kısmi tüketim;
  - "sürekli anlat" → anlatım dürtüsü beslenir; `narration.stop` → anlatım hemen durur ve dürtü beslenmez;
  - iç ses düşüncesi söylenmeden `private_voice`'a yazılır;
  - kaynak denetimi: bayrak açık yolda `react_min_gap_sec`, `STYLES[`, `MAX_PER_HOUR`, `speak_gap_sec` kullanılmaz;
  - bayrak kapalı → eski testler yeşil.
- [ ] **Step 2–4.** + `python tests/run_all.py` + lint.

### Task 4: Yapaylık temizliği

**Files:**
- Modify: `core/live_voice.py`:
  - istemdeki hazır ünlemler kalkar,
  - `_GROUPS` önceden üretilmiş cümle havuzu kalkar,
  - "maks 7/9 kelime" kalkar,
  - uzunluğu Lucy seçer,
  - `max_tokens` yalnız kaçak koruması.
- Modify: `config/persona.yaml`: "en fazla 1-3 / 2-3 / 2 cümle" sayıları üslup tarifine döner; `sulk_turns` bu adımda
  DEĞİŞMEZ (C3).
- Modify: `soul/jealousy_guard.py`: `_AI_LINES` kalkar; söz modelden, kıskançlık dürtüsü kanalı `kiskanclik`;
  60/300 sn zamanlayıcılar bayrak açıkta dürtüye döner.
- Modify: `soul/veto_gate.py`: hazır cümleler kalkar; söz modelden.
- Remove: ölü `core/fast_reflex.py` yolu. Önce kullananları grep'le; `_APPS` gibi canlı parça gerçek kaynağına
  (`core/understanding/turn.py`) taşınır.
- Test: `tests/artificiality_test.py`: kaynak denetimi + davranış (sahte LLM ile canlı tepki hazır cümle döndürmez).

- [ ] **Step 1–4** + `first_audio` gecikmesi için mevcut ölçüm testi yeşil + `python tests/run_all.py`.

### Task 5: İrade — istekler, öneri, ret → müzakere, ukde

**Files:**
- Create: `core/mind/will.py`, `tests/will_test.py`
- Modify: `core/understanding/schema.py` (v7: `OneriCevabi{tur, alinti, guven}`; `tur ∈ {kabul, ret, kosul, erteleme,
  ilgisiz}`; alıntı kelime sınırında doğrulanır; yoksa ya da `guven` < eşik ise `None`)
- Modify: `core/understanding/__init__.py` (SYSTEM istemi: Lucy'nin açık önerisi bağlamda `bekleyen` olarak verilir;
  alan tarifi)
- Modify: `core/understanding/context.py` (açık öneri bağlama)
- Modify: `core/mind/pending.py` (tür `oneri`)
- Modify: `core/inner_monologue.py` (yapısal çıktıda isteğe bağlı `istek: {metin, siddet}` → `will.desire`)
- Modify: `core/nervous_system/consciousness.py` (açık istek / müzakere / ukde satırı)
- Modify: `config/persona.yaml`:
  - dört tavrın tarifi,
  - "sayaç yok; şiddetin, duygun ve Eray hakkındaki izlenimlerin belirler",
  - acil ya da kritikte inat yok,
  - K2 teklif kuralı.
- Modify: `mind/dialog_loop.py` (B: Eray'ın cevabı `oneri_cevabi` taşıyorsa `will.on_answer`)
- Modify: `tools/understand_cases.py` (öneri cevabı vakaları: kabul/ret/koşul/erteleme/ilgisiz, kibar ret "şimdi olmaz
  ama sonra bakarız", alaycı kabul vb.; yeni kapı `yanlis_kabul = 0`)

**Interfaces — Produces (`will`):**
- `desire(metin: str, siddet: float, kaynak: str) -> dict`
- `propose(id) -> dict` (`pending` `oneri` açar)
- `on_answer(id, cevap: OneriCevabi) -> str` (yeni durum)
- `choose_stance(id, tavir: str) -> None` (`tavir ∈ {yag_cekme, tartisma, diretme, gecistirme}`; geçiştirme → ukde →
  `private_voice`)
- `open_items() -> list`, `prompt_line() -> str`
- `decay(now)`: doğal sönme; kalıcı dosya.
- **K1:** Ret, Eray `away` iken de bağlar.
- **K2:** Teklif `rapport`'a söz olarak yazılır.

- [ ] **Step 1: Failing tests:**
  - durum geçişleri, sönme, ret silmez, ukde oluşur;
  - K1 (`away` iken reddedilen istek önerilemez ya da yürütülemez);
  - acil/kritik → müzakere açılmaz;
  - şema v7 ayrıştırma: kanıtsız ret → `None`; kelime sınırı: "olur" ≠ "olursa";
  - `pending` `oneri` kapanışı.
- [ ] **Step 2–4.** Ardından `PYTHONIOENCODING=utf-8 python -m tools.understand_eval --live`. Kapı: doğruluk ≥ 0.97,
  `yanlis_kabul` 0, tehlikeli 0.

### Task 6: Belgeler
- ADR-048 (irade + istek motoru + konuşma zemini; K1/K2 Claude kararları; bayrak; kalan sayılar).
- `ARCHITECTURE.md` envanter satırları.
- `MODULE_MAP.md` (`urges`, `will`, `private_voice`).
- `DEVELOPMENT_ROADMAP.md` (3. adım kodda ✅, canlı test bekliyor).
- `AI_HANDOFF.md` (oturum kaydı + B grubu canlı maddeleri + sıradaki: C3–C6).
- `.gitignore` (`data/will.json`).
- Test yok (belge).
