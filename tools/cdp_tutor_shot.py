"""Minimal CDP client (stdlib WebSocket) for the AI tutor screenshot.

Node 20 here has no global WebSocket, so this keeps the browser check
dependency-free while still exercising the real UI and real model.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import struct
import time
import urllib.request
from pathlib import Path

PORT = 9333
TURN = "6ed9fbfb-585b-49fc-b3d1-dfb7415129ef"
BASE = f"http://127.0.0.1:{PORT}"


def read_env_password() -> str:
    for line in Path("deploy/.env").read_text(encoding="utf-8").splitlines():
        if line.startswith("AUTH_SEED_PASSWORD="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit("AUTH_SEED_PASSWORD missing")


class CDP:
    def __init__(self, ws_url: str) -> None:
        rest = ws_url.split("://", 1)[1]
        host_port, path = rest.split("/", 1)
        host, port = host_port.split(":")
        self.sock = socket.create_connection((host, int(port)), timeout=15)
        key = base64.b64encode(os.urandom(16)).decode()
        request = (
            f"GET /{path} HTTP/1.1\r\nHost: {host_port}\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(request.encode())
        header = b""
        while b"\r\n\r\n" not in header:
            header += self.sock.recv(1)
        if b" 101 " not in header.split(b"\r\n", 1)[0]:
            raise RuntimeError(header.decode(errors="replace"))
        self.next_id = 0
        self.buffer = b""

    def _recv_exact(self, n: int) -> bytes:
        while len(self.buffer) < n:
            chunk = self.sock.recv(max(4096, n - len(self.buffer)))
            if not chunk:
                raise ConnectionError("websocket closed")
            self.buffer += chunk
        out, self.buffer = self.buffer[:n], self.buffer[n:]
        return out

    def _send_frame(self, payload: bytes, opcode: int = 1) -> None:
        mask = os.urandom(4)
        header = bytearray([0x80 | opcode])
        length = len(payload)
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header += struct.pack("!H", length)
        else:
            header.append(0x80 | 127)
            header += struct.pack("!Q", length)
        masked = bytes(byte ^ mask[i % 4] for i, byte in enumerate(payload))
        self.sock.sendall(bytes(header) + mask + masked)

    def _recv_message(self) -> str:
        chunks = []
        while True:
            first, second = self._recv_exact(2)
            fin = bool(first & 0x80)
            opcode = first & 0x0F
            masked = bool(second & 0x80)
            length = second & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._recv_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._recv_exact(8))[0]
            mask = self._recv_exact(4) if masked else b""
            payload = self._recv_exact(length)
            if masked:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if opcode == 0x9:  # ping
                self._send_frame(payload, opcode=0xA)
                continue
            if opcode == 0x8:
                raise ConnectionError("websocket closed")
            chunks.append(payload)
            if fin:
                return b"".join(chunks).decode("utf-8")

    def call(self, method: str, params: dict | None = None) -> dict:
        self.next_id += 1
        msg_id = self.next_id
        self._send_frame(
            json.dumps({"id": msg_id, "method": method, "params": params or {}}).encode()
        )
        while True:
            message = json.loads(self._recv_message())
            if message.get("id") == msg_id:
                if "error" in message:
                    raise RuntimeError(message["error"])
                return message.get("result", {})

    def eval(self, expression: str):
        result = self.call(
            "Runtime.evaluate",
            {"expression": expression, "awaitPromise": True, "returnByValue": True},
        )
        if "exceptionDetails" in result:
            raise RuntimeError(result["exceptionDetails"])
        return result.get("result", {}).get("value")


def main() -> None:
    password = read_env_password()
    created = json.loads(
        urllib.request.urlopen(
            urllib.request.Request(f"{BASE}/json/new?url=about:blank", method="PUT")
        ).read()
    )
    cdp = CDP(created["webSocketDebuggerUrl"])
    cdp.call("Page.enable")
    cdp.call("Runtime.enable")
    cdp.call("Network.enable")
    cdp.call(
        "Emulation.setDeviceMetricsOverride",
        {"width": 1440, "height": 900, "deviceScaleFactor": 1, "mobile": False},
    )
    cdp.call("Page.navigate", {"url": "http://127.0.0.1:8080/#/login"})
    time.sleep(2.2)
    login_expr = (
        "fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},"
        "body:JSON.stringify({username:'student1',password:"
        + json.dumps(password)
        + "})}).then(r=>r.status)"
    )
    login = cdp.eval(login_expr)
    print("login", login)
    cdp.call("Page.navigate", {"url": f"http://127.0.0.1:8080/#/stream/{TURN}"})
    time.sleep(3.5)
    tabs = cdp.eval("[...document.querySelectorAll('.stream-tabs .st-tab')].map(e=>e.textContent.trim())")
    tab = cdp.eval(
        "(()=>{const t=[...document.querySelectorAll('.stream-tabs .st-tab')]"
        ".find(e=>e.textContent.includes('AI 助手'));if(!t)return 'no-tab';t.click();return 'clicked'})()"
    )
    time.sleep(0.7)
    chip = cdp.eval(
        "(()=>{const b=[...document.querySelectorAll('.tutor__chip')]"
        ".find(e=>e.textContent.includes('先解释'));if(!b)return 'no-chip';b.click();return b.textContent.trim()})()"
    )
    print("tabs", json.dumps(tabs, ensure_ascii=True))
    print("tab", json.dumps(tab, ensure_ascii=True))
    print("chip", json.dumps(chip, ensure_ascii=True))
    time.sleep(9)
    bubbles = cdp.eval(
        "[...document.querySelectorAll('.tutor__bubble')].map(e=>e.innerText.trim()).slice(-4)"
    )
    error = cdp.eval("document.querySelector('.tutor__error')?.innerText ?? ''")
    shot = cdp.call("Page.captureScreenshot", {"format": "png"})
    Path("qa-frontend-v2/student-tutor-chat.png").write_bytes(base64.b64decode(shot["data"]))
    print("bubbles", json.dumps(bubbles, ensure_ascii=True))
    print("error", json.dumps(error, ensure_ascii=True))
    print("saved qa-frontend-v2/student-tutor-chat.png")


if __name__ == "__main__":
    main()
