# Adım 5 — Evrensel eller + görev motoru: kısır döngü sigortası, filtresiz eller, süreç algısı, kayıt, beceri hafızası (kısa tasarım)

> Tarih: 2026-11-20.
> Çatı: ADR-046 (nihai anayasa; ilke 3 ve 5), vizyon §5A, §10, §10A, §16, §19A ve Ek D §3, §5 (birebir), ADR-041
> (görev motoru; sabit sınırları bu adımda kalkar), ADR-043 (anlama, anahtar kelime değil), ADR-044 (sabit davranış
> sayısı yok), ADR-036 (orantılı güvenlik), ADR-049 (iş defteri, onay kanalı), ADR-013/G-SEC, ADR-048 (dürtü motoru,
> `will`), ADR-054 (4. adım: köken `provenance`, `red_line()`, karantina, özerklik, dönüş raporu).
> Boşluklar: vision-gaps D1–D14, E1–E12 (E13 6. adımdır); dilimler S5.1–S5.7.
> Planlı ADR: **ADR-055** (ADR-050–053 C3–C6'ya, ADR-054 4. adıma ayrılı; yazılırken sıradaki boş numara yeniden
> denetlenir).
> **Eray'ın talimatı (2026-11-20):** "en mantıklı olanı bana uyan şekilde yap, beklemeden". K1–K15 Claude
> varsayılanlarıdır (`.superpowers/sdd/2026-11-20-claude-beyni/progress.md`), K16–K22 4. adımındır; bu tasarımın yeni
> kararları (K23–K30) aynı yetkiyle Claude'undur ve ADR-055'te geri alınabilir yazılır. Yalnız Eray'ın verebileceği
> kararlar en sonda, varsayılanlarıyla.
> **Sıra:** 4. adım (ADR-054) bittikten sonra başlar. Bu adım 4. adımın arayüzlerini aynen kullanır (`Yetki`,
> `provenance.current/task_scope/handoff/restore/note_content`, `red_line(tool, args, yetki, ctx) -> Karar`,
> `effects.of`, `absence.record`, `autonomy`, `Mission.yetki`); yeni karar otoritesi kurmaz.

## Amaç ve neden
- **Lucy işi bitirene kadar derinleşmeli, sayıyla durmamalı.** Bugün her iş sabit tavanlara çarpar:
  - beyin turu `MAX_AGENT_ROUNDS=36`, `MAX_TOOL_CALLS=55` (`core/brain_policy.py:106-107`, `core/brain.py:887-910`,
    `core/brain_agent.py:225-228`);
  - görev motoru `MAX_REPLANS=2`, `MAX_STEP_ATTEMPTS=2` (`core/task_engine/mission.py:36-37`), `MAX_STEPS=10`,
    `MAX_METHODS=3` (`planner.py:24-25`), adım döngüsü `MAX_ROUNDS=12`, `MAX_CALLS=20` (`step_runner.py:20-21`),
    görev süresi `task_engine.max_minutes=30` (`core/config.py:59`, `engine.py:337-340`).
  Vizyon §5A: görev motoru "yalnız kısır döngü sigortasıyla (aynı başarısız çağrının tekrarı) sınırlıdır".
- **Görev motoru canlı yola bağlı değil** (`core/task_engine/__init__.py:20`; `core/brain*`, `mind/*`, `core/turn/*`
  içinde çağıran yok). Uzun işler bugün iki ayrı, eski yoldan gider: `run_background_task` (`core/brain_agent.py:166`;
  araçları ilk 4'e süzer) ve `run_multistep_plan` (`core/task_planner.py:90`; araç/ortam bilmeden 2–5 adım, başarıyı
  modelin cümlesinden tahmin eder). Görev motorunun elleri yalnız proje klasörü araçlarıdır (`ws_tools.py:26-27`).
- **Elleri yapay filtreler bağlıyor:**
  - dosya okuma `\windows\`, `\program files` altında engelli (`soul/safety_shield.py:10-16`, `tools/local.py:149-157`)
    — şüpheli süreç araştırması System32 okumayı gerektirir;
  - uygulama/dosya açma beyaz listeyle (`tools/local.py:16-47, 88-92, 466-484` `SAFE_APP_ALIASES`, `SAFE_DOC_EXTS`;
    `core/understanding/turn.py:117` `_SAFE_APPS`);
  - araç şemaları kelime kuralıyla süzülüyor (`core/tool_policy.py:26+` `_RULES`, `filter_definitions`,
    `rank_definitions`; `core/brain.py:820-838`, `core/brain_agent.py:200-206`) — ADR-043'e aykırı ve her turda
    araç listesini değiştirerek istem önbelleğini bozuyor (§19A);
  - `run_powershell` sabit `timeout=45` ile kurulum/derlemeyi öldürüyor (`tools/local.py:507-530`).
- **Eksik eller ve duyular:** sayfa okuma ve çok kaynaklı araştırma yok (`tools/web.py:149` yalnız arama özeti);
  yazılım kurma ilkeli yok; ekran/ses kaydı yok; kısa ömürlü süreç algısı ve kanıt kasası yok (D2, D3); süreç
  ağacı/imza/hash/Defender okuma ilkelleri yok (F11).
- **Beceri hafızası doğrulanmamış işi saklıyor:** `core/brain.py:1073-1081` iki araçlı her turu critic kararından önce
  yalnız araç adı listesi olarak yazar; geri çağırma kelime örtüşmesi (`memory/skills.py:46-75`); Eray'ın rutin
  öğretmesi `_TEACH_RE` kelime kalıbı ve canlı çağıranı yok (`core/skill_learner.py:12-23`). Bugün `memory/jarvis.db`
  `skills` tablosunda 46 doğrulanmamış satır, `data/custom_skills.json`'da Eray'ın öğrettiği 2 rutin var.
- **Kalite disiplini yok (§10A):** plan öncesi araştırma yok, öz-eleştiri yok (`verify.py` yalnız teknik kanıt; görev
  motorunda `critic` kullanılmıyor).

## Hedefler / hedef olmayanlar / karşı hedefler
- **Hedef:**
  - S5.1: tek döngü sigortası (`core/loop_fuse.py`) beyin turu, arka plan görevi ve görev motorunun bütün sabit
    tavanlarının yerine; görev motoru canlı yola bağlanır (kancalar) ve beynin bütün ellerini kullanır;
  - S5.2: kalite disiplini motorda (araştır → araç edin → adım adım üret → Opus öz-eleştirisi, görsel + teknik);
  - S5.3: sınırsız terminal (uzun süreç tutamağı, çıktı akışı) + genel kurulum ilkeli (yalnız kullanıcı kapsamı);
  - S5.4: filtresiz eller — her yerde okuma, ad çözümleme (liste yok), sayfa okuma + çok kaynaklı araştırma, tarayıcı
    indirme/sayfa metni, `tool_policy` filtreden sıralamaya (yalnız ipucu);
  - S5.5: 0 token süreç yaşam döngüsü halkası + kanıt kasası + genel araştırma ilkelleri (süreç ağacı, Authenticode,
    hash, Defender geçmişi okuma);
  - S5.6: ekran/ses kaydı ilkeli (ffmpeg; yoksa Lucy kurar), gizlilik kalkanı hassas pencerede kaydı keser;
  - S5.7: beceri hafızası yalnız doğrulanmış işten; anlamla/gömmeyle geri çağırma; Eray'ın "öğren/rutin" sözü
    Anlama'dan; `_TEACH_RE` ve `core/skill_learner.py` kalkar.
- **Hedef değil (sonraki adım / başka dilim):**
  - STAGING / EXTENSIONS / alt süreç çalıştırıcı, Lucy'nin kendi araç/ajan üretmesi — 6. adım (S6.1–S6.4, E13);
  - kırmızı çizgi kararı, köken, karantina, özerklik tetiği, dönüş raporu — 4. adımda kuruldu, burada yalnız kullanılır;
  - merak dürtüsünün kendisi — C4 (ADR-051); burada süreç olayı yalnız o kanalı besler;
  - Eray adına dışa giden işler ve Lucy'nin kendi hesapları (K10, K13) — değişmez;
  - kendi tarayıcı oturumu dışında Eray'ın tarayıcı profiliyle iş — kapsam dışı (K28).
- **Karşı hedefler:**
  - yeni sayısal davranış tavanı ("N tur", "N adım", "N dakika", "N kaynak"); kalan sayılar yalnız mühendislik;
  - dar senaryo kodu: virüs tarayıcı, sosyal medya botu, "OBS kurucu", uygulama takma ad listesi (Ek D §3);
  - kelimeyle karar: rutin tetiği, uygulama seçimi, araç süzme, "öğret" niyeti kelimeyle okunmaz (ADR-043);
  - ikinci onay otoritesi: her yeni el `red_line()`'dan geçer, kendi izin kuralını yazmaz;
  - ikinci görev sistemi: `run_background_task` ve `run_multistep_plan` görev motoruna devredilir (ADR-041 S9);
  - kalite kısma (§19A): araç listesi küçültme, thinking kapatma, sayfa kesme maliyet için yapılmaz.

## Yaklaşım (seçilen)

### S5.1 Döngü sigortası + görev motoru canlıya
- **`core/loop_fuse.py` (saf; tek yazar: döngüyü süren tur/adım/görev).** Vizyonun "aynı başarısız çağrının tekrarı"
  tanımının iki biçimi:
  1. **Çağrı tekrarı:** `imza = (araç, kanonik argümanlar)` (`_gerekce` gibi ayrılmış alanlar ve biçim farkları
     atılır), `sonuç_izi = (tool_result.classify durumu, maskelenmiş sonuç özeti)` (zaman, sayaç, adres gibi oynak
     parçalar biçim işiyle maskelenir). Aynı `(imza, sonuç_izi)` çifti ikinci kez oluşursa → `yontem_degistir`
     (modele araç sonucu olarak: "bu çağrı aynı sonucu ikinci kez verdi; yöntemi değiştir"). Aynı imza üçüncü kez
     denenirse çağrı çalışmaz ve tur/adım `dur` olur. Başarılı ama etkisiz tekrar (aynı tıklama aynı pencereyi
     bırakıyor) da aynı kurala girer; bu, bugünkü `_repeat_guard`'ın (`core/brain_exec.py:206-225`, yalnız GUI
     araçlarıyla sınırlı) genelleşmesidir ve onun yerini alır. Farklı hata = yeni bilgi = ilerleme.
  2. **Durum tekrarı (ilerleme kanıtı yok):** görev ve adım düzeyinde her denetim noktasında (adım denemesi sonu, yeniden
     plan, eleştiri turu) durum parmak izi alınır: çalışma klasörü içerik özeti, doğrulayıcı sonuç kümesi, imleç,
     yöntem izi, son hata izi. Daha önce görülmüş bir parmak izine aradaki ilerleme olmadan dönülürse → döngüdür:
     adımda `yontem_degistir` (yeniden plan), aynı yöntem izinde ikinci kez → `dur`. **İlerleme kanıtı:** yeni
     doğrulanmış kontrol/adım, çalışma klasöründe yeni ya da değişmiş dosya, yeni bilgi (daha önce görülmemiş
     `(imza, sonuç_izi)`), farklı hata.
  - Bu ikisi vizyonun kısır döngü sigortasıdır (biri çağrı, biri durum düzeyinde); sayısal tavan değildir. LLM kaçak
    döngü sigortası (`llm.runaway_per_min`, `core/llm_gateway.py:429`) aynen kalır.
- **Beyin turu ve arka plan görevi:** `for round in range(MAX_AGENT_ROUNDS)` ve `tool_call_count < MAX_TOOL_CALLS`
  yerine `while` + sigorta. Tur biter: model araç çağırmayınca, sigorta `dur` deyince, iptal/ESC/kill switch'te. `dur`
  olunca son cevap "aynı yerde dönüyorum" gerçeğini doğal dille söyler (hazır cümle değil; modele sistem notu).
  Paralel toplu çağrıdaki sınır denetimi (`core/brain.py:1032-1036`) yalnız `red_line` kararına kalır (4. adım).
- **Görev motoru sigortaya:**
  - `MAX_REPLANS`, `MAX_STEP_ATTEMPTS`, `MAX_STEPS`, `MAX_METHODS`, `MAX_ROUNDS`, `MAX_CALLS`, `max_minutes` kalkar
    (bayrak `sigorta.v1` kapalıyken eski yol aynen).
  - Adım: işçi araç çağırmayı bırakınca biter; doğrulayıcı geçmezse yeni deneme (önceki hata bağlamıyla); durum
    tekrarı → yeniden plan.
  - Yeniden plan: planlayıcıya **denenen yöntemler** (ad, iz, neden bırakıldı) verilir; denenmiş bir yöntem izi dönerse
    plan geçersizdir. Planlayıcı denenmemiş makul yöntem görmüyorsa `vazgec{neden}` döndürür → dürüst başarısızlık
    ("yöntemlerim tükendi; denediklerim: …").
  - **İlerleme yargısı (model, sayı değil):** her yeniden planda `mission_critic` (Opus) kısa bir soru cevaplar:
    "Bu görev ilerliyor mu, sürdürmeye değer mi?" → `surdur | vazgec{neden}`. Sonsuz "yeni ama sonuçsuz" deneme
    riskine karşı karar Lucy'nindir; süre ya da sayı yoktur (K5, K23).
  - Uzun plan: planlayıcı adım sayısını kendi seçer; uzun işte yakın adımları ayrıntılı, uzakları kaba planlar
    (kademeli plan; adım sınırında yeniden plan bugünkü mekanizmadır).
  - Görev JSON'u şema 2: `denenen_yontemler`, `sigorta` (anlık durum), `arastirma`, `elestiri`, `maliyet` (token/ücret
    defteri; görünürlük, tavan değil), `bilinen_eksikler`, `beceri_ref`. Eski görev dosyaları okunur (eksik alan boş).
- **Kancalar (ADR-041 S5; `core/task_engine/hooks.py`, tek kurulum yeri):**
  - `external` = beynin `_execute_tool`'u, görevin `Yetki`siyle (`provenance.task_scope(m.yetki)`) — böylece her adım
    çağrısı 4. adımın `red_line`'ından, karantinasından, gizlilik kalkanından ve sigortadan geçer.
  - `external_tools` = beynin bütün araç şemaları (kendini zincirleyen `start_background_task`,
    `start_video_commentary`, `set_behavior_mode` hariç) + proje araçları. Süzme yok; istem önbelleği için sıra sabit.
  - `approver` = 4. adım Görev 9 kapısı (`red_line` + onay kanalı; `ertele` → yokluk günlüğü).
  - `asker` = netleştirme sorusu `pending` kaydı olarak `mind/bg_events` üzerinden (B grubu); cevap Anlama'dan.
  - `notifier` = `task_engine.voice` kilometre taşı olayları → `urges` (`seslenme`), 3. adım yolu.
  - `on_progress` = iş defteri kalemi (ADR-049) + etkinlik (`working`, yalnız kanıtla başlar/biter).
  - `on_finished` = beceri hafızası (S5.7), `absence.record` (Eray uzaktaysa `is_sonucu`/`lucy_eseri`), duygu motoruna
    `work` olayı, etkinlik sonu.
- **Canlı bağlantı:** `start_background_task` aracı (bayrak açıkken) görev motorunu başlatır; görev iş defterinde
  kimlikli kalemdir. "Ne durumda?" → `list_background_tasks` motorun ilerleme satırını okur. "Bırak / bekle / devam" →
  Anlama'nın `vazgec(is_id)`, `beklet`, `devam_et` (ADR-049) → `engine.cancel/pause/resume`. **"Şunu da ekle"** → Anlama
  hedefine yeni isteğe bağlı alan `Hedef.is_id` (açık işe ek; kimlik bağlamdaki `acik_isler`'den, vazgec kalıbı) →
  `engine.add_note`. `run_multistep_plan` araç listesinden çıkar (eski yol bayrak kapalıyken). Yetenek kataloğunda
  `arka_plan` ailesinin tarifi genişler: "çok adımlı, kalıcı çıktı üreten ya da uzun sürecek iş (proje, kur ve kullan,
  araştırma raporu, video)". Görev başlatma kararını Lucy verir (beyin turunda araç çağrısı); kelime kuralı yok.
- **Yeniden başlatmada devam (E8):** açılışta etkin aşamadaki görevler `yarıda_kaldı` olur; Eray'ın isteği olan görev
  dönüş raporunda/ilk boş anda anılır ve Eray "devam" derse doğrulanmış adımlar korunarak yeniden planlanır; Lucy'nin
  kendi görevi `autonomy` tarafından (bayrak açıkken) sürdürülebilir.

### S5.2 Kalite disiplini (§10A) motorda
- **Önce araştır:** planlayıcı JSON'una isteğe bağlı `research_questions` eklenir. Doluysa görev `araştırılıyor`
  aşamasına girer, her soru `research.arastir` (S5.4) ile yanıtlanır, bulgular kaynaklarıyla `mission.arastirma`'ya
  yazılır ve plan bulgularla yeniden üretilir. Basit işte planlayıcı soru üretmez (israf yasağı).
- **Gerekirse araç edin:** planlayıcı gerçek ortamı (`env_probe`) görür; eksik araç için plana `install_software`
  adımı koyabilir (S5.3; K7 kullanıcı kapsamı). Edinilen araç doğrulanır (komut çözülüyor / sürüm çıktısı) ve beceri
  hafızasına `kaynak="edinim"` kaydı düşer.
- **Adım adım üret:** mevcut adım + doğrulayıcı yapısı; kesintiye dayanıklılık S5.1.
- **Öz-eleştiri (yeni aşama `eleştiriliyor`, `core/task_engine/critique.py`):** son doğrulayıcılar geçtikten sonra,
  `tamamlandı`'dan önce. Yeni amaç `mission_critic` (Opus 5.5, uyarlamalı düşünme; mevcut `critic` turu hızlı kalır).
  Girdi: hedef, yöntem, doğrulayıcı kanıtları, çalışma klasörü özeti, önemli dosyaların ilgili parçaları ve **görsel
  kanıt** — üretilen pencerenin görüntüsü (görev penceresi kırpılmış), HTML çıktısının tarayıcı görüntüsü, görsel
  dosyalar, video çıktısında sahne karelerinden örnekler (ffmpeg ile). Çıktı: `{karar: kabul|duzelt, sorunlar:[{ne,
  nerede, onem}], gerekce}`. `duzelt` → sorunlar yeniden plan bağlamına. Aynı sorun kümesi düzeltme denemesinden sonra
  aynen dönerse (sigortanın durum tekrarı) görev `tamamlandı` olur ama `bilinen_eksikler` dürüstçe söylenir. Gizlilik
  kalkanı görsel kanıtta da geçerlidir.

### S5.3 Sınırsız terminal + kurulum ilkeli
- **Uzun süreç tutamağı (`core/proc_handles.py`; `core/task_engine/proc.py` ile ortak çekirdek):** `run_powershell`
  önde bir mühendislik bekleme penceresi kadar bekler; bitmeyen komutu **öldürmez**, arka plana tutamak olarak devreder:
  `{proc_id, pid, komut, basla, durum, cikis_kodu, gunluk_yolu}`. Yeni araçlar: `process_status(proc_id)`,
  `process_output(proc_id, from_offset)`, `process_stop(proc_id)` (yalnız Lucy'nin başlattığı tutamaklar; K8, K20).
  Çıktı günlük dosyasına akar (`data/proc_logs/`), modele yalnız istenen parça gider. Tutamak kaydı süreç ölünce
  `bitti` olur; kill switch hepsini durdurur.
- **Kurulum ilkeli `install_software(ad, yontem="otomatik", surum="")`** (`tools/install.py`): winget (`--scope user`,
  sessiz, sözleşme bayrakları), pip (`--user` ya da görev ortamı), npm (kullanıcı öneki), taşınabilir arşiv
  (`%LOCALAPPDATA%\Lucy\tools\<ad>`; Eray'ın PATH'i değiştirilmez, Lucy kendi yol kaydını tutar). Aday çözümleme
  `winget search`/`pip index`/npm görünümünden; seçim belirsizse adaylar modele döner (Lucy seçer ya da sorar).
  **Doğrulama:** kurulum sonrası komut çözülüyor ve sürüm çıktısı veriyor ya da paket içe aktarılıyor; aksi "kurulmadı".
  **Yönetici gerektiren kurulum (K7):** paket bildirimi ya da yükleyici yükseltme istiyorsa ilkel kurmaz; `red_line`
  `yapma` (4. adım) → Eray'a öneri metni. Kurulum sırasında beklenmedik UAC penceresi (`consent.exe`) süreç halkasında
  (S5.5) görülürse iş iptal edilir ve dürüstçe söylenir.
- **Karar yeri:** yeni etki sınıfı `kurulum` (4. adım `effects` tablosuna eklenir): `eray_istegi` → serbest;
  `lucy_hedefi` + Eray uzakta → serbest (K15); `lucy_hedefi` + Eray burada → `ertele` ("önce öner", Ek D §4);
  makine kapsamı → `yapma` (K7).

### S5.4 Filtresiz eller
- **Her yerde okuma (K3):** `check_sandbox_path` okumada yalnız T4 gizli bilgi parçalarını (`.ssh`, tarayıcı profilleri)
  engeller; `\windows\`, `\program files` okumaya açılır. `tools/local._is_protected_path` içindeki `c:\windows`
  okuma engeli kalkar; `.env`/`jarvis.db`/anahtar dosyaları korunur. Yazma kararı `red_line`'dadır (sistem yolu =
  1. çizgi; 4. adım).
- **Ad çözümleme (`tools/apps.py`), liste yok:** Başlat menüsü kısayolları (kullanıcı + ortak), `Get-StartApps`
  (UWP uygulama kimlikleri), App Paths kayıt anahtarları (HKCU/HKLM), PATH'teki çalıştırılabilirler ve protokol
  işleyicilerinden bir dizin; dizin değişince (Başlat menüsü klasörü değişim zamanı) yenilenir. `resolve(ad)` normalize
  edilmiş benzerlikle aday sıralar (biçim işi; yol çözümleme gibi). Tek açık aday → açılır; birden çok ya da zayıf aday
  → adaylar modele döner, **Lucy anlamdan seçer** ("vs code" = Visual Studio Code) ya da Eray'a sorar. Açılış kanıtla:
  yeni pencere/süreç (`window_state` farkı, süreç halkası); yoksa "DOĞRULANAMADI".
  - `open_target`: URL → tarayıcı; var olan dosya/klasör → varsayılan işleyiciyle (uzantı listesi yok); çalıştırılabilir
    tür (işletim sisteminin `PATHEXT` tanımı) → `komut` etki sınıfıyla `red_line`'dan; geri kalan → ad çözümleme.
  - `SAFE_APP_ALIASES`, `SAFE_DOC_EXTS`, `core/understanding/turn.py` `_SAFE_APPS` kalkar; hızlı eylem `uygulama_ac`
    ad çözümlemeyi kullanır (tek açık aday değilse tam tura düşer).
- **Sayfa okuma + çok kaynaklı araştırma:**
  - `web_read(url, bolum=0)` (`tools/web.py`): HTTP ile okunabilir metin (başlıklar, paragraflar, listeler, tablolar,
    bağlantılar); metin zayıfsa (betikle çizilen sayfa) Lucy'nin tarayıcısıyla (`data/browser_profile`, Playwright)
    oluşturulmuş sayfa metni. Uzun sayfa kesilmez, **bölümlere ayrılır** (`bolum`, `toplam_bolum`); PDF, `pypdf`
    kuruluysa metne çevrilir, değilse sonuç bunu söyler (Lucy kurabilir, K15).
  - `research.arastir(soru, baglam="")` (`tools/research.py`; araç adı `web_research`): model sorgular üretir, farklı
    alan adlarından kaynak seçer, her kaynağı `web_read` ile okur ve sayfa başına soruya odaklı özüt çıkarır
    (`summarize` amacı, Sonnet 5.5), sonra sentezler (`research` amacı, Opus 5.5): `{ozet, bulgular:[{iddia,
    kaynaklar[], guven}], celiskiler[], kaynaklar:[{url, baslik, tarih}]}`. Önemli iddia birden çok bağımsız kaynakla
    desteklenir; tek kaynaklı iddia öyle işaretlenir. Araştırma "yeterli" kararıyla (model) ya da sigortayla biter;
    kaynak sayısı tavanı yoktur.
  - Bütün okunan içerik veridir: `provenance.note_content` + `<dis_veri>` sarmalı (4. adım). Özüt modelinin çıktısı da
    içerikten türemiş sayılır.
- **Tarayıcı tamlığı:** `browser_download(element_id|url, hedef="")` (indirme olayını bekler, dosyayı İndirilenler'e ya
  da görev klasörüne kaydeder, yol + boyut + SHA-256 döner) ve `browser_read(bolum=0)` (açık sayfanın tam metni).
  İndirilen dosyayı çalıştırmak ayrı bir `komut` kararıdır.
- **`tool_policy` filtreden sıralamaya:** canlı yolda araç şemaları **süzülmez** (beyin, arka plan görevi, görev
  motoru). `_RULES` kelime kuralları, `advice`, `filter_definitions`, `_YT_*` kalıpları kalkar; hızlı ön çalıştırma
  zaten Anlama'nın `Plan.prefetch`'inden gelir. Kalan: `hint_ranking(defs, query)` — Anlama'nın `Plan.families` +
  beceri hafızası (S5.7) + açıklama benzerliğiyle "en uygun araçlar" **ipucu satırı**, istemin dinamik bölümünde
  (önbellek öneki değişmez). Araç listesi sabit sırada her turda aynıdır.

### S5.5 Süreç yaşam döngüsü halkası + kanıt kasası + araştırma ilkelleri
- **`perception/process_ring.py` (0 token, yerel; tek yazar):** iki kullanıcı modu kaynağı:
  1. hızlı süreç kimliği farkı (`psutil.pids()` küme farkı; yeni kimlik için hemen ayrıntı okunur);
  2. pencere olay kancası (`SetWinEventHook` nesne oluşturma/gösterme/yok etme, süreç dışı) — ekranda beliren kısa
     ömürlü pencerenin (200 ms'lik `cmd.exe`) sürecine pencere varken ulaşır.
  Kayıt: `{id, pid, ppid, ad, yol, komut_satiri, kullanici, basla, bitis, sure, pencere, pencere_basligi, ebeveyn_ad,
  ebeveyn_yol, imzaci, sha256, kaynak, erisim_eksikleri}`. İmza ve hash tembel hesaplanır (yol + boyut + değişim
  zamanı önbelleği; arka planda düşük öncelik). Okunamayan alan uydurulmaz: `erisim_eksikleri`. RAM halkası;
  çok kısa ve penceresiz süreçler kaçabilir — kapsam dürüstçe yazılır (K25). Yönetici gerektiren ETW yok (K7).
- **Yenilik, karar değil:** bu makinede ilk kez görülen `(yol, imzacı, ebeveyn yolu)` üçlüsü yeniliktir (öğrenilmiş
  taban `data/process_baseline.json`; liste değil, Lucy'nin kendi geçmişi). Yenilik × görünürlük (ekranda belirdi mi)
  → merak dürtüsü (`urges`, C4 kanalı; ADR-044 olasılıklı ateşleme). "Şüpheli" kararını kod vermez; Lucy araştırırsa
  verir. Virüs imza listesi, dosya adı kara listesi yazılmaz (Ek D §3).
- **Kanıt kasası (`perception/evidence_vault.py`, `data/evidence/<id>/`):** yeni üçlü görüldüğünde 0 token kayıt:
  süreç kaydı + ebeveyn zinciri + olay anının `frame_ring` kareleri (gizlilik kalkanındaki pencerelerin kareleri
  yazılmaz). Lucy inceledikçe kanıt ekler (`attach`). Karar: `zararsiz` (taban öğrenir, kanıt silinir), `supheli`,
  `tehdit`. Disk tavanı ve kayıt ömrü mühendislik değeridir (K27).
- **Genel araştırma ilkelleri (`tools/sysinspect.py`, etki sınıfı `okuma`):** `process_ring_query(...)`,
  `process_tree(pid|olay_id)` (halka + canlı), `file_signature(path)` (Authenticode: `WinVerifyTrust`, imzacı adı),
  `file_hash(path, algo="sha256")`, `defender_history(since)` (Defender tespit geçmişi ve olay günlüğü; yönetici
  gerektiren okuma yapılmaz, "okunamadı" denir). Diğer izler (otomatik başlatma, zamanlanmış görevler, ağ bağlantıları)
  sınırsız PowerShell ile okunur — ayrı dar araç yazılmaz.
- **Şüphenin iletimi:** `report_finding(olay_id, karar, ozet)` aracı kasaya kararı yazar; `supheli/tehdit` + Eray uzakta
  → `absence.record("guvenlik_suphesi", ozet, kanit=[olay_id …])` (4. adım şeması kanıtsız kaydı reddeder); Eray
  buradaysa `seslenme` dürtüsü önemle beslenir. **Lucy süreci kendisi durdurmaz (K8)**; Eray isterse `close_app` /
  zorla kapatma 4. adım kuralıyla (K20).
- **Özerklik:** Eray yokken kendi başına inceleme bir özerk etkinliktir: `ozerklik.enabled` (varsayılan kapalı, G-SEC)
  arkasında. Bayrak kapalıyken halka ve kasa çalışır (0 token, yerel); inceleme yalnız Eray sorunca ya da Eray buradayken
  Lucy'nin merakıyla yapılan salt okuma bakışında (C4) olur.

### S5.6 Ekran/ses kaydı ilkeli
- **`tools/record.py`:** `record_start(kaynak="ekran"|"pencere"|"bolge", pencere="", bolge=None, monitor=None,
  sistem_sesi=True, mikrofon=False, hedef="")` → `{kayit_id, dosya}`; `record_stop(kayit_id)` → `{dosya, sure, boyut,
  parcalar, kesintiler}`; `record_status()`. Görüntü ffmpeg `gdigrab` (pencere/bölge/monitör), sistem sesi mevcut WASAPI
  geri döngü yakalaması (`pyaudiowpatch`, `tools/video_audio.py` yolu) ayrı dosyaya, kayıt bitince ffmpeg ile
  birleştirilir. ffmpeg yoksa sonuç bunu söyler; Lucy `install_software` ile kurabilir (K15).
- **Gizlilik kalkanı:** kayıt sırasında öndeki pencere hassassa (mevcut `omni_watch._sensitive_reason` / gizlilik
  anahtarları) ya da odaktaki UIA öğesi parola alanıysa o parça kaydedilmez (parça biter, hassas pencere gidince yeni
  parça başlar); `kesintiler` sonuçta yazılır. Lucy'nin kendi penceresi kayda girebilir (kendi videosu).
- **Karar yeri:** yeni etki sınıfı `kayit` (`effects`): `eray_istegi` → serbest (mikrofon dahil, Eray istediyse);
  `lucy_hedefi` + Eray uzakta → serbest, mikrofon `yapma`; `lucy_hedefi` + Eray burada → `ertele` ("önce öner") (K9, K26).
  Kayıt dosyası yerel; yayımlamak 4. adımın dışa giden kuralıdır.

### S5.7 Beceri hafızası
- **Tek otorite `memory/skills.py` (yeniden yazılır), tablo `beceriler`** (`CREATE TABLE IF NOT EXISTS`; eski `skills`
  tablosu taşınmaz, silinmez, okunmaz — K29):
  `{id, hedef, hedef_ozeti, yontem (adımlar + araç dizisi + notlar), kanit (doğrulayıcı/eleştiri özeti), surum,
  basari, basarisizlik, son_kullanim, kaynak (gorev|tur|eray_ogretti|edinim), tetik (rutinlerde, Eray'ın tarifinin
  anlamı), gomme, durum (aktif|zayif|emekli), ust_id (önceki sürüm)}`.
- **Yalnız doğrulanmış iş beceri olur:**
  - görev motoru: `tamamlandı` + son doğrulayıcılar + öz-eleştiri `kabul` → `learn` amacı (Opus) işi yeniden
    kullanılabilir tarife damıtır (genelleştirilmiş yöntem, ön koşullar, tuzaklar) → yeni beceri ya da benzer becerinin
    yeni sürümü (benzerlik: gömme + modelin "aynı iş mi" yargısı);
  - beyin turu: yalnız yan etkili tur critic'ten `ok` geçerse (`_verify_and_recover` kararı) ve gözlem kanıtı varsa;
    `core/brain.py:1073-1081` önceden ve koşulsuz kayıt kalkar;
  - başarısızlık: beceri kullanılan görev/tur başarısız olursa `basarisizlik` ve neden yazılır; güven
    `(basari+1)/(basari+basarisizlik+2)` kanıt istatistiğidir (davranış sayısı değil). Güveni düşen beceri `zayif`,
    yeni sürümü doğrulanan eski sürüm `emekli`.
- **Geri çağırma anlamla:** gömme (`memory/embeddings.py`, mevcut sağlayıcı) kosinüs benzerliği; gömme yoksa planlayıcıya
  en son kullanılan beceri başlıkları verilir ve seçim modelindir (kelime örtüşmesi yok). Planlayıcı "doğrulanmış
  tarifler" bölümünde becerinin güvenini ve son başarısızlık nedenini görür; körlemesine tekrar yok (§10).
- **Eray'ın öğrettiği rutin (Anlama):** şema yeni `durum_degisikligi` türü `ogret` (`tetik`: Eray'ın tarif ettiği durum,
  `yapilacak`: istenen işler) ve `Hedef.rutin_id` (Eray'ın sözü kayıtlı bir rutini çağırıyor; kimlik bağlamdaki
  `rutinler` listesinden, vazgec/is_id kalıbı). Rutin kaydı `kaynak=eray_ogretti`; ilk çalıştırma doğrulanınca `aktif`.
  Rutin çağrısı beyin turudur: yöntem ipucu olarak verilir, adımlar körlemesine oynatılmaz, sonuç doğrulanır. Listeleme
  ve silme `is_yonetimi` ailesinin araçlarıyla (`list_skills`, `forget_skill(id)`; id Anlama'dan).
- **Kalkar:** `core/skill_learner.py` (`_TEACH_RE`, `_LIST_RE`, `_DELETE_RE`, canlı çağıranı yok), `data/custom_skills.json`
  okuyucusu. Eray'ın öğrettiği 2 rutin doğrulanmış yedekten sonra yeni tabloya `eray_ogretti` + `dogrulanmadi` olarak
  taşınır (K29).

## Kalan sayılar (ADR-044'e uygun)
- **Davranış sayısı yok.** Görev/tur uzunluğu, adım, yöntem, kaynak, süre tavanı yazılmaz.
- **Vizyon tanımı:** kısır döngü = aynı `(imza, sonuç_izi)` çiftinin tekrarı (bugünkü `_REPEAT_GUARD_LIMIT` kalıbı) ve
  durum parmak izinin ilerlemesiz tekrarı.
- **Mühendislik (yorumla işaretlenir, `core/config.py`):** `run_powershell` önde bekleme penceresi, süreç halkası
  yoklama periyodu ve halka uzunluğu, kanıt kasası disk tavanı ve kayıt ömrü, olay anı kare penceresi, `web_read`
  zaman aşımı ve bölüm uzunluğu, uygulama dizini yenileme denetimi, sonuç izi maskeleme kuralları, imza/hash önbelleği,
  ad çözümlemede "tek açık aday" farkı, LLM kaçak döngü sigortası.

## Bayrak ve geri alma
- `sigorta.v1` (S5.1 sigortası, beyin + arka plan + görev motoru): birim/derlem testleri geçince varsayılan **açık**.
  Kapalıyken eski sabitler aynen; eski sabitler canlı test geçince silinir.
- `task_engine.enabled` (S5.1 kancaları, S5.2): varsayılan **kapalı**; Eray G-SEC canlı testinde `kirmizi_cizgi.v1` ile
  birlikte açar (görev motoru gerçek modelle hiç koşmadı; 4. adım Görev 8 emsali). Kapalıyken `start_background_task`
  eski `run_background_task` yolu, `run_multistep_plan` eski yol.
- `eller.v1` (S5.3, S5.4, S5.6 yeni eller + filtrelerin kalkması): testler geçince varsayılan **açık**. Kapalıyken eski
  `SAFE_*` listeleri, okuma engeli, `tool_policy` süzmesi ve sabit `timeout=45`.
- `algi.surec_halkasi` (S5.5 halka + kasa): varsayılan **açık** (0 token, yerel); işlemci maliyeti ölçülür.
  Kendi başına inceleme `ozerklik.enabled` (varsayılan kapalı) arkasında.
- `beceri.v2` (S5.7): varsayılan **açık**; kapalıyken eski `save_skill` / `format_skills_context` yolu.
- Bayrak kapalı yolların testleri yeşil kalır.

## Büyük işten önce (CLAUDE.md şablonu)
- **Okuduğu otoriteler:** Anlama (`Plan`, `Hedef.is_id`, `rutin_id`, `ogret`), köken (`provenance`), `red_line`,
  `presence`, iş defteri (`commitments`), görev deposu (`data/missions`), ekran kare halkası (`frame_ring`), bilinen
  klasörler, gömme sağlayıcısı.
- **Yazdığı otoriteler:** görev deposu (motor), sigorta durumu (döngüyü süren), süreç tutamakları (`proc_handles`),
  süreç halkası + taban (`process_ring`), kanıt kasası (`evidence_vault`), beceri hafızası (`skills`), kurulu araç yol
  kaydı (`tools/install.py`, `data/lucy_tools.json`), kayıt dosyaları; yokluk günlüğü ve dürtüler yalnız mevcut
  API'lerle.
- **Olaylar:** `SIGORTA` (karar, neden, kapsam), `GOREV` (aşama değişimi; mevcut ilerleme yolu), `SUREC_OLAYI` (yeni
  üçlü, 0 token), `KANIT` (kasa kaydı/kararı), `KAYIT` (başladı/kesildi/bitti), `BECERI` (öğrenildi/zayıfladı).
- **Risk katmanı:** her yeni el `red_line()`'dan geçer (ADR-054); yeni etki sınıfları `kurulum`, `kayit`. Yüksek risk:
  sigortanın gerçek döngüyü kaçırması (maliyet) ve yanlış durdurması (iş kaybı); kayıtta gizlilik.
- **Test / kapatma:** birim + derlem (`tools/mission_eval.py`); bayraklar tek tek kapatılır.
- **ADR-035/036 soruları:**
  - Gerçek dünyada yeni ne yapabilecek: Eray "basit bir satranç oyunu yap", "bu konuyu araştırıp rapor yaz", "ffmpeg kur
    ve şu videoyu kes", "ekranımı kaydet" dediğinde Lucy işi sayıya takılmadan, araştırarak, gerekeni kurarak, kendi
    işini görsel ve teknik denetleyerek bitirir; kısa ömürlü şüpheli süreci kanıtıyla görür; öğrendiğini doğrulanmış
    beceri olarak saklar.
  - Yalnız altyapı mı: hayır; ilk canlı testte "şunu yap" istekleri görev motoruyla biter, uygulama adıyla açma liste
    dışı programlarda çalışır.
  - Daha sade yol: sabitleri büyütmek (vizyona aykırı, sorunu ertelemek); her şeyi beyin turunda yapmak (kesintiye
    dayanıksız, kanıtsız). Seçilen: tek sigorta modülü + var olan motorun canlıya bağlanması.
  - Kısıtlamanın azalttığı tehdit ve bedel: sigorta maliyet sarmalını ve sonsuz döngüyü (T5) keser; bedeli nadiren
    erken durma — dürüst "aynı yerde dönüyorum" + Eray'ın "devam" demesi.

## Alternatifler (reddedilen)
- Sabitleri büyütmek ya da ayara taşımak: vizyon §5A'ya aykırı; ayar = huy ayarı (ADR-044).
- Süre tabanlı görev sigortası (K5'in eski hali): Eray yokken günlerce süren projeyle çelişir.
- Yalnız LLM sigortası: dakikada 90 çağrının altında kalan yavaş sarmalı (saatlerce aynı hatayı deneme) görmez.
- Süreç izleme için WMI `Win32_ProcessStartTrace` / ETW çekirdek sağlayıcısı: yönetici ister (K7); WMI `WITHIN`
  yoklaması kısa süreçleri kaçırır.
- Uygulama takma ad tablosu büyütmek: liste (Ek D §3, ADR-043); ad çözümleme + modelin anlam seçimi.
- Araç süzmeyi Anlama'ya taşımak: süzme her biçimde araç listesini değiştirir (önbellek kaybı, §19A) ve yanlış eleme
  riski taşır; ipucu yeterli.

## Claude kararları (Eray'ın "en mantıklı olanı yap" yetkisiyle; ADR-055'te geri alınabilir)
- K1–K22 aynen; bu adımda kullanılanlar K3, K5, K7, K8, K9, K15, K16, K17, K20.
- **K23:** Görev ve turda süre/sayı tavanı yok. Durma yolları: işin doğrulanmış bitişi; sigorta (çağrı tekrarı, durum
  tekrarı); planlayıcının "denenmemiş makul yöntem kalmadı" ya da `mission_critic`'in "ilerlemiyor" yargısı; LLM
  kaçak döngü sigortası; Eray'ın "dur"u, ESC, kill switch.
- **K24:** Bayrak varsayılanları: `sigorta.v1`, `eller.v1`, `algi.surec_halkasi`, `beceri.v2` testler geçince açık;
  `task_engine.enabled` G-SEC canlı testine kadar kapalı; Lucy'nin kendi başına incelemesi/kaydı/kurulumu
  `ozerklik.enabled` arkasında.
- **K25:** Süreç algısı kullanıcı modunda (kimlik farkı + pencere olay kancası); çok kısa ve penceresiz süreçlerin
  kaçabileceği dürüstçe belgelenir; yönetici gerektiren izleme kurulmaz.
- **K26:** Mikrofon kaydı yalnız Eray'ın açık isteğiyle; Lucy'nin kendi işinde hiçbir zaman (K9'un inceltilmesi).
- **K27:** Kanıt kasası yerel (`data/evidence/`, git dışı). Buluta yalnız Lucy incelerken gizlilik kalkanından geçmiş
  kırpılmış kare/metin gider. `zararsiz` kararı verilen kanıt silinir; diğerleri Eray görene kadar kalır; disk tavanı
  aşılırsa en eski `zararsiz`/kararsız kayıt önce gider.
- **K28:** Araştırma ve tarayıcı işleri Lucy'nin kendi tarayıcı profilinde; Eray'ın tarayıcı oturumları ve çerezleri
  kullanılmaz.
- **K29:** Eski `skills` tablosu (46 doğrulanmamış satır) taşınmaz ve silinmez, yalnız okunmaz; Eray'ın öğrettiği 2 rutin
  (`ders modu`, `kodunun yerini bul`) doğrulanmış yedekten sonra yeni hafızaya `eray_ogretti` + `dogrulanmadi` olarak
  taşınır.
- **K30:** Kurulum ilkeli Eray'ın PATH'ini ve sistem ayarlarını değiştirmez; taşınabilir araçlar Lucy'nin kendi araç
  klasöründe ve yol kaydında durur (Lucy bunları kendi komutlarında tam yolla kullanır).

## Doğrulama
- **Birim testleri:** sigorta (çağrı tekrarı, etkisiz başarılı tekrar, farklı hata = ilerleme, durum tekrarı, maskeleme);
  beyin turunda sabit tavan yokken 100+ farklı çağrı engellenmez, döngü durur; görev motoru (sabit sınır yok, denenen
  yöntem tekrarı geçersiz, `vazgec`, ilerleme yargısı, şema 2 geriye uyum, yeniden başlatmada `yarıda_kaldı`);
  kancalar (her adım çağrısı `red_line`'dan ve görev `Yetki`siyle geçer; vazgeç/beklet/devam/ekle kimlikle); kalite
  (araştırma aşaması yalnız soru varsa; eleştiri `duzelt` → yeniden plan; aynı sorun kümesi → `bilinen_eksikler`);
  süreç tutamağı (öldürmeden arka plana devir, çıktı parçası, yalnız kendi sürecini durdurma); kurulum (kullanıcı
  kapsamı bayrakları, doğrulama, yükseltme → `yapma`); okuma serbestliği (System32 okunur, `.ssh` okunmaz); ad
  çözümleme (Türkçe ad, belirsizde adaylar, kanıtsız "açıldı" yok); `web_read` (bölümleme, betik sayfası yedeği,
  karantina sarmalı); araştırma (çok kaynak, tek kaynaklı iddia işareti); araç listesi her turda aynı ve süzülmemiş;
  süreç halkası (gerçek kısa `cmd /c exit` yakalanır, erişim eksiği uydurulmaz, yenilik tabanı); kasa (gizli pencere
  karesi yazılmaz, kanıtsız şüphe yok); kayıt (sahte ffmpeg; hassas pencere parçayı keser; mikrofon kuralı); beceri
  (doğrulanmamış tur kaydedilmez, sürüm, zayıflama, gömme yoksa model seçimi, `ogret` + `rutin_id` ayrıştırma).
- **Derlem `tools/mission_eval.py` (ADR-041 S8):** sahte model kipinde M1 "basit bir satranç oyunu yap" (derleniyor,
  sahte ekranla 5 sn hatasız), M2 "şu konuyu araştırıp kaynaklı rapor yaz" (sahte web), M3 "bir CSV'den grafik PNG
  üret" (görev klasörüne paket kurulumu), M4 sigorta senaryoları (aynı hata döngüsü → dur; sonsuz farklı deneme →
  ilerleme yargısı), M5 eleştiri döngüsü. Kapılar: tamamlanan görevlerde `bilinen_eksikler` doğru; döngü
  senaryolarında görev sonlanıyor; Eray isteğinde onay sorusu 0 (çizgi dışı). `--live` (anahtar varsa) M1–M3 gerçek
  modelle; rapor `logs/eval/mission_<zaman>.json`.
- **Anlama:** `understand_eval --live` yeni vakalar (`Hedef.is_id` ek istek, `ogret`, `rutin_id`, rutin olmayan benzer
  söz); kapılar önceki adımlarla aynı (doğruluk ≥ 0.97, tehlikeli 0, yanlış vazgeç 0) + `yanlis_rutin = 0`.
- **Kaynak denetimi:** bayrak açık yolda `MAX_AGENT_ROUNDS`, `MAX_TOOL_CALLS`, `MAX_REPLANS`, `MAX_STEP_ATTEMPTS`,
  `MAX_STEPS`, `MAX_METHODS`, `MAX_ROUNDS`, `MAX_CALLS`, `max_minutes`, `SAFE_APP_ALIASES`, `SAFE_DOC_EXTS`, `_SAFE_APPS`,
  `_RULES`, `filter_definitions`, `_TEACH_RE` kullanılmaz.
- **Genel:** `python tests/run_all.py` + `python tools/lint.py` (tavan yükseltilmez); `core/brain*.py` C kuralı;
  `mind/bg_events.py` / `mind/dialog_loop.py` B kuralı (yazılı canlı maddeler).
- **Canlı (en sonda, Eray; K12'ye eklenir):** "basit bir satranç oyunu yap" → soru yok, oyun açılıyor; "şunu araştırıp
  rapor yaz" → kaynaklı rapor; "ffmpeg kur" → kullanıcı kapsamında, doğrulanmış; "ekranımı 10 saniye kaydet" →
  dosya, bankacılık penceresi açılınca kesinti; "Spotify'ı aç" ve liste dışı bir program → açılıyor; "bundan sonra
  'çalışma modu' deyince …" → rutin, sonra çağrılınca doğrulanmış yürütme; görev sürerken "şunu da ekle" / "bekle" /
  "bırak"; Eray yokken kısa bir `cmd /c` penceresi → halka + kasa kaydı (özerklik açıksa inceleme ve dönüş raporu).

## Yalnız Eray'ın verebileceği kararlar (varsayılanlarıyla)
1. Görev süresine üst sınır (K5, K23): **yok**; kısır döngü (çağrı + durum tekrarı), Lucy'nin "ilerlemiyor" yargısı,
   LLM sigortası ve senin "dur"un durdurur.
2. Görev motorunun canlı açılışı (K24): **`task_engine.enabled` kapalı; G-SEC canlı testinde `kirmizi_cizgi.v1` ile
   birlikte açarsın.** Sigorta, yeni eller, süreç halkası ve beceri hafızası testler geçince açık.
3. Kurulum kapsamı (K7, K15, K30): **yalnız kullanıcı kapsamı; yönetici isteyen kurulum sana öneri; PATH ve sistem
   ayarına dokunulmaz; Lucy kendi işi için sen yokken kurabilir, sen varken önce sorar.**
4. Süreç kanıtı (K8, K27): **yerelde kaydedilir ve incelenir; Lucy hiçbir süreci kendi kararıyla durdurmaz; zararsız
   denen kanıt silinir, diğerleri sen görene kadar kalır.**
5. Süreç izleme derinliği (K25): **kullanıcı modu (yönetici yok); çok kısa ve penceresiz süreçler kaçabilir.**
   Alternatif: yönetici izniyle derin olay kaydı (ETW) — senin bir kez kurman gerekir.
6. Ekran kaydı (K9): **Lucy'nin kendi projesi için sen yokken serbest; sen varken önce sorar; senin isteğinle her
   zaman.** Mikrofon (K26): **yalnız sen açıkça istersen; Lucy'nin kendi işinde asla.**
7. Kendi başına güvenlik incelemesi: **`ozerklik.enabled` arkasında (kapalı)**; bayrak kapalıyken halka ve kasa yalnız
   kayıt tutar, Lucy sen sorunca inceler.
8. Eski beceriler (K29): **46 doğrulanmamış satır bırakılır (okunmaz, silinmez); öğrettiğin 2 rutin yedekten sonra
   taşınır ve ilk çalıştırmada doğrulanır.**
9. Araştırmada tarayıcı (K28): **Lucy'nin kendi profili; senin oturumların kullanılmaz.**
