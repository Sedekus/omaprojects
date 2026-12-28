"""Package the two applications, bilingual notes and reviewed demo screenshots."""
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
from build_release import HERE, VERSION, build

DIST = HERE / "dist"
shots = ("01-projects", "02-git", "03-agent", "04-clone", "05-widget", "06-agent-picker")


def package():
    content = {name: text.encode() for name, text in build().items()}
    for name in content:
        if content[name] != (DIST / name).read_bytes():
            raise ValueError(f"Rebuild {name} before packaging")
    for name in ["LICENSE", *(f"screenshots/{shot}.png" for shot in shots)]:
        path = DIST / name
        if path.is_symlink() or DIST.resolve() not in path.resolve().parents:
            raise ValueError(name)
        content[name] = path.read_bytes()
    notes = (HERE / "README.md").read_text().split("<!-- development -->")[0]
    content["README.md"] = notes.replace("dist/", "").encode()
    archive = DIST / f"omaprojects-{VERSION}.zip"
    with ZipFile(archive, "w") as out:
        for name, data in content.items():
            entry = ZipInfo(name)
            entry.external_attr = 0o100644 << 16
            out.writestr(entry, data, compress_type=ZIP_DEFLATED)
    with ZipFile(archive) as check:
        if check.testzip() or {name: check.read(name) for name in check.namelist()} != content:
            raise ValueError("Invalid archive")
    return archive


if __name__ == "__main__":
    print(package())
