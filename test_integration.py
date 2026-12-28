"""Independent, offline regression tests. All writable state belongs to a temporary HOME."""
from contextlib import chdir
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

import git_projects as git
import omaprojects as projects


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = self.home / "Projects"
        self.root.mkdir()
        self.codex = self.home / ".codex"
        self.codex.mkdir()
        self.enterContext(patch.object(projects, "ROOT", self.root))
        env = self.enterContext(patch.dict(os.environ, {
            "HOME": str(self.home), "PYTHONDONTWRITEBYTECODE": "1",
            "CODEX_HOME": str(self.codex),
            "CODEX_SQLITE_HOME": str(self.codex),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_ALLOW_PROTOCOL": "file",
            "GIT_AUTHOR_NAME": "Offline test", "GIT_AUTHOR_EMAIL": "test@example.invalid",
            "GIT_COMMITTER_NAME": "Offline test", "GIT_COMMITTER_EMAIL": "test@example.invalid",
        }))
        for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_CONFIG_COUNT",
                    "GIT_CONFIG_PARAMETERS", "PI_CODING_AGENT_DIR", "XDG_STATE_HOME",
                    "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
            env.pop(key, None)
        self.folder = self.root / "Мой проект"
        self.assertEqual(projects.create(self.folder.name, "Описание"), "OK")


class ProjectManagement(Sandbox):
    def setUp(self):
        super().setUp()
        import manager
        self.manager = manager

    def change(self, op, arg="", extra=""):
        self.assertEqual(self.manager.change(op, str(self.folder), arg, extra), "OK")

    def current(self):
        return next(x for x in self.manager.listing() if x["path"] == str(self.folder))

    def test_edit_pin_archive_restore(self):
        original = (self.folder / "AGENTS.md").read_bytes()
        new_name = "План 'сборки' №1"
        self.change("edit", new_name, "Первая\nВторая")
        self.change("pin")
        item = self.current()
        self.assertEqual((item["name"], item["desc"]), (new_name, "Первая\nВторая"))
        self.assertTrue(item["pinned"])
        self.assertFalse(item["archived"])
        self.change("archive")
        self.assertTrue(self.current()["archived"])
        self.change("archive")
        self.assertFalse(self.current()["archived"])
        self.assertEqual((self.folder / "AGENTS.md").read_bytes(), original)
        self.assertEqual(self.folder.name, "Мой проект")
        self.assertEqual(self.current()["name"], new_name)

    def test_only_selected_project_changes(self):
        self.assertEqual(projects.create("Second", "Other"), "OK")
        second = self.root / "Second"
        os.utime(second, (1800000000, 1800000000))
        self.change("pin")
        self.change("edit", "Первый", "Только первый проект")
        rows = self.manager.listing()
        self.assertEqual(rows[0]["path"], str(self.folder))
        self.assertEqual((rows[1]["name"], rows[1]["desc"]), ("Second", "Other"))
        self.assertFalse(rows[1]["pinned"])
        self.assertFalse(rows[1]["archived"])
        self.assertNotEqual(self.manager.change("edit", str(self.folder), " ", "noop"), "OK")
        self.assertEqual(self.current()["name"], "Первый")

    def test_preferences_persist_across_processes(self):
        self.change("edit", "Работа", "x" * 275)
        self.change("pin")
        self.assertEqual(self.manager.change("agent", "", "pi"), "OK")
        command = [sys.executable, "-B", self.manager.__file__]
        rows = json.loads(subprocess.check_output([*command, "list"]))
        self.assertEqual(rows[0]["name"], "Работа")
        self.assertEqual(rows[0]["desc"], "x" * 275)
        self.assertTrue(rows[0]["pinned"])
        prefs = json.loads(subprocess.check_output([*command, "view", "en", ""]))
        self.assertEqual(prefs["agent"], "pi")

    def test_guide_opens_without_overwriting(self):
        guide = self.folder / "AGENTS.md"
        guide.write_text("Personal instructions")
        with patch.object(os, "execvp") as execute:
            self.manager.main("guide", str(self.folder), "ru")
            execute.assert_called_once_with("omarchy-edit", ["omarchy-edit", str(guide)])
        self.assertEqual(guide.read_text(), "Personal instructions")

    def test_ssh_choice_is_local_and_checked(self):
        ssh = self.home / ".ssh"
        ssh.mkdir()
        (ssh / "id_demo").write_text("placeholder")
        (ssh / "id_demo.pub").write_text("placeholder pub")
        (ssh / "id_link").symlink_to(ssh / "id_demo")
        (ssh / "known_hosts").write_text("placeholder")
        self.assertEqual(git.ssh_keys(), ["id_demo"])
        self.assertEqual(self.manager.change("ssh", "", "id_demo"), "OK")
        self.assertEqual(self.manager.view("")["key"], "id_demo")
        self.assertNotEqual(self.manager.change("ssh", "", "../key"), "OK")
        with patch.object(subprocess, "run") as process:
            git.git(self.folder, "status")
            self.assertIn(str(ssh / "id_demo"), process.call_args.kwargs["env"]["GIT_SSH_COMMAND"])
        self.assertEqual(self.manager.change("ssh", "", ""), "OK")
        self.assertEqual(git.ssh_key(), "")

    def test_keygen_argv_avoids_existing_files(self):
        ssh = self.home / ".ssh"
        ssh.mkdir()
        existing = ssh / "id_ed25519_projects"
        existing.write_text("unchanged")
        with patch.object(os, "execvp") as execute:
            self.manager.main("keygen")
        command, args = execute.call_args.args
        self.assertEqual(command, "ssh-keygen")
        location = Path(args[args.index("-f") + 1])
        self.assertEqual(location.parent, ssh)
        self.assertNotEqual(location, existing)
        self.assertEqual(existing.read_text(), "unchanged")

    def test_ssh_view_only_returns_public_material(self):
        ssh = self.home / ".ssh"
        ssh.mkdir()
        key = ssh / "id_demo"
        key.write_text("private placeholder")
        pub = key.with_suffix(".pub")
        pub.write_text("ssh-ed25519 QUJDRA== demo@example.invalid")
        self.assertEqual(self.manager.change("ssh", "", key.name), "OK")
        result = self.manager.view("")
        self.assertEqual(result["publicKey"], "ssh-ed25519 QUJDRA==")
        self.assertNotIn("private placeholder", json.dumps(result))
        pub.unlink()
        pub.symlink_to(key)
        self.assertEqual(self.manager.view("")["publicKey"], "")

    def test_invalid_operation_cannot_change_other_folder(self):
        other = self.home / "other"
        other.mkdir()
        guide = other / "AGENTS.md"
        guide.write_text("unchanged")
        link = self.root / "link"
        link.symlink_to(other, target_is_directory=True)
        for folder in (other, link, self.root / ".." / "other"):
            with self.subTest(path=folder):
                self.assertNotEqual(self.manager.change("edit", str(folder), "oops", "bad"), "OK")
        self.assertEqual(guide.read_text(), "unchanged")
        self.assertEqual([x["path"] for x in self.manager.listing()], [str(self.folder)])

    def test_template_and_agent_validation(self):
        before = (self.folder / "AGENTS.md").read_bytes()
        self.assertNotEqual(self.manager.change("agent", "", "unsupported"), "OK")
        self.assertEqual(self.manager.change("agent", "", "codex"), "OK")
        self.assertEqual(self.manager.change("template", "", "Custom guide 23"), "OK")
        self.assertEqual(projects.create("Second", "Other"), "OK")
        self.assertIn("Custom guide 23", (self.root / "Second/AGENTS.md").read_text())
        self.assertEqual((self.folder / "AGENTS.md").read_bytes(), before)


class Sessions(Sandbox):
    def setUp(self):
        super().setUp()
        import agents_backend
        self.agents = agents_backend
        self.db = sqlite3.connect(self.codex / "state_5.sqlite")
        self.addCleanup(self.db.close)
        self.db.execute("""CREATE TABLE threads (
            id TEXT, rollout_path TEXT, archived INTEGER, source TEXT,
            cwd TEXT, updated_at INTEGER, title TEXT)""")

    def add(self, when, *, cwd=None, archived=False, source="cli", missing=False):
        sid = str(uuid4())
        path = self.codex / (sid + ".jsonl")
        if not missing:
            path.write_text("{}\n")
        self.db.execute("INSERT INTO threads VALUES(?,?,?,?,?,?,?)", (
            sid, str(path), archived, source, str(cwd or self.folder),
            1700000000 + when, f"Chat {when}"))
        self.db.commit()
        return sid

    def command(self, **kw):
        return self.agents.command(self.folder, True, **kw)

    def test_history_isolation_and_explicit_choice(self):
        old = self.add(0)
        new = self.add(10)
        other = self.add(20, cwd=self.root / "Other")
        self.add(30, archived=True)
        self.add(40, source="exec")
        self.add(50, missing=True)
        self.assertEqual([s["id"] for s in self.agents.history(self.folder)], [new, old])
        self.assertIn(new, self.command())
        self.assertIn(old, self.command(action="resume", session_id=old))
        for bad in (other, "bad-id"):
            with self.assertRaises(ValueError):
                self.command(action="resume", session_id=bad)
        self.assertNotIn("resume", self.command(action="new"))

    def test_open_session_guard(self):
        sid = self.add(1)
        directory = self.codex / "thread-writer-locks"
        directory.mkdir(exist_ok=True)
        lock = directory / (sid + ".lock")
        with lock.open("w") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertTrue(self.agents.history(self.folder)[0]["busy"])
            with self.assertRaises(BlockingIOError):
                self.command()
            with self.assertRaises(BlockingIOError):
                self.command(action="resume", session_id=sid)
            self.assertNotIn("resume", self.command(action="new"))
        self.assertIn(sid, self.command())

    def test_missing_guide_after_branch_switch(self):
        folder = self.root / "ExistingGit"
        folder.mkdir()
        (folder / ".git").mkdir()
        with chdir(self.home), patch.object(os, "execvp") as execute:
            self.agents.launch(folder, False, "codex", "new")
            self.assertEqual(Path.cwd(), folder)
            self.assertIn("README", execute.call_args.args[1][-1])
        self.assertFalse((folder / "AGENTS.md").exists())

    def test_initial_session_is_scoped_to_projects(self):
        original = self.root / "omaprojects"
        widgets = self.home / ".config/omalauncher/widgets"
        sid = self.add(1, cwd=widgets)
        self.add(2, cwd=widgets)
        ref = self.home / ".local/state/omalauncher-projects/initial-session"
        ref.parent.mkdir(parents=True, exist_ok=True)
        ref.write_text(sid)
        ref.with_name("initial-project").write_text(str(original))
        self.assertIn(sid, self.agents.command(original, False))
        self.assertNotIn(sid, self.command())
        renamed = self.root / "Renamed"
        ref.with_name("initial-project").write_text(str(renamed))
        self.assertIn(sid, self.agents.command(renamed, False))
        self.assertNotIn(sid, self.agents.command(original, False))

    def test_fresh_agent_and_tasks(self):
        self.assertNotIn("resume", self.command())
        for agent in ("codex", "pi"):
            for action in ("dev", "tests", "docs"):
                with self.subTest(agent=agent, action=action):
                    task = "Проверка 'a b' $HOME"
                    argv = self.command(agent=agent, action=action, task=task)
                    self.assertEqual(Path(argv[0]).name, agent)
                    self.assertTrue(any(task in arg for arg in argv))
        with self.assertRaises(ValueError):
            self.command(action="unknown")


class OfflineGit(Sandbox):
    remote = "https://example.invalid/team/demo.git"

    def setUp(self):
        super().setUp()
        self.bare = self.home / "remote.git"
        self.local(self.home, "init", "--bare", "-b", "main", str(self.bare))
        self.local(self.folder, "init", "-b", "main")
        self.local(self.folder, "add", "AGENTS.md")
        self.local(self.folder, "commit", "-m", "base")
        self.local(self.folder, "remote", "add", "origin", self.remote)
        real_run = subprocess.run

        def offline(argv, **kwargs):
            if isinstance(argv, (list, tuple)) and Path(argv[0]).name == "git":
                kwargs["env"] = dict(kwargs.get("env", os.environ), GIT_ALLOW_PROTOCOL="file")
                # Only test transport is rewritten. Metadata still has the configured HTTPS URL.
                if set(argv) & {"push", "pull", "fetch", "clone"}:
                    rewrite = f"url.{self.bare.as_uri()}.insteadOf={self.remote}"
                    argv = [argv[0], "-c", rewrite, *argv[1:]]
            return real_run(argv, **kwargs)

        self.enterContext(patch.object(subprocess, "run", offline))

    @staticmethod
    def local(cwd, *args):
        return subprocess.run(["git", *args], cwd=cwd, check=True,
                              capture_output=True, text=True, timeout=10).stdout.rstrip()

    def action(self, op, arg="", files=()):
        return git.action(self.folder, op, arg, files, ru=False)

    def test_commit_literal_selection_and_unrelated_index(self):
        selected = "задача [1].md"
        pending = "другое.txt"
        for path in (selected, pending, "задача 1.md"):
            (self.folder / path).write_text("new")
        self.local(self.folder, "add", pending)
        info = git.details(self.folder)
        self.assertEqual({x["path"] for x in info["changes"]}, {selected, pending, "задача 1.md"})
        self.assertNotEqual(self.action("commit", "", [selected]), "OK")
        self.assertNotEqual(self.action("commit", "nothing", []), "OK")
        self.assertEqual(self.action("commit", "Chosen", [selected]), "OK")
        changed = self.local(self.folder, "diff", "--name-only", "-z", "HEAD~1", "HEAD")
        self.assertEqual(changed, selected + "\0")
        self.assertEqual(self.local(self.folder, "diff", "--cached", "--name-only", "-z"), pending + "\0")
        self.assertEqual(git.details(self.folder)["history"][0]["subject"], "Chosen")

    def test_manager_worker_commit_does_not_send_files(self):
        import manager
        d = self.folder
        (d / "тест.txt").write_text("example")
        command = [sys.executable, "-B", manager.__file__, "job", "ru", "commit",
                   str(d), "Содержание", json.dumps(["тест.txt"])]
        token = subprocess.check_output(command, text=True).strip()
        result = self.home / ".cache/omalauncher-projects-git.json"
        for _ in range(120):
            if result.is_file():
                break
            time.sleep(.05)
        job = json.loads(result.read_text())
        self.assertEqual(job["token"], token)
        self.assertEqual(job["message"], "OK")
        self.assertEqual(self.local(d, "log", "-1", "--format=%s"), "Содержание")
        self.assertEqual(self.local(self.bare, "for-each-ref"), "")

    def test_local_identity_and_dirty_guard(self):
        import manager
        d = self.folder
        self.assertEqual(manager.change("identity", str(d), "Имя", "me@example.invalid"), "OK")
        self.assertEqual(self.local(d, "config", "--local", "--get", "user.name"), "Имя")
        self.assertNotEqual(manager.change("identity", str(d), "Bad", "invalid"), "OK")
        self.assertEqual(self.local(d, "config", "--local", "--get", "user.email"), "me@example.invalid")
        (d / "dirty").write_text("save me")
        for op, arg in [("create", "work"), ("switch", "main"), ("pull", "")]:
            self.assertNotEqual(self.action(op, arg), "OK")
        self.assertEqual((d / "dirty").read_text(), "save me")

    def test_first_commit_and_rename(self):
        first = self.root / "Empty"
        first.mkdir()
        self.local(first, "init", "-b", "main")
        (first / "draft").write_text("private draft")
        (first / "item").write_text("public")
        self.local(first, "add", "draft")
        self.assertEqual(git.action(first, "commit", "first", ["item"]), "OK")
        self.assertEqual(self.local(first, "ls-tree", "--name-only", "HEAD"), "item")
        self.local(first, "mv", "item", "renamed")
        self.assertEqual(git.action(first, "commit", "rename", ["item", "renamed"]), "OK")
        self.assertEqual(self.local(first, "ls-tree", "--name-only", "HEAD"), "renamed")
        self.assertEqual(self.local(first, "diff", "--cached", "--name-only"), "draft")

    def test_branch_roundtrip(self):
        self.assertEqual(self.action("create", "work/topic"), "OK")
        self.assertEqual(git.status(self.folder)["branch"], "work/topic")
        self.assertIn("main", git.details(self.folder)["branches"])
        self.assertNotEqual(self.action("create", "bad name"), "OK")
        self.assertEqual(self.action("switch", "main"), "OK")
        self.assertEqual(git.status(self.folder)["branch"], "main")

    def test_stale_push_confirmation(self):
        token = git.details(self.folder)["token"]
        self.assertTrue(token)
        self.assertNotEqual(self.action("push"), "OK")
        self.local(self.folder, "commit", "--allow-empty", "-m", "new head")
        self.assertNotEqual(self.action("push", token), "OK")
        token = git.details(self.folder)["token"]
        self.local(self.folder, "switch", "-c", "alt")
        self.assertNotEqual(self.action("push", token), "OK")
        self.local(self.folder, "switch", "main")
        self.local(self.folder, "remote", "set-url", "--push", "origin", "https://example.invalid/other.git")
        self.assertNotEqual(self.action("push", token), "OK")
        self.assertEqual(self.local(self.bare, "for-each-ref"), "")

    def test_fetch_pull_and_divergence(self):
        token = git.details(self.folder)["token"]
        self.assertEqual(self.action("push", token), "OK")
        self.assertEqual(self.local(self.bare, "rev-parse", "main"), self.local(self.folder, "rev-parse", "HEAD"))
        peer = self.home / "another"
        self.local(self.home, "clone", str(self.bare), str(peer))

        def advance(i):
            (peer / "from-peer").write_text(str(i))
            self.local(peer, "add", "from-peer")
            self.local(peer, "commit", "-m", f"other-{i}")
            self.local(peer, "push", "origin", "main")

        advance(1)
        self.assertEqual(self.action("fetch"), "OK")
        self.assertFalse((self.folder / "from-peer").exists())
        self.assertEqual(git.status(self.folder)["state"], "diverged")
        self.assertEqual(git.status(self.folder)["ahead"], "↑0 ↓1")
        self.assertEqual(self.action("pull"), "OK")
        self.assertEqual((self.folder / "from-peer").read_text(), "1")
        advance(2)
        self.local(self.folder, "commit", "--allow-empty", "-m", "diverged")
        head = self.local(self.folder, "rev-parse", "HEAD")
        self.assertNotEqual(self.action("pull"), "OK")
        self.assertEqual(self.local(self.folder, "rev-parse", "HEAD"), head)
        self.assertEqual((self.folder / "from-peer").read_text(), "1")


if __name__ == "__main__":
    unittest.main()
