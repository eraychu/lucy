# Test Baseline

Tarih: 2026-11-17 15:42  
Sunucu: kapalı  
Özet: PASS 22 | FAIL 1 | TIMEOUT 0 | SKIP 1 | toplam 24

> Not: testler uygulamanın kullandığı **sistem Python 3.12** ile çalıştırılmalı (`python tests/run_all.py`). `.venv` eksik (fastapi/uvicorn yok); onunla 8 test sahte FAIL verir.
> Bilinen kırmızı: `agents_test` → `test_watch_react` "yeni sahnede yorum üretildi" (Faz 0'da düzeltilmez).

| Test | Durum | Süre (sn) |
|---|---|---|
| agents_test | FAIL | 2.5 |
| anim_pack_test | PASS | 1.1 |
| consciousness_test | PASS | 0.3 |
| emotion_engine_test | PASS | 1.8 |
| fast_chat_no_agents_test | PASS | 2.6 |
| fast_lane_test | PASS | 2.2 |
| features_test | PASS | 6.3 |
| headless_smoke_test | PASS | 6.5 |
| jealousy_test | PASS | 0.8 |
| log_test | PASS | 1.2 |
| pet_ledge_logic_test | PASS | 3.5 |
| pet_physics_test | PASS | 1.1 |
| pet_state_test | PASS | 0.9 |
| pet_visual_test | SKIP | 0.0 |
| pet_window_test | PASS | 2.1 |
| pet_windows_test | PASS | 0.2 |
| phone_test | PASS | 2.3 |
| posture_contract_test | PASS | 0.1 |
| repair_loop_test | PASS | 1.8 |
| self_control_test | PASS | 0.8 |
| state_gate_test | PASS | 2.1 |
| state_manager_test | PASS | 0.2 |
| state_perf_test | PASS | 1.8 |
| veto_gate_test | PASS | 0.2 |

## Başarısız / zaman aşımı çıktıları

### agents_test

```
[PASS] handler yoksa yorum yok
[FAIL] yeni sahnede yorum üretildi
Traceback (most recent call last):
  File "C:\Users\Eraychu\Jarvis\tests\agents_test.py", line 965, in <module>
    main()
  File "C:\Users\Eraychu\Jarvis\tests\agents_test.py", line 960, in main
    fn()
  File "C:\Users\Eraychu\Jarvis\tests\agents_test.py", line 375, in test_watch_react
    check("yeni sahnede yorum üretildi", bool(line) and spoken == [line])
  File "C:\Users\Eraychu\Jarvis\tests\agents_test.py", line 39, in check
    raise AssertionError(name)
AssertionError: yeni sahnede yorum üretildi
```

