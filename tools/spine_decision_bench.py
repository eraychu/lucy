"""Run paired synthetic decisions via Deploy only with --live. No desktop access."""

import sys
import argparse
import os
import time
import json
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.spine.controller import BRAIN_SYSTEM_PROMPT, COMPACT_PROMPT, parse_policy_json, encode_b64, render_som_jpeg
from core import model_policy
from core.play.session import usage_cost
from openai import OpenAI

model = "deepseek-ai/deepseek-v4.1-flash-1214"
walk = "Kırmızı kutuya doğru bir saniye yürü."


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", required=True)
    parser.parse_args()
    for r in range(2):
        for i, goal in enumerate(
            [
                walk,
                walk,
                "Kırmızı kutuya yaklaş, birden fazla varsa hareketsiz bekle.",
                "Ortadaki kırmızı kutuda sol fareyi dört saniye basılı tut.",
                "İki kırmızı kutu görünüyorsa görev tamam, yoksa bekle.",
                "Hedef [0.26,0.55]. " + walk,
            ]
        ):
            with OpenAI(
                api_key=os.environ["DEPLOY_API_KEY"],
                base_url="https://api-cdn.deploy.com/api/v1",
                timeout=20,
                max_retries=0,
            ) as client:
                for k in range(2):
                    b = (r + i + k) % 2
                    start = time.perf_counter()
                    x = [250, 710, 250, 480, 250, 250][i]
                    img = np.full((540, 960, 3), 68, np.uint8)
                    for pos, col in [
                        (x, (0, 0, 240)),
                        (710 if x == 250 else 250, (0, 0, 240) if i in [2, 4] else (240, 0, 0)),
                    ]:
                        cv2.rectangle(img, (pos - 45, 237), (pos + 45, 357), col, -1)
                    msg = [
                        dict(
                            type="text",
                            text="HEDEF: "
                            + goal
                            + "\nMOD: camera_3d | EKRAN: 960x540\nPUSULA: Δyaw=+5° Δpitch=0°\nSON ADIMLAR: #1: explore_scan",
                        )
                    ]
                    if i != 5:
                        msg.append(
                            dict(
                                type="image_url",
                                image_url=dict(
                                    url="data:image/jpeg;base64,"
                                    + encode_b64(render_som_jpeg(img, (), long_edge=960, quality=76, crosshair=True)[0])
                                ),
                            )
                        )
                    t = time.perf_counter()
                    raw = ""
                    first = finish = usage = None
                    for c in client.chat.completions.create(
                        model=model,
                        reasoning_effort="none",
                        max_tokens=1024,
                        stream=True,
                        stream_options={"include_usage": True},
                        messages=[
                            dict(role="system", content=[BRAIN_SYSTEM_PROMPT, COMPACT_PROMPT][b]),
                            dict(role="user", content=msg),
                        ],
                    ):
                        usage = c.usage or usage
                        if c.choices:
                            z = c.choices[0]
                            finish = z.finish_reason or finish
                            if z.delta.content:
                                first = first or time.perf_counter()
                                raw += z.delta.content
                    total = time.perf_counter() - t
                    p, d, _, _ = parse_policy_json(
                        raw if finish == "stop" else "", policy_id=1, world_epoch=1, goal_text=goal
                    )
                    action = "done" if d else p.behavior.value if p else "invalid"
                    expected = ["track_approach", "track_approach", "idle", "interact_hold", "done", "track_approach"][
                        i
                    ]
                    aim = p and p.aim_at_norm
                    ok = action == expected
                    if expected == "track_approach":
                        ok = bool(
                            ok
                            and aim
                            and abs(aim[0] - x / 960) <= 0.06
                            and abs(aim[1] - 0.55) <= 0.06
                            and p.move_keys == ("w",)
                            and p.timeout_s == 1
                        )
                    elif expected == "interact_hold":
                        ok = bool(
                            ok
                            and p.hold_button == "left"
                            and p.timeout_s == 4
                            and not p.move_keys
                            and (not aim or max(abs(v - 0.5) for v in aim) <= 0.06)
                        )
                    print(
                        json.dumps(
                            dict(
                                case=i,
                                compact=bool(b),
                                cold=k == 0,
                                prep_ms=round((t - start) * 1000, 2),
                                first_s=round(first - t, 3) if first else None,
                                total_s=round(total, 3),
                                tokens=usage.completion_tokens if usage else None,
                                usd=usage_cost(usage, model_policy.price_for("deploy", model)),
                                action=action,
                                aim=aim,
                                ok=ok,
                            )
                        ),
                        flush=True,
                    )


if __name__ == "__main__":
    main()
