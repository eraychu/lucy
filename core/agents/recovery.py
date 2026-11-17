"""Recovery — düzeltme stratejisi ve sınırlı yeniden deneme.

Critic reddettiğinde Worker'a verilecek düzeltme istemini üretir. Döngü sınırı
ve süre bütçesi çağıran tarafta (brain.ask) uygulanır: max_attempts, deadline.
"""
from core.jarvis_log import get_logger
from core.model_policy import scope_settings

log = get_logger("recovery")


def should_retry(verdict, attempts_used: int, scope: str = "standard") -> bool:
    """Yeniden deneme kararı: reddedildi + bütçe var + acil/ekonomik değil.

    Ek kapı: yalnız **açık hata** varsa yeniden denenir (düşük puan veya somut
    çelişki/kanıtsızlık). Critic'in "şüpheli" reddi tek başına yeni tam tur
    (router+LLM+araç) açtırmasın; bu, cevabı geciktirip bozuyordu.
    """
    if verdict is None or getattr(verdict, "accepted", True):
        return False
    if getattr(verdict, "skipped", "") in ("economy_mode",):
        return False
    score = int(getattr(verdict, "score", 100) or 100)
    reasons = " ".join(getattr(verdict, "reasons", []) or []).lower()
    # "Sessiz kalma/yorum yok" reddi geçerli bir davranıştır; yeni tam tur açtırmaz.
    soft = any(k in reasons for k in (
        "sessiz", "yorum yok", "susma", "konuşmaya değer",
        # Görme/okuma araçları zorunlu değildir; bu gerekçeler yeni tam tur açtırmasın.
        "çağırmad", "araç çağrılmadı", "see_screen", "watch_context",
        "görmedin", "bakmadın", "araç kullanmad",
    ))
    hard = (score < 35 or any(k in reasons for k in (
        "çelişki", "celiski", "kanıt", "uydur", "hata", "yanlış", "yanlis",
        "alakasız", "alakasiz", "ilgisiz", "konu dışı", "konu disi", "bağlantısız", "baglantisiz",
    ))) and not soft
    if not hard:
        log.info("recovery atlandı: red 'yumuşak' (puan %s, gerekçe yok)", score)
        return False
    sc = scope_settings()
    limit = int(sc.get("full_max_attempts" if scope == "full" else "standard_max_attempts") or 1)
    return attempts_used < max(0, limit)


def build_prompt(goal: str, previous_answer: str, verdict) -> str:
    """Worker'a verilecek düzeltme istemi: hedef + hata gerekçesi + kural."""
    reasons = "; ".join(getattr(verdict, "reasons", []) or [])[:400]
    hint = getattr(verdict, "fix_hint", "") or "Eksik kalan kısmı araçlarla doğrulayarak tamamla."
    return (
        f"[DÜZELTME GÖREVİ] Önceki denemende şu sorun bulundu: {reasons or 'cevap isteği karşılamıyor'}.\n"
        f"Asıl kullanıcı isteği: {goal}\n"
        f"Önceki cevabın (kısaca): {str(previous_answer)[:600]}\n"
        f"Düzeltme yönergesi: {hint}\n"
        "Şimdi isteği yeniden yap: gerçekten araç kullan, sonucu araç çıktısına dayandır, "
        "yapmadığın bir şeyi yapmış gibi anlatma. Cevabı kısa ve net ver."
    )
