import json
import os
import queue
import subprocess
import threading
from pathlib import Path


MCP_PROJECT = Path.home() / "open-code-computer-use-win"
MCP_ENTRY = MCP_PROJECT / "opencode" / "mcp.js"


class ComputerMCP:
    def __init__(self):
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
        self.request_id += 1
        request_id = self.request_id

        message = {
            "jsonrpc": "2.0",
            "id": request_id,
            "method": method,
        }

        if params is not None:
            message["params"] = params

        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

        while True:
            try:
                line = self.responses.get(timeout=timeout)
            except queue.Empty:
                raise TimeoutError(f"MCP yanıt vermedi: {method}")

            if line is None:
                raise RuntimeError("MCP sunucusu bağlantıyı kapattı.")

            response = json.loads(line)

            if response.get("id") != request_id:
                continue

            if "error" in response:
                raise RuntimeError(response["error"])

            return response["result"]

    def connect(self):
        if not MCP_ENTRY.is_file():
            raise FileNotFoundError(f"MCP bulunamadı: {MCP_ENTRY}")

        env = dict(os.environ)
        env["OPENCODE_CU_ALLOW_NO_INDICATOR"] = "1"

        self.process = subprocess.Popen(
            ["node", str(MCP_ENTRY)],
            cwd=str(MCP_PROJECT),
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            bufsize=1,
        )

        threading.Thread(
            target=self._read_output,
            daemon=True
        ).start()

        self._request(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {
                    "name": "jarvis",
                    "version": "0.1.0"
                }
            }
        )

        self.process.stdin.write(
            json.dumps({
                "jsonrpc": "2.0",
                "method": "notifications/initialized"
            }) + "\n"
        )
        self.process.stdin.flush()

        tools = self._request("tools/list")["tools"]
        self.tool_names = {t.get("name") for t in tools if t.get("name")}
        from tools import hands

        return hands.schema_with_window(tools)

    def ensure_connected(self):
        if self.process is None or self.process.poll() is not None:
            self.close()
            self.responses = queue.Queue()
            self.request_id = 0
            self.connect()

    def _raw_call(self, name, arguments=None, timeout=60):
        """The plain MCP call (one reconnect retry)."""
        self.ensure_connected()
        try:
            return self._request(
                "tools/call",
                {
                    "name": name,
                    "arguments": arguments or {}
                },
                timeout=timeout
            )
        except Exception:
            self.ensure_connected()
            return self._request(
                "tools/call",
                {
                    "name": name,
                    "arguments": arguments or {}
                },
                timeout=timeout
            )

    def call_tool(self, name, arguments=None, timeout=60):
        """Every GUI call goes through the hands layer (`tools/hands.py`): target window, state report, structured
        failure, second-monitor pointer. Never raises for the tools it covers."""
        from tools import hands

        return hands.run(name, arguments, lambda n, a: self._raw_call(n, a, timeout=timeout),
                         available=getattr(self, "tool_names", ()))

    def close(self):
        if self.process is None:
            return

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

        self.process = None

from tools.ui_tree import inspect_ui_tree, click_ui_element, type_into_ui_element, smooth_drag, get_context_snapshot
