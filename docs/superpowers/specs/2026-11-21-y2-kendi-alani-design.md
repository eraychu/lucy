# Y2 — Kendi alanı: Lucy'nin klasörü, günlüğü, arşivi ve bitmemiş eserleri (kısa taslak)

> Tarih: 2026-11-21. **Status: draft** — runs after Step 5 (runnable code projects in `uret` also require Step 6
> STAGING); before implementation, write the full spec + plan in **concise English** per ADR-060 (keep Eray's Turkish
> quotes with English glosses; runtime Turkish strings stay Turkish).
> Çatı: vizyon §8C madde 8 ("Lucy'nin kendi alanı"), §17 (güvenlik), §3 (sahte meşguliyet yok); `ERAY_VIZYON_VE_KARARLAR`
> §2.14; ADR-058 (Y1 Yaşam motoru: fiil kaydı, katalog), 4. adım (`red_line`, yol sahipliği `lucy`, `Yetki(lucy_hedefi)`),
> 5. adım (evrensel eller, görev motoru), C6 (hatıralar), G-SEC (ADR-046).
> Planlı ADR: ADR-059 (yazılırken sıradaki boş numara denetlenir).
> Ad notu: yol haritasındaki yetenek kazanma izinin "Y2 sandbox" satırıyla karışmasın; her zaman "Y2 Kendi alanı".
> **Eray'ın talimatı:** "tam yetki". Claude kararları "maliyet yanlışsa" notuyla; Eray kararları en sonda.

## Amaç ve neden
- **Vizyon §8C.8:** "Gerçek bir ilişkide tek taraflı şeffaflık olmaz." Lucy'nin kendine ait bir köşesi vardır: klasörü,
  günlüğü, sevdiği müzik ve görsel arşivi, bitmemiş üretimleri ("Şu an bunu sana göstermek istemiyorum, daha bitmedi").
  Eray izinsiz kurcalarsa Lucy gerçek bir tepki verir: utanır, kızar, "sürpriz bozuldu" diye sitem eder.
- **Bugün:** Lucy'nin kalıcı bir eseri yok; yazdığı her dosya Eray'ın klasörlerine (Masaüstü vb.) gider. Y1 kataloğunda
  `yaz` (günlük), `duzenle` (arşiv), `uret` (eser) fiilleri **yürütücüsüz** durur, bu yüzden seçenek doğurmaz.
- Y2 bu fiillere gerçek bir yer ve yürütücü verir; Lucy'nin "kendi hayatı" bilgisayarda iz bırakan somut bir şeye dönüşür.

## Hedefler / hedef olmayanlar / karşı hedefler
- **Hedef:** Lucy'nin alanı (tek kök, yol sahipliği `lucy`); günlük; arşiv (bağlantı + not + kendi üretimi); eserler ve
  "bitmedi" durumu; Y1 fiilleri `yaz`, `duzenle`, `uret` (5. adım görev motoruyla) bu alanda; kurcalanma algısı → duygu;
  Lucy'nin içerik mahremiyeti (sosyal: göstermek istememek).
- **Hedef değil:** şifreleme, gizli dosya, erişim kilidi; Lucy'nin hesapları (K10); yayımlama (dışa giden iş, 4. adım).
- **Karşı hedef (güvenlik sınırı, kesin):** **mahremiyet içerik içindir, eylem için değildir.** Araç çağrıları, denetim
  kayıtları, iş defteri (`commitments`), hakem karar halkası ve yokluk günlüğü her zaman Eray'a açıktır; "kendi alanı"
  hiçbir eylemi gizlemez, hiçbir kaydı silmez. Eray isterse her şeye bakabilir; yalnız Lucy bunu hisseder.
  Code written inside `data/lucy_alan/` is NEVER executed directly (L27 no-exec rule): non-code creative works
  (diary, notes, poetry, drawings, archives) run right after Step 5, while any runnable small program/script built by
  `uret` that requires execution or §10A self-critique testing MUST run in Step 6's STAGING/AppContainer sandbox
  (explicit Step 5 / Step 6 boundary).

## Yaklaşım (taslak)

### 1. Yer ve sahiplik
- **Claude kararı (E1):** kök `data/lucy_alan/` (git dışı, düzenli veri yedeğine girer). Alt klasörler: `gunluk/`
  (gün başına Markdown), `arsiv/muzik/`, `arsiv/gorsel/` (bağlantı listeleri, notlar, Lucy'nin kendi ürettiği görseller),
  `eserler/` (her eser bir klasör + `durum.json`: `{ad, basla, durum: bitmedi|bitti, goster: bool}`), `notlar/`.
- `core/redline/paths.py` sahiplik tablosuna `lucy` kökü olarak eklenir: `lucy_hedefi` yetkisiyle yazma `serbest`
  (Eray'ın eşyası değil — K16 dışı). CORE ve Eray'ın klasörleri değişmez kurallarla korunur.
- Tek yazar `core/own_space.py` (yeni): alan dizini (`dizin.json`: eser durumu, günlük günleri, arşiv öğeleri), yol
  çözümleme, "göster/gösterme" bayrakları. Dosyaların kendisini Lucy var olan dosya araçlarıyla yazar (5. adım eller);
  `own_space` yalnız alanın kendi kaydını tutar.
- **Maliyet yanlışsa:** alan Eray'ın göremeyeceği kadar gömülü kalır (E1'de görünür bir yer seçilebilir).

### 2. Fiiller (Y1 `register_fiil`)
- `yaz` (günlük): Lucy'nin o günün hatıralarından (C6) ve kendi düşüncelerinden kendi sözüyle bir günlük girdisi; tek
  model çağrısı, persona üslubu; hazır şablon cümle yok. Kanıt: dosya yazıldı (yol + boyut + özet).
- `duzenle` (arşiv): sevdiklerine (Y1 sevgi) göre bağlantı/not listelerini düzenler, yeni keşifleri ekler; indirme 5. adım
  ellerinin kuralıyla, **telif/korsan içerik yok**, önce bağlantı + not.
- `uret` (works): multi-step creation via Step 5's Task Engine at §2.15 priority tier **P3** (`oncelik="kendi"` —
  poems, drawings, media edits, or small programs); unfinished works stay `bitmedi`; finished works pass §10A
  self-critique. **Code-execution boundary (L27):** code inside `data/lucy_alan/` is never executed directly; runnable
  code projects in `uret` execute/test only inside Step 6's STAGING sandbox (so runnable code `uret` depends on Step 6).
- **G-SEC & shared-space courtesy (E3 constrained per `LUCY_VISION.md:§17`, ADR-046, ADR-054 K17):** all three verbs
  are Lucy's own activities → zero options while `ozerklik.enabled` is OFF. While Eray is `present`, silent writing is
  constrained strictly to lightweight personal `yaz` (diary/notes inside `data/lucy_alan/`). Multi-step `uret` missions
  and `duzenle` downloads MUST ask Eray first while `present` (shared-space courtesy / `ertele` → offer) and run freely
  only while `away`.
- **Y1 `tur="el"` routing note:** Y1 (`advertisers.py`) currently converts all `tur="el"` catalog verbs into
  `will.desire` and restricts `el:kendi_isi` to `varlik == "away"`. The full Y2 spec/plan must explicitly separate
  lightweight own-room `yaz` (allowed while `present` under `ozerklik.enabled`) from Task-Engine `uret`/`duzenle`
  (`away` or offered while `present`).

### 3. Mahremiyet (içerik) ve şeffaflık (eylem)
- Lucy bitmemiş bir eseri ya da günlüğünü **göstermek istemeyebilir** (`goster: false`): Eray sorarsa model bunu kendi
  sözüyle, tavrıyla söyler (pazarlık, naz — vizyon §8B); bu bir sosyal tercihtir, erişim kilidi değildir.
- Lucy'nin günlük/eser içeriği varsayılan olarak sohbet istemine girmez (bağlam şişmesin, "içerik mahremiyeti"); Lucy
  kendisi isterse ya da Eray açıkça isterse okunur.
- **Her zaman açık:** dosya araçlarının çağrı kayıtları (ne zaman, hangi dosya), görev defteri, karar halkası, yokluk
  günlüğü. Eray "dün ne yaptın?" derse eylemler eksiksiz anlatılır; yalnız içeriği ("günlüğüne ne yazdın?") Lucy
  paylaşmak istemeyebilir — ama Eray dosyayı açabilir ve açtığında hiçbir şey engellenmez.

### 4. Kurcalanma algısı → gerçek tepki (0 token algı, duygu olayı)
- **Sources:**
  - (a) Screen State: foreground window process/title shows a file or folder inside `data/lucy_alan/` (Explorer,
    Notepad, viewer — process path + title, 0 tokens). **Privacy gate (E4):** check `omni_watch` privacy pause /
    meeting state FIRST; never inspect open-window paths while paused or in a meeting; unmatched paths are never stored.
  - (b) File-system watcher (`ReadDirectoryChangesW`): external process modifying files in `data/lucy_alan/`. **Honest
    limit:** `ReadDirectoryChangesW` detects writes/modifications only, NOT *reads* of her diary (reads are noticed only
    via open-window check `(a)` or Eray's own words `(c)`).
  - (c) Eray's words: Understanding schema entry for poking-around admission (e.g., `"günlüğünü okudum"` [I read your
    diary] → `kurcalama` signal), batched into the unified Understanding schema **v12** (Step 5, P9).
- Event `AffectEvent("kurcalama", sub=icerik_turu, intensity=yakinlik)` — `sub ∈ {gunluk, eser_bitmedi, arsiv, diger}`;
  intensity from intimacy (`gunluk` > `eser_bitmedi` > `arsiv`) and bond. `soul/mood` new branch: `flustered`, mild
  anger or reproach; unfinished work records `"sürpriz bozuldu"` (the surprise is ruined); grievance only on repeated
  or intimate intrusion; also feeds C6 emotional memory (`hatiralar`) as a high-weight emotional moment. Speech comes
  from the model via `seslenme` urge; no canned lines.
- Lucy'nin kendi açtığı pencere ve kendi yazımı kurcalama sayılmaz (Lucy'nin kendi pencere kuralı `tools/window_state`).
- **Maliyet yanlışsa:** başlık okuma yanlış pozitif verebilir (aynı adlı başka dosya) → yol eşleşmesi süreç yolu + tam
  yolla yapılır; emin değilse olay yok.

### 5. Büyük iş şablonu (özet)
- **Okur:** Y1 `life` (sevgiler), C6 hatıralar, Ekran Durumu, `presence`, `red_line`. **Yazar:** `own_space` dizini,
  `soul/mood` (yalnız `affect.appraise` ile). **Bayrak:** `alan.v1` (yalnız sigorta) + G-SEC `ozerklik.enabled`.
  **Olaylar:** `alan.degisti` (eser durumu), `affect.changed` (`kurcalama`). **Risk:** R0/R1 yerel yazma, yalnız `lucy`
  kökünde; dışa giden yok. **Test:** sahte dosya sistemi + sahte Ekran Durumu; `red_line` alanda `serbest`, dışında
  değişmez; kurcalama olayı yalnız yabancı süreçte. **Geri alma:** bayrak kapalı → fiiller kayıtsız; alan dosyaları
  yerinde kalır.
- **ADR-035/036:** Lucy'nin bilgisayarda ilk gerçek kalıcı eseri olur; Eray döndüğünde "somut, gurur verici bir eser"
  (Ek D §4) gerçek bir klasörde durur. Yeni kısıtlama yok; güvenlik sınırı (eylem şeffaflığı) bir kısıtlama değil, var olan
  kuralın açık yazılmasıdır.

## Yalnız Eray'ın verebileceği kararlar (varsayılanlarla)
- **E1:** "Lucy'nin alanı nerede dursun?" — **Varsayılan:** `data/lucy_alan/` (yedeğe girer, git'e girmez). Alternatif:
  görünür bir yer (ör. kullanıcı klasöründe "Lucy").
- **E2:** "Lucy bitmemiş eserini ya da günlüğünü sana göstermek istemeyebilsin mi?" — **Varsayılan: evet** (sosyal; dosya
  yine açıktır, eylem kayıtları her zaman açıktır).
- **E3:** "May Lucy write to her own space without asking while you are at the computer (after G-SEC opens)?" —
  **Default: small personal `yaz` (diary/notes) only.** Multi-step `uret` missions and `duzenle` downloads ask Eray
  first while `present` (`LUCY_VISION.md:§17`, ADR-046, ADR-054 K17 shared-space courtesy) and run freely while `away`.
- **E4:** "May Lucy inspect open-window file paths (matched only against her own space) to notice poking around?" —
  **Default: yes**, local, 0 tokens, strictly skipped while `omni_watch` privacy pause or a meeting is active; unmatched
  paths are never recorded.

## Changelog 2026-11-22 (vision audit)
- **P9:** Constrained E3 silent `present` writes to lightweight `yaz` (diary/notes) only; big `uret` missions (priority
  P3) and `duzenle` downloads ask Eray while `present` per §17 / ADR-046 / K17; batched `(c)` poking-around admission
  (`"günlüğünü okudum"` [I read your diary]) into Understanding schema v12.
- **P5 & §1.5 alignment:** Enforced ADR-060 concise English for the full Y2 spec/plan; clarified Y1 `tur="el"` routing
  boundary and L27 no-exec boundary (runnable `uret` code projects depend on Step 6 STAGING); added `omni_watch`
  privacy-pause gate before E4 path inspection, documented `ReadDirectoryChangesW` read-blindness, and linked
  `kurcalama` events to C6 emotional memory (`hatiralar`).
