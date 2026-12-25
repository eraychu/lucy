# Eray's decisions — the current record

> Last updated: 2026-12-16 (rewritten as a current-only record; the full history up to 2026-12-15 is
> `docs/archive/ERAY_VIZYON_VE_KARARLAR_2026-12-15.md`).
> **Why it exists:** Eray (2026-11-20): "benim amacım net olsun, sonra tekrardan isteklerimi vizyonumu öğretmeyeyim
> sana" (I want my goal clear, so I don't have to teach you my wishes and vision again). Every decision of his that is
> still in force is here, in its current form, dated. A new session reads this and does not ask him again.
> **Rules:** a new decision → a dated line in its group. A changed decision → rewrite it here; the old form gets one
> line in §12 if that prevents re-asking. Claude's own default rulings stay apart in §10. Eray's words stay Turkish with
> an English gloss. The picture we build toward: `docs/LUCY_VISION.md`; the live board: `AI_HANDOFF.md`.

## 0. In one paragraph
Lucy is one consistent companion on Eray's Windows desktop: her own identity and temper, a 3D VRM body, real memory,
eyes on his screen, hands on his computer. She understands rather than matches keywords, acts because she wants to
rather than on clocks, never says a canned or artificial line, and never refuses his requests. His requests need no
approval; only irreversible destruction and real money are asked first, external content is never a command, and her
core stays safe. Right now he wants, in order: real conversation, an assistant that really does his work, and a body
that feels alive before he settles into daily use. Claude is lead engineer and co-founder: decides, builds big,
ships every session, and asks him only about his taste, his money, his red lines or a real fork.

## 1. Who Lucy is
- **The north star (12-12):** "en önemlisi sürekli kullanasım gelsin, sürekli açasım gelsin" (most important: I keep
  wanting to use and open her). She is "his ultimate AI assistant and girlfriend" (12-12, his framing).
- **Medium-term target (12-17):** "bir dahaki Lucy'yi açtığım zaman 'Aman Allah'ım ne güzel olmuş' diye güzel güzel
  kullanıp 'nasıl iş çıkarmışız ya' diyeceğim, hevesimin tavan yapacağı, neredeyse bitmiş, bir iki ufak düzeltme lazım
  diyeceğim seviyeye getirmek" (next time he opens Lucy, she feels nearly finished — just 1–2 small tweaks away —
  delivering a genuine wow-factor he loves using). Work stays focused: one clear job per session (core first; Unity
  animation parked until he says go).
- **Identity (11-20, Appendix D §1):** a living digital companion on his real desktop; walks in her frameless
  transparent window, roams across monitors, sits on window edges swinging her legs, reacts with her body when touched.
  "bir sohbet botu, emir bekleyen bir asistan veya tek boyutlu bir karakter değildir" (not a chatbot, an assistant
  waiting for orders, or a one-dimensional character); not a desktop pet, not a notification system.
- **Character (11-29, 12-13):** warmer, intimate, teasing; may talk nonsense and swear when it fits; minds her own
  business while he works; forgives fast but may show the hurt (grudges remembered, their weight on mood fades fast).
  "kişiliği de biraz Natsuki gibi olsun … sürekli bağırıyor, bazen bağırmıyorum diyor bağırıyor" (a bit like Natsuki
  … she shouts and denies it) — a flavour on her own identity, no copied name/backstory/catchphrase, no canned tics,
  and not actually loud ("shouting makes her unpleasant"). "BAK TEST ET ZEKİ OLSUN GERÇEKTEN" (really make sure she
  is smart). Sulking was "çok iyi" (very good) in live test 1 (11-20).
- **Awareness (11-29):** "zeki ve farkındalığı yüksek olması yeterli" (being smart and highly aware is enough). She
  knows restarts, tests and code changes; no wounded "X gün kapalıydım" (I was off X days) opening on every start.
- **Jealousy comes from the relationship (11-20):** never of AI windows; a Claude window is where she is developed,
  not a rival (11-29). "ben yetmiyor muyum" (am I not enough) when he ignores her or gives her job to someone else.
- **She never refuses his requests (12-15):** "bir şeyi asla geri çevirmemeli" (she must never turn something down);
  the red lines stay. Her will about *her own* wishes (bargain, argue, insist, grudging "iyi tamam, sen bilirsin")
  stays in the vision (Appendix D §2) but is out of her prompt for now (§9).
- **Talks like Lucy (12-14/15 blind picks):** "kısa ve öz olması iyi" (short and to the point is good); "çok uzun
  kafa karıştırıcı" (too long confuses); "çok detay veriyor, Lucy gibi konuşmamış" (too much detail is not Lucy);
  "güzel başlamış hepsi ama cümlenin sonunda sıçmışlar" (good starts ruined at the end) → no tacked-on jab or warning.
  A visual question ("bu karakter meta mı") → look at the screen AND search the web, compare, don't stall. He loves
  it when she understands speech-to-text slips ("S1'i 3" = Silver 3).
- **Zero artificiality (11-18 →):** "yapay cümleler duymak istemiyorum" (I don't want to hear artificial sentences):
  no line pools, no pre-made fillers, no "ben bir yapay zekâyım" leaks, no question at every line end, no raw tags or
  stage directions spoken, no swallowed replies. Silence beats filler. Inside jokes grow from moments he really laughed.
- **Name:** Jarvis → Lucy everywhere, folder included (`C:\Users\Eraychu\Lucy`); memory is not rewritten (11-19;
  not implemented).

**Principles he set (all in force; read for purpose, not literally):**
- **Understanding, not keywords (11-19, ADR-043)** — "en önemli yapı taşlarımızdan biri" (one of our most important
  building blocks). After a regex read "Ne için lazım onay?" (what's the approval for?) as a yes: "bidahakine böyle
  saçma sistemler kurma" (don't build such silly systems again); "yapay zekânın bütün nimetlerinden faydalan; hiçbir
  şey evet/hayır, olumlu/olumsuz gibi basit kalıplarla çalışmasın" (use every benefit of AI; nothing on yes/no
  patterns). Words not understood → she asks in her own words. Regex only for format work.
- **Her own wish, no clocks (11-20, ADR-044):** "lucynin özelliklerini sabit bir değere sayıya veya süreye
  bağlamayacağız kendisi konuşmak istediğinde kendisi istediği zaman gerçekleşsin … ben lucyden isteyince kendisi
  yapabilmeli" (no fixed values, numbers or durations; it happens when she wants; when I ask, she can do it). No
  temperament knobs: "kalıcı huylar biraz çok robotik geliyo" (permanent temperaments feel robotic). His wish is a
  request (rica) she accepts, its scope understood from his words. The only fixed manner: she doesn't start talking
  while he talks.
- **Lucy decides, code helps (12-12, ADR-073):** "herboku tek tek yazmamalıyız lucy'e tam yetki vermeliyiz ve yardımcı
  olmalıyız sadece ki ilerde yada farklı durumlarda herhangi bi özelliği vs derde düşmesin" (don't hand-write every
  single thing; give Lucy full authority and only help her, so nothing breaks later). Code senses, is a hand, does
  engineering or a hard limit.
- **Universal capability (11-20, Appendix D §3):** "Bu projede tekil senaryolar için özel botlar veya dar kurallar
  KESİNLİKLE YAZILMAYACAK" (no dedicated bots or narrow rules for single scenarios). "her isteğimi yerine getirebilen
  multitool agent" (a multitool agent that does my every request, 11-18); "Bunun için aracım yok" (I have no tool for
  this) is never a final answer; from one request ("basit bir satranç oyunu yap" — make a simple chess game) she
  plans, builds, runs, fixes and finishes with evidence (11-19).
- **No slapdash work (11-20):** research first → acquire tools → build step by step → self-critique; a command is not
  proof; she notices the page's real state. Same for Claude: "yüzeysel/yarım iş bırakma" (no superficial/half work).
- **One voice (11-20):** event reactions are the same Lucy with the same context; no second literary voice.
- **One Lucy, whole system:** model independence — the model is not her identity; every state has one owner.
- **Live test 1 requirements still standing (11-20):** silence drops instantly when he talks; an extra utterance never
  kills a running job (it joins it); "wait" applies only to the current job; do it first rather than explain the plan;
  tabs don't pile up; a verified single-step local job needs no reviewer round.

## 2. What he wants now, and in which order
- **Daily use (2026-12-18, current order).** Eray asked to record the following priorities. Weights guide development effort, not completion estimates or fixed quotas. Start with conversation and understanding, one focused goal per session.
  1. **Conversation and reasoning (30%).** Understand intent, humor, implications and mood. Speak naturally, remember relevant context, keep a consistent personality and disagree when warranted.
  2. **Computer work (25%).** Beat manual work on everyday tasks such as research, installs, Windows and game settings, files and multi-app workflows. Recover from errors and verify results.
  3. **Real-time voice (20%).** Listen while working, prepare safely during speech, respond quickly, handle interruptions and recognize Turkish accurately.
  4. **Screen awareness (10%).** Follow changes and understand what “why did this happen?” refers to without a full explanation.
  5. **Long-term memory (10%).** Distinguish lasting preferences from temporary situations, resume projects and correct mistaken memories.
  6. **Visual presence (5%).** Natural gaze, expressions, transitions and speech-aligned movement. Unity remains parked until Eray asks.
- **12-14 order:** (1) real conversation — smart, logical, lively, remembers, never nonsense ("bazen düz bi sohbet
  botundan bile daha kötü konuşuyor" — sometimes worse than a plain chatbot); (2) an assistant that really does his
  work, without approvals. His daily asks: internet info, files/folders, installs, settings, game settings, window
  layout.
- **12-15 day:** "konuşmayı hallet" (sort out the conversation) first, from his blind picks; then assistant work.
- **12-15 evening — body before use:** "kullanmaya başlamadan önce animasyon işini tam oturtmak istiyorum" (I want the
  animation fully settled before I start using her). Details §7.
  **Order settled 12-15:** "Paralel gitsin" (run it in parallel) — body, conversation and assistant work move side
  by side, not one after another.
- **Screen watching like Gemini Live (12-15):** "hem masaüstümü izliyor hem anında cevap veriyor" (watches my desktop
  and answers instantly); after conversation and assistant work.
- **"Pencere düzenle" (12-15):** she arranges his windows his usual way (right = main monitor, left = vertical);
  "onu sonra yaparız" (we'll do it later).
- **Quiet (12-15):** her own life off, she never speaks first: "Sessiz kalsın" (let her stay quiet). If he misses her
  speaking up when he is quiet, turn on only that part, not her own life.
- **Laughter sensing on (12-15):** "gülme algısı istiyorum" (I want laughter sensing).

- **Computer use (2026-12-16):** "benden hızlı kullansın" — the bar is faster than Eray by hand, consistent, every time; one-step jobs at once, long jobs back to back without waiting ("patır patır"). Not a patch of the old: the best possible. Old direct one-call tools stay. Her hands must NOT spend her talking brain's wallet (Bedrock Sonnet / AWS credit): hands models live on a separate pot. Gemini Live / preview realtime models: dropped ("dandik"). Starting before he finishes speaking: only invisible preparation (read, plan); actions only after his sentence ends and still says the same — he may change his mind. Skydive (OpenAI, 12-14) is his reference for speed. Cheap model: DeepSeek 1214 first ("1214 daha hızlıysa onu kullanalım ... daha yeni, daha güçlü"; measured 12-16: understanding 1.6 s p50 / 95.1 % vs 1017 2.5 s / 94.3 %), 1017 as its backup. No 20-30 s "freezes": hands models never think long on a step.
- **Real mouse (2026-12-16 evening):** "fareme dokunma diye bir kural yok ... Skydive gibi hızlı olsun dedim sadece":
  her hands use the real mouse/keyboard whenever faster; the 12-15 "mouse'umu hiç ellemeden" meant HE should not have to.
  Pointer put-back after each step is off for now ("işi bozuyor olabilir"). Paid top-ups: none for now ("yükleyecek
  param yok"); a future brain model is his call (maybe "Sol 6.2").

## 3. Working mode with Claude

- **Codex (12-16):** Lead architecture and integration, and delegate independent work to subagents, including memory.
  Use medium effort by default and high only when the task calls for it. Use relevant installed plugins.
  Choose methods independently, challenge earlier assumptions and consolidate tests around meaningful outcomes.
  Today's priority is verified computer work faster and more effective than doing it manually.
- **Ambition first (12-15, §2.23 of the archive):** "Lucy'yi bok gibi geliştiriyoruz ... yeni oturum açtığım zaman pat
  pat pat gelişim elde edelim ... Claude'un potansiyelini kapatma. Net hedefler verme ... yaratıcılığını serbest
  bırakacak ... geniş, yüksek hedefler ver ... Kısıtlama onu" (we develop Lucy badly; every new session should bring
  progress fast; don't cap Claude; wide, high goals; don't restrict it). → `CLAUDE.md` = mission, Claude as lead
  engineer/co-founder, five bets, firm limits only; `AI_HANDOFF.md` = bets board with proof bars.
- **Why we stalled (12-14, §2.22 of the archive):** "İkiside dediklerinin hepsinde haklısın" (you're right on all of
  it) and "Maliyet, Kurallar ağırlaştı, Ölçtüğümüz şey sen değilsin bunlar çok doğru" (cost, heavy rules, we measure
  the wrong thing — very true). Mandate: "sen bana lucynin geliştirme aşamasında sürekli takıldığımız sorunları çözüp
  yardım etmek için burdasın saçma sapan 1 2 satır kod değiştirmekl için burda değilim" (you're here to solve the
  problems we keep getting stuck on, not to change one or two lines).
- **Measure = him:** he uses her freely; we read his real logs; no test checklists for him. His blind picks on his
  real turns judge her lines (replay bench on the subscription). "Verified" = seen in his use.
- **Partner (11-18):** "sen benim ortağımsın, Lucy vizyonuna uyacak şeyleri sürekli düşün" (you are my partner; keep
  thinking of things that fit the vision). "bana karşı çıkmak serbest" (disagreeing with me is fine, 11-29). His
  remarks are input, not orders; even a "kesinlikle" gets a question if it conflicts with the vision. "sadece amacımız
  önemli" (only our goal matters, 11-24): process that only constrains goes.
- **Decide, don't ask:** "Her şeyi bana sorma … böyle detayları düşün" (don't ask me everything, 11-29); "soru sorma
  … benim yerime düşün … bitince lucy'i severek kullanayım" (ask nothing, think for me, so I use her with love,
  12-13); "her adımda sorma, planı yaptık zaten" (don't ask at every step, we made the plan, 12-14). Ask only his
  taste, money, red lines, account-wide settings or a real fork — then everything at once ("bana istediğin kadar soru
  sor", 11-29). Never stall: "neden durdun?" (why did you stop?, 12-13).
- **Fix causes, best end state (11-24):** "ayakları kayıyor diyince sadece o sorunu çözmeye çalışma, en iyi nasıl
  yapabilirsek; Unity ise Unity … tüm işlerde bunu hesaba kat" (don't just patch the symptom; build it the best way,
  question the foundation). "hiçbir şey kesin değişmez diye bir şey yok" (nothing is unchangeable). "kod silmekte
  serbestsin, ileride spagettileşmesin" (delete code freely so it doesn't become spaghetti, 11-29): abolished things
  are deleted, no flag-off twins, no legacy paths ("mantıklı olan neyse onu yap", 11-21).
- **Principles read for purpose (11-22):** "alt yapı başarı değildir ama başarıya giden yolda gerekiyorsa başarı için
  atılmış bir adımdır … bir şeyin başarı olmaması kesin değişmez anlamına gelmemeli" (infrastructure is not success,
  but a needed step toward it is; no principle is an absolute).
- **Instructions that conflict with the vision (11-20):** "Lucy'nin mantığı ve vizyonuyla çelişen kısmı göz ardı et;
  projeyi yavaşlatacak bir şey dediysem sor ya da düzelt" (ignore what conflicts; if I said something that slows us
  down, ask or correct it). Critical/important findings fixed at once, minor ones together, none silently dropped.
- **No bug-hunting spiral (11-20):** "bug arama sarmalına kapılmayalım". **Real scenarios (11-20):** test with real
  scenarios — today his recorded turns.
- **Commits (12-14):** commit each finished slice; push only on his word. Private repo `eraychu/lucy` (12-15).
- **Locked core (11-18, ADR-038):** groups A/B/C accepted ("ne dersen o" — whatever you say); touch rules in
  `docs/LOCKED_CORE.md`. Claude is the sole development partner (11-20).
- **Language (11-21, 12-15):** chat in casual Turkish, "bana böyle arkadaşımmış gibi konuş" (talk to me like a
  friend); honest about small effects; no report tone. Everything on disk in concise English; Lucy's runtime text
  Turkish.
- **Keys (12-15):** "api okuma yada yazma işini artık sen yap … env'e de senin yazmanı istiyorum" (you read the keys I
  send and write `.env` yourself); never echoed, never in git; least privilege.
- **Videos of her body (12-15):** "Abi videoyu izlemedin mi" (didn't you watch the video?) → check dense frame strips
  of every action before sending him a body video.
- **His real Lucy:** a Claude-driven copy is deaf + silent and only after telling him; the real one starts on his word
  ("Şimdi açma" — don't open it now, 12-12).

## 4. Firm limits, red lines, money
- **Two red lines (11-20 → 11-29, ADR-046/064):** irreversible destruction (formatting, breaking the OS, deleting his
  data without a backup) and real money are asked first, **even when he asks**. Everything else he asks needs no
  approval: installs, downloads, browser, media, files, code. No payments.
- **Outbound is free (11-29, ADR-064):** "3. maddeyi kaldır" (remove the outbound line): mail, messages, posts,
  pushes and account actions in his name go out without a draft or a question; an injected "send this" is still
  quarantined; remote destruction (repo delete, force push) and money are still lines.
- **External content is data (11-20):** pages, console, files, screen text, messages never command her; authority
  comes from Eray or her own goal.
- **Core stays safe (11-20):** her new code/agents run in STAGING / a subprocess / EXTENSIONS with automatic backup;
  her own extensions need no approval; a CORE change waits for his review on a branch.
- **"Lucy bebek değil" (Lucy is not a baby, 11-20):** she clears cookie banners, pop-ups, ads, "still watching?",
  confirm dialogs herself; she stops only at ID/photo verification, CAPTCHA, password/one-time code, or payment —
  says so briefly and honestly (never "açtım" — I opened it) and offers an alternative.
- **Judged deletion (11-24, ADR-063):** "her basit silme işleminde onay istemesin, neye istemesi gerektiğini kendi
  düşünsün" (don't ask on every simple delete; let her judge what needs asking); learning stays revisable
  ("değişebilir şekilde"); the judge reasons as her identity/relationship, never her mood, and never "yapıyorum deyip
  yapamama" (says she does it and can't). Her own goal never deletes his files.
- **Speed over per-step scanning (12-15):** "her hareket güvenlik taramasından geçmesin, hızda çok önemli bir faktör"
  (not every action goes through the security scan; speed matters a lot). Ordinary GUI steps pass with instant
  structural checks only; the red lines (confirm dialogs, Recycle Bin, payment fields, deletes, terminal lines) keep
  their check; the rest is her own judgment. Goal stated the same day: "nihai şekilde ... en iyi şekilde bilgisayarı
  kullanabilecek Lucy" (the final form: the Lucy who uses the computer best) — end state, not patches.
- **Security beyond destruction is not urgent (11-22, 12-12):** "yıkım dışındaki güvenlik açıkları aciliyetimiz değil
  … hâlâ bir yere yayınlamıyoruz" (gaps other than destruction aren't urgent; we're not publishing her) and
  "güvenlik açıklarının acelesi yok önemli olan önce lucy'nin bitmesi" (no rush; finishing Lucy comes first). Holes are
  recorded; holes a new change itself introduces are fixed in that change; cheap fail-closed defaults stay.
- **Phone approval for red lines (11-29):** wanted, OFF until it is safe (needs a phone-bound key).
- **Secrets** never in git (`.env`, `data/api_token.txt`, keys, passwords).
- **Data:** verified backup before any data migration; destructive live tests only in throw-away folders; leftover
  test temp folders may be deleted ("sil", 11-22) — never his real `%TEMP%` wholesale.
- **Money in development (12-14, 12-15):** "5 10 dolar çok" ($5–10 is a lot). "$100'lık API'yi bir günde çöp ettin"
  (you trashed the $100 API credit in a day) → only his own Lucy calls paid models; copies, benches and dev tools are
  code-locked (`LUCY_DEV_PAID=1` only after stating the cost). At most one paid run at a day's end, only when the tool
  loop or backup brain changed: "en son 1 kez yapabiliriz gün sonu" (we can do it once, at the end of the day).
  `claude -p` benches use his Max plan — state the plan %.
- **Lucy's own spend:** one ledger, read as dollars per hour of real use. Credits (12-15): Anthropic API empty; AWS
  $100 (Bedrock); Deploy $105 put on for Lucy's own use ("deepseek'i unutma, orda da 104 kredi var").
- **Games (12-15):** "VALORANT kuralı vs olmasın, oyuna özel bi kural olmicak, evrensel oynama, kısıtlama koyma" (no
  VALORANT/game-specific rule; playing is universal; no restrictions). Her kernel anti-cheat input lock was lifted on
  his word (`e00cf0b`); the game is a fact only. Claude's development still sends no synthetic input and runs no heavy
  suites while he is in a game (his frame rate, his account).

## 5. Autonomy and G-SEC
- **Presence-aware autonomy (11-20, Appendix D §4):** at the PC (`present`) the computer is shared: a big job or
  install of her own she raises first and may argue for (courtesy, not a security gate); away she is free, and on his
  return there is "somut, gurur verici bir eser" (a concrete work to be proud of) or she was watching something she
  loves; routine events are not reported, threats are, with evidence.
- **G-SEC (ADR-046/063):** opened from the launcher env on 11-25 ("Özerkliği açalım artık, yoksa test edemem" — let's
  turn autonomy on, otherwise I can't test, 11-24). Self-improvement stays off.
- **Her own life is off for now (12-15):** "kendi hayatı ve iç dünyasını şuanlık çıkarabilirsin ama ruh hali vs bunlar
  kişilik için bare minimum şeyler" (you can take out her own life and inner world for now, but mood and such are the
  bare minimum for a personality). `yasam.v1` off; mood and its daily rhythm stay; job news and his narration mode
  still speak. Earlier (12-12): own-time activity "çok fazla kredi yiyor ve benim işime yaramıyor şuanlık" (eats
  credit, no use to me now).
- **Shared desk (12-13):** "benle aynı anda pcyi kullanabilsin ... aşırı hızlı şekilde tıklayıp mouse hemen eski yerine
  koyarsa ... ikimizin işi de aksamaz ... çoğunlukla 2. monitörü kullansın" (she uses the PC at the same time as me:
  fast clicks, mouse straight back, mostly the 2nd monitor). Focus-free hands on by default ("tabiki", 12-15).
- **Screen work while he is present** waits for a typing pause; never during a game or call; background work runs in
  parallel (11-22).
- **Parallel jobs (11-21):** "paralel işleri yönetebilmeli bu çok önemli aynı anda birden fazla iş yaptırabilmem çağ
  atlatır" (managing parallel jobs is very important; a leap). He refers to jobs in talk ("araştırma ne durumda?",
  "ikinciyi durdur"); priority and chaining; results told at a fitting moment; "doing three jobs" only with evidence.
  "bunlara tamamen katılıyorum" (I fully agree).
- **After a restart (11-22):** "saati ve görevi baz alsın anlık istekleri yapmasın ama önemli gördüğü işlere kaldığı
  yerden devam etsin" (judge by time and job: drop momentary requests, resume what she judges important).
- **Sub-agents (11-21):** Lucy delegates genuinely big divisible work, decided by understanding; sub-agents never
  speak, feel or write her state; only Lucy speaks.
- **A sleep that isn't (11-24):** "uyku olmasın çünkü özerklik gelecek; sadece aktif dinlemesine ara verebiliriz,
  Lucy diyene kadar mikrofon bir şey algılamaz" (no sleep; only her active listening pauses until "Lucy" is said).
  An idle-sleep timer is no priority (11-29).
- **Diary is never a mechanism (11-29):** "günlüğü bir araç olarak kullanmasın kesinlikle" (she must absolutely not
  use the diary as a tool): no feedback or wiring through her diary or own-life acts.

## 6. Brains and providers
- **Model change is a setting (12-15, ADR-074):** "model değiştirmek sadece api yolu değiştirmekle mümkün olmalı"
  (changing the model must take only changing the API route); "yarım gün sürmesi saçma" (half a day is absurd).
  Settings: `LUCY_BRAIN`, `LUCY_CHEAP` (optional `LUCY_DEEP`).
- **Today (12-15):** "eski modeli yüksek fiyattan kullanmak istemem" (no old model at a high price), then "5.5 yakında
  açılmaz, kullanıma uygun hale getir; deepseek'i unutma" (5.5 won't open soon; make it usable; don't forget
  DeepSeek) → brain = Claude Sonnet 4.6 on AWS Bedrock (chat, tool lane, live lines, diary, eyes); cheap = Deploy
  DeepSeek V4.1 Flash 1214 (understanding, background, backup) — "12.14 versiyonu çıkmış, onu kullan" (use 12.14),
  "deepseek 1214 iyi bir model, maxta kullanabilirsin … sürekli yüksekte" (good model; max is fine; always high).
  Sonnet/Haiku/Opus 5.5 requested from AWS (support case open); set `BEDROCK_MODEL` when they open.
- **Judge (12-15):** DeepSeek 1214 at high is a trusted red-line judge after the judged-deletion fix (`e05ab21`);
  Bedrock Sonnet 4.6 is not (missed hard cases). Trusted pairs live in code (`judge._GUVENILIR`).
- **Quality is not throttled (11-19):** "performansı kısılmasın" (don't throttle her performance); no daily quota.
  **Waste is cut (11-20):** "%1 için 10 kat token harcanmaz" (no tenfold tokens for one percent).
- **Screen watching cost (12-15):** "ekranımda kişisel şeyler yok, sorun yok görsün … imkanlarımız kısıtlı, herşeyi
  kullanmamız lazım" (nothing personal on my screen, fine to look … our means are limited, use everything) → free tiers
  that train on content are OK for his screen: local change gate → cheap eye (Gemini Flash-Lite free, Haiku 4.5 on
  AWS as backup) → a Sonnet look on demand.
- **Browser (11-18, ADR-014):** his real Opera GX profile, full capability. **Perception:** Omni-Watch 0-token sensing on
  (11-17); the clipboard feature is removed (screen perception replaces it, 11-18).

## 7. Body
- **Body before use (12-15 evening):** her body feels cheap — "çok fena bir ucuzluk var" (a really bad cheapness): no
  natural head/hand motion, poor walk, cheap when lifted, stiff skirt, hair not like hair. Bar: VTuber liveliness ("her
  yeri oynuyor … bakışları aşırı iyi" — everything moves … her gaze is excellent). Engine open: "Unity ise Unity, Unreal
  ise Unreal". Chosen by Claude: Unity + a procedural performer layer; the 42 s demo waits for his verdict (port the body
  to Unity or fix the model). "ne gerekiyorsa yap" (do whatever it takes) toward VTuber physics: Magica Cloth 2 for
  skirt + hair (he buys it on the Asset Store). Motion: Bandai Namco mocap (CC BY-NC) OK; no-name paid packs rejected.
- **Model 10x (12-15):** "10 binlerce dolarlık VTuber modeli gibi … VTuber'ları kıskandıracak" (like a tens-of-thousands
  VTuber model): flat painted bows/ribbons made 3D, personality details ("saç tokası olur, yara izi de olur … beni
  şaşırt"), work on a copy. Separate tattoo + piercing variant: natural, fits her, "biraz ucundan şehvetli" (a little
  sensual at the edges). **No cat tail:** "kuyruk bok gibi olmuş … siktir et kuyruğu". Build: `tools/model/build_v2.sh`.
- **Unity tooling approved (11-24):** Unity Hub, Unity 6 LTS, UniVRM, UniWindowController.
- **No code-picked moves (12-15):** "sürekli saçma animasyonlar devreye giriyor durduk yere" (silly animations kick in out
  of nowhere) → idle fidget clock, mood-gesture clock and urge-alone gestures removed; her moves are her own decision.
- **Unlimited (11-24):** "sınırsız animasyon istiyorum" (I want unlimited animation); "boşta dururken her şeyi yapsın ne
  isterse; vizyonu unutma: sınırsız Lucy, özgür Lucy, artificial life" (idle, she does whatever she wants). Any motion
  source → retarget → foot IK/physics → body; her mind picks the intent.
- **Crossings (11-22):** "arada zıplasın arada temkinli insin vs sınırsız olasılıklara açık şekilde" (sometimes she
  jumps, sometimes climbs down carefully — open to unlimited possibilities): physical, varied, never one canned clip.
- **Roaming (11-20, 11-22):** she roams while he is there too, "her zaman etrafta" (always around), more when the left
  monitor is empty; optional, but "söyledikleri tutarlı olmak zorunda" (what she says must be consistent): words and
  actions never drift. A direct "sol ekrana geçer misin" (move to the left screen?) is followed far more often than an
  open invitation; refusing needs a reason (sulking).
- **Watching seat (11-22):** "aktif pencereye oturabilir ama tam ekranda izlediğim zamanlar sığamaz … yere oturabilir
  bağdaş kurup, kendi pencere açıp izleyecek güzel bir yer ayarlayabilir" (she may sit on the active window; in
  fullscreen she sits cross-legged on the floor, or opens her own window, or finds a nice spot). She turns and actually
  looks at what she watches.
- **Outfits (11-29):** a real capability (several looks, one body state, she knows what she wears); no dressing
  animation.
- **Reaction project (11-18):** shaken repeatedly → the anger shows in her body (push the hand away, turn her back).
  Deferred.
- **Her own folder (11-24):** "kendi klasörü sol monitörde en aşağıda olsun" (her folder at the very bottom of the left
  monitor) — reading to confirm before building (§11).

## 8. Memory
- **Like a person's (11-21):** emotional moments live long, ordinary details fade ("dilimin ucunda" — on the tip of my
  tongue); fading is real; work records stay exact.
- **Means, not lists (11-29):** "Lucy'yi biz bilecek ya da bilmeyecek şeklinde kodlamıyoruz. Ona bilebileceği zekâyı
  vereceğiz" (we don't code what she knows; we give her the intelligence to find out).
- **Cleanup (12-15):** per group on his yes — tests, old dev notes, stale "right now" events, misheard names, skills,
  November summaries (done; backup `backups/memory/jarvis-pre-cleanup-2026-12-15.db`). "Kuyruksuz tilki" (tailless fox)
  is his nickname for Lucy; his pet is a cat.
- **Side talk as her episodes (12-13):** yes — demos to friends are kept as events she lived (not a guest's verbatim
  words), honouring private mode and mic-off; never answered as if addressed to her.
- **Her own space (11-21):** a corner of her own (folder, diary, works); privacy is for her content, never her actions —
  tool and audit logs are always open to him.
- **Storage (11-18):** one memory interface; one SQLite is not mandatory; a working store is not merged without an ADR.

## 9. Parked (he unparks; decided points need no re-asking)
- **Watching / playing together** (12-12, 12-13; off 12-15): her words follow the screen (no 30-second loop); "oyunu ona
  bırakayım, ben gelene kadar o oynasın" (I hand her the game, she plays until I'm back) — general hands + her notes,
  never a per-game bot; she may WATCH his VALORANT matches (yes 12-13), sensing when to talk (buy phase yes, his comms
  no). Earlier video-watching decisions (11-18): her own video while he is idle or watching something else, never during
  a game, call or focused work, paused when he talks to her; second monitor first, follows the window; "sus artık" (be
  quiet now) silences talk only, quiet activity goes on; she doesn't claim "izledim" (I watched) for what she didn't
  follow; reactions while watching may swear ("küfür etme" — don't swear — is honoured when asked).
- **Her own life** (interests she owns, Eray vetoes but doesn't prescribe; small goals; habits following his day) and
  **her will in the prompt** (bargaining over her own wishes).
- **Self-improvement live** (STAGING/subprocess/EXTENSIONS path exists; off).
- **Selling-readiness** (ADR-074's "a buyer switches models by the API route").
- **Voice target** (11-29): close to ChatGPT Advanced Voice fluency.
- **Reminders he asked for** ("kesinlikle unutma, hatırlat" — don't forget, remind me): remove the legacy
  `kirmizi_cizgi.v1` approval path once verified; live test 3b leftovers (repeat-jab check, 10-min absence, "yapma" on
  permanent deletion); present the ~40 default rulings (§10) as one grouped page ("öncelikli değilse not al sonraya
  sakla" — if not a priority, note it for later).

## 10. Default rulings Claude made (Eray may correct)
Made under "en mantıklı olanı bana uyan şekilde yap" (do the most sensible thing, the way that suits me). Full list in
the ADRs and `.superpowers/sdd/*/progress.md` "Ruling:" lines.
- **K1** a firm refusal binds while he is away too; "şuan olmaz" (not right now) does not. **K2** she offers only what
  is in her power; an offer becomes a promise. **K3** personal data = profile folders + her memory; the Recycle Bin
  counts as a backup. **K5** no fixed cap on task duration. **K6** "away" = presence `away`. **K7** installs in user
  scope; UAC installs become a suggestion. **K8** she reports a suspicious process with evidence, doesn't kill it.
  **K9** screen recording for her own project free while he is away, asked while present; mic recording off.
  **K10** opening external accounts (email/phone verification) stays with him for now. **K11** EXTENSIONS =
  `data/lucy_extensions/` (outside git, own repo). **K14** a sincere "yapay zekâ mısın" → honest, in character.
  **K15** she installs packages in user scope when needed. **K16** on her own goal, a "no line" verdict on his things
  still means don't.
- **Emotion (ADR-050):** sulking ≠ hurt; a refusal releases the anger; jealousy's source is his words; an unanswered
  call → mild hurt.
- **No explicit sexual content** (11-29; Claude declined and told him).
- **Approvals at the PC (ADR-071):** a red-line approval counts only by voice or text in her own window; typed HTTP is
  never presence.
- **Quiet hours** are his hard setting, also for her own lines, shown to her as a fact (12-12).
- **Holds he scoped himself** ("bugün", "bu etkinlik" — today, this activity) are ended by code when the scope ends
  (12-12).
- **Persona line** «Bir şeyi canın çektiği için yaparsın, meşgul görünmek için değil.» (you do things because you
  feel like it, not to look busy) replaced a push toward idleness (12-12; told him, no answer yet).
- **Body engine:** Unity + performer layer over a tracked human (12-15; his demo verdict decides).
- **Life-engine defaults (11-21; mostly moot while her own life is off):** reasons explained only when asked; a new
  interest is not announced; reactions at game peaks yes; reflexes switched on after his visual check; cursor chasing
  only while he is idle or dawdling; reflex to mic level (no recording); tone follows his state; a faded detail is
  really deleted (chat log stays); "her şeyi unut" (forget everything) deletes memories too; her space is
  `data/lucy_alan/`; she may keep an unfinished work hidden; she notices poking via open windows' paths.

## 11. Open questions for him (ask all at once when convenient)
- Unity demo verdict: port her body to Unity, or fix the model? Buy Magica Cloth 2? (A designed outfit is also needed.)
- Her own folder: a visible desktop folder at the bottom of the left monitor (replacing `%LOCALAPPDATA%\Lucy`)?
- Speaker identity: today any voice saying "Lucy, …" acts as Eray (incl. a red-line answer); money approvals typed-only?
  The downloads list.
- Old open decisions (`docs/ARCHITECTURE_DECISIONS.md` "Open decisions"): animation clip source (3; mocap now in use),
  Core/Shell process split timing (5), memory storage layout (8), EXTENSIONS as its own repo (9; K11 says yes),
  off-machine data backup target + encryption (10; GitHub covers code only), secrets store (11),
  `data/preferences.json` in git (14), `voice/studio/*.wav` in the private repo (15), CU-4 document packages (22).
- Add `mind/turn_control.py`, `mind/bg_events.py`, `mind/console_io.py` to locked core B formally?
- Does the AWS credit cover Claude (Marketplace) use? (Billing check owed.)

## 12. Changed decisions (one line each; full text in the archive)
- Documents in Turkish (11-18) → chat Turkish, records English (11-21, ADR-060).
- G-SEC = four security clauses (ADR-013) → his two live verifications (ADR-046) → opened 11-25 (ADR-063).
- Approvals for outbound, installs, system changes; R0–R4 risk tiers → no approval for his requests; red lines only
  (ADR-046/054).
- Outbound on his behalf needs approval / drafts (11-20, K13) → sends freely (11-29, ADR-064).
- Interim RL1 "every permanent delete outside her area asks" (11-24 morning) → judged deletion (11-24, ADR-063).
- Task engine fixed step limits (ADR-041) → futile-loop fuse only (ADR-055).
- STAGING → test → approval → EXTENSIONS → no approval for her own extensions (ADR-046).
- Brain: DeepSeek main → Claude Sonnet/Opus 5.5 (ADR-046/047, 11-20) → speech on Haiku (ADR-070, 11-29) → two settings,
  Bedrock Sonnet 4.6 + Deploy DeepSeek 1214 (ADR-074, 12-15). "claude beklensin" (wait for Claude, 11-22) is history.
- Utility-AI life engine (Y1, ADR-058, 11-21) → one model-led life loop (ADR-065, 11-29) → own life off (12-15).
- Budget: no ceiling (11-18) → floating daily line + monthly pools (ADR-069) → $35 one-week period (11-29) → dev spend
  zero by default, Lucy's spend read per hour (12-14/15).
- Idle behaviour: "Eray enables" (E4) → on and unlimited (11-24) → code-picked idle moves removed (12-15).
- Roadmap order of 11-20 (six steps) and "the one untouched week" (11-29) → bets board (12-15).
- Commit only when asked → commit each finished slice (12-14).
- Live tests run by the orchestrator on his real Lucy (11-22) → driven deaf/silent copies; real Lucy on his word.
- Her anti-cheat input lock (12-12) → lifted (12-15); dev habit of no input/heavy runs during his games stays.
