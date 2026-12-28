"""Project-scoped Codex sessions and Omalauncher agent launches."""

from contextlib import closing
from datetime import datetime
import fcntl
import os
import re
import subprocess
from pathlib import Path
import sqlite3
import sys
from uuid import UUID


def _busy(home, session_id):
    """Probe Codex's advisory writer lock. Stale lock files alone are harmless."""
    lock = home / "thread-writer-locks" / (session_id + ".lock")
    try:
        with lock.open("rb") as stream:
            fcntl.flock(stream, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except FileNotFoundError:
        return False
    except BlockingIOError:
        return True
    return False


def _sessions(folder):
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    state = Path(os.environ.get("CODEX_SQLITE_HOME") or home)
    indexes = [p for p in state.glob("state_*.sqlite") if p.stem[6:].isdigit()]
    if not indexes:
        return
    index = max(indexes, key=lambda p: int(p.stem[6:]))
    # An explicitly linked first session can outlive a project directory rename.
    initial = None
    state_dir = Path.home() / ".local/state/omalauncher-projects"
    ref = state_dir / "initial-session"
    target = state_dir / "initial-project"
    if ref.is_file() and target.is_file() and target.read_text().strip() == str(folder):
        initial = ref.read_text().strip()
    with closing(sqlite3.connect(index.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        fields = {r[1] for r in db.execute("PRAGMA table_info(threads)")}
        # Select only static columns available in this local Codex schema.
        times = [c for c in ("recency_at_ms", "updated_at_ms") if c in fields]
        time_expr = "COALESCE(" + ", ".join(times + ["updated_at * 1000", "0"]) + ")"
        title_expr = "COALESCE(" + ", ".join(
            [f"NULLIF({c}, '')" for c in ("name", "title") if c in fields] + ["id", "''"]
        ) + ")"
        rows = db.execute(f"""
            SELECT id, rollout_path, substr({title_expr}, 1, 150), {time_expr} AS recent
            FROM threads WHERE archived = 0 AND source = 'cli'
              AND (cwd = ? OR id = ?)
            ORDER BY recent DESC, updated_at DESC
        """, (str(folder), initial))
        for raw_id, path, title, millis in rows:
            try:
                tid = str(UUID(raw_id))
                if not path or not Path(path).is_file():
                    continue
                date = datetime.fromtimestamp(millis / 1000).strftime("%Y-%m-%d %H:%M")
            except (TypeError, ValueError, AttributeError, OSError, OverflowError):
                continue
            yield dict(id=tid, title=" ".join(title.split()) or tid,
                       date=date, busy=_busy(home, tid))


def history(folder, agent="codex"):
    """Read only index metadata. Pi provides its own picker via --resume."""
    if agent != "codex":
        return []
    try:
        with closing(_sessions(Path(folder))) as rows:
            result = []
            for row in rows:
                result.append(row)
                if len(result) >= 500:
                    break
            return result
    except (OSError, sqlite3.Error):
        return []


_TASKS = {
    "new": "Summarize the project goal briefly and ask what to work on. Wait for a task before changing anything.",
    "dev": "Implement the requested behavior using existing project conventions. Verify it and report any gaps. Ask for the task first if none is provided.",
    "tests": "Independently verify the requested behavior. Cover normal, boundary and failure cases in isolated fixtures. Edit only tests. Report commands, results and reproducible failures.",
    "docs": "Check the actual implementation and update only the relevant documentation. Include prerequisites, a verified usage example and limitations.",
}


# Omalauncher linux/Agents.kt defines the prompt conventions. Use argv, never
# eval the launcher command string, and keep the CLI's own permission settings.
AGENTS = frozenset("claude opencode codex grok copilot crush cursor-agent agy pi hermes omp ori muse kimi qwen mcode kiro-cli kilo devin amp commandcode".split())
CONTINUE = frozenset(("claude", "pi", "kimi", "qwen", "omp"))
PICKER = frozenset(("claude", "pi", "qwen", "omp"))


def valid_bin(name, installed=()):
    return bool(isinstance(name, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.+-]{0,79}", name)
                and (name in AGENTS or name in installed))


def prompt_args(agent, prompt):
    prefixes = {
        "opencode": ["--prompt"], "copilot": ["-i"], "agy": ["-i"],
        "ori": ["code", "--interactive", "--prompt"], "kimi": ["--prompt"],
        "kiro-cli": ["chat", "--"], "mcode": ["--"], "devin": ["--"],
        "commandcode": ["--"],
    }
    if agent == "hermes":
        return [agent, "chat", "--query=" + prompt]
    if agent == "qwen":
        return [agent, "--prompt-interactive=" + prompt]
    if agent == "kilo":
        return [agent, "--prompt=" + prompt]
    return [agent, *prefixes.get(agent, ()), prompt]


def command(folder, ru, agent="codex", action="last", session_id="", task="", installed=()):
    """Build argv without shell interpolation. Explicit resumes never cross projects."""
    folder = Path(folder)
    if not valid_bin(agent, installed):
        raise ValueError("Неизвестный агент." if ru else "Unknown agent.")
    if action == "history":
        if agent in PICKER:
            return [agent, "--resume"]
        if agent == "codex":
            return [agent, "resume"]
        raise ValueError("No project session picker")
    if action == "last" and agent in CONTINUE:
        return [agent, "--continue"]
    if action == "last" and agent != "codex":
        action = "new"
    if action in ("last", "resume") and agent == "codex":
        try:
            with closing(_sessions(folder)) as rows:
                selected = next((r for r in rows if action == "last" or r["id"] == session_id), None)
        except (OSError, sqlite3.Error) as exc:
            if action == "last":
                return ["codex", "resume", "--last"]
            raise ValueError("История недоступна." if ru else "History unavailable.") from exc
        if selected:
            if selected["busy"]:
                raise BlockingIOError("Диалог уже открыт в другом окне." if ru else "Chat already open in another window.")
            return ["codex", "resume", selected["id"], "-C", str(folder)]
        if action == "resume":
            raise ValueError("Диалог не найден в проекте." if ru else "Chat not found in this project.")
        action = "new"
    if action not in _TASKS:
        raise ValueError("Неизвестное действие." if ru else "Unknown action.")
    start = ("Read AGENTS.md in this directory. " if (folder / "AGENTS.md").is_file()
             else "Review the project structure and README if available. ")
    language = "Russian" if ru else "English"
    prompt = start + f"Reply in the user's language, defaulting to {language}. " + _TASKS[action]
    if (folder / ".git").exists():
        prompt += " Check git status before editing. Preserve existing work. Never push without explicit permission."
    if task.strip():
        prompt += "\n\nUser task\n" + task.strip()
    return prompt_args(agent, prompt)


def launch(folder, ru, agent="codex", action="last", session_id="", task="", installed=()):
    """Run in the selected project, offering a retry instead of overwriting locked sessions."""
    folder = Path(folder).absolute()
    guide = folder / "AGENTS.md"
    repo = folder / ".git"
    if (folder.is_symlink() or not folder.is_dir() or guide.is_symlink() or repo.is_symlink()
            or (guide.exists() and not guide.is_file())
            or not (guide.is_file() or repo.is_dir() or repo.is_file())):
        raise ValueError("Проверьте папку и AGENTS.md." if ru else "Check the folder and AGENTS.md.")
    os.chdir(folder)
    while True:
        try:
            argv = command(folder, ru, agent, action, session_id, task, installed)
            break
        except BlockingIOError as exc:
            if not sys.stdin.isatty():
                raise
            print(exc)
            print("В другом окне выйдите через /exit для продолжения здесь." if ru
                  else "Use /exit in the other window to resume here.")
            try:
                key = input("Enter — повторить, N — новый диалог, Q — выйти: " if ru
                            else "Enter to retry, N for new chat, Q to exit: ").strip().lower()
            except EOFError:
                return
            if key in ("q", "й"):
                return
            if key in ("n", "т"):
                action, session_id = "new", ""
    try:
        if agent == "amp":
            # Amp reads its initial message from stdin.
            raise SystemExit(subprocess.run(["amp"], input=argv[-1] + "\n", text=True).returncode)
        if agent == "kimi" and argv[1] == "--prompt":
            rc = subprocess.run(argv).returncode
            if rc:
                raise SystemExit(rc)
            argv = ["kimi", "--continue"]
        os.execvp(argv[0], argv)
    except FileNotFoundError:
        raise SystemExit(f"Установите {agent}." if ru else f"Install {agent} first.") from None
