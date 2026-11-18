"""Araç çalıştırma katmanı (Jarvis'in mixin'i): izin/onay, sonuç biçimleme,
tekrar koruması ve araç yönlendirmesi. brain.py'den ayrıldı (Faz 5); davranış aynı.
"""
import json
import time

from core.jarvis_log import swallowed as _swallowed
from core.brain_policy import (
    AUTONOMOUS_TOOLS,
    AUTOSTART_PATH_PARTS,
    CRITICAL_BROWSER_PATTERNS,
    CRITICAL_CLICK_WORDS,
    CRITICAL_POWERSHELL_PATTERNS,
    DESTRUCTIVE_TYPE_PATTERNS,
    EXECUTABLE_EXTS,
    MAX_TOOL_RESULT_CHARS,
    RISKY_AFTER_UNTRUSTED,
    ROUTINE_GUI_TOOLS,
    SENSITIVE_WINDOW_KEYWORDS,
    STATE_CHANGING_TOOLS,
    UNTRUSTED_SOURCE_TOOLS,
)
from core.brain_util import (
    _REPEAT_GUARD_LIMIT,
    _REPEAT_GUARD_TOOLS,
    _fmt_when,
    _is_esc_pressed,
    _norm_tr,
    _parse_local_dt,
)
from tools.browser import (
    browser_back,
    browser_click,
    browser_close,
    browser_open,
    browser_scroll,
    browser_state,
    browser_type,
)
from tools.local import (
    clipboard_get,
    clipboard_set,
    edit_file,
    get_active_context,
    is_safe_readonly_powershell,
    list_dir,
    media_control,
    open_target,
    read_file,
    run_powershell,
    screen_click,
    search_files,
    write_file,
)
from tools.vision import analyze_image_base64, capture_and_analyze_screen
from tools.web import search_web_live



class ToolExecutorMixin:
    def _needs_approval(self, tool_name, arguments=None):
        args = arguments if isinstance(arguments, dict) else {}
        # Bu turda web/ekran/dosya içeriği okunduysa yazma/zamanlama/kod araçları onaysız çalışmaz.
        if tool_name in RISKY_AFTER_UNTRUSTED and getattr(self, "_turn_untrusted", False):
            return True
        if tool_name in ("write_file", "edit_file"):
            p = str(args.get("path") or args.get("file_path") or "").casefold().replace("/", "\\")
            if p.endswith(EXECUTABLE_EXTS) or any(part in p for part in AUTOSTART_PATH_PARTS):
                return True
        if tool_name in AUTONOMOUS_TOOLS:
            return False
        if tool_name in ("browser_click", "browser_type"):
            blob = _norm_tr(json.dumps(args, ensure_ascii=False))
            return any(pat in blob for pat in CRITICAL_BROWSER_PATTERNS)

        if tool_name == "run_powershell":
            # OLUMLU liste: yalnız salt-okur komutlar onaysız. Kara liste (substring) atlatılabiliyordu.
            cmd = str(args.get("command", ""))
            cmd_low = _norm_tr(cmd)
            return (not is_safe_readonly_powershell(cmd)
                    or any(pat in cmd_low for pat in CRITICAL_POWERSHELL_PATTERNS))

        if tool_name in ROUTINE_GUI_TOOLS:
            if tool_name == "press":
                key_str = _norm_tr(" ".join(str(v) for v in args.values()))
                return "delete" in key_str or "del" in key_str.split("+")

            if tool_name == "type":
                text_val = _norm_tr(str(args.get("text", "")))
                return any(pat in text_val for pat in DESTRUCTIVE_TYPE_PATTERNS)

            if tool_name in ("click", "tap", "drag"):
                blob = _norm_tr(json.dumps(args, ensure_ascii=False))
                return any(word in blob for word in CRITICAL_CLICK_WORDS)

            return False

        return True

    def _request_approval(self, tool_name, arguments):
        print("\n" + "=" * 48)
        print("JARVIS KRİTİK İŞLEM ONAYI")
        print(f"Araç: {tool_name}")

        safe_arguments = dict(arguments)
        for key in ("text", "content"):
            if key in safe_arguments:
                value = str(safe_arguments[key])
                safe_arguments[key] = value[:160] + ("..." if len(value) > 160 else "")

        print("Parametreler:", json.dumps(safe_arguments, ensure_ascii=False, indent=2))
        print("=" * 48)

        try:
            answer = input("Bu işlemi gerçekleştireyim mi? (e/H): ")
        except (KeyboardInterrupt, EOFError):
            print("\nİşlem iptal edildi.")
            return False

        return answer.strip().lower() in ("e", "evet", "y", "yes")

    def _format_tool_result(self, result, question=""):
        if isinstance(result, dict) and isinstance(result.get("content"), list):
            parts = []
            for item in result["content"]:
                if item.get("type") == "text":
                    parts.append(item.get("text", ""))
                elif item.get("type") == "image":
                    img_data = item.get("data", "")
                    mime_type = item.get("mimeType", "image/png")
                    if img_data:
                        print("JARVIS EKRAN > Görüntü analiz ediliyor...")
                        analysis = analyze_image_base64(img_data, mime_type=mime_type, question=question)
                        parts.append(f"[EKRAN ANALİZİ]\n{analysis}")
                    else:
                        parts.append("[Araç boş görüntü döndürdü.]")
                else:
                    parts.append(json.dumps(item, ensure_ascii=False, default=str))

            if result.get("isError"):
                parts.insert(0, "ARAÇ HATASI:")
            output = "\n".join(parts)
        else:
            output = json.dumps(result, ensure_ascii=False, default=str)

        if len(output) > MAX_TOOL_RESULT_CHARS:
            output = output[:MAX_TOOL_RESULT_CHARS] + "\n[Sonuç uzun olduğu için kısaltıldı.]"
        return output or "Araç boş sonuç döndürdü."

    def _execute_tool(self, name, arguments, question="", on_approval=None):
        """Araç çağrısı. Pencere durumunu değiştirebilen araçlarda önce/sonra pencere listesini
        karşılaştırıp beklenmedik kapanmaları sonuca ekler (modelin yanlış hedefi fark etmesi için)."""
        track = name in STATE_CHANGING_TOOLS and not (
            name == "media_control" and str((arguments or {}).get("action", "")).lower() in ("now_playing", "status", "current")
        )
        before = None
        if track:
            try:
                from tools import window_state
                before = window_state.snapshot()
            except Exception:
                before = None
        result = self._execute_tool_inner(name, arguments, question=question, on_approval=on_approval)
        if before is not None:
            try:
                from tools import window_state
                time.sleep(0.3)  # arayüzün toparlanması için kısa bekleme
                note = window_state.diff_text(before, window_state.snapshot())
                if note:
                    result = f"{result}\n{note}"
            except Exception:
                _swallowed()
        return result

    def _repeat_guard(self, name, arguments):
        """Aynı araç+argüman 2 kez çalıştıysa 3.'yü engelle (tıklama/medya döngüsü)."""
        n = str(name or "").strip().lower()
        if n not in _REPEAT_GUARD_TOOLS:
            return ""
        try:
            sig = json.dumps(arguments or {}, sort_keys=True, ensure_ascii=False, default=str)[:300]
        except Exception:
            sig = str(arguments)[:300]
        with self._tool_guard_lock:
            count = sum(1 for old_n, old_sig in self._recent_tool_sigs
                        if old_n == n and old_sig == sig)
            if count >= _REPEAT_GUARD_LIMIT:
                return (
                    f"repeat_loop: '{n}' aynı argümanla {count} kez çalıştırıldı. "
                    "Aynı tıklama/medya komutunu tekrar etme; farklı bir yol dene veya "
                    "kullanıcıya durumu söyle."
                )
            self._recent_tool_sigs.append((n, sig))
        return ""

    def _execute_tool_inner(self, name, arguments, question="", on_approval=None):
        from soul.safety_shield import is_killed, check_sandbox_path
        _guard_msg = self._repeat_guard(name, arguments)
        if _guard_msg:
            try:
                from core import agent_events
                agent_events.emit("repeat_blocked", task_id=getattr(self, "_agent_task_id", ""),
                                  name=str(name), detail=_guard_msg[:180])
            except Exception:
                _swallowed()
            return _guard_msg
        if is_killed():
            return "ACİL KILL-SWITCH AKTİF: Tüm otonom işlemler durduruldu. Devam etmek için yeni komut ver."
        for _k in ("path", "file_path", "target", "directory"):
            if isinstance(arguments, dict) and arguments.get(_k):
                _ok_sb, _msg_sb = check_sandbox_path(str(arguments.get(_k)), write_mode=(name in ("write_file", "edit_file", "delete_file")))
                if not _ok_sb:
                    return _msg_sb
        if _is_esc_pressed():
            return "ACİL DURDURMA (ESC): İşlem kullanıcı tarafından iptal edildi."

        _needs = self._needs_approval(name, arguments)
        if name in UNTRUSTED_SOURCE_TOOLS:
            self._turn_untrusted = True  # sonraki riskli araçlar bu tur onay ister
        if _needs:
            approved = (
                on_approval(name, arguments)
                if on_approval is not None
                else self._request_approval(name, arguments)
            )
            if not approved:
                return "Kullanıcı onay vermedi. İşlem gerçekleştirilmedi."

        if name == "set_behavior_mode":
            try:
                from soul import self_control
                res = self_control.set_behavior_mode(**{k: v for k, v in (arguments or {}).items() if v is not None})
                st = res.get("state") or {}
                return f"Davranış ayarlandı: modlar={st.get('modes')} | poz={st.get('pose')}"
            except Exception as exc:
                return f"Davranış ayarlanamadı: {exc}"

        if name == "see_screen":
            try:
                from tools.ui_tree import get_context_snapshot
                _win = (get_context_snapshot().get("active_window") or "").casefold()
                if any(k in _win for k in SENSITIVE_WINDOW_KEYWORDS):
                    return f"GİZLİLİK KALKANI AKTİF: Ekranda hassas bir pencere ('{_win}') açık olduğu için ekran görüntüsü buluta gönderilmedi. Yerel UI ağacını (inspect_ui_tree) kullanabilirsin."
            except Exception:
                _swallowed()

        if name == "wait_for_screen_change":
            from core.screen_watcher import wait_for_screen_change
            return wait_for_screen_change(
                timeout_sec=float(arguments.get("timeout_sec", 5.0)),
                threshold=float(arguments.get("threshold", 0.018)),
            )

        if name == "get_screen_change_status":
            from core.screen_watcher import get_screen_change_status
            return str(get_screen_change_status())
        if name == "run_self_diagnosis":
            from core.self_awareness import run_self_diagnosis
            return run_self_diagnosis()
        if name == "inspect_ui_tree":
            from tools.ui_tree import inspect_ui_tree
            return inspect_ui_tree(max_items=int(arguments.get("max_items", 45)))

        if name == "click_ui_element":
            from tools.ui_tree import click_ui_element
            return click_ui_element(
                target_name=str(arguments.get("target_name", "")),
                double_click=bool(arguments.get("double_click", False)),
                right_click=bool(arguments.get("right_click", False)),
            )

        if name == "type_into_ui_element":
            from tools.ui_tree import type_into_ui_element
            return type_into_ui_element(
                target_name=str(arguments.get("target_name", "")),
                text=str(arguments.get("text", "")),
                press_enter=bool(arguments.get("press_enter", False)),
            )

        if name == "smooth_drag":
            from tools.ui_tree import smooth_drag
            return smooth_drag(
                x1=int(arguments.get("x1", 0)),
                y1=int(arguments.get("y1", 0)),
                x2=int(arguments.get("x2", 0)),
                y2=int(arguments.get("y2", 0)),
            )

        if name == "get_context_snapshot":
            from tools.ui_tree import get_context_snapshot
            from core.clipboard_watcher import get_latest_clipboard_event
            snap = get_context_snapshot()
            clip = get_latest_clipboard_event()
            if clip:
                snap["latest_clipboard"] = {"kind": clip.get("kind"), "hint": clip.get("hint"), "preview": (clip.get("content") or "")[:160]}
            return str(snap)

        # Yazma öncesi anlık görüntü: Recovery yanlış giden değişikliği geri alabilsin.
        if name in ("write_file", "edit_file"):
            try:
                _p = str(arguments.get("path") or arguments.get("file_path") or "").strip()
                if _p:
                    from memory import agent_journal
                    agent_journal.snapshot(_p, getattr(self, "_agent_task_id", ""))
            except Exception:
                _swallowed()

        if name == "run_multistep_plan":
            from core.task_planner import run_multistep_plan
            goal_txt = str(arguments.get("goal") or question).strip()
            return run_multistep_plan(
                goal_txt,
                executor_fn=lambda step_p: self.run_background_task(step_p),
            )
        if name == "schedule_job":
            rep_min = float(arguments.get("repeat_minutes", 0) or 0)
            run_at_raw = str(arguments.get("run_at") or "").strip()
            run_at = None
            if run_at_raw:
                run_at = _parse_local_dt(run_at_raw)
                if run_at is None:
                    return "HATA: run_at biçimi geçersiz. 'YYYY-MM-DD HH:MM' ya da 'HH:MM' kullan."
                if run_at <= time.time():
                    return f"HATA: '{run_at_raw}' geçmiş bir zaman. [ŞU AN] bilgisine göre ileri bir zaman ver."
            elif arguments.get("delay_minutes") in (None, ""):
                return "HATA: delay_minutes ya da run_at verilmeli."
            delay_min = float(arguments.get("delay_minutes") or 0)
            jid = self.scheduler.add_job(
                title=str(arguments.get("title", "")),
                delay_seconds=delay_min * 60.0,
                kind=str(arguments.get("kind", "reminder")),
                payload=str(arguments.get("payload", "")),
                interval_sec=int(rep_min * 60),
                run_at=run_at,
            )
            when = run_at if run_at else time.time() + max(1.0, delay_min * 60.0)
            extra = f", {rep_min:g} dk'da bir tekrarlanır" if rep_min > 0 else ""
            return f"Zamanlı görev kuruldu -> ID: {jid} ({_fmt_when(when)}{extra})."
        if name == "list_scheduled_jobs":
            jobs = self.scheduler.list_jobs()
            if not jobs:
                return "Bekleyen zamanlanmış görev yok."
            return "\n".join(
                f"- ID {j['id']} [{j['kind']}] {j['title']} @ {_fmt_when(j['run_at'])}"
                + (f" (her {int(j['interval_sec'] // 60)} dk)" if j.get("interval_sec") else "")
                for j in jobs
            )
        if name == "cancel_scheduled_job":
            tc = str(arguments.get("title_contains") or "").strip()
            if tc:
                n = self.scheduler.cancel_matching(tc)
                return f"{n} zamanlı görev iptal edildi." if n else f"Başlığında '{tc}' geçen bekleyen görev bulunamadı."
            ok = self.scheduler.cancel_job(int(arguments.get("job_id", 0) or 0))
            return "Zamanlı görev iptal edildi." if ok else "Belirtilen zamanlı görev bulunamadı."

        if name == "watch_context":
            from tools.video import get_watch_context
            return get_watch_context()
        if name == "start_video_commentary":
            try:
                from core import state_manager
                if not state_manager.can("screen_comment"):
                    return "Eray şu an ekran yorumlarını kapattı. Önce 'yorum yapabilirsin' demeli."
            except Exception:
                _swallowed()
            from tools.video import build_commentary_payload
            from core import narration
            narrate = str(arguments.get("mode") or "").lower().startswith("anlat")
            # Canlı test 3b: "devamlı/durmadan anlat" ~40 sn'de bir oluyordu; anlatım ~20 sn'de bir.
            interval = float(arguments.get("interval_minutes") or (0.35 if narrate else 3.5))
            interval = max(0.3 if narrate else 1.0, min(30.0, interval))
            delay = 3.0 if narrate else 60.0   # anlatım istendiğinde hemen başlar
            self.scheduler.cancel_matching("Video yorumu")  # eski yorum işi varsa çiftlenmesin
            jid = self.scheduler.add_job(
                title="Video yorumu",
                delay_seconds=delay,
                kind="task",
                payload=build_commentary_payload(str(arguments.get("note") or ""), narrate=narrate),
                interval_sec=int(interval * 60),
            )
            narration.note_started(int(interval * 60))
            # Gerçek zamanları söyle (eskiden anlatımda bile "ilk yorum ~1 dk sonra" yazıyordu → Lucy yanlış söyledi).
            first = "birkaç saniye içinde" if delay < 10 else "yaklaşık 1 dk sonra"
            return (f"{'Sürekli anlatım' if narrate else 'Birlikte izleme yorumları'} başladı -> ID: {jid}. İlk "
                    f"{'anlatım' if narrate else 'yorum'} {first}, ardından her ~{int(interval * 60)} sn'de bir. "
                    "Eray 'anlatma/bırak/yeter' derse sistem kendisi durdurur.")
        if name == "stop_video_commentary":
            from core import narration
            r = narration.stop("araç")
            return (f"Video yorumu durduruldu (doğrulandı: {r['jobs']} zamanlı iş iptal, {r['tasks']} çalışan görev "
                    "durduruldu)." if (r["jobs"] or r["tasks"]) else "Bekleyen veya çalışan video yorumu görevi yoktu.")

        if name == "start_background_task":
            tp = str(arguments.get("task_prompt") or question).strip()
            tt = str(arguments.get("title") or "").strip()
            rec = self.tasks.submit(tp, title=tt)
            return (
                f"Arka plan görevi başlatıldı -> ID: {rec.id} | Başlık: {rec.title}\n"
                "[NOT: Görev az önce kuyruğa alındı; henüz hiçbir adım yapılmadı. Eray'a yalnızca başlattığını söyle; "
                "açılan sayfa, ilerleme veya sonuç uydurma. Gerçek durum için [CANLI ARKA PLAN GÖREVLERİ] bölümüne bak.]"
            )
        if name == "list_background_tasks":
            items = self.tasks.list_tasks()
            if not items:
                return "Şu an arka planda kayıtlı görev yok."
            return "\n".join(
                f"- {t.id} [{t.status}] {t.title} :: {t.progress}"
                for t in items[-10:]
            )
        if name == "cancel_background_task":
            tid = str(arguments.get("task_id", "")).strip()
            ok = self.tasks.cancel(tid)
            return f"Görev {tid} iptal edildi." if ok else f"Görev {tid} bulunamadı veya zaten bitmiş."

        if name == "web_search":
            return search_web_live(str(arguments.get("query") or question), max_results=4)
        if name.startswith("browser_"):
            with self._browser_lock:
                if name == "browser_open":
                    return browser_open(str(arguments.get("url", "")))
                if name == "browser_state":
                    return browser_state()
                if name == "browser_click":
                    return browser_click(
                        element_id=arguments.get("element_id"),
                        text=str(arguments.get("text", "")),
                    )
                if name == "browser_type":
                    return browser_type(
                        text=str(arguments.get("text", "")),
                        element_id=arguments.get("element_id"),
                        clear=bool(arguments.get("clear", True)),
                        press_enter=bool(arguments.get("press_enter", False)),
                    )
                if name == "browser_scroll":
                    return browser_scroll(
                        direction=str(arguments.get("direction", "down")),
                        amount=int(arguments.get("amount", 1100)),
                    )
                if name == "browser_back":
                    return browser_back()
                if name == "browser_close":
                    return browser_close()

        if False and name == "browser_open":
            return browser_open(str(arguments.get("url", "")))
        if name == "browser_state":
            return browser_state()
        if name == "browser_click":
            return browser_click(
                element_id=arguments.get("element_id"),
                text=str(arguments.get("text", "")),
            )
        if name == "browser_type":
            return browser_type(
                text=str(arguments.get("text", "")),
                element_id=arguments.get("element_id"),
                clear=bool(arguments.get("clear", True)),
                press_enter=bool(arguments.get("press_enter", False)),
            )
        if name == "browser_scroll":
            return browser_scroll(
                direction=str(arguments.get("direction", "down")),
                amount=int(arguments.get("amount", 1100)),
            )
        if name == "browser_back":
            return browser_back()
        if name == "browser_close":
            return browser_close()

        if name == "list_dir":
            return list_dir(str(arguments.get("path", ".")))
        if name == "search_files":
            return search_files(
                str(arguments.get("pattern", "")),
                path=str(arguments.get("path", ".")),
                file_glob=str(arguments.get("file_glob", "*")),
            )
        if name == "read_file":
            return read_file(str(arguments.get("path", "")))
        if name == "write_file":
            return write_file(
                str(arguments.get("path", "")),
                str(arguments.get("content", "")),
                mode=str(arguments.get("mode", "overwrite")),
            )
        if name == "edit_file":
            return edit_file(
                str(arguments.get("path", "")),
                str(arguments.get("old_text", "")),
                str(arguments.get("new_text", "")),
            )
        if name == "delete_file":
            from tools.local import delete_file
            return delete_file(str(arguments.get("path", "")))
        if name == "restore_file":
            from tools.local import restore_file
            return restore_file(str(arguments.get("name") or arguments.get("path") or ""))
        if name == "close_app":
            from tools.close_app import close_app
            return close_app(str(arguments.get("target", "")), bool(arguments.get("force", False)))
        if name == "open_target":
            return open_target(str(arguments.get("target", "")), str(arguments.get("browser", "")))
        if name == "open_youtube_latest":
            from tools import youtube_fast
            q = str(arguments.get("query", "") or arguments.get("channel", "")).strip()
            if arguments.get("open", True):
                return youtube_fast.open_latest(q)
            return youtube_fast.find_latest(q)
        if name == "get_active_context":
            return get_active_context()
        if name == "clipboard_get":
            return clipboard_get()
        if name == "clipboard_set":
            return clipboard_set(str(arguments.get("text", "")))
        if name == "run_powershell":
            return run_powershell(
                str(arguments.get("command", "")),
                cwd=str(arguments.get("cwd", "")),
            )

        if name == "media_control":
            return media_control(str(arguments.get("action", "play_pause")))
        if name == "screen_click":
            return screen_click(
                arguments.get("x", 0),
                arguments.get("y", 0),
                button=str(arguments.get("button", "left")),
                double=bool(arguments.get("double", False)),
            )

        if name in ("see", "see_screen"):
            print("JARVIS GÖZ > Monitörler analiz ediliyor...")
            q = arguments.get("question") or question or "Tüm monitörlerde ne var?"
            mon = arguments.get("monitor", 0)
            analysis = capture_and_analyze_screen(question=q, monitor=mon)
            return f"[GÜNCEL EKRAN GÖRÜŞÜ]\n{analysis}"

        if name not in self.mcp_tool_names:
            return "HATA: İstenen araç kayıtlı değil."

        try:
            with self._mcp_lock:
                result = self.computer.call_tool(name, arguments, timeout=60)
            return self._format_tool_result(result, question=question)
        except Exception as error:
            return f"Araç çalıştırma hatası: {error}"
