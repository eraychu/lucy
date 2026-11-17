# 🤝 AI_HANDOFF — Kilo Code ↔ Claude Desktop Nöbet Değişimi

> Proje: Lucy (Nihai Yaşayan AI Companion)
> Son güncelleme: 2026-11-18 (Claude: Faz 8 Dalga 1-5 — güvenlik, dayanıklılık, gecikme, bellek/eval, hijyen; B.4 hâlâ açık)
> Protokol: Bu dosya her kod değişikliğinden sonra güncellenir. Devralan AI (Kilo Code veya Claude Desktop) önce bu dosyayı, ARCHITECTURE.md ve MODULE_MAP.md'yi okur.

---

## 1. 📌 ŞU ANKİ AKTİF FAZ VE DURUM

**Faz 1 — Anatomik Yeniden Yapılandırma: %60 tamam. B.4 AÇIK (Claude bu oturumda canlı hatalara öncelik verdi; sıradaki ajan alabilir).**

> ⚠️ **Phase E notu:** "Otonom kalp atışı" hedefi büyük ölçüde `core/mind/initiative.py` ile karşılandı
> (etkinlik algısı + sıkılma + rica → tetik güdümlü konuşma/gezinme/kıpırdanma/laf atma). Phase E bunun
> ÜZERİNE kurulmalı; ikinci bir zamanlayıcı/otonomi sistemi yazılmamalı. `HEARTBEAT_TICK`/`AUTONOMOUS_IMPULSE`
> olayları kullanılacaksa `initiative.tick()` içinden yayınlanabilir.

- **Phase A (Nervous System)** ✅ TAMAM
- **Phase B (main.py decouple)** 🔄 KISMİ: B.1 ✅, B.2 ✅, B.3 ✅, **B.4 açık** (plan aşağıda; main.py'de `_awaiting_answer`, `reason_not_for_jarvis` kullanımı ve fidget kaydı korunmalı)
- **Phase C (run_jarvis3d.py decouple)** ⏳ Beklemede
- **Phase D (organ migration: soul/body/action dizinleri)** ⏳ Beklemede.
- **Phase E (autonomous heartbeat)** ⏳ Beklemede.

---

## 2. ✅ SON TAMAMLANAN İŞLEMLER

### Phase A — Nervous System (TAMAM)

| Kim | İşlem | Detay |
|:---|:---|:---|
| Kilo Code | `core/nervous_system/event_bus.py` (14 event) | 7 mevcut + 7 yeni topic (HEARTBEAT_TICK, AUTONOMOUS_IMPULSE, USER_GAZE, AUDIO_SPIKE, BOND_CHANGED, RECONCILIATION, AFFECTION_PULSE) |
| Kilo Code | `core/bus.py` → import proxy | Tüm mevcut `from core.bus import` çağrıları çalışıyor |
| Kilo Code | `core/nervous_system/consciousness.py` | `ConsciousnessSnapshot` dataclass (12 alan) + `prompt_block()` + `inner_voice_context()` |
| Kilo Code | `core/consciousness.py` → import proxy | `snapshot()` dict döner; `note_line()`/`recent_lines()`/`too_similar()` delegate |
| Kilo Code | `docs/ARCHITECTURE.md` | 7 organ haritası, veri akışı, 14 olay kataloğu, 10 değişmez ilke |
| Kilo Code | `docs/MODULE_MAP.md` | 7 bölüm, 80+ "X özelliği → dosya" eşlemesi |

### Phase B.1 — Command/Intent Patterns (TAMAM)

| Kim | İşlem | Detay |
|:---|:---|:---|
| Kilo Code | `mind/command_patterns.py` | EXIT/SLEEP phrases + BARE_STOP/PAUSE/RESUME/STOP regex'leri |
| Kilo Code | `mind/intent_patterns.py` | ACK/FILLER/QUESTION/COMMAND detection + `_is_valid_speech` + `stt_needs_confirm` |
| Kilo Code | `main.py` küçüldü | Pattern tanımları `mind/` modüllerine taşındı (~79 satır çıkarıldı) |

### Phase B.2 — Bridge + Perception (TAMAM)

| Kim | İşlem | Detay |
|:---|:---|:---|
| Kilo Code | `core/nervous_system/frontend_bridge.py` | 4 fonksiyon: `set_state`, `publish_screen_change`, `set_chat_hold`, `send_chat` |
| Kilo Code | `perception/remote_input.py` | `pop_remote_command` — telefon/web komut kuyruğu |
| Kilo Code | `main.py` küçüldü | ~40 satır çıkarıldı; 5 bridge wrapper kaldırıldı, 22 call site güncellendi |

### Phase B.3 — Touch Reflex (TAMAM)

| Kim | İşlem | Detay |
|:---|:---|:---|
| Kilo Code | `mind/touch_reflex.py` | `handle_physical_contact` + `set_brain` + `set_busy_fns` |
| Kilo Code | `main.py` küçüldü | `_bind_interaction_reactor`: 50 satır → 14 satır thin wrapper |

### Phase B.4 — Dialog Loop Extraction (DEVREDİLDİ — Claude'a)

| Kim | İşlem | Detay |
|:---|:---|:---|
| Kilo Code | `mind/dialog_utils.py` ⚠️ ORPHAN | `log_tts_mode`, `audio_mode`, `ensure_background_watchers` — **main.py tarafından import edilmiyor.** Circular import düzeltildi (`from main` → `from core.jealousy_guard`). **SİL.** |
| Kilo Code | `mind/answer_detector.py` ⚠️ ORPHAN | `awaiting_answer`, `ANSWER_WINDOW_SEC` — **main.py tarafından import edilmiyor.** **SİL.** |
| Kilo Code | `mind/dialog_loop.py` ❌ | **HİÇ OLUŞTURULMADI.** Asıl iş burada. |
| Kilo Code | main.py 1416 satır | `run_voice_mode` (649-1377), `run_text_mode` (320-538) ve 10+ yardımcı fonksiyon hâlâ main.py içinde. |

### Claude oturumu — 2026-11-17 akşam (canlı oturum hataları) ✅

Kullanıcının canlı denemesinde (17:06–17:13 logları) bulunan hatalar düzeltildi. Kilo'nun
commit edilmemiş Phase A + B.1–B.3 işi ayrı commit olarak kaydedildi (`0453e2c`), dokunulmadı.
**B.4'e bu oturumda başlanmadı — hâlâ açık (aşağıdaki Bölüm 3 planı geçerli).**

| Commit | Ne | Dosyalar |
|:---|:---|:---|
| `5c77acb` | Dokunma her zaman sesli tepki (VoiceGate `reactive`), Qt dürtme/sallama da tetikler; hitap filtresi ("Pfff,", "Alkış," yutuluyordu); bayat iniş zamanlayıcısı; sohbete tekrar-etme listesi; kulaklık sorusu kaydedilir | `core/mind/voice_gate.py`, `core/interaction_react.py`, `server.py`, `core/addressee.py`, `run_jarvis3d.py`, `core/brain.py`, `main.py` |
| `02c2f32` | **İnisiyatif motoru** `core/mind/initiative.py`: katı sessiz mod KALDIRILDI. Etkinlik (pencere/tam ekran/ses/girdi) + sıkılma + kullanıcı ricası → konuşma/gezinme/kıpırdanma/laf atma; rastgele/sabit zamanlayıcı yok, yalnız tetiklerde | `core/mind/initiative.py` (yeni), `core/inner_monologue.py`, `core/watch_react.py`, `core/jealousy_guard.py`, `core/self_control.py`, `core/state_manager.py` (`restraint`, `set_restraint`, `can()` süre hatası), `core/state_schema.py` (lucy_state v3), `run_jarvis3d.py` (`_initiative_roam`) |
| `adf309a` | **Duyguya bağlı jest** `core/mind/gesture.py`: LLM `[anim]` yalnız öneri; secde/takla/dans yalnız yerinde ya da istenince, 20 sn aralık | `core/mind/gesture.py` (yeni), `core/brain.py` (`_wrap_directives`, `DIRECTIVE_INSTRUCTION`), `core/lucy_presence.py`, `frontend/js/avatar.js` (Bashful/nod/greet), `main.py` (fidget kaydı) |
| `106e40a` | Testler yeni sözleşmeye; hitap ince ayarı (iyelikli hitap yalnız virgülle) | `tests/*`, `core/addressee.py` |
| `8d53370` | **Fare takibi**: pencere dışında da çalışır, ~30° baş+boyun, hareketsizlikte ortalanır | `run_jarvis3d.py` (`_push_cursor`), `frontend/js/vrm/gazeController.js`, `frontend/js/vrm/animationManager.js` (`applyGazeHead`), `frontend/js/avatar.js`, `tools/gaze_probe.py` |
| `8ec78ad` | **Pencereye oturma** eylemi (ses/LLM) + `ActionLedger.fail` + bilinç bloğunda "yapamadığın eylemler" | `core/pet_windows.py` (`choose_seat_window`), `run_jarvis3d.py` (`_sit_on_window`, op `sit_on_window`), `jarvis_bridge.py`, `core/mind/action_ledger.py`, `core/nervous_system/consciousness.py` (1 blok), `core/self_control.py`, `core/lucy_presence.py`, `core/mind/gesture.py`, `tests/live_session_fixes_test.py` |

**Kilitli çekirdek notu (Bölüm 5):** Kullanıcı onayıyla bu oturumda şu "kilitli" dosyalar değişti:
`frontend/js/vrm/gazeController.js`, `run_jarvis3d.py`, `core/mind/voice_gate.py`, `core/brain.py`,
`main.py` (yalnız fidget kaydı + daha önceki commit'ler). Phase C/B.4 planlarken bu değişiklikleri koru:
`_push_cursor` (QCursor, ±8), `_initiative_roam`, `_sit_on_window`, `_record_pose_if_settled`.

**Yeni otoriteler (MODULE_MAP'e eklenmeli):**
- Kendiliğinden davranış kararı → `core/mind/initiative.py` (`allows_speech`, `allows_motion`, `tick`, `restrain/release`)
- Jest seçimi → `core/mind/gesture.py` (`choose`, `idle_fidget`)
- "sus/yorum yapma" → artık bayrak değil `initiative.restrain`; `modes.quiet_mode` KULLANILMIYOR

**Test durumu:** `python tests/run_all.py` → **31/31 yeşil** (görsel test dahil, sunucu açıkken).
**Canlı (Qt) deneme YAPILMADI:** dürtme tepkisi, inisiyatif kararları, pencereye oturma ve fare takibi
yalnız birim testleri + headless tarayıcıda doğrulandı. Sıradaki canlı denemede bakılacaklar:
debugPanel "Sağlık" kutusu → `inisiyatif:` satırı ve `SÖYLEDİ/SUSTU` kararları; `system.log` → `initiative`, `gesture`, `gaze` kategorileri.

### Claude oturumu — Omni-Watch (Algı organı) ✅

Vizyonun Algı ayağı. Kod `perception/` organında; Kilo'nun dosyalarına dokunulmadı (yalnız `main.py`'de
`start_screen_watcher` çağrı yerleri: Omni açıksa onun yerine `perception.omni_watch.start`).

| Commit | Ne |
|:---|:---|
| `80ae7a5` | Sınırlı ses/kare halkaları (RAM), tek yakalama döngüsü (1 Hz), gizlilik duraklaması, `WDA_EXCLUDEFROMCAPTURE`, `tools/omni_probe.py`; `LoopbackRecorder` sızıntısı giderildi (take() çağrılmazsa saatte ~230 MB) |
| `597e0d8` | 0 token ilginçlik (`perception/interest.py`), dikkat + kapılı 3x2 kolaj VLM (`perception/attention.py`), `AUDIO_SPIKE` ilk yayıncı, inisiyatife "ilginç an" + "ne zamandır aynı pencerede", sağlık paneli |

**Durum:** `omni.enabled` kapalı doğdu (ilke 5); **kullanıcı onayıyla 2026-11-17'de AÇILDI** (`data/preferences.json`). Açmak: `data/preferences.json` → `"omni": {"enabled": true}`
ya da `JARVIS_OMNI_ENABLED=1`. Kapalıyken her şey eski yoldan çalışır.
**Ölçüm:** CPU %2,8 (tek çekirdek), kare halkası ~6 MB / 3 dk, ses halkası 11,5 MB sabit, sakin ekranda 0 LLM çağrısı.
**Test:** `tests/omni_watch_test.py` 36/36; `python tests/run_all.py` → **32/32**.
**Canlı deneme YAPILMADI.** Açınca bakılacaklar: debugPanel "Sağlık" → `Omni:` satırı (ilginçlik nedenleri, son kolaj,
atlanma nedeni); `system.log` → `omni` kategorisi. Ayar: `omni.interest_threshold` (0.6), `omni.collage_per_hour` (30).
**Phase C/D notu:** `perception/` artık gerçek Algı organı; `core/screen_watcher.py`, `tools/video.py` (izleme),
`tools/video_audio.py` taşınırken Omni'nin kullandığı `_grab_screen`, `_thumb`, `_own_window_active`,
`compute_frame_diff`, `record_change` ve `video._auto["recorder"]` paylaşımı korunmalı.

### Claude oturumu — Faz 8 / Dalga 1-2: güvenlik + dayanıklılık ✅

Genel inceleme planı: `~/.claude/plans/nerde-kalm-t-k-lively-gizmo.md` (Dalga 1-6). Bu turda Dalga 1 + Dalga 2'nin 1, 2, 4, 5. maddeleri.

| Konu | Ne değişti |
|:---|:---|
| **CSRF / WS ele geçirme** | Tarayıcıda açık HERHANGİ bir site 127.0.0.1:8765'e komut gönderebiliyordu (CORS `*` + localhost muafiyeti). Artık `/api/*` ve `/ws` için Origin/Sec-Fetch-Site aynı kaynak olmalı, Host bizim adresimiz olmalı (`api_auth.browser_ok/host_ok`). CORS middleware kaldırıldı. |
| **Varsayılan korumalı** | Uzak istemci her `/api` ucunda token ister (yalnız `PUBLIC_API=("/api/status",)` açık). Telefon için `frontend/js/auth.js` kendi kaynağımıza giden `/api` fetch'lerine token ekler. |
| **Bind** | `server.lan` ayarı (prefs, varsayılan AÇIK — telefon kullanılıyor). Kapalıysa yalnız 127.0.0.1. |
| **PowerShell** | Kara liste yerine olumlu liste: `is_safe_readonly_powershell` dışı her komut onay ister; `(`, `[`, `@`, `&` engelli. |
| **Yazma / kod** | Betik uzantıları (.ps1/.py/.vbs/.lnk…) ve Başlangıç klasörü onay ister. `start_background_task` (model kodu çalıştırır) otonom değil. Web/ekran/dosya/pano okunan turda (`_turn_untrusted`) yazma/zamanlama/kod onay ister. |
| **Süpervizör** | `run_jarvis3d.start_jarvis` → `lifecycle.supervise`: çökerse 2→60 sn geri çekilmeyle yeniden başlatır, saatte >5 çökmede bırakır; vedalaşmada ("görüşürüz") uygulamayı kapatır (eskiden pencere beyinsiz kalıyordu). debugPanel "Sağlık" → `beyin:` satırı. |
| **Kapanış** | Qt `aboutToQuit` + Ctrl+C → `lifecycle.shutdown(3 sn)`; kayıtlı: omni, modules, brain. |
| **Tek örnek** | `Local\LucyJarvisDesktop` mutex (port yoklaması yarışa açıktı). |
| **Küçük** | `brain._safe_tool_args` (bozuk araç JSON'u turu düşürüyordu), upload yazımı `asyncio.to_thread`. |
| **Hijyen** | `.kilo/worktrees/` ignore; `data/custom_skills.json` + `data/synthesized_tools.json` git'ten çıkarıldı (diskte duruyor). |

**Test:** `tests/security_resilience_test.py` 46/46 (TestClient davranış testleri); `python tests/run_all.py` → **33/33**.
**Kilo için not:** yeni `/api` ucu eklerken bir şey yapmana gerek yok (varsayılan korumalı); uzaktan token'sız açık olmalıysa `server.PUBLIC_API`'ye ekle. Yeni uzun ömürlü thread/kaynak → `lifecycle.register(ad, durdurucu)`.
**Sıradaki (plan):** Dalga 2.3 thread kaydı + kalp atışı, 2.6 tek ekran algısı girişi; Dalga 3 gecikme ölçümü + prompt sırası + token bütçesi.

### Claude oturumu — Faz 8 / Dalga 3: gecikme + maliyet ✅

| Konu | Ne değişti |
|:---|:---|
| **Gecikme ölçümü** | `core/latency.py` yeniden yazıldı. Saat kullanıcının SUSTUĞU an başlar (`listener._last_voice_end`); işaretler: `stt_done`, `llm_first_token` (sohbet akışı), `llm_first_done` (araç şeridi), `first_sentence`, `first_audio` (speaker), `answer_done`. Kayıt ilk ses gelince yazılır; `logs/latency_<gün>.jsonl` + debugPanel "Sağlık" → `gecikme` satırı (p50/p95). Okuma: `python -m core.latency`. |
| **ask sarmalayıcı** | `Jarvis.ask` artık ince sarmalayıcı (saat + `finish`), iş `_ask_impl`'de. Düzeltme turu `_ask_impl`'i çağırır (tur erken kapanmasın). |
| **Prompt sırası** | statik sistem → geçmiş → dinamik sistem → son kullanıcı mesajı (DeepSeek prefix cache geçmişi yakalasın). Araç politikası ipucu `_dyn_idx` ile aynı mesajı günceller. |
| **Bütçe** | Dinamik bağlam toplam 9000 / bölüm 3000 karakter (`prompt.*` ayarları); bölüm atılmaz, kuyruğu kısaltılır, `DIRECTIVE_INSTRUCTION` korunur; kısaltma olursa `system.log` `prompt`. Eski geçmiş mesajı ≤2000 karakter. |
| **Maliyet** | Akış çağrılarında `stream_options.include_usage` (deepseek/openrouter/groq): ana sohbetin token/maliyeti artık metriklerde. |
| **Geri düşüş** | Amaç başına zaman aşımı (`chat` 40, `router` 6, `live` 12 …; eskiden hepsi 60). Akışta ilk parça/parçalar arası 12 sn (`llm.stream_read_timeout`) → sıradaki sağlayıcı. `skill_learner`, `tool_synthesizer`, `memory/learner` artık geçitten (yedek zincir + metrik). `core/router.py` bilerek kendi sıkı bütçeli istemcisinde. |

**Bilinçli olarak YAPILMADI:**
- Ses modunda `max_tokens` düşürme: sohbet şeridinde DeepSeek thinking açık ve bütçeyi akıl yürütme yiyor → boş cevap riski.
- Araç şeridinde son turu akışla alma: thinking + araç çağrısında `reasoning_content` geri gönderilmeli; akışta parça toplamak riskli. Önce `llm_first_done` / `first_audio` verisine bak; araç şeridi gerçekten yavaşsa yapılacak.

**Test:** `tests/latency_prompt_test.py` 26/26; `python tests/run_all.py` → **34/34**.
**Sıradaki:** Canlı deneme sonrası `python -m core.latency` ile darboğazı gör. Plan: Dalga 2.3 (thread kaydı + kalp atışı), Dalga 4 (bellek retrieval + eval), Dalga 5 (pyproject/ruff, venv'li başlatıcı).

### Claude oturumu — Faz 8 / Dalga 4: bellek + kalite ölçümü ✅

| Konu | Ne değişti |
|:---|:---|
| **Retrieval bloklamıyor** | Eksik embedding varken sohbet turunun İÇİNDE toplu ağ çağrısı (15 sn'ye kadar) yapılıyordu, başarısızsa her tur tekrar. Artık `schedule_embedding_sync` arka planda, tek iş, başarısızlıkta 60 sn→30 dk geri çekilme. |
| **Türkçe kök** | `stem_tr`: "kedimin"→"kedi", "annemin"→"anne" (embedding yokken leksikal recall 0.75 → 1.00). |
| **Devam sorusu** | Kısa soruda (≤6 kelime) önceki kullanıcı mesajı yalnız anlamsal sorguya eklenir ("peki ne zaman?"). |
| **Prompt sürümü** | Statik sistem prompt'unun 8 haneli hash'i her gecikme kaydında `prompt_v`; yeni sürüm ilk görülünce `system.log` `prompt`. |
| **Saklama** | Açılışta: ÖZETLENMİŞ ham mesajlar `memory.retention_days` (180) günden eskiyse, pano geçmişi `memory.clipboard_retention_days` (7) günden eskiyse silinir. Bilgi grafiği süreyle silinmez. |
| **Her şeyi unut** | "Lucy her şeyi unut" → ne silineceğini söyler; 45 sn içinde "evet, hepsini unut" → sohbet + özet + pano + bilgi grafiği + gist. Hatırlatmalar/rutinler/ayarlar kalır. LLM'e gitmez (`self_control.apply`). |
| **Eval** | `python -m tools.eval` (çevrimdışı, ~1 sn) + `--live` (görev, bellek kullanımı, LLM hakemli üslup). Sonuçlar `logs/eval/`, öncekiyle kıyas. Çevrimdışı paketler `tests/memory_quality_test.py`'de regresyon kapısı (hepsi 1.00 olmalı). |
| **Eval'in bulduğu hata** | Tam ekran + sesli oyun (VALORANT) "izliyor" (bölünebilirlik 0.3) sayılıyordu → oyunda Lucy fazla konuşabilirdi. `initiative.GAME_RE` eklendi. |
| **Boyut** | `brain.py` 1600 satır korkuluğu için yardımcılar `core/brain_prompt.py`'ye taşındı (brain yeniden dışa verir). |

**Test:** `tests/memory_quality_test.py` 26/26; `python tests/run_all.py` → **35/35**.
**Bilinen:** "benim adım ne" leksikal sıralamada "Max Agent Round ayarı" (açıklamada "adım"=step) üstte; canlıda embedding ayırıyor — eval'e eşanlamlı vaka eklenebilir.
**Sıradaki:** `python -m tools.eval --live` ile ilk canlı taban çizgisi; Dalga 5 (pyproject/ruff, venv'li başlatıcı, sessiz hatalar) veya Dalga 2.3 (thread kaydı + kalp atışı).

### Claude oturumu — Faz 8 / Dalga 5: mühendislik hijyeni ✅

| Konu | Ne değişti |
|:---|:---|
| **Ortam gerçeği** | Lucy SİSTEM Python 3.12 ile çalışır. `.venv` EKSİK bir eski ortam (PySide6/fastapi/pyaudiowpatch yok) — kullanma. `tests/run_all.py` belgesi düzeltildi. |
| **Başlatıcı** | `jarvisModel.bat`: `py -3.12` (yoksa `python`), sürüm + kritik paket kontrolü; eksikse kurulum komutunu söyler. |
| **Bağımlılıklar** | `requirements.txt` aralıklı (test edilen ≤ x < sonraki ana); `requirements.lock` = 74 paketin tam sürümü (yalnız Lucy ağacı, marker'lar `packaging` ile). `python tools/freeze_deps.py --check` ortam/kilit farkını gösterir. `requirements-dev.txt`: ruff, mypy. |
| **pyproject.toml** | `requires-python >=3.12,<3.13`; ruff KAPI kuralları (E9/F63/F7/F82/F541/F811/F841 — temiz); mypy ayarları. |
| **tools/lint.py** | Kapı + DİŞLİ (S110 19, F401 66, BLE001 732 — yalnız aşağı; yeni borç = lint düşer) + mypy 8 hedef (`core.mind`, `core.turn`, `perception`, lifecycle, latency, api_auth, retention, brain_prompt — temiz). |
| **Sessiz hatalar** | 158 `except Exception: pass` → `_swallowed()` (51 dosya; sayılır, dakikada bir loglanır, debugPanel "Sağlık"ta görünür). Kalan 19 S110 bilinçli dar türler. Loglama altyapısı ve testler hariç. |
| **Tipler** | Karışık durum sözlükleri `dict[str, Any]` (omni_watch, attention, gesture, lifecycle, video._auto). |
| **pre-commit** | `.githooks/pre-commit` (repoda): `tools/lint.py --fast` + `tests/run_all.py --quick` (10 çekirdek test, ~30 sn). Bu depoda `core.hooksPath=.githooks` AYARLANDI. Kilo da commit atarken çalışır. Acil: `--no-verify`, sonra mutlaka tam kontrol. |

**Test:** `python tests/run_all.py` → **35/35**; `python tools/lint.py` → GEÇTİ.
**Sıradaki:** Dalga 2.3 (thread kaydı + kalp atışı), Dalga 2.6 (tek ekran algısı girişi), dişli tavanlarını düşürme (F401 temizliği dikkatle: yeniden dışa vermeler), Dalga 6 (ses: Silero VAD, yerel uyanma sözcüğü, akışlı TTS).

### Altyapı / Dosyalar

| Kim | İşlem | Detay |
|:---|:---|:---|
| Kilo Code | `AI_HANDOFF.md` | Bu dosya — 6 bölüm |
| Kilo Code | `CLAUDE.md` | Claude Desktop bağlam dosyası |
| Kilo Code | `.kilo/rules/handoff-protocol.md` | Kilo Code kural dosyası |
| Kilo Code | `.clineignore` silindi | Kullanılmayan Cline dosyası |
| Kilo Code | `.cursor/rules/` temizlendi | Eski cursor kuralları |

---

## 3. 🚧 YARIM KALAN / SIRADAKİ İŞ

### ⚠️ B.4 — Dialog Loop Extraction (Claude'a devredildi)

**main.py şu anda 1416 satır** (orijinal ~1571, ~155 satır B.1-B.3 ile çıkarıldı).

#### B.4 ÖNCESİ TEMİZLİK (çift kopyalar):
- `mind/dialog_utils.py`: `log_tts_mode`, `audio_mode`, `ensure_background_watchers` var → **main.py hiç import etmiyor (orphan).**
- `mind/answer_detector.py`: `awaiting_answer`, `ANSWER_WINDOW_SEC` var → **main.py hiç import etmiyor (orphan).**
- **Bu iki dosyayı SIL.** Yeniden yazılacak.

#### ADIM 1: `mind/dialog_loop.py` oluştur.
Aşağıdaki tüm import'ları `main.py:1-34`'ten kopyala + `_DEFERRED_SPEECH` listesini (line 38) TAŞI:

```python
# main.py → mind/dialog_loop.py taşınacak import'lar:
from core.worker_agent import bind_worker_speaker
from core.jarvis_log import swallowed as _swallowed
from core.live_voice import speak_live_event
from core.addressee import is_for_jarvis, reason_not_for_jarvis
from core.nervous_system.frontend_bridge import set_state, publish_screen_change, set_chat_hold, send_chat
from perception.remote_input import pop_remote_command
from core.brain import Jarvis
from core import fast_lane
from core.fast_reflex import try_fast_reflex
from core.router import route_request
from memory.database import get_history
from voice.listener import JarvisListener, extract_wake_command
from voice.speaker import JarvisSpeaker
from core import config as _config
from mind.command_patterns import (EXIT_PHRASES, SLEEP_PHRASES, BARE_STOP_RE, PAUSE_RE, RESUME_RE, STOP_RE)
from mind.intent_patterns import (_ACK_RE, _FILLER_RE, _QUESTION_START_RE, _COMMAND_RE, STT_CONFIRM_LOGPROB, _YES_WORDS, _NO_WORDS, _norm, _is_valid_speech, is_ack, is_filler, is_command, stt_needs_confirm)
import queue, re, threading, time
```

#### ADIM 2: Bu fonksiyon/değişkenleri main.py'den dialog_loop.py'ye TAŞI (silip yapıştır):

| Taşınacak | main.py satır | Not |
|:---|---|:---|
| `_DEFERRED_SPEECH = []` | 38 | modül seviyesi değişken |
| `ANSWER_WINDOW_SEC = 180.0` | 42 | (sonraki adımda kullanılır) |
| `_awaiting_answer()` | 45-60 | |
| `_veto_check()` | 72-81 | |
| `_veto_line()` | 84-89 | |
| `_JEALOUSY_THREAD = None` + `_start_jealousy_guard()` | 92-103 | |
| `_apply_self_control()` | 108-127 | |
| `_speak_worker_notes()` | 130-150 | |
| `_drain_bg_events()` | 159-295 | |
| `_ensure_background_watchers()` | 297-317 | |
| `run_text_mode()` | 320-538 | içinde `execute_hybrid_task()`, `console_reader()` var |
| `_log_tts_mode()` | 541-555 | |
| `_audio_mode()` | 558-595 | |
| `_bind_watch_reactor()` | 598-630 | |
| `_bind_interaction_reactor()` | 633-646 | **sadece 14 satır, ama touch_reflex.py import ediyor** |
| `run_voice_mode()` | 649-1377 | **ANA FONKSİYON, ~728 satır** |

#### ADIM 3: main.py'yi ~140 satır launcher'a indir:
main.py'de sadece şunlar kalmalı:
- `import warnings, os` başlangıcı
- **Taşınan tüm import'ların yerine:** `from mind.dialog_loop import run_voice_mode, run_text_mode`
- `def main()` fonksiyonu (1380-1416, dokunma)
- `if __name__ == "__main__"` (1415-1416)

**ÖNEMLİ:** `_bind_interaction_reactor` (633-646) `from mind.touch_reflex import ...` yapıyor — bu import'u dialog_loop.py'nin başına ekle. Ya da bu fonksiyonu main.py'de bırak (sadece 14 satır).

#### ADIM 4: Test. `python tests/run_all.py`
Hedef: 22/30 PASS (baseline aynı kalmalı).

#### ADIM 5: AI_HANDOFF.md Bölüm 2'yi güncelle, B.4'ü ✅ işaretle.

---

### Phase C — run_jarvis3d.py decouple (B.4 BİTİNCE)

- `run_jarvis3d.py` (~1188 satır) → locomotion/ledge/touch kodunu `body/` modüllerine çıkar.
- `_pump_moves()`, `_tick_sitting()`, touch handler → `body/locomotion.py`, `body/ledge.py`, `body/touch_handler.py`

### Phase D — Organ Migration (C BİTİNCE)

| Hedef dizin | Taşınacak dosyalar |
|:---|:---|
| `soul/` | `core/mood.py`, `core/persona.py`, `core/jealousy_guard.py`, `core/repair_loop.py`, `core/self_control.py`, `core/veto_gate.py`, `core/safety_shield.py`, `core/addressee.py` |
| `body/` | `core/posture/`, `core/pet_physics.py`, `core/pet_windows.py` (kilitli: sadece import proxy) |
| `action/` | `tools/` altındaki eylem dosyaları |

Kural: Her taşımada `core/`'de import proxy bırak, test çalıştır.

---

## 4. 🐛 BİLİNEN HATALAR VE CANLI TEST DURUMU

| Durum | Detay |
|:---|:---|
| **Test baseline** | `tests/run_all.py`: 22/30 PASS (7 FAIL + 1 SKIP). turn_pipeline_test geçiyor (indentation fix). Hiçbir başarısızlık bridge/perception ekstraksiyonundan kaynaklanmıyor. |
| **Canlı test** | ⚠️ **HENÜZ YAPILMADI.** Dizin yapısı değişmeden önce Eray'ın canlı test yapması önerilir. |
| **Bilinen bug** | `agents_test.py` kırmızı — Faz 0'dan beri böyle, kritik değil. |
| **Görsel test** | `pet_visual_test.py` ve `pet_ledge_logic_test.py` — sunucu açıkken çalıştırılmalı. |

---

## 5. 🔒 DOKUNULMASI YASAK KİLİTLİ ÇEKİRDEK

Bu dosyalar Faz 1 boyunca **kesinlikle değiştirilmemelidir**. Sadece `import` yolu proxy'si eklenebilir:

| Dosya | Sebep |
|:---|:---|
| `frontend/js/vrm/springBoneTuner.js` | 71 eklem SpringBone fiziği |
| `frontend/js/vrm/springColliders.js` | Bacak collider fiziği |
| `frontend/js/vrm/gazeController.js` | Gözle imleç takibi (Box3 raycast) |
| `frontend/js/vrm/heldPhysics.js` | Tutulma/sallanma çoklu kemik pendulum fiziği |
| `frontend/js/vrm/physicsStates.js` | Fizik pozları (grabbed/falling/landing) |
| `frontend/js/vrm/movementController.js` | AnimationMixer tabanlı klip motoru |
| `frontend/js/avatar.js` (içindeki `placeCamera()`) | VRM kamera Box3 kadrajı |
| `core/pet_windows.py` | Pencere algılama ve ledge hesaplama |
| `core/pet_physics.py` | Derinlik/ivme fizik parametreleri |
| `core/posture/machine.py` | PostureMachine durum makinesi |
| `core/posture/__init__.py` | Poz otoritesi giriş kapısı |
| `core/mind/repeat_guard.py` | Tekrar engelleme |
| `core/mind/voice_gate.py` | Konuşma izin kapısı |
| `core/brain.py` + `brain_*.py` | Faz 2'ye kadar beklemede |
| `main.py` > `run_voice_mode()` içindeki barge-in mantığı | Faz 2'ye kadar beklemede |
| `run_jarvis3d.py` > `_pump_moves()` ve `_tick_sitting()` | Çoklu monitör yürüyüşü + ledge takibi |

---

## 6. 🧠 Geçmişte Çözülen Kritik Buglar ve Dersler (Asla Tekrarlama)

| # | Bug / Hata | Ders |
|:--|:---|:---|
| 1 | Otururken konuşma/jest/durum mesajı Lucy'yi ayağa kaldırıyordu (`ledge_sitting → sitting → standing`). | **Her durumun TEK otoritesi olmalı.** WS mesajları doğrudan poz değiştiremez; PostureMachine kurulana kadar `ws:lucy_state` ve `ws:pose` poz bozuyordu. |
| 2 | `addressee.py` virgülden önceki HER kelimeyi isim sandı — "Pfff,", "Alkış,", "Yo," yutulup Lucy sessiz kalıyordu. | **Regex filtreleri canlı konuşma testiyle doğrulanmadan güvenilmez.** Sadece cümle başı hitap + bilinen isimler filtrelenmeli. |
| 3 | `brain.py` ayrıştırması (Faz 5) metin modunda `last_interrupt` NameError yaptı; değişken scope dışı kaldı. | **Ayrıştırma sonrası HER kod yolunu test et.** Hem sesli hem yazılı modun kendi kod yolları var; biri çalışırken diğeri çökebilir. |
| 4 | İniş zamanlayıcısı (750ms sonra) bayat poz yazıyordu — o sırada Lucy tekrar tutulmuşsa "standing" kaydediliyordu. | **Gecikmeli callback'lerde durumu callback anında TEKRAR oku.** Eski snapshot'ı kaydetme; `posture.current()` ile canlı oku. |
| 5 | `_sitting['drop']` ve `self._ledge_drop` aynı veriyi iki yerde tutuyordu; biri güncellenince diğeri bayatladı. | **Her verinin TEK KAYNAĞI (Single Source of Truth) olmalı.** Kopya/alias/takma ad yasak. Faz 1'de `_ledge_drop` tek alan yapıldı. |
| 6 | Akışlı (stream) sohbet cevapları RepeatGuard'a yazılmıyordu → Lucy aynı cümleleri tekrarlıyordu. | **Her ses çıkışı (stream dahil) tekrar hafızasına girmeli.** `on_sentence` callback'i bile `mind.remember()` çağırmalı. |
| 7 | Bilinmeyen `walk_dir` yönü sessizce "right" (sağa yürü) olarak yorumlanıyordu. | **Hatalı girdi sessizce varsayılan davranışa düşmemeli.** Logla (`[locomotion]` uyarısı) ve yoksay. |
| 8 | Qt tıklaması WS + POST olarak çift geliyordu → aynı poke/headpat iki kez işleniyordu. | **Fiziksel olaylarda debounce şart.** 0.8 sn içinde aynı tür olay ikinci kez gelirse yoksay (`_last_interaction`). |
| 9 | `core.addressee.py` dosyada iki kopya halinde bulunuyordu; biri güncel diğeri bayattı. | **Çift kopya dosya/import yasak.** Refaktör sonrası eski kopyayı SIL; Grep ile kontrol et. |
| 10 | 20 px marj yüzünden ayaklar görev çubuğuna tam değmiyor, boşluk kalıyordu. | **Görsel hizalama piksel-hassas olmalı.** `availableGeometry().bottom()` ile tam hizala; sihirli sabit marj ekleme. |
| 11 | `state_manager` açılışta kendi kaydettiği pozu PostureMachine'i atlayarak doğrudan uyguluyordu. | **Tüm poz değişiklikleri PostureMachine'den geçmeli.** `state_manager` sadece kullanıcı kuralını saklar; açılışta `posture.gate()` ile makineye sor. |
| 12 | LLM sessiz modda cevap üretip çöpe atıyor, ama sonraki turda "az önce dediğim gibi" diyerek halüsinasyon yapıyordu. | **Sessiz modda üretilen ama söylenmeyen cevap tekrar havuzuna girmemeli.** VoiceGate sessiz çıktıyı `remember()`'a yazmaz. |