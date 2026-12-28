"""Application commands shared by the OWL app and the home widget."""
import json
import os
import sqlite3
import subprocess
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path

import agents_backend as agents
import omaprojects as app
import git_projects as git


@contextmanager
def store():
    path = Path.home() / ".local/state/omalauncher-projects"
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(path / "preferences.sqlite")
    try:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS prefs (key TEXT PRIMARY KEY, value TEXT)")
            yield db
    finally:
        db.close()


def read(db, key):
    row = db.execute("SELECT value FROM prefs WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else {}


def settings():
    with store() as db:
        return read(db, "settings")


def folder_for(path):
    folder = Path(path)
    if (folder.parent != app.ROOT or folder.name.startswith(".") or folder.is_symlink()
            or not folder.is_dir() or (folder / ".git").is_symlink()
            or (folder / "AGENTS.md").is_symlink()
            or ((folder / "AGENTS.md").exists() and not (folder / "AGENTS.md").is_file())
            or not ((folder / "AGENTS.md").is_file() or (folder / ".git").exists())):
        raise ValueError("project")
    return folder


def listing():
    rows = app.projects()
    with store() as db:
        fallback = read(db, "settings").get("agent", "")
        for row in rows:
            meta = read(db, row["path"])
            row.update(pinned=False, archived=False, agent="", defaultAgent=fallback)
            row.update(meta)
    return sorted(rows, key=lambda x: not x["pinned"])


def public_key():
    import re
    key = git.ssh_key()
    if not key or key not in git.ssh_keys():
        return ""
    pub = Path.home() / ".ssh" / (key + ".pub")
    if pub.is_symlink() or not pub.is_file() or pub.stat().st_size > 16384:
        return ""
    parts = pub.read_text(errors="replace").strip().split()
    if len(parts) < 2 or not parts[0].startswith(("ssh-", "ecdsa-", "sk-")):
        return ""
    if not re.fullmatch(r"[a-zA-Z0-9+/]+=*", parts[1]):
        return ""
    return " ".join(parts[:2])


def resolve(path, system="", installed=None):
    """Resolve local preferences against the current launcher snapshot."""
    with store() as db:
        pref = read(db, str(folder_for(path))).get("agent") if path else None
        name = pref or read(db, "settings").get("agent") or system
    if installed is not None and name not in installed:
        raise ValueError("Selected agent is not installed")
    return name


def system_bin():
    try:
        return (Path.home() / ".config/omalauncher/agent").read_text().strip()
    except OSError:
        return ""


def view(path, ru=True, system=""):

    cfg = settings()
    agent = cfg.get("agent", "")
    if not path:
        return dict(agent=agent, publicKey=public_key(), keys=git.ssh_keys(), key=git.ssh_key(),
                    template=cfg.get("ru" if ru else "en", app.GUIDE if ru else app.EN_GUIDE))
    folder = folder_for(path)
    agent = resolve(path, system or system_bin())
    result = dict(path=str(folder), agent=agent, sessions=agents.history(folder, agent)[:60],
                  canResume=agent == "codex" or agent in agents.CONTINUE,
                  hasPicker=agent in agents.PICKER)
    if (folder / ".git").exists():
        result.update(git=git.details(folder))
        for field in ("name", "email"):
            result[field] = git.git(folder, "config", "--get", "user."+field, check=False).stdout.strip()
    return result


def change(op, path, arg="", extra="", ru=True):
    fail = "Проверьте проект и введённые данные." if ru else "Check project and input."
    try:
        if op == "ssh":
            return git.set_ssh_key(arg, ru)
        global_op = op == "template" or (op == "agent" and not path)
        key = "settings" if global_op else str(folder_for(path))
        if op == "identity":
            if not (Path(key) / ".git").exists() or not all(
                    v.strip() and v.isprintable() and len(v) < 200 for v in (arg, extra)) or "@" not in extra:
                return fail
            for field, value in (("name", arg), ("email", extra)):
                git.git(Path(key), "config", "--local", "--", "user."+field, value.strip())
            return "OK"
        if op in ("fetch", "pull", "push", "commit", "create", "switch"):
            if not (Path(key) / ".git").exists():
                return fail
            files = json.loads(extra) if op == "commit" else []
            if not isinstance(files, list) or not all(isinstance(s, str) for s in files):
                return fail
            return git.action(Path(key), op, arg, files, ru)
        with store() as db:
            db.execute("BEGIN IMMEDIATE")
            meta = read(db, key)
            if op == "edit":
                if not arg.strip() or len(arg) > 80 or not arg.isprintable() or len(extra) > 4000:
                    return fail
                meta.update(name=arg.strip(), desc=extra.strip())
            elif op in ("pin", "archive"):
                field = "pinned" if op == "pin" else "archived"
                meta[field] = not meta.get(field, False)
            elif op == "agent":
                installed = json.loads(extra) if extra else None
                if installed is not None and not isinstance(installed, list):
                    return fail
                if arg:
                    if not agents.valid_bin(arg, installed or ()) or (installed is not None and arg not in installed):
                        return fail
                    meta["agent"] = arg
                else:
                    meta.pop("agent", None)
            elif op == "template":
                lang = "ru" if ru else "en"
                if len(arg) > 16000:
                    return fail
                if arg.strip():
                    meta[lang] = "\n" + arg.strip() + "\n"
                else:
                    meta.pop(lang, None)
            else:
                return fail
            db.execute("INSERT OR REPLACE INTO prefs VALUES (?,?)", (key, json.dumps(meta)))
        return "OK"
    except (OSError, sqlite3.Error, ValueError, subprocess.SubprocessError):
        return fail


def launch_job(args):
    token = uuid.uuid4().hex
    cache = Path.home() / ".cache"
    cache.mkdir(exist_ok=True)
    subprocess.Popen([sys.executable, __file__, "worker", token, *args], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return token


def main(cmd, *args):
    if cmd == "list":
        print(json.dumps(listing(), ensure_ascii=False))
    elif cmd == "view":
        print(json.dumps(view(args[1], args[0] == "ru", args[2] if len(args) > 2 else ""), ensure_ascii=False))
    elif cmd == "change":
        print(change(*args[1:], ru=args[0] == "ru"))
    elif cmd == "job":
        print(launch_job(args))
    elif cmd == "worker":
        token = uuid.UUID(args[0]).hex
        result = change(*args[2:], ru=args[1] == "ru")
        dest = Path.home() / ".cache/omalauncher-projects-git.json"
        tmp = dest.with_name(".git-" + token)
        tmp.write_text(json.dumps(dict(token=token, message=result)), encoding="utf-8")
        tmp.replace(dest)
    elif cmd == "agent":
        lang, path, action, sid, task, *snapshot = args
        folder = folder_for(path)
        installed = None
        system = system_bin()
        if snapshot:
            system, raw, expected = snapshot
            installed = json.loads(raw)
            if not isinstance(installed, list) or not all(isinstance(n, str) for n in installed):
                raise SystemExit("Invalid launcher data")
        try:
            name = resolve(folder, system, installed)
            if snapshot and expected != name:
                raise ValueError("Stale selection")
        except ValueError:
            raise SystemExit("Обновите выбор агента." if lang == "ru" else "Refresh agent selection.") from None
        if not name:
            raise SystemExit("Выберите агента в Omalauncher." if lang == "ru" else "Choose an agent in Omalauncher.")
        if action == "quick":
            action = "last"
            if name in agents.CONTINUE:
                with store() as db:
                    seen = read(db, "launched:" + str(folder))
                if not seen.get(name):
                    action = "new"
        if name in agents.CONTINUE and action != "last":
            with store() as db:
                db.execute("BEGIN IMMEDIATE")
                key = "launched:" + str(folder)
                seen = read(db, key)
                seen[name] = True
                db.execute("INSERT OR REPLACE INTO prefs VALUES (?,?)", (key, json.dumps(seen)))
        agents.launch(folder, lang == "ru", name, action, sid, task, installed or ())
    elif cmd == "keygen":
        ssh = Path.home() / ".ssh"
        ssh.mkdir(exist_ok=True, mode=0o700)
        key = ssh / "id_ed25519_projects"
        if os.path.lexists(key) or os.path.lexists(str(key) + ".pub"):
            key = ssh / ("id_ed25519_projects_" + uuid.uuid4().hex[:8])
        os.execvp("ssh-keygen", ["ssh-keygen", "-t", "ed25519", "-f", str(key)])
    elif cmd == "guide":
        folder = folder_for(args[0])
        guide = folder / "AGENTS.md"
        if not guide.exists():
            with guide.open("x", encoding="utf-8") as f:
                f.write("# " + folder.name + "\n" + settings().get(args[1], app.GUIDE if args[1] == "ru" else app.EN_GUIDE))
        os.execvp("omarchy-edit", ["omarchy-edit", str(guide)])


if __name__ == "__main__":
    main(*sys.argv[1:])
