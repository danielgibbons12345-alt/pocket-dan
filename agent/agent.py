#!/usr/bin/env python3
"""
Autonomous Claude agent.

Give it a goal; it plans, runs shell commands, reads and edits files, searches
the web, checks its own work, and keeps going until the job is done - without
asking you anything along the way.

    python agent.py "Build a CSV-to-JSON converter with tests and make them pass"
    python agent.py --workspace ./my_project --max-turns 80 "Fix the failing tests"
    python agent.py --approve "Clean up this folder"   # ask before each shell command

All file and shell work is confined to the workspace folder. Run it inside a
container or VM (see Dockerfile) for real isolation - the shell tool runs real
commands on whatever machine you start it on.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import queue
import re
import subprocess
import sys
import threading
import uuid
from pathlib import Path

import anthropic

MODEL = "claude-opus-5-5"
MAX_TOKENS = 64000          # streaming, so large outputs don't hit HTTP timeouts
OUTPUT_CAP = 30000          # characters of tool output sent back to Claude
COMMAND_TIMEOUT = 300       # seconds per shell command

TOOLS = [
    {"type": "bash_20250124", "name": "bash"},
    {"type": "text_editor_20250728", "name": "str_replace_based_edit_tool"},
    {"type": "web_search_20260318", "name": "web_search", "max_uses": 20},
    {"type": "web_fetch_20260318", "name": "web_fetch", "max_uses": 20},
]

SYSTEM_PROMPT = """You are an autonomous agent working alone. Nobody is watching \
or available to answer questions while you work, so never stop to ask for \
confirmation or clarification: make a sensible, clearly stated assumption and \
carry on.

How to work:
- Start by understanding the goal and the workspace, then make a short plan.
- Do the work with your tools: the bash shell, the file editor, web search and web fetch.
- Verify what you build: run it, run the tests, read the output. If something fails, \
find the cause and fix it rather than declaring success.
- Keep everything inside the workspace directory. Do not touch files outside it, \
do not use sudo, and do not do anything destructive or irreversible that the goal \
does not clearly require.
- If something truly cannot be done (missing credentials, blocked network), \
do every part that can be done and explain exactly what is left.

When the goal is complete, stop calling tools and reply with a final report: \
what you did, where the results are, how you verified them, and any assumptions \
or open issues."""

# Commands that are refused even in fully autonomous mode.
BLOCKED_PATTERNS = [
    r"\brm\s+(-[a-zA-Z]*\s+)*(/|~|\$HOME)(\s|$|/\*)",   # rm -rf / or ~
    r"\bsudo\b",
    r"\bmkfs(\.\w+)?\b",
    r"\bdd\b[^\n]*\bof=/dev/",
    r":\(\)\s*\{\s*:\|:&\s*\};:",                       # fork bomb
    r"\b(shutdown|reboot|halt|poweroff)\b",
    r">\s*/dev/sd[a-z]",
    r"\bchmod\s+(-R\s+)?[0-7]*\s+/(\s|$)",
    r"\bgit\s+push\b[^\n]*--force",
]


# --------------------------------------------------------------------------- #
# Tools
# --------------------------------------------------------------------------- #
class BashSession:
    """A persistent bash shell, so `cd`, variables and venvs survive between calls."""

    def __init__(self, cwd: Path):
        self.cwd = cwd
        self._start()

    def _start(self) -> None:
        self.proc = subprocess.Popen(
            ["bash", "--noprofile", "--norc"],
            cwd=self.cwd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        self.lines: queue.Queue[str] = queue.Queue()
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self) -> None:
        for line in self.proc.stdout:
            self.lines.put(line)

    def restart(self) -> str:
        self.proc.kill()
        self._start()
        return "Shell restarted."

    def run(self, command: str, timeout: int = COMMAND_TIMEOUT) -> tuple[str, int | None]:
        marker = f"__AGENT_DONE_{uuid.uuid4().hex}__"
        # stdin from /dev/null so interactive prompts fail fast instead of hanging
        self.proc.stdin.write(f"{{\n{command}\n}} </dev/null\n__rc=$?; echo; echo {marker}$__rc\n")
        self.proc.stdin.flush()
        out: list[str] = []
        deadline = dt.datetime.now() + dt.timedelta(seconds=timeout)
        while True:
            remaining = (deadline - dt.datetime.now()).total_seconds()
            if remaining <= 0:
                self.restart()
                return "".join(out) + f"\n[timed out after {timeout}s; shell restarted]", None
            try:
                line = self.lines.get(timeout=remaining)
            except queue.Empty:
                continue
            if line.startswith(marker):
                code = int(line[len(marker):].strip() or 0)
                return "".join(out).rstrip("\n"), code
            out.append(line)


class Workspace:
    def __init__(self, root: Path, approve: bool):
        self.root = root.resolve()
        self.approve = approve
        self.shell = BashSession(self.root)

    # -- helpers ----------------------------------------------------------- #
    def resolve(self, raw: str) -> Path:
        """Map a model-supplied path into the workspace; refuse anything outside it."""
        p = Path(raw)
        p = (p if p.is_absolute() else self.root / p).resolve()
        if p != self.root and not p.is_relative_to(self.root):
            raise PermissionError(f"{raw} is outside the workspace ({self.root})")
        return p

    @staticmethod
    def cap(text: str) -> str:
        if len(text) <= OUTPUT_CAP:
            return text
        half = OUTPUT_CAP // 2
        return f"{text[:half]}\n\n[... {len(text) - OUTPUT_CAP} characters cut ...]\n\n{text[-half:]}"

    # -- bash ---------------------------------------------------------------- #
    def bash(self, args: dict) -> str:
        if args.get("restart"):
            return self.shell.restart()
        command = args.get("command", "")
        for pattern in BLOCKED_PATTERNS:
            if re.search(pattern, command):
                raise PermissionError(f"Command refused by safety rule ({pattern}). Find another way.")
        if self.approve:
            answer = input(f"\n  Run this command? [y/N]\n  $ {command}\n  > ").strip().lower()
            if answer not in ("y", "yes"):
                raise PermissionError("The operator declined this command.")
        output, code = self.shell.run(command)
        suffix = "" if code in (0, None) else f"\n[exit code {code}]"
        return self.cap(output + suffix) or "(no output)"

    # -- text editor ----------------------------------------------------------- #
    def edit(self, args: dict) -> str:
        cmd = args["command"]
        path = self.resolve(args["path"])

        if cmd == "view":
            if path.is_dir():
                items = sorted(
                    str(p.relative_to(self.root)) + ("/" if p.is_dir() else "")
                    for p in path.rglob("*")
                    if ".git" not in p.parts and len(p.relative_to(path).parts) <= 2
                )
                return self.cap("\n".join(items) or "(empty directory)")
            lines = path.read_text(errors="replace").splitlines()
            start, end = 1, len(lines)
            if args.get("view_range"):
                start, end = args["view_range"]
                end = len(lines) if end == -1 else end
            return self.cap("\n".join(f"{i}\t{lines[i - 1]}" for i in range(start, min(end, len(lines)) + 1)))

        if cmd == "create":
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists():
                path.with_name(path.name + ".bak").write_text(path.read_text(errors="replace"))
            path.write_text(args["file_text"])
            return f"Wrote {path.relative_to(self.root)}"

        if cmd == "str_replace":
            text = path.read_text()
            count = text.count(args["old_str"])
            if count != 1:
                raise ValueError(f"old_str found {count} times in {args['path']}; it must match exactly once.")
            path.write_text(text.replace(args["old_str"], args.get("new_str", ""), 1))
            return f"Edited {path.relative_to(self.root)}"

        if cmd == "insert":
            lines = path.read_text().splitlines(keepends=True)
            at = int(args["insert_line"])
            if not 0 <= at <= len(lines):
                raise ValueError(f"insert_line {at} is out of range (file has {len(lines)} lines).")
            new = args["insert_text"]
            lines.insert(at, new if new.endswith("\n") else new + "\n")
            path.write_text("".join(lines))
            return f"Inserted text after line {at} of {path.relative_to(self.root)}"

        raise ValueError(f"Unknown editor command: {cmd}")

    def execute(self, name: str, args: dict) -> tuple[str, bool]:
        """Run one client-side tool call. Returns (output, is_error)."""
        try:
            if name == "bash":
                return self.bash(args), False
            if name == "str_replace_based_edit_tool":
                return self.edit(args), False
            return f"Unknown tool: {name}", True
        except Exception as exc:  # report every failure back so Claude can recover
            return f"Error: {exc}", True


# --------------------------------------------------------------------------- #
# Agent loop
# --------------------------------------------------------------------------- #
def short(value, limit: int = 160) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    text = text.replace("\n", " ⏎ ")
    return text if len(text) <= limit else text[:limit] + "…"


def run_agent(goal: str, workspace: Workspace, max_turns: int, effort: str, log_path: Path) -> int:
    client = anthropic.Anthropic()  # ANTHROPIC_API_KEY or an `ant auth login` profile
    messages: list = [{
        "role": "user",
        "content": f"Workspace directory: {workspace.root}\n\nGoal:\n{goal}",
    }]
    container_id = None
    log = log_path.open("a", encoding="utf-8")

    for turn in range(1, max_turns + 1):
        params = dict(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=messages,
            thinking={"type": "adaptive", "display": "summarized"},
            output_config={"effort": effort},
            cache_control={"type": "ephemeral"},             # cache the growing history
            context_management={"edits": [{"type": "compact_20260112"}]},  # summarise when context gets huge
            fallbacks="default",                              # retry on a fallback model if a request is declined
            betas=["compact-2026-01-12", "server-side-fallback-2026-07-01"],
        )
        if container_id:
            params["container"] = container_id

        try:
            with client.beta.messages.stream(**params) as stream:
                response = stream.get_final_message()
        except anthropic.AuthenticationError:
            print("\nNo valid credentials. Run `ant auth login` or set ANTHROPIC_API_KEY.")
            return 2
        except anthropic.RateLimitError:
            print("\nStill rate-limited after retries; try again later.")
            return 3
        except anthropic.APIStatusError as e:
            print(f"\nAPI error {e.status_code}: {e.message}")
            return 3
        except anthropic.APIConnectionError:
            print("\nNetwork error: could not reach the Claude API.")
            return 3

        if getattr(response, "container", None):
            container_id = response.container.id

        # Always append the full content (thinking, compaction, tool calls) unchanged.
        messages.append({"role": "assistant", "content": response.content})
        log.write(json.dumps({"turn": turn, "stop": response.stop_reason,
                              "content": [b.to_dict() for b in response.content]}) + "\n")
        log.flush()

        tool_results = []
        for block in response.content:
            if block.type == "thinking" and block.thinking:
                print(f"\n💭 {short(block.thinking, 300)}")
            elif block.type == "text" and block.text.strip():
                print(f"\n{block.text}")
            elif block.type == "server_tool_use":
                print(f"\n🌐 {block.name}: {short(block.input)}")
            elif block.type == "fallback":
                print(f"\n↪ {block.from_.model} declined; continuing on {block.to.model}")
            elif block.type == "tool_use":
                print(f"\n🔧 {block.name}: {short(block.input)}")
                output, is_error = workspace.execute(block.name, block.input)
                print(("   ❌ " if is_error else "   ✅ ") + short(output, 300))
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": output,
                    "is_error": is_error,
                })

        stop = response.stop_reason
        if stop == "pause_turn":          # server-side tool (web) still running: resume
            continue
        if stop == "tool_use":
            messages.append({"role": "user", "content": tool_results})
            continue
        if stop == "refusal":
            details = response.stop_details
            print(f"\n⛔ The request was declined ({details.category if details else 'no category'}).")
            return 4
        if stop == "max_tokens":
            print("\n⚠ A single response hit the output limit; stopping.")
            return 5

        print(f"\n✔ Finished in {turn} turn(s). Transcript: {log_path}")
        return 0

    print(f"\n⚠ Stopped after {max_turns} turns without finishing. Re-run with a higher --max-turns.")
    return 6


def main() -> int:
    parser = argparse.ArgumentParser(description="A Claude agent that works on its own until the goal is done.")
    parser.add_argument("goal", nargs="*", help="What you want done. If omitted, you will be asked.")
    parser.add_argument("--workspace", default="./workspace", help="Folder the agent may work in (default ./workspace)")
    parser.add_argument("--max-turns", type=int, default=60, help="Safety cap on model turns (default 60)")
    parser.add_argument("--effort", default="high", choices=["low", "medium", "high", "xhigh", "max"],
                        help="How hard Claude thinks (default high)")
    parser.add_argument("--approve", action="store_true", help="Ask before every shell command")
    args = parser.parse_args()

    goal = " ".join(args.goal).strip() or input("What should the agent do?\n> ").strip()
    if not goal:
        print("No goal given.")
        return 1

    root = Path(args.workspace).expanduser()
    root.mkdir(parents=True, exist_ok=True)
    workspace = Workspace(root, approve=args.approve)
    log_dir = workspace.root / ".agent_logs"
    log_dir.mkdir(exist_ok=True)
    log_path = log_dir / f"run-{dt.datetime.now():%Y%m%d-%H%M%S}.jsonl"

    print(f"🤖 Agent starting\n   goal: {goal}\n   workspace: {workspace.root}\n   mode: "
          f"{'approve each command' if args.approve else 'fully autonomous'}")
    try:
        return run_agent(goal, workspace, args.max_turns, args.effort, log_path)
    except KeyboardInterrupt:
        print("\nStopped by you.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
