# Test Baseline

Tarih: 2026-11-17 15:53  
Sunucu: açık  
Özet: PASS 22 | FAIL 2 | TIMEOUT 0 | SKIP 0 | toplam 24

> Not: testler uygulamanın kullandığı **sistem Python 3.12** ile çalıştırılmalı (`python tests/run_all.py`). `.venv` eksik (fastapi/uvicorn yok); onunla 8 test sahte FAIL verir.
> `pet_visual_test` canlı sunucu ister: `python -m uvicorn server:app --port 8765`.
> Bilinen kırmızılar (Faz 0'da düzeltilmez):
> - `agents_test` → `test_watch_react` "yeni sahnede yorum üretildi".
> - `pet_visual_test` → kenar senaryosu 5 kontrol: `lucy_state sitting` ledge'i düşürüyor, korumasız `{type:'pose'}` kaldırıyor (Faz 1 hedefi). Korunan dört sistemin kontrolleri yeşil.

| Test | Durum | Süre (sn) |
|---|---|---|
| agents_test | FAIL | 1.8 |
| anim_pack_test | PASS | 1.1 |
| consciousness_test | PASS | 0.3 |
| emotion_engine_test | PASS | 1.8 |
| fast_chat_no_agents_test | PASS | 2.5 |
| fast_lane_test | PASS | 2.1 |
| features_test | PASS | 3.6 |
| headless_smoke_test | PASS | 6.5 |
| jealousy_test | PASS | 0.9 |
| log_test | PASS | 1.2 |
| pet_ledge_logic_test | PASS | 1.4 |
| pet_physics_test | PASS | 1.1 |
| pet_state_test | PASS | 1.3 |
| pet_visual_test | FAIL | 19.6 |
| pet_window_test | PASS | 1.2 |
| pet_windows_test | PASS | 1.1 |
| phone_test | PASS | 1.4 |
| posture_contract_test | PASS | 1.1 |
| repair_loop_test | PASS | 0.8 |
| self_control_test | PASS | 1.7 |
| state_gate_test | PASS | 1.2 |
| state_manager_test | PASS | 1.1 |
| state_perf_test | PASS | 1.1 |
| veto_gate_test | PASS | 1.2 |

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

### pet_visual_test

```
[PASS] kenar: lip_sync sonrasi oturma klibi clip=Sitting_idle.vrma
[PASS] kenar: jest wave sonrasi ledge_sitting pose=ledge_sitting
[PASS] kenar: jest wave sonrasi oturma klibi clip=Sitting_idle.vrma
[PASS] kenar: lucy_state standing sonrasi ledge_sitting pose=ledge_sitting
[PASS] kenar: lucy_state standing sonrasi oturma klibi clip=Sitting_idle.vrma
[FAIL] kenar: lucy_state sitting sonrasi ledge_sitting pose=sitting
[PASS] kenar: lucy_state sitting sonrasi oturma klibi clip=Sitting_idle.vrma
[FAIL] kenar: pose standing (WS) sonrasi ledge_sitting pose=standing
[FAIL] kenar: pose standing (WS) sonrasi oturma klibi clip=Idle.vrma
[FAIL] kenar: idle sonrasi ledge_sitting pose=standing
[FAIL] kenar: idle sonrasi oturma klibi clip=Idle.vrma
5 TEST BAŞARISIZ.
```

