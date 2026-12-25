"""Denetim kapsamı: hangi araç YAN ETKİLİ (eylem) sayılır — tek kaynak (CT1 B7, 2026-11-20).

Critic yalnız yan etkili araçlarda çalışır. Okuma/görme turlarında (see_screen, watch_context, read_file, web_search...)
critic hem 2-3 sn gecikme hem de "araç çağrılmadı" gibi yanlış redler üretiyordu (ölçülen red oranı %39).
Tüketiciler: `core.brain_agent._is_action_tool` (denetimi açan kapı) ve `core.agents.critic.last_action` (uzlaşmada
son eylemin seçimi). Bağımlılığı yoktur (katman: `core.agents` → `core.brain*` içe aktarması gerekmez).
"""

ACTION_TOOL_HINTS = ("write", "edit", "delete", "remove", "send", "payment", "install", "powershell")
# Exact result headers owned by file_hands, doc_hands and doc_media. The path and other data follow the colon.
OUTPUT_HEADERS = {
    "make_dir": "OLUŞTURULDU (doğrulandı):", "copy_path": "KOPYALANDI (doğrulandı):",
    "move_path": "TAŞINDI (doğrulandı):", "zip_paths": "ZIP'LENDİ (doğrulandı):",
    "unzip": "AÇILDI (doğrulandı):", "write_document": "YAZILDI (doğrulandı):",
    "edit_document": "DÜZENLENDİ (doğrulandı):", "make_qr": "QR YAZILDI (doğrulandı):",
    "save_screenshot": "KAYDEDİLDİ (doğrulandı):",
}
ACTION_TOOLS = frozenset({
    *OUTPUT_HEADERS,
    "schedule_job", "cancel_scheduled_job", "start_background_task", "run_multistep_plan",
    "browser_click", "browser_type", "press", "type", "click", "drag", "tap",
    # CT1 B8: uygulama kapatma / geri getirme de yan etkilidir (doğrulanmışsa denetçi atlanır, doğrulanamadıysa çalışır;
    # eskiden kapsam dışıydı → "DOĞRULANAMADI" kapatma denetimsiz geçiyordu).
    "close_app", "restore_file", "browser_close",
})


def is_action_tool(name: str) -> bool:
    """Araç yan etki yaratıyor mu? (critic yalnız bunlarda çalışsın)"""
    n = str(name or "").strip().lower()
    if not n:
        return False
    return n in ACTION_TOOLS or any(h in n for h in ACTION_TOOL_HINTS)
