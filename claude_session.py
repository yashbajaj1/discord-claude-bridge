"""Resume an existing ShredUp Claude Code session through the Claude Agent SDK.

A running interactive `claude` process has no API for receiving outside messages,
so the bridge resumes the session by ID: same transcript, same context.
"""
import asyncio
import json
import os
import subprocess
from collections.abc import Awaitable, Callable
from pathlib import Path

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    PermissionResultAllow,
    PermissionResultDeny,
    ResultMessage,
    SDKSessionInfo,
    TextBlock,
    list_sessions,
)

from config import REPO

Notify = Callable[[str], Awaitable[None]]
Ask = Callable[[str], Awaitable[str]]


def _branch(path: Path) -> str:
    out = subprocess.run(["git", "-C", str(path), "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True)
    return out.stdout.strip() or "unknown"


def git_branch() -> str:
    """Branch of REPO, or of each git repo directly inside it (e.g. shred-up and shredup-site)."""
    root = Path(REPO)
    repos = [root] if (root / ".git").exists() else sorted(p for p in root.iterdir() if (p / ".git").exists())
    return ", ".join(f"{p.name}: {_branch(p)}" for p in repos) or "no git repo"


def find_sessions(limit: int = 10) -> list[SDKSessionInfo]:
    # Only sessions whose cwd is the configured repo; worktrees are excluded on purpose.
    return list_sessions(REPO, limit=limit, include_worktrees=False)


def open_in_terminal() -> set[str]:
    """Session IDs held by a live interactive `claude` process; sharing one corrupts both."""
    # ponytail: reads Claude Code's undocumented ~/.claude/sessions/<pid>.json registry; revisit if the format changes
    ids = set()
    for f in Path.home().glob(".claude/sessions/*.json"):
        try:
            d = json.loads(f.read_text())
            os.kill(d["pid"], 0)  # raises if the process is gone
        except (OSError, ValueError, KeyError):
            continue
        if d.get("entrypoint") == "cli":
            ids.add(d.get("sessionId"))
    return ids


class Session:
    def __init__(self, info: SDKSessionInfo, notify: Notify, ask: Ask):
        self.info = info
        self.id = info.session_id
        self.notify = notify
        self.ask = ask
        self.client: ClaudeSDKClient | None = None
        self.reader: asyncio.Task | None = None
        self.busy = False
        self.mention = ""  # who to ping when the current turn ends

    @property
    def status(self) -> str:
        return "working" if self.busy else "connected, idle" if self.client else "not connected"

    async def connect(self) -> None:
        options = ClaudeAgentOptions(
            cwd=REPO,
            resume=self.id,  # continue the existing session; never start a fresh one
            setting_sources=["user", "project", "local"],  # same CLAUDE.md/settings as the terminal
            permission_mode="auto",  # routine actions run; risky ones come to Discord for approval
            disallowed_tools=["Bash(git checkout:*)", "Bash(git switch:*)"],  # no branch switching
            can_use_tool=self._can_use_tool,
            # Default auto-compact waits for ~967K tokens, and every turn re-reads the whole history.
            # A 200K window compacts at ~167K, keeping each turn small.
            env={"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "200000"},
        )
        self.client = ClaudeSDKClient(options)
        await self.client.connect()
        self.reader = asyncio.create_task(self._read())

    async def close(self) -> None:
        if self.reader:
            self.reader.cancel()
        if self.client:
            await self.client.disconnect()
            self.client = None

    async def _can_use_tool(self, name, tool_input, _ctx):
        if name == "AskUserQuestion":
            answers = {}
            for q in tool_input.get("questions", []):
                opts = " / ".join(o.get("label", "") for o in q.get("options", []))
                answers[q["question"]] = await self.ask(f"{q['question']}\nOptions: {opts}")
            return PermissionResultAllow(updated_input={**tool_input, "answers": answers})
        detail = tool_input.get("command") or tool_input.get("file_path") or str(tool_input)[:300]
        reply = await self.ask(f"Claude wants to use **{name}**:\n```\n{detail}\n```\nReply `yes` to allow, anything else to deny.")
        if reply.strip().lower() in ("yes", "y"):
            return PermissionResultAllow()
        return PermissionResultDeny(message=f"User denied via Discord: {reply}")

    async def send(self, text: str, mention: str = "") -> None:
        self.busy, self.mention = True, mention
        await self.notify("Claude started working.")
        try:
            await self.client.query(text)
        except Exception as e:
            self.busy = False
            await self.notify(f"{mention} Error: {e}")

    async def _read(self) -> None:
        # One reader for the whole connection: Claude can also start turns on its own
        # (e.g. a background command finishing), so output is not tied to a single query.
        try:
            async for msg in self.client.receive_messages():
                if isinstance(msg, AssistantMessage):
                    out = "".join(b.text for b in msg.content if isinstance(b, TextBlock)).strip()
                    if out:
                        await self.notify(out)
                elif isinstance(msg, ResultMessage):
                    self.id = msg.session_id
                    mention, self.busy, self.mention = self.mention, False, ""
                    if msg.is_error:
                        await self.notify(f"{mention} Error ({msg.subtype}): {msg.errors or msg.result or 'no details'}")
                    else:
                        await self.notify(f"{mention} Task complete.")
        except asyncio.CancelledError:
            raise
        except Exception as e:  # report anything to Discord instead of dying silently
            self.busy = False
            await self.notify(f"Error: Claude connection lost ({e}). `!select` the session again.")
