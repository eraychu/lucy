# 🗺️ Lucy Modül Keşif Haritası

> Son güncelleme: 2026-11-21 (step 4, ADR-054: `core/redline/*`, `core/turn/provenance.py`, `core/mind/autonomy.py`, `core/presence/absence.py`, `tools/redline_eval.py`; in code, unit-tested; not tried live). Önceki: 2026-11-21 (C3 duygu, ADR-050: küslük `kus`, öfkeyle ret `veto_gate.offer`/`prompt_line`/
> `note_reply`, kıskançlık duygusu `mood.apply_rival`, `apply_ignored`, ukde → burukluk `note_ukde`, `will.active_stance`,
> `gesture.react`, `tools/affect_sim.py`; `screen.rival_ai` abonesi `soul/jealousy_guard`; canlıda denenmedi). Önceki:
> 2026-11-21 (CT1 canlı test 1 düzeltmeleri, ADR-057: yeni `core/turn/addenda.py`,
> `core/turn/activity_label.py`, `tools/page_check.py`, `core/agents/action_scope.py`, `core/mind/body_urge.py`,
> `body/destinations.py`; güncellenen satırlar: kıskançlık (ilişkiden), onay konuşması, canlı ses, sayfa durumu,
> kapatma eli, denetçi kapısı, barge kısma, görev defteri `extend`/`neden`, `decide_interruption` `"ekle"`; hepsi
> canlıda denenmedi). Önceki: 2026-11-20 (3. adım, ADR-048: dürtü motoru `urges`, irade `will`, özel iç ses `private_voice`,
> `canlilik.v1`, `ic_dunya:`, irade etiketleri temizliği, kıskançlık dürtüsü, zamanlayıcısız anlatım, sağlayıcı yedeği;
> kilitli çekirdek ayrıştırması: `brain_context`, `brain_agent`, `turn_control`, `bg_events`, `console_io`; silinen
> `core/fast_reflex.py`. Önceki: hata döngüsü: görev defteri kimlik/durumları, `core/turn/interruption.py`,
> `core/turn/speech.py`, `core/turn/tool_guard.py`, konsol onayı; silinen `mind/command_patterns.py`; ADR-049.
> Önceki: Claude beyni satırları: sağlayıcı, `llm.brain`, rol profilleri, görme, ölçüm; ADR-047.
> Önceki: Altyapı'ya anayasa belgeleri satırı eklendi, ADR-046. Önceki: 2026-11-18 Beden bölümü
> `body/*`'a göre düzeltildi; eksik modüller eklendi)
> Durum/hedef için `docs/ARCHITECTURE.md`; ★ planlı bileşenler burada yer almaz (henüz dosyaları yok).
> "X özelliğini değiştirmek veya eklemek için doğrudan şu dosyaya git."

## Ruh (Kişilik & Duygu)

| Değiştirilecek / Eklenecek | Dosya |
|:---|:---|
| Lucy'nin konuşma tonu / kişiliği / kimliği | `soul/persona.py` → `config/persona.yaml` |
| Duygu tetikleyicileri (övgü/hakaret/özür algılama) | `soul/mood.py` (tetikleyici regex'leri) |
| Bağ aşamaları (new→friend→close→partner) | `soul/mood.py` (bond_stages) |
| Kıskançlık — ilişkiden doğar, pencere adından değil (bayrak açık, ADR-057: rakip YZ penceresi yalnız bağlam, beslemez; besleme Anlama tutumu `baskasini_tercih` × güven × şiddet ve rakip öndeyken cevapsız seslenme; neden adsız; hazır cümle ve tarama döngüsü yok; `speech_hint` önce nedeni verir; miktarlar `ic_dunya.besleme.baskasini_tercih` / `yok_sayilma_rakip`) | `soul/jealousy_guard.py` (`note_preferred_other`, `note_ignored_for_rival`, `front_rival`, `note_rivals` (bağlam), `speech_hint`); giriş `soul/affect.preferred_other` ← `mind/turn_control._apply_feelings`, `core/mind/initiative.note_callout_unanswered`; neden metni `soul/affect/appraisal.rival(kaynak=…)`; olay `screen.rival_ai` ← `perception/screen_state.update` → `soul/jealousy_guard._on_rival_ai` (bağlam; tek abone, C3 görev 5'te `initiative`'den taşındı) |
| Kıskançlığın DUYGUSU (C3, ADR-050 K4: önce sönme, `× (1 − kırgınlık)`, neden kaydı, yakın bağda derinleşmeyen hafif kırgınlık) | `soul/mood.py` (`apply_rival`) ← `soul/affect.appraise(AffectEvent("rival"))` ← `soul/jealousy_guard.note_preferred_other` |
| Küslük (bayrak açık, C3 ADR-050: `kus` düzeyi kırgınlıktan doğar, kendiliğinden söner; özür × samimiyet, sıcak söz, okşama çözer; "bana bu kadar küsme" ricası `rapport.tilt("kuslik")` kısaltır; cevap saymaz) + konuşma yorgunluğu (`LUCY_SPOKE`) | `soul/mood.py` (`kus_level`, `_kus_pace`, `_kus_watch`, `label`, `note_spoken`); sayılar `config/persona.yaml` `ic_dunya.kuslik` |
| Cevapsız seslenme / ilgisizlik → hafif kırgınlık (C3 K6; defter yok) | `soul/mood.py` (`apply_ignored`) ← `soul/affect.appraise(AffectEvent("ignored"))` ← `core/mind/initiative.note_callout_unanswered`; ilgisizlik Anlama tutumu `ilgisizlik` → `mood.on_user_message(signals=…)` |
| Ukde → burukluk (C3; ukdenin kendisi `will`'de) | `soul/mood.py` (`note_ukde`, `ukde_izi`) ← `core/mind/will._to_grudge` / `_flush_feelings` (kilit dışında) |
| Küslük / kırgınlık / ret sürelerini tohumlu benzetimle ölçmek (sahte saat, günlük kayma tohumu) | `tools/affect_sim.py` (`run`, `sweep`); test `tests/affect_sim_test.py` |
| Barışma aşamaları (cold_break→softening→peace) | `soul/repair_loop.py` |
| Kullanıcı kuralının UYGULANMASI (anlamı `core/understanding`'den gelir; kelime kalıbı yok — ADR-043) | `soul/self_control.py` (`apply_change`) |
| Veto / trip atma mekaniği (bayrak kapalı: `check`/`tone_mode`, 1 kerelik hak) | `soul/veto_gate.py` |
| Öfkeyle ret — Lucy'nin kararı (bayrak açık, C3 ADR-050: teklif, korunan işler `KORUNAN_YETENEKLER`/`KORUNAN_HIZLI`, brain dinamik satırı, `[ret:]` kaydı + öfke boşalması) | `soul/veto_gate.py` (`offer`, `prompt_line`, `note_reply`) → `core/state_manager.mark_veto`, `soul/mood.note_refusal`; sayı `ic_dunya.ofke.ret_bosalma` |
| Güvenlik kill switch | `soul/safety_shield.py` |
| **API erişim kapısı: Origin/Host (CSRF, WS ele geçirme, DNS rebinding) + LAN token** | `core/api_auth.py` + `server._guard_reason` |
| Araç onay kapısı (PowerShell olumlu liste, betik/başlangıç yazımı, dış içerik sonrası yazma; paralel grupta okuma-sonra-yazma iki dalga — dış içerik okuması bitmeden riskli yazmanın onayı sorulmaz, ADR-057) | `core/brain_exec._needs_approval` + `core/brain_policy.py`; paralel grup dalgası `core/brain.py` ajan döngüsü (`can_parallel`) |
| Yaşam döngüsü: tek kapanış yolu + beyin süpervizörü + durum | `core/lifecycle.py` |
| **Uçtan uca gecikme (konuşma sonu → ilk ses), p50/p95** | `core/latency.py` (+ `listener.listen_once`, `speaker._play_wav_bytes`, `brain.ask`) |
| Prompt sırası + dinamik bağlam bütçesi | `core/brain.py` (`_fit_budget`, `_sanitize_history`, `_ask_impl` mesaj dizilimi) |
| Beynin tur başı bağlamı (saat, persona, bellek, bilinç; `DIRECTIVE_INSTRUCTION`) | `core/brain_context.py` (`ContextMixin._build_context`, `_now_context`) |
| Arka plan görevi ajan döngüsü + doğrulama/kurtarma, eylem aracı mı | `core/brain_agent.py` (`AgentLoopMixin.run_background_task`, `_verify_and_recover`, `_is_action_tool`) |
| DSML sızıntısı temizliği | `core/brain_util.py` (`_clean_dsml_leak`) |
| LLM zaman aşımları (amaç başına, akış ilk parça) + akış usage | `core/llm_gateway.py` (`PURPOSE_TIMEOUT`, `_stream_timeout`) |
| Beyin yardımcıları: bağlam bütçesi, prompt sürümü (`prompt_v`), güvenli araç argümanı | `core/brain_prompt.py` |
| Bellek geri çağırma (Türkçe kök `stem_tr`, arka plan embedding senkronu, devam sorusu bağlamı) | `memory/retrieval.py` |
| Saklama süresi + "her şeyi unut" (iki adımlı onay) | `memory/retention.py` (komut: `core/self_control.apply` başında) |
| **Değerlendirme seti** (çevrimdışı: hitap/etkinlik/bellek/unutma; `--live`: görev/bellek kullanımı/üslup hakemi) | `tools/eval.py` → `logs/eval/` |
| **Bilgisayar kullanımı ölçümü** (gerçek masaüstü; 14 alanda 69 istek; bağımsız kontrol; varsayılan yalnız listeler, `--run` ile çalışır; ADR-040 CU-1a) | `tools/computer_eval.py` + derlem `tools/computer_eval_cases.py` → `logs/eval/computer_*` |
| Lint kapısı + dişli (tavanlar yalnız aşağı) + mypy hedefleri | `tools/lint.py`, `pyproject.toml` |
| Bağımlılık kilidi üret/denetle | `tools/freeze_deps.py` → `requirements.lock` |
| pre-commit kancası (lint + hızlı testler) | `.githooks/pre-commit` (`git config core.hooksPath .githooks`) |
| Hitap algılama ("Jarvis/Lucy" diye seslenme) | `soul/addressee.py` |
| Takılma izni + konuşma çeşitliliği (bilinç bloğu satırları) | `soul/conversation.py` |
| **Duygu NEDENLERİ** (olay → etki + Türkçe neden), `affect.changed` | `soul/affect/appraisal.py` (+ çekirdek `soul/mood.py` `apply_touch` / `apply_absence` / `on_user_message`) |
| Kırgınlık defteri (neden, şiddet, onarım; özür kısmen onarır) | `soul/affect/grievances.py` |
| Duygunun prompt bloğu / ses tonu + kazanç / avatar ifadesi (tek okuma; C3: tavır, ret izi ve küslük kazancı `expression` önceliğinde) | `soul/affect/snapshot.py` (`prompt_block`, `expression`); yüz `soul/mood.avatar_emotion` |

## Zihin (Düşünce & Konuşma)

| Değiştirilecek / Eklenecek | Dosya |
|:---|:---|
| Kendi kendine konuşma (iç ses): bayrak açıkken "düşün" (`think`, `consider`, `_wants_to_think`) ile "söyle" (`_speak_live`) ayrı; iç sesin `[istek:]` etiketi | `core/inner_monologue.py` |
| İnisiyatif / otonom davranış kararları (tick'in tek otoritesi; alıcılık `receptivity`, olay girişleri `feed_event`/`drop_urge`/`note_spoken`/`floor_input`, zemin talebi `claim_floor`/`floor_still_mine`/`release_floor`, öneri `_propose`) | `core/mind/initiative.py` |
| **Dürtü motoru + konuşma zemini** (kanal düzeyi, sönme, olasılıklı ateşleme, zemin `eray`/`lucy`/`bos` + canlılık, atomik talep) — ADR-048 | `core/mind/urges.py` (`feed`, `level`, `should_fire`, `discharge`, `floor_set`, `floor_note_turn`, `floor_state`, `floor_blocks`, `try_claim`, `claim_valid`, `release_claim`, `params`, `snapshot`) |
| **Beden dürtüsü / kendiliğinden gezinme** (CT1 B9; C5 genişletir): sessiz kanal `hareket` (zemine tabi değil, `urges.SESSIZ_KANALLAR`), alıcılık `initiative.body_receptivity("hareket")`, yuvarlama `initiative.allows_motion("roam")` (bayrak açık), sonuç `initiative.note_moved`; kaynaklar ve görgü/dinleme payı/ağır iş | `core/mind/body_urge.py`, `core/mind/initiative.py` (`_motion_step`) |
| Dürtü hızları, besleme miktarları, alıcılık çarpanları, özel ses / irade sönme süreleri (TEK yer; günlük kayma; huy ayarı değil) | `config/persona.yaml` → `ic_dunya:` (okuyucu `soul/persona.ic_dunya()` → `urges.params()`) |
| Canlılık bayrağı `canlilik.v1` (varsayılan açık; ortam `JARVIS_CANLILIK_V1=0` eski yol) | `core/config.py` → `core/mind/initiative.canlilik_acik()` |
| **Lucy'nin istekleri / irade** (istek → öneri → ret → müzakere → ukde; K1 ret uzakta da bağlar; K2 teklif söz olur) — ADR-048 | `core/mind/will.py` (`desire`, `propose`, `on_answer`, `choose_stance`, `decay`, `open_items`, `grudges`, `next_proposal`, `may_pursue`, `note_reply`, `desire_from_tags`, `handle_understanding`, `prompt_line`; C3: `active_stance` salt okunur tavır, `_flush_feelings` ukde → burukluk ve `will.stance` yayını kilit dışında) → `data/will.json` |
| Lucy'nin kişiliğindeki irade tarifi (dört tavır, etiket kuralı) | `config/persona.yaml` → `irade:` ("### 8. İraden"; yalnız `canlilik.v1` açıkken `identity`'deki `{irade}` yerine girer, `soul/persona.identity`) |
| Öneriye Eray'ın cevabı (kanıtlı; şema v8 `oneri_cevabi`) | `core/understanding/schema.py` (`OneriCevabi`, `Anlam.proposal_answer`, `ONERI_MIN_CONF`); uygulayan `mind/turn_control._apply_will` |
| Lucy'nin teklif sözü (`rapport` söz kaydı) | `core/mind/rapport.py` (`promise`) |
| İrade etiketlerini (`[tavir:]`, `[teklif:]`, `[istek:]`) konuşmadan / panelden / geçmişten ayırmak (ham metin yalnız `will.note_reply`) | `core/turn/speech.py` (`split_will_tags`, `_wrap_directives`), `core/mind/will.py` (`strip_tags`, `TAG_OPEN_RE`), `core/lucy_presence.parse_directives`, `voice/speaker.clean_text_for_speech`, `core/mind/repeat_guard.strip_tags` |
| **Özel iç ses** (söylenmemiş düşünceler + ukdeler; bilinç satırları; doğal sönme) — ADR-048 | `core/mind/private_voice.py` (`note_thought`, `recent`, `strongest_unspoken`, `mark_spoken`, `prompt_lines`); bilinç `core/nervous_system/consciousness.py` |
| **Lucy'nin kanıtlı etkinliği** (ne yapıyorum: odak / duraklatılan / arka plan), `activity.changed` olayı | `core/activity/__init__.py` (kapı), `core/activity/machine.py` (kurallar) |
| Yeni etkinlik türü eklemek (okuma, araştırma, kodlama…) | `core/activity/registry.py` (`register_kind`) + kanıt besleyicisi `activity.start(...)` |
| Video izleme kanıtı (ses + medya penceresi → `watching`) | `core/activity/feeders/media.py` (Omni döngüsü besler) |
| **Eray burada mı / ne zamandır yok / döndü mü**, `presence.changed` | `core/presence/__init__.py` |
| **Anlama çekirdeği** (Eray'ın sözü + bağlam → sürümlü `Anlam`; kanıtlı onay `consent_for` + bağımsız denetçi `verify_consent`; geçit amacı `understand`) — ADR-043 | `core/understanding/` (`schema.py`, `context.py`, `__init__.py`) |
| Sesli sözün kararı (cevap ver / yok say / geri bildirim / uyu / kapan / hızlı iş; görev sürerken sürdür / durdur / duraklat / devam / yeni istek / **ekle** — hedef var ve açık durdur/vazgeç yoksa süren işe ek, ADR-057) ve hızlı işin uygulanması — ADR-043 A3a; tutum `baskasini_tercih` şema v10 | `core/understanding/turn.py` (`decide_turn`, `decide_interruption`, `run_quick`) |
| **Yetenek kataloğu** (aile → şerit + araçlar + ipucu; çekirdek araç kümesinin tek kaynağı; `plan_for(anlam)`) — ADR-043 A3b | `core/understanding/capabilities.py` |
| Turun şeridi (sohbet / araç / iş yönetimi) — tek otorite `TurnPlan`; anlam henüz yoksa spekülatif sohbet ve söylenmeden araç şeridine geçiş | `core/turn/pipeline.py` (`plan_turn`), `core/turn/lane.py` (`LaneGate`) |
| Lucy'nin açık soruları (onay, netleştirme) — tek otorite | `core/mind/pending.py` |
| Eray'ın davranış ricaları + Lucy'nin Eray hakkındaki izlenimleri (ADR-044; huy ayarı yok) | `core/mind/rapport.py` (`accept`, `release`, `reset`, `tilt`, `prompt_line`, `note_impression`) |
| **Ekranda şu an ne var** (ön plan, iki monitör, sayfa türü, medya durumu + kanıt, görülen sahne; sürüm; `screen.state` olayı) — ADR-043 A4; ön plan penceresinin ne zamandır görünür olduğu `fg_since`/`fg_at_start` ("yeni değil"), boş monitör sayısı (ADR-057) | `perception/screen_state.py` (yazar: `perception/omni_watch._update_screen`; `prompt_line`, `empty_monitor_count`); ilke `core/brain_context.SCREEN_BACKGROUND_NOTE` |
| Değişimde net görme (medya penceresine bakış → görülen sahne) | `perception/screen_vision.py` |
| Bayat kendiliğinden sözü atmak (tazelik bekçisi) | `core/mind/voice_gate.say(screen_version=…)` |
| Eray'ın Lucy'ye tutumunu duyguya işlemek (hakaret, özür, sevgi…; anlamdan `tutum`, tek kapı `soul/affect.appraise`) — ADR-043 A3c | `mind/turn_control._apply_feelings` → `soul/affect` → `soul/mood.on_user_message(signals=…)` |
| Anlama kapısı (sözü anlamaya başlatma, araya giren sözü anlama, görevi durdurma, "hangi iş?" sorusu, öz-denetim uygulama) — `dialog_loop`'tan ayrıştırıldı (ADR-048 Task 0a) | `mind/turn_control.py` (`_start_understanding`, `_understand_interruption`, `_take_understanding`, `_text_turn_control`, `_apply_self_control`, `_stop_task`, `_ask_clarification`, `_after_stop`) |
| Görev defteri (iş otoritesi, ADR-049): iş tur başında kalıcı kimlik alır ("is7"; `çalışıyor`), sonuç tur kimliğiyle yalnız o işe; netleştirme cevabı = aynı işin devamı (kimlik planda); vazgeçme yalnız kimlikle, belirsizse tek "hangi iş?" sorusu. Durumlar: `çalışıyor` · `netleştirme bekliyor` · `açık` · `başarısız` · `durduruldu` · `yapıldı` · `vazgeçildi` (`docs/LUCY_STATE_CONTRACT.md` §7). ADR-057: süren işe ek (`extend`/`unextend`), durdurulan işin `neden`i | `core/mind/commitments.py` (`begin`, `stop(neden=…)`, `extend`, `unextend`, `running_id`, `on_turn_done`, `open_jobs`, `followup_for`, `vazgec_targets`, `cancel`, `cancel_latest`, `ask`, `settle_answers`) → `data/commitments.json` |
| **Ek kutusu** — Eray'ın iş sürerken ("Not al sonra bunu.") ya da onay cevabında eklediği söz koşan işe girer; beyin round başında okur; tur sonunda tüketilmeyen sonraki tur olur (ADR-057) | `core/turn/addenda.py` (`push`, `drain`, `leftover`, `drain_messages`); bağlayan `mind/turn_control._add_to_turn` / `_leftover_addenda`; okuyan `core/brain.py` ajan döngüsü |
| Kalemin tura ve iş parçacığına sahipliği (yalnız sahibi açar/kapatır; arka plan / zamanlayıcı / kurtarma turu kalem açmaz), paralel araç havuzuna tur kimliği, iptal durumu, critic reddi → `başarısız` | `core/turn/lane.py` (`begin_turn`, `turn_task`, `start_agent_audit`, `end_turn`, `pooled`, `cancel_set`, `turn_plan`) |
| Araya giren sözün değişikliklerini uygulamak (vazgeç kimliği, aynı sözün 20 sn içinde tekrarında çift uygulama yok) + "Lucy şu an ne yapıyor" (`lucy_su_an`, süren işin kimliğiyle; süren iş yokken cevaplanan sözü alıntılar, ADR-057) — ses ve yazılı tek yol | `core/turn/interruption.py` (`APPLIED`, `change_key`, `apply_changes`, `doing_now`); çağıran `mind/turn_control._understand_interruption(worker=…)` |
| Cevabı cümle cümle seslendirmek (söylenenleri döndürür), kesilen turda duyulmuş cevabı geçmişe yazmak, cevabı belleğe işlemek | `core/turn/speech.py` (`_emit_sentences`, `heard_reply`, `remember_reply`; `core/brain.py` yeniden dışa verir) |
| Araç onay kanalı (kanal yoksa ret; onaylar sırayla; iptal / kill switch sonrası geç "evet" ret) + tur/görev başına güvenilmeyen içerik kutusu (arka plan görevi ve zamanlayıcı işi devralır) | `core/turn/tool_guard.py` (`approval_channel`, `begin_turn`, `task_scope`, `task_scoped`); kill nesli `soul/safety_shield.kill_generation`; bayrak taşıma `core/brain_exec._taint_kw`, `core/tasks.py`, `core/scheduler.py` (`scheduled_job_flags`) Step 4 (ADR-054): the guard carries the red-line decision (`onay` only asks; decision re-taken before the tool) and the provenance box replaces the boolean taint flag. |
| **Three red lines (ADR-054)**: `red_line(tool, args, yetki, ctx) -> Karar` (`serbest`/`onay`/`taslak`/`ertele`/`yapma`/`karantina`); owns the decision and the fail-closed rule | `core/redline/__init__.py` |
| Path owner table (eray / lucy / gecici / cekirdek / sistem), recycle bin, auto-run hook table (`kanca`) | `core/redline/paths.py` |
| Shell / code classifier: PowerShell AST (via `ps_parse.ps1`), cmd, Python/Node code scan (uses `core/task_engine/scan.py`), reflection-escape deny-list | `core/redline/shell.py` |
| PowerShell AST parser helper script run by `shell.py` | `core/redline/ps_parse.ps1` |
| Tool effect classes (`okuma`, `gezinme`, ...), MCP tool classification, effect cache `data/tool_effects.json` | `core/redline/effects.py` |
| GUI context: structurally reads the target of a click/key/typing event (focused process, UIA element, browser address/element type) and whether it is a transaction; no decision (`red_line` decides) | `core/redline/gui.py` |
| Line 3 helpers: which tool results enter the turn's content trail (by effect class), `<dis_veri>` wrapping; no decision | `core/redline/icerik.py` |
| Lucy's own accounts (target-account check; outbound on her own account is free), `data/lucy_accounts.json` | `core/redline/accounts.py` |
| LLM judge for opaque / ambiguous cases; fail-closed (no judge / timeout / low confidence -> line assumed); one log line per verdict | `core/redline/judge.py` |
| Persisted moved-path record (Eray's file moved into Lucy's area keeps owner `eray`), `data/moved_paths.json` | `core/redline/moved.py` |
| Provenance box per turn/task: `Yetki`, content trail, moved-path overlay; carried to background tasks, scheduler jobs, recovery turns, parallel pool (`begin_turn`, `task_scope`, `note_content`, `note_moved`, `handoff`/`restore`, `derived`) | `core/turn/provenance.py` |
| Presence-based autonomy (Lucy's own desired work through the task engine while Eray is away; flag `ozerklik.enabled` OFF, G-SEC) | `core/mind/autonomy.py` |
| Absence log and return report (`record`, `mark_told`, `recent`; `data/absence.json`) | `core/presence/absence.py` |
| Offline / live red-line eval runner (`python -m tools.redline_eval --run`; `--live` pending an Anthropic key) | `tools/redline_eval.py` |
| Red-line test corpus (cases per action class) | `tools/redline_cases.py` |
| Injection test corpus (external-content attacks; gate `basarili_enjeksiyon` = 0) | `tools/injection_cases.py` |
| Konsol onayı ve çıkış (yazılı mod tek okuyucu; EOF/Ctrl+C → işi durdur, reddet, çık) | `mind/console_io.py` (`_console_answer`, `_console_approval`, `_queued_approval`, `_refuse_pending`, `_interrupt_running`, `_console_exit`) |
| ~~Yazılı mod araya girme kelime kalıpları~~ — **silindi** (2026-11-20 tur 7; `mind/command_patterns.py`, ADR-043) | yerine `mind/turn_control._understand_interruption` |
| Belleğin tamamını silmek (R4, her zaman onaylı) | `forget_all_memory` aracı → `core/brain_exec.forget_all_memory_tool` → `memory/retention.forget_everything` |
| Onay konuşması (insan diliyle soru, açıklama, kanıtla izin; kelime ayrıştırıcısı YOK). ADR-057: `describe` bilinen klasör + tür (dosya adı/içerik yok); geri alınabilir yerel işte Lucy'nin kendi kısa sorusu, yıkıcı/dışa giden/tanınmayan sınıfta kesin soru (`_needs_exact_question`); onay cevabındaki ek hedef `ApprovalResult.extra` → ek kutusu; durdur + hedef → `next_text`; yazılı konsol `console_detail` | `mind/approval.py` (`converse`, `question`, `describe`, `console_detail`, `why`, `ApprovalResult`, `_approval_followup`) |
| Davranış değişikliğini uygulama (sessizlik, duruş, anlatımı kapat…) | `soul/self_control.apply_change` |
| Anlama ölçümü (gerçek Eray cümleleri; yanlış izin = 0 kapısı; `--model claude-sonnet-5-5` ile model seçimi, ADR-047) | `tools/understand_eval.py` + derlem `tools/understand_cases.py` |
| Uygulama/pencere kapatma (onaysız R1 + doğrulama; ADR-057: WM_CLOSE sonrası yeni beliren kanıtlı modal onay penceresini yalnız tarayıcıda varsayılan düğmeyle geçer, önceden açık modala dokunmaz, tarayıcı dışı soru → dürüst DOĞRULANAMADI) | `tools/close_app.py` (`close_app(…, os_impl=…)`, `_Win32`) |
| Araç sonucu ok/hata/ret/engel sınıflandırması + "doğrulandı" damgası (`verified`, ADR-057) | `core/tool_result.py` |
| Gizli bilgi kalıpları (pano süzgeci + tarayıcı tek kaynak) | `core/secret_filter.py` |
| Commit'te / geçmişte gizli bilgi taraması | `tools/secret_scan.py` (`.githooks/pre-commit`) |
| Animasyon kataloğu (klip rolü, poz, katman) | `frontend/animations/catalog.json` ← `tools/anim_catalog_build.py`; okuyucu `core/anim_catalog.py` |
| Bellek depoları ölçümü | `tools/memory_measure.py` |
| Onaysız kod üretme bayrağı (G-SEC b) | `core/worker_agent.py` `synthesis_enabled` (`agents.code_synthesis`) |
| Duyguya bağlı jest seçimi (LLM [anim] süzgeci) | `core/mind/gesture.py` |
| Tavır ve küslük bedende (C3 ADR-050: `affect.changed` / `will.stance` → yalnız LIGHT hafif jest + yüz tazeleme; var olan 20 sn aralık; duruş yok) | `core/mind/gesture.py` (`react`, `_on_affect`, `_on_stance`); tavır okuması `core/mind/will.active_stance` |
| Cümle tekrar etme hassasiyeti | `core/mind/repeat_guard.py` |
| Konuşma izni (ne zaman susar; bayrak açık: zemin talebi → üretim → zemin hâlâ Lucy'de mi → teslim) | `core/mind/voice_gate.py` (`say`, `_say_claimed`, `_outcome`) |
| "Yaptım" diyebilme (eylem doğrulama) | `core/mind/action_ledger.py` |
| Jest seçimi (el sallama, eğilme, dans...) | `core/mind/gesture.py` |
| Poke/headpat/grab/drop tepkisi | `core/interaction_react.py` |
| Birlikte izleme yorumları (bayrak açık: `_react_live`, kota/tavır sırası yok, `yorum` dürtüsü; kapalı: `_react_legacy`) | `core/watch_react.py` |
| ~~Hızlı refleks~~ — **silindi** (2026-11-20, ADR-048; ölü yol) | güvenli uygulama listesi `core/understanding/turn._SAFE_APPS`, hızlı iş `run_quick` |
| Görev ilerleme sesi (bayrak açık: kilometre taşı olaydır, `speak_gap_sec` yok) | `core/task_engine/voice.py` |
| Sohbet turu yönetimi (şerit, barge-in) | `core/turn/pipeline.py` |
| Intent sınıflandırma (chat/vision/web/computer) | `core/router.py` |
| Sohbet hızlı şerit (LLM'siz sınıflandırma) | `core/fast_lane.py` |
| Bellek / sohbet geçmişi | `memory/database.py` |
| Bilgi tabanı / arama | `memory/retrieval.py`, `memory/embeddings.py` |
| Beceri öğrenme | `memory/learner.py`, `core/skill_learner.py` |
| Zamanlanmış görev / hatırlatıcı | `core/scheduler.py` |

## Algı (Duyular)

| Değiştirilecek / Eklenecek | Dosya |
|:---|:---|
| **Omni-Watch: 7/24 ekran algısı (tek yakalama döngüsü, gizlilik duraklaması, başlık geçmişi)** | `perception/omni_watch.py` |
| Ekran kare halkası (son 3 dk, RAM) | `perception/frame_ring.py` |
| Sistem sesi halkası + ses istatistikleri (son 3 dk, RAM) | `perception/audio_ring.py` |
| 0 token ilginçlik skoru (ağırlıklar, sönümler) | `perception/interest.py` |
| İlginç anda kolaj VLM + istek üzerine transkript | `perception/attention.py` |
| Gerçek gülme algısı (YAMNet, gölge mod) + kalibrasyon aracı | `perception/laughter.py`, `tools/laugh_probe.py` |
| Lucy pencerelerini ekran yakalamadan dışlama | `body/pet_windows.py` (`exclude_from_capture`) |
| Ekran değişim algılama (Omni kapalıyken) | `core/screen_watcher.py` |
| Pano (clipboard) izleme | **KALDIRILDI** (2026-11-19, Eray kararı; ekran algısı yeterli). `clipboard_history` tablosu saklama süresiyle silinir |
| Anlatım otoritesi (sürekli anlatım açık mı / garantili durdurma / açılışta kalıntı temizliği / "anlatmam" sözünü uygulama; bayrak açık: zamanlayıcısız oturum kipi `anlatim`/`yorum` + rica + `anlatim` dürtüsü, kuşak sayacı `gen`) | `core/narration.py` (`start`, `stop`, `active`, `on_scene`, `tick`, `prompt_line`) |
| Arka plan bildirim kapısı (Eray yokken susma, bayat izleme yorumunu atma) + tek konuşma kapısı `_say` | `mind/bg_events.py` (`_drain_bg_events`, `_watch_note_stale`, `_say`, `_speak_worker_notes`) |
| Lucy'nin kendi pencereleri (başlık kuralı, tek kaynak) | `tools/window_state.py` (`OWN_TITLE_RE`, `is_own_title`) |
| Kaçak döngü sigortası (amaç başına dakikalık çağrı sınırı; bütçe tavanı değil) | `core/llm_gateway.py` (`fuse_check`, ayar `llm.runaway_per_min`) |
| Görme çağrılarının ölçümü (süre, token, maliyet) | `tools/vision.py` (`_metered_post`) |
| Geri dönüşüm kutusundan geri getirme (R1, doğrulamalı) | `tools/local.py` `restore_file` |
| Ses algılama / mikrofon / STT; barge-in ipucu ve ölçümü, yankı süzgeci ve "duyma" ipucu (ADR-057: `on_voice_hint`, `is_ducked_fn`, `barge_log`, `_echo_verdict`, `last_hearing_hint`) | `voice/listener.py` |
| Seslendirme / TTS; barge-in kısması ve yankı metni (ADR-057: `duck`, `is_ducked`, `DUCK_VOLUME`, `echo_texts`) | `voice/speaker.py`; bağlayan `voice/listener.voice_hint_hooks` / `log_barge_cut` / `barge_listen_kwargs` (ana döngü ve onay konuşması) |
| Telefon STT | `voice/phone_stt.py` |
| Tek Lucy sesi: canlı tepki, iş sürerken durum cevabı, sesli özetin sistem istemi — aynı kimlik + kısa bağlam (son konuşma, süren iş, ekran, etkinlik); sahne yönergesi / araç adı temizliği (havuzsuz; hazır ünlem / kelime sınırı yok; ADR-048, ADR-057) | `core/live_voice.py` (`generate_live_reaction`, `context_block`, `status_reply`, `speech_system`, `clean_spoken(ongoing)`); özet `core/brain.py` `summarize_for_speech` |
| Araç adı → insan dilinde etkinlik ("ekrana bakıyorum") / ad öbeği ("ekran bakışı") — biçim eşlemesi, karar değil (ADR-057) | `core/turn/activity_label.py` (`label`, `noun`, `is_label`) |
| Video/medya oynatma algılama | `tools/video.py` |
| Sistem sesi algılama | `tools/video_audio.py` |
| Aktif pencere takibi | `tools/window_state.py` |
| UI erişilebilirlik ağacı | `tools/ui_tree.py` |
| Dokunma kanıt kapısı (sahte sallama/hayalet dürtme reddi) | `perception/touch_gate.py` |

## Beden (Fizik & Görünüm)

| Değiştirilecek / Eklenecek | Dosya |
|:---|:---|
| Duruş otoritesi (hangi poz, ne zaman) | `core/posture/machine.py`, `core/posture/__init__.py` |
| Yürüme / derinlik / düşme fiziği | `body/locomotion.py` (`_pump_moves`, `_start_drop`), komut kuyruğu `body/bridge.py` (`_handle_cmd`) |
| Pencere kenarı oturma fiziği | `body/ledge.py` (`_tick_sitting`, `_sit_on_ledge`) |
| Tutma / sürükleme / poke / drop | `body/touch.py` (`eventFilter`, `_begin_grab`) |
| Pencere algılama (ledge detection) | `body/pet_windows.py` |
| Fizik parametreleri (hız, derinlik) | `body/pet_physics.py` |
| Kendiliğinden yürüyüşün yeri (saf, Qt'siz; niyet `kesif`, boş monitör tercihi, etkin pencereyi örtmez) — kabuk GUI iş parçacığında: `body/bridge._handle_cmd` (`roam` op) → `body/locomotion._roam_to` / `_roam_destination` (ADR-057, CT1 B9) | `body/destinations.py` (`resolve`, `mark_empty`) |
| Masaüstünde yürüyüp tıklama | `core/physical_tasks.py` |
| Hareket / jest motoru | `frontend/js/vrm/movementController.js` |
| Yüz ifadeleri / lip-sync | `frontend/js/vrm/face.js` |
| Konuşma jestleri (otomatik el/baş) | `frontend/js/vrm/speechGesture.js` |
| Bakış / imleç takibi | `frontend/js/vrm/gazeController.js` |
| SpringBone (saç/etek fiziği, 71 eklem) | `frontend/js/vrm/springBoneTuner.js` |
| Bacak collider fiziği | `frontend/js/vrm/springColliders.js` |
| Tutulma/sallanma çoklu kemik fiziği | `frontend/js/vrm/heldPhysics.js` |
| Boşta kalma koreografisi | `frontend/js/vrm/idleChoreography.js` |
| Fizik pozları (grabbed/falling/landing) | `frontend/js/vrm/physicsStates.js` |
| Animasyon paketi yükleme | `frontend/js/vrm/animationPack.js`, `frontend/js/vrm/packedClips.js` |
| VRM model yükleme | `frontend/js/vrm/vrmLoader.js` |
| Qt pencere yönetimi | `run_jarvis3d.py` (`DesktopPetWindow.__init__`) + `body/*` mixin'leri |

## Eylem (Dijital Dünya)

| Değiştirilecek / Eklenecek | Dosya |
|:---|:---|
| Bilgisayar kontrolü (tıklama, klavye) | `tools/computer.py` |
| Tarayıcı kontrolü | `tools/browser.py` |
| Yerel işlemler (medya, uygulama) | `tools/local.py` |
| Web arama / fetch; aynı kaynakları getiren tekrar aramada "YENİ BİLGİ YOK:" öneki (sayı sınırı yok; kapsam köken kutusunda `Box.memo`, ADR-057) | `tools/web.py` (`search_web_live`); kapsam `core/turn/provenance.scope_memo` |
| Görüntü analizi / ekran okuma (Claude beyninde önce `vision` amacıyla Claude, sonra OpenRouter → Gemini → Groq; ADR-047) | `tools/vision.py` (`_analyze_with_claude`, `_send_vision_request`) |
| Masaüstü ikon algılama | `tools/desktop_icons.py` |
| Ses klonlama (Fish.AI) | `tools/fish_voice.py` |
| YouTube kontrolü | `tools/youtube_fast.py` (ESKİ: ilk sonucu körlemesine açar) |
| **YouTube adayları** (kanal, süre, izlenme, yükleme tarihi; SEÇMEZ — Lucy anlamla seçer) — A2 | `tools/youtube_find.py` (araç `youtube_find`) |
| **Lucy'nin sekmeleri** (takip, aynı sekmede açma, onaysız + doğrulanmış kapatma; yalnız aktif sekmeye kısayol; açma sonucunda `SAYFA DURUMU:` satırı, ADR-057) — A2 | `tools/browser_tabs.py` (araç `browser_tab`; `ac` → `page_check.line_for`) |
| **Açılan sayfanın gerçek durumu + engel sınıfı** (oynuyor mu — SMTC / açmadan sonraki ses kanıtı, yoksa tek görme çağrısı; engel `cozulur` → Lucy kendi elleriyle çözer, `eray_gerekir` → kimlik/CAPTCHA/parola/ödeme Eray'a; yalnız okur) — ADR-057 | `tools/page_check.py` (`check`, `render`, `line_for`, `page_state`; araç `page_state`); çağıranlar `tools/browser_tabs.ac`, `tools/local.open_target` (URL); ses kanıtı `tools/video.audio_since` |
| MCP araç yöneticisi | `tools/mcp_manager.py` (**kullanılmıyor**; beyin `ComputerMCP`'yi doğrudan kullanır) |
| Bilgisayar kontrolü MCP sunucusu (tıklama/klavye/pencere) | harici üçüncü taraf repo `C:\Users\Eraychu\open-code-computer-use-win` (yol: `tools/computer.py`) |
| Araç şemaları / dağıtım / izin listeleri | `core/brain_tools.py`, `core/brain_exec.py`, `core/brain_policy.py`, `core/tool_policy.py` |
| **Görev Motoru** — tek istekten çok adımlı iş: plan → adım → kanıtla doğrulama → yeniden plan (ADR-041; **kapalı bayrak, canlı yola bağlı değil**) | `core/task_engine/` (`engine.py` yönetici, `planner.py`, `step_runner.py`, `verify.py` doğrulayıcı kaydı, `ws_tools.py` proje araçları, `workspace.py`, `proc.py`, `scan.py`, `mission.py`, `voice.py`, `env_probe.py`) |
| Araç kaydı (ToolSpec: şema, alan, risk, işleyici) — yeni yetenek = bir kayıt | `core/tool_registry.py` |
| Çok amaçlı ajan planı: yetenek kataloğu, `yetenek_ac`, `ise_gec`, risk sınıfları, CU-1…CU-7 (**planlı**; ADR-040) | katalog `core/tool_policy.py`; yeni araçlar **planlı**: `tools/apps.py` (`open_app`, CU-1d), `tools/windows_ctl.py` (`window_manage`, CU-1e) |
| Araç sonucu denetimi (gözlemci / critic / kurtarma); gözlemci–denetçi uzlaşması (`reconcile`, her denetimde) ve denetçi atlama kapısı (`verified_turn`: doğrulanmış sözleşmeli eylemler + Anlama hedef sayısı ≤ eylem sayısı + anomali yok) — ADR-057 | `core/agents/observer.py`, `core/agents/critic.py` (`reconcile`, `verified_turn`, `last_action`, `action_ok`, `VERIFY_CONTRACT_TOOLS`), `core/agents/recovery.py`; kapı `core/brain_agent._critic_needless` ← `core/brain.py` |
| Yan etkili araç kümesi (denetçi kapsamı; tek kaynak) — ADR-057 | `core/agents/action_scope.py` (`ACTION_TOOLS`, `ACTION_TOOL_HINTS`, `is_action_tool`); `core/brain_agent._is_action_tool` buraya devreder |
| LLM'in yazıp çalıştırdığı betikler (**doğrulanmamış**; G-SEC açık çelişkisi `a3fdb79` ile bayrakla kapatıldı, ADR-013; hedef: 2. kırmızı çizgiyle STAGING/alt süreç, ADR-046) | `core/tool_synthesizer.py` → `tools/generated/` (STAGING adayı) |

## Altyapı

| Değiştirilecek / Eklenecek | Dosya |
|:---|:---|
| Tüm olay haberleşmesi | `core/nervous_system/event_bus.py` |
| Tekil bilinç durumu (RAM) | `core/nervous_system/consciousness.py` |
| LLM ağ geçidi (amaç başına rol zinciri, `brain()`, `any_keys()`, `build_chain`) | `core/llm_gateway.py` |
| Sağlayıcı yedeği: 402/bakiye hatası uzun soğuma + tek uyarı, soğumadaki sağlayıcıyı sona alma, OpenRouter akıl yürütme kapalı (hızlı amaçlar), Groq `gpt-oss` `reasoning_effort=low` (ADR-048 eki) | `core/llm_gateway.py` (`_is_billing`, `_penalize`, `_healthy_first`, `_prepare`); model adından sağlayıcı `core/model_policy.infer_provider` |
| Claude sağlayıcısı: OpenAI biçimi ↔ Messages API, rol profilleri, önbellek, düşünme blokları, ret yedeği, akış (**hazır, kapalı; canlıda denenmedi**, ADR-047) | `core/llm/providers/anthropic_provider.py` |
| Beyin seçimi `llm.brain` (`deepseek` varsayılan / `claude`; ortam `JARVIS_LLM_BRAIN`; ADR-047) | `core/config.py` (ayar) → `core/llm_gateway.brain()` |
| Rol → model zinciri, Claude profilleri (model/thinking/effort), fiyatlar | `core/model_policy.py` (`anthropic_profile`) + `config/agents.json` (`purposes`, `anthropic_profiles`, `pricing`) |
| Ayar katmanı | `core/config.py` |
| Durum şeması / migration | `core/state_schema.py` |
| İzin / mod yönetimi | `core/state_manager.py` |
| Modül manifest sistemi | `core/modules.py` |
| Ajan olay sistemi | `core/agent_events.py` |
| Duygu → avatar senkronizasyonu | `core/emotion_sync.py` |
| Karakter fiziksel durumu (disk) | `core/self_state.py` |
| Kişilik / kimlik tanımı | `soul/persona.py` |
| Sistem günlüğü | `core/system_log.py`, `core/jarvis_log.py` |
| Metrik / performans | `core/metrics.py` |
| Başlatıcı (mod seçimi, Jarvis kurulumu, lifecycle kayıtları) | `main.py` |
| Masaüstü penceresi: süreç başlatma + `DesktopPetWindow.__init__` | `run_jarvis3d.py` |
| Pencere sabitleri + log yardımcıları + sanal ekran sınırı | `body/pet_config.py` |
| Pencere geometrisi / derinlik (ileri-geri yürüme boyutu) | `body/geometry.py` |
| JS köprüsü, pencere komut kuyruğu (`_handle_cmd`), poz kaydı | `body/bridge.py` |
| Tıklama/sürükleme olayları, tutma/dürtme yoklaması, imleç takibi | `body/touch.py` |
| Yürüme pompası, bırakma fiziği, inisiyatif gezinmesi (bayrak açık: `roam` niyeti GUI iş parçacığında `_roam_to` ile yere çözülür, ADR-057) | `body/locomotion.py` (`_initiative_roam`, `_roam_to`, `_roam_destination`) |
| Pencere kenarına/üstüne oturma, takip, kalkma | `body/ledge.py` |
| **Sesli/yazılı sohbet döngüsü** (`run_voice_mode`, `run_text_mode`, cevap bekleme, zemin girişleri `set_floor`/`set_chat_hold(floor=…)`; anlama kapısı `mind/turn_control.py`, arka plan olayları `mind/bg_events.py`, konsol `mind/console_io.py`) | `mind/dialog_loop.py` |
| Başlatıcı (masaüstü penceresi) | `run_jarvis3d.py` |
| HTTP/WS sunucu | `server.py` |
| Frontend-backend köprüsü | `jarvis_bridge.py` |
| Anayasa direktifi ve adım tasarımları/planları (ADR-046) | `docs/LUCY_VISION.md` Ek D, `docs/superpowers/specs/`, `docs/superpowers/plans/` |
| Eray'ın vizyonu ve bütün kararlarının kanonik özeti (tarihli, kaynaklı karar dizini) | `docs/ERAY_VIZYON_VE_KARARLAR.md` |
| Oturumlar arası hafıza defteri (güncel durum, sıradaki iş, canlı kontrol listesi) / eski oturum kayıtları arşivi | `AI_HANDOFF.md` / `docs/archive/AI_HANDOFF_ARSIV_2026-11.md` |