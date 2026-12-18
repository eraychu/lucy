"""Shared Deploy-1214-only call guard for paid prelive probes.

Forces the configured Deploy model, refuses any other served model, checks a pre-call cost
estimate (2 chars/token input heuristic + configured output tokens) against a hard USD cap,
and records actual token/USD usage from responses. The estimate can undercount real usage;
the guard stops subsequent calls once spend plus estimate would exceed the cap.
"""
from __future__ import annotations

import threading


class DeployGuard:
    def __init__(self, gateway, max_usd: float, *, output_tokens: int = 1400):
        from tools.replay_bench import DEPLOY_MODEL, DEPLOY_PROVIDER, CostCapReached, usage_cost

        self.G = gateway
        self.model = DEPLOY_MODEL
        self.provider = DEPLOY_PROVIDER
        self.max_usd = max_usd
        self.total = 0.0
        self.tokens = {"input": 0, "cached_input": 0, "output": 0}
        self.calls = []
        self.lock = threading.Lock()
        self.stopped = False
        self._output_tokens = output_tokens
        self._usage_cost = usage_cost
        self._CostCapReached = CostCapReached
        self.original_create = gateway.create
        self._price = self._read_price()
        self._guarded = self._create_guarded

    def _read_price(self):
        from core import model_policy

        price = model_policy.price_for(self.provider, self.model)
        if not price:
            raise RuntimeError(f"no price for {self.provider}/{self.model}: refusing an uncapped run")
        return price

    def _guard(self, messages: list[dict]) -> None:
        chars = sum(len(str(m.get("content", ""))) for m in messages)
        estimate = (chars / 2 * self._price[0] + self._output_tokens * self._price[1]) / 1_000_000
        with self.lock:
            if self.total + estimate > self.max_usd:
                self.stopped = True
                raise self._CostCapReached(
                    f"cost cap: ${self.total:.4f} spent, next call estimated at ${estimate:.4f} "
                    f"(limit ${self.max_usd:.2f}); stopping"
                )

    def _create_guarded(self, purpose="chat", timeout=None, **kw):
        if self.stopped:
            raise self._CostCapReached("cost cap reached earlier; stopping")
        if not self.G.has_keys(self.provider):
            raise RuntimeError("no Deploy key in .env: refusing to use another provider")
        messages = kw.get("messages") or []
        self._guard(messages)
        kw = {**kw, "model": self.model}
        resp = self.original_create(purpose, timeout=timeout, **kw)
        served = str(getattr(resp, "model", "") or "")
        if served != self.model:
            raise RuntimeError(f"served by {served!r}, not Deploy {self.model}: answer refused")
        info = self._usage_cost(getattr(resp, "usage", None) or {}, self.model, self.provider)
        with self.lock:
            self.total += info["usd"]
            for k in self.tokens:
                self.tokens[k] += info[k]
            self.calls.append({"purpose": purpose, "served": served, **info})
            print(f"  {self.provider} +${info['usd']:.5f}  total ${self.total:.4f} / ${self.max_usd:.2f}", flush=True)
            if self.total > self.max_usd:
                self.stopped = True
        return resp
