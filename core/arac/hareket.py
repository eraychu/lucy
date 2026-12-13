"""Her own moves: she invents, tries, keeps and deletes movement for her own body (`core/mind/own_moves` is the store,
`core/mind/move_script` compiles her motion script, `jarvis_bridge.send_action` plays it, the ActionLedger holds the
body's evidence). Five tools of the capability family `hareket`:

  create_move  write a move (a `lucymove` script, or a raw `lucyclip/1` for fine work) -> a DRAFT; no argument = the guide
  try_move     play a draft / kept move on her real body and wait (bounded) for the body's own report
  keep_move    draft -> kept: the move enters her gesture pool (`gesture_catalog.current()`)
  delete_move  to the trash (restorable, not a red line); `restore=true` brings it back
  list_moves   her library: id, revision, kept / draft, what it does

Effect class `gezinme` like the wardrobe / stage tools: reversible, local, only her own library and her own body change;
nothing is sent anywhere. The author is fixed to "lucy" here (a clip cannot claim `eray` / `import`). "Played" is said only
when the body reported it (`action_done` -> ledger); a refusal or a silence is told as it is. Results begin with the
words `tool_result.classify` reads (`HATA`, `BAŞARISIZ`, `DOĞRULANAMADI`) when something did not happen.
"""
from __future__ import annotations

import json
import time

from core.arac.kayit import Arac

_FAM = ("hareket",)
_KAN = frozenset({"beyin", "gorev"})     # chat / life brain, and the task engine's worker (her own-time work)
_KAN_EL = _KAN | frozenset({"yasam"})   # + her life loop hands (`el`): invent / try / keep / list (not delete)
WAIT_MARGIN_S = 4.0       # engineering: the body's report arrives after the clip ends (+ fade out, + the socket)
WAIT_MAX_S = 18.0         # engineering: under the ledger's pending TTL (20 s), where an unreported send expires
WAIT_POLL_S = 0.1
DESCRIBE_LINES = 12       # engineering: lines of "what the move does" in a result
_TRIED: set[tuple[str, int]] = set()      # (id, rev) the body confirmed in this run: keep_move tells her when it was not


def _kil(x, n: int = 220) -> str:
    return " ".join(str(x or "").split())[:n]


# ----------------------------------------------------------------------------- guide

_HAM_ON = ("Ham klip (`clip`, lucyclip/1) yalnız ince iş için: {\"schema\":\"lucyclip/1\",\"id\":\"own_x\",\"title\":\"…\","
           "\"meaning\":{…script'teki gibi},\"duration_s\":0.3..12,\"layer\":\"upper\"|\"full\",\"base\":\"rest\","
           "\"tracks\":{\"bones\":{\"<kemik>\":[{\"t\":sn,\"euler_deg\":[x,y,z],\"ease\":\"smooth\"}]},"
           "\"expr\":{\"happy\":[{\"t\":sn,\"w\":0..1}]}}}. Değer, dinlenme duruşuna eklenen DELTA'dır (derece, XYZ Euler); "
           "açı sınırlarını aşan değer kırpılır ve not düşülür. Üç isteğe bağlı alan daha: \"base\":\"rest\"|\"sit\"|\"lie\" "
           "(hangi duruş için yazdığın: sit/lie ile layer \"upper\" olur, delta o oturma/yatma duruşundan başlar, duruş değişince "
           "hareket kesilir); \"blend\":\"override\"|\"additive\" (additive: delta o an ne yapıyorsa onun ÜSTÜNE biner, yalnız "
           "layer \"upper\" + base \"rest\"); \"loop\":\"once\"|\"until_stopped\"|2..12 (tek döngüyü yazarsın, beden en çok 12 sn "
           "tekrar eder; yeni bir hareket, durdur ya da duruş değişimi keser). Kemikler ve eksenler:\n")


def _kilavuz(ham: bool) -> str:
    from core.mind import move_script

    # The guide names the tools of this module (`create_move`, `try_move`); a neutral tail adds the working order.
    out = move_script.SCRIPT_GUIDE + (
        "\nİş sırası: create_move (taslak) → try_move (bedeninde dene; DOĞRULANDI gelmeden oynadı deme) → gerekirse aynı id "
        "ile create_move (yeni taslak sürümü) → beğendiğini keep_move. meaning'e quiet_desk:true yazarsan (ve kind:\"jest\") "
        "hareket sessiz bir masa jesti sayılır; saklayınca kendi zamanında da kendiliğinden seçilebilir. Yazdığın şey sözle anlatılır, görmeden yargılarsın; "
        "dışarıdan çizilmiş hâline kendime_bak(ne='klip', ad=<id>) ile bakarsın; oynatınca gerçek hâli bedeninde olur.")
    if not ham:
        return out
    try:
        from core.mind import move_clip

        g = json.loads((move_clip.ROOT / "config" / "move_pose_guide.json").read_text(encoding="utf-8"))
        satirlar = "\n".join(str(x) for x in (g.get("lines") or []))
        return out + "\n\n" + _HAM_ON + str(g.get("how_to_read") or "") + "\n" + satirlar
    except (ImportError, OSError, ValueError, TypeError):
        return out + "\n\n(Ham kemik kılavuzu okunamadı.)"


# ----------------------------------------------------------------------------- shared helpers

def _sn(x) -> str:
    try:
        return f"{float(x):.1f}"
    except (TypeError, ValueError):
        return "?"


def _json_obj(v, ad: str):
    """A model may pass an object or its JSON text. -> (dict | None, error)."""
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return None, f"HATA: `{ad}` geçerli bir JSON nesnesi olmalı (metin olarak verdiysen JSON'u bozma)."
    if not isinstance(v, dict):
        return None, f"HATA: `{ad}` bir nesne (JSON {{…}}) olmalı."
    return v, ""


def _id(args: dict) -> str:
    return str((args or {}).get("id") or "").strip()


def _anlat(clip: dict) -> list[str]:
    """What the clip does, in plain Turkish per key moment (forward kinematics: where each hand is), consecutive equal
    lines merged, at most DESCRIBE_LINES lines."""
    from core.mind import move_body

    satirlar = move_body.describe(clip, 0.5)[1:]
    out: list[str] = []
    son = None
    for ln in satirlar:
        t, _, rest = ln.partition(" — ")
        if rest == son:
            continue
        son = rest
        out.append(f"{t.strip()}: {rest}")
    if len(out) > DESCRIBE_LINES:
        adim = (len(out) - 1) / (DESCRIBE_LINES - 1)
        out = [out[round(i * adim)] for i in range(DESCRIBE_LINES)]
    return out


def _metrik_satiri(m: dict) -> str:
    if not m:
        return ""
    parca = []
    hiz = m.get("en_hizli_rad_s") or {}
    if hiz:
        k, v = max(hiz.items(), key=lambda kv: kv[1])
        parca.append(f"en hızlı uzuv: {k} ({v} rad/sn)")
    for el, d in (m.get("eller") or {}).items():
        parca.append(f"{el} {d.get('yol_kol_boyu')} kol boyu yol, erişim {d.get('erisim_orani')}")
    return "Ölçüler: " + "; ".join(parca) + "." if parca else ""


# ----------------------------------------------------------------------------- create

def _olustur(args: dict, b) -> str:
    del b
    from core.mind import move_script, own_moves

    a = args or {}
    script, clip = a.get("script"), a.get("clip")
    if not script and not clip:
        return _kilavuz(str(a.get("kilavuz") or "").strip().lower() in ("ham", "clip", "raw"))
    if script and clip:
        return "HATA: `script` ile `clip` birlikte verilmez; hareketi biriyle yaz (çoğu zaman `script`)."
    notlar: list[str] = []
    metrik: dict = {}
    olgular: list[str] = []
    if script:
        s, hata = _json_obj(script, "script")
        if s is None:
            return hata
        res = move_script.compile_script(s)
        notlar = list(res.get("notes") or [])
        metrik = res.get("metrics") or {}
        olgular = list(res.get("facts") or [])
        if not res.get("ok"):
            e = "\n".join("- " + _kil(x, 400) for x in (res.get("errors") or ["bilinmeyen sorun"]))
            return ("HATA: hareket yazılamadı, taslak kaydedilmedi. Düzeltip aynı id ile tekrar gönder:\n" + e
                    + ("\nNotlar: " + " | ".join(_kil(x, 200) for x in notlar) if notlar else ""))
        clip = res["clip"]
    else:
        clip, hata = _json_obj(clip, "clip")
        if clip is None:
            return hata
    saved = own_moves.save_draft(clip, "lucy")        # author is fixed here: a clip cannot claim eray / import
    if not saved.get("ok"):
        e = "\n".join("- " + _kil(x, 400) for x in (saved.get("errors") or ["bilinmeyen sorun"]))
        return "HATA: hareket kaydedilemedi, düzeltip tekrar gönder:\n" + e
    c = saved["clip"]
    notlar += [x for x in (saved.get("clipped") or []) if x not in notlar]
    cid, rev = c["id"], saved["rev"]
    kept = own_moves.get(cid)
    out = [f"TASLAK KAYDEDİLDİ: {cid} r{rev} — «{_kil(c.get('title'), 60)}», {_sn(c.get('duration_s'))} sn, katman {c.get('layer')}."
           + (f" (Saklı r{kept.get('rev')} olduğu gibi duruyor; bu taslak onu keep_move'a kadar değiştirmez.)" if kept else "")
           + " Henüz jest havuzunda DEĞİL: try_move ile bedeninde dene, beğenirsen keep_move."]
    if notlar:
        out.append("Derleyici notları (ne kırpıldı / uzatıldı / itildi): " + " | ".join(_kil(x, 240) for x in notlar[:8]))
    ms = _metrik_satiri(metrik)
    if ms:
        out.append(ms)
    try:
        if not olgular:                     # a raw clip: the same measured facts, taken at every half second
            from core.mind import move_body
            olgular = move_body.beat_facts(c)
        out.append("Ne yapıyor, nasıl duruyor (çözülmüş iskeletten ölçüldü, önden bakış; yorumsuz, görmeden):\n  "
                   + "\n  ".join(olgular or _anlat(c)))
        out.append(f"Nasıl göründüğüne kendime_bak(ne='klip', ad='{cid}') ile bakabilirsin (yeniden çizim: bir görüntü ve ölçüler).")
    except (ImportError, OSError, ValueError, KeyError, TypeError, IndexError):
        out.append("(Hareketin sözlü dökümü çıkarılamadı; try_move ile bedeninde dene.)")
    return "\n".join(out)


# ----------------------------------------------------------------------------- try

def _dongu_notu(clip: dict) -> str:
    """For a looped move: the engineering maximum as a fact (a loop is one clip of repeated cycles, it ends by itself)."""
    if clip.get("loop", "once") == "once":
        return ""
    try:
        from core.mind import move_clip

        cap = move_clip.limits()["global"]["max_duration_s"]
    except (ImportError, OSError, ValueError, KeyError, TypeError):
        return ""
    return (f" Bu bir döngü: en çok {cap:g} sn'lik klip olarak oynar ve kendiliğinden biter; ondan önce yeni bir [anim:], yürümek, "
            "dur komutu ya da (duruşa bağlı hareketlerde) duruş değişimi onu keser.")


def _oynat(args: dict, b) -> str:
    del b
    from core.mind import action_ledger, move_clip, own_moves

    a = args or {}
    cid = _id(a)
    if not cid:
        return "HATA: `id` yok (hangi hareketi denemek istiyorsun? list_moves ile bak)."
    if not move_clip.ID_RE.match(cid):
        return "HATA: geçersiz hareket adı (id): own_ ile başlar, küçük harf/rakam/alt çizgi içerir."
    rev = a.get("rev")
    if rev in (None, ""):
        d = own_moves.draft(cid)
        k = own_moves.get(cid)
        clip = d or k
        rev = int(clip["rev"]) if clip else None
    else:
        try:
            rev = int(rev)
        except (TypeError, ValueError):
            return "HATA: `rev` bir sayı olmalı."
        clip = own_moves.get(cid, rev)
    if clip is None or rev is None:
        return f"HATA: '{cid}' diye bir hareket ya da o sürüm yok (list_moves ile bak)."
    taslak = own_moves.draft(cid)
    durum = "taslak" if taslak and int(taslak.get("rev") or 0) == rev else "saklı"
    try:        # a move written for a posture does not play in another one: the body's posture is a fact, nothing is sent
        from core import posture

        neden = move_clip.base_mismatch(clip, posture.current())
    except (ImportError, OSError, ValueError, KeyError, TypeError, AttributeError):
        neden = ""
    if neden:
        return f"BAŞARISIZ — oynamadı: {cid} r{rev}: {neden}. Oynadığını söyleme."
    sure = float(clip.get("duration_s") or 3.0)
    if clip.get("loop", "once") != "once":      # a loop plays as one clip of its repeated cycles (up to the body's longest clip)
        try:
            sure = float((own_moves.compiled(cid, rev) or {}).get("duration_s") or sure)
        except (OSError, ValueError, KeyError, TypeError):
            pass
    bekle = min(WAIT_MAX_S, sure + WAIT_MARGIN_S)
    try:
        import jarvis_bridge

        t0 = time.time()
        sent = jarvis_bridge.send_action(cid, {"rev": rev}, source="rule")
    except Exception as exc:  # noqa: BLE001 - the bridge is the body's door: any failure is an honest "did not play"
        return f"BAŞARISIZ — oynamadı: {cid} r{rev} bedene gönderilemedi ({type(exc).__name__})."
    if not sent:
        why = _kil(getattr(sent, "reason", "") or "beden kabul etmedi", 160)
        return f"BAŞARISIZ — oynamadı: {cid} r{rev} ({why}). Bedenin kapalı ya da bağlı değilse bu normaldir; yaptım deme."
    bitis = time.monotonic() + bekle
    while True:
        sonuc, neden = action_ledger.outcome(cid, t0)
        if sonuc in ("done", "failed", "expired"):
            break
        if time.monotonic() >= bitis:
            sonuc = "timeout"
            break
        time.sleep(WAIT_POLL_S)
    if sonuc == "done":
        _TRIED.add((cid, rev))
        return (f"OYNADI (DOĞRULANDI): bedenin {cid} r{rev} ({durum}) hareketini oynadığını bildirdi. "
                + ("Beğendiysen keep_move; değiştirmek istersen aynı id ile create_move." if durum == "taslak"
                   else "Saklı hareketin bedeninde oynadı.")
                + _dongu_notu(clip))
    if sonuc == "failed":
        return (f"BAŞARISIZ — oynamadı: {cid} r{rev}; beden bildirdi: {_kil(neden or 'sebep verilmedi', 160)}. "
                "Oynadığını söyleme.")
    return (f"DOĞRULANAMADI: {cid} r{rev} bedene gönderildi ama beden {round(bekle)} sn içinde oynadığını (ya da "
            "oynamadığını) bildirmedi; oynayıp oynamadığı bilinmiyor. Oynadığını söyleme.")


# ----------------------------------------------------------------------------- keep / delete / list

def _katalogda(cid: str) -> bool:
    try:
        from core.mind import gesture_catalog

        return cid in gesture_catalog.current()
    except (ImportError, OSError, ValueError, TypeError, KeyError, AttributeError):
        return False


def _kendiliginden(cid: str) -> bool:
    try:
        from core.mind import gesture_catalog

        return cid in gesture_catalog.spontaneous_pool()
    except (ImportError, OSError, ValueError, TypeError, KeyError, AttributeError):
        return False


def _sakla(args: dict, b) -> str:
    del b
    from core.mind import own_moves

    cid = _id(args)
    if not cid:
        return "HATA: `id` yok."
    taslak = own_moves.draft(cid)
    tried = bool(taslak) and (cid, int(taslak.get("rev") or 0)) in _TRIED
    res = own_moves.keep(cid)
    if not res.get("ok"):
        return "HATA: saklanamadı: " + " ".join(_kil(x, 300) for x in (res.get("errors") or ["bilinmeyen sorun"]))
    rev = res["rev"]
    if not _katalogda(cid):
        havuz = "Saklandı ama jest havuzunda görünmüyor (kapalı işaretli olabilir); havuza girdiğini söyleme."
    elif _kendiliginden(cid):
        havuz = ("Hareket artık jest havuzunda: cevaplarında, sessiz masa anlarında kendi zamanında ve Eray 'bunu yap' "
                 "dediğinde seçilebilir.")
    else:
        havuz = ("Hareket artık jest havuzunda: cevaplarında ve Eray 'bunu yap' dediğinde seçilebilir; kendi zamanında "
                 "kendiliğinden seçilmez (küçük sessiz bir jest olsun istersen meaning.quiet_desk:true ve kind:\"jest\" ile "
                 "yeni sürüm yaz).")
    return (f"SAKLANDI: {cid} r{rev}. {havuz}"
            + ("" if tried else " Not: bu sürümü bu açılışta bedeninde oynatıp doğrulamadın; nasıl göründüğünü bilmiyorsun (kendime_bak ile çizimine bakabilirsin)."))


def _sil(args: dict, b) -> str:
    del b
    from core.mind import own_moves

    a = args or {}
    cid = _id(a)
    if not cid:
        return "HATA: `id` yok."
    if a.get("restore") is True:
        res = own_moves.restore(cid)
        if not res.get("ok"):
            return "HATA: geri getirilemedi: " + " ".join(_kil(x, 300) for x in (res.get("errors") or ["?"]))
        saklimi = own_moves.get(cid) is not None
        return (f"GERİ GELDİ: {cid} çöpten çıktı ({'saklı hareket' if saklimi else 'taslak'} olarak)."
                + (" Jest havuzuna döndü." if saklimi and _katalogda(cid) else ""))
    res = own_moves.delete(cid)
    if not res.get("ok"):
        return "HATA: silinemedi: " + " ".join(_kil(x, 300) for x in (res.get("errors") or ["?"]))
    _TRIED.difference_update({k for k in _TRIED if k[0] == cid})
    return (f"ÇÖPE ATILDI: {cid} jest havuzundan çıktı"
            + ("" if not _katalogda(cid) else " (YİNE DE katalogda görünüyor; çıktığını söyleme)")
            + ". Kalıcı silinmedi: delete_move id=… restore=true ile geri gelir.")


def _listele(args: dict, b) -> str:
    del args, b
    from core.mind import own_moves

    rows = own_moves.list()
    if not rows:
        return "Henüz hiç hareketin yok. create_move ile ilkini yazabilirsin (script vermeden çağırırsan kılavuz gelir)."
    out = []
    for r in rows:
        if r.get("kept"):
            durum = "saklı" + (" + yeni taslak" if r.get("has_draft") else "")
        else:
            durum = "taslak (saklanmadı)"
        out.append(f"- {r.get('id')} r{r.get('rev')} [{durum}] {_sn(r.get('duration_s'))} sn, {r.get('layer')}, yazar {r.get('author')}: "
                   f"«{_kil(r.get('title'), 50)}» — {_kil((r.get('meaning') or {}).get('short'), 80)}")
    kept = sum(1 for r in rows if r.get("kept"))
    return f"Hareketlerin: {kept} saklı, {len(rows) - kept} yalnız taslak.\n" + "\n".join(out)


# ----------------------------------------------------------------------------- declarations

_ID_SEMA = {'type': 'string', 'description': "Hareketin adı: own_ ile başlar, küçük harf/rakam/alt çizgi (ör. own_selam)."}

ARACLAR = (
    Arac(
        ad='create_move',
        tarif=("Kendi bedenin için yeni bir hareket YAZAR; taslak olarak kaydeder (saklamadıkça jest havuzuna girmez). "
               "`script` = `lucymove` hareket yazısı (vuruşlar, ellerin yeri, parmaklar, baş/gövde, yüz). Script VERMEDEN "
               "çağırırsan yazı kılavuzunu verir: ilk seferde önce onu oku (`kilavuz='ham'`: ham kemik anahtarlı `clip` "
               "kılavuzu). Aynı id ile tekrar çağırmak o hareketin yeni bir taslak sürümünü yapar; düzeltme böyle olur. "
               "Hata gelirse Türkçe nedenlerini düzeltip tekrar gönder. Sonuç, derleyici notlarını ve hareketin ne yaptığını "
               "sözle verir."),
        sema={'type': 'object',
              'properties': {
                  'script': {'type': 'object', 'description': "lucymove hareket yazısı (kılavuzdaki biçim)."},
                  'clip': {'type': 'object', 'description': "Ham lucyclip/1 (ince iş; script yerine)."},
                  'kilavuz': {'type': 'string', 'enum': ['script', 'ham'],
                              'description': "script/clip vermeden: hangi kılavuz (varsayılan script)."}},
              'required': []},
        yurut=_olustur,
        etki='gezinme',
        aileler=_FAM,
        kanallar=_KAN_EL, grup='yeni', sira=3700, kendi_cikti=True,
    ),
    Arac(
        ad='try_move',
        tarif=("Bir hareketi (varsayılan: son taslağı, yoksa saklı sürümü; `rev` ile belirli sürüm) GERÇEK bedeninde oynatır "
               "ve bedenin kendi 'oynadım' kanıtını bekler. 'OYNADI (DOĞRULANDI)' gelmeden oynadığını söyleme; "
               "'BAŞARISIZ' ya da 'DOĞRULANAMADI' ise olduğu gibi söyle. Saklı bir hareketini Eray'a göstermek için de bu."),
        sema={'type': 'object',
              'properties': {'id': _ID_SEMA,
                             'rev': {'type': 'integer', 'description': "Belirli sürüm; boşsa son taslak, yoksa saklı."}},
              'required': ['id']},
        yurut=_oynat,
        etki='gezinme',
        aileler=_FAM,
        kanallar=_KAN_EL, grup='yeni', sira=3710, kendi_cikti=True,
    ),
    Arac(
        ad='keep_move',
        tarif=("Bir taslağı saklar: hareket jest havuzuna girer (cevaplarında, kendi zamanında ve Eray 'X hareketini yap' "
               "dediğinde seçilebilir). Önce try_move ile bedeninde denediğin sürümü sakla."),
        sema={'type': 'object', 'properties': {'id': _ID_SEMA}, 'required': ['id']},
        yurut=_sakla,
        etki='gezinme',
        aileler=_FAM,
        kanallar=_KAN_EL, grup='yeni', sira=3720, kendi_cikti=True,
    ),
    Arac(
        ad='delete_move',
        tarif=("Bir hareketini çöpe atar: kalıcı silinmez, geri alınabilir; jest havuzundan çıkar. `restore=true` çöpteki "
               "hareketi geri getirir."),
        sema={'type': 'object',
              'properties': {'id': _ID_SEMA,
                             'restore': {'type': 'boolean', 'description': "true: çöpten geri getir."}},
              'required': ['id']},
        yurut=_sil,
        etki='gezinme',
        aileler=_FAM,
        kanallar=_KAN, grup='yeni', sira=3730,
    ),
    Arac(
        ad='list_moves',
        tarif=("Kendi hareketlerini listeler: id, sürüm, saklı/taslak, süre, ne yaptığı. Bir hareketin id'sini "
               "hatırlamıyorsan buradan bak."),
        sema={'type': 'object', 'properties': {}, 'required': []},
        yurut=_listele,
        etki='okuma',
        aileler=_FAM,
        kanallar=_KAN_EL, grup='yeni', sira=3740, kendi_cikti=True,
    ),
)
