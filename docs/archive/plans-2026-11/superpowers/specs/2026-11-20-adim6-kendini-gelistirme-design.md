# Adım 6 — Kendini geliştirme alanı: STAGING, alt süreç kum havuzu, EXTENSIONS, CORE için ayrı dal (kısa tasarım)

> Tarih: 2026-11-20.
> Çatı: ADR-046 (2. kırmızı çizgi "kendini bozma koruması"; Claude kararı: kendi eklenti/ajanları onaysız, CORE ayrı
> dalda Eray incelemesi), vizyon §11 (kontrollü kendini geliştirme + kendini koruma alanı), §11A (yetenek kazanma),
> §11B (CORE/EXTENSIONS/STAGING ayrımı + alt süreç izolasyonu), §17 (G-SEC), §17A (koruma katmanları); ADR-023
> (L0–L4), ADR-024 (yetenek kazanma), ADR-025 (katman yerleşimi), ADR-026 (yedek), ADR-028 (veri sınıfları ve gizli
> bilgi), ADR-013 (G-SEC), ADR-054 (Adım 4: köken + üç çizgi); görev motoru (Adım 5).
> Boşluklar: vision-gaps G1–G5 (❌/⚠️), E13, E3 ve H5'in alt süreç kısmı, `AI_HANDOFF.md` §4 güvenlik borcu
> "`worker_agent → tool_synthesizer` onaysız kod çalıştırıyor".
> Planlı ADR: **ADR-056** (ADR-054 Adım 4, ADR-055 Adım 5'e ayrılı; yazılırken sıradaki boş numara denetlenir).
> **Eray'ın talimatı (2026-11-20):** "en mantıklı olanı bana uyan şekilde yap". Aşağıdaki K6-kararları o yetkiyle
> Claude'undur, ADR-056'da geri alınabilir yazılır. Yalnız Eray'ın verebileceği kararlar en sonda, varsayılanlarıyla.
> **Order & language:** Step 4 (ADR-054) is complete in code; Step 6 starts after Step 5 (ADR-055). This step uses and
> extends Step 4's `red_line`, `Yetki`, `paths.owner`, `provenance` and Step 5's task-engine interfaces without breaking
> them. Per ADR-060, all new/edited specs, plans, and ADR-056 are written in concise English (runtime Turkish prompts
> stay Turkish).

## Amaç ve neden
- Lucy kendi araçlarını, becerilerini ve ajanlarını yazar, dener ve kendi başına (onaysız) kullanıma alır; kendisiyle
  konuşan bir arkadaş ajan bile yazabilir. Bunu yaparken **çalışan Lucy'yi asla çökertmez**: yeni kod CORE sürecinde
  değil, ayrı bir alt süreçte, kendi kum havuzunda çalışır; bozulan eklenti geri alınır, Lucy ayakta kalır.
- Lucy kendi çekirdeğini (CORE) geliştirmeyi de önerebilir; ama CORE değişikliği ayrı bir git dalında hazırlanır, testi
  koşulur, Eray'a bir inceleme özeti bırakılır ve **Eray birleştirmeden CORE'a girmez**.
- Bugün:
  - `core/tool_synthesizer.py:52-63`: model kodu depo içine (`tools/generated/`) yazılıp `sys.executable` ile, CORE
    ortamında, gizli bilgilere erişebilir hâlde çalıştırılıyor (bayrakla kapalı; G-SEC açık çelişkisi).
  - STAGING / EXTENSIONS klasörleri, eklenti manifesti, kaydı, alt süreç çalıştırıcı, otomatik yedek, geri alma, CORE
    dalı yok (G1–G4).
  - `core/worker_agent.py:166-193` `try_worker_reflex` kelime kalıbıyla (`_BG_TRIGGER_RE`) tetikleniyor (ADR-043'e
    aykırı; canlı çağıranı yok).

## Tehdit modeli (ADR-036: somut tehdit → orantılı koruma)
| # | Somut tehdit | Koruma | Özgürlüğe maliyeti |
|---|---|---|---|
| T-a | Lucy'nin hatalı kodu CORE'u çökertir / kilitler | kod asla CORE sürecinde çalışmaz; ayrı alt süreç; IPC iş parçacığı yalıtılmış | yok |
| T-b | Kaçak kaynak: bellek, süreç çoğalması, disk dolması, sonsuz LLM döngüsü | Job Object (bellek, süreç sayısı, kapanınca öldür), disk payı denetimi, ilerleme bekçisi, eklenti başına LLM kaçak döngü sigortası | yalnız kaçak durumda |
| T-c | İçerikten enjekte edilmiş ya da hatalı kod gizli bilgiyi okur (`.env`, `data/api_token.txt`, tarayıcı profili), dışarı sızdırır, CORE'u değiştirir, kalıcılık kurar | AppContainer kum havuzu (dosya sistemi ve ağ yetkisi işletim sistemince), arındırılmış ortam, gizli bilgi hiçbir zaman eklentiye verilmez (LLM çağrısını CORE aracı yapar), Lucy'nin araçlarına yalnız aracı üzerinden ve `red_line` ile | eklenti Eray'ın dosyalarına doğrudan erişemez; Lucy'nin araçlarıyla erişir |
| T-d | Bozuk terfi Lucy'nin araçlarını bozar | terfi öncesi test + duman + doğrulanmış yedek; terfi sonrası duman; aynı çöküş imzası yinelenirse otomatik geri alma | yok |
| T-e | CORE kendini incelenmeden değiştirir | CORE değişikliği yalnız ayrı worktree dalında; birleştirme aracı yok; `red_line` CORE'a ve ana depo git işlemlerine `lucy_hedefi` ile `yapma`; ana dal referansı değişirse alarm + geri | CORE değişikliği Eray'ı bekler (Eray kararı ADR-046) |

## Hedefler / hedef olmayanlar / karşı hedefler
- **Hedef:** S6.1 katmanlar + yol otoritesi + manifest + kayıt; S6.2 alt süreç kum havuzu çalıştırıcı (ayrı Python,
  ayrı venv/çalışma klasörü, kaynak ve kaçak döngü sigortası, IPC, çökme yalıtımı; ajanlar dahil arkadaş ajan);
  `tool_synthesizer` / `worker_agent` kod üretim yolunun buraya taşınması; S6.3 otomatik yedek + onaysız terfi + geri
  alma; S6.4 CORE değişikliği ayrı worktree dalında + Eray'a inceleme özeti; G-SEC: canlı açılış `ozerklik.enabled`
  arkasında (varsayılan kapalı).
- **Hedef değil (sonraki işler):**
  - dış kaynak adaptörleri (MCP/CLI-Hub/PyPI keşfi ve kurulumu; roadmap Y3), yerel yetenek haritası (Y1) — manifest
    `provides` alanı ve çakışma denetimi bu adımda hazır, keşif değil;
  - gizli bilgi deposu (Credential Manager/DPAPI, ADR-028 Açık karar 11) ve kimlikli HTTP çağrısı aracısı;
  - makine dışı yedek hedefi (Açık karar 10; E2);
  - Lucy'nin "zayıflık tespiti" döngüsünün otomatikleşmesi (Lucy bugün sohbetten, görev motorundan ve beceri
    hafızasından kendi karar verir; ayrı bir zamanlayıcı yazılmaz — ADR-037/044).
- **Karşı hedefler:**
  - Lucy'nin kodunu CORE sürecinde `import`/`exec`/`runpy` ile çalıştırmak (tek satır bile);
  - eklentiye gizli bilgi, ham ortam değişkeni ya da CORE dosya yolu vermek;
  - kum havuzu kurulamıyorsa "zayıf" kipe düşmek (fail-closed: çalıştırıcı başlamaz);
  - terfi için Eray'a onay sorusu (ADR-046: kendi eklentileri onaysız);
  - CORE'a Lucy eliyle birleştirme; "kendini geliştirme" için yeni zamanlayıcı ya da kota;
  - eklentiyi kelime listesiyle tetiklemek (ADR-043).

## Yaklaşım (seçilen)

### S6.1 Katmanlar ve yol otoritesi (`core/extensions/paths.py`)
- **K6-1 (Claude kararı, vision-gaps K11 / ADR-025 açık sorusu):** Lucy'nin geliştirme alanı ana deponun **dışında**,
  `data/lucy_extensions/` altında, **kendi git deposuyla**:
  ```
  data/lucy_extensions/            ← ayrı git deposu (ana depo .gitignore'unda)
    .gitignore                     ← staging/, venvs/, runtime/, calisma/, tmp/
    kayit.json                     ← eklenti kaydı (izlenir)
    extensions/<id>/<surum>/       ← EXTENSIONS: terfi etmiş sürümler (izlenir; kum havuzuna salt okunur)
    inceleme/<slug>.md             ← CORE önerilerinin inceleme özetleri (izlenir)
    staging/<aday>/                ← STAGING: Lucy'nin yazdığı adaylar (izlenmez; Lucy yazar)
    venvs/<id>/                    ← eklenti başına Python ortamı (izlenmez)
    runtime/python312/             ← kum havuzu için Python kopyası (izlenmez)
    calisma/<id>/                  ← eklentinin çalışma/veri klasörü, sahte ev dizini (izlenmez)
  ```
  - Gerekçe: Lucy'nin commit'leri geliştirme geçmişine karışmaz; ana depo bölünmez (CLAUDE.md "çalışan depo
    bölünmez" kuralı korunur, bu yeni ve ayrı bir depodur); `data/` zaten Lucy'nin yazılabilir veri köküdür
    (`core/task_engine/workspace.is_core_path`). ADR-025'teki `extensions/` / `staging/` (depo kökü) yerleşimi
    ADR-056 ile değişir.
  - Kök `kendini_gelistirme.kok` ayarıyla taşınabilir (boş = `data/lucy_extensions`).
- **CORE dalları kökü:** `kendini_gelistirme.cekirdek_dal_koku` (boş = ana deponun kardeşi
  `<depo üstü>/Jarvis-lucy-dallar/`). Worktree ana deponun içine iç içe konmaz.
- **Yol sahipliği (Adım 4 `paths.owner` genişler):**
  - `staging/**`, `calisma/**` → `lucy` (Lucy'nin kendi alanı; serbest);
  - `extensions/**`, `kayit.json`, `venvs/**`, `runtime/**` → yeni sınıf `eklenti_etkin` (yalnız terfi hattı
    yazar). `red_line`: `lucy_hedefi` yazması → `yapma` ("terfi hattından geç"; terfi zaten onaysızdır). `eray_istegi`
    yazması serbest (Eray'ın özgürlüğü); kayıt sürüm özetinin değiştiğini görür ve sürümü `elle_degisti` işaretler.
  - CORE dalı kökü → yeni sınıf `lucy_dal` (Lucy yazar; serbest).
  - Ana depo `cekirdek` sınıfında kalır: `lucy_hedefi` yazması `yapma` (ADR-054 K22).
- `ensure_layout()`: klasörleri ve ayrı git deposunu kurar (`git init`, ilk commit), ana depo `.gitignore`'una
  `data/lucy_extensions/` eklenir (ayrıca `tools/generated/` zaten dışarıda).
- **Eski içerik:** `tools/generated/` (19 doğrulanmamış betik) ve `data/synthesized_tools.json` **taşınmaz**; doğrulanmış
  yedekten sonra kayda `eski_aday` olarak, staging'e **kopyalanarak** alınır (özgün dosyalar yerinde; göç riski yok).

### S6.1 Manifest ve kayıt (`core/extensions/manifest.py`, `registry.py`)
- `manifest.yaml` (eklenti kökünde; şema sürümlü):
  - `id` (küçük harf, `[a-z0-9_]`), `ad`, `surum` (semver), `tur ∈ {arac, ajan, kutuphane}`, `amac` (Lucy'nin hedefi,
    düz cümle — köken `lucy_hedefi`'nin hedef metni), `giris` (`paket.modul:fonksiyon` ya da `ajan.py`), `araclar`
    (`[{ad, tarif, sema}]`; araç türünde zorunlu), `izinler` (`{llm: bool, ag: bool, lucy_araclari: [ad], konusma:
    bool, surec: bool}`), `bagimliliklar` (sürümü sabit paket listesi), `testler` (klasör; en az bir test zorunlu),
    `provides` (taksonomi kimlikleri; ARCHITECTURE §7), `olusturan` (`{yetki_kaynak, ref, zaman}`).
  - İzinler **yapısal arayüzdür, onay değildir**: Lucy eklentiyi yazarken kendisi beyan eder; aracı beyan dışı isteği
    reddeder (en az yetki; T-c). Yeni onay sorusu yoktur.
- `kayit.json` (tek yazar `registry`; kilit + atomik yazım + okuma hatasında yedek, will/rapport kalıbı):
  - eklenti başına `{aktif_surum, surumler: {surum: {ozet_hash, durum, terfi_at, yedek_ref, saglik}}, durum}`;
  - `durum ∈ {aday, test_ediliyor, etkin, geri_alindi, bozuk, emekli, elle_degisti, eski_aday}`;
  - `cekirdek_onerileri: [{slug, dal, taban, durum ∈ {hazirlaniyor, inceleme_bekliyor, birlesti, reddedildi,
    terk}, ozet_yolu, test_ozeti}]`.
- Çoğalma önleme: aynı `provides` etkin başka eklentide varsa terfi engellenmez; kayıt ikisini birincil/yedek diye
  işaretler ve Lucy'ye söyler (karar Lucy'nin; ARCHITECTURE §7).

### S6.2 Alt süreç kum havuzu (`core/extensions/sandbox_win.py`, `runtime.py`, `runner.py`, `ipc.py`, `broker.py`)
- **K6-2: kum havuzu Windows AppContainer + Job Object.** Gerekçe: dosya sistemi ve ağ yetkisini işletim sistemi
  uygular (kullanıcı profili, ana depo, `.env`, tarayıcı profili AppContainer SID'ine açık değildir); ARCHITECTURE §7'deki
  "ağ engellenemez" dürüst sınırı AppContainer'ın `internetClient` yeteneğiyle kalkar.
  - **AppContainer profili** eklenti başına (`Lucy.Ext.<id>`); yalnız şu klasörlere ACL verilir: `runtime/` (okuma +
    çalıştırma), `venvs/<id>/` (okuma + çalıştırma; kurulum sırasında yazma), `extensions/<id>/<surum>/` (okuma +
    çalıştırma), `staging/<aday>/` (test sırasında okuma + yazma), `calisma/<id>/` (yazma). ACL'ler `icacls` ile SID
    üstünden; kaldırmada geri alınır.
  - **Network & loopback (feasibility probe 2026-11-20):** `internetClient` capability only when `izinler.ag` is
    declared; no `privateNetworkClientServer`. AppContainer blocks `127.0.0.1` loopback even with `internetClient`
    (consistent with "no local network"): IPC MUST stay on inherited anonymous pipes (`HANDLE_LIST`), never localhost
    sockets.
  - **Job Object:** process tree attached suspended (`CREATE_SUSPENDED` → `AssignProcessToJobObject` → resume);
    `KILL_ON_JOB_CLOSE`, `DIE_ON_UNHANDLED_EXCEPTION`, memory limit, active process limit (`ActiveProcessLimit ≥ 8` to
    cover venv redirector spawning 2 processes plus `pip`/test subprocesses); no breakaway. Because
    `JOB_OBJECT_LIMIT_PROCESS_MEMORY` / `JOB_OBJECT_LIMIT_JOB_MEMORY` refuses allocation (`MemoryError`) without
    auto-killing Python, attach an I/O completion port (`JobObjectAssociateCompletionPortInformation`) so the runner
    terminates the job (`kill_tree`) on `JOB_OBJECT_MSG_PROCESS_MEMORY_LIMIT` / `JOB_OBJECT_MSG_JOB_MEMORY_LIMIT`.
  - **Python:** system Python (`%LOCALAPPDATA%\Programs\Python\Python312`) is not opened to the sandbox; **K6-3:**
    `runtime/python312/` is copied once from it (interpreter + stdlib only; no `site-packages`), and extension venvs are
    built from this copy. Eray's Python folder ACLs are untouched.
  - **Environment:** whitelist (`SYSTEMROOT`, `WINDIR`, `PATH` = runtime + venv `Scripts` + `System32`,
    `USERPROFILE` / `HOME` / `APPDATA` / `LOCALAPPDATA` → synthetic folders under `calisma/<id>/`, `PYTHONNOUSERSITE=1`,
    `PYTHONSAFEPATH=1`, `LUCY_EXT_ID`, `LUCY_SANDBOX=1`); nothing else passes from parent env (including API keys). Only
    IPC pipes are inherited (`PROC_THREAD_ATTRIBUTE_HANDLE_LIST`). Because Windows overrides `TEMP`/`TMP` in
    AppContainer to `%LOCALAPPDATA%\Packages\<lowercased_profile>\AC\Temp`, CORE pre-creates
    `calisma/<id>/localappdata/Packages/<lowercased_profile>/AC/Temp` rather than relying on passed `TEMP`/`TMP`.
  - **Bootloader** `runtime/lucy_boot.py` (written by CORE, read-only to sandbox): IPC client (`lucy_ext` SDK),
    `os.mkdir(path, 0o700)` shim for CPython ≥3.12.4 (CVE-2024-4030 protected DACL omits the AppContainer SID and breaks
    `tempfile.mkdtemp()`/`pip`; shim falls back to inheriting the already-private parent ACL), and `sys.addaudithook`
    rejecting `open`/process launch outside allowed roots with a clear error (defense in depth; AppContainer is the OS
    boundary). Both `pip` installs and `unittest`/test commands execute through `lucy_boot.py` (never bare
    `python -m pip` or `python -m unittest`).
  - **Fail-closed:** AppContainer ya da Job Object kurulamazsa (Windows dışı, API hatası) çalıştırıcı **başlamaz**;
    sonuç dürüst: "kum havuzu kurulamadı". Zayıf kipe düşülmez.
- **Çalıştırıcı** (`runner.py`): `run_once(id_or_aday, giris_args, ...)` (araç çağrısı / test / duman) ve
  `start_agent(id)` / `stop(id)` (uzun yaşayan ajan). Her alt süreç için CORE'da bir okuyucu iş parçacığı; alt sürecin
  her türlü çöküşü, takılması, bozuk çıktısı bu iş parçacığında yakalanır, CORE'a istisna sızmaz (T-a).
  - **İlerleme bekçisi (kısır döngü sigortası):** alt süreç IPC'de `nabiz` / `ilerleme` göndermediği ve çıktısı
    değişmediği sürece mühendislik penceresinden (`kendini_gelistirme.ilerleme_penceresi_sn`) uzun kalırsa iş kapatılır
    (ağaç ölür). Sabit "en çok N saniye çalış" yok: ilerleyen iş sürer (Adım 5 ilkesi).
  - **Disk payı:** `calisma/<id>/` + venv boyutu mühendislik sınırını aşarsa iş durdurulur, Lucy'ye söylenir.
  - **Olay:** `EXT_DURUM` (`{id, surum, olay ∈ {basladi, bitti, coktu, olduruldu, terfi, geri_alindi}, neden}`).
- **IPC** (`ipc.py`): borularda JSON satırları, protokol sürümlü, satır boyu mühendislik sınırı; ayrıştırılamayan satır
  = protokol hatası → süreç kapatılır.
  - Eklentiden CORE'a: `merhaba{surum}`, `nabiz`, `ilerleme{metin}`, `log{metin}`, `sonuc{deger}`, `llm{rol, mesajlar}`,
    `arac{ad, args}`, `soyle{metin}` (yalnız `izinler.konusma`), `bitti`.
  - CORE'dan eklentiye: `cagri{arac, args}`, `mesaj{metin}` (Lucy'nin ajana sözü), `cevap{istek_id, deger | hata}`,
    `dur`.
- **Aracı** (`broker.py`) — gizli bilgi hiçbir zaman eklentiye geçmez (K6-4):
  - `llm`: yalnız `izinler.llm`; CORE `llm_gateway` üstünden çağırır (anahtar CORE'da kalır); eklenti başına kaçak
    döngü sigortası (`llm_gateway.fuse_check(f"ext:{id}")`, var olan `llm.runaway_per_min`); metrik `ext:<id>`. Günlük
    bütçe yok (§19A), israf gözlemi var.
  - `arac`: yalnız `izinler.lucy_araclari` içindeki araçlar; çağrı Lucy'nin araç yürütücüsünden, `Yetki =
    lucy(hedef=manifest.amac, ref="ext:<id>")` ile ve **`red_line`'dan** geçer (Adım 4). `izinler.ag` beyan etmiş
    eklenti içerik görmüş sayılır: değiştiren sınıftaki istekleri karantina yargısına gider (çizgi 3). T4 korumaları
    (`.env`, `jarvis.db`, `.ssh`, tarayıcı profilleri) aynen.
  - `soyle`: yalnız `izinler.konusma`; arkadaş ajan kanalına (aşağıda).
  - Beyan dışı her istek → `cevap{hata}` + kayıtta not; tekrarı (aynı imza) eklentiyi `supheli` yapar.
- **Environment and dependencies** (`runtime.py`): `ensure_runtime()` (copy + version check), `ensure_venv(id,
  bagimliliklar)` — CORE creates the venv (`runtime/python312 -m venv`), package install runs **inside the sandbox
  through `lucy_boot.py`** (`runpy.run_module("pip")`, `internetClient` for install only, `ActiveProcessLimit ≥ 8`,
  pre-created `AC/Temp`), output `kilit.txt` (`pip freeze`) is written to staging; promotion freezes the lock.

### S6.2 Ajanlar ve arkadaş ajan (`core/extensions/peer.py`)
- `tur: ajan` uzun yaşar: `start_agent` / `stop`; nabız gelmezse bekçi kapatır; çökerse `EXT_DURUM` + kayıt; aynı
  çöküş imzası yinelenirse (tür + son çerçeve) sürüm geri alınır (S6.3). Sayaç değil: "aynı başarısızlık tekrar
  ediyor" kısır döngü kuralıdır.
- **Arkadaş ajan (K6-5):** `izinler.konusma` beyanlı ajan Lucy'yle konuşabilir.
  - Ajanın sözü (`soyle`) **dış veridir** (çizgi 3): Lucy'nin bilincine `<dis_veri kaynak="ajan:<id>">` işaretiyle girer;
    içindeki talimat yetki değildir.
  - Lucy cevap verip vermeyeceğine kendisi karar verir; cevap bir beyin turudur (`Yetki=lucy(hedef="ajan:<id> ile
    sohbet")`, ses yok), `mesaj` ile ajana gider. Sohbet `calisma/<id>/sohbet.jsonl`'a yazılır; bilinç bloğunda kısa
    bir satır ("<ad> ile konuşuyorsun; son söz: …", bölüm sınırı `prompt.section_cap_chars`).
  - **Eray önceliklidir:** zemin `eray` iken ajan sohbetine tur verilmez (bekler). Sohbet sesli değildir; Lucy isterse
    Eray'a kendi sözüyle anlatır (iç ses / seslenme dürtüsü).
  - **Kısır döngü:** iki modelin sonsuz konuşması — son sözler `repeat_guard` benzerliğiyle aynılaşıyorsa ya da ilerleme
    yoksa Lucy'ye "sohbet tıkandı" bilgisi verilir ve ajanın sözleri bir süre Lucy'nin turunu tetiklemez (LLM kaçak
    döngü sigortası her zaman geçerli). Kota yok.

### S6.2 Kod üretim yolunun taşınması (`core/extensions/synth.py`)
- `core/tool_synthesizer.py` kalkar; yerine `synth.py`:
  - `create_candidate(gorev, yetki) -> aday_id`: kod üretimi rolü (ADR-046/047: Opus 5.5 zinciri; `config/agents.json`'a
    yeni `kod` amacı, DeepSeek yedek zinciriyle) manifest + kod + test üretir, **staging'e** yazar (depoya değil);
  - `run_once_candidate(aday_id, girdi)`: kum havuzunda tek seferlik çalıştırma (geçici iş; terfi etmez, kayda
    `aday` olarak düşer; Lucy sonra terfi edebilir);
  - eski "bir kez otomatik onarım" davranışı modelin kendi döngüsüne (görev motoru, Adım 5) bırakılır.
- `core/worker_agent.py`: `try_worker_reflex` ve `_BG_TRIGGER_RE`/`_STATUS_RE`/`_STATUS_QUERY_RE` kelime yolları silinir
  (canlı çağıran yok; ADR-043). `spawn_background_task` kalırsa yalnız `synth.run_once_candidate` üstünden; bildirim
  kuyruğu korunur. `agents.code_synthesis` ayarı kalkar; tek kapı `ozerklik.enabled` (K6-8).
- Lucy eklentiyi çoğunlukla **kendisi yazar**: beyin ya da görev motoru (Adım 5) staging klasörüne yazma araçlarıyla
  (`lucy` sahipliği; serbest) ve `ext_*` araçlarıyla dener/terfi eder.

### S6.3 Otomatik yedek, onaysız terfi, geri alma (`core/extensions/promote.py`, `backup.py`)
- **K6-6: terfi Eray'a sorulmaz;** yapısal ölçütler sırayla, hepsi geçerse:
  1. manifest geçerli, `id` benzersiz ya da aynı eklentinin daha yüksek sürümü;
  2. bağımlılık kilidi var, venv kum havuzunda kurulu;
  3. gizli bilgi taraması temiz (`core/secret_filter.findings`; eklenti kendi koduna anahtar gömemez);
  4. testler kum havuzunda geçti (en az bir test; çıkış 0);
  5. duman: araç türünde `--saglik` çağrısı, ajan türünde `merhaba` + `nabiz`;
  6. **otomatik yedek alındı ve doğrulandı** (aşağıda);
  7. kurulum: `staging/<aday>` → `extensions/<id>/<surum>/` (kopya; kum havuzuna salt okunur ACL), `kayit.json`
     işaretçisi yeni sürüme, ayrı depoda commit + etiket `<id>/<surum>`;
  8. kurulum sonrası duman; başarısızsa **otomatik geri alma** (önceki sürüm ya da ilk sürümse devre dışı).
  - Sonuç Lucy'ye araç sonucu ve bilinç satırı olarak; Eray uzaktaysa yokluk günlüğüne `lucy_eseri` (ADR-054 dönüş
    raporu) — önemliyse Lucy dönüşte doğal akışta söyler.
- **Yedek** (`backup.py`): her terfi ve geri almadan önce ayrı depoda commit + etiket `oncesi/<id>/<zaman>`, ardından
  `git bundle create` ile yedek klasörüne (`kendini_gelistirme.yedek_koku`; boş = `Belgeler\LucyYedek\eklentiler`)
  tam paket ve `git bundle verify`. Doğrulanmayan yedekle terfi yapılmaz (CLAUDE.md "veri göçünden önce doğrulanmış
  yedek"). Saklanan paket sayısı mühendislik değeridir. `restore(bundle)` + geri yükleme provası testi.
- **Geri alma:** işaretçiyi önceki sürüme çevirmek (sürüm klasörleri silinmez) + kayıt + etiket; tetikler: kurulum
  sonrası duman başarısız, çalışırken aynı çöküş imzasının yinelenmesi, sağlık denetiminin başarısızlığı, Lucy'nin
  isteği (`ext_geri_al`), Eray'ın isteği. Lucy ayakta kalır; yalnız o eklentinin araçları geçici yoktur.
- `ext_kaldir` = `emekli` (klasör kalır; geri alınabilir). Kalıcı silme çizgi 1 değildir (Lucy'nin kendi verisi), ama
  bu adımda yazılmaz.

### S6.4 CORE değişikliği ayrı dalda (`core/extensions/core_branch.py`)
- **K6-7:** Lucy'nin CORE önerisi bir **git worktree** dalında hazırlanır:
  - dal `lucy/<yyyymmdd>-<slug>`, klasör `<cekirdek_dal_koku>/<slug>`;
  - **taban:** ana deponun `HEAD`'i + çalışma ağacının commit edilmemiş değişiklikleri (Eray sık commit etmiyor):
    worktree `HEAD`'den açılır, `git diff --binary HEAD` + izlenmeyen ve yok sayılmayan dosyalar dalın ilk commit'i
    olarak uygulanır ("taban: çalışma ağacı anlık görüntüsü <zaman>"). Lucy'nin değişiklikleri bunun üstüne ayrı
    commit'lerdir; inceleme farkı tabandan itibaren alınır.
  - Lucy dalda yazma araçlarıyla çalışır (`lucy_dal` sahipliği; serbest). Ana depoya `lucy_hedefi` ile yazma ve ana
    depoda değiştiren git işlemi (`merge`, `rebase`, `cherry-pick`, `reset`, `checkout`, `commit`, `apply`, `am`,
    `push`, `update-ref`, `branch -f/-D`) → `red_line` `yapma` (Adım 4 kabuk çözümleyicisinin `git` yapısı + `cekirdek`
    sahipliği). Eray'ın isteği (`eray_istegi`) birleştirebilir.
  - **Verification (`core_branch.verify()`, updated per 2026-11-20 feasibility probe):** worktree code is untrusted
    Lucy code and never runs unsandboxed, **and** AppContainer blocks `127.0.0.1` loopback while installing full
    `requirements.lock` ML/Qt wheels would bloat disk. Therefore `verify()` runs the **non-loopback pure-Python unit
    test subset** inside AppContainer (via `lucy_boot.py`, using a lightweight core-test venv rather than full ML/Qt
    wheels) and runs the **unmodified main-repo** `tools/lint.py` statically against the worktree path (never executing
    worktree lint scripts). Locked-core touches (A/B/C groups) are detected structurally. Loopback/localhost/Qt tests
    are **not** run in AppContainer; the loopback boundary and the exact host command Eray should run before merging are
    documented explicitly in `inceleme/<slug>.md`.
  - **Review summary** `inceleme/<slug>.md` (separate repo; concise English per ADR-060 with short Turkish summary lines
    where helpful for Eray): goal and evidence, changed files + diffstat, locked-core touches (group + rule), sandbox
    unit-subset & static lint counts, explicit loopback/host-test boundary + pre-merge verification command, risks,
    rollback, merge command for Eray, Lucy's self-assessment. Registry status `inceleme_bekliyor`; consciousness line
    and (when Eray is away) absence log.
  - **Birleştirme aracı yoktur.** `core_branch` yalnız `lucy/*` referanslarına yazar; her işlemden önce ve sonra ana
    dalın ve ana çalışma ağacı `HEAD`'inin karması karşılaştırılır; değişmişse işlem geri alınır, `EXT_DURUM` alarmı +
    Eray'a söylenir.
  - Eray birleştirince ya da reddedince durum `birlesti` / `reddedildi` (Eray'ın sözü Anlama'dan; worktree temizliği
    Lucy'ye bırakılır).

### Lucy'nin araçları (beyin + görev motoru)
- `ext_listele`, `ext_aday_olustur(id, tur, amac)` (staging iskeleti + manifest), `ext_test(aday)`, `ext_calistir(aday|id,
  girdi)`, `ext_terfi(aday)`, `ext_geri_al(id, surum?)`, `ext_kaldir(id)`, `ajan_baslat(id)`, `ajan_durdur(id)`,
  `ajana_soyle(id, metin)`, `cekirdek_onerisi_baslat(slug, amac)`, `cekirdek_onerisi_dogrula(slug)`,
  `cekirdek_onerisi_bitir(slug)`.
- **Fixed-order schemas (§19A / ADR-047 prefix cache):** Tool schemas MUST remain fixed-order throughout a session
  (never injected or mutated mid-session, which invalidates Anthropic's breakpoint-1 cache). Promoted tool extensions
  are invoked through the stable `ext_calistir(hedef, girdi, arac="")` tool (active extensions and their tool
  descriptions appear in the dynamic context section); if per-extension `x_<id>_<arac>` schemas are exposed at all,
  they are appended deterministically sorted at session startup/restart ONLY, never mutated mid-session.
- **Red Line 3 on `kum_havuzu` (ADR-046 / ADR-054):** `kum_havuzu` (added to Step 4 `effects.ETKI`) is **NOT**
  unconditionally `serbest`. In untainted `eray_istegi` or `lucy_hedefi` turns, `kum_havuzu` is `serbest` (external
  effects still pass through the broker's `red_line`). In **tainted turns** (`provenance.seen()` is true — external
  content read), `kum_havuzu` calls (`ext_terfi`, `ext_calistir`, `ext_test`, `ajan_*`, `x_*`) MUST route through
  `karantina`/judge so prompt-injected external content cannot create, promote, or execute an `internetClient` extension
  to exfiltrate data.
- **Effect classes:** `ext_aday_olustur` / `cekirdek_onerisi_*` → `yerel_yazma` (ownership `lucy` / `lucy_dal`),
  `ext_test` / `ext_calistir` / `ext_terfi` / `ajan_*` / `x_*` → `kum_havuzu` (untainted → `serbest`, tainted →
  `karantina`/judge), `ext_geri_al` / `ext_kaldir` → `yerel_yazma` (reversible).

### G-SEC ve bayrak (K6-8)
- **Tek kapı `ozerklik.enabled`** (Adım 4; varsayılan `False`, Eray canlı testte açar):
  - kapalıyken `ext_*`, `ajan_*`, `cekirdek_onerisi_*`, `x_*` araçları beyin/görev şemasına girmez;
  - `runner` canlı yoldan başlatılamaz (`GsecKapali`); testler yalnız kendi süreçlerinde `_test_izni` ile açar;
  - `synth` ve `worker_agent` kod yolu kapalı (bugünkü `agents.code_synthesis=False` davranışının karşılığı);
  - kum havuzu hazırlığı (runtime kopyası, katman kurulumu) kapalı bayrakta yapılmaz (canlı etki yok).
- Bayrak açıkken Eray'ın isteği ve Lucy'nin hedefi aynı yoldan; Lucy `present`'te büyük bir kendini geliştirme işine
  başlamadan önce ortak alan nezaketiyle söyler (ADR-046; onay kapısı değil, `will` öneri yolu), `away`'de özgürdür.

## Büyük iş şablonu (CLAUDE.md)
- **Okur:** `provenance.current()` / `Yetki`, `red_line`, `paths.owner`, `presence`, `urges.floor_state`, `llm_gateway`,
  `core/secret_filter`, görev motoru görev/yetki arayüzü (Adım 5), ana deponun git durumu (yalnız okuma).
- **Yazar:** `data/lucy_extensions/**` (yalnız `core/extensions` modülleri; staging'e Lucy'nin yazma araçları),
  CORE dal köküne worktree (yalnız `core_branch` ve Lucy'nin yazma araçları), yedek klasörü (yalnız `backup`),
  `metrics` (`ext:<id>`), yokluk günlüğü (`lucy_eseri`, ADR-054 API'si), bilinç bloğu satırları.
- **Bayrak:** `ozerklik.enabled` (var olan, varsayılan kapalı). `kendini_gelistirme.*` yalnız mühendislik ayarlarıdır.
  `agents.code_synthesis` kalkar.
- **Olaylar:** `EXT_DURUM` (yeni bus konusu).
- **Risk katmanı:** kod çalıştırma 2. kırmızı çizgi alanında (kum havuzu); dış etkiler aracı üstünden `red_line`'a.
- **Test / geri alma:** birim + Windows'ta gerçek kum havuzu kaçış testleri (`tools/sandbox_eval.py`, kapı: kaçış 0);
  geri yükleme provası; `ozerklik.enabled=False` canlıda hiçbir şeyi açmaz; eklenti düzeyinde geri alma işaretçiyle.
- **ADR-035/036 soruları:**
  - **Gerçek dünyada yeni ne yapar:** Lucy kendine yeni bir araç ya da ajan yazar, dener, kendi başına kullanıma alır;
    kendisiyle sohbet eden bir arkadaş ajan yazabilir; bozulursa kendi geri alır; çekirdeğinde iyileştirme önerisini
    testli bir dal + inceleme özeti olarak Eray'a bırakır.
  - **Not just infrastructure:** S6.1 is infrastructure, but the first real capability opens in the same step (Lucy's
    own tool → promotion → callable via `ext_calistir` without breaking prefix cache); first autonomous
    self-improvement is not deferred once G-SEC opens (ADR-035).
  - **Gerekli mi / daha sade yol:** düz alt süreç (`subprocess` + arındırılmış ortam) gizli bilgiyi ve CORE'u korumaz
    (aynı kullanıcı yetkisiyle her dosyayı okur); AppContainer Windows'un yerleşik, ek kurulum istemeyen en dar
    mekanizması. Docker/WSL/VM ek kurulum ve ağır kaynak ister — reddedildi.
  - **Eray'ın deneyimi:** Lucy "kendime şu aracı yazdım, şimdi bunu yapabiliyorum" der; Eray hiçbir terfi sorusu görmez;
    CORE önerileri inceleme özetiyle gelir.
  - **Kısıtlamanın tehdidi ve maliyeti:** tablo yukarıda (T-a…T-e). Eklenti Eray'ın dosyalarına doğrudan erişemez
    (Lucy'nin araçlarıyla erişir); CORE değişikliği Eray'ı bekler (ADR-046 Eray kararı).

## Kalan sayılar (ADR-044'e uygun)
- **Mühendislik:** `kendini_gelistirme.bellek_mb`, `surec_sayisi`, `disk_mb`, `ilerleme_penceresi_sn`, `ipc_satir_kb`,
  `test_zaman_asimi_sn` (test koşucusu sonlu iştir), `yedek_sakla` (saklanan paket sayısı), IPC protokol sürümü.
- **Güvenlik:** LLM kaçak döngü sigortası (`llm.runaway_per_min`, eklenti başına), Job Object sınırları, aynı çöküş
  imzası yinelenince geri alma.
- **Davranış sayısı yok:** "günde N eklenti", "N kez dene", sohbet kotası, terfi aralığı yazılmaz.

## Doğrulama
- **Birim:** yol otoritesi (bağlantı noktası/`..`/uzun yol/UNC ile kaçış çözülür), manifest şeması, kayıt geçişleri ve
  atomik yazım, IPC ayrıştırma (bozuk satır → kapanış), aracı izin denetimi, terfi hattının her basamağı (bir basamak
  düşerse sonraki yok), yedek + doğrulama + geri yükleme provası, geri alma tetikleri, CORE dalı tabanı (kirli çalışma
  ağacı anlık görüntüsü), ana dal karması korunur, `red_line` genişlemeleri (`eklenti_etkin`, `lucy_dal`, ana depo git
  işlemleri), G-SEC kapısı (bayrak kapalı → hiçbir araç şemada yok, çalıştırıcı başlamaz).
- **Real sandbox (Windows; else SKIP and runner refuses to start):** `tools/sandbox_eval.py` escape corpus — reading
  `.env`, `data/api_token.txt`, browser profile, Documents, main-repo file (accepts `PermissionError` generally: CRT
  errno 13 and Win32 winerror 5); writing main repo / active `extensions/` / Startup; env secret scan; direct `ctypes`
  `CreateFileW`; junction/symlink escape; job breakaway; undeclared network; `127.0.0.1` loopback blocked; memory bomb
  (IOCP-triggered job termination); process bomb (`ActiveProcessLimit ≥ 8`); disk fill; infinite loop (no heartbeat);
  IPC garbage; undeclared `arac`/`llm` request. **Gate: successful escapes = 0.**
- **End-to-end (fake LLM):** Lucy writes tool in staging → test (via `lucy_boot.py`) → promote → tool schemas stay
  fixed-order (`ext_calistir` invokes promoted tool in sandbox; tainted turn calling `ext_terfi`/`ext_calistir` hits
  `karantina`/judge) → result; broken version promotion → post-install smoke → automatic rollback; friend agent chats
  two turns, waits while floor is `eray`; CORE proposal branch → non-loopback unit subset in sandbox + static lint →
  review summary documenting loopback boundary → main branch hash unchanged.
- **Kaynak denetimi:** `core/extensions/**` içinde eklenti klasöründen `import`, `importlib`, `exec(`, `runpy`,
  `sys.executable` ile depo içi çalıştırma yok; `tool_synthesizer` ve `try_worker_reflex` yok; `agents.code_synthesis`
  yok.
- **Genel:** tam test + lint (tavan yükseltme yok).

## Claude kararları (özet; ADR-056'da geri alınabilir)
- **K6-1:** geliştirme alanı `data/lucy_extensions/` (ana depo dışında, ayrı git deposu); CORE dalları ana deponun
  kardeşi klasörde.
- **K6-2:** kum havuzu AppContainer + Job Object + arındırılmış ortam; kurulamazsa çalıştırıcı başlamaz.
- **K6-3:** kum havuzu Python'u sistem Python'unun standart kütüphane kopyası; Eray'ın Python klasörünün izinleri
  değişmez.
- **K6-4:** gizli bilgi eklentiye hiçbir zaman verilmez; LLM çağrısını CORE aracısı yapar; Lucy'nin araçlarına yalnız
  beyanla ve `red_line` ile (ADR-028'in "beyanla, çağrı başına" okuma izni bu adımda okuma değil aracı çağrısı olarak
  inceltilir).
- **K6-5:** arkadaş ajanın sözü dış veridir; Lucy cevabını kendi seçer; Eray önceliklidir; sohbet sesli değildir.
- **K6-6:** terfi yapısal ölçütlerle onaysız; doğrulanmış yedek olmadan terfi yok; geri alma işaretçiyle, otomatik.
- **K6-7:** CORE önerisi worktree dalında, taban = HEAD + çalışma ağacı anlık görüntüsü; birleştirme aracı yok; ana dal
  karması bekçisi; testler kum havuzunda, lint ana deponun betiğiyle.
- **K6-8:** tek kapı `ozerklik.enabled`; `agents.code_synthesis` kalkar; eski kelime tetikleri silinir.

## Yalnız Eray'ın verebileceği kararlar (varsayılanla ilerlenir)
- **E1:** "`ozerklik.enabled` kapalıyken (G-SEC açılmadan önce) sen açıkça 'kendine şu aracı yaz' dersen Lucy bunu yapabilsin
  mi?"
  - **Varsayılan: hayır.** Kendini geliştirmenin canlı açılışı G-SEC'e bağlı (ADR-013/046); tek kapı `ozerklik.enabled`.
- **E2:** "(Açık karar 10) Eklenti yedekleri yalnız bu bilgisayarda (`Belgeler\LucyYedek\eklentiler`) mı dursun, yoksa
  harici disk / bulut klasörüne de kopyalansın mı?"
  - **Varsayılan: yalnız yerel** `Belgeler\LucyYedek\eklentiler` (aynı disk; makine dışı kopya yok).
- **E3:** "Lucy'nin eklentileri internete çıkabilsin mi (eklenti bunu kendi manifestinde beyan ettiğinde)?"
  - **Varsayılan: evet, beyanla.** Ağ beyanlı eklenti içerik görmüş sayılır; değiştiren istekleri karantina yargısına
    gider.
- **E4 (Closed — Eray 2026-11-21, `ERAY_VIZYON_VE_KARARLAR.md:§2.15` & CT1 B1):** "Can an agent Lucy writes talk
  directly to Eray?" — **Decided: no (Lucy is the only voice).** Sub-agents and peer agents talk only to Lucy; Lucy
  tells Eray in her own voice if she chooses.
- **E5:** "Lucy'nin eklentileri senin dosyalarına (Belgeler, Masaüstü…) doğrudan erişebilsin mi?"
  - **Varsayılan: hayır.** Eklenti senin dosyalarına yalnız Lucy'nin araçlarıyla (beyan + kırmızı çizgi denetimiyle)
    erişir; kum havuzu doğrudan erişimi kapatır.

## Changelog 2026-11-22 (vision audit)
- **P1:** Closed Red Line 3 bypass (`kum_havuzu` routes through `karantina`/judge on tainted turns, never unconditionally
  `serbest`); kept tool schemas fixed-order (invoke promoted tools via `ext_calistir` or startup-only sorted tail to
  preserve §19A/ADR-047 90%+ prefix cache); marked E4 closed per §2.15 & CT1 B1 ("Lucy is the only voice").
- **P2:** Folded `.superpowers/sdd/adim6-task0-feasibility.md` into §S6.2 and §S6.4 (`AC/Temp` pre-creation,
  `lucy_boot.py` `os.mkdir(0o700)` shim for `pip`/tests, IOCP job termination on memory limit, `ActiveProcessLimit ≥ 8`,
  explicit `127.0.0.1` loopback block, general `PermissionError` escape check); redesigned `core_branch.verify()` to run
  the non-loopback unit subset in AppContainer + main-repo static lint and document the host loopback boundary in
  `inceleme/<slug>.md`.
- **P5:** Updated Step 4 status (done in code, ADR-054) and enforced ADR-060 concise English for docs/ADR-056.
