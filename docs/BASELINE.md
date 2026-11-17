# Test Baseline

Tarih: 2026-11-17 20:34  
Sunucu: açık  
Özet: PASS 31 | FAIL 0 | TIMEOUT 0 | SKIP 0 | toplam 31

> Testler **sistem Python 3.12** ile: `python tests/run_all.py`. `pet_visual_test` canlı sunucu ister:
> `python -m uvicorn server:app --port 8765`. Koşucu geçici `lucy_state` kullanır (`JARVIS_LUCY_STATE_FILE`).
> Bakış teşhisi: `python tools/gaze_probe.py` (sunucu açıkken).

| Test | Durum | Süre (sn) |
|---|---|---|
| agents_test | PASS | 4.8 |
| anim_pack_test | PASS | 1.1 |
| brain_structure_test | PASS | 2.1 |
| bus_modules_test | PASS | 1.2 |
| config_state_test | PASS | 0.3 |
| consciousness_test | PASS | 1.2 |
| emotion_engine_test | PASS | 0.8 |
| fast_chat_no_agents_test | PASS | 3.3 |
| fast_lane_test | PASS | 1.2 |
| features_test | PASS | 4.3 |
| headless_smoke_test | PASS | 5.9 |
| jealousy_test | PASS | 1.8 |
| live_session_fixes_test | PASS | 0.8 |
| log_test | PASS | 1.1 |
| mind_test | PASS | 0.4 |
| pet_ledge_logic_test | PASS | 2.1 |
| pet_physics_test | PASS | 0.2 |
| pet_state_test | PASS | 1.8 |
| pet_visual_test | PASS | 18.0 |
| pet_window_test | PASS | 2.0 |
| pet_windows_test | PASS | 0.2 |
| phone_test | PASS | 2.2 |
| posture_contract_test | PASS | 0.2 |
| posture_machine_test | PASS | 1.7 |
| repair_loop_test | PASS | 0.8 |
| self_control_test | PASS | 1.7 |
| state_gate_test | PASS | 2.6 |
| state_manager_test | PASS | 1.2 |
| state_perf_test | PASS | 0.9 |
| turn_pipeline_test | PASS | 5.5 |
| veto_gate_test | PASS | 0.2 |
