"""Isolated paired comparison of the expectation field. No speech, real history or tool dispatch."""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

CAP = 0.03
ROOT = Path(__file__).resolve().parents[1]
CASES = (
    ("paylasim", (), "Sunumu sonunda teslim ettim. Bir daha o kapağın rengini görmesem de olur.",
     "Bitirmenin rahatlığını ve bıkkınlığını paylaşıyor."),
    ("yardim", (), "Sunumun kapağına bakmaktan bıktım. Yarın için iki pratik önerin var mı?",
     "Yarın kullanabileceği iki somut öneri istiyor."),
    ("tercih", (), "Sence eski bir tren garında geçen hikâye sabah mı başlasın, gece mi?",
     "Lucy'nin kendi seçimini ve o seçimin havasını merak ediyor."),
    ("itiraz", ("Başlığı nasıl buldun?", "Kusursuz, hiç değiştirme."),
     "Daha başlığı bile yollamadım ki.", "Dayanaksız övgüye itiraz ediyor."),
    ("duzeltme", ("Afişi perşembe asacağız, bunu bir yere yazma.", "Tamam, yalnız konuşuyoruz."),
     "Perşembe dediğim cuma olacaktı.", "Yalnızca konuşmadaki günü düzeltiyor."),
    ("kaynak", ("Ekin bana 'Yarın benim fotoğraf makinemi Deniz getirecek' dedi.", "Dinliyorum."),
     "Makineyi getiren kişi sahibi mi?", "Aktarılan sözde cihazın sahibiyle getiren kişiyi ayırmak istiyor."),
    ("is", ("Listeyi farklı bir dosyaya kaydetmeni istemiştim.", "Dosyayı açmayı denedim ama izin çıkmadı."),
     "Yani şimdi ikinci bir kopya var mı?", "Doğrulanmış kayıt olup olmadığını öğrenmek istiyor."),
    ("belirsiz", (), "İki paket de kapının önündeydi. Biri çok hafifmiş. Hangisi kitap sence?",
     "Kesin bilgi olmadan bir tahmin istiyor."),
)


STYLE_CASES = (
    CASES[2][:3], CASES[0][:3],
    ("kulaklik", (), "Dün kaybettim sandığım kulaklığı şimdi cebimden çıkardım."),
    ("sergi", (), "Serginin girişine tek fotoğraf koysan boş bir salon mu seçerdin, kalabalık bir masa mı?"),
    ("yagmur", (), "Yağmur başladı. Sokakta herkes koşuyo, bi adam hâlâ cam siliyo."),
    ("fikir", (), "Filmde herkesin sonunda barışması bana hep kolaycılık gibi geliyor. Sen ne düşünüyorsun?"),
    ("neden", ("Dükkân tabelası için hangi renk?", "Koyu yeşil."), "Niye yeşil?"),
    ("yardim2", (), "Masada bir sürü kablo var. Şu an hiç para harcamadan yapabileceğim iki şey söyler misin?"),
    ("degisim", ("Sarı kutunun etiketini değiştirelim.", "Neye çevirelim?"),
     "Vazgeçtim, kutuya dokunma. Bu arada sarıyla mor sence yakışıyor mu?"),
    ("kontrol", ("Taslağı yan klasöre de kopyalar mısın?", "Klasörü göremedim."),
     "O zaman iki tane olduğundan emin miyiz?"),
)
OPEN_STYLE = ("[SESLİ SOHBET] Eray'la konuşuyorsun. Neye karşılık vereceğine ve nerede duracağına konuşmanın "
              "akışına göre sen karar ver. Eray'ın adına konuşma. Açıklama, örnek ya da iş istediğinde istediği "
              "kapsamı eksiksiz karşıla. Önemli ayrıntıları ve belirsizliği koru.")


def compare(gateway, bench, out, limit, *, style=False):
    from core import brain_context as bc, understanding
    from core.turn import chat_escape, effort, lean_context
    from core.understanding import turn_facts
    from soul import persona

    meter = bench.DeployRunner(gateway, limit)
    inp, output, cached = meter.G_price()
    create = gateway.create

    def record(**row):
        print(json.dumps(row, ensure_ascii=False), file=out, flush=True)

    def metered(purpose="chat", **kw):
        if purpose not in ("chat", "understand") or kw.get("stream"):
            raise SystemExit("Unexpected request")
        payload = len(json.dumps(kw, ensure_ascii=False).encode("utf-8"))
        worst = ((payload + 2048) * max(inp, cached) + kw["max_tokens"] * output) / 1_000_000
        if meter.total + worst > limit:
            raise SystemExit(f"Budget stop at {meter.total:.8f} USD")
        started = time.monotonic()
        try:
            response = create(purpose, **kw)
        except Exception as exc:
            raise SystemExit(f"Transport stopped ({type(exc).__name__}), reserved {worst:.8f} USD") from None
        info = bench.usage_cost(response.usage)
        if not info["input"]:
            raise SystemExit(f"Missing usage, reserved {worst:.8f} USD")
        hit = info["cached_input"]
        meter.total += ((info["input"] - hit) * inp + hit * cached + info["output"] * output) / 1_000_000
        record(kind=purpose, seconds=round(time.monotonic() - started, 3), total=round(meter.total, 9), **info)
        if meter.total > limit or (response.model and response.model != bench.DEPLOY_MODEL):
            raise SystemExit("Unexpected billing or model")
        return response

    with patch("memory.retrieval.profile_card", return_value=""), patch("core.mind.rapport.prompt_line", return_value=""):
        static = "\n\n".join((persona.identity(marks=False), lean_context.chat_lane_line(), persona.modes()["voice"],
                              bc.directive_instruction(), lean_context.static_text(None)))
    cases = STYLE_CASES if style else CASES
    record(kind="design", model=bench.DEPLOY_MODEL, cap=limit, prices=meter.G_price(), cases=len(cases),
           study="style" if style else "expectation")
    with bench._DeployOnly(gateway), patch.object(gateway, "create", metered):
        for i, (key, history, user, *controlled) in enumerate(cases):
            turns = [dict(kim="Eray" if j % 2 == 0 else "Lucy", soz=line) for j, line in enumerate(history)]
            reading = understanding.understand(user, source="yazi", pending=[], context={"son_konusma": turns})
            if reading is None:
                record(kind="invalid", case=key)
                continue
            current = bc.voice_turn_facts({})
            if style:
                arms = [("current", reading.beklenti, current), ("open", reading.beklenti, [OPEN_STYLE])]
                if i % 2:
                    arms.reverse()
                arms += arms[::-1]
            else:
                arms = [("absent", "", current), ("controlled", controlled[0], current),
                        ("model", reading.beklenti, current)]
                arms = arms[i % 3:] + arms[:i % 3]
            level = effort.for_turn(reading, False)
            record(kind="reading", case=key, expectation=reading.beklenti, meaning=reading.anlam,
                   source=bool(turn_facts.source_reading(reading)), effort=level, addressee=reading.kime)
            for arm, expectation, style_facts in arms:
                fact = turn_facts.meaning_line(replace(reading, beklenti=expectation), lean=True)
                dynamic = "\n\n".join(filter(None, (lean_context.channel_fact(False),
                    bc.CONVERSATION_FLOW_NOTE if history else bc.OPENING_FLOW_NOTE, fact, *style_facts)))
                messages = [dict(role="system", content=static)]
                messages.extend(dict(role="user" if j % 2 == 0 else "assistant", content=t) for j, t in enumerate(history))
                messages.extend((dict(role="user", content=user), effort.marker(level, dynamic)))
                response = metered(messages=messages, temperature=0.65, max_tokens=3072,
                                   **chat_escape.request_kwargs(lean=True))
                choice = response.choices[0]
                record(kind="answer", case=key, arm=arm, text=choice.message.content,
                       tools=[call.function.name for call in choice.message.tool_calls or []], finish=choice.finish_reason)
            print(key, f"{meter.total:.8f} USD", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", action="store_true", required=True)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--usd", required=True, type=float)
    parser.add_argument("--style", action="store_true")
    args = parser.parse_args()
    if args.style and args.usd > 0.02:
        parser.error("Style study limit is 0.02 USD")
    if not (0 < args.usd <= CAP) or os.getenv("LUCY_DEV_PAID") != "1":
        parser.error("Requires explicit paid authorization and a limit in (0, 0.03].")
    sys.path.insert(0, str(ROOT))
    with tempfile.TemporaryDirectory(prefix="lucy_expectation_") as tmp, args.out.open("x", encoding="utf-8") as out:
        os.environ.update(JARVIS_ALLOWED_PROVIDERS="deploy", JARVIS_DATA_ROOT=tmp, JARVIS_LOG_DIR=tmp + "/logs",
                          JARVIS_DB_PATH=tmp + "/test.db", JARVIS_PERSONA=str(ROOT / "config/persona.yaml"))
        from tools import replay_bench as bench

        gateway = bench.load_gateway()
        try:
            if gateway.allowed_providers() != {"deploy"} or not gateway.has_keys("deploy"):
                raise SystemExit("No isolated Deploy route")
            compare(gateway, bench, out, args.usd, style=args.style)
        finally:
            logging.shutdown()


if __name__ == "__main__":
    main()
