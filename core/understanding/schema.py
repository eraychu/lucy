"""`Anlam` şeması (sürüm 11) —Eray'ın bir sözünün bağlamıyla anlaşılmış hali (ADR-043).

Kalıp değil zengin anlam (Eray, 2026-11-19 madde 11): alanların çoğu serbest metindir. Sabit adlı tek yer
`durum_degisikligi.tur`: Lucy'nin bedeninin/otoritelerinin YAPABİLDİĞİ işlerin adları (bir arayüz; anlamı sınırlamaz).
Bir işin yapılması bir etiketle değil KANITLA olur (`consent_for`): Eray'ın sözünden tam o işe izin veren kısmın
alıntısı sözde gerçekten geçmeli; soru ya da istenen değişiklik varsa iş yapılmaz, karar Lucy'nin tam beynine döner.
Geçersiz/eksik model çıktısı uydurulmaz → `parse` None döner (güvenlik tabanı: anlamadan eylem yok).
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field

# v6 (Y2): bekleyen_sorular[].ilgili zorunlu bool; v7 (tur 5): vazgec.is_id; v8 (Adım 3): oneri_cevabi;
# v9 (C3 Duygu): Anlam.ciddi (korunan iş ayrımı) + tutum ilgisizlik; v10 (CT1 B2): tutum baskasini_tercih;
# v11 (step 5 U; already carries family oz_kod from health slice C2): is_id on beklet/devam_et/vazgec + new oncele,
# Hedef.sonra_is_id (chain after an open job) and Hedef.oncelik ("hemen"); ordinals resolve via acik_isler sira_no.
# v12 (Y2 T2): tutum kurcalama (Eray looked into/read/changed Lucy's own space) + optional Tutum.konu.
# v13 (F6, live-2 L2 leak): optional Tutum.kanit — verbatim quote from THIS utterance; Anlam.stance_for drops a stance
# whose quote is not in the utterance (an earlier turn's stance carried over by the model).
# v14 (lean slice 3, live 12-08 guest case): optional Anlam.yaninda (who is with Eray: ad, kanal oda|hat|oyun, alinti) and
# Anlam.yaninda_bitti; the reading of a statement like "Almyra sesli konuşuyor, sana gelmiyor sesi" (core/presence/company).
SCHEMA_VERSION = 14
KANALLAR = ("oda", "hat", "oyun")   # v14: where the other person is: same room / on a line (call, phone) / game voice chat
KIME = ("lucy", "baska", "kendi", "belirsiz")
# Lucy'nin bugün uygulayabildiği durum değişiklikleri (yeni yetenek = buraya ad + `soul/self_control.apply_change`).
DURUM_TURLERI = ("sessizlik", "konusabilirsin", "anlatim_kapat", "yerinde_dur", "gezinebilirsin", "otur", "uzan",
                 "kalk", "kurallari_kaldir",
                 # v2 (A3a): sesli döngünün durumu — eskiden EXIT/SLEEP/BARE_STOP/PAUSE/RESUME kelime kapılarıydı.
                 "uyu", "programi_kapat", "durdur", "beklet", "devam_et",
                 # v4 (A3c): açık/bekleyen bir işten vazgeçmek (eskiden commitments._CANCEL_RE).
                 "vazgec",
                 # v5 (ADR-044 C1): Eray Lucy'nin bir davranışını daha çok/az istiyor ya da eski haline dönmesini
                 # istiyor — Lucy'nin kabul ettiği bir RİCA (huy ayarı değil; core/mind/rapport).
                 "rica",
                 # v11 (step 5 U): Eray wants an open job (acik_isler) done before the others.
                 "oncele")
# v11: change types that may name an open job (`is_id`); the job-control ones run through task_engine.hooks.kontrol
# (contracts.KONTROL_EYLEMLERI). Without is_id, beklet/devam_et keep their meaning for Lucy's current speech/turn.
IS_KIMLIKLI = ("beklet", "devam_et", "vazgec", "oncele")
# v11: Hedef.oncelik — only "hemen" (Eray wants it ahead of the queue); anything else reads as "" (normal order).
HEDEF_ONCELIKLERI = ("hemen",)
# v5 (ADR-044): ricanın etkilediği davranış (arayüz kataloğu; "konusma" şemsiye, "genel" hepsi), yönü ve ne zamana kadar
# geçerli olduğu (anlama modeli sözden çıkarır; core/mind/rapport duruma bakarak bitirir — süre sayısı yok).
# `silme` (judged deletion, 2026-11-24; an added name, no version bump): how much Lucy asks before a PERMANENT delete
# of Eray's things (azalt = ask less / just do it, artir = ask more); the scope goes in `ayrinti`.
# `uslup` (2026-12-08, live review: "uzun uzun anlatma", "bağırma" were filed under `konusma`, the umbrella that also
# restrains her spontaneous speech, and the next speech request ended them): HOW she answers (length, loudness,
# hedging, asking) — not how often she speaks. Independent requests: nothing ends them but their own lift.
DAVRANISLAR = ("genel", "konusma", "yorum", "seslenme", "ic_ses", "anlatim", "hareket", "jest", "kuslik", "saka",
               "silme", "uslup")
YONLER = ("artir", "azalt", "eski_haline")
GECERLILIK = ("bu_etkinlik", "bugun", "kalici", "belirsiz")
# v2 (A3a): Lucy'nin beyin turu olmadan hemen yapabildiği işler (eskiden `fast_reflex` / `lucy_presence` kalıpları).
HIZLI_EYLEMLER = ("medya_sonraki", "medya_onceki", "medya_oynat_duraklat", "ses_ac", "ses_kis", "uygulama_ac", "beden",
                  "tekrarla",   # v4 (A3c): son söyleneni aynen tekrar (eskiden beyindeki _REPEAT_RE)
                  # Y1 follow-up (Eray 2026-11-22, §2.16): Eray Lucy'den şimdi başka bir yere/ekrana geçmesini istiyor;
                  # nesne GIT_HEDEFLERI'nden (sürüm artışı yok: ek ad; C6 v11 toplu artışı taşır).
                  "git")
# kenara_cekil / ortaya_gel / yaklas (2026-12-12, sense of space; `initiative._UZAY_NIYET`): places that depend on his window.
GIT_HEDEFLERI = ("sol_ekran", "sag_ekran", "diger_ekran", "bos_yer", "kenara_cekil", "ortaya_gel", "yaklas")
# Beden hareketleri: frontend behavior.js katalogu (action ids; core/mind/gesture LIGHT/DRAMATIC/BODY).
BEDEN_EYLEMLERI = ("flip_back", "cartwheel", "flip_forward", "jump", "dance", "sit_on_window", "sit", "wave", "bow",
                   "celebrate", "turn_around", "come_back", "run_away", "run", "walk")
# v3 (A3b): Lucy'nin yetenek aileleri — hedefin hangi yetenekle yapılacağı (arayüz; ayrıntısı, araçları ve şeridi
# `core/understanding/capabilities.py` kataloğunda). Eskiden router + fast_lane + tool_policy kelime kurallarıydı.
# oz_kod (health slice C2, no version bump: an added family name): Lucy's own code / version / what changed.
# hareket (2026-12-12, an added name): her own moves (invent / try / keep / delete; core/arac/hareket.py).
# oyun (2026-12-13, an added name): Eray hands her a game to play (`play_session`; QUARANTINE_RC F4).
YETENEKLER = ("video", "sekme", "uygulama", "medya", "ekran", "oyun", "anlatim", "dosya", "silme", "geri_getirme",
              "web", "tarayici", "zamanlama", "is_yonetimi", "arka_plan", "bellek", "unutma", "oz_kod", "hareket", "sistem",
              "diger")
# v4 (A3c): Eray'ın Lucy'ye tutumu — duygu motorunun girdi arayüzü (eskiden soul/mood kelime sözlükleri). Sayısal
# etkiler soul/mood'da; burada yalnız "ne oldu" (özürde siddet = samimiyet).
# v9 (C3): ilgisizlik — Eray Lucy'yi bağlamında geçiştiriyor (eskiden short_streak/_SHORT_OK kelime sayacı).
# v10 (CT1 B2): baskasini_tercih — Eray Lucy'nin yapabileceği bir işi başkasına/başka bir yapay zekâya yaptırıyor
# (kıskançlık ilişkiden doğar, pencere adından değil; tüketici soul tarafında).
# `elestiri` (2026-12-08, added name, no version bump): Eray corrects / complains about HOW Lucy works or behaves or asks
# for a change (even sharply). Feedback, not contempt: it opens no insult reaction (`soul/mood.signals_to_hits` has no
# branch for it); his state still reaches her through `ton`.
TUTUM_TURLERI = ("hakaret", "kucumseme", "sevgi", "ozur", "tesekkur", "saka", "ayrilma", "yorgunluk", "ilgisizlik",
                 "baskasini_tercih", "kurcalama", "elestiri")
# v12: what of Lucy's own things the kurcalama touched (consumer: soul/affect; "diger" = unclear/other).
KURCALAMA_KONULARI = ("gunluk", "eser", "arsiv", "diger")
# v8 (Adım 3, irade): Eray'ın Lucy'nin KENDİ önerisine cevabı (core/mind/will). Kelimeyle değil anlamdan; kanıt
# alıntısıyla doğrulanır (`Anlam.proposal_answer`).
ONERI_TURLERI = ("kabul", "ret", "kosul", "erteleme", "ilgisiz")
# C6 T5a (no version bump: `ton` stays free text, the prompt asks for these labels): Eray's current state, a closed
# set. Consumers: the affect tone ring (soul/affect/appraisal) and the snapshot line (the conversation brain and
# her life loop read them). Value = the Turkish name the prompts show.
ERAY_HALLERI = {"notr": "belirgin bir hâli yok", "neseli": "neşeli", "sakaci": "şakacı", "sevecen": "sevecen",
                "sakin": "sakin", "heyecanli": "heyecanlı", "merakli": "meraklı", "aceleci": "aceleci",
                "odakli": "işine dalmış", "yorgun": "yorgun", "uzgun": "üzgün", "gergin": "gergin",
                "sinirli": "sinirli", "ilgisiz": "ilgisiz"}
# How much thought Lucy's reply/work needs (model judgement; consumer `core/turn/effort.py`): az = small talk or a
# simple, well-specified single action; orta = ordinary question or multi-step work; derin = real reasoning (advice,
# opinion, planning, comparison, a problem to solve), ambiguity, Eray's files/data, anything irreversible.
DERINLIKLER = ("az", "orta", "derin")
TON_MIN_CONF = 0.6  # engineering: below this Understanding confidence the state line says "(emin değilsin)"
KAPANMA_MIN_CONF = 0.85
CONSENT_MIN_CONF = 0.75
CHANGE_MIN_CONF = 0.6
ONERI_MIN_CONF = 0.75   # öneri cevabı (kabul/ret/koşul/erteleme) bunun altında belirsizdir → hiçbir şey değişmez


def _s(v, limit: int = 400) -> str:
    return " ".join(str(v or "").split())[:limit]


def _quote(v, limit: int) -> str:
    """A verbatim quote cut to `limit` at a word boundary (a mid-word cut would fail the word-boundary check)."""
    s = _s(v)
    if len(s) <= limit:
        return s
    cut = s[:limit + 1].rsplit(" ", 1)[0]
    return cut if cut != s[:limit + 1] else s[:limit]


_ASCII = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "â": "a", "î": "i", "û": "u"})


def ton_etiketleri(ton) -> tuple:
    """`Anlam.ton` -> validated `ERAY_HALLERI` labels, in order, deduplicated (format work: split on separators, fold
    case and Turkish letters, keep catalog members; no meaning is read). `notr` only when nothing else is present."""
    out: list[str] = []
    for parca in re.split(r"[,;/|+\n]", str(ton or "")):
        key = _fold(parca).translate(_ASCII).replace(" ", "_")
        if key in ERAY_HALLERI and key not in out:
            out.append(key)
    if len(out) > 1 and "notr" in out:
        out.remove("notr")
    return tuple(out)


def _fold(text: str) -> str:
    """Alıntı doğrulaması için biçim normalleştirme (büyük/küçük harf, noktalama, boşluk) — anlam yorumu DEĞİL."""
    t = str(text or "").replace("İ", "i").replace("I", "ı").casefold()
    return " ".join(re.sub(r"[^\w\s]", " ", t).split())


@dataclass(frozen=True)
class BekleyenCevap:
    soru_id: str
    ilgili: bool = False       # zorunlu: söz bu soruyla ilgili mi (eskiden eray_ne_diyor = "ilgisiz" nöbetçisi)
    eray_ne_diyor: str = ""
    izin_alintisi: str = ""
    istenen_degisiklik: str = ""
    sorusu: str = ""


@dataclass(frozen=True)
class OneriCevabi:
    """v8: Eray'ın Lucy'nin önerisine cevabı. `alinti`: sözden cevabı gösteren kısım (harfiyen); `ciddi`: reddederken
    gerçek bir acil durumdan / ciddi bir sınırdan söz ediyor (müzakere açılmaz)."""
    soru_id: str
    tur: str
    alinti: str = ""
    guven: float = 0.0
    ciddi: bool = False


@dataclass(frozen=True)
class DurumDegisikligi:
    tur: str
    ayrinti: str = ""
    kapsam: str = ""
    siddet: float = 0.0
    davranis: str = ""        # v5: rica için (DAVRANISLAR)
    yon: str = ""             # v5: rica için (YONLER)
    gecerlilik: str = "belirsiz"   # v5: rica ve sessizlik için (GECERLILIK)
    is_id: str | None = None       # v7: vazgec; v11: also beklet/devam_et/oncele — an id listed in acik_isler
    # Tur 6 N2: model bir kimlik yazdı ama doğrulanamadı (biçim, büyük harf, serbest metin, listede yok). "Kimlik yok"
    # (belirsiz vazgec → en son açık iş) ile karıştırılmaz: böyle bir vazgec hiçbir işi kapatmaz.
    is_id_gecersiz: bool = False
    # rica / sessizlik (2026-12-08): `alinti` = the part of HIS words that makes the request (verbatim; she keeps it in
    # his own words); `yerine` = ids of standing requests (context `gecerli_ricalar`) this one replaces or lifts, as
    # the model judged. None = the model did not say (old behaviour: a same-behaviour request replaces the older one).
    alinti: str = ""
    yerine: tuple | None = None


@dataclass(frozen=True)
class Duzeltme:
    """A word of the transcript that does not fit the context, with the reading the model thinks was meant."""
    duyulan: str
    kastedilen: str
    guven: float = 0.5


@dataclass(frozen=True)
class HizliEylem:
    ad: str
    nesne: str = ""


@dataclass(frozen=True)
class Tutum:
    tur: str
    siddet: float = 0.5
    konu: str = ""   # v12: only for tur "kurcalama" (KURCALAMA_KONULARI); "" otherwise
    kanit: str = ""  # v13: verbatim quote from this utterance showing the stance; "" = not given (still applied)


@dataclass(frozen=True)
class Hedef:
    eylem: str
    nesne: str = ""
    kisitlar: tuple = ()
    yetenek: str = "diger"   # v3: YETENEKLER'den
    guncel: bool = False     # v3: Eray en yeni/güncel olanı istiyor
    # v11: start this only after the open job `sonra_is_id` finishes ("bunu bitirince şunu yap"); validated like
    # is_id. Written but unverifiable → None + sonra_is_id_gecersiz (never chains to a guessed job, never starts now).
    sonra_is_id: str | None = None
    sonra_is_id_gecersiz: bool = False
    oncelik: str = ""        # v11: HEDEF_ONCELIKLERI or "" (normal order)


@dataclass(frozen=True)
class Yaninda:
    """v14: someone who is with Eray (or on his line) as HE said it; `alinti` is the verbatim part of his words."""
    ad: str
    kanal: str
    alinti: str


@dataclass(frozen=True)
class Anlam:
    kime: str
    anlam: str
    guven: float
    beklenti: str = ""
    bekleyen_sorular: tuple = ()
    durum_degisikligi: tuple = ()
    hedefler: tuple = ()
    ton: str = ""
    guncel_bilgi_gerekir: str = ""
    netlestir: str = ""
    cevap_gerekir: bool = True
    hizli_eylem: tuple = ()
    tutum: tuple = ()
    oneri_cevabi: OneriCevabi | None = None   # v8: yapısal olarak geçerli ham okuma; doğrulama proposal_answer'da
    # v9 (C3): Eray gerçek bir acil durumdan / ciddi bir ihtiyaçtan söz ediyor (şaka, naz, sabırsızlık değil). Korunan
    # iş ayrımının yapısal girdisi (ret teklifi oluşmaz). `OneriCevabi.ciddi`den ayrı: o yalnız öneriye verilen ret.
    ciddi: bool = False
    # Thinking depth this turn calls for (DERINLIKLER; "" = not given). The model's judgement, read by the chat
    # loop's effort choice (`core/turn/effort.py`); an added optional field, no version bump.
    derinlik: str = ""
    # Misheard words of a voice transcript and the model's best reading (an added optional field, no version bump).
    duzeltmeler: tuple = ()
    # An interjection that asks what the running job is itself producing (its subject / result): the answer is the job's
    # own and is not known yet. The live voice gets this as a fact (`turn_facts.job_question_for`) and only says where the
    # job stands. An added optional field (False = not given / not that), no version bump.
    is_sonucu_sorusu: bool = False
    yonlendirme: bool = False
    # v14: who Eray says is with him / on his line now, and that such a person is gone (optional; empty / False = none said).
    yaninda: tuple = ()
    yaninda_bitti: bool = False
    surum: int = SCHEMA_VERSION
    ham: dict = field(default_factory=dict, compare=False, repr=False)
    duzelt_is_id: str = ""   # only an ID in the open jobs shown to this understanding call

    def answer(self, soru_id: str) -> BekleyenCevap | None:
        return next((b for b in self.bekleyen_sorular if b.soru_id == soru_id), None)

    def consent_for(self, soru_id: str, utterance: str) -> tuple[bool, str]:
        """Bu söz, `soru_id`'deki işi ŞİMDİ yapmaya izin veriyor mu? (izin, neden). Kanıt yoksa izin yok."""
        if self.kime != "lucy":
            return False, f"söz Lucy'ye değil ({self.kime})"
        b = self.answer(soru_id)
        if b is None:
            return False, "bu soruya cevap değil"
        if not b.ilgili:   # tur 3 #5: şemanın kuralı (eksik → ilgisiz) en tehlikeli tüketicide de geçerli
            return False, "söz bu soruyla ilgili değil"
        if b.sorusu:
            return False, f"Eray soru soruyor: {b.sorusu}"
        if b.istenen_degisiklik:
            return False, f"Eray değişiklik/koşul istiyor: {b.istenen_degisiklik}"
        quote = _fold(b.izin_alintisi)
        if not quote:
            return False, "izin veren söz yok"
        if f" {quote} " not in f" {_fold(utterance)} ":   # kelime sınırında ("yap" ≠ "sakın yapma")
            return False, f"izin alıntısı sözde geçmiyor: {b.izin_alintisi!r}"
        if self.guven < CONSENT_MIN_CONF:
            return False, f"güven düşük ({self.guven:.2f})"
        return True, f"kanıt: {b.izin_alintisi!r}"

    def stance_for(self, utterance: str) -> tuple[tuple, tuple]:
        """v13 (F6): (stances grounded in THIS utterance, dropped stances). A stance whose `kanit` is not in the
        utterance at word boundaries was carried over from another turn (live-2: an insult re-applied to the next
        neutral requests) and is dropped. Provenance check like `consent_for`, not a meaning decision (ADR-043); a
        stance without a quote is kept (older/fallback outputs)."""
        said = f" {_fold(utterance)} "
        own: list[Tutum] = []
        dropped: list[Tutum] = []
        for t in self.tutum:
            q = _fold(t.kanit)
            (dropped if q and f" {q} " not in said else own).append(t)
        return tuple(own), tuple(dropped)

    def company_for(self, utterance: str) -> tuple:
        """v14: the `yaninda` items grounded in THIS utterance (their `alinti` is in it at word boundaries): a provenance
        check like `stance_for` (a person the model carried over from an earlier turn is not a statement of this one),
        not a meaning decision (ADR-043)."""
        said = f" {_fold(utterance)} "
        return tuple(y for y in self.yaninda if _fold(y.alinti) and f" {_fold(y.alinti)} " in said)

    def heard_corrections(self, utterance: str) -> tuple:
        """Corrections whose `duyulan` really is in this utterance (word boundary) and that change something: a
        provenance check like `stance_for`, not a meaning decision. Only for words said to Lucy."""
        if self.kime != "lucy":
            return ()
        said = f" {_fold(utterance)} "
        out = []
        for c in self.duzeltmeler:
            heard, meant = _fold(c.duyulan), _fold(c.kastedilen)
            if heard and meant and heard != meant and f" {heard} " in said:
                out.append(c)
        return tuple(out)

    def proposal_answer(self, soru_id: str, utterance: str) -> OneriCevabi | None:
        """v8: Bu söz Lucy'nin `soru_id` önerisine KANITLI bir cevap mı? Söz Lucy'ye olmalı, alıntı sözde kelime
        sınırında geçmeli ("olur" ≠ "olursa"), güven (alanın ve anlamın) eşiğin üstünde olmalı; yoksa None — kanıtsız
        ya da belirsiz söz ret de kabul de sayılmaz. `ilgisiz` kanıt istemez (hiçbir şeyi değiştirmez)."""
        oc = self.oneri_cevabi
        if oc is None or self.kime != "lucy" or not soru_id or oc.soru_id != soru_id:
            return None
        if min(oc.guven, self.guven) < ONERI_MIN_CONF:
            return None
        if oc.tur == "ilgisiz":
            return oc
        quote = _fold(oc.alinti)
        if not quote or f" {quote} " not in f" {_fold(utterance)} ":
            return None
        return oc

    def changes(self) -> tuple:
        """Uygulanabilir durum değişiklikleri (Lucy'ye söylenmiş ve yeterince emin)."""
        if self.kime != "lucy" or self.guven < CHANGE_MIN_CONF:
            return ()
        return self.durum_degisikligi

    def summary(self) -> str:
        parts = [f"{self.kime}", f"güven {self.guven:.2f}", self.anlam[:120]]
        if self.ciddi:
            parts.append("(ciddi)")
        if self.derinlik:
            parts.append(f"derinlik {self.derinlik}")
        if self.is_sonucu_sorusu:
            parts.append("(işin kendi sorusu)")
        if self.durum_degisikligi:
            parts.append("değişiklik: " + ", ".join(d.tur + (f"[{d.is_id}]" if d.is_id else "[geçersiz]"
                                                             if d.is_id_gecersiz else "")
                                                    for d in self.durum_degisikligi))
        if self.hedefler:
            parts.append("hedef: " + ", ".join(
                f"{h.yetenek}:{h.eylem} {h.nesne}".strip()[:60]
                + (f" (sonra {h.sonra_is_id})" if h.sonra_is_id else " (sonra geçersiz)" if h.sonra_is_id_gecersiz
                   else "") + (f" ({h.oncelik})" if h.oncelik else "") for h in self.hedefler))
        if self.hizli_eylem:
            parts.append("hızlı: " + ", ".join(f"{h.ad} {h.nesne}".strip() for h in self.hizli_eylem))
        if self.tutum:
            parts.append("tutum: " + ", ".join(f"{t.tur}{'/' + t.konu if t.konu else ''} {t.siddet:.1f}"
                                                    for t in self.tutum))
        if self.duzeltmeler:
            parts.append("duyma: " + ", ".join(f"«{c.duyulan}»→«{c.kastedilen}» {c.guven:.1f}" for c in self.duzeltmeler))
        if self.oneri_cevabi is not None:
            oc = self.oneri_cevabi
            parts.append(f"öneri {oc.soru_id}: {oc.tur} {oc.guven:.2f}" + (f" «{oc.alinti[:40]}»" if oc.alinti else "")
                         + (" (ciddi)" if oc.ciddi else ""))
        for b in self.bekleyen_sorular:
            parts.append(f"{b.soru_id}: " + (b.eray_ne_diyor[:60] if b.ilgili else "ilgisiz")
                         + (f" | izin «{b.izin_alintisi}»" if b.izin_alintisi else ""))
        return " | ".join(p for p in parts if p)


def _extract_json(text: str) -> dict | None:
    t = str(text or "").strip()
    if not t:
        return None
    m = re.search(r"\{.*\}", t, re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def _conf(v) -> float | None:
    """Güven/şiddet sayısı [0, 1]. Bool, NaN ve sonsuz geçersizdir (NaN her `<` kapısından geçiyordu)."""
    if isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    return 0.0 if f < 0 else 1.0 if f > 1 else f


def _kisitlar(v) -> tuple:
    """Hedefin kısıtları: liste beklenir; tek dize tek kısıttır (harflerine bölünmez), başka tür yok sayılır."""
    if isinstance(v, str):
        v = [v]
    if not isinstance(v, (list, tuple)):
        return ()
    return tuple(_s(k, 120) for k in v if k)


_IS_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,16}")   # format check only (ADR-043)


def _is_id(tur: str, v, is_ids) -> str | None:
    """v7/v11: iş kimliği (`IS_KIMLIKLI` türleri ve Hedef.sonra_is_id için tur "sonra"). Yalnız kısa bir kimlik dizesi;
    `is_ids` verilmişse (bağlamda listelenen açık işler) yalnız onlardan biri. Geçersiz/bilinmeyen kimlik → None
    (uydurma kimlik bir işi kapatmaz, bekletmez, öne almaz)."""
    if tur not in (*IS_KIMLIKLI, "sonra", "duzelt") or not isinstance(v, str):
        return None
    v = v.strip()
    if not _IS_ID_RE.fullmatch(v) or (is_ids is not None and v not in is_ids):
        return None
    return v


def _vazgec_ids(v, is_ids, tur: str = "vazgec") -> list[tuple[str | None, bool]]:
    """Tur 6 N2 (v11: every `IS_KIMLIKLI` type): `is_id` alanı → [(kimlik, geçersiz mi)]. Alan yok / null / boş dize → [(None, False)] (kimlik
    verilmedi). Liste → her öğe ayrı vazgec (model birden çok işi tek alana yazdı). Yazılmış ama doğrulanamayan kimlik
    → (None, True): hiçbir iş kapanmaz (en son işe düşmez)."""
    vals = v if isinstance(v, list) else [v]
    out: list[tuple[str | None, bool]] = []
    for x in vals:
        if x is None or (isinstance(x, str) and not x.strip()):
            continue
        ok = _is_id(tur, x, is_ids)
        out.append((ok, ok is None))
    return out or [(None, False)]


def _oneri(v) -> OneriCevabi | None:
    """v8: `oneri_cevabi` alanı. Yapısal olarak bozuksa (bilinmeyen tür, geçersiz güven, sözlük değil) alan okunmaz
    (None) — anlamın geri kalanı yine geçerli; öneri cevabı uydurulmaz. Kanıt denetimi `proposal_answer`da."""
    if not isinstance(v, dict):
        return None
    tur = str(v.get("tur") or "").strip().lower()
    guven = _conf(v.get("guven"))
    sid = v.get("soru_id")
    if tur not in ONERI_TURLERI or guven is None or not isinstance(sid, str) or not sid.strip():
        return None
    return OneriCevabi(soru_id=_s(sid, 40), tur=tur, alinti=_s(v.get("alinti"), 200), guven=guven,
                       ciddi=v.get("ciddi") is True)


def parse(text: str, is_ids=None, rica_ids=None) -> Anlam | None:
    """Model çıktısını katı biçimde okur. Bilinmeyen değer, eksik zorunlu alan → None. `is_ids`: bağlamda listelenen
    açık işlerin kimlikleri (verilirse `IS_KIMLIKLI` türlerinin `is_id`si ve `Hedef.sonra_is_id` yalnız
    bunlardan biri olabilir; v11). `rica_ids`: bağlamda listelenen geçerli ricaların kimlikleri (verilirse `yerine`
    yalnız bunlardan oluşur; uydurma kimlik atılır)."""
    d = _extract_json(text)
    if d is None:
        return None
    kime = str(d.get("kime") or "").strip().lower()
    anlam = _s(d.get("anlam"), 600)
    guven = _conf(d.get("guven"))
    if kime not in KIME or not anlam or guven is None:
        return None
    try:
        bekleyen = tuple(
            BekleyenCevap(soru_id=_s(b["soru_id"], 40), ilgili=b.get("ilgili") is True,   # yalnız gerçek bool
                          eray_ne_diyor=_s(b.get("eray_ne_diyor")),
                          izin_alintisi=_s(b.get("izin_alintisi"), 200), istenen_degisiklik=_s(b.get("istenen_degisiklik")),
                          sorusu=_s(b.get("sorusu")))
            for b in (d.get("bekleyen_sorular") or []) if isinstance(b, dict))
        degisiklik = []
        for c in d.get("durum_degisikligi") or []:
            tur = str((c or {}).get("tur") or "").strip().lower()
            if tur not in DURUM_TURLERI:
                return None
            davranis = str(c.get("davranis") or "").strip().lower()
            yon = str(c.get("yon") or "").strip().lower()
            gecerlilik = str(c.get("gecerlilik") or "belirsiz").strip().lower()
            if gecerlilik not in GECERLILIK or tur not in ("rica", "sessizlik"):
                gecerlilik = "belirsiz" if tur in ("rica", "sessizlik") else "belirsiz"
            if tur == "rica":
                if davranis not in DAVRANISLAR or yon not in YONLER:
                    return None   # ricanın davranışı/yönü uydurulmaz
            else:
                davranis, yon = "", ""
            ids = _vazgec_ids(c.get("is_id"), is_ids, tur) if tur in IS_KIMLIKLI else [(None, False)]
            alinti, yerine = (_quote(c.get("alinti"), 200), _rica_ids(c, rica_ids)) if tur in ("rica", "sessizlik") \
                else ("", None)
            for is_id, gecersiz in ids:
                degisiklik.append(DurumDegisikligi(tur=tur, ayrinti=_s(c.get("ayrinti")), kapsam=_s(c.get("kapsam"), 60),
                                                   siddet=_conf(c.get("siddet")) or 0.0, davranis=davranis, yon=yon,
                                                   gecerlilik=gecerlilik, is_id=is_id, is_id_gecersiz=gecersiz,
                                                   alinti=alinti, yerine=yerine))
        hizli = []
        for h in d.get("hizli_eylem") or []:
            ad = str((h or {}).get("ad") or "").strip().lower()
            nesne = _s((h or {}).get("nesne"), 80)
            if ad not in HIZLI_EYLEMLER or (ad == "beden" and nesne not in BEDEN_EYLEMLERI)                     or (ad == "git" and nesne not in GIT_HEDEFLERI):
                return None
            hizli.append(HizliEylem(ad=ad, nesne=nesne))
        hedef_list = []
        for h in d.get("hedefler") or []:
            if not isinstance(h, dict) or not h.get("eylem"):
                continue
            yetenek = str(h.get("yetenek") or "diger").strip().lower()
            if yetenek not in YETENEKLER:
                return None
            sonra_ham = h.get("sonra_is_id")
            sonra = _is_id("sonra", sonra_ham, is_ids)
            sonra_yazildi = not (sonra_ham is None or (isinstance(sonra_ham, str) and not sonra_ham.strip()))
            oncelik = str(h.get("oncelik") or "").strip().lower()
            hedef_list.append(Hedef(eylem=_s(h.get("eylem"), 80), nesne=_s(h.get("nesne"), 200),
                                    kisitlar=_kisitlar(h.get("kisitlar")),
                                    yetenek=yetenek, guncel=h.get("guncel") is True, sonra_is_id=sonra,
                                    sonra_is_id_gecersiz=sonra_yazildi and sonra is None,
                                    oncelik=oncelik if oncelik in HEDEF_ONCELIKLERI else ""))
        hedefler = tuple(hedef_list)
        duzeltme = []
        for x in d.get("duzeltmeler") or []:
            if not isinstance(x, dict):
                continue
            duyulan, kastedilen = _s(x.get("duyulan"), 80), _s(x.get("kastedilen"), 120)
            g = _conf(x.get("guven"))
            if duyulan and kastedilen:
                duzeltme.append(Duzeltme(duyulan=duyulan, kastedilen=kastedilen, guven=0.5 if g is None else g))
        tutum = []
        for t in d.get("tutum") or []:
            tur = str((t or {}).get("tur") or "").strip().lower()
            if tur not in TUTUM_TURLERI:
                return None
            sid = _conf((t or {}).get("siddet"))
            konu = ""
            if tur == "kurcalama":
                k = str((t or {}).get("konu") or "").strip().lower()
                konu = k if k in KURCALAMA_KONULARI else "diger"
            tutum.append(Tutum(tur=tur, siddet=0.5 if sid is None else sid, konu=konu,
                               kanit=_quote((t or {}).get("kanit"), 200)))
    except (KeyError, TypeError, AttributeError):
        return None
    yaninda = []
    ylist = d.get("yaninda")
    for y in ylist if isinstance(ylist, (list, tuple)) else []:
        if not isinstance(y, dict):
            continue
        ad, kanal = _s(y.get("ad"), 40), _fold(str(y.get("kanal") or ""))
        if ad and kanal in KANALLAR and _s(y.get("alinti"), 200):   # a person without channel / quote is not kept (not guessed)
            yaninda.append(Yaninda(ad=ad, kanal=kanal, alinti=_quote(y.get("alinti"), 200)))
    cg = d.get("cevap_gerekir")
    cevap_gerekir = cg if isinstance(cg, bool) else True   # yalnız gerçek bool; "false" dizesi vb. → cevap verilir
    return Anlam(kime=kime, anlam=anlam, guven=guven, beklenti=_s(d.get("beklenti")), bekleyen_sorular=bekleyen,
                 durum_degisikligi=tuple(degisiklik), hedefler=hedefler, ton=_s(d.get("ton"), 80),
                 guncel_bilgi_gerekir=_s(d.get("guncel_bilgi_gerekir")), netlestir=_netlestir(d),
                 cevap_gerekir=cevap_gerekir,
                 hizli_eylem=tuple(hizli), tutum=tuple(tutum), oneri_cevabi=_oneri(d.get("oneri_cevabi")),
                 ciddi=d.get("ciddi") is True,   # v9: yalnız gerçek bool; "true" dizesi, 1, eksik → False
                 derinlik=_derinlik(d.get("derinlik")), duzeltmeler=tuple(duzeltme[:3]),
                 yonlendirme=d.get("yonlendirme") is True,
                 duzelt_is_id=_is_id("duzelt", d.get("duzelt_is_id"), is_ids or set()) or "",
                 is_sonucu_sorusu=d.get("is_sonucu_sorusu") is True,   # only a real bool; a string / 1 / missing → False
                 yaninda=tuple(yaninda[:3]), yaninda_bitti=d.get("yaninda_bitti") is True,
                 ham=d)


def _netlestir(d: dict) -> str:
    """The question Lucy must ask. The prompt says "is_id'siz vazgec + netlestir": the model often writes that question
    on the item itself (`durum_degisikligi[].netlestir` / `hedefler[].netlestir`). When it skips the top-level copy
    (measured 12-16 with an "omit empty fields" prompt, 3 of 4 runs) an ambiguous "rapor işini bırak" closed the latest
    job instead of asking: an item's question counts as the meaning's own when the top level has none."""
    top = _s(d.get("netlestir"))
    if top:
        return top
    for key in ("durum_degisikligi", "hedefler"):
        items = d.get(key)
        for x in items if isinstance(items, list) else []:
            q = _s(x.get("netlestir")) if isinstance(x, dict) else ""
            if q:
                return q
    return ""


def _rica_ids(c: dict, rica_ids) -> tuple | None:
    """`yerine` of a rica/sessizlik item: None = field not written (old behaviour); else the ids the model named,
    format-checked and (when the context list is known) only ids that exist there (a made-up id ends nothing)."""
    if "yerine" not in c:
        return None
    v = c.get("yerine")
    vals = v if isinstance(v, (list, tuple)) else [v]
    out = []
    for x in vals:
        x = str(x or "").strip()
        if _IS_ID_RE.fullmatch(x) and (rica_ids is None or x in rica_ids) and x not in out:
            out.append(x)
    return tuple(out)


def _derinlik(v) -> str:
    """Catalog member or "" (an unknown value is not guessed; the effort choice falls back to its default)."""
    s = _fold(v).translate(_ASCII)
    return s if s in DERINLIKLER else ""
