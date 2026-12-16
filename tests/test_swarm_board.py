import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

SCRIPT_PATH = (
    Path(__file__).resolve().parents[1]
    / "skills"
    / "swarm"
    / "scripts"
    / "swarm_board.py"
)


def run_cli(root: Path, *args: str) -> dict:
    proc = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--root", str(root), "--json", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"CLI failed ({proc.returncode}): stdout={proc.stdout} stderr={proc.stderr}"
        )
    return json.loads(proc.stdout)


def run_cli_fail(root: Path, *args: str) -> dict:
    proc = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--root", str(root), "--json", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if proc.returncode == 0:
        raise AssertionError(f"Expected failure, got success: {proc.stdout}")
    return json.loads(proc.stdout)


def git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return proc.stdout.strip()


class SwarmBoardTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_title_add_post_read_and_mentions(self) -> None:
        res = run_cli(self.root, "title", "parser rewrite")
        self.assertTrue(res["ok"])
        self.assertEqual(res["title"], "parser rewrite")

        # Reserved & invalid names rejected
        err = run_cli_fail(self.root, "add", "--name", "coordinator", "--brief", "x")
        self.assertIn("reserved", err["error"].lower())
        err = run_cli_fail(self.root, "add", "--name", "BadName", "--brief", "x")
        self.assertIn("invalid", err["error"].lower())

        # Add parser & verifier
        add_p = run_cli(self.root, "add", "--name", "parser", "--brief", "Fix parser")
        self.assertEqual(add_p["added"][0]["seq"], 1)
        add_v = run_cli(self.root, "add", "--name", "verifier", "--brief", "Check parser")
        self.assertEqual(add_v["added"][0]["seq"], 2)

        # Cannot reuse existing name
        run_cli_fail(self.root, "add", "--name", "parser", "--brief", "dup")

        # Worker posts handoff and [done]
        p1 = run_cli(
            self.root, "post", "--from", "parser", "--text", "@verifier check #1"
        )
        self.assertEqual(p1["post"]["seq"], 3)
        self.assertEqual(p1["post"]["mentions"], ["verifier"])
        self.assertFalse(p1["post"]["is_done"])

        p2 = run_cli(
            self.root,
            "post",
            "--from",
            "verifier",
            "--text",
            "@coordinator [done] Verified #3 cleanly",
        )
        self.assertEqual(p2["post"]["seq"], 4)
        self.assertTrue(p2["post"]["is_done"])

        # Coordinator reads since 2
        rd = run_cli(self.root, "read", "--for", "coordinator", "--since", "2")
        self.assertEqual(rd["count"], 2)
        self.assertEqual([p["seq"] for p in rd["posts"]], [3, 4])

        # Status reflects read_seq and last_post_seq
        st = run_cli(self.root, "status")
        members = {m["name"]: m for m in st["members"]}
        self.assertEqual(members["coordinator"]["read_seq"], 4)
        self.assertEqual(members["parser"]["last_post_seq"], 3)
        self.assertEqual(members["verifier"]["last_post_seq"], 4)

    def test_sharded_tasks_and_n_copies(self) -> None:
        run_cli(self.root, "title", "sharded test")
        res = run_cli(
            self.root,
            "add",
            "--name",
            "worker",
            "--brief",
            "Process slice",
            "--tasks",
            "fileA",
            "fileB",
        )
        names = [item["name"] for item in res["added"]]
        self.assertEqual(names, ["worker-1", "worker-2"])

        res_n = run_cli(
            self.root,
            "add",
            "--name",
            "probe",
            "--brief",
            "Probe endpoint",
            "--n",
            "2",
        )
        self.assertEqual([i["name"] for i in res_n["added"]], ["probe-1", "probe-2"])

    def test_channels_isolation_and_archive(self) -> None:
        run_cli(self.root, "title", "channel test")
        run_cli(self.root, "channel", "create", "--channel", "ui", "--topic", "UI work")
        run_cli(self.root, "channel", "create", "--channel", "api", "--topic", "API work")

        run_cli(
            self.root,
            "add",
            "--name",
            "ui-dev",
            "--channels",
            "ui",
            "--brief",
            "Build button",
        )
        run_cli(
            self.root,
            "add",
            "--name",
            "api-dev",
            "--channels",
            "api",
            "--brief",
            "Build endpoint",
        )

        # Post in #ui without mentioning api-dev
        run_cli(self.root, "post", "--from", "ui-dev", "--text", "Button WIP")
        # @#main is refused
        run_cli_fail(self.root, "post", "--from", "ui-dev", "--text", "@#main hi")

        # api-dev should NOT see #ui chatter, but DOES see main + #api
        api_view = run_cli(self.root, "read", "--for", "api-dev", "--since", "0")
        texts = [p["text"] for p in api_view["posts"]]
        self.assertFalse(any("Button WIP" in t for t in texts))
        self.assertTrue(any("Build endpoint" in t for t in texts))

        # Coordinator sees all channels
        coord_view = run_cli(self.root, "read", "--for", "coordinator", "--since", "0")
        self.assertTrue(any("Button WIP" in p["text"] for p in coord_view["posts"]))

        # Cross-channel @#ui mention wakes ui-dev
        run_cli(
            self.root,
            "post",
            "--from",
            "api-dev",
            "--text",
            "@#ui what is the schema?",
        )
        ui_view = run_cli(self.root, "read", "--for", "ui-dev", "--since", "0")
        self.assertTrue(any("what is the schema?" in p["text"] for p in ui_view["posts"]))

        # Archive #ui blocks new posts
        run_cli(self.root, "channel", "archive", "--channel", "ui")
        run_cli_fail(
            self.root, "post", "--from", "ui-dev", "--channel", "ui", "--text", "late"
        )

    def test_wait_wakes_on_mention(self) -> None:
        run_cli(self.root, "title", "wait test")
        run_cli(self.root, "add", "--name", "dev", "--brief", "Do work")

        result_holder = {}

        def waiter() -> None:
            result_holder["res"] = run_cli(
                self.root,
                "wait",
                "--for",
                "coordinator",
                "--since",
                "1",
                "--mentions-only",
                "true",
                "--timeout",
                "10",
                "--poll",
                "0.1",
            )

        t = threading.Thread(target=waiter)
        t.start()
        time.sleep(0.25)
        # Unrelated post should NOT wake mentions_only=true coordinator
        run_cli(self.root, "post", "--from", "dev", "--text", "interim note")
        time.sleep(0.25)
        self.assertNotIn("res", result_holder)
        # Mentioning @coordinator wakes immediately
        run_cli(self.root, "post", "--from", "dev", "--text", "@coordinator [done] finished")
        t.join(timeout=5)
        self.assertTrue(result_holder["res"]["woken"])
        self.assertEqual(result_holder["res"]["posts"][-1]["seq"], 3)

    def test_model_state_plan_and_git_worktree_lifecycle(self) -> None:
        # Initialize a real git repo in temp dir
        git(self.root, "init")
        git(self.root, "config", "user.email", "test@example.com")
        git(self.root, "config", "user.name", "Test User")
        (self.root / "app.py").write_text("print('v1')\n", encoding="utf-8")
        git(self.root, "add", "app.py")
        git(self.root, "commit", "-m", "initial")

        run_cli(self.root, "title", "worktree swarm")
        add_res = run_cli(
            self.root,
            "add",
            "--name",
            "author",
            "--workspace",
            "share",
            "--brief",
            "Update app.py",
        )
        wt_path = Path(add_res["added"][0]["workspace_path"])
        self.assertTrue(wt_path.is_dir())
        self.assertEqual(add_res["added"][0]["branch"], "swarm/author")

        # Model switch blocked while working, allowed while waiting
        run_cli(self.root, "set-state", "--name", "author", "--state", "working", "--agent-id", "sub-123")
        run_cli_fail(self.root, "model", "--name", "author", "--model", "pro")
        run_cli(self.root, "set-state", "--name", "author", "--state", "waiting")
        m_res = run_cli(self.root, "model", "--name", "author", "--model", "pro", "--reason", "quota")
        self.assertEqual(m_res["model"], "pro")

        # Author edits and commits inside isolated worktree
        (wt_path / "app.py").write_text("print('v2')\n", encoding="utf-8")
        git(wt_path, "add", "app.py")
        git(wt_path, "commit", "-m", "author update")

        # Author running swarm_board.py from inside worktree without --root shares the same board
        wt_post = subprocess.run(
            [
                sys.executable,
                str(SCRIPT_PATH),
                "--json",
                "post",
                "--from",
                "author",
                "--text",
                "@coordinator [done] Committed v2 on swarm/author",
            ],
            cwd=str(wt_path),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        self.assertEqual(json.loads(wt_post.stdout)["post"]["seq"], 2)

        # Main working copy is untouched until merge
        self.assertEqual((self.root / "app.py").read_text(encoding="utf-8").strip(), "print('v1')")

        # Write plan.json
        plan_res = run_cli(
            self.root,
            "plan",
            "--json-input",
            json.dumps(
                {
                    "goal": {"title": "Update app output cleanly", "line": "Author updates app.py in isolated worktree."},
                    "tasks": {"author": "Update app.py to v2"},
                    "threads": [{"id": "t-app", "title": "App update", "goal": "Print v2", "tasks": ["author"]}],
                }
            ),
        )
        self.assertTrue(Path(plan_res["plan_path"]).is_file())

        # Merge author branch into main repo & kill worker
        merge_res = run_cli(self.root, "merge", "--name", "author")
        self.assertTrue(merge_res["ok"])
        self.assertEqual((self.root / "app.py").read_text(encoding="utf-8").strip(), "print('v2')")

        kill_res = run_cli(self.root, "kill", "--name", "author")
        self.assertEqual(kill_res["killed"], ["author"])
        self.assertFalse(wt_path.exists())
        # Killed name cannot be reused
        run_cli_fail(self.root, "add", "--name", "author", "--brief", "revive")


if __name__ == "__main__":
    unittest.main()
