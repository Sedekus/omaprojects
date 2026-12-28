import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import omaprojects as app
import git_projects as vcs


class ProjectTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name)
        self.root = home / "Projects"
        self.root.mkdir()
        self.enterContext(patch.object(app, "ROOT", self.root))
        self.enterContext(patch.dict(os.environ, HOME=str(home), GIT_CONFIG_NOSYSTEM="1",
                                     GIT_CONFIG_GLOBAL=os.devnull))
        self.url = "https://example.invalid/team/demo.git"

    def git(self, folder, *args, check=True):
        return subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                               *args], cwd=folder, capture_output=True, check=check)

    def test_existing(self):
        name = "Тест ' 1"
        self.assertEqual(app.create(name, "A"), "OK")
        folder = self.root / name
        self.assertEqual(vcs.status(folder)["state"], "local")
        self.assertEqual(app.operate("connect", name, "", self.url, True), "OK")
        self.assertEqual(vcs.status(folder)["origin"], self.url)
        self.assertNotEqual(app.operate("connect", name, "", "git@host:q/p.git", True), "OK")
        self.assertEqual(vcs.status(folder)["origin"], self.url)
        self.assertNotEqual(app.create(name, "B"), "OK")
        self.assertEqual(app.projects()[0]["desc"], "A")

    def test_status(self):
        self.assertEqual(app.create("demo", "", False, "init"), "OK")
        d = self.root / "demo"
        self.assertEqual(vcs.status(d)["state"], "dirty")
        self.git(d, "add", ".")
        self.git(d, "commit", "-m", "base")
        self.assertEqual(vcs.status(d)["state"], "clean")
        self.git(d, "switch", "-c", "other")
        for branch in ["other", "main"]:
            self.git(d, "switch", branch)
            (d / "AGENTS.md").write_text(branch)
            self.git(d, "commit", "-am", branch)
        self.assertNotEqual(self.git(d, "merge", "other", check=False).returncode, 0)
        self.assertEqual(vcs.status(d)["state"], "conflict")

    def test_clone(self):
        origin = self.root.parent / "origin"
        origin.mkdir()
        self.git(origin, "init", "-b", "main")
        (origin / "AGENTS.md").write_text("Original")
        self.git(origin, "add", ".")
        self.git(origin, "commit", "-m", "base")
        # Only the test transport is local. Exercise clone and checkout using real Git.
        original = subprocess.run
        def local(cmd, **kwargs):
            if "clone" in cmd:
                cmd[cmd.index(self.url)] = str(origin)
                kwargs["env"]["GIT_ALLOW_PROTOCOL"] = "file"
            return original(cmd, **kwargs)
        with patch.object(subprocess, "run", local):
            self.assertEqual(app.operate("clone", "", "Note", self.url, True), "OK")
            d = self.root / "demo"
            self.assertEqual((d / "AGENTS.md").read_text(), "Original")
            self.assertEqual(app.projects()[0]["desc"], "Note")
            self.assertEqual(vcs.status(d)["state"], "clean")
            (d / "README").write_text("new")
            self.git(d, "add", ".")
            self.git(d, "commit", "-m", "next")
            self.assertEqual(vcs.status(d)["state"], "diverged")
            self.assertEqual(vcs.status(d)["ahead"], "↑1 ↓0")
            self.git(origin, "rm", "AGENTS.md")
            self.git(origin, "commit", "-m", "remove")
            self.assertEqual(app.operate("clone", "copy", "", self.url, False), "OK")
            self.assertIn("Never push", (self.root / "copy/AGENTS.md").read_text())

    def test_validation(self):
        for url in ["file:///tmp/x", "https://token@host/repo", "-u", "ssh://x:y@host/r", "git@host:bad name"]:
            self.assertFalse(vcs.valid_url(url))
            self.assertNotEqual(app.operate("clone", "invalid", "", url, False), "OK")
        self.assertTrue(vcs.valid_url("git@host:team/repo.git"))
        self.assertTrue(vcs.valid_url("ssh://git@host:22/team/repo.git"))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_worker(self):
        token = subprocess.check_output([sys.executable, app.__file__, "--clone", "en", "", "", "invalid"], text=True).strip()
        result = self.root.parent / ".cache/omalauncher-projects-clone.json"
        for _ in range(100):
            if result.exists():
                break
            time.sleep(.05)
        job = json.loads(result.read_text())
        self.assertEqual(job["token"], token)
        self.assertIn("HTTPS", job["message"])

    def test_commit_and_push_respect_local_checks(self):
        d = self.root / "demo"
        self.assertEqual(app.create("demo", "", False, "init"), "OK")
        self.git(d, "config", "user.name", "Test")
        self.git(d, "config", "user.email", "test@example.invalid")
        checks = d / ".git/hooks"
        checks.mkdir(exist_ok=True)
        hook = checks / "pre-commit"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o700)
        self.assertNotEqual(vcs.action(d, "commit", "blocked", ["AGENTS.md"]), "OK")
        self.assertEqual(vcs.details(d)["head"], "")
        with patch.object(subprocess, "run") as process:
            vcs.git(d, "-c", "remote.origin.mirror=false", "push", "--no-follow-tags", "origin", "HEAD")
            self.assertNotIn("core.hooksPath=/dev/null", process.call_args.args[0])

    def test_hook_cannot_expand_selection(self):
        d = self.root / "demo"
        self.assertEqual(app.create("demo", "", False, "init"), "OK")
        self.git(d, "config", "user.name", "Test")
        self.git(d, "config", "user.email", "test@example.invalid")
        checks = d / ".git/hooks"
        checks.mkdir(exist_ok=True)
        for name in ("pre-commit", "prepare-commit-msg", "commit-msg"):
            hook = checks / name
            hook.write_text("#!/bin/sh\necho generated > generated.txt\ngit add generated.txt\n")
            hook.chmod(0o700)
            result = vcs.action(d, "commit", "example", ["AGENTS.md"], False)
            self.assertIn("paths differ", result)
            self.assertFalse(vcs.details(d)["head"])
            self.assertFalse(self.git(d, "ls-files").stdout)
            hook.unlink()
        self.assertEqual(vcs.action(d, "commit", "ok", ["AGENTS.md"]), "OK")
        self.assertEqual(self.git(d, "ls-files").stdout.strip(), b'AGENTS.md')
