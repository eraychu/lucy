"""Çoklu MCP (Model Context Protocol) istemci yöneticisi.

Bu modül, aynı stdio JSON-RPC 2.0 protokolüyle çalışan birden çok MCP
sunucusunu (ör. bilgisayar kontrolü) tek bir yönetici altında toplar;
araçları birleştirir ve çağrıları doğru sunucuya yönlendirir.

Tasarım notları:
- ``StdioMCPClient`` jenerik istemcidir (mevcut ``tools/computer.py`` içindeki
  ``ComputerMCP`` ile aynı protokolü kullanır ama ondan bağımsızdır).
- ``ComputerMCP`` hiç değiştirilmez; ``MultiMCPManager`` onu da bir istemci
  olarak kabul eder (duck-typing: connect / call_tool / close).
- Bir sunucu bağlanamazsa diğerleri çalışmaya devam eder (graceful degradation).
"""

from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import json
import os
import queue
import subprocess
import threading
from pathlib import Path


class StdioMCPClient:
    """Tek bir MCP sunucusunu stdio (JSON-RPC 2.0, satır bazlı) üzerinden yönetir."""

    def __init__(self, command, args=None, cwd=None, env=None, name="mcp"):
        self.command = command
        self.args = list(args or [])
        self.cwd = str(cwd) if cwd else None
        self.env_overrides = dict(env or {})
        self.name = name
        self.process = None
        self.responses = queue.Queue()
        self.request_id = 0

    def _read_output(self):
        try:
            for line in self.process.stdout:
                self.responses.put(line)
        finally:
            self.responses.put(None)

    def _request(self, method, params=None, timeout=15):
        if self.process is None or self.process.poll() is not None:
            raise RuntimeError(f"[{self.name}] MCP süreci çalışmıyor.")

        self.request_id += 1
        request_id = self.request_id

        message = {"jsonrpc": "2.0", "id": request_id, "method": method}
        if params is not None:
            message["params"] = params

        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

        while True:
            try:
                line = self.responses.get(timeout=timeout)
            except queue.Empty:
                raise TimeoutError(f"[{self.name}] MCP yanıt vermedi: {method}")

            if line is None:
                raise RuntimeError(f"[{self.name}] MCP sunucusu bağlantıyı kapattı.")

            try:
                response = json.loads(line)
            except (json.JSONDecodeError, TypeError):
                continue

            if response.get("id") != request_id:
                continue

            if "error" in response:
                raise RuntimeError(f"[{self.name}] {response['error']}")

            return response.get("result")

    def connect(self):
        """Süreci başlatır, el sıkışmayı yapar ve araç listesini döndürür."""
        env = dict(os.environ)
        env.update(self.env_overrides)

        self.process = subprocess.Popen(
            [self.command, *self.args],
            cwd=self.cwd,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            bufsize=1,
        )

        threading.Thread(target=self._read_output, daemon=True).start()

        self._request(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "jarvis", "version": "0.1.0"},
            },
            timeout=30,
        )

        self.process.stdin.write(
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n"
        )
        self.process.stdin.flush()

        result = self._request("tools/list", timeout=30) or {}
        return result.get("tools", [])

    def ensure_connected(self):
        if self.process is None or self.process.poll() is not None:
            self.close()
            self.responses = queue.Queue()
            self.request_id = 0
            self.connect()

    def call_tool(self, name, arguments=None, timeout=60):
        self.ensure_connected()
        try:
            return self._request(
                "tools/call",
                {"name": name, "arguments": arguments or {}},
                timeout=timeout,
            )
        except Exception:
            # Süreç ölmüş olabilir: bir kez yeniden bağlanıp tekrar dene.
            self.ensure_connected()
            return self._request(
                "tools/call",
                {"name": name, "arguments": arguments or {}},
                timeout=timeout,
            )

    def close(self):
        if self.process is None:
            return
        try:
            if self.process.poll() is None:
                self.process.stdin.close()
                try:
                    self.process.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    self.process.terminate()
                    try:
                        self.process.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        self.process.kill()
        except Exception:
            _swallowed()
        finally:
            self.process = None


class MultiMCPManager:
    """Birden çok MCP istemcisini yönetir; araçları birleştirir ve yönlendirir.

    ``connect()`` çağrısı tüm istemcileri dener, başarılı olanların araçlarını
    tek listede birleştirir ve her aracın hangi istemciye ait olduğunu kaydeder.
    ``call_tool`` bu kaydı kullanarak çağrıyı doğru istemciye iletir.
    """

    def __init__(self, clients=None):
        # clients: list[tuple[str, object]] -> (etiket, istemci)
        self.clients = list(clients or [])
        self.tool_owner = {}   # araç adı -> istemci
        self.tool_labels = {}  # araç adı -> etiket
        self.available_tools = []

    def add(self, label, client):
        self.clients.append((label, client))

    def connect(self):
        merged = []
        self.tool_owner = {}
        self.tool_labels = {}

        for label, client in self.clients:
            try:
                tools = client.connect() or []
            except Exception as error:
                print(f"[MCP] '{label}' bağlantısı kurulamadı: {error}")
                continue

            for tool in tools:
                name = tool.get("name")
                if not name:
                    continue
                if name in self.tool_owner:
                    # İsim çakışması: ilk bağlanan sahibi korunur.
                    continue
                self.tool_owner[name] = client
                self.tool_labels[name] = label
                merged.append(tool)

            print(f"[MCP] '{label}' hazır: {len(tools)} araç.")

        self.available_tools = merged
        return merged

    def call_tool(self, name, arguments=None, timeout=60):
        client = self.tool_owner.get(name)
        if client is None:
            raise RuntimeError(f"Araç kayıtlı değil: {name}")
        return client.call_tool(name, arguments, timeout=timeout)

    def ensure_connected(self):
        for label, client in self.clients:
            try:
                client.ensure_connected()
            except Exception as error:
                print(f"[MCP] '{label}' yeniden bağlanamadı: {error}")

    def close(self):
        for label, client in self.clients:
            try:
                client.close()
            except Exception:
                _swallowed()




