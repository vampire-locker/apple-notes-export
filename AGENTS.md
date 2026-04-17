# Agent Guide

This repository exposes one shared Python CLI entrypoint for Apple Notes export on macOS:

- module entrypoint: `scripts.notes_export:main`
- installed command: `notes-export`
- direct script invocation: `python3 scripts/notes_export.py`

## Usage Order

Start with preview:

```bash
python3 scripts/notes_export.py preview
```

If note counts are needed:

```bash
python3 scripts/notes_export.py preview --count-notes
```

Export:

```bash
python3 scripts/notes_export.py export --output ./exports
```

## Rules

- Do not reimplement exporter logic in adapters or wrappers.
- Reuse the shared CLI entrypoint in `scripts.notes_export:main`.
- If running from a local clone, prefer `python3 scripts/notes_export.py ...`.
- Repository behavior, prerequisites, privacy notes, and limitations live in `README.md`.
- Chinese user-facing runtime prompts are implemented in the shared Python CLI modules; command names and flags remain English.
