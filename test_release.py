"""Run each shipped bootstrap in a private, empty HOME."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import build_release


class ReleaseTests(unittest.TestCase):
    def test_project_refresh_intervals(self):
        files = build_release.build()
        for name, interval in (("omaprojects.owl", "1m"), ("omaprojects-widget.owl", "5m")):
            with self.subTest(name=name):
                self.assertIn(f'""") every {interval} json status', files[name])

    def test_isolated_bootstrap(self):
        for name, source in build_release.build().items():
            with self.subTest(name=name), tempfile.TemporaryDirectory() as home:
                root = Path(home)
                runenv = dict(HOME=home, PATH="/usr/bin:/bin", LANG="C.UTF-8")
                cmd = source.split('source data = cmd("""', 1)[1].split('""")', 1)[0]
                def run(*args):
                    return subprocess.check_output(args, cwd=home, env=runenv, text=True, timeout=15)
                def start():
                    return json.loads(run("bash", "-c", cmd))
                self.assertEqual(start(), [])
                runtime, = (root / ".local/share/omalauncher-projects").iterdir()
                self.assertEqual({f.name for f in runtime.glob("*.py")}, set(build_release.MODULES))
                def manager(*args):
                    return run("python", "-Es", str(runtime/"manager.py"), *args)
                self.assertEqual(json.loads(manager("view","ru",""))["keys"], [])
                self.assertEqual(json.loads(manager("view","ru",""))["agent"], "")
                self.assertFalse((root/".codex").exists())
                self.assertFalse((root/".ssh").exists())
                project = root/"Projects/Example"
                result = run("python","-Es",str(runtime/"omaprojects.py"),"--lang","ru",
                             "local","Example","Demo","")
                self.assertEqual(result.strip(),"OK")
                guide = (project/"AGENTS.md").read_text()
                self.assertTrue(guide.isascii())
                self.assertIn("Independent tests", guide)
                self.assertIn("Never push", guide)
                self.assertEqual(start()[0]["desc"], "Demo")
                self.assertEqual(json.loads(manager("view","en",str(project)))["sessions"], [])
                self.assertEqual(manager("change","ru","pin",str(project),"","").strip(),"OK")
                (runtime/"omaprojects.py").write_text("raise Exception()")
                self.assertTrue(start()[0]["pinned"])
                self.assertEqual((project/"AGENTS.md").read_text(), guide)
                self.assertEqual(source, (build_release.HERE/"dist"/name).read_text())

    def test_english_prompts(self):
        from agents_backend import command
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            (folder/"AGENTS.md").touch()
            for ru in (True, False):
                for action in ("new", "tests", "docs", "dev"):
                    prompt = command(folder, ru, action=action)[1]
                    self.assertTrue(prompt.isascii())
                    self.assertIn("AGENTS.md", prompt)
                    self.assertIn("Russian" if ru else "English", prompt)

    def test_whitelist(self):
        for source in build_release.build().values():
            self.assertNotRegex(source, r"/root/|/sdcard/|/mnt/data/|Projects/omaprojects|BEGIN [\w ]*PRIVATE KEY|gh[pousr]_[A-Za-z0-9]{20,}|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-")
            self.assertNotIn("https://github.com/", source)
