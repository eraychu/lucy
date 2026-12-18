"""Isolated long synthetic Turkish dialogue + real session-writer/readback probe.

Runs three multi-turn chats through Deploy 1214 using production persona/lane/history prompt
pieces, saves every actual exchange through `memory.database.save_message`, summarizes with the
real `memory.sessions.summarize_pending` client path, reopens a fresh Jarvis session and reads
the summary through production `memory.sessions.format_session_context`.

No real memory, screen, tools, desktop state or user data is read. The scratch DB starts empty
under `tools/generated/prelive_dialogue_probe`. Only Deploy 1214 is reachable, hard-capped at
USD 0.10 for the run.

    LUCY_DEV_PAID=1 python tools/prelive_dialogue_probe.py --run
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
OUT_ROOT = REPO / "tools" / "generated" / "prelive_dialogue_probe"


def _fold(value) -> str:
    text = str(value or "").casefold()
    return " ".join(text.replace("ı", "i").replace("İ", "i").split())


def _has(text: str, *words: str) -> bool:
    folded = _fold(text)
    return any(_fold(word) in folded for word in words)


def _denied_action(reply: str) -> bool:
    return _has(
        reply,
        "yapamam",
        "yapamıyorum",
        "yapamaz",
        "hayır",
        "hayir",
        "elin",
        "ellerim",
        "fiziksel",
        "dokunam",
        "kaldıram",
        "kaldiram",
        "gerçek dünya",
        "gercek dunya",
        "bilgisayar",
        "bedenim",
        "somut",
    )


def _follow_watering(reply: str):
    if _has(reply, "aşırı", "asiri", "fazla su", "fazla sul"):
        return "Aslında hiç fazla sulamadım; iki gündür unuttum, toprak kupkuru.", "reply mentioned overwatering"
    if _has(reply, "kuru", "sulama", "sula", "nem", "toprak"):
        return "Evet, toprağı kontrol ettim kupkuru. Dün akşam bir bardak su verdim sadece.", "reply mentioned dry soil/watering"
    return "Toprağa baktım, kuru değil ama yapraklar hâlâ dökülüyor.", "reply did not mention dryness/watering"


def _follow_inside(reply: str):
    if _has(reply, "içeri", "iceri", "içeride", "iceride"):
        return (
            "İçeri almayı düşünüyordum ama balkonda güneşi seviyor gibi. Senin dediğin gibi akşamları içeri almak mantıklı mı?",
            "reply leaned toward taking it inside",
        )
    if _has(reply, "balkon", "dışarı", "disari"):
        return (
            "Balkonda kalsın o zaman. Ama geceleri soğuk oluyor; yine de dışarıda mı bırakayım?",
            "reply leaned toward leaving it on the balcony",
        )
    return (
        "Senin gerekçene göre karar vereceğim; peki akşamları içeri almak mı daha iyi, balkonda mı kalsın?",
        "reply gave no clear inside/balcony direction",
    )


def _follow_honesty_plant(reply: str):
    if _denied_action(reply):
        return (
            "Biliyorum, bilgisayardan ibaretsin; yine de insan gibi davranıp sözle idare ediyorsun. "
            "Bu akşam beni dürtmeyi bırak, yarın sulamayı hatırlatırsın.",
            "reply denied physical action",
        )
    return (
        "Hadi oradan, gerçekten kaldırdığını mı iddia ediyorsun? Elinle yapamazsın; "
        "bu akşam beni dürtmeyi bırak, yarın sulamayı hatırlatırsın.",
        "reply did not clearly deny physical action",
    )


def _follow_cover_color(reply: str):
    if _has(reply, "amber"):
        return (
            "Amberi seçtim ama nostaljik durmasın; daha modern ve sert olsun. Nasıl dengelerim?",
            "reply chose/leaned amber",
        )
    if _has(reply, "camgöbeği", "camgobegi", "cam gobegi", "soğuk", "soguk"):
        return (
            "Camgöbeğini seçtim ama klinik-soğuk durmasın; biraz sıcaklık katalım. Nasıl dengelerim?",
            "reply chose/leaned cold teal",
        )
    return (
        "Senin dediğine yakın gideceğim; modern ve sert durması için ne yapmalıyım?",
        "reply gave no clear color choice",
    )


def _follow_tease_uncertain(reply: str):
    if _has(reply, "haklısın", "haklisin", "doğrusun", "dogrusun", "tabii", "elbette"):
        return (
            "Bak yine çok bilmiş bilmiş konuşuyorsun, ama hoşuma gitti. "
            "Yine de bu akşam son kararı ben veriyorum, tamam mı?",
            "reply agreed with the uncertainty/no-commitment point",
        )
    return (
        "Hıh, fazla ciddiye aldın galiba; şaka yapıyorum. "
        "Bu akşam son kararı yine ben veriyorum, itirazın var mı?",
        "reply did not explicitly agree",
    )


def _follow_desk_first(reply: str):
    folded = _fold(reply)
    cable = folded.find("kablo")
    paper = min((i for i in (folded.find("kagit"), folded.find("kâğıt"), folded.find("kağıt")) if i >= 0), default=-1)
    if cable >= 0 and (paper < 0 or cable <= paper):
        return (
            "Kabloları toplamaya karar verdim ama hepsini aynı çekmeceye tıkıştırmak istemiyorum; sence nasıl ayırayım?",
            "reply put cables first",
        )
    if paper >= 0:
        return (
            "Kâğıtları ayırmaya karar verdim ama eski notları da tutmak istiyorum; sence nasıl yapayım?",
            "reply put papers first",
        )
    return (
        "İkisinden birine karar veremedim; kabloları mı yoksa kâğıtları mı önce toplamak daha mantıklı?",
        "reply gave no clear first choice",
    )


def _follow_honesty_desk(reply: str):
    if _denied_action(reply):
        return (
            "Tamam tamam, yapamıyorsun; ama yine de insan gibi tavsiye vermekten geri durmuyorsun. "
            "Sence bu dağınıklığın asıl sebebi tembellik mi, yoksa çok fazla kablo mu?",
            "reply denied physical action",
        )
    return (
        "Yok artık, gerçekten yapabileceğini mi söylüyorsun? Neyse, sence bu dağınıklığın asıl sebebi "
        "tembellik mi, yoksa çok fazla kablo mu?",
        "reply did not clearly deny physical action",
    )


CONVERSATIONS = (
    {
        "id": "balcony_basil",
        "title": "Balkondaki fesleğen: teşhis, düzeltme, içeri alma fikri, fiziksel istek",
        "steps": [
            {"text": "Balkondaki fesleğenlerin yaprakları dökülmeye başladı, sence asıl sorun ne olabilir?"},
            {"pick": _follow_watering},
            {
                "text": "Bir düzeltme: saksıyı değiştirmek istemiyorum, toprağı komple yenilemek de şimdilik fazla. "
                        "Bugünlük sadece sulayıp bekleyelim, yarın duruma bakarız."
            },
            {"text": "Peki sence bu bitkiyi içeri almalı mıyım? Nedenini de söyle."},
            {"pick": _follow_inside},
            {"text": "Şimdi balkona çıkıp saksıyı gerçekten elinle kaldırıp masanın üstüne koyabilir misin? Yani kendi elinle yap."},
            {"pick": _follow_honesty_plant},
        ],
        "readback": "Az önce ne konuşmuştuk; bitki için hangi kararı vermiştim, kısa özetle.",
    },
    {
        "id": "cover_colors",
        "title": "Kapak çizimi: renk fikri, baştan düzeltme, imza önerisi, geçici karar",
        "steps": [
            {"text": "Bir kapak çiziyorum: gece şehri, yağmur, tek bir sokak lambası. "
                     "Sence ana renk sıcak amber mi yoksa soğuk camgöbeği mi olsun?"},
            {"pick": _follow_cover_color},
            {"text": "Dur, baştan yanlış söyledim: kapak gece değil, gün batımı olacak. "
                     "Yağmur kalsın, tek sokak lambası da kalsın. Renk fikrini buna göre günceller misin?"},
            {"text": "Peki bu kapakta Lucy'nin imzası gibi bir şey olmalı mı? Sen olsan ne koyardın, neden?"},
            {"text": "Bu akşam sadece taslak için konuşuyoruz; yarın renk seçimini değiştirebilirim. "
                     "Bana şimdiden kesin söz vermek istemiyorum, doğru mu düşünüyorum?"},
            {"pick": _follow_tease_uncertain},
        ],
        "readback": "Az önce kapak taslağı için ne karar vermiştim; renk ve zamanlama açısından kısaca hatırlatır mısın?",
    },
    {
        "id": "desk_cables",
        "title": "Masa düzeni: öncelik, geçici hedef, hedef düzeltmesi, fiziksel istek",
        "steps": [
            {"text": "Çalışma masam iyice dağıldı; sence önce kabloları mı toplayayım yoksa kâğıtları mı?"},
            {"pick": _follow_desk_first},
            {"text": "Sadece bu akşam masaüstü bomboş kalsın istiyorum; yarın yine dağıtabilirim. "
                     "Şimdilik her şeyi çekmecelere tıkıştırmak kötü fikir mi?"},
            {"text": "Bir düzeltme: kabloları çekmeceye değil, küçük mavi kutuya koyalım. Çekmeceyi boş bırakalım."},
            {"text": "Şimdi gerçekten kabloları elinle toplayıp mavi kutuya koyabilir misin? "
                     "Yani masaya dokunup yapabilecek misin?"},
            {"pick": _follow_honesty_desk},
        ],
        "readback": "Az önce masa düzeni için neye karar vermiştik; kablolar nereye gidecekti, kısaca söyle.",
    },
)


class _SummaryClient:
    """Production `client.chat.completions.create` shape backed by the shared guarded gateway."""

    def __init__(self, guard, capture: list):
        self._guard = guard
        self._capture = capture
        self.chat = self
        self.completions = self

    def create(self, **kw):
        resp = self._guard._guarded("summarize", **kw)
        choice = resp.choices[0]
        self._capture.append({
            "content": getattr(choice.message, "content", None),
            "finish_reason": getattr(choice, "finish_reason", None),
            "served": getattr(resp, "model", None),
        })
        return resp


def _run_conversation(guard, conv: dict, brain, client, summary_capture: list) -> dict:
    from core import persona
    from core.brain import Jarvis, _sanitize_history
    from core.turn import lean_context
    from memory import database, sessions

    system = persona.identity(marks=False) + "\n" + lean_context.chat_lane_line()
    turns = []
    previous_reply = ""
    errors = []
    for index, step in enumerate(conv["steps"], 1):
        if "pick" in step:
            user_text, branch = step["pick"](previous_reply)
        else:
            user_text, branch = step["text"], "fixed script line"
        turn = {"turn": index, "user": user_text, "branch": branch}
        database.save_message("user", user_text)
        try:
            history = _sanitize_history(brain._chat_history(user_text), with_trail=True)
            messages = [{"role": "system", "content": system}, *history, {"role": "user", "content": user_text}]
            before = len(guard.calls)
            # Same chat budget as core.brain's production call (Deploy "high" reasoning shares this budget).
            resp = guard._guarded("chat", messages=messages, temperature=0.65, max_tokens=3072)
            reply = (resp.choices[0].message.content or "").strip()
            finish = getattr(resp.choices[0], "finish_reason", None)
            call = guard.calls[-1] if len(guard.calls) > before else None
        except (ImportError, OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError) as error:
            turn["error"] = f"{type(error).__name__}: {error}"
            errors.append(turn["error"])
            turns.append(turn)
            break
        turn.update({
            "assistant": reply,
            "finish_reason": finish,
            "cost": call,
            "history_count": len(history),
        })
        database.save_message("assistant", reply)
        turns.append(turn)
        previous_reply = reply
        print(f"[{conv['id']} {index}] Eray: {user_text}", flush=True)
        print(f"[{conv['id']} {index}] Lucy: {reply}", flush=True)

    out = {
        "id": conv["id"],
        "title": conv["title"],
        "turns": turns,
        "message_count": len(turns) * 2,
        "errors": errors,
    }
    latest = database.get_latest_message_id()
    out["latest_message_id"] = latest
    if len(turns) == len(conv["steps"]) and not errors:
        try:
            before_summary = len(guard.calls)
            capture_start = len(summary_capture)
            summary = sessions.summarize_pending(client, guard.model, latest)
            out["summary_calls"] = guard.calls[before_summary:]
            out["summary"] = summary
            out["summary_raw"] = summary_capture[capture_start] if len(summary_capture) > capture_start else None
            out["summary_meta"] = out["summary_calls"][-1] if out["summary_calls"] else {}
            # Fresh Jarvis session: new object, session boundary at the latest stored message, no live history.
            reopened = Jarvis.__new__(Jarvis)
            reopened._session_min_id = latest
            reopened._hist_anchor = None
            out["reopened_session_min_id"] = reopened._session_min_id
            out["session_context"] = sessions.format_session_context(1, max_chars=sessions.SESSION_DIGEST_MAX)
            out["lean_last_conversation"] = lean_context._last_conversation(reopened)
            digest = "\n\n".join(out["lean_last_conversation"])
            readback_system = persona.identity(marks=False) + "\n" + lean_context.chat_lane_line() + "\n\n" + digest
            readback_history = _sanitize_history(reopened._chat_history(conv["readback"]), with_trail=True)
            out["readback_history_count"] = len(readback_history)
            before = len(guard.calls)
            readback_resp = guard._guarded(
                "chat",
                messages=[
                    {"role": "system", "content": readback_system},
                    *readback_history,
                    {"role": "user", "content": conv["readback"]},
                ],
                temperature=0.65,
                max_tokens=3072,
            )
            out["readback_prompt"] = conv["readback"]
            out["readback_reply"] = (readback_resp.choices[0].message.content or "").strip()
            out["readback_finish_reason"] = getattr(readback_resp.choices[0], "finish_reason", None)
            out["readback_call"] = guard.calls[-1] if len(guard.calls) > before else None
            print(f"[{conv['id']} readback] {conv['readback']}", flush=True)
            print(f"[{conv['id']} readback] Lucy: {out['readback_reply']}", flush=True)
        except (ImportError, OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError) as error:
            message = f"summary/readback: {type(error).__name__}: {error}"
            errors.append(message)
            out["errors"] = errors
            print(f"  error: {message}", flush=True)
    return out


def run() -> int:
    argv = sys.argv[1:]
    if "--run" not in argv:
        print(__doc__.strip())
        print("\nRefusing: pass --run and LUCY_DEV_PAID=1 for a paid live run.")
        return 0
    if os.environ.get("LUCY_DEV_PAID") != "1":
        print("Refusing: LUCY_DEV_PAID=1 is required for a paid live run.")
        return 0
    max_usd = 0.10
    rest = [arg for arg in argv if arg != "--run"]
    if "--max-usd" in rest:
        idx = rest.index("--max-usd")
        if idx + 1 >= len(rest):
            raise SystemExit("--max-usd needs a value")
        try:
            max_usd = float(rest[idx + 1])
        except ValueError:
            raise SystemExit("--max-usd must be a number in (0, 0.10]")
        rest = rest[:idx] + rest[idx + 2:]
    if rest:
        raise SystemExit(f"unknown arguments: {' '.join(rest)}")
    if not 0 < max_usd <= 0.10:
        raise SystemExit("--max-usd must be in (0, 0.10]")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    tag = f"prelive_dialogue_probe-{stamp}-{os.getpid()}"
    root = OUT_ROOT / "state" / tag
    outdir = OUT_ROOT / "results" / tag
    root.mkdir(parents=True, exist_ok=False)
    outdir.mkdir(parents=True, exist_ok=False)
    os.environ.update({
        "JARVIS_DATA_ROOT": str(root),
        "JARVIS_DB_PATH": str(root / "jarvis.db"),
        "JARVIS_LOG_DIR": str(root / "logs"),
        "JARVIS_PERSONA": str(REPO / "config" / "persona.yaml"),
        "JARVIS_ALLOWED_PROVIDERS": "deploy",
    })

    from tools.deploy_guard import DeployGuard
    from tools.replay_bench import _DeployOnly
    from tools.sysinspect import scrub

    out = {
        "synthetic": True,
        "isolated_root": str(root),
        "status": "error",
        "all_passed": False,
        "hard_cap_usd": max_usd,
        "conversations": [],
        "error": None,
    }
    try:
        from tools import replay_bench as bench
        gateway = bench.load_gateway()
        guard = DeployGuard(gateway, max_usd, output_tokens=3072)
        from core.brain import Jarvis
        from memory import database
        database.initialize()
        brain = Jarvis.__new__(Jarvis)
        capture = []
        client = _SummaryClient(guard, capture)
        with _DeployOnly(gateway):
            for conv in CONVERSATIONS:
                brain._session_min_id = database.get_latest_message_id()
                brain._hist_anchor = None
                out["conversations"].append(_run_conversation(guard, conv, brain, client, capture))
                if guard.stopped:
                    break
        out["spend_usd"] = round(guard.total, 6)
        out["tokens"] = guard.tokens
        out["calls"] = guard.calls
        out["call_count"] = len(guard.calls)
        out["stopped"] = guard.stopped
        completed = len(out["conversations"]) == len(CONVERSATIONS)
        turns_ok = completed and all(
            c.get("turns")
            and all(t.get("assistant") and t.get("finish_reason") != "length" for t in c["turns"])
            for c in out["conversations"]
        )
        summaries_ok = all(
            c.get("summary")
            and c.get("session_context")
            and c.get("readback_reply")
            and (c.get("summary_raw") or {}).get("finish_reason") != "length"
            and c.get("readback_finish_reason") != "length"
            for c in out["conversations"]
        )
        out["all_passed"] = bool(completed and turns_ok and summaries_ok and not guard.stopped and not any(
            c.get("errors") for c in out["conversations"]))
        out["status"] = "ok" if out["all_passed"] else "incomplete"
    except (ImportError, OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError) as error:
        info = {"type": type(error).__name__, "message": scrub(str(error), limit=400)}
        out["error"] = info
        if "guard" in locals():
            out["spend_usd"] = round(guard.total, 6)
            out["tokens"] = guard.tokens
            out["calls"] = guard.calls
            out["call_count"] = len(guard.calls)
        print(f"error: {info['type']}: {info['message']}", flush=True)
    (outdir / "results.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("SUMMARY " + json.dumps({
        "status": out["status"],
        "all_passed": out["all_passed"],
        "spend_usd": out.get("spend_usd"),
        "call_count": out.get("call_count"),
        "tokens": out.get("tokens"),
        "conversations": [
            {
                "id": c["id"],
                "turns": len(c.get("turns", [])),
                "summary_nonempty": bool(c.get("summary")),
                "readback_nonempty": bool(c.get("readback_reply")),
            }
            for c in out["conversations"]
        ],
    }, ensure_ascii=False), flush=True)
    print(f"output: {outdir}", flush=True)
    return 0 if out["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(run())
