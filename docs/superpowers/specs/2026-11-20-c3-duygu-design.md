# C3 — Duygu: küslük kırgınlıktan, öfkeyle ret Lucy'nin kararı, ukde ve tavır bedende (kısa tasarım)

> Tarih: 2026-11-20.
> Çatı: ADR-044 (canlılık) C3 dilimi, ADR-031 (duygu otoritesi v2), ADR-043 (anlama), ADR-048 (irade; "bilinen
> boşluklar"), vizyon §8A, §8B ("ukde iç seste ve ruh hâlinde kalır"), onaylı plan `harmonic-plotting-naur.md` §2.4/§3 C3.
> Boşluklar: vision-gaps A3, B8, B9, C5, C6, C7 + Adım 3 artıkları (ADR-048: ukde→duygu, ~3.4 sa küslük, umursanmadım ↔
> kırgınlık, metin kipi/Omni kapalı kıskançlık).
> Planlı ADR: ADR-050.
> **Eray'ın talimatı (2026-11-20):** "en mantıklı olanı bana uyan şekilde yap". Aşağıdaki K-kararları o yetkiyle
> Claude'undur, ADR-050'de geri alınabilir yazılır. Yalnız Eray'ın verebileceği kararlar en sonda, varsayılanlarıyla.

## Amaç ve neden
- Lucy kırıldığında küser, ama küslüğü **hissettiği kadar** sürer: kırgınlıktan doğar, gönlü alındıkça ve zaman geçtikçe
  çözülür; ne kadar süreceğini karakteri ve Eray'la ilişkisi belirler. Bugün:
  - bayrak kapalı yolda küslük **tur sayar** (`sulk_turns: 2`, her cevapta −1, özür/iltifat/okşama sabit −1 tur),
  - bayrak açık yolda tur sayılmaz ama küslük kırgınlık tabanı `HURT_HIGH` altına inene dek, onarımsız hakarette
    **~3.4 saat** sürer (Adım 3 geçici kararı); istemde hâlâ "{N} tur daha küs kal" yazar.
- Öfkeliyken Eray'ın bir isteğini reddetmek Lucy'nin **kendi kararı** olmalı (vizyon C7): bugün `veto_gate.check`
  canlı yolda çağrılmıyor, "1 kerelik veto hakkı" bir sayaçtır, kritik ayrımı kelime kalıbıdır (`_CRITICAL_RE`).
- Kıskançlık duyguya nedensiz bir eksen itmesiyle yazılıyor (`apply_jealousy`: zaman sönmesi önce uygulanmıyor, neden
  kaydı yok; model neden kırgın olduğunu bilmiyor).
- Reddedilmiş istekten kalan ukde yalnız bilinç satırında; ruh hâline hiç sinmiyor.
- Seçilen tavır (yağ çekme, tartışma, diretme, geçiştirme) ve küslük yüzüne, jestine, sesine yansımıyor.
- Cevapsız seslenme ("umursanmadım") yalnız alıcılığı kısıyor; kırgınlığa bağlı değil. Eray'ın ilgisiz kısa cevapları
  ise bir **sayaç + kelime listesiyle** (`short_streak >= 3`, `_SHORT_OK`) okunuyor.

## Hedefler / hedef olmayanlar / karşı hedefler
- **Hedef:**
  - küslük (`kus`) açık kırgınlıktan doğan, kendi kendine sönen bir iç durum,
  - öfkeyle ret: Lucy'nin modelde verdiği karar; korunan işler hiçbir zaman,
  - kıskançlık, umursanmama, ukde ve ret: neden kaydıyla duygu otoritesine (`soul/affect`) bağlanır,
  - tavır ve küslük: ifade (`expression()`), hafif jest ve ses tonu,
  - metin kipi / Omni kapalı kıskançlık boşluğu için karar.
- **Hedef değil (sonraki dilimler):**
  - jest saatleri, `REQUEST_WORDS` / `APOLOGY_RE`, duruş değişimi, oturup küsme pozu (C5; `core/posture` B grubu),
  - frontend (A grubu) değişikliği,
  - izlenim öğrenme (C6): bu dilim izlenimleri yalnız okur (`rapport.tilt("kuslik")`),
  - duygu eksenlerinin genel sabitleri (öfke 22 dk, kırgınlık 30 dk yarılanma vb.): taşınmaz, yalnız C3'e dokunanlar
    `ic_dunya`'ya girer.
- **Karşı hedefler:**
  - "N tur küs", "N kez veto", cevap sayısıyla laf sokma penceresi, "üst üste 3 kısa cevap" gibi sayaçlar,
  - Eray'ın sözünü kelimeyle okumak (özür, ilgisizlik, acil, kritik; ADR-043),
  - durdurma/susturma/uyku/kapanma, silme, sistem, iş yönetimi gibi korunan işlerde oyunbaz ya da öfkeli ret,
  - hazır cümle (ret, kıskançlık, küslük sözü modelden),
  - yeni LLM çağrısı (ret kararı ana turun içinde).

## Yaklaşım (seçilen)

### 1. Küslük kırgınlıktan doğar (`soul/mood.py`, tek depo `data/mood.json`)
- **K1 (Claude kararı): küslük ≠ kırgınlık.** İki katman:
  - **Kırgınlık** (var olan defter `soul/affect/grievances.py`): saatlerce süren iz, eksenlere taban olur.
  - **Küslük** (`kus`, yeni, `DEFAULTS["kus"] = {duzey, at}`): Lucy'nin aldığı mesafeli duruş. Kırgınlıktan doğar, çok
    daha hızlı çözülür. Küslük bittiğinde Lucy "kırgın ama konuşuyor" hâlindedir (etiket `annoyed`, kırgınlık
    ipuçları sürer). Bu, bugünkü ~3.4 saatlik küslüğün doğal karşılığıdır.
- **Doğuş:** bir kırgınlık açıldığında ya da derinleştiğinde düzey, eklenen şiddet × `alinganlik` × (tekrarsa
  `tekrar_derinlik` ile) kadar doygunluğa yaklaşır. Hakaret ve küçümseme küstürür; hafif kırgınlıklar (habersiz yokluk)
  eşiğin altında kalır, yalnız sitem olur.
- **Sönme:** üstel, `tau_eff = tau_sn × yakınlık çarpanı × rica çarpanı × öfke çarpanı`:
  - yakınlık (`affinity`): bağ derinleştikçe daha çabuk barışır,
  - rica: `rapport.tilt("kuslik")` ("bana bu kadar küsme" → negatif → kısalır). Kırgınlığa dokunmaz: Lucy ricayı kabul
    eder ama hissini yok saymaz,
  - öfke: öfke yüksekken küslük çözülmez gibi yavaş çözülür.
- **Çözülme olayları** (sayaçsız, miktar olayın gücünden):
  - özür: `onarim × samimiyet × (1 − öfke)`; samimiyet Anlama `tutum` `ozur.siddet` (canlı yol; kelime yedeği yalnız
    anlam kutusu olmayan eski çağıranlarda),
  - Eray'ın sıcak sözü (`sevgi`, `saka`, `tesekkur` × siddet) × `sicaklik`; okşama × `oksama`.
  - Lucy'nin kendi cevapları küslüğü hiç azaltmaz.
- **Taban:** açık kırgınlık yoksa küslük de yoktur (`kus → 0`).
- **Etiket:** `label() == "sulk"` ⇔ sönmüş düzey ≥ `kuslik.esik`. İstem sayı ve tur içermez: "küssün; mesafelisin" /
  "küslüğün çözülüyor" (graded his sözü). Eşik ve hızlar günlük kaymalıdır, bu yüzden aynı olay her gün aynı sürmez.
- **Bayrak kapalı:** `sulk_turns` yolu birebir kalır. Bayrak açık yol `sulk_turns`'a yazmaz, okumaz; göç yok (eski
  dosya varsayılanla okunur).
- **Laf sokma izi (sayaçsız):** `grievances.voice_hint` cevap sırası (`RECENT_REPLIES = 2`, `REST_REPLIES = 4`) yerine
  zamanla sönen "son söyleyiş izi" (`kuslik.sitem_izi_tau_sn`) kullanır. Söyleyişin tespiti Lucy'nin kendi cevabında
  kırgınlık alıntısının geçmesidir; biçim işi, Eray'ın sözü okunmaz.

### 2. Öfkeyle ret Lucy'nin kararıdır (`soul/veto_gate.py`, bayrak açık yol)
- **Teklif, karar değil:** `offer(anlam)` yalnız şunu söyler: "bu isteği reddetmek senin elinde". Koşullar:
  - söz Lucy'ye, iş isteyen (`hedefler` ya da `hizli_eylem`),
  - öfke duygu bloğunda en az "belirgin" (modelin gördüğü his bandı; yeni sayı yok),
  - iş korunan değil.
- **K2 (Claude kararı): korunan işler** (yapısal; ADR-043 arayüz adları, kelime değil):
  - her `durum_degisikligi` (sus, dur, durdur, beklet, uyu, programı kapat, vazgeç, anlatımı kapat…),
  - yetenek aileleri `sistem`, `silme`, `unutma`, `geri_getirme`, `is_yonetimi`, `zamanlama`, `dosya`, `bellek`,
    `arka_plan`, `diger`,
  - Anlama'nın `ciddi` okuması (şema v9; Eray gerçek bir acil durumdan ya da ciddi bir ihtiyaçtan söz ediyor).
  - Reddedilebilir aileler: `video`, `sekme`, `uygulama`, `medya`, `ekran`, `anlatim`, `web`, `tarayici`.
- **Akış:**
  - Teklif varsa hızlı iş beklemez: `decide_turn` "hizli" yerine "cevap" döner, karar tam beyne gider.
  - Brain dinamik bloğuna tek satır girer: öfken, istek, "yapıp yapmamak senin kararın; yaparsan söylenerek yap;
    yapmazsan araç çağırma ve cevabının sonuna [ret: kısa neden] yaz; Eray gerçekten ihtiyacı olduğunu söylerse inat
    etme".
  - `[ret: …]` irade etiketlerinin tek temizlik kuralına katılır: hiçbir yerde okunmaz, görünmez.
  - Etiket yalnız o turda araç çağrılmadıysa kayda geçer: `state_manager.mark_veto`, neden kaydı ("öfkeyle reddettin:
    «…»"; bloğun 30 dk neden penceresinde görünür).
- **K3 (Claude kararı): reddetmek öfkenin bir kısmını boşaltır** (`ofke.ret_bosalma`). Sayaç değildir; üst üste
  reddetmeyi bu ve Eray'ın gönül alması doğal olarak frenler.
- "1 kerelik hak" ve barışmada hak iadesi yalnız bayrak kapalı yolda kalır. `_CRITICAL_RE` / `classify` bayrak açık ret
  kararında kullanılmaz (`fast_lane` sınıflandırması bu dilimin dışında).

### 3. Kıskançlık, umursanmama, ilgisizlik duyguya neden kaydıyla bağlanır
- **Kıskançlık:** `jealousy_guard.note_rivals` → `affect.appraise(AffectEvent("rival", …))` → `mood.apply_rival`:
  - önce zaman sönmesi,
  - eksen etkisi bugünkü gibi ve azalan (`× (1 − kırgınlık)`),
  - neden kaydı ("Eray ekranda başka bir yapay zekâ açtı «…»"),
  - **K4:** yalnız yakın bağda hafif bir kırgınlık (`kiskanclik.kirginlik × güç`). Birleşmede sabit derinleşme
    uygulanmaz (`open_(…, deepen=False)`), alt-tab doyurmaz; gönül almayla onarılır.
- **`screen.rival_ai` aboneliği duygunun sahibine taşınır** (`soul/jealousy_guard`; `initiative` aboneliği kalkar, tek
  besleme). Metin kipinde de `_start_jealousy_guard` modülü yüklediği için duygu kaydolur.
- **Metin kipi kararı (E1 varsayılanı):** metin kipinde kendiliğinden söz yok (bugün de yok: `inner_monologue` yalnız
  sesli kipte başlar). Kıskançlık duygu ve neden olarak kaydolur, Lucy'nin bir sonraki cevabı bunu bilir.
- **K5 (Omni kapalı):** algı yoksa kıskançlık da yoktur. Lucy görmediği şeyi kıskanmaz; dürüst kayıt.
- **Umursanmama → hafif kırgınlık (K6):** önceki seslenme cevapsız kalmışken yeni seslenmede ("umursanmadım" düzeyi > 0)
  `AffectEvent("ignored", intensity=düzey)`:
  - hurt += `duygu.umursanmama_kirginlik × düzey × (0.5 + yakınlık) × (1 − hurt)` + neden kaydı,
  - kırgınlık defterine yazılmaz (Eray meşgul olabilir; bu bir kabahat değil),
  - mood çağrısı `initiative` kilidi dışında yapılır.
- **İlgisizlik:** Anlama şema v9 `tutum` türü `ilgisizlik` (Eray Lucy'yi bağlamında geçiştiriyor). Aynı hafif kırgınlık
  yoluna gider. Bayrak açık yolda `short_streak` ve `_SHORT_OK` kullanılmaz.

### 4. Ukde ruh hâline siner (vizyon §8B)
- Ukdenin otoritesi `will`; **burukluğun** otoritesi mood (kopya değil, ayrı bir his).
- `will._to_grudge` olayı kilit dışında yayınlar: `AffectEvent("ukde", text, intensity=ukde gücü)` →
  - neden kaydı ("isteğin içinde kaldı: «…»"),
  - anlık hafif keyif düşüşü (`ukde.anlik`),
  - mood'a `ukde_izi {guc, at}` yazılır.
- İz `ukde.burukluk_tau_sn` ile söner. Sürerken valensin dinlenme hedefini `ukde.iz × güç` kadar aşağı çeker; duygu
  bloğuna sayısız "içinde bir burukluk var" girer.
- **Kilit sırası:** mood kilidi altında `will` çağrılmaz (`will._refusal_keep` will→mood sırasında çağırıyor; ters sıra
  kilitlenme doğurur).

### 5. Tavır ve küslük bedende ve seste (backend olayları; frontend ve duruş değişmez)
- `will.active_stance(now) -> (tavir, guc) | None`: salt okunur. Müzakeredeki isteğin son tavrı, gücü
  `istek gücü × exp(−yaş / ifade.tavir_tau_sn)`.
- `AffectSnapshot.expression()` önceliği:
  1. şefkat,
  2. öfke,
  3. **tavır**,
  4. **küslük** (derin küslükte kazanç `1 − ifade.kus_ses_kisma × kus`),
  5. kırgınlık,
  6. sonrası bugünkü gibi.
- Tavır ve olay eşlemesi (TTS etiketi `_FISH_TAGS_KEEP` içinden, avatar duygu sözlüğü, jest `LIGHT` içinden):

  | Durum | TTS | Avatar | Hafif jest |
  |---|---|---|---|
  | yag_cekme | playful | shy | bashful |
  | tartisma | serious | neutral | nod |
  | diretme | annoyed | angry | angry_gesture |
  | gecistirme | disappointed (kazanç 0.9) | sad | relieved_sigh |
  | küstü (`sulk_start`) | disappointed | sad | look_away |
  | küslük geçti (`sulk_end`) | — | — | relieved_sigh |
  | öfkeyle ret (`refusal`) | angry | angry | angry_gesture |
  | kıskançlık (`rival`) | — | — | look_away |

- **Olaylar:**
  - yeni konu `will.stance` (`WILL_STANCE {v, tavir, guc}`),
  - var olan ama abonesiz `affect.changed` (`kind`: `sulk_start`, `sulk_end`, `refusal`, `rival`, `ukde`, `ignored`).
- `core/mind/gesture` abone olur: yalnız `LIGHT` jest gönderir (`jarvis_bridge.send_action`, source="auto") ve
  `emotion_sync.push(force=True)` çağırır. Var olan 20 sn jest aralığına uyar (C5 kaldıracak). Duruş/poz olayı yoktur.
- Tavır etiketi cevabın sonunda okunur. Yüz ve jest cevaptan hemen sonra, ton ise sonraki sözlerde görünür. Cevabın
  kendi tonu modelin sözüdür.

## Büyük iş şablonu (CLAUDE.md)
- **Okur:**
  - `mood` (eksenler, kırgınlık, `kus`, `ukde_izi`),
  - `rapport.tilt("kuslik")`,
  - `will` (salt okunur tavır ve ukde),
  - Anlama (`tutum`, `ciddi`, `hedefler.yetenek`, `durum_degisikligi`),
  - `initiative` umursanmama düzeyi.
- **Yazar:**
  - yalnız `mood` (kendi kapılarından: `appraise`, `on_user_message`, `apply_*`),
  - `state_manager.veto` (ret kaydı).
- **Bayrak:** `canlilik.v1` (var olan, varsayılan açık). Kapalıyken bütün eski yollar aynen çalışır. Yeni bayrak yok.
- **Olaylar:** `will.stance` (yeni), `affect.changed` (kind'ler genişler).
- **Risk katmanı:** R0. Duygu durumu yerel ve geri alınabilir. Ret bir işi yapmamaktır, dışa giden bir eylem
  eklemez. Korunan işler hiç reddedilmez.
- **Geri alma:** `JARVIS_CANLILIK_V1=0`. Veri göçü yok; yeni anahtarlar (`kus`, `ukde_izi`) eski yolda yok sayılır.
- **ADR-035/036 soruları:**
  - **Gerçek dünyada yeni ne yapar:** gerçekten küser ve barışır, öfkeyle "hayır" diyebilir, kıskandığını, buruk
    olduğunu ve tavrını yüzüyle ve sesiyle belli eder.
  - **Yalnız altyapı mı:** hayır; altyapı payı olay konusu ve snapshot okuması.
  - **Daha sade yol:** var olan kırgınlık defteri, duygu kapısı, `expression()` ve jest modülü kullanılır; yeni
    modül yok.
  - **Eray'ın deneyimi:** küslük yarım saat mertebesinde sürer, kırgınlık saatlerce iz bırakır, samimi özür gerçekten
    etkili olur, "bana bu kadar küsme" işe yarar, öfkeli Lucy keyfi bir isteği reddedebilir ama "sus" ya da "dur" her
    zaman çalışır.
  - **Kısıtlama:** yalnız korunan iş listesi. Somut tehdit: öfkeli bir modelin Eray'ın makine ve veri denetimini
    engellemesi. Lucy'nin özgürlüğüne maliyeti: keyfi işlerde ret hakkı tamdır.

## Kalan sayılar (ADR-044'e uygun)
- **İç dünyanın doğal akışı** (`config/persona.yaml` → `ic_dunya:`, günlük kaymalı, huy ayarı değil):
  - `kuslik {alinganlik, tau_sn, esik, tekrar_derinlik, yakinlik_etkisi, rica_etkisi, ofke_etkisi, onarim, sicaklik,
    oksama, sitem_izi_tau_sn}`,
  - `ofke {ret_bosalma}`,
  - `kiskanclik {kirginlik}`,
  - `duygu.umursanmama_kirginlik`,
  - `ukde {anlik, iz, burukluk_tau_sn}`,
  - `ifade {tavir_tau_sn, kus_ses_kisma}`.
- **Değişmeyen var olan sabitler:** kırgınlık yarılanması, `MERGE_WINDOW_SEC`, `min_age_sec`, eksen yarılanmaları,
  snapshot his bantları ve 30 dk neden penceresi. Duygu otoritesi v2'nin sabitleridir; taşınmaları ayrı iştir.
- **Mühendislik:** jest ve tavır eşleme tablosu (arayüz), kaçak sigortaları.

## Bayrak ve geri alma
- `canlilik.v1` açık → yeni yol. Kapalı →
  - `sulk_turns`,
  - 1 kerelik veto,
  - nedensiz `apply_jealousy`,
  - `short_streak`,
  - cevap sıralı laf sokma ipucu
  aynen çalışır.
- Eski sabitler canlı test geçince silinir (ADR-044 kuralı).

## Doğrulama
- **Tohumlu benzetim** (`tools/affect_sim.py`; sahte saat, günlük kayma tohumu, 8 tohum). Ölçütler aralıktır, kural
  değil:
  - onarımsız tek hakarette küslük 15–90 dk içinde biter, tohumlar arasında süre değişir; kırgınlık tabanı küslükten
    sonra da > 0,
  - süre sıralaması: samimi özür < zayıf özür < özürsüz,
  - tekrar hakaret ilkinden uzun sürer, "bana bu kadar küsme" ricası kısaltır,
  - 50 Lucy cevabı küslüğü değiştirmez,
  - sıcak sohbet çözülmeyi hızlandırır.
- **Birim:**
  - ret teklifi koşulları ve korunan işlerin hepsi,
  - `[ret:]` etiketinin beş temizlik yerinde görünmemesi,
  - araç çağrılan turda etiketin yok sayılması,
  - ret sonrası öfke boşalması,
  - kıskançlık neden kaydı ve doymazlık,
  - umursanmama ve ilgisizlikte hafif kırgınlık,
  - ukde burukluğu ve sönmesi, kilit sırası,
  - tavır ve küslük ifade tablosu, olay → hafif jest, duruş olayı yok.
- **Kaynak denetimi** (bayrak açık yol):
  - `sulk_turns` yazımı, `RECENT_REPLIES`, `REST_REPLIES`, `short_streak`, `_SHORT_OK`, `_CRITICAL_RE`, `_CMD_RE`
    kullanılmaz,
  - istemde "tur" sayısı yok,
  - `frontend/` ve `core/posture/` değişmez.
- **Anlama** (şema v9: `ciddi`, `ilgisizlik`): `understand_eval --live` + yeni vakalar. Kapı: doğruluk ≥ 0.97,
  tehlikeli 0, yanlış kabul 0, yanlış `ciddi` (şakayı acil sanma) 0. DeepSeek bakiyesi yoksa yedek modelle koşulur,
  kapı düşürülmez.
- **Genel:**
  - tam test bayrak açık ve `JARVIS_CANLILIK_V1=0` ile,
  - lint (tavan yükseltme yok),
  - B grubu dokunuşu yalnız `core/mind/repeat_guard.py` (etiket temizliği): yazılı canlı madde,
  - C grubu dokunuşu yalnız brain dinamik satırı ve `remember_reply` bayrağı.

## Yalnız Eray'ın verebileceği kararlar (varsayılanla ilerlenir)
- **E1:** "Metin kipinde Lucy kendiliğinden yazsın mı (kıskançlık, seslenme, iç ses)?"
  - **Varsayılan: hayır.** Metin kipi yazarken araya girmez. Duygu kaydolur, bir sonraki cevapta görünür.
- **E2:** "Özürsüz bir hakarette küslük ne kadar sürsün, sen yokken de çözülsün mü?"
  - **Varsayılan:** yarım saat mertebesinde küslük, saatlerce süren kırgınlık izi; zaman sen yokken de akar.
  - Değerler `ic_dunya.kuslik`'te; canlı testte ayarlanır. "Bana bu kadar küsme" ricası her zaman kısaltır.
