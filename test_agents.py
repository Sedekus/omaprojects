"""Offline agent integration checks with simulated launcher snapshots."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from contextlib import chdir
from unittest.mock import patch

import manager
import omaprojects as projects
import agents_backend as agents
from build_release import build, HERE


class AgentTests(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, HOME=str(home), CODEX_HOME=str(home / ".codex"),
                                     CODEX_SQLITE_HOME=str(home / ".codex")))
        self.enterContext(patch.object(projects, "ROOT", home / "Projects"))
        projects.create("One", "")
        projects.create("Two", "")
        self.one = str(projects.ROOT / "One")
        self.two = str(projects.ROOT / "Two")
        self.bins = json.dumps(["codex", "pi", "claude", "hermes", "other-agent"])

    def choose(self, path, agent):
        self.assertEqual(manager.change("agent", path, agent, self.bins), "OK")

    def test_precedence_and_reset(self):
        self.assertEqual(manager.resolve(self.one, "claude"), "claude")
        self.choose("", "pi")
        self.choose(self.one, "hermes")
        self.assertEqual(manager.resolve(self.one, "claude"), "hermes")
        self.assertEqual(manager.resolve(self.two, "claude"), "pi")
        self.assertEqual(manager.view(self.one, False, "pi")["sessions"], [])
        self.assertFalse(manager.view(self.one)["canResume"])
        self.assertTrue(manager.view(self.two)["hasPicker"])
        self.choose(self.one, "")
        self.assertEqual(manager.resolve(self.one, "claude"), "pi")
        self.choose("", "")
        self.assertEqual(manager.resolve(self.one, "claude"), "claude")
        self.assertEqual(manager.resolve(self.one, "hermes"), "hermes")

    def test_agent_disappeared_or_selection_stale(self):
        self.choose(self.one, "claude")
        with patch.object(agents, "launch") as launch:
            for bins, expected in [('["pi"]', "claude"), (self.bins, "pi"), ("[]", "")]:
                with self.assertRaises(SystemExit):
                    manager.main("agent", "en", self.one, "quick", "", "", "pi", bins, expected)
            launch.assert_not_called()

    def test_prompt_formats(self):
        task = "quote ' $(test) $HOME"
        for name in agents.AGENTS:
            args = agents.command(self.one, True, name, "tests", task=task)
            self.assertEqual(args[0], name)
            self.assertIn("Read AGENTS.md", args[-1])
            self.assertIn(task, args[-1])
            self.assertNotIn("--yolo", args)
        self.assertEqual(agents.prompt_args("opencode","task"), ["opencode","--prompt","task"])
        self.assertEqual(agents.prompt_args("hermes","task"), ["hermes","chat","--query=task"])
        for name in agents.CONTINUE:
            self.assertEqual(agents.command(self.one, True, name), [name, "--continue"])
        for name in agents.PICKER:
            self.assertEqual(agents.command(self.one, False, name, "history"), [name, "--resume"])

    def test_native_quick_in_project(self):
        with chdir(Path.home()), patch.object(os, "execvp") as execute:
            for index in range(2):
                manager.main("agent", "ru", self.one, "quick", "", "", "claude", self.bins, "claude")
                self.assertEqual(os.getcwd(), self.one)
                args = execute.call_args.args[1]
                self.assertEqual(args[0], "claude")
                self.assertIn("--continue" if index else "Read AGENTS.md", args[-1])
            manager.main("agent", "ru", self.two, "quick", "", "", "claude", self.bins, "claude")
            self.assertIn("Read AGENTS.md", execute.call_args.args[1][-1])

    def test_dynamic_bin(self):
        self.choose(self.one,"other-agent")
        with chdir(Path.home()), patch.object(os, "execvp") as execute:
            manager.main("agent","en",self.one,"quick","","","pi",self.bins,"other-agent")
            self.assertEqual(execute.call_args.args[0],"other-agent")
        for value in ("-agent","../a","a;echo","bin arg"):
            self.assertNotEqual(manager.change("agent",self.one,value,json.dumps([value])),"OK")
        self.assertNotEqual(manager.change("agent",self.one,"grok",self.bins),"OK")

    def test_distribution(self):
        for name, source in build().items():
            self.assertIn('license: "MIT"', source)
            self.assertIn("// Copyright (c) 2026 omaprojects contributors", source)
            self.assertIn("source registry = android.agents", source)
            self.assertIn("quick '' ''", source)
            self.assertEqual(source, (HERE/"dist"/name).read_text())
