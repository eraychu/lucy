# Test Baseline

Tarih: 2026-11-17 16:28  
Sunucu: açık  
Özet: PASS 24 | FAIL 1 | TIMEOUT 0 | SKIP 0 | toplam 25

> Not: testler uygulamanın kullandığı **sistem Python 3.12** ile çalıştırılmalı (`python tests/run_all.py`). `.venv` eksik (fastapi/uvicorn yok); onunla 8 test sahte FAIL verir.
> `pet_visual_test` canlı sunucu ister: `python -m uvicorn server:app --port 8765`.
> Bilinen kırmızı: `agents_test` → `test_watch_react` "yeni sahnede yorum üretildi".
> Faz 1 (PostureMachine) ile kenar senaryosu yeşile döndü.

| Test | Durum | Süre (sn) |
|---|---|---|
| agents_test | FAIL | 1.7 |
| anim_pack_test | PASS | 1.1 |
| consciousness_test | PASS | 0.3 |
| emotion_engine_test | PASS | 1.8 |
| fast_chat_no_agents_test | PASS | 2.5 |
| fast_lane_test | PASS | 2.2 |
| features_test | PASS | 3.5 |
| headless_smoke_test | PASS | 6.5 |
| jealousy_test | PASS | 0.8 |
| log_test | PASS | 1.1 |
| pet_ledge_logic_test | PASS | 1.2 |
| pet_physics_test | PASS | 1.1 |
| pet_state_test | PASS | 1.0 |
| pet_visual_test | PASS | 19.3 |
| pet_window_test | PASS | 1.2 |
| pet_windows_test | PASS | 1.1 |
| phone_test | PASS | 1.4 |
| posture_contract_test | PASS | 1.1 |
| posture_machine_test | PASS | 0.2 |
| repair_loop_test | PASS | 1.7 |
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

