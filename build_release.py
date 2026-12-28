"""Reproducible, allowlisted OWL release. Never traverse the user's project tree."""
import hashlib
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
MODULES = ("agents_backend.py", "git_projects.py", "manager.py", "omaprojects.py")
FILES = ("omaprojects.owl", "omaprojects-widget.owl")
VERSION = "1.2.1"

# The scripts remain readable in the shared file. Only a fixed set of files is
# installed, under a content-specific path. No downloads or local state export.
INSTALLER = """python -I -c '
import hashlib, os, sys, tempfile
from pathlib import Path
names = ("agents_backend.py", "git_projects.py", "manager.py", "omaprojects.py")
payload = sys.stdin.buffer.read()
version = hashlib.sha256(payload).hexdigest()
if version != "@HASH@":
    raise ValueError("Invalid omaprojects package")
target = Path.home() / ".local/share/omalauncher-projects" / version
target.mkdir(mode=0o700, parents=True, exist_ok=True)
if target.is_symlink():
    raise ValueError("Invalid runtime directory")
parts = payload.split(b"# --- PROJECTS MODULE ---" + bytes([10]))
for name, data in zip(names, parts, strict=True):
    path = target / name
    if not path.is_symlink() and path.is_file() and path.read_bytes() == data:
        continue
    compile(data, name, "exec")
    with tempfile.NamedTemporaryFile(dir=target, delete=False) as f:
        f.write(data)
    os.replace(f.name, path)
sys.path.insert(0, str(target))
import manager
manager.main("list")
' <<'END_PROJECTS_PYTHON'
@PAYLOAD@END_PROJECTS_PYTHON"""


def build():
    parts = []
    for name in MODULES:
        path = HERE / name
        if path.is_symlink():
            raise ValueError(name)
        data = path.read_text().replace('"""', "'''").rstrip() + "\n"
        compile(data, name, "exec")
        parts.append(data)
    payload = "# --- PROJECTS MODULE ---\n".join(parts)
    digest = hashlib.sha256(payload.encode()).hexdigest()
    cmd = INSTALLER.replace("@HASH@", digest).replace("@PAYLOAD@", payload)
    if any(token in cmd for token in ('"""', '${', '/root/', 'END_PROJECTS_PYTHON\nEND_PROJECTS_PYTHON')):
        raise ValueError("Unsafe embedded command")
    result = {}
    for name in FILES:
        interval = "1m" if name == "omaprojects.owl" else "5m"
        bootstrap = 'source data = cmd("""' + cmd + f'\n""") every {interval} json status'
        template = (HERE / "ui" / (name + ".in")).read_text()
        desc = ("Manage local projects, Git branches, commits and project-specific Omalauncher agents."
                if name == FILES[0] else "Open project files and launch your selected coding agent from the home screen.")
        meta = f'meta {{ owl: 34; version: "{VERSION}"; license: "MIT"; category: "dev"; description: "{desc}" }}'
        template = template.replace("@APP_ICON@", (HERE / "icon.svg").read_text())
        source = template.replace("meta { owl: 34 }", meta)
        source = source.replace("@RUNTIME@", "~/.local/share/omalauncher-projects/" + digest)
        source = source.replace("@BOOTSTRAP@", bootstrap)
        if source.count(bootstrap) != 1 or "/root/" in source:
            raise ValueError(name)
        notice = "".join(("// " + line).rstrip() + "\n" for line in (HERE / "LICENSE").read_text().splitlines())
        result[name] = source.rstrip() + "\n\n" + notice
    return result


if __name__ == "__main__":
    dest = HERE / "dist"
    dest.mkdir(exist_ok=True)
    (dest / "LICENSE").write_bytes((HERE / "LICENSE").read_bytes())
    for name, source in build().items():
        (dest / name).write_text(source)
        if "--install" in sys.argv:
            (Path.home() / ".config/omalauncher/widgets" / name).write_text(source)
