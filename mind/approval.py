"""Onay — bir KONUŞMADIR, kelime ayrıştırıcısı değil (ADR-043; G-SEC ölçüt (a), ADR-013).

Kök neden (canlı test 2026-11-19 20:42:59): Eray "Ne için lazım onay?" dedi; eski ayrıştırıcı "onay" kelimesini görüp
ONAY saydı ve fare tıklama PowerShell'i gerçekten çalıştı ("onay vermiyorum" da onaydı). Yeni akış (`converse`):

1. Lucy işi insan diliyle sorar (aracın adı + etkisi + hedefin adı; ham kod ve tam yol okunmaz).
2. Eray'ın cevabı Anlama çekirdeğinden geçer (bağlam: bu soru, son konuşma, kipler).
3. İş yalnız KANITLA yapılır: Eray'ın sözünden tam bu işe izin veren kısmın alıntısı sözde gerçekten geçer; soru,
   değişiklik/koşul yok; güven yeterli (`Anlam.consent_for`).
4. Soru → Lucy kendi sözüyle açıklar ve yeniden sorar. Değişiklik/koşul → iş yapılmaz; Eray'ın sözü ve anlamı araç
   sonucuna gider, model planı değiştirir. Anlaşılmayan / cevapsız → iş yapılmaz (kelime yedeği YOK).
"""
from __future__ import annotations

import re

from core.jarvis_log import swallowed as _swallowed

MAX_ROUNDS = 3   # kaçak döngü sınırı: soru-cevap doğal sürer ama sonsuza gitmez


class ApprovalResult:
    """Onay sonucu: bool gibi davranır (eski kodla uyumlu) + `note` (Eray'ın sözü ve anlamı → araç sonucuna).
    `stop`: Eray cevabında görevi durdurdu/vazgeçti (döngü görevi keser). `changes`: cevabın anlaşılmış davranış
    değişiklikleri (ör. "sus"; döngü uygular), `reply`: Eray'ın sözü."""

    __slots__ = ("approved", "note", "stop", "changes", "reply")

    def __init__(self, approved: bool, note: str = "", *, stop: bool = False, changes: tuple = (), reply: str = ""):
        self.approved = bool(approved)
        self.note = str(note or "")
        self.stop = bool(stop)
        self.changes = tuple(changes or ())
        self.reply = str(reply or "")

    def __bool__(self) -> bool:
        return self.approved

    def __repr__(self) -> str:
        return f"ApprovalResult({self.approved}, {self.note!r}{', stop' if self.stop else ''})"


_EFFECT = {
    "forget_all_memory": "konuşmalarımızı, öğrendiğim her şeyi ve pano geçmişini KALICI olarak sileceğim; geri alınamaz "
                         "(hatırlatmalar ve rutinler kalır)",
    "run_powershell": "bilgisayarda bir PowerShell komutu çalıştıracağım",
    "write_file": "bir dosyaya yazacağım",
    "edit_file": "bir dosyayı değiştireceğim",
    "start_background_task": "arka planda kod çalıştıracağım",
    "schedule_job": "zamanlanmış bir iş kuracağım",
    "browser_click": "tarayıcıda bir düğmeye basacağım",
    "browser_type": "tarayıcıda bir alana yazacağım",
    "click": "ekranda bir yere tıklayacağım",
    "press": "bir tuşa basacağım",
    "type": "bir yere yazı yazacağım",
}


# PowerShell komutunun İNSAN dilinde etkisi (canlı test 3b, 2026-11-19: soru ham komutu okuyordu —
# "Hedef: $shell = New-Object -ComObject Shell.Application…" → Eray "saçma şeyler söyledi"). Ham komut terminalde kalır.
# (desen, hedefli kalıp, hedefsiz kalıp) — ilk eşleşen kazanır.
_PS_ACTIONS: list[tuple[re.Pattern, str, str]] = [
    # Canlı test 2026-11-19: fare tıklaması "'[DllImport(...)…' programını başlatacağım" diye okunuyordu.
    (re.compile(r"setcursorpos|mouse_event|sendinput|\.click\(\)", re.I),
     "fareyle {t} tıklayacağım", "fareyle ekranda bir yere tıklayacağım"),
    (re.compile(r"sendkeys|keybd_event", re.I), "klavyeden tuşlara basacağım", "klavyeden tuşlara basacağım"),
    (re.compile(r"namespace\(\s*10\s*\).*(movehere|invokeverb|undelete|restore)|restore-recyclebin", re.I | re.S),
     "Geri Dönüşüm Kutusu'ndaki '{t}' öğesini geri getireceğim", "Geri Dönüşüm Kutusu'ndan bir öğeyi geri getireceğim"),
    (re.compile(r"namespace\(\s*10\s*\)|recycle", re.I),
     "Geri Dönüşüm Kutusu'na bakacağım", "Geri Dönüşüm Kutusu'na bakacağım"),
    (re.compile(r"remove-item|\b(rm|del|erase|rmdir|rd)\b|clear-recyclebin", re.I),
     "'{t}' öğesini KALICI olarak sileceğim; geri alınamaz", "bir şeyi KALICI olarak sileceğim; geri alınamaz"),
    (re.compile(r"stop-process|taskkill", re.I), "'{t}' programını zorla kapatacağım; kaydedilmemiş iş kaybolabilir",
     "bir programı zorla kapatacağım; kaydedilmemiş iş kaybolabilir"),
    (re.compile(r"restart-computer|stop-computer|shutdown", re.I), "bilgisayarı kapatacağım ya da yeniden başlatacağım",
     "bilgisayarı kapatacağım ya da yeniden başlatacağım"),
    (re.compile(r"uninstall|remove-package|winget\s+remove", re.I), "'{t}' programını kaldıracağım",
     "bir programı kaldıracağım"),
    (re.compile(r"winget|choco|install-package|msiexec|pip\s+install", re.I), "'{t}' programını kuracağım",
     "bir program kuracağım"),
    (re.compile(r"set-itemproperty|new-itemproperty|remove-itemproperty|\breg\s+(add|delete)", re.I),
     "bir sistem ayarını değiştireceğim ('{t}')", "bir sistem ayarını değiştireceğim"),
    (re.compile(r"invoke-webrequest|\biwr\b|\bcurl\b|\bwget\b|start-bitstransfer", re.I),
     "internetten '{t}' indireceğim", "internetten bir şey indireceğim"),
    (re.compile(r"move-item|\bmove\b|\bmv\b", re.I), "'{t}' öğesini başka yere taşıyacağım", "bir dosyayı taşıyacağım"),
    (re.compile(r"rename-item|\bren\b", re.I), "'{t}' öğesinin adını değiştireceğim", "bir dosyanın adını değiştireceğim"),
    (re.compile(r"copy-item|\bcopy\b|\bcp\b", re.I), "'{t}' öğesini kopyalayacağım", "bir dosyayı kopyalayacağım"),
    (re.compile(r"new-item|\bmkdir\b|\bmd\b", re.I), "'{t}' oluşturacağım", "yeni bir dosya ya da klasör oluşturacağım"),
    # "Start-Sleep" (bekle) program başlatmak değildir: tireli PowerShell komut adları hariç.
    (re.compile(r"start-process|(?<![\w-])start(?![\w-])", re.I), "'{t}' programını başlatacağım",
     "bir program başlatacağım"),
]
_QUOTED = re.compile(r"\"([^\"]+)\"|'([^']+)'")
_PATHISH = re.compile(r"[A-Za-z]:[\\/][^\s;|\"']+|[^\s;|\"']+\.[A-Za-z0-9]{1,5}\b")


def _short(name: str, limit: int = 40) -> str:
    """Yolun yalnız son parçası (tam yol okunmaz)."""
    base = re.split(r"[\\/]", str(name or "").strip().strip("\"'"))[-1]
    return base if len(base) <= limit else base[: limit - 1] + "…"


def _ps_target(cmd: str) -> str:
    """İlk tırnaklı değer (değişken/biçim değil) ya da yol benzeri sözcük → yalnız adı."""
    for a, b in _QUOTED.findall(cmd):
        val = (a or b).strip().strip("*")
        # Kod parçası hedef adı değildir (ör. '[DllImport("user32.dll")] public static…' sesli okunuyordu).
        # Parantez kod işareti sayılmaz: "Yeni Metin Belgesi (2).txt" gerçek bir dosya adıdır.
        if val and not val.startswith(("$", "{")) and not any(ch in val for ch in "[];{}=<>"):
            return _short(val)
    m = _PATHISH.search(cmd)
    if m:
        return _short(m.group(0))
    m = re.search(r"(?:install|remove|uninstall)\s+(?:--?\w+\s+)*([\w.\-]+)", cmd, re.I)
    return _short(m.group(1)) if m else ""


def describe(tool_name: str, arguments: dict | None = None) -> str:
    """Onay gereken işin insan dilinde etkisi + hedefin adı (ham komut/tam yol değil)."""
    args = arguments if isinstance(arguments, dict) else {}
    if tool_name == "run_powershell":
        cmd = str(args.get("command") or "")
        t = _ps_target(cmd)
        pos = re.search(r"setcursorpos\(\s*(-?\d+)\s*,\s*(-?\d+)\s*\)", cmd, re.I)
        if pos:   # fare tıklaması: hedef, ekrandaki yerin insan dilindeki adı
            t = "ekranın üst kısmına" if int(pos.group(2)) < 120 else "ekranda bir yere"
        for rx, with_t, without_t in _PS_ACTIONS:
            if rx.search(cmd):
                return "PowerShell komutuyla " + (with_t.format(t=t) if t and "{t}" in with_t else without_t)
        return "bilgisayarda bir PowerShell komutu çalıştıracağım" + (f" ('{t}' ile ilgili)" if t else "")
    effect = _EFFECT.get(str(tool_name), f"{str(tool_name).replace('_', ' ')} aracını çalıştıracağım")
    target = ""
    for key in ("path", "file_path", "title", "url", "text"):
        val = str(args.get(key) or "").strip()
        if val:
            if key in ("path", "file_path"):
                target = _short(val)
            elif key == "url":
                target = re.sub(r"^\w+://(www\.)?", "", val).split("/")[0]
            else:
                target = val if len(val) <= 40 else val[:39] + "…"
            break
    return effect + (f": '{target}'" if target else "")


def question(tool_name: str, arguments: dict | None = None) -> str:
    """Aracın (insan dilinde) adı + etkisi + hedefin adı (G-SEC ölçüt a). Sesli okunur: ham kod ve tam yol YOK."""
    return f"Onay lazım: {describe(tool_name, arguments)}. Onaylıyor musun?"


def why(tool_name: str, arguments: dict | None = None) -> str:
    """Bu iş neden onay istiyor — Eray "ne için lazım?" diye sorarsa Lucy'nin açıklamasına giren gerçek neden."""
    if tool_name == "run_powershell":
        return ("PowerShell komutu bilgisayarda değişiklik yapabildiği için yalnız okuma yapan komutları sormadan "
                "çalıştırıyorum; bu komut okumanın ötesine geçiyor")
    if tool_name in ("write_file", "edit_file"):
        return "çalıştırılabilir bir dosyaya ya da otomatik başlayan bir yere yazacağım"
    return "bu iş bilgisayarda kalıcı bir değişiklik yapabilir ya da dışarıya bir şey gönderebilir"


def _explain_default(ctx: dict) -> str:
    """Lucy, Eray'ın onayla ilgili sorusunu kendi sözüyle cevaplar ve yeniden sorar (hazır cümle yok)."""
    try:
        from core.live_voice import generate_live_reaction

        return generate_live_reaction(
            f"Eray'a şu iş için onay sordun: {ctx['ne']}. Eray'ın isteği: {ctx.get('istek') or 'bilinmiyor'}. "
            f"Neden onay gerekiyor: {ctx['neden']}. Eray şunu dedi: «{ctx['soz']}» (anlamı: {ctx['anlam']}). "
            "Sorusunu kendi sözünle, kısa ve dürüst cevapla; sonunda bu işi yapıp yapmamanı tekrar sor.",
            fallback=ctx["soru"])
    except ImportError:
        return ctx["soru"]


def _speak(speaker, text: str) -> None:
    if speaker is None or not text:
        return
    try:
        speaker.speak(text, block=True)
    except Exception:  # noqa: BLE001 — ses düşse de onay kararı güvenli kalır (iş yapılmaz)
        _swallowed()


def converse(speaker, listener, tool_name: str, arguments: dict | None = None, *, prefix: str = "",
             request: str = "", understand_fn=None, explain_fn=None, verify_fn=None) -> ApprovalResult:
    """Onay konuşması. İş yalnız Eray'ın sözündeki KANITLA ve bağımsız denetçinin de onayıyla yapılır; diğer her
    durumda karar Lucy'ye/modele döner."""
    from core.mind import pending

    if understand_fn is None:
        from core.understanding import understand as understand_fn
    if verify_fn is None:
        from core.understanding import verify_consent as verify_fn
    explain_fn = explain_fn or _explain_default
    ne = describe(tool_name, arguments)
    soru = question(tool_name, arguments)
    q = pending.open("onay", ne, details={"tool": str(tool_name), "neden": why(tool_name, arguments),
                                          "istek": str(request or "")[:200]})
    _speak(speaker, f"{prefix}{soru}")
    changes: tuple = ()   # konuşma boyunca anlaşılan davranış değişiklikleri ("sus, ne için lazım?" kaybolmasın)
    for _round in range(MAX_ROUNDS):
        reply = ""
        try:
            reply = str(listener.listen_once(timeout=12, silence_duration=0.95, smart_endpoint=False) or "").strip()
        except Exception:  # noqa: BLE001 — dinleme hatası = cevap yok = iş yapılmaz
            _swallowed()
        if not reply:
            pending.resolve(q.id, "cevap yok")
            return ApprovalResult(False, "Eray cevap vermedi; iş yapılmadı.")
        anlam = understand_fn(reply, source="voice", pending=[q])
        if anlam is None:
            pending.resolve(q.id, "anlaşılamadı")
            return ApprovalResult(False, f"Eray'ın cevabı anlaşılamadı («{reply}»); iş yapılmadı. Gerekirse ona sor.")
        changes += tuple(c for c in anlam.changes() if c not in changes)
        if any(c.tur in ("durdur", "vazgec") for c in changes):
            # "dur dur, hepsini bırak": iş yapılmaz VE görev durur (eskiden "planı değiştir" denip döngü sürüyordu).
            pending.resolve(q.id, "durduruldu")
            return ApprovalResult(False, f"Eray'ın sözü: «{reply}». Anlamı: {anlam.anlam}. Eray görevi durdurdu; "
                                         "görev durduruldu, başka araç deneme.", stop=True, changes=changes, reply=reply)
        ok, neden = anlam.consent_for(q.id, reply)
        if ok and verify_fn(reply, q):
            pending.resolve(q.id, "onay")
            return ApprovalResult(True, f"Eray onay verdi ({neden}).", changes=changes, reply=reply)
        if ok:   # anlama "izin" dedi ama bağımsız denetçi katılmadı → emin değiliz: Lucy yeniden sorar, iş yapılmaz
            _speak(speaker, explain_fn({"ne": ne, "neden": why(tool_name, arguments), "istek": request, "soz": reply,
                                        "anlam": f"{anlam.anlam} (Lucy bu cevaptan emin olamadı)", "soru": soru}))
            continue
        cevap = anlam.answer(q.id)
        if cevap is not None and cevap.sorusu and not cevap.istenen_degisiklik:
            _speak(speaker, explain_fn({"ne": ne, "neden": why(tool_name, arguments), "istek": request, "soz": reply,
                                        "anlam": anlam.anlam, "soru": soru}))
            continue
        pending.resolve(q.id, "yapılmadı")
        ek = f" İstediği değişiklik: {cevap.istenen_degisiklik}." if cevap is not None and cevap.istenen_degisiklik else ""
        return ApprovalResult(False, f"Eray'ın sözü: «{reply}». Anlamı: {anlam.anlam}.{ek} Bu haliyle yapılmadı; "
                                     "Eray'ın istediğine göre planı değiştir ya da ona sor.", changes=changes, reply=reply)
    pending.resolve(q.id, "sonuçlanmadı")
    return ApprovalResult(False, "Onay konuşması sonuçlanmadı; iş yapılmadı.", changes=changes, reply=reply)


def _approval_followup(result, cancel_event=None):
    """Onay cevabının anlamı: davranış değişiklikleri (ör. "sus") uygulanır; durdurma/vazgeçme görevi gerçekten keser
    (`cancel_event`). Görev durduysa True."""
    from soul import self_control
    for ch in getattr(result, "changes", ()) or ():
        if ch.tur in ("durdur", "vazgec"):
            continue   # görevi durdurmak cancel_event'in işi; vazgeç eski bir işi kapatmasın
        try:
            self_control.apply_change(ch, getattr(result, "reply", ""))
        except Exception:  # noqa: BLE001 — değişiklik uygulanamazsa onay kararı yine geçerli
            _swallowed()
    if getattr(result, "stop", False) and cancel_event is not None:
        cancel_event.set()
        return True
    return False
