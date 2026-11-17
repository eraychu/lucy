# Test Baseline

Tarih: 2026-11-17 21:22  
Sunucu: açık  
Özet: PASS 32 | FAIL 0 | TIMEOUT 0 | SKIP 0 | toplam 32

> Testler **sistem Python 3.12** ile: `python tests/run_all.py`. `pet_visual_test` canlı sunucu ister:
> `python -m uvicorn server:app --port 8765`. Koşucu geçici `lucy_state` kullanır (`JARVIS_LUCY_STATE_FILE`).
> Teşhis: `python tools/gaze_probe.py` (bakış), `python tools/omni_probe.py 60` (Omni-Watch CPU/bellek).

| Test | Durum | Süre (sn) |
|---|---|---|
| agents_test | PASS | 4.8 |
| anim_pack_test | PASS | 1.1 |
| brain_structure_test | PASS | 2.2 |
| bus_modules_test | PASS | 1.2 |
| config_state_test | PASS | 0.3 |
| consciousness_test | PASS | 1.2 |
| emotion_engine_test | PASS | 0.8 |
| fast_chat_no_agents_test | PASS | 3.4 |
| fast_lane_test | PASS | 1.2 |
| features_test | PASS | 4.5 |
| headless_smoke_test | PASS | 6.0 |
| jealousy_test | PASS | 1.8 |
| live_session_fixes_test | PASS | 0.8 |
| log_test | PASS | 1.1 |
| mind_test | PASS | 0.4 |
| omni_watch_test | PASS | 2.1 |
| pet_ledge_logic_test | PASS | 1.2 |
| pet_physics_test | PASS | 1.1 |
| pet_state_test | PASS | 0.9 |
| pet_visual_test | PASS | 19.4 |
| pet_window_test | PASS | 1.2 |
| pet_windows_test | PASS | 1.1 |
| phone_test | PASS | 1.4 |
| posture_contract_test | PASS | 1.1 |
| posture_machine_test | PASS | 0.8 |
| repair_loop_test | PASS | 1.7 |
| self_control_test | PASS | 0.8 |
| state_gate_test | PASS | 3.6 |
| state_manager_test | PASS | 0.3 |
| state_perf_test | PASS | 1.8 |
| turn_pipeline_test | PASS | 4.7 |
| veto_gate_test | PASS | 1.1 |
