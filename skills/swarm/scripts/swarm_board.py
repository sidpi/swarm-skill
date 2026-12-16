#!/usr/bin/env python3
"""Portable shared message board, roster, channel, and git-worktree manager for the Swarm skill.

Pure Python 3 standard library implementation (Windows, macOS, Linux).
Provides the exact coordination primitives of Antigravity's native /swarm runtime
(`swarm`, `post_message`, `read_board`, `swarm_wait`, channels, worktree isolation,
and Overview plan.json) so any AI coding agent or LLM can coordinate swarms identically.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,23}$")
CHANNEL_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
MENTION_RE = re.compile(r"@(#?[a-z0-9][a-z0-9_-]*)")

RESERVED_NAMES = {"all", "coordinator"}
PRIVILEGED_MONITORS = ("narrator", "monitor")


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def short_time(iso_ts: str) -> str:
    if not iso_ts:
        return "—"
    if "T" in iso_ts and len(iso_ts) >= 16:
        return iso_ts[11:16]
    return iso_ts


def run_git(args: List[str], cwd: Path) -> Tuple[int, str, str]:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def resolve_repo_root(explicit_root: Optional[str]) -> Path:
    if explicit_root:
        return Path(explicit_root).expanduser().resolve()
    env_dir = os.environ.get("SWARM_ROOT")
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    cwd = Path.cwd().resolve()
    # If inside a git repo or worktree, resolve to the main repository root
    # (parent of git common dir) so all worktrees share one .swarm/ directory.
    code, common_dir, _ = run_git(["rev-parse", "--git-common-dir"], cwd)
    if code == 0 and common_dir:
        common_path = Path(common_dir)
        if not common_path.is_absolute():
            common_path = (cwd / common_path).resolve()
        else:
            common_path = common_path.resolve()
        if common_path.name == ".git":
            return common_path.parent
    # Fallback: walk up looking for an existing .swarm directory
    for parent in [cwd, *cwd.parents]:
        if (parent / ".swarm").is_dir():
            return parent
    return cwd


def get_swarm_dir(root: Path, explicit_swarm_dir: Optional[str] = None) -> Path:
    if explicit_swarm_dir:
        return Path(explicit_swarm_dir).expanduser().resolve()
    env_swarm = os.environ.get("SWARM_DIR")
    if env_swarm:
        return Path(env_swarm).expanduser().resolve()
    return root / ".swarm"


class SwarmError(Exception):
    pass


class SwarmStore:
    def __init__(self, root: Path, swarm_dir: Path) -> None:
        self.root = root
        self.swarm_dir = swarm_dir
        self.board_path = swarm_dir / "board.jsonl"
        self.roster_path = swarm_dir / "roster.json"
        self.channels_path = swarm_dir / "channels.json"
        self.meta_path = swarm_dir / "meta.json"
        self.plan_path = swarm_dir / "plan.json"
        self.worktrees_dir = swarm_dir / "worktrees"
        self.lock_path = swarm_dir / ".lock"

    def ensure_init(self) -> None:
        self.swarm_dir.mkdir(parents=True, exist_ok=True)
        if not self.meta_path.exists():
            self._write_json(
                self.meta_path,
                {"title": "", "created_at": utc_now(), "next_seq": 1},
            )
        if not self.roster_path.exists():
            self._write_json(
                self.roster_path,
                {
                    "members": {
                        "coordinator": {
                            "name": "coordinator",
                            "state": "working",
                            "model": "default",
                            "workspace": "inherit",
                            "workspace_path": str(self.root),
                            "branch": None,
                            "channels": ["main"],
                            "read_seq": 0,
                            "last_post_seq": 0,
                            "last_post_ts": None,
                            "parked_on": None,
                            "parked_since": None,
                            "added_by": None,
                            "agent_id": None,
                            "created_at": utc_now(),
                        }
                    }
                },
            )
        if not self.channels_path.exists():
            self._write_json(
                self.channels_path,
                {
                    "channels": {
                        "main": {
                            "name": "main",
                            "topic": "Shared swarm coordination channel",
                            "creator": "coordinator",
                            "archived": False,
                            "created_at": utc_now(),
                        }
                    }
                },
            )
        if not self.board_path.exists():
            self.board_path.write_text("", encoding="utf-8")

    @contextmanager
    def locked(self, timeout: float = 15.0) -> Iterable[None]:
        self.swarm_dir.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + timeout
        acquired = False
        while True:
            try:
                fd = os.open(
                    str(self.lock_path),
                    os.O_CREAT | os.O_EXCL | os.O_RDWR,
                )
                try:
                    os.write(fd, f"{os.getpid()} {time.time()}\n".encode("utf-8"))
                finally:
                    os.close(fd)
                acquired = True
                break
            except FileExistsError:
                # Reclaim stale lock older than 30 seconds
                try:
                    stat = self.lock_path.stat()
                    if time.time() - stat.st_mtime > 30.0:
                        self.lock_path.unlink(missing_ok=True)
                        continue
                except FileNotFoundError:
                    continue
                if time.monotonic() >= deadline:
                    raise SwarmError("Timed out waiting for .swarm/.lock")
                time.sleep(0.05)
        try:
            yield
        finally:
            if acquired:
                try:
                    self.lock_path.unlink(missing_ok=True)
                except OSError:
                    pass

    @staticmethod
    def _read_json(path: Path) -> Dict[str, Any]:
        return json.loads(path.read_text(encoding="utf-8"))

    @staticmethod
    def _write_json(path: Path, data: Dict[str, Any]) -> None:
        tmp = path.with_suffix(path.suffix + f".tmp.{os.getpid()}")
        tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)

    def read_board_raw(self) -> List[Dict[str, Any]]:
        if not self.board_path.exists():
            return []
        entries: List[Dict[str, Any]] = []
        with self.board_path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                entries.append(json.loads(line))
        return entries

    def append_post(
        self,
        sender: str,
        text: str,
        channel: Optional[str] = None,
    ) -> Dict[str, Any]:
        meta = self._read_json(self.meta_path)
        roster = self._read_json(self.roster_path)
        channels = self._read_json(self.channels_path)

        member = roster["members"].get(sender)
        if member is None:
            raise SwarmError(f"Unknown sender '{sender}'.")
        if member.get("state") == "killed":
            raise SwarmError(f"Killed member '{sender}' cannot post.")

        if channel is None:
            member_channels = member.get("channels") or ["main"]
            # Default to first non-main channel if subscribed to one, else main
            non_main = [c for c in member_channels if c != "main"]
            channel = non_main[0] if non_main else "main"

        ch_obj = channels["channels"].get(channel)
        if ch_obj is None:
            raise SwarmError(f"Unknown channel '{channel}'.")
        if ch_obj.get("archived"):
            raise SwarmError(f"Channel '#{channel}' is archived; cannot post.")

        mentions = parse_mentions(text)
        if "#main" in mentions:
            raise SwarmError("@#main is refused; use @all to address everyone.")

        seq = int(meta.get("next_seq", 1))
        meta["next_seq"] = seq + 1
        ts = utc_now()

        stripped = text.lstrip()
        is_done = stripped.startswith("[done]") or bool(
            re.match(r"^@[a-z0-9_-]+\s+\[done\]", stripped)
        )
        is_stall = "[stall]" in stripped

        entry: Dict[str, Any] = {
            "seq": seq,
            "ts": ts,
            "sender": sender,
            "channel": channel,
            "text": text,
            "mentions": mentions,
            "is_done": is_done,
            "is_stall": is_stall,
        }

        with self.board_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")

        member["last_post_seq"] = seq
        member["last_post_ts"] = ts
        if member.get("read_seq", 0) < seq:
            member["read_seq"] = seq

        self._write_json(self.meta_path, meta)
        self._write_json(self.roster_path, roster)
        return entry


def parse_mentions(text: str) -> List[str]:
    seen: List[str] = []
    for m in MENTION_RE.findall(text):
        if m not in seen:
            seen.append(m)
    return seen


def validate_worker_name(name: str) -> None:
    if name in RESERVED_NAMES or name.startswith("coordinator-"):
        raise SwarmError(f"Name '{name}' is reserved.")
    if not NAME_RE.match(name):
        raise SwarmError(
            f"Invalid worker name '{name}': use 1-24 chars of a-z, 0-9, -, _, starting with a-z or 0-9."
        )


def is_privileged_reader(name: str) -> bool:
    if name == "coordinator":
        return True
    for prefix in PRIVILEGED_MONITORS:
        if name == prefix or name.startswith(prefix + "-"):
            return True
    return False


def visible_to_member(
    entry: Dict[str, Any],
    member_name: str,
    member_channels: List[str],
    channels_meta: Dict[str, Any],
) -> bool:
    if is_privileged_reader(member_name):
        return True
    ch = entry.get("channel") or "main"
    if ch == "main" or ch in member_channels:
        return True
    mentions = entry.get("mentions") or []
    if "all" in mentions:
        return True
    if member_name in mentions:
        return True
    # Group prefix match (e.g. @parser wakes parser-1)
    for m in mentions:
        if member_name.startswith(m + "-"):
            return True
        if m.startswith("#"):
            target_ch = m[1:]
            ch_obj = channels_meta.get(target_ch)
            if (
                target_ch in member_channels
                and ch_obj is not None
                and not ch_obj.get("archived")
            ):
                return True
    return False


def matches_mention(
    entry: Dict[str, Any],
    member_name: str,
    member_channels: List[str],
    channels_meta: Dict[str, Any],
) -> bool:
    mentions = entry.get("mentions") or []
    if "all" in mentions:
        return True
    if member_name in mentions:
        return True
    for m in mentions:
        if member_name.startswith(m + "-"):
            return True
        if m.startswith("#"):
            target_ch = m[1:]
            ch_obj = channels_meta.get(target_ch)
            if (
                target_ch in member_channels
                and ch_obj is not None
                and not ch_obj.get("archived")
            ):
                return True
    return False


def create_worktree(root: Path, worktrees_dir: Path, name: str) -> Tuple[Path, str]:
    code, _, _ = run_git(["rev-parse", "--is-inside-work-tree"], root)
    if code != 0:
        raise SwarmError(
            f"workspace='share'/'branch' requires a git repository at {root}."
        )
    code, _, err = run_git(["rev-parse", "--verify", "HEAD"], root)
    if code != 0:
        raise SwarmError(
            f"Git repository at {root} has no commits yet (HEAD invalid): {err}"
        )

    worktrees_dir.mkdir(parents=True, exist_ok=True)
    wt_path = worktrees_dir / name
    branch_name = f"swarm/{name}"

    if wt_path.exists():
        raise SwarmError(f"Worktree path already exists: {wt_path}")

    code, _, err = run_git(
        ["worktree", "add", "-b", branch_name, str(wt_path), "HEAD"], root
    )
    if code != 0:
        raise SwarmError(f"Failed to create git worktree for '{name}': {err}")
    return wt_path, branch_name


def remove_worktree(root: Path, wt_path: Path, branch_name: Optional[str], force: bool) -> None:
    if wt_path.exists():
        if not force:
            code, st, _ = run_git(["status", "--porcelain"], wt_path)
            if code == 0 and st.strip():
                raise SwarmError(
                    f"Worktree {wt_path} has uncommitted changes. Commit/land them first or pass --force."
                )
        args = ["worktree", "remove"]
        if force:
            args.append("--force")
        args.append(str(wt_path))
        code, _, err = run_git(args, root)
        if code != 0:
            if force:
                shutil.rmtree(wt_path, ignore_errors=True)
                run_git(["worktree", "prune"], root)
            else:
                raise SwarmError(f"Failed to remove worktree {wt_path}: {err}")
    if branch_name and force:
        run_git(["branch", "-D", branch_name], root)


def cmd_title(store: SwarmStore, args: argparse.Namespace) -> Dict[str, Any]:
    with store.locked():
        store.ensure_init()
        meta = store._read_json(store.meta_path)
        meta["title"] = args.title.strip()
        store._write_json(store.meta_path, meta)
        return {"ok": True, "title": meta["title"]}


def cmd_add(store: SwarmStore, args: argparse.Namespace) -> Dict[str, Any]:
    validate_worker_name(args.name)
    if args.n is not None and args.tasks:
        raise SwarmError("Pass either --n or --tasks, not both.")
    if args.n is not None and args.n < 1:
        raise SwarmError("--n must be >= 1.")

    targets: List[Tuple[str, str]] = []
    if args.tasks:
        for idx, task_slice in enumerate(args.tasks, start=1):
            w_name = f"{args.name}-{idx}"
            validate_worker_name(w_name)
            w_brief = f"{args.brief.strip()}\n\nAssigned slice: {task_slice.strip()}"
            targets.append((w_name, w_brief))
    elif args.n is not None:
        for idx in range(1, args.n + 1):
            w_name = f"{args.name}-{idx}"
            validate_worker_name(w_name)
            targets.append((w_name, args.brief.strip()))
    else:
        targets.append((args.name, args.brief.strip()))

    with store.locked():
        store.ensure_init()
        roster = store._read_json(store.roster_path)
        channels = store._read_json(store.channels_path)
        meta = store._read_json(store.meta_path)

        adder = args.added_by or "coordinator"
        if adder not in roster["members"]:
            raise SwarmError(f"Unknown --added-by member '{adder}'.")

        req_channels: List[str] = []
        if args.channels:
            for ch in args.channels:
                ch = ch.strip().lstrip("#")
                if ch not in channels["channels"]:
                    raise SwarmError(f"Unknown channel '{ch}'. Create it first.")
                if channels["channels"][ch].get("archived"):
                    raise SwarmError(f"Channel '#{ch}' is archived.")
                if ch not in req_channels:
                    req_channels.append(ch)
        elif adder != "coordinator":
            adder_ch = roster["members"][adder].get("channels") or ["main"]
            req_channels = [c for c in adder_ch if c != "main"]

        if "main" not in req_channels:
            final_channels = ["main", *req_channels]
        else:
            final_channels = req_channels
        post_channel = req_channels[0] if req_channels else "main"

        created: List[Dict[str, Any]] = []
        for w_name, _ in targets:
            if w_name in roster["members"]:
                existing_state = roster["members"][w_name].get("state")
                raise SwarmError(
                    f"Worker '{w_name}' already exists (state={existing_state}); names cannot be reused."
                )

        for w_name, w_brief in targets:
            wt_path = store.root
            branch_name: Optional[str] = None
            if args.workspace in ("share", "branch"):
                wt_path, branch_name = create_worktree(
                    store.root, store.worktrees_dir, w_name
                )

            # Post brief onto the board
            head_before = int(meta.get("next_seq", 1))
            roster["members"][w_name] = {
                "name": w_name,
                "state": "waiting",
                "model": args.model or roster["members"]["coordinator"].get("model", "default"),
                "workspace": args.workspace,
                "workspace_path": str(wt_path),
                "branch": branch_name,
                "channels": final_channels,
                "read_seq": head_before,
                "last_post_seq": 0,
                "last_post_ts": None,
                "parked_on": "mentions",
                "parked_since": head_before,
                "added_by": adder,
                "forked_from": args.fork,
                "agent_id": args.agent_id,
                "created_at": utc_now(),
            }
            store._write_json(store.roster_path, roster)
            entry = store.append_post(
                sender=adder,
                text=f"@{w_name} {w_brief}",
                channel=post_channel,
            )
            # Re-read roster & meta after append_post updated them
            roster = store._read_json(store.roster_path)
            meta = store._read_json(store.meta_path)
            roster["members"][w_name]["read_seq"] = entry["seq"]
            roster["members"][w_name]["parked_since"] = entry["seq"]
            store._write_json(store.roster_path, roster)

            created.append(
                {
                    "name": w_name,
                    "seq": entry["seq"],
                    "channel": post_channel,
                    "workspace": args.workspace,
                    "workspace_path": str(wt_path),
                    "branch": branch_name,
                    "model": roster["members"][w_name]["model"],
                }
            )

        return {
            "ok": True,
            "title": meta.get("title", ""),
            "added": created,
            "open_board": str(store.board_path),
        }


def build_status_payload(store: SwarmStore) -> Dict[str, Any]:
    meta = store._read_json(store.meta_path)
    roster = store._read_json(store.roster_path)
    channels = store._read_json(store.channels_path)
    members = roster["members"]

    live: List[Dict[str, Any]] = []
    killed: List[str] = []
    for name, info in members.items():
        if info.get("state") == "killed":
            killed.append(name)
            continue
        live.append(
            {
                "name": name,
                "state": info.get("state"),
                "model": info.get("model"),
                "workspace": info.get("workspace"),
                "workspace_path": info.get("workspace_path"),
                "branch": info.get("branch"),
                "channels": info.get("channels", ["main"]),
                "read_seq": info.get("read_seq", 0),
                "last_post_seq": info.get("last_post_seq", 0),
                "last_post_ts": info.get("last_post_ts"),
                "parked_on": info.get("parked_on"),
                "parked_since": info.get("parked_since"),
                "added_by": info.get("added_by"),
                "agent_id": info.get("agent_id"),
            }
        )

    return {
        "title": meta.get("title", ""),
        "head_seq": int(meta.get("next_seq", 1)) - 1,
        "live_count": len(live),
        "killed_count": len(killed),
        "killed": killed,
        "members": live,
        "channels": list(channels["channels"].keys()),
        "open_board": str(store.board_path),
    }


def cmd_status(store: SwarmStore, args: argparse.Namespace) -> Dict[str, Any]:
    with store.locked():
        store.ensure_init()
        return build_status_payload(store)


def cmd_set_state(store: SwarmStore, args: argparse.Namespace) -> Dict[str, Any]:
    with store.locked():
        store.ensure_init()
        roster = store._read_json(store.roster_path)
        member = roster["members"].get(args.name)
        if member is None:
            raise SwarmError(f"Unknown member '{args.name}'.")
        if member.get("state") == "killed":
            raise SwarmError(f"Member '{args.name}' is killed and cannot change state.")
        member["state"] = args.state
        if args.agent_id is not None:
            member["agent_id"] = args.agent_id
        store._write_json(store.roster_path, roster)
        return {
            "ok": True,
            "name": args.name,
            "state": member["state"],
            "agent_id": member.get("agent_id"),
        }


def cmd_model(store: SwarmStore, args: argparse.Namespace) -> Dict[str, Any]:
    with store.locked():
        store.ensure_init()
        roster = store._read_json(store.roster_path)
        target_name = args.name or "coordinator"
        actor = args.actor or "coordinator"
        member = roster["members"].get(target_name)
        if member is None:
            raise SwarmError(f"Unknown member '{target_name}'.")
        if member.get("state") == "killed":
            raise SwarmError(f"Member '{target_name}' is killed.")
        if actor != "coordinator" and actor != target_name and member.get("added_by") != actor:
            raise SwarmError(
                f"Member '{actor}' may only switch its own model or helpers it added."
            )
        if target_name != actor and member.get("state") == "working":
            raise SwarmError(
                f"Member '{target_name}' is currently working; wait until it is waiting before switching its model."
            )
        old_model = member.get("model")
        member["model"] = args.model
        store._write_json(store.roster_path, roster)
        return {
            "ok": True,
            "name": target_name,
            "old_model": old_model,
            "model": args.model,
            "reason": args.reason,
        }


def cmd_kill(store: SwarmStore, args: argparse.Namespace) -> Dict[str, Any]:
    with store.locked():
        store.ensure_init()
        roster = store._read_json(store.roster_path)
        actor = args.actor or "coordinator"

        targets: List[str] = []
        if args.name in roster["members"]:
            targets = [args.name]
        else:
            prefix = args.name + "-"
            targets = [
                m
                for m, info in roster["members"].items()
                if m.startswith(prefix) and info.get("state") != "killed"
            ]
        if not targets:
            raise SwarmError(f"Unknown or already-killed worker '{args.name}'.")

        killed_list: List[str] = []
        for t in targets:
            if t == "coordinator":
                raise SwarmError("Cannot kill coordinator.")
            member = roster["members"][t]
            if member.get("state") == "killed":
                continue
            if actor != "coordinator" and member.get("added_by") != actor:
                raise SwarmError(
                    f"Member '{actor}' may only kill helpers it added (not '{t}')."
                )
            if member.get("workspace") in ("share", "branch") and member.get("workspace_path"):
                remove_worktree(
                    store.root,
                    Path(member["workspace_path"]),
                    member.get("branch"),
                    force=args.force,
                )
            member["state"] = "killed"
            member["killed_at"] = utc_now()
            killed_list.append(t)

        store._write_json(store.roster_path, roster)
        return {"ok": True, "killed": killed_list}


def cmd_post(store: SwarmStore, args: argparse.Namespace) -> Dict[str, Any]:
    with store.locked():
        store.ensure_init()
        entry = store.append_post(
            sender=args.sender,
            text=args.text,
            channel=args.channel.lstrip("#") if args.channel else None,
        )
        return {"ok": True, "post": entry}


def cmd_read(store: SwarmStore, args: argparse.Namespace) -> Dict[str, Any]:
    with store.locked():
        store.ensure_init()
        if args.status:
            return build_status_payload(store)

        roster = store._read_json(store.roster_path)
        channels_meta = store._read_json(store.channels_path)["channels"]
        entries = store.read_board_raw()

        reader = args.reader
        reader_channels = ["main"]
        if reader:
            member = roster["members"].get(reader)
            if member is None:
                raise SwarmError(f"Unknown member '{reader}'.")
            reader_channels = member.get("channels") or ["main"]

        filtered: List[Dict[str, Any]] = []
        for entry in entries:
            if entry["seq"] <= args.since:
                continue
            if args.channel:
                req_ch = args.channel.lstrip("#")
                if req_ch != "*" and (entry.get("channel") or "main") != req_ch:
                    continue
            elif reader:
                if not visible_to_member(entry, reader, reader_channels, channels_meta):
                    continue
            filtered.append(entry)

        if args.limit and len(filtered) > args.limit:
            filtered = filtered[: args.limit]

        if reader and filtered:
            roster["members"][reader]["read_seq"] = max(
                int(roster["members"][reader].get("read_seq", 0)),
                filtered[-1]["seq"],
            )
            store._write_json(store.roster_path, roster)

        head_seq = entries[-1]["seq"] if entries else 0
        return {
            "since": args.since,
            "head_seq": head_seq,
            "count": len(filtered),
            "posts": filtered,
        }


def cmd_wait(store: SwarmStore, args: argparse.Namespace) -> Dict[str, Any]:
    mentions_only = args.mentions_only.lower() in ("1", "true", "yes")
    reader = args.reader or "coordinator"

    with store.locked():
        store.ensure_init()
        roster = store._read_json(store.roster_path)
        if reader not in roster["members"]:
            raise SwarmError(f"Unknown member '{reader}'.")
        roster["members"][reader]["parked_on"] = "mentions" if mentions_only else "anything"
        roster["members"][reader]["parked_since"] = args.since
        if reader != "coordinator" and roster["members"][reader].get("state") != "killed":
            roster["members"][reader]["state"] = "waiting"
        store._write_json(store.roster_path, roster)

    deadline = time.monotonic() + args.timeout if args.timeout > 0 else None
    while True:
        with store.locked():
            roster = store._read_json(store.roster_path)
            channels_meta = store._read_json(store.channels_path)["channels"]
            member = roster["members"][reader]
            member_channels = member.get("channels") or ["main"]
            entries = store.read_board_raw()

            matched: List[Dict[str, Any]] = []
            for entry in entries:
                if entry["seq"] <= args.since:
                    continue
                if entry.get("sender") == reader:
                    continue
                if mentions_only:
                    if matches_mention(entry, reader, member_channels, channels_meta):
                        matched.append(entry)
                else:
                    if visible_to_member(entry, reader, member_channels, channels_meta):
                        matched.append(entry)

            if matched:
                return {
                    "woken": True,
                    "timed_out": False,
                    "reader": reader,
                    "since": args.since,
                    "posts": matched,
                }

        if deadline is not None and time.monotonic() >= deadline:
            return {
                "woken": False,
                "timed_out": True,
                "reader": reader,
                "since": args.since,
                "posts": [],
            }
        time.sleep(args.poll)


def cmd_channel(store: SwarmStore, args: argparse.Namespace) -> Dict[str, Any]:
    with store.locked():
        store.ensure_init()
        channels_data = store._read_json(store.channels_path)
        roster = store._read_json(store.roster_path)
        channels = channels_data["channels"]

        if args.op == "list":
            summary = []
            for ch_name, ch_obj in channels.items():
                subs = [
                    m
                    for m, info in roster["members"].items()
                    if info.get("state") != "killed" and ch_name in (info.get("channels") or [])
                ]
                summary.append(
                    {
                        "name": ch_name,
                        "topic": ch_obj.get("topic", ""),
                        "creator": ch_obj.get("creator", "coordinator"),
                        "archived": bool(ch_obj.get("archived", False)),
                        "subscribers": subs,
                    }
                )
            return {"channels": summary}

        ch_name = (args.channel or "").strip().lstrip("#")
        if not ch_name or not CHANNEL_RE.match(ch_name):
            raise SwarmError(f"Invalid channel name '{ch_name}'.")

        if args.op == "create":
            if ch_name in channels:
                raise SwarmError(f"Channel '#{ch_name}' already exists.")
            channels[ch_name] = {
                "name": ch_name,
                "topic": args.topic or "",
                "creator": args.actor or "coordinator",
                "archived": False,
                "created_at": utc_now(),
            }
            store._write_json(store.channels_path, channels_data)
            return {"ok": True, "created": ch_name, "topic": args.topic or ""}

        if ch_name not in channels:
            raise SwarmError(f"Unknown channel '#{ch_name}'.")

        if args.op == "archive":
            if ch_name == "main":
                raise SwarmError("Cannot archive #main.")
            channels[ch_name]["archived"] = True
            store._write_json(store.channels_path, channels_data)
            return {"ok": True, "archived": ch_name}

        target = args.name
        if not target or target not in roster["members"]:
            raise SwarmError(f"Unknown member '{target}'.")
        actor = args.actor or "coordinator"
        member = roster["members"][target]
        if actor != "coordinator" and actor != target and member.get("added_by") != actor:
            raise SwarmError(
                f"Member '{actor}' cannot change subscriptions for '{target}'."
            )

        mem_ch = member.get("channels") or ["main"]
        if args.op == "subscribe":
            if channels[ch_name].get("archived"):
                raise SwarmError(f"Channel '#{ch_name}' is archived.")
            if ch_name not in mem_ch:
                mem_ch.append(ch_name)
            member["channels"] = mem_ch
            store._write_json(store.roster_path, roster)
            return {"ok": True, "name": target, "channels": mem_ch}

        if args.op == "unsubscribe":
            if ch_name == "main":
                raise SwarmError("Everyone stays in #main.")
            mem_ch = [c for c in mem_ch if c != ch_name]
            member["channels"] = mem_ch
            store._write_json(store.roster_path, roster)
            return {"ok": True, "name": target, "channels": mem_ch}

        raise SwarmError(f"Unknown channel op '{args.op}'.")


def cmd_plan(store: SwarmStore, args: argparse.Namespace) -> Dict[str, Any]:
    if args.file:
        payload = json.loads(Path(args.file).read_text(encoding="utf-8"))
    elif args.json_input:
        payload = json.loads(args.json_input)
    else:
        raise SwarmError("Provide --json-input or --file for plan.")

    for key in ("goal", "tasks", "threads"):
        if key not in payload:
            raise SwarmError(f"plan.json missing required key '{key}'.")
    if "title" not in payload["goal"] or "line" not in payload["goal"]:
        raise SwarmError("plan.json 'goal' must contain 'title' and 'line'.")

    with store.locked():
        store.ensure_init()
        store._write_json(store.plan_path, payload)
        return {"ok": True, "plan_path": str(store.plan_path), "plan": payload}


def cmd_merge(store: SwarmStore, args: argparse.Namespace) -> Dict[str, Any]:
    with store.locked():
        store.ensure_init()
        roster = store._read_json(store.roster_path)
        member = roster["members"].get(args.name)
        if member is None:
            raise SwarmError(f"Unknown member '{args.name}'.")
        branch = member.get("branch")
        if not branch:
            raise SwarmError(f"Member '{args.name}' does not have an isolated branch.")
        wt_path = Path(member["workspace_path"])
        if wt_path.exists():
            code, st, _ = run_git(["status", "--porcelain"], wt_path)
            if code == 0 and st.strip():
                raise SwarmError(
                    f"Worktree for '{args.name}' has uncommitted changes; commit them in {wt_path} before merging."
                )
        code, out, err = run_git(["merge", "--no-edit", branch], store.root)
        if code != 0:
            raise SwarmError(f"Merge failed for branch '{branch}': {err or out}")
        return {"ok": True, "merged_branch": branch, "output": out}


def format_human(cmd: str, result: Dict[str, Any]) -> str:
    if cmd in ("status", "read") and "members" in result:
        lines = [
            f"Swarm: {result.get('title') or '(untitled)'} | head=#{result.get('head_seq', 0)} | live={result.get('live_count', 0)} | killed={result.get('killed_count', 0)}"
        ]
        if result.get("killed"):
            lines.append(f"Killed: {', '.join(result['killed'])}")
        lines.append(
            f"{'NAME':<16} {'STATE':<9} {'PARKED':<12} {'READ':<7} {'LAST POST':<16} {'WS':<8} {'CHANNELS'}"
        )
        for m in result["members"]:
            parked = (
                f"{m['parked_on']}@{m['parked_since']}"
                if m.get("parked_on")
                else "—"
            )
            last_post = (
                f"#{m['last_post_seq']} ({short_time(m.get('last_post_ts') or '')})"
                if m.get("last_post_seq")
                else "—"
            )
            chs = ",".join(f"#{c}" for c in m.get("channels", ["main"]))
            lines.append(
                f"{m['name']:<16} {m['state']:<9} {parked:<12} #{m.get('read_seq', 0):<6} {last_post:<16} {m.get('workspace', 'inherit'):<8} {chs}"
            )
        lines.append(f"Board: {result.get('open_board', '')}")
        return "\n".join(lines)

    if cmd == "read" and "posts" in result:
        if not result["posts"]:
            return f"(no new posts since #{result['since']}; head=#{result['head_seq']})"
        lines = []
        for p in result["posts"]:
            ch = p.get("channel") or "main"
            lines.append(
                f"#{p['seq']} [{short_time(p['ts'])}] [#{ch}] {p['sender']}: {p['text']}"
            )
        return "\n".join(lines)

    if cmd == "wait":
        if result.get("timed_out"):
            return f"(wait timed out with no matching posts since #{result['since']})"
        lines = [f"(woken for {result['reader']} with {len(result['posts'])} post(s))"]
        for p in result["posts"]:
            ch = p.get("channel") or "main"
            lines.append(
                f"#{p['seq']} [{short_time(p['ts'])}] [#{ch}] {p['sender']}: {p['text']}"
            )
        return "\n".join(lines)

    return json.dumps(result, indent=2)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="swarm_board.py",
        description="Portable shared message board & workspace manager for AI agent swarms.",
    )
    parser.add_argument("--root", help="Repository/workspace root path.")
    parser.add_argument("--swarm-dir", help="Explicit .swarm directory path.")
    parser.add_argument("--json", action="store_true", help="Output raw JSON.")

    sub = parser.add_subparsers(dest="command", required=True)

    p_title = sub.add_parser("title", help="Set the swarm title and initialize .swarm/.")
    p_title.add_argument("title", help="Short title for the swarm.")

    p_add = sub.add_parser("add", help="Add one or more workers to the swarm.")
    p_add.add_argument("--name", required=True, help="Worker name (or prefix with --n / --tasks).")
    p_add.add_argument("--brief", required=True, help="Self-contained worker brief.")
    p_add.add_argument(
        "--workspace",
        choices=["inherit", "share", "branch"],
        default="inherit",
        help="Workspace mode.",
    )
    p_add.add_argument("--channels", nargs="*", help="Channels to subscribe the worker to.")
    p_add.add_argument("--model", help="Pinned model label.")
    p_add.add_argument("--fork", help="Member name this worker forked context from.")
    p_add.add_argument("--agent-id", help="Host subagent ID for resumable agents.")
    p_add.add_argument("--added-by", default="coordinator", help="Adding member name.")
    p_add.add_argument("--n", type=int, help="Spawn N homogeneous copies (<name>-1..N).")
    p_add.add_argument("--tasks", nargs="+", help="Spawn sharded workers (<name>-1..K), one per slice.")

    sub.add_parser("status", help="Show roster and board summary.")

    p_state = sub.add_parser("set-state", help="Update a worker's live state.")
    p_state.add_argument("--name", required=True)
    p_state.add_argument("--state", required=True, choices=["waiting", "working", "stopped"])
    p_state.add_argument("--agent-id", help="Optional host subagent ID.")

    p_model = sub.add_parser("model", help="Switch a member's model.")
    p_model.add_argument("--name", help="Member name (defaults to coordinator).")
    p_model.add_argument("--model", required=True, help="New model label.")
    p_model.add_argument("--reason", help="Reason for switching.")
    p_model.add_argument("--actor", default="coordinator", help="Member performing the switch.")

    p_kill = sub.add_parser("kill", help="Permanently kill a worker (or numbered group).")
    p_kill.add_argument("--name", required=True)
    p_kill.add_argument("--actor", default="coordinator")
    p_kill.add_argument("--force", action="store_true", help="Force worktree/branch removal.")

    p_post = sub.add_parser("post", help="Post a message to the board.")
    p_post.add_argument("--from", dest="sender", required=True, help="Sender member name.")
    p_post.add_argument("--text", required=True, help="Message text.")
    p_post.add_argument("--channel", help="Target channel (defaults to worker's area channel or main).")

    p_read = sub.add_parser("read", help="Read board posts or status.")
    p_read.add_argument("--since", type=int, default=0, help="Read posts with seq > since.")
    p_read.add_argument("--channel", help="Channel name, or '*' for all channels.")
    p_read.add_argument("--for", dest="reader", help="Reader member name (updates read cursor).")
    p_read.add_argument("--limit", type=int, default=0, help="Max posts to return.")
    p_read.add_argument("--status", action="store_true", help="Return roster status table instead of posts.")

    p_wait = sub.add_parser("wait", help="Block until a matching post arrives.")
    p_wait.add_argument("--since", type=int, default=0, help="Wait for posts with seq > since.")
    p_wait.add_argument("--for", dest="reader", default="coordinator", help="Waiting member name.")
    p_wait.add_argument("--mentions-only", default="true", help="true or false.")
    p_wait.add_argument("--timeout", type=float, default=120.0, help="Seconds before returning (0 = infinite).")
    p_wait.add_argument("--poll", type=float, default=0.5, help="Poll interval in seconds.")

    p_ch = sub.add_parser("channel", help="Manage swarm channels.")
    p_ch.add_argument("op", choices=["create", "list", "subscribe", "unsubscribe", "archive"])
    p_ch.add_argument("--channel", help="Channel name.")
    p_ch.add_argument("--topic", help="Channel topic (for create).")
    p_ch.add_argument("--name", help="Member name (for subscribe/unsubscribe).")
    p_ch.add_argument("--actor", default="coordinator")

    p_plan = sub.add_parser("plan", help="Write .swarm/plan.json for the Overview.")
    p_plan.add_argument("--json-input", help="JSON string for plan.json.")
    p_plan.add_argument("--file", help="Path to JSON file for plan.json.")

    p_merge = sub.add_parser("merge", help="Merge a worker's isolated swarm/<name> branch into current branch.")
    p_merge.add_argument("--name", required=True, help="Worker name.")

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    root = resolve_repo_root(args.root)
    swarm_dir = get_swarm_dir(root, args.swarm_dir)
    store = SwarmStore(root=root, swarm_dir=swarm_dir)

    dispatch = {
        "title": cmd_title,
        "add": cmd_add,
        "status": cmd_status,
        "set-state": cmd_set_state,
        "model": cmd_model,
        "kill": cmd_kill,
        "post": cmd_post,
        "read": cmd_read,
        "wait": cmd_wait,
        "channel": cmd_channel,
        "plan": cmd_plan,
        "merge": cmd_merge,
    }

    try:
        result = dispatch[args.command](store, args)
    except SwarmError as exc:
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}))
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(format_human(args.command, result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
