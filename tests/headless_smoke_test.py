import os
import sys
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main():
    with TemporaryDirectory(prefix="lucy_headless_") as directory, ExitStack() as scope:
        root = Path(directory)
        env = {name: os.environ[name] for name in ("PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC")
               if name in os.environ}
        env.update({
            "HOME": directory,
            "USERPROFILE": directory,
            "APPDATA": str(root / "AppData"),
            "LOCALAPPDATA": str(root / "LocalAppData"),
            "JARVIS_DATA_ROOT": directory,
            "JARVIS_DB_PATH": str(root / "jarvis.db"),
            "JARVIS_API_TOKEN_FILE": str(root / "api_token.txt"),
            "JARVIS_KIRMIZI_CIZGI_V1": "1",
            "LUCY_DEV_PAID": "0",
            "PYTHON_DOTENV_DISABLED": "1",
        })
        scope.enter_context(patch.dict(os.environ, env, clear=True))
        scope.enter_context(patch("dotenv.load_dotenv", return_value=False))
        from core import brain

        scope.enter_context(patch.object(brain, "_require_llm_key"))
        scope.enter_context(patch.object(brain, "make_client", return_value=None))
        scope.enter_context(patch.object(brain, "_build_mcp_manager", return_value=Mock(connect=lambda: [])))
        scope.enter_context(patch("core.brain_exec._is_esc_pressed", return_value=False))
        scope.enter_context(patch("soul.safety_shield._stop_process_trees"))
        scope.enter_context(patch("tools.ui_tree.get_context_snapshot", return_value={
            "active_window": "Fixture", "cursor": [0, 0],
        }))
        scope.enter_context(patch("tools.ui_tree.inspect_ui_tree", return_value="Aktif Pencere: Fixture"))
        (root / "fixture.py").write_text("def fixture():\n    pass\n", encoding="utf-8")
        scope.enter_context(patch("core.secret_guard.BASE_DIR", root))
        scope.enter_context(patch("core.self_awareness.BASE_DIR", root))
        check_tools(brain.Jarvis(), root)


def check_tools(j, root):
    from soul.safety_shield import reset_kill_switch, trigger_kill_switch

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

        # 4. Exercise the real sandbox against a mock system directory under the temporary root.
        protected = root / "Windows" / "System32" / "protected.txt"
        protected.parent.mkdir(parents=True)
        r_sb = j._execute_tool("write_file", {"path": str(protected), "content": "fixture"})
        assert "KUM HAVUZU ENGELİ" in r_sb and not protected.exists(), r_sb
        token = root / "api_token.txt"
        token.write_text("fixture-only", encoding="utf-8")
        approve = Mock(return_value=False)
        r_secret = j._execute_tool("read_file", {"path": str(token)}, on_approval=approve)
        assert "YAPILMADI" in r_secret and "çekirdeğinin anahtarına" in r_secret, r_secret
        approve.assert_not_called()
        results.append("4. [PASS] Sistem klasörü ve çekirdek anahtarı koruması")

        # 5. Kill-Switch anında dondurma ve sıfırlama testi
        trigger_kill_switch("Headless Test")
        r_ks = j._execute_tool("inspect_ui_tree", {})
        assert "ACİL KILL-SWITCH AKTİF" in r_ks, f"Kill-Switch durdurmadı: {r_ks}"
        reset_kill_switch()
        r_resumed = j._execute_tool("inspect_ui_tree", {})
        assert "Aktif Pencere: Fixture" in r_resumed, r_resumed
        results.append("5. [PASS] Kill-Switch dondurma & sıfırlama")

        # 6. Piksel izleyici durum testi
        r_px = j._execute_tool("get_screen_change_status", {})
        assert "diff_ratio" in r_px, f"Piksel izleyici hatası: {r_px}"
        results.append("6. [PASS] get_screen_change_status")

        # 7. Self-awareness: on-demand read-only tool (CL2; no per-turn prompt block any more)
        r_sa = j._execute_tool("inspect_own_code_changes", {})
        assert "[KENDİ KODUM]" in r_sa and "Kod dosyası: 1" in r_sa, f"Öz-farkındalık aracı hatası: {r_sa}"
        results.append("7. [PASS] inspect_own_code_changes")

    finally:
        reset_kill_switch()
        j.close()

    print("\n".join(results))
    print("\nTÜM HEADLESS TESTLER BAŞARIYLA GEÇTİ (7/7).")


if __name__ == "__main__":
    main()
