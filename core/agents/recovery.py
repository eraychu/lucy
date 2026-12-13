"""Recovery — düzeltme stratejisi ve sınırlı yeniden deneme.

Critic reddettiğinde Worker'a verilecek düzeltme istemini üretir. Döngü sınırı
ve süre bütçesi çağıran tarafta (brain.ask) uygulanır: max_attempts, deadline.
"""
from core.jarvis_log import get_logger
from core.model_policy import scope_settings

log = get_logger("recovery")


def should_retry(verdict, attempts_used: int, scope: str = "standard") -> bool:
    """A TOOL round is worth it only when the critic says the WORK is unverified / incomplete / wrong (`kind="work"`,
    the model's own classification, no word lists). A wording objection (length, sentence count, tone) is fixed by
    `rephrase` without tools; an unclassified rejection retries only when it is clearly bad (score < 35)."""
    if verdict is None or getattr(verdict, "accepted", True):
        return False
    if getattr(verdict, "skipped", "") in ("economy_mode",):
        return False
    kind = str(getattr(verdict, "rejection", "") or "")
    score = int(getattr(verdict, "score", 100) or 100)
    hard = kind == "work" or (kind == "" and score < 35)
    if not hard:
        log.info("recovery atlandı: red araç turu gerektirmiyor (kind=%s, puan %s)", kind or "?", score)
        return False
    sc = scope_settings()
    limit = int(sc.get("full_max_attempts" if scope == "full" else "standard_max_attempts") or 1)
    return attempts_used < max(0, limit)


def is_wording(verdict) -> bool:
    """The critic found the work fine and only the answer's form wrong: one cheap rewrite, no tools."""
    return (verdict is not None and not getattr(verdict, "accepted", True)
            and getattr(verdict, "rejection", "") == "wording"
            and getattr(verdict, "skipped", "") not in ("economy_mode",))


_REPHRASE_SYS = ("Sen bir yazı düzelticisin. Verilen cevabı, kullanıcı isteğinin BİÇİM koşullarına (cümle sayısı, "
                 "uzunluk, ton, dil) uyacak şekilde yeniden yaz. Anlamı, doğruluğu ve kanıtı koru; yeni bilgi, "
                 "yeni iddia ya da yapılmamış bir işi ekleme. Yalnızca düzeltilmiş cevabı döndür.")


def rephrase(goal: str, answer: str, verdict) -> str:
    """One cheap model call, no tools: the answer rewritten to the form the request asked for. "" on any failure (the
    caller keeps the original answer)."""
    try:
        from core.llm_gateway import create

        why = "; ".join(getattr(verdict, "reasons", []) or [])[:300]
        resp = create(
            "critic",
            messages=[{"role": "system", "content": _REPHRASE_SYS},
                      {"role": "user", "content": f"[KULLANICI İSTEĞİ]\n{str(goal)[:600]}\n\n[CEVAP]\n{str(answer)[:1600]}\n\n"
                                                  f"[SORUN]\n{why or getattr(verdict, 'fix_hint', '')}"}],
            temperature=0.0, max_tokens=300, timeout=10.0,
        )
        return str(resp.choices[0].message.content or "").strip()
    except Exception as exc:  # noqa: BLE001 — the original answer stands
        log.warning("rephrase başarısız: %s", exc)
        return ""


def build_prompt(goal: str, previous_answer: str, verdict) -> str:
    """The correction task for a "work" rejection: names the missing evidence exactly and forbids redoing finished
    work (a repeated write / type would duplicate it)."""
    reasons = "; ".join(getattr(verdict, "reasons", []) or [])[:400]
    missing = getattr(verdict, "missing", "") or getattr(verdict, "fix_hint", "") or "Eksik kalan kısmı doğrula."
    return (
        f"[DÜZELTME GÖREVİ] Önceki denemende şu sorun bulundu: {reasons or 'cevap isteği karşılamıyor'}.\n"
        f"Asıl kullanıcı isteği: {goal}\n"
        f"Önceki cevabın (kısaca): {str(previous_answer)[:600]}\n"
        f"Eksik kanıt: {missing}\n"
        "Yalnızca bu eksik kanıtı topla (önce okuma/bakma araçları); zaten yapılmış ve doğrulanmış işi (yazma, silme, "
        "tıklama) TEKRARLAMA. İş gerçekten eksikse yalnızca eksik kısmı tamamla. Yapmadığın bir şeyi yapmış gibi "
        "anlatma; cevabı kullanıcının istediği biçimde (örn. tek cümle) ver."
    )
