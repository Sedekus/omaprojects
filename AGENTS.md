# omaprojects

## Description

A project manager for Omalauncher with Git, project-specific agents and a home screen widget.

## Development

- Reply in the user's language. Read README.md and the relevant source before editing.
- On a phone, read ~/.config/omalauncher/AGENTS.md and the launcher widget README.md and docs/apps.md first.
- Edit the UI templates in ui/ and the Python modules. Rebuild with python build_release.py. Use --install only on the intended device.
- Run python -B -m unittest discover. Use temporary home directories, isolated repositories and simulated agents for tests. Never modify other projects.
- After installation run owl-check omaprojects.owl omaprojects-widget.owl in the widgets directory. Inspect the generated PNGs locally. Only use synthetic data for public screenshots.
- Check git status and diffs. Preserve unrelated work. Do not publish, push or discard changes without explicit approval.
- When delegation is requested, assign distinct scopes to development, independent testing and documentation. Verify the integrated result.
- Report changes, actual checks and remaining limitations.
