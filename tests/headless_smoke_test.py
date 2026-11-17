import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.brain import Jarvis
from soul.safety_shield import trigger_kill_switch, reset_kill_switch


def main():
    j = Jarvis()
    results = []
    try:
        # 1. Öz-teşhis aracı testi
        r_diag = j._execute_tool("run_self_diagnosis", {})
        assert "[OK]" in r_diag and "[HATA]" not in r_diag, f"Teşhis hatası: {r_diag}"
        results.append("1. [PASS] run_self_diagnosis")

        # 2. Bağlam ve imleç okuma testi
        r_ctx = j._execute_tool("get_context_snapshot", {})
        assert "active_window" in r_ctx and "cursor" in r_ctx, f"Bağlam hatası: {r_ctx}"
        results.append("2. [PASS] get_context_snapshot")

        # 3. UI Automation ağacı okuma testi
        r_ui = j._execute_tool("inspect_ui_tree", {"max_items": 10})
        assert "Aktif Pencere:" in r_ui, f"UI Tree hatası: {r_ui}"
        results.append("3. [PASS] inspect_ui_tree")

        # 4. Kum havuzu (Sandboxing) koruma testi
        r_sb = j._execute_tool("write_file", {"path": "C:\\Windows\\System32\\hack.txt", "content": "x"})
        assert "KUM HAVUZU ENGELİ" in r_sb, f"Sandbox aşımı: {r_sb}"
        results.append("4. [PASS] Sandbox klasör engeli")

        # 5. Kill-Switch anında dondurma ve sıfırlama testi
        trigger_kill_switch("Headless Test")
        r_ks = j._execute_tool("inspect_ui_tree", {})
        assert "ACİL KILL-SWITCH AKTİF" in r_ks, f"Kill-Switch durdurmadı: {r_ks}"
        reset_kill_switch()
        results.append("5. [PASS] Kill-Switch dondurma & sıfırlama")

        # 6. Piksel izleyici durum testi
        r_px = j._execute_tool("get_screen_change_status", {})
        assert "diff_ratio" in r_px, f"Piksel izleyici hatası: {r_px}"
        results.append("6. [PASS] get_screen_change_status")

        # 7. Self-awareness canlı prompt enjeksiyon testi
        from core.self_awareness import format_self_awareness_context
        sa_ctx = format_self_awareness_context("Kendinde neler değişti?", j.available_tools)
        assert "SÜRÜM VE YETENEK ENVANTERİ" in sa_ctx, "Self-awareness bağlamı oluşmadı"
        results.append("7. [PASS] format_self_awareness_context")

    finally:
        j.close()

    print("\n".join(results))
    print("\nTÜM HEADLESS TESTLER BAŞARIYLA GEÇTİ (7/7).")


if __name__ == "__main__":
    main()