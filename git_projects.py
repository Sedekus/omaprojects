"""Git operations for the omaprojects launcher. No network access during listing."""
import hashlib
import os
from pathlib import Path
import shlex
import tempfile
import re
import subprocess
from urllib.parse import urlsplit


def valid_url(value):
    if not value or len(value) > 2048 or any(c.isspace() or not c.isprintable() for c in value):
        return False
    if any(c in value for c in "?#\\"):
        return False
    if re.fullmatch(r"[a-zA-Z0-9_][\w.-]*@[\w][\w.-]*:[\w./~-]+", value):
        return True
    try:
        u = urlsplit(value)
        return bool(u.scheme in ("https", "ssh") and u.hostname and
                    re.fullmatch(r"[\w][\w.-]*", u.hostname) and
                    (u.port is None or u.port > 0) and u.password is None and
                    ("@" not in u.netloc or (u.scheme == "ssh" and
                     re.fullmatch(r"[\w][\w.-]*", u.username or ""))) and
                    u.path.strip("/"))
    except ValueError:
        return False


def ssh_keys():
    """Only enumerate key filenames, never load the contents of a private key."""
    ssh = Path.home() / ".ssh"
    try:
        return sorted(p.name for p in ssh.iterdir()
                      if p.is_file() and not p.is_symlink()
                      and not p.name.endswith(".pub") and not p.name.startswith(".")
                      and p.name.isprintable()
                      and (p.name.startswith("id_") or p.with_name(p.name + ".pub").is_file()))
    except OSError:
        return []


def _key_file():
    return Path.home() / ".config" / "omalauncher-projects" / "ssh-key"


def ssh_key():
    try:
        return _key_file().read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return ""


def set_ssh_key(name, ru=True):
    if name and (name not in ssh_keys() or name.strip() != name):
        return "Выберите существующий ключ из ~/.ssh." if ru else "Choose an existing key from ~/.ssh."
    path = _key_file()
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as f:
            f.write(name)
        os.replace(f.name, path)
        return "OK"
    except OSError:
        return "Не удалось сохранить выбор ключа." if ru else "Could not save your SSH key setting."


def git(folder, *args, timeout=4, check=True, index=None):
    ssh = "ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=15"
    key = ssh_key()
    if key:
        if key in ssh_keys():
            ssh += " -o IdentitiesOnly=yes -i " + shlex.quote(str(Path.home() / ".ssh" / key))
        else:
            ssh = "false"  # Never silently change identity if a configured key disappears.
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0",
               GIT_ALLOW_PROTOCOL="https:ssh",
               GIT_SSH_COMMAND=ssh, GIT_LITERAL_PATHSPECS="1")
    # Commands always address the project passed as cwd, regardless of the
    # terminal or hook environment the launcher happened to inherit.
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
                "GIT_OBJECT_DIRECTORY", "GIT_NAMESPACE", "GIT_ALTERNATE_OBJECT_DIRECTORIES"):
        env.pop(key, None)
    if index is not None:
        env["GIT_INDEX_FILE"] = str(index)
    # Respect local checks on explicit commits and pushes. Avoid hooks while
    # inspecting projects or checking out content obtained over the network.
    hooks = [] if args[0] == "hook" or args[:3] == ("-c", "remote.origin.mirror=false", "push") else ["-c", "core.hooksPath=/dev/null"]
    return subprocess.run(["git", *hooks, "-c", "core.fsmonitor=false", *args], cwd=folder, env=env,
                          stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          errors="replace", timeout=timeout, check=check)


def status(folder):
    info = dict(state="local", branch="", origin="", ahead="", upstream="")
    if not (folder / ".git").exists():
        return info
    try:
        report = git(folder, "status", "--porcelain=v2", "--branch", "--untracked-files=normal").stdout
        remote = git(folder, "config", "--get", "remote.origin.url", check=False).stdout.strip()
        info["origin"] = remote if valid_url(remote) else ("•••" if remote else "")
        info["state"] = "clean"
        for line in report.splitlines():
            if line.startswith("# branch.head "):
                info["branch"] = line.removeprefix("# branch.head ")
            elif line.startswith("# branch.upstream "):
                info["upstream"] = line.removeprefix("# branch.upstream ")
            elif line.startswith("# branch.ab "):
                a, b = line.split()[-2:]
                info["ahead"] = f"↑{a[1:]} ↓{b[1:]}"
                if a != "+0" or b != "-0":
                    info["state"] = "diverged"
            elif line.startswith("u "):
                info["state"] = "conflict"
            elif not line.startswith("#") and info["state"] != "conflict":
                info["state"] = "dirty"
        # A first push uses an explicit commit refspec and does not create
        # branch.*.merge. Compare against the same target as pull and push.
        if not info["upstream"] and info["origin"] and info["branch"] not in ("", "(detached)"):
            target = "origin/" + info["branch"]
            counts = git(folder, "rev-list", "--left-right", "--count",
                         "HEAD...refs/remotes/" + target, "--", check=False)
            if not counts.returncode:
                ahead, behind = counts.stdout.split()
                info.update(upstream=target, ahead=f"↑{ahead} ↓{behind}")
                if (ahead != "0" or behind != "0") and info["state"] == "clean":
                    info["state"] = "diverged"
    except (OSError, subprocess.SubprocessError):
        info["state"] = "error"
    return info


def connect(folder, url, ru):
    if url and not valid_url(url):
        return invalid_url(ru)
    if not (folder / ".git").exists():
        git(folder, "init", "-b", "main")
    if url:
        if "origin" in git(folder, "remote").stdout.splitlines():
            return "origin уже задан." if ru else "origin already exists."
        git(folder, "remote", "add", "origin", url)
    return "OK"


def invalid_url(ru):
    return ("Нужен адрес HTTPS или SSH без пароля и токена." if ru
            else "Use an HTTPS or SSH URL without a password or token.")


def clone(folder, url):
    git(folder.parent, "clone", "--", url, str(folder), timeout=600)


def _push_target(folder, info):
    """Bind the confirmation to a single destination, exact branch and commit."""
    target = git(folder, "remote", "get-url", "--push", "--all", "origin", check=False)
    urls = target.stdout.splitlines()
    if len(urls) != 1 or not valid_url(urls[0]):
        return
    info["pushUrl"] = urls[0]
    if info["head"] and info["branch"] and info["branch"] != "(detached)":
        values = (str(folder.resolve()), info["head"], info["branch"], urls[0])
        info["token"] = hashlib.sha256("\0".join(values).encode()).hexdigest()


def _changes(folder):
    # Represent a rename as deletion + addition so the selection is unambiguous.
    data = git(folder, "status", "--porcelain=v1", "--no-renames", "-z", "-uall").stdout
    return [dict(path=line[3:], code=line[:2].strip()) for line in data.split("\0") if line]


def details(folder):
    folder = Path(folder)
    info = dict(changes=[], history=[], branches=[], head="", pushUrl="", token="",
                moreChanges=False, moreBranches=False)
    if folder.is_symlink() or (folder / ".git").is_symlink():
        return dict(info, state="error", branch="", origin="", ahead="", upstream="")
    info.update(status(folder))
    if info["state"] in ("local", "error"):
        return info
    try:
        changes = _changes(folder)
        info["moreChanges"] = len(changes) > 200
        info["changes"] = changes[:200]
        names = git(folder, "for-each-ref", "--count=201", "--format=%(refname:lstrip=2)",
                    "refs/heads/").stdout.splitlines()
        info["moreBranches"] = len(names) > 200
        info["branches"] = names[:200]
        head = git(folder, "rev-parse", "--verify", "HEAD", check=False)
        if not head.returncode:
            info["head"] = head.stdout.strip()
            log = git(folder, "log", "-30", "--no-show-signature", "--format=%h%x00%as%x00%s").stdout
            for line in log.splitlines():
                parts = line.split("\0", 2)
                if len(parts) == 3:
                    info["history"].append(dict(hash=parts[0], date=parts[1], subject=parts[2][:250]))
        if info["origin"]:
            _push_target(folder, info)
    except (OSError, subprocess.SubprocessError):
        info["state"] = "error"
        info["token"] = ""
    return info


def _commit(folder, info, message, files, ru):
    if isinstance(files, str):
        files = files.splitlines()
    selected = list(dict.fromkeys(files))
    if not message.strip() or len(message) > 4000 or not selected:
        return ("Выберите файлы и введите сообщение до 4000 символов." if ru
                else "Select files and enter a message of up to 4000 characters.")
    allowed = {f["path"] for f in info["changes"]}
    if any(path not in allowed or not path.isprintable() or "\ufffd" in path for path in selected):
        return "Список изменился. Выберите файлы заново." if ru else "Changes differ. Reselect files."
    for role in ("GIT_AUTHOR_IDENT", "GIT_COMMITTER_IDENT"):
        if git(folder, "var", role, check=False).returncode:
            return ("Укажите имя и почту в разделе «Автор коммитов»." if ru
                    else "Set name and email under Commit author.")
    # Prepare the full current contents of selected paths in an isolated index.
    # This keeps unrelated staged changes out of the commit, even the first one.
    with tempfile.TemporaryDirectory() as temp:
        index = Path(temp) / "index"
        if info["head"]:
            git(folder, "read-tree", info["head"], index=index)
        git(folder, "add", "-A", "--", *selected, index=index, timeout=20)
        # Run the standard checks once, before the final path check. A formatter
        # can modify this temporary index, but cannot include an unselected path.
        msg = Path(temp) / "COMMIT_EDITMSG"
        msg.write_text(message.strip() + "\n", encoding="utf-8")
        for hook, params in (("pre-commit", ()), ("prepare-commit-msg", (str(msg), "message")),
                             ("commit-msg", (str(msg),))):
            check = git(folder, "hook", "run", "--ignore-missing", hook, "--", *params,
                        index=index, timeout=20, check=False)
            if check.returncode:
                return f"Коммит остановлен: {hook}" if ru else f"Commit stopped by {hook}"
        included = git(folder, "diff", "--cached", "--no-renames", "--name-only", "-z",
                       index=index).stdout.split("\0")
        if {path for path in included if path} != set(selected):
            return ("Набор изменений отличается. Обновите список." if ru
                    else "Changed paths differ. Refresh the list.")
        current = git(folder, "rev-parse", "--verify", "HEAD", check=False).stdout.strip()
        if info["head"] != current:
            return "HEAD изменился. Повторите выбор." if ru else "HEAD changed. Select again."
        git(folder, "commit", "-F", str(msg), index=index, timeout=20)
    try:
        git(folder, "reset", "-q", "HEAD", "--", *selected, timeout=20)
        git(folder, "hook", "run", "--ignore-missing", "post-commit", timeout=20, check=False)
    except (OSError, subprocess.SubprocessError):
        return ("Коммит создан, проверьте индекс командой git status." if ru
                else "Commit created. Check the index with git status.")
    return "OK"


def _in_progress(folder):
    for name in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply"):
        path = git(folder, "rev-parse", "--git-path", name).stdout.strip()
        if (folder / path).exists():
            return True
    return False


def action(folder, op, arg="", files=(), ru=True):
    """Return OK or a localized, credential-free error suitable for display."""
    folder = Path(folder).absolute()
    try:
        info = details(folder)
        if info["state"] in ("local", "error"):
            return "Проверьте репозиторий." if ru else "Check the repository."
        if op != "fetch" and (info["state"] == "conflict" or _in_progress(folder)):
            return ("Завершите текущую операцию Git в терминале." if ru
                    else "Finish the current Git operation in the terminal.")
        if op == "commit":
            return _commit(folder, info, arg, files, ru)
        if op in ("pull", "switch", "create") and info["changes"]:
            return ("Сначала сохраните изменения коммитом." if ru
                    else "Commit your changes first.")
        if op in ("create", "switch"):
            if (not arg or arg.startswith("-") or arg.startswith("@{") or
                    git(folder, "check-ref-format", "--branch", arg, check=False).returncode):
                return "Проверьте имя ветки." if ru else "Check the branch name."
            if not info["head"]:
                return "Сначала создайте первый коммит." if ru else "Make a first commit."
            if op == "create":
                git(folder, "switch", "-c", arg, timeout=20)
            else:
                git(folder, "switch", "--no-guess", "--", arg, timeout=20)
            return "OK"
        if op not in ("fetch", "pull", "push"):
            return "Неизвестная операция." if ru else "Unknown operation."
        branch = info["branch"]
        if op == "push":
            if not arg or arg != info["token"]:
                return ("Подтвердите текущую ветку, коммит и адрес заново." if ru
                        else "Confirm the current branch, commit and URL again.")
            ref = f'{info["head"]}:refs/heads/{branch}'
            git(folder, "-c", "remote.origin.mirror=false", "push", "--no-follow-tags",
                "--recurse-submodules=no", "origin", ref, timeout=600)
        else:
            remote = git(folder, "remote", "get-url", "--all", "origin", check=False).stdout.splitlines()
            if len(remote) != 1 or not valid_url(remote[0]):
                return invalid_url(ru)
            if op == "fetch":
                git(folder, "fetch", "--no-recurse-submodules", "origin", timeout=600)
            elif branch and branch != "(detached)":
                git(folder, "pull", "--ff-only", "--no-rebase", "--no-recurse-submodules",
                    "origin", "refs/heads/" + branch, timeout=600)
            else:
                return "Сначала выберите ветку." if ru else "Select a branch first."
        return "OK"
    except subprocess.TimeoutExpired:
        return "Git не ответил вовремя. Проверьте статус." if ru else "Git timed out. Check status."
    except (OSError, ValueError, subprocess.SubprocessError):
        if op in ("push", "pull", "fetch"):
            return ("Проверьте доступ к origin, ключ SSH, имя ветки и расхождение истории." if ru
                    else "Check origin access, SSH key, branch name and diverging history.")
        return ("Git не завершил операцию. Проверьте файлы и ветку." if ru
                else "Git could not finish. Check files and branch.")
