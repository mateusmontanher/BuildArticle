"""Run blinded G6.3 calibration through environment-free Codex turns."""

import json
import shutil
import sqlite3
import subprocess
import tempfile
import tomllib
from pathlib import Path
from typing import Any

from g6_phase2_g63_adjudication import (
    ADJ,
    DB,
    ROOT,
    R,
    _check1,
    _check2,
    _outputs,
    _stage1,
    _stage2,
)
from g6_phase2_protocol_v3_4 import canonical_fp

from buildarticle.data.c064.g6.contract import assert_minimized

MODEL = "gpt-6.2-sol"


class Codex:
    def __init__(self, directory: str) -> None:
        config = Path.home() / ".codex" / "config.toml"
        overrides: list[str] = []
        if config.is_file():
            with config.open("rb") as file:
                settings = tomllib.load(file)
            servers = set(settings.get("mcp_servers", {}))
            builtins = {
                "computer_use",
                "node_repl",
                "openai-api-credit-promo",
                "openai-api-key-local-confirmation",
            }
            for name in sorted(builtins - servers):
                overrides.extend(("-c", f'mcp_servers.{name}.command="codex"'))
            for name in sorted(servers | builtins):
                overrides.extend(("-c", f"mcp_servers.{name}.enabled=false"))
            plugins = ",".join(
                f"{json.dumps(name)}={{enabled=false}}" for name in settings.get("plugins", {})
            )
            overrides.extend(("-c", f"plugins={{{plugins}}}"))
        executable = shutil.which("codex")
        if executable is None:
            raise RuntimeError("Official Codex CLI unavailable")
        self.process = subprocess.Popen(
            [
                executable,
                "app-server",
                "--stdio",
                "-c",
                'web_search="disabled"',
                "-c",
                "features.apps=false",
                *overrides,
            ],
            cwd=directory,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
        )
        assert self.process.stdin is not None and self.process.stdout is not None
        self.stdin, self.stdout = self.process.stdin, self.process.stdout
        self.directory = directory
        self.sequence = 0
        self.request(
            "initialize",
            {
                "clientInfo": {"name": "g6-calibration", "version": "1.0"},
                "capabilities": {"experimentalApi": True},
            },
        )
        self.send({"method": "initialized"})

    def send(self, message: dict[str, Any]) -> None:
        self.stdin.write(json.dumps(message) + "\n")
        self.stdin.flush()

    def receive(self) -> dict[str, Any]:
        line = self.stdout.readline()
        if not line:
            raise RuntimeError("Codex app server closed")
        message: dict[str, Any] = json.loads(line)
        if "id" in message and "method" in message:
            self.send({"id": message["id"], "error": {"code": -32601, "message": "Denied"}})
            raise RuntimeError("Unexpected Codex tool or permission request")
        return message

    def request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self.sequence += 1
        self.send({"id": self.sequence, "method": method, "params": params})
        while True:
            message = self.receive()
            if message.get("id") == self.sequence:
                if "error" in message:
                    raise RuntimeError(f"Codex {method} failed")
                result: dict[str, Any] = message["result"]
                return result

    def quota(self) -> tuple[bool, list[int], list[int]]:
        result = self.request("account/rateLimits/read", {})
        limits = result["rateLimits"]
        used = [limits[key]["usedPercent"] for key in ("primary", "secondary")]
        return (
            result["ordinaryUsageAllowed"],
            used,
            [limits[key]["resetsAt"] for key in ("primary", "secondary")],
        )

    def limits(self) -> list[int]:
        allowed, used, _ = self.quota()
        if not allowed or max(used) >= 75:
            raise RuntimeError(f"Codex quota reserve reached: {used}")
        return used

    def verify_account(self) -> None:
        account = self.request("account/read", {"refreshToken": False})["account"]
        if account is None or (account["type"], account["planType"]) != ("chatgpt", "plus"):
            raise RuntimeError("Expected ChatGPT Plus authentication for adjudication")

    def start(self) -> str:
        result = self.request(
            "thread/start",
            {
                "cwd": self.directory,
                "model": MODEL,
                "ephemeral": True,
                "environments": [],
                "approvalPolicy": "never",
                "dynamicTools": [],
            },
        )
        if (
            result["model"] != MODEL
            or result["instructionSources"]
            or not result["thread"]["ephemeral"]
        ):
            raise RuntimeError("Unexpected Codex model, instruction sources, or persistence")
        thread_id: str = result["thread"]["id"]
        servers = self.request(
            "mcpServerStatus/list",
            {"threadId": thread_id, "limit": 100, "detail": "toolsAndAuthOnly"},
        )
        if any(item["tools"] for item in servers["data"]) or servers.get("nextCursor"):
            raise RuntimeError("MCP servers advertised in adjudication thread")
        return thread_id

    def turn(self, thread_id: str, prompt: str, effort: str = "low") -> tuple[dict[str, Any], Any]:
        self.request(
            "turn/start",
            {
                "threadId": thread_id,
                "effort": effort,
                "environments": [],
                "input": [{"type": "text", "text": prompt}],
            },
        )
        output = None
        usage = None
        while True:
            message = self.receive()
            method = message.get("method")
            if method == "model/rerouted":
                raise RuntimeError("Codex rerouted the configured adjudicator")
            if method == "thread/tokenUsage/updated":
                usage = message["params"]["tokenUsage"]
            if method == "item/started" and message["params"]["item"]["type"] not in {
                "userMessage",
                "agentMessage",
                "reasoning",
            }:
                raise RuntimeError("Unexpected tool activity during blinded turn")
            if method == "item/completed":
                item = message["params"]["item"]
                if item["type"] == "agentMessage":
                    output = item["text"]
            if method == "turn/completed":
                if message["params"]["turn"]["status"] != "completed" or output is None:
                    raise RuntimeError("Codex adjudication turn did not complete")
                return json.loads(
                    output.strip().removeprefix("```json").removesuffix("```").strip()
                ), usage

    def close(self) -> None:
        self.stdin.close()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            self.process.wait(timeout=5)


def main() -> None:
    manifest = ROOT / "data/manifests/c064_g6_phase2_protocol_v3_5_execution.json"
    protocol = json.loads(manifest.read_text(encoding="utf-8"))
    roster = json.loads((ADJ / "v3_5_roster.json").read_text(encoding="utf-8"))
    if canonical_fp(protocol["protocol"]) != protocol["fingerprint"]:
        raise RuntimeError("Protocol fingerprint mismatch")
    if canonical_fp(roster) != protocol["protocol"]["restricted_roster_sha256"]:
        raise RuntimeError("Roster fingerprint mismatch")
    preflight = json.loads(
        (manifest.parent / "c064_g6_phase2_openai_preflight.json").read_text(encoding="utf-8")
    )
    if (
        preflight["estado"] != "APTO_PARA_CALIBRACAO"
        or preflight["protocolo"] != protocol["fingerprint"]
    ):
        raise RuntimeError("Preflight must establish privacy and isolation before processing")
    with sqlite3.connect(DB.resolve().as_uri() + "?mode=ro", uri=True) as historical:
        units = dict(historical.execute("SELECT unit_id, payload_fp FROM units"))
    _, haiku, jev = _outputs()
    db = sqlite3.connect(ADJ / "v3_5_calibration.sqlite3")
    db.execute(
        "CREATE TABLE IF NOT EXISTS stages (protocol TEXT, unit TEXT, stage INTEGER, "
        "model TEXT, answer TEXT, usage TEXT, PRIMARY KEY(protocol, unit, stage))"
    )
    with tempfile.TemporaryDirectory(
        prefix="g6-calibration-", ignore_cleanup_errors=True
    ) as directory:
        client = Codex(directory)
        try:
            client.verify_account()
            print("Quota before calibration:", client.limits(), flush=True)
            for number, row in enumerate(roster["calibration"], start=1):
                uid = row["unit"]
                key = (protocol["fingerprint"], uid)
                stages = {
                    n: json.loads(answer)
                    for n, answer in db.execute(
                        "SELECT stage, answer FROM stages WHERE protocol=? AND unit=?", key
                    )
                }
                if 2 in stages:
                    continue
                fp = units[uid]
                payload = json.loads((R / "payloads" / f"{fp}.json").read_text(encoding="utf-8"))
                assert_minimized(payload)
                subjects = [item["subject_id"] for item in payload["candidate_subjects"]]
                thread_id = client.start()
                if 1 not in stages:
                    first, usage = client.turn(thread_id, _stage1(payload))
                    if _check1(first, subjects):
                        raise RuntimeError(f"Invalid stage 1 in calibration case {number}")
                    positions = {token["i"] for token in payload["reference_tokens"]}
                    if any(
                        type(p) is not int or p not in positions
                        for item in first["subjects"]
                        for p in item["positions"]
                    ):
                        raise RuntimeError(f"Invalid evidence positions in case {number}")
                    db.execute(
                        "INSERT INTO stages VALUES (?,?,?,?,?,?)",
                        (*key, 1, MODEL, json.dumps(first), json.dumps(usage)),
                    )
                    db.commit()
                    prefix = ""
                else:
                    prefix = _stage1(payload) + "\nFrozen independent assessment:\n"
                    prefix += json.dumps(stages[1], ensure_ascii=False) + "\n"
                order = (
                    (haiku, jev)
                    if int(canonical_fp([key[0], uid])[0], 16) % 2 == 0
                    else (jev, haiku)
                )
                second, usage = client.turn(thread_id, prefix + _stage2(order[0][fp], order[1][fp]))
                if _check2(second, subjects):
                    raise RuntimeError(f"Invalid stage 2 in calibration case {number}")
                db.execute(
                    "INSERT INTO stages VALUES (?,?,?,?,?,?)",
                    (*key, 2, MODEL, json.dumps(second), json.dumps(usage)),
                )
                db.commit()
                print(
                    f"Calibration {number}/{len(roster['calibration'])}:",
                    client.limits(),
                    flush=True,
                )
        finally:
            client.close()
            db.close()


if __name__ == "__main__":
    main()
