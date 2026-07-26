#!/usr/bin/env python3
"""Notify when a Codex thread's active context reaches a token threshold."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from typing import Iterator


DEFAULT_THRESHOLD = 140_000
CHAIN_FLAG = "--chain"
THREAD_ID_PATTERN = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


def reversed_lines(path: Path, chunk_size: int = 64 * 1024) -> Iterator[str]:
    """Yield UTF-8 lines from a file in reverse order without loading it all."""
    with path.open("rb") as file:
        file.seek(0, os.SEEK_END)
        position = file.tell()
        pending = b""

        while position:
            read_size = min(chunk_size, position)
            position -= read_size
            file.seek(position)
            pending = file.read(read_size) + pending
            lines = pending.split(b"\n")
            pending = lines[0]
            for line in reversed(lines[1:]):
                if line:
                    yield line.decode("utf-8", errors="replace")

        if pending:
            yield pending.decode("utf-8", errors="replace")


def latest_rollout(sessions_dir: Path, thread_id: str) -> Path | None:
    candidates = [
        path
        for path in sessions_dir.rglob("*.jsonl")
        if thread_id in path.name
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda path: path.stat().st_mtime_ns)


def latest_usage(rollout: Path) -> tuple[int, int | None] | None:
    for line in reversed_lines(rollout):
        try:
            record = json.loads(line)
            payload = record["payload"]
            if payload.get("type") != "token_count":
                continue
            info = payload["info"]
            total_tokens = info["last_token_usage"]["total_tokens"]
            context_window = info.get("model_context_window")
            if not isinstance(total_tokens, int) or isinstance(total_tokens, bool):
                continue
            if context_window is not None and (
                not isinstance(context_window, int)
                or isinstance(context_window, bool)
            ):
                context_window = None
            return total_tokens, context_window
        except (json.JSONDecodeError, AttributeError, KeyError, TypeError):
            continue
    return None


def state_path(thread_id: str) -> Path:
    xdg_cache_home = os.environ.get("XDG_CACHE_HOME")
    if xdg_cache_home:
        cache_home = Path(xdg_cache_home)
    elif sys.platform == "darwin":
        cache_home = Path.home() / "Library" / "Caches"
    else:
        cache_home = Path.home() / ".cache"
    thread_key = hashlib.sha256(thread_id.encode("ascii")).hexdigest()
    return cache_home / "codex-context-token-alert" / thread_key


def mark_crossing(thread_id: str, is_above_threshold: bool) -> bool:
    marker = state_path(thread_id)
    if not is_above_threshold:
        marker.unlink(missing_ok=True)
        return False

    marker.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(
            marker,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
        )
    except FileExistsError:
        return False
    else:
        os.close(descriptor)
        return True


def lookup_thread_title(codex_home: Path, thread_id: str) -> str | None:
    database_paths = [
        codex_home / "state_5.sqlite",
        codex_home / "sqlite" / "state_5.sqlite",
    ]
    for database_path in database_paths:
        if not database_path.is_file():
            continue
        try:
            with sqlite3.connect(
                f"file:{database_path}?mode=ro",
                uri=True,
                timeout=0.1,
            ) as database:
                columns = {
                    row[1]
                    for row in database.execute("PRAGMA table_info(threads)")
                }
                title_expression = (
                    "COALESCE(NULLIF(name, ''), title)"
                    if "name" in columns
                    else "title"
                )
                row = database.execute(
                    f"SELECT {title_expression} FROM threads WHERE id = ?",
                    (thread_id,),
                ).fetchone()
            if row and isinstance(row[0], str):
                title = " ".join(row[0].split())
                if title:
                    return title[:77] + "..." if len(title) > 80 else title
        except (OSError, sqlite3.Error):
            continue
    return None


def send_notification(
    total_tokens: int,
    context_window: int | None,
    thread_title: str | None,
) -> None:
    osascript = os.environ.get(
        "CONTEXT_TOKEN_ALERT_OSASCRIPT",
        "/usr/bin/osascript",
    )
    usage = f"{total_tokens:,}"
    if context_window is not None:
        usage += f" / {context_window:,}"
    title = "Codex 上下文提醒"
    message = f"当前会话上下文已使用 {usage} Token"
    subprocess.run(
        [
            osascript,
            "-e",
            "on run argv",
            "-e",
            "display notification (item 3 of argv) "
            "with title (item 1 of argv) subtitle (item 2 of argv) "
            'sound name "Glass"',
            "-e",
            "delay 1",
            "-e",
            "end run",
            title,
            thread_title or "",
            message,
        ],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=5,
    )


def run_chain(arguments: list[str], event_json: str) -> None:
    if not arguments or arguments[0] != CHAIN_FLAG:
        return
    command = arguments[1:]
    if not command:
        return
    try:
        subprocess.run(
            [*command, event_json],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        pass


def main(argv: list[str]) -> int:
    try:
        if not argv:
            return 0
        event_json = argv[-1]
        run_chain(argv[:-1], event_json)
        event = json.loads(event_json)
        thread_id = event.get("thread-id")
        if not isinstance(thread_id, str) or not THREAD_ID_PATTERN.fullmatch(
            thread_id
        ):
            return 0

        codex_home = Path(
            os.environ.get("CODEX_HOME", Path.home() / ".codex")
        )
        rollout = latest_rollout(codex_home / "sessions", thread_id)
        if rollout is None:
            return 0
        usage = latest_usage(rollout)
        if usage is None:
            return 0
        total_tokens, context_window = usage
        if mark_crossing(thread_id, total_tokens >= DEFAULT_THRESHOLD):
            send_notification(
                total_tokens,
                context_window,
                lookup_thread_title(codex_home, thread_id),
            )
    except Exception:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
