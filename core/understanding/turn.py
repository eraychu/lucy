"""Sözün kararı — Anlama'dan (ADR-043 A3a; plan §6C).

Eskiden sesli söz modele varmadan kelime kapılarından geçiyordu: programı kapatma/uyku alt dizeleri, "dur/sus" kalıbı,
"tamam" yutucu, hitap kalıbı, beden komutu kalıbı, veto, hızlı refleks; görev sürerken PAUSE/RESUME/STOP/is_command.
Burada karar ANLAMDAN verilir (kime söylendi, cevap bekliyor mu, ne istiyor). Saf fonksiyonlar + hızlı işin
uygulanması; ses döngüsü yalnız bu kararı uygular. Anlama yoksa karar "cevap ver"dir: beyin sözü kendisi anlar
(kelime yedeği yok).
"""
from __future__ import annotations

from core.jarvis_log import swallowed as _swallowed
from core.understanding.schema import KAPANMA_MIN_CONF, Anlam

OTHER_MIN_CONF = 0.6   # "başkasına söylendi" kararı için en az güven (emin değilse Lucy cevap verir)
CLARIFY_MAX_CONF = 0.7  # A3c: iş isteyen sözde bunun altında ve sorulacak şey varsa iş yapılmaz, Lucy sorar

_MEDIA = {"medya_sonraki": "next", "medya_onceki": "prev", "medya_oynat_duraklat": "play_pause",
          "ses_ac": "volume_up", "ses_kis": "volume_down"}


def _job_targeted(d, running: str = "") -> bool:
    """v11: a beklet/devam_et/oncele aimed at a listed job other than the running one (or an unverifiable id) is job
    control (soul/self_control → hooks.kontrol), not a pause/resume of Lucy's current speech or turn."""
    if d.tur not in ("beklet", "devam_et", "oncele"):
        return False
    return d.tur == "oncele" or d.is_id_gecersiz or (bool(d.is_id) and d.is_id != running)


def _turs(anlam: Anlam, running: str = "") -> set:
    return {d.tur for d in anlam.changes() if not _job_targeted(d, running)}


def _only_quick(anlam: Anlam) -> bool:
    """Hızlı iş var ve hedefler yalnız onu tekrarlıyor mu (aynı yetenek ailesi)? Model bazen "Spotify'ı aç"ı hem hızlı
    işe hem hedefe yazıyor; başka bir hedef (ör. hava durumu) varsa tam tur gerekir."""
    if not anlam.hizli_eylem:
        return False
    from core.understanding.capabilities import HIZLI_AILE

    fams = {HIZLI_AILE.get(h.ad) for h in anlam.hizli_eylem}
    return all(h.yetenek in fams for h in anlam.hedefler)


def _refusable(anlam: Anlam) -> bool:
    """C3: öfkeli Lucy bu işi reddedebilir mi (`soul/veto_gate.offer`; yapısal, bayrak açık)? Teklif varsa hızlı iş
    beklemez: karar tam beyne gider (yapıp yapmamak Lucy'nin kararı). Duygu okunamazsa teklif yok (hızlı yol aynen)."""
    try:
        from core import claudetest
        from soul import veto_gate

        if claudetest.active():   # Claude test turn: no anger-refusal offer
            return False
        return veto_gate.offer(anlam) is not None
    except (ImportError, OSError, ValueError, TypeError, KeyError):
        _swallowed()
        return False


def _for_someone_else(anlam: Anlam) -> bool:
    return anlam.kime in ("baska", "kendi") and anlam.guven >= OTHER_MIN_CONF


def held_drop(anlam: Anlam, running: str | None = None) -> bool:
    """Hangi işten vazgeçildiği belli değil mi (kimliksiz vazgec + netleştirme; görev defteri kararı)? Sormak için
    güven eşiği aranmaz (hiçbir iş kapanmaz; emin olunamayan vazgeçme de sorulur), söz Lucy'ye olmalı."""
    from core.mind.commitments import vazgec_targets

    if anlam.kime != "lucy":
        return False
    return vazgec_targets(anlam.durum_degisikligi, running=running, clarifying=bool(anlam.netlestir))[1] == "sor"


def decide_turn(anlam: Anlam | None) -> str:
    """Yeni bir söz: "cevap" | "yok_say" | "geri_bildirim" | "uyu" | "kapan" | "devam" | "netlestir" | "hizli".
    "netlestir": iş isteyen ama emin olunamayan söz ya da YALNIZ hangi işten vazgeçildiği belli olmayan söz (Lucy
    sorar). Açık bir hedef/hızlı iş varsa o yapılır; belirsiz vazgec bekler ve beyin sorar (plan ipucu; tur 7 R7-3)."""
    if anlam is None:
        return "cevap"
    if _for_someone_else(anlam):
        return "yok_say"
    turs = _turs(anlam)
    if "programi_kapat" in turs:
        return "kapan" if anlam.guven >= KAPANMA_MIN_CONF else "cevap"
    if "uyu" in turs:
        return "uyu"
    if "devam_et" in turs and not anlam.hedefler and not anlam.hizli_eylem:
        return "devam"   # kesilen cevabı kaldığı yerden sürdür (yoksa döngü tam tura çevirir)
    if anlam.netlestir and (anlam.hedefler or anlam.hizli_eylem) and anlam.guven < CLARIFY_MAX_CONF:
        return "netlestir"   # anlaşılamayan sözde iş yapılmaz; Lucy sorar (A3c; eskiden kelimeyle STT teyidi)
    if not (anlam.hedefler or anlam.hizli_eylem) and held_drop(anlam):
        # Hangi işten vazgeçildiği belli değil — vazgec bekler (core/turn/interruption.apply_changes); soru Eray'a
        # hedefli netleştirmeyle aynı kapıdan gider. Kimlikli vazgec ilgisiz bir netleştirmeyle soruya dönmez.
        return "netlestir"
    if anlam.hizli_eylem:
        return "hizli" if _only_quick(anlam) and not _refusable(anlam) else "cevap"   # C3: ret teklifi → beyin
    if not anlam.cevap_gerekir and not anlam.hedefler:
        return "geri_bildirim"
    return "cevap"


def decide_interruption(anlam: Anlam | None, paused: bool, running: str = "") -> str:
    """Görev/cevap sürerken araya giren söz: "surdur" | "durdur" | "duraklat" | "devam" | "ekle" | "hizli" |
    "yeni_istek" | "durum" | "kapan". `running`: süren işin defterdeki kimliği ("" → yalnız konuşuyordu). "kapan": Eray
    programı kapatıyor (yeni sözdeki eşikle) — döngü işi durdurur, sonra çıkar (tur 8 N5; eskiden durum yanıtıyla
    kayboluyordu). "ekle" (CT1 B5): söz yeni bir iş istiyor ama şu anki işi bırakmıyor — iş sürer, istek ona eklenir;
    yeni hedef eski işi iptal etmez (ADR-049: vazgeç yalnız açık vazgeçtir). "yeni_istek" yalnız "onu bırak, şunu yap"
    (durdur/vazgeç + hedef) ve öfkeli Lucy'nin konuşurken ret teklifi olan hızlı işidir.

    Anlam yoksa (anlama zaman aşımı / geçersiz çıktı) "durum": anlaşılamayan söz süren işi kesmez, yeni tur da
    açmaz; Lucy durumu söyler. Açık bir "dur" ancak anlamadan gelir. Vazgeçme yalnız kimlikle (tur 7): süren işin
    kimliği ya da kimliksiz/doğrulanamayan vazgec (başka iş anılmadı) ya da belirsiz vazgec → süren iş durur; YALNIZ
    başka bir açık işin kimliği → o iş kapanır, süren iş durmaz."""
    if anlam is None:
        return "durum"
    if _for_someone_else(anlam):
        return "surdur"
    turs = _turs(anlam, running)
    if "programi_kapat" in turs and anlam.guven >= KAPANMA_MIN_CONF:
        return "kapan"
    from core.mind.commitments import vazgec_targets

    vz = [d for d in anlam.changes() if d.tur == "vazgec"]
    ids, kip = vazgec_targets(vz, running=running, clarifying=bool(anlam.netlestir))
    drops_current = bool(vz) and (kip == "sor" or not ids or (bool(running) and running in ids))
    if "durdur" in turs or drops_current:
        # "onu bırak, YouTube'u aç": eski iş bırakılır VE yeni istek yapılır (yalnız durdurmak isteği kaybederdi).
        return "yeni_istek" if anlam.hedefler else "durdur"
    if "beklet" in turs:
        return "duraklat"
    if "devam_et" in turs:
        return "devam" if paused else "surdur"
    if _only_quick(anlam):
        # C3: ret teklifi varsa karar beyne gider — yalnız Lucy konuşurken (süren bir iş yoksa); Eray'ın süren işi
        # Lucy'nin öfkesi yüzünden kesilmez, hızlı iş o zaman eskisi gibi yapılır.
        # CT1: ekten ÖNCE — yalnız hızlı iş (hedef onu tekrarlıyor) anında yapılır ve süren iş sürer; beyin turuna
        # eklemek onu gereksiz yere geciktirirdi. Hızlı iş + başka bir hedef → aşağıda "ekle".
        return "yeni_istek" if not running and _refusable(anlam) else "hizli"
    if anlam.hedefler:
        # CT1 B5 (ADR-049): yeni hedef eski işi iptal ETMEZ — ilgili ya da ilgisiz, süren işe/cevaplanan söze eklenir
        # ("not al sonra bunu", "bir de Opera'yı kapat"). İşi bırakmak yalnız açık durdur/vazgeçle (yukarıda).
        return "ekle"
    if not anlam.cevap_gerekir:
        return "surdur"
    return "durum"


# Quick-path app opening (T6): no app list. Opened only when the OS index has ONE clear installed candidate for the
# name (tools/apps.py); paths, URLs, protocol URIs and executables never take the quick path (brain turn + red line).
# `mind/dialog_loop` falls back to a full turn on this phrase (string contract; a structured flag belongs to its owner).
TAM_TUR_NOTU = "hızlı yolun güvenli listesinde değil"


def _quick_app(name: str) -> bool:
    """True when the quick path may open `name` itself: a plain app name with one clear installed candidate."""
    from tools import apps, local

    nesne = " ".join(str(name or "").split())
    if not nesne or local._path_like(nesne) or apps.uri_scheme(nesne) or apps.executable_target(nesne):
        return False
    if local._browser_key(nesne):
        return True
    return apps.clear_choice(apps.resolve(nesne)) is not None


def run_quick(anlam: Anlam) -> list[dict]:
    """Hızlı işleri uygular; her biri doğrulanmış sonuçla döner: {ad, nesne, ok, sonuc}."""
    from core import tool_result

    out: list[dict] = []
    for h in anlam.hizli_eylem:
        if h.ad == "tekrarla":
            continue   # son cevabı ses döngüsü aynen söyler (geçmişe o erişir)
        res, ok = "", False
        try:
            if h.ad in _MEDIA:
                from tools import local

                res = str(local.media_control(_MEDIA[h.ad]))
                ok = tool_result.is_ok(res, "media_control")
            elif h.ad == "uygulama_ac":
                if not _quick_app(h.nesne):
                    res = f"'{h.nesne}' {TAM_TUR_NOTU}: tek açık kurulu uygulama adayı yok (tam tur adayları görür)"
                else:
                    from tools import local

                    res = str(local.open_target(" ".join(str(h.nesne).split())))
                    ok = tool_result.is_ok(res, "open_target")
            elif h.ad == "git":
                # §2.16: doğrudan istek gezinmeyle aynı yoldan yürür; geri çevirme yalnız iç sebeple (initiative).
                from core.mind import initiative

                ok, res = initiative.move_on_request(h.nesne, ciddi=bool(getattr(anlam, "ciddi", False)))
            elif h.ad == "beden":
                import jarvis_bridge

                jarvis_bridge.send_action(h.nesne, {}, source="user")
                from core.mind import gesture

                gesture.note_fast_body(h.nesne)   # C5 G1: the reply's same [anim] does not repeat it
                res, ok = f"beden hareketi gönderildi: {h.nesne}", True
        except Exception as exc:  # noqa: BLE001 — iş yapılamadıysa dürüstçe başarısız sayılır
            _swallowed()
            res, ok = f"{type(exc).__name__}: {exc}", False
        out.append({"ad": h.ad, "nesne": h.nesne, "ok": ok, "sonuc": res[:160]})
    return out
