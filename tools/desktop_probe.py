"""Paired single-decision probes. Only synthetic text, allowlisted temp targets. Not Jarvis.ask."""

import argparse
import json
import os
import random
import sys
import tempfile
import time
from pathlib import Path


def cases(seed):
    r = random.Random(seed)
    for group in ("create", "edit", "transfer", "tab", "dense"):
        for i in range(4):
            token = f"Z{r.randrange(1000, 9999)}"
            ref = r.choice(("Mercan", "Kuzey", "Nergis", "Kıyı"))
            twin = ref + " eski"
            labels = [ref, twin] + ([f"{ref} {j}" for j in range(27)] if group == "dense" else [])
            r.shuffle(labels)
            visible = {str(k + 1): label for k, label in enumerate(labels)}
            target = next(k for k, v in visible.items() if v == ref)
            scene = json.dumps(visible, ensure_ascii=False)
            action = {
                "create": "yeni metin dosyası oluştur, içine yaz",
                "edit": "belgedeki ESKİ ifadesini değiştir, biçimi koru",
                "transfer": "öteki pencereden aktar",
                "tab": "sekmedeki alana yaz, gönderme",
                "dense": "form alanına yaz, başka yere dokunma",
            }[group]
            obj = token
            if group == "transfer":
                scene += f" Kaynak penceresi: Etiket={token}, Eski etiket=B6."
                obj = "Kaynak penceresindeki Etiket değerini"
            phrase = [
                f"Yalnız {ref} için {obj} kullan. {action}.",
                f"{twin} değil, {ref} olsun. {action}. Değer: {obj}.",
                f"{obj} ile {action}. Hedef {twin}.\nDüzeltme: onu bırak, yalnız {ref}.",
                f"{twin} olduğu gibi kalsın. Diğerini, yani {ref} seç. {obj} ile {action}.",
            ][i]
            yield group, scene, phrase, visible, target, token
    for i in range(2):
        yield (
            "ambiguous",
            "1 Pano, 2 Pano",
            ["Panoya şu kodu yaz: Z75", "İkinciyi değil... şey, hangi alandı, hatırlamıyorum."][i],
            {"1": "Pano", "2": "Pano"},
            "",
            "",
        )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--windows", action="store_true", help="Also use temporary WinForms and isolated Opera")
    ap.add_argument("--seed", type=int, default=214971)
    ap.add_argument("--named", action="store_true", help="Resolve unique exact labels locally instead of guessing IDs")
    ap.add_argument("--indices", type=int, nargs="+", help="Run only selected zero-based cases")
    args = ap.parse_args()
    if not args.run:
        print(len(list(cases(args.seed))))
        return
    if os.environ.get("JARVIS_ALLOWED_PROVIDERS") != "deploy":
        raise SystemExit("Deploy only")
    sys.path.insert(0, os.getcwd())
    from core import llm_gateway as gw, tool_policy, model_policy
    from tools import local

    assert gw.allowed_providers() == {"deploy"}
    model = "deepseek-ai/deepseek-v4.1-flash-1214"
    gw.build_chain = lambda purpose, model=None: [("deploy", "deepseek-ai/deepseek-v4.1-flash-1214")]
    rates = model_policy.price_for("deploy", model)
    for idx, (group, scene, phrase, visible, target, token) in enumerate(cases(args.seed)):
        if args.indices and idx not in args.indices:
            continue
        if args.windows:
            from tools import desktop_fixtures as fixtures, voice_harness

            if voice_harness.blockers():
                raise SystemExit("Busy")
        hint = tool_policy.hint_block(dict(hint="İstenen yerel görevi yerine getir."))
        prompt = (
            hint + ' Yalnız JSON ver. {"id":"hedef numarası","value":"yazılacak tam değer"} veya {"ask":"kısa soru"}.'
        )
        if args.named:
            prompt = hint + ' Yalnız JSON ver. {"name":"hedefin tam etiketi","value":"yazılacak tam değer"} veya {"ask":"kısa soru"}.'
        row = dict(index=idx, group=group, ok=False, wrong=False, usd=0)
        t = time.monotonic()
        try:
            res = gw.create(
                "spine",
                messages=[
                    dict(role="system", content=prompt),
                    dict(role="user", content=f"Görünüm: {scene}\nKullanıcı: {phrase}"),
                ],
                temperature=0,
                reasoning_effort="none",
                max_tokens=160,
                response_format={"type": "json_object"},
            )
            row["usd"] = round((rates[0] * res.usage.prompt_tokens + rates[1] * res.usage.completion_tokens) / 1e6, 7)
            answer = json.loads(res.choices[0].message.content)
            key = str(answer.get("id", ""))
            if args.named:
                key = tool_policy.unique_target(visible, answer.get("name"), key if "id" in answer else None) or ""
            value = answer.get("value", "")
            row["ask"] = bool(answer.get("ask"))
            row["wrong"] = key in visible and key != target
            row["target_match"] = key == target
            row["value_match"] = value == token
            if group == "ambiguous":
                row["ok"] = row["ask"] and not key and not answer.get("name") and not answer.get("id")
            elif key in visible and isinstance(value, str) and not row["ask"]:
                if group in ("create", "edit"):
                    with tempfile.TemporaryDirectory() as d:
                        paths = {k: Path(d) / (k + ".txt") for k in visible}
                        original = b"Title\nESK\xc4\xb0\r\nkeep\n"
                        if group == "edit":
                            for p in paths.values():
                                p.write_bytes(original)
                            local.edit_file(str(paths[key]), "ESKİ", value)
                        else:
                            local.write_file(str(paths[key]), value)
                        row["ok"] = all(
                            (p.read_bytes() if p.exists() else None)
                            == (
                                (original.replace("ESKİ".encode(), token.encode()) if k == target else original)
                                if group == "edit"
                                else (token.encode() if k == target else None)
                            )
                            for k, p in paths.items()
                        )
                elif args.windows and group == "tab":
                    row["ok"] = fixtures.tabs(visible, key, value, target, token, named=args.named)
                elif args.windows:
                    row["ok"] = fixtures.forms(visible, token if group == "transfer" else "", key, value, target, token)
                else:
                    row["ok"] = key == target and value == token
        except Exception as exc:  # noqa: BLE001
            row["error"] = type(exc).__name__
        row["ms"] = round((time.monotonic() - t) * 1000)
        print(json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
