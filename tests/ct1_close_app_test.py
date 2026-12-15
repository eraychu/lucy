"""CT1 Task 8 (B7): uygulama kapatma eli kapanışı engelleyen onay penceresini kendisi geçer; gözlemci–denetçi uzlaşması.

Kayıt (canlı test 1, 20:18:01–20:18:47): Eray "Bir de opera penceresini kapatır mısın?" → `close_app` ×2 → `see_screen`
→ `run_powershell` (SendKeys ENTER, onaya düştü) → `close_app` = 49.75 sn. Gözlemci "kanıtlarda pencere kapanmadı",
denetçi puan 100. Doğrusu:
- `close_app` WM_CLOSE sonrası kalan pencerede modal kanıtı arar (aynı süreçte yeni beliren etkin pencere ve/veya asıl
  pencere devre dışı), YALNIZ o onay penceresine varsayılan düğmeyi verir, sonucu yeniden doğrular.
- `critic.reconcile`: gözlemci fix/abort derken son yan etkili aracın doğrulanmış kanıtı yoksa denetçi kabul edemez.
Gerçek pencere/masaüstü yok: sahte Win32 katmanı (`os_impl`); ağ yok.
"""
import logging
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

logging.disable(logging.WARNING)

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# the real anti-cheat sensor must not leak into this test (a game running on the machine would change the paths under test)
from perception import anticheat as _ac  # noqa: E402

_ac._scm_reader = lambda names: {n: _ac.ABSENT for n in names}
_ac._proc_reader = lambda: []
_ac.reset()
TMP = Path(tempfile.mkdtemp(prefix="ct1_close_app_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP))

import config.settings  # noqa: E402,F401 — .env'i yükler; anahtarlar SONRA temizlenir

for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:   # numbered Deploy keys, AWS too
    os.environ.pop(_k, None)

from tools import close_app as C  # noqa: E402

PASS = 0
OPERA_PID = 4242
DIALOG = 202
DIALOG_TITLE = "Sekmeler kapatılsın mı?"


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


class FakeOS:
    """Sahte Win32: pencereler bellekte; tuş/ileti yalnız kayda geçer.

    Asıl pencere 101 (varsayılan Opera). WM_CLOSE'ta `on_close` kipine göre davranır:
    - "modal": aynı süreçte onay penceresi (202) belirir; `owned` → sahibi 101; `disable` → 101 devre dışı;
      `listed=False` → pencere listesinde görünmez (yalnız `popup_of` ile bulunur).
    - "unowned": aynı süreçte sahipsiz yeni pencere (207) belirir, 101 etkin kalır (kapanış onayı DEĞİL).
    `preexisting` → 101'de WM_CLOSE'tan ÖNCE açık «Yazdır» modalı (210) vardır.
    """

    def __init__(self, dialog_closes=True, owned=True, disable=True, listed=True, on_close="modal",
                 preexisting=False, main_proc="opera.exe", main_title="Komik video - YouTube - Opera",
                 dialog_title=DIALOG_TITLE):
        me = os.getpid()
        self.wins = {
            101: {"title": main_title, "pid": OPERA_PID, "proc": main_proc, "enabled": True},
            303: {"title": "Jarvis 3D", "pid": me, "proc": "python.exe", "enabled": True},
            404: {"title": "Dosya Gezgini", "pid": 300, "proc": "explorer.exe", "enabled": True},
            505: {"title": "Lucy", "pid": 900, "proc": "pythonw.exe", "enabled": True},
        }
        if main_proc != "notepad.exe":
            self.wins[555] = {"title": "alisveris.txt - Not Defteri", "pid": 777, "proc": "notepad.exe", "enabled": True}
        if preexisting:
            self.wins[210] = {"title": "Yazdır", "pid": OPERA_PID, "proc": main_proc, "enabled": True, "owner": 101}
            self.wins[101]["enabled"] = False
        self.dialog_closes, self.owned, self.disable, self.listed = dialog_closes, owned, disable, listed
        self.on_close, self.dialog_title = on_close, dialog_title
        self.posted, self.presses = [], []

    # os_impl arayüzü
    def windows(self):
        return {h: w["title"] for h, w in self.wins.items() if w.get("listed", True)}

    def pid_of(self, h):
        return self.wins.get(h, {}).get("pid", 0)

    def proc_name(self, h):
        return self.wins.get(h, {}).get("proc", "")

    def title_of(self, h):
        return self.wins.get(h, {}).get("title", "")

    def is_enabled(self, h):
        return bool(self.wins.get(h, {}).get("enabled", True))

    def alive(self, h):
        return h in self.wins

    def owner_of(self, h):
        return self.wins.get(h, {}).get("owner", 0)

    def popup_of(self, h):
        for k, w in self.wins.items():
            if w.get("owner") == h and w.get("enabled", True):
                return k
        return 0

    def post_close(self, h):
        self.posted.append(h)
        if h != 101:
            self.wins.pop(h, None)
            return
        if DIALOG in self.wins or 207 in self.wins:
            return
        main = self.wins[101]
        if self.on_close == "unowned":
            self.wins[207] = {"title": "Opera", "pid": OPERA_PID, "proc": main["proc"], "enabled": True}
            return
        self.wins[DIALOG] = {"title": self.dialog_title, "pid": OPERA_PID, "proc": main["proc"], "enabled": True,
                             "owner": 101 if self.owned else 0, "listed": self.listed}
        if self.disable:
            main["enabled"] = False
        # Aynı anda başka bir süreçte beliren alakasız pencere: ona tuş GİTMEMELİ.
        self.wins[606] = {"title": "Bildirim", "pid": 888, "proc": "spotify.exe", "enabled": True}

    def press_default(self, h):
        self.presses.append(h)
        if self.dialog_closes and h == DIALOG:
            self.wins.pop(DIALOG, None)
            self.wins.pop(101, None)


def _run(fake, target):
    with patch.object(C, "_own_hwnds", lambda: {303}), patch.object(C, "VERIFY_SEC", 0.6):
        return C.close_app(target, os_impl=fake)


def test_modal_onay_gecilir():
    fake = FakeOS()
    out = _run(fake, "Opera")
    check(out.startswith("KAPANDI (doğrulandı)"), f"onay geçildi → doğrulanmış kapanış: {out}")
    check("onay penceresi" in out and f"«{DIALOG_TITLE}»" in out and "varsayılan düğmeyle geçildi" in out, out)
    check("geçmişinden geri açılabilir" in out, f"tarayıcı sekmeleri geri alınabilir diye söylenir: {out}")
    check(fake.presses == [DIALOG], f"tuş YALNIZ onay penceresine: {fake.presses}")
    check(fake.posted == [101], f"WM_CLOSE yalnız Opera'ya: {fake.posted}")
    check(fake.alive(555) and fake.alive(606) and fake.alive(303), "başka pencerelere dokunulmadı")


def test_modal_gecilemezse_durust():
    fake = FakeOS(dialog_closes=False)
    out = _run(fake, "Opera")
    check(out.startswith("DOĞRULANAMADI"), f"onay kaldıysa 'kapandı' denmez: {out}")
    check(f"«{DIALOG_TITLE}»" in out and "onay penceresi açık kaldı" in out and "Eray'a sor" in out, out)
    check("KAPANDI" not in out, out)
    check(fake.presses == [DIALOG], f"tek deneme, yalnız onay penceresine: {fake.presses}")


def test_koruma_aynen():
    fake = FakeOS()
    check(_run(fake, "jarvis").startswith("BULUNAMADI"), "Lucy kendi penceresini kapatmaz (kendi hwnd)")
    check(_run(fake, "lucy").startswith("BULUNAMADI"), "Lucy kendi penceresini kapatmaz (başlık)")
    check(_run(fake, "dosya gezgini").startswith("BULUNAMADI"), "sistem süreci (explorer) korunur")
    check(fake.posted == [] and fake.presses == [], f"korunanlara ileti gitmedi: {fake.posted} {fake.presses}")
    check(all(fake.alive(h) for h in (303, 404, 505)), "korunan pencereler açık")
    check({"opera.exe", "explorer.exe"} & C.PROTECTED_PROCS == {"explorer.exe"}, "koruma listesi aynen")


def test_eski_yol_aynen():
    """os_impl verilmezse mevcut yamalanabilir yol çalışır (approval_tools_test ile aynı kalıp); masaüstüne dokunmaz."""
    if sys.platform != "win32":
        return
    wins = {1: "Komik video - YouTube - Opera"}
    with patch("tools.window_state.list_windows", lambda: dict(wins)), \
            patch.object(C, "_proc_name", lambda h: (100, "opera.exe")), \
            patch.object(C, "_own_hwnds", lambda: set()), \
            patch("ctypes.windll.user32.PostMessageW", lambda *a: 1), \
            patch.object(C, "_alive", lambda h: False):
        out = C.close_app("opera")
    check(out.startswith("KAPANDI (doğrulandı)") and "onay penceresi" not in out, out)


def _tools(last_preview, last_ok):
    st = "ok" if last_ok else "unverified"
    return [
        {"name": "close_app", "ok": False, "status": "unverified",
         "preview": "DOĞRULANAMADI: 0/1 pencere kapandı; hâlâ açık: Komik video - YouTube - Opera."},
        {"name": "see_screen", "ok": True, "status": "ok", "preview": "Ekranda 'Sekmeler kapatılsın mı?' penceresi var"},
        {"name": "run_powershell", "ok": True, "status": "ok", "preview": "Komut çalıştı."},
        {"name": "close_app", "ok": last_ok, "status": st, "preview": last_preview},
    ]


OBSERVER = {"verdict": "fix", "reason": "kanıtlarda pencere kapanmadı"}


def test_uzlasma_kanitsiz_gecmez():
    from core.agents import critic, recovery

    v = critic.Verdict(accepted=True, score=100, reasons=["uygun"])
    out = critic.reconcile(v, OBSERVER, _tools("DOĞRULANAMADI: 0/1 pencere kapandı; hâlâ açık: Opera.", False))
    check(out.accepted is False, f"gözlemci kanıtsız derken denetçi kabul edemez: {out.as_dict()}")
    check("kanıtlarda pencere kapanmadı" in out.fix_hint, out.fix_hint)
    check(not out.skipped, "red gerçek red (geri alma/not yolu çalışır)")
    check(recovery.should_retry(out, 0, "standard"), "kurtarma bir tur dener")
    # Kanıt düz metin "doğrulandı" değilse (ör. başarılı ama doğrulamasız) de geçmez.
    out2 = critic.reconcile(critic.Verdict(accepted=True, score=100), OBSERVER, _tools("Komut çalıştı.", True))
    check(out2.accepted is False, "doğrulama kanıtı yoksa kabul kalmaz")
    out3 = critic.reconcile(critic.Verdict(accepted=True, score=100, skipped="error:Timeout"), OBSERVER,
                            _tools("DOĞRULANAMADI: hâlâ açık", False))
    check(out3.accepted is False and not out3.skipped, "fail-open kabul de kanıtsızsa geçmez")


def test_uzlasma_kanitliysa_gecer():
    from core.agents import critic

    ok_text = (f"KAPANDI (doğrulandı): 1 pencere — Komik video - YouTube - Opera — kapanış onay penceresi "
               f"(«{DIALOG_TITLE}») varsayılan düğmeyle geçildi")
    v = critic.Verdict(accepted=True, score=100, reasons=["uygun"])
    out = critic.reconcile(v, OBSERVER, _tools(ok_text, True))
    check(out.accepted is True and out.score == 100, f"doğrulanmış kanıt → kabul kalır: {out.as_dict()}")
    # Gözlemci itiraz etmediyse ya da denetçi zaten reddettiyse dokunulmaz.
    check(critic.reconcile(v, None, _tools("DOĞRULANAMADI", False)) is v, "gözlemci yok → aynen")
    check(critic.reconcile(v, {"verdict": "continue"}, _tools("DOĞRULANAMADI", False)) is v, "gözlemci devam → aynen")
    rej = critic.Verdict(accepted=False, score=20, reasons=["eksik"])
    check(critic.reconcile(rej, OBSERVER, _tools(ok_text, True)) is rej, "denetçi reddi aynen")
    # Yan etkili araç yoksa (salt okuma) uzlaşma devreye girmez.
    ro = [{"name": "see_screen", "ok": True, "preview": "ekran"}]
    check(critic.reconcile(v, OBSERVER, ro) is v, "salt okuma turu → aynen")


def _journal(touched=1):
    rec = {"rollback": 0}

    def _rb(tid):
        rec["rollback"] += 1
        return 1

    return rec, patch("memory.agent_journal.touched", lambda tid: touched), patch("memory.agent_journal.rollback", _rb)


def _recover(log, ask_fails=False, log_after=None):
    """Gerçek `_verify_and_recover`: denetçi hep kabul (puan 100), gözlemci "kanıtlarda pencere kapanmadı".
    `log_after`: kurtarma turundan sonra olay günlüğü (yoksa aynı kalır)."""
    from core import agent_events
    from core import brain as B
    from core.agents import critic, observer

    from core import live_voice

    calls = {"ask": 0, "evaluate": 0, "reconcile": 0, "facts": []}
    real_reconcile = critic.reconcile

    class FakeJarvis:
        _agent_task_id = "ct1-b7"

        def _ask_impl(self, *a, **k):
            calls["ask"] += 1
            if ask_fails:
                raise RuntimeError("kurtarma turu yok")
            return "Opera'yı kapattım."

        ask = _ask_impl   # `getattr(self, "_ask_impl", self.ask)` varsayılanı hevesle okunur

    def _eval(**kw):
        calls["evaluate"] += 1
        return critic.Verdict(accepted=True, score=100, reasons=["uygun"])

    def _rec(*a, **k):
        calls["reconcile"] += 1
        return real_reconcile(*a, **k)

    rec, p_touched, p_rb = _journal()
    with patch.object(critic, "evaluate", _eval), patch.object(critic, "reconcile", _rec), \
            patch.object(observer, "summary", lambda tid: {}), \
            patch.object(observer, "second_opinion", lambda *a, **k: dict(OBSERVER)), \
            patch.object(live_voice, "generate_live_reaction",
                         lambda fact, **k: calls["facts"].append(fact) or "Opera'yı kapattığımı doğrulayamadım."), \
            patch.object(agent_events, "recent",
                         lambda *a, **k: list(log_after if (log_after and calls["ask"]) else log)), p_touched, p_rb:
        out = B.Jarvis._verify_and_recover(FakeJarvis(), "Bir de opera penceresini kapatır mısın?", "İkisi de doğrulandı.")
    return out, calls, rec


def test_verify_and_recover_uzlasir():
    """Uzlaşma HER denetimde (kanıt her turda taze okunur): kurtarmadan sonra son `close_app` hâlâ DOĞRULANAMADI ise
    denetçinin yeni 100'ü de geçmez → nihai cevapta dürüst not; kurtarma turu doğrulanmış kanıt getirirse kabul."""
    stuck = _tools("DOĞRULANAMADI: 0/1 pencere kapandı; hâlâ açık: Opera.", False)
    out, calls, _rec = _recover(stuck)
    # `scope.standard_max_attempts` = 2: kanıt gelmedikçe en çok iki kurtarma turu (her tur sonrası taze denetim)
    check(calls["ask"] == 2, f"kanıtsız kabul → en çok iki kurtarma turu (should_retry sınırı): {calls}")
    check(calls["evaluate"] == 3 and calls["reconcile"] == 3, f"uzlaşma her denetimde (ilk + 2 tur): {calls}")
    # CLAIM_AUDIT cause 3: the unproven claim is not voiced as it stands and carries no canned note; her own words come
    # from the rejection fact (draft claim + the observer's finding).
    check(out == "Opera'yı kapattığımı doğrulayamadım." and "(Not:" not in out, f"kanıt hâlâ yoksa: kendi sözü, hazır not yok: {out}")
    check(len(calls["facts"]) == 1 and "Opera'yı kapattım." in calls["facts"][0] and "pencere kapanmadı" in calls["facts"][0],
          f"ret olgusu söz üretimine gitti: {calls['facts']}")
    done = stuck + [{"name": "close_app", "ok": True, "status": "ok",
                     "preview": f"KAPANDI (doğrulandı): 1 pencere — Opera — kapanış onay penceresi («{DIALOG_TITLE}») "
                                "varsayılan düğmeyle geçildi"}]
    out2, calls2, _rec2 = _recover(stuck, log_after=done)
    _c2 = calls2
    check(calls2["ask"] == 1 and calls2["evaluate"] == 2, f"bir kurtarma turu: {calls2}")
    check(out2 == "Opera'yı kapattım." and not _c2["facts"], f"kurtarma doğrulanmış kanıt getirdi → kabul, söz üretimi yok: {out2}")


def test_uzlasma_geri_alma():
    """Uzlaşma reddinde son eylem `ok` ise geri alma YOK (yalnız kurtarma); son eylem doğrulanamadıysa geri alma var."""
    write_ok = [{"name": "write_file", "ok": True, "status": "ok", "preview": "YAZILDI: C:/Users/Eraychu/Desktop/not.txt"}]
    out, calls, rec = _recover(write_ok, ask_fails=True)
    check(calls["ask"] == 1 and "doğrulayamadım" in out and "(Not:" not in out, f"kurtarma denendi, kendi sözü: {out}")
    check(rec["rollback"] == 0, f"son eylem ok → Eray'ın istediği yazma geri alınmaz: {rec}")
    out2, _c, rec2 = _recover(_tools("DOĞRULANAMADI: 0/1 pencere kapandı; hâlâ açık: Opera.", False), ask_fails=True)
    check(rec2["rollback"] == 1, f"son eylem doğrulanamadı → geri alma yolu aynen: {rec2}")


class FakeU32:
    """Sahte user32: `_Win32.press_default` iletilerini kaydeder. `SetForegroundWindow` YOK (çağrılırsa test düşer)."""

    def __init__(self, cls, defid=True):
        self.cls, self.defid, self.calls = cls, defid, []

    def GetClassNameW(self, h, buf, n):
        buf.value = self.cls
        return len(self.cls)

    def SendMessageTimeoutW(self, h, msg, w, l, flags, timeout, ref):
        self.calls.append(("send", h.value, msg))
        ref._obj.value = ((0x534B << 16) | 7) if self.defid else 0
        return 1

    def PostMessageW(self, h, msg, w, l):
        self.calls.append(("post", h.value, msg, w.value))
        return 1


def test_press_default_win32():
    for cls in ("Chrome_WidgetWin_1", "#32770"):
        for defid in (True, False):
            u = FakeU32(cls, defid)
            with patch.object(C._Win32, "_u32", staticmethod(lambda u=u: u)):
                C._Win32().press_default(DIALOG)
            check(all(c[1] == DIALOG for c in u.calls), f"ileti YALNIZ hedef hwnd'ye: {u.calls}")
            if cls == "#32770":
                cid = 7 if defid else 1
                check([c[0] for c in u.calls] == ["send", "post"] and u.calls[0][2] == 0x0400
                      and u.calls[1][2] == 0x0111 and u.calls[1][3] == cid, f"#32770 → DM_GETDEFID → WM_COMMAND: {u.calls}")
            else:
                check([(c[2], c[3]) for c in u.calls] == [(0x0100, 0x0D), (0x0101, 0x0D)],
                      f"diğer sınıf → WM_KEYDOWN/UP VK_RETURN: {u.calls}")


def test_popup_yolu():
    fake = FakeOS(listed=False)
    out = _run(fake, "Opera")
    check(out.startswith("KAPANDI (doğrulandı)") and fake.presses == [DIALOG], f"listede yok, GW_ENABLEDPOPUP ile: {out}")


def test_yalniz_devre_disi():
    fake = FakeOS(owned=False, disable=True)
    out = _run(fake, "Opera")
    check(out.startswith("KAPANDI (doğrulandı)") and fake.presses == [DIALOG], f"enabled=False modal kanıtı: {out}")


def test_yalniz_sahiplik():
    fake = FakeOS(owned=True, disable=False)
    out = _run(fake, "Opera")
    check(out.startswith("KAPANDI (doğrulandı)") and fake.presses == [DIALOG], f"sahibi asıl pencere: {out}")


def test_sahipsiz_yeni_pencere_tus_yok():
    fake = FakeOS(on_close="unowned")
    out = _run(fake, "Opera")
    check(fake.presses == [], f"aynı PID'de sahipsiz yeni pencere + asıl etkin → tuş yok: {fake.presses}")
    check(out.startswith("DOĞRULANAMADI"), out)


def test_onceden_acik_modal():
    fake = FakeOS(preexisting=True)
    out = _run(fake, "Opera")
    check(fake.presses == [] and fake.posted == [], f"önceden açık modal (yazdırma) → ileti/tuş yok: {fake.posted} {fake.presses}")
    check(out.startswith("DOĞRULANAMADI") and "«Yazdır» penceresi zaten açıktı" in out and "Eray'a sor" in out, out)


def test_tarayici_disi_tus_yok():
    fake = FakeOS(main_proc="notepad.exe", main_title="alisveris.txt - Not Defteri", dialog_title="Kaydedilsin mi?")
    out = _run(fake, "Not Defteri")
    check(fake.posted == [101] and fake.presses == [], f"Not Defteri kaydetme sorusuna tuş gitmez: {fake.presses}")
    check(out.startswith("DOĞRULANAMADI") and "«Kaydedilsin mi?» onay penceresi açık (kaydetme sorusu olabilir)" in out
          and "Eray'a sor" in out, out)


def test_uzlasma_sozlesmesiz_ok():
    from core.agents import critic

    v = critic.Verdict(accepted=True, score=100, reasons=["uygun"])
    tab = [{"name": "browser_tab", "ok": True, "status": "ok", "preview": "Sekme kapatıldı: Komik video - YouTube"}]
    check(critic.reconcile(v, OBSERVER, tab) is v, "browser_tab ok + gözlemci fix → kabul kalır")
    ps = [{"name": "run_powershell", "ok": True, "status": "ok", "preview": "Komut çalıştı."}]
    check(critic.reconcile(v, OBSERVER, ps) is v, "sözleşmesiz eylem ok → kabul kalır")
    ps_bad = [{"name": "run_powershell", "ok": False, "status": "error", "preview": "KOMUT HATASI: erişim yok"}]
    check(critic.reconcile(v, OBSERVER, ps_bad).accepted is False, "eylem ok değilse kabul kalkar")
    wf = [{"name": "write_file", "ok": True, "status": "ok", "preview": "YAZILDI: not.txt"}]
    check(critic.reconcile(v, OBSERVER, wf).accepted is False, "sözleşmeli araçta damga yoksa kabul kalkar")
    # İzin listesi tek kaynakta (`core.agents.action_scope`); critic beyin katmanını içe aktarmaz, davranış aynı.
    import inspect

    from core import brain_agent as BA
    from core.agents import action_scope

    check("from core.brain_agent" not in inspect.getsource(critic) and not hasattr(BA, "_CRITIC_TOOLS"),
          "tek kaynak: critic → brain_agent içe aktarması yok")
    for n in ("write_file", "run_powershell", "close_app", "browser_tab", "see_screen", "click", ""):
        check(BA._is_action_tool(n) == action_scope.is_action_tool(n), f"aynı karar: {n}")
    eco = critic.Verdict(accepted=True, skipped="economy_mode")
    check(critic.reconcile(eco, OBSERVER, _tools("DOĞRULANAMADI", False)) is eco, "ekonomi kipi kabulü aynen")


def main():
    for fn in (test_modal_onay_gecilir, test_modal_gecilemezse_durust, test_koruma_aynen, test_eski_yol_aynen,
               test_popup_yolu, test_yalniz_devre_disi, test_yalniz_sahiplik, test_sahipsiz_yeni_pencere_tus_yok,
               test_onceden_acik_modal, test_tarayici_disi_tus_yok, test_press_default_win32,
               test_uzlasma_kanitsiz_gecmez, test_uzlasma_kanitliysa_gecer, test_uzlasma_sozlesmesiz_ok,
               test_verify_and_recover_uzlasir, test_uzlasma_geri_alma):
        fn()
    print(f"CT1 UYGULAMA KAPATMA + UZLASMA TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
