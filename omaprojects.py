import json
import sqlite3
import subprocess
import tempfile
import git_projects as vcs
import os
import sys
from pathlib import Path

ROOT = Path.home() / "Projects"
GUIDE = """
## Working agreement

- Reply in the user's language. Treat the project description as context. If there is no task, ask what to do before making changes.
- Read the relevant README, local instructions and nearby code. Identify the expected outcome and how to verify it. Ask about ambiguity only when it affects the result.
- Keep changes focused. Follow existing patterns and avoid unnecessary dependencies. Preserve unrelated work and keep secrets, local paths and private data out of logs, fixtures and commits.
- In Git repositories, inspect status and relevant diffs first. Preserve staged changes. Never push, publish or discard work without explicit approval.
- Test the changed behavior and at least one failure case. Use isolated fixtures for writes and network tests. Run relevant project checks, review the final diff and update documentation when behavior changes.
- Report what changed, the checks actually run and any remaining limitations. Distinguish simulated checks from live verification.

## Delegation

When the user requests delegation, use the agent's native delegation tools. For Codex, call spawn_agent if available with a concrete task, working directory, allowed files and acceptance criteria. Replace the placeholders below.

- Development: spawn_agent(task_name="dev", message="In <directory>, implement <behavior> in <files>. Verify <criteria>. Leave tests and docs to their owners.")
- Independent tests: spawn_agent(task_name="tests", message="In <directory>, verify <behavior> independently, including failure and regression cases. Edit only <test files>. Report commands, results and reproducible failures.")
- Documentation: spawn_agent(task_name="docs", message="In <directory>, check the implemented behavior and update <docs> with usage, prerequisites and limitations. Edit only those files.")

Parallelize independent work with separate file ownership. Wait for implementation before final verification. Use wait_agent when available, review the combined changes and rerun checks. If delegation is unavailable, perform the steps directly and say which checks were independent.
"""

EN_GUIDE = GUIDE


def create(name, description, ru=True, mode="local", url=""):
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    url = url.strip()
    if mode == "clone":
        if not vcs.valid_url(url):
            return vcs.invalid_url(ru)
        if not name.strip():
            name = url.rstrip("/").rsplit("/", 1)[-1].rsplit(":", 1)[-1].removesuffix(".git")
    name, description = name.strip(), description.strip()
    if not name or name.startswith(".") or "/" in name or not name.isprintable():
        return "Введите название без / и точки в начале." if ru else "Enter a name without slashes or a leading dot."
    if len(name.encode()) > 240 or len(name) > 80:
        return "Сократите название до 80 символов." if ru else "Use up to 80 characters for the project name."
    if len(description) > 4000:
        return "Сократите описание до 4000 символов." if ru else "Use up to 4000 characters for the description."
    folder = ROOT / name
    duplicate = "Папка с таким названием уже есть." if ru else "This folder already exists."
    if os.path.lexists(folder):
        return duplicate
    with tempfile.TemporaryDirectory(dir=ROOT, prefix=".new-") as temp:
        stage = Path(temp) / "project"
        stage.mkdir(mode=0o700)
        if mode == "clone":
            vcs.clone(stage, url)
        elif mode == "init":
            error = vcs.connect(stage, url, ru)
            if error != "OK":
                return error
        guide = stage / "AGENTS.md"
        if guide.is_symlink() or (guide.exists() and not guide.is_file()):
            return "Некорректный файл AGENTS.md." if ru else "Invalid AGENTS.md file."
        if not guide.exists():
            body = "# " + name + "\n"
            if description:
                body += "\n## Description\n\n" + description + "\n"
            from manager import settings
            template = settings().get("ru" if ru else "en", GUIDE if ru else EN_GUIDE)
            guide.write_text(body + template, encoding="utf-8")
        elif description:
            (stage / ".git" / "projects-description").write_text(description, encoding="utf-8")
        if os.path.lexists(folder):
            return duplicate
        stage.rename(folder)
    return "OK"


def projects():
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    rows = []
    for folder in ROOT.iterdir():
        guide = folder / "AGENTS.md"
        if guide.exists() and not guide.is_file():
            continue
        if folder.name.startswith(".") or folder.is_symlink() or not folder.is_dir() or guide.is_symlink() or (folder / ".git").is_symlink() or not (guide.is_file() or (folder / ".git").exists()):
            continue
        try:
            body = ""
            if guide.is_file():
                with guide.open(encoding="utf-8", errors="replace") as f:
                    body = f.read(5000)
            desc = body.replace("\n## Description\n", "\n## Описание\n", 1).partition("\n## Описание\n")[2].split("\n## ")[0].strip()
            note = folder / ".git" / "projects-description"
            if note.is_file() and not note.is_symlink():
                desc = note.read_text(encoding="utf-8", errors="replace").strip()
            rows.append(dict(git=vcs.status(folder), name=folder.name, path=str(folder), desc=desc[:4000], modified=folder.stat().st_mtime))
        except OSError:
            continue
    return sorted(rows, key=lambda row: -row["modified"])

def last_session(folder):
    import agents_backend
    history = agents_backend.history(folder)
    return history[0]["id"] if history else None


def agent_command(folder, ru):
    import agents_backend
    from manager import resolve, system_bin
    return agents_backend.command(folder, ru, resolve(folder, system_bin()))


def operate(mode, name, description, url, ru):
    try:
        if mode == "connect":
            from manager import folder_for
            folder = folder_for(ROOT / name)
            return vcs.connect(folder, url.strip(), ru)
        return create(name, description, ru, mode, url)
    except subprocess.TimeoutExpired:
        return "Git не ответил вовремя." if ru else "Git timed out."
    except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError):
        return ("Ошибка Git или файловой системы. Проверьте адрес, доступ к папке и авторизацию. Для SSH нужен известный хост и ключ."
                if ru else "Git or file error. Check the URL, folder access and credentials. SSH requires a known host and key.")


def start_clone(args):
    # A launcher run() is limited to 30 seconds. Let a separate process finish the clone.
    import uuid
    token = uuid.uuid4().hex
    (Path.home() / ".cache").mkdir(exist_ok=True)
    subprocess.Popen([sys.executable, __file__, "--worker", token, *args],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)
    return token


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        _, _, token, language, name, description, url = sys.argv
        import uuid
        token = uuid.UUID(token).hex
        message = operate("clone", name, description, url, language == "ru")
        dest = Path.home() / ".cache" / "omalauncher-projects-clone.json"
        temp = dest.with_name(".clone-" + token)
        temp.write_text(json.dumps(dict(token=token, message=message)), encoding="utf-8")
        temp.replace(dest)
        sys.exit()
    if sys.argv[1:2] == ["--clone"]:
        print(start_clone(sys.argv[2:]))
        sys.exit()
    ru = True
    if len(sys.argv) >= 4 and sys.argv[1] == "--lang":
        ru = sys.argv[2] == "ru"
        del sys.argv[1:3]
    if len(sys.argv) == 5:
        print(operate(*sys.argv[1:], ru))
    elif len(sys.argv) == 2:
        from manager import main
        main("agent", "ru" if ru else "en", sys.argv[1], "last", "", "")
    elif len(sys.argv) == 1:
        print(json.dumps(projects(), ensure_ascii=False))
    else:
        try:
            print(create(*sys.argv[1:], ru=ru))
        except OSError:
            print("Не удалось создать проект. Проверьте доступ к ~/Projects." if ru else "Could not create project. Check access to ~/Projects.")
