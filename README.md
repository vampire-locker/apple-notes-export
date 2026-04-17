# Apple Notes Export

A macOS-local CLI for exporting Apple Notes into a durable local archive with Markdown-first output, preserved folder structure, and attachments.

Chinese documentation: [README.zh-CN.md](README.zh-CN.md)

## Why

Apple Notes has no built-in bulk export that produces a durable, file-based archive with a practical folder layout. This tool provides a local CLI workflow for previewing your Notes library and exporting readable Markdown files plus sibling asset folders for long-term local retention and migration.

## Features

- Preview accounts and folders before export
- Optionally count notes during preview
- Preserve the original Apple Notes folder hierarchy
- Export each note as `Note Name.md`
- Write a sibling `Note Name.meta.json` metadata sidecar for each exported note
- Export attachments into a sibling `Note Name.assets/` directory
- Optionally write `Note Name.source.html` with `--include-raw-html`
- Use relative links for exported attachments and inline images
- Generate `export-report.json` and `export-report.txt`
- Defer locked notes until the end, then retry them in one batch after manual unlock

## Requirements

- macOS
- `python3` 3.8+
- `osascript`
- A normal macOS desktop login session
- Automation permission for your terminal or agent host to control Notes
- No third-party Python dependencies

## Install

Install from the repository root:

```bash
python3 -m pip install .
```

This installs the `notes-export` command into your current Python environment.

For contributor workflows, an editable install also works:

```bash
python3 -m pip install -e .
```

## Quick Start

Installed CLI:

```bash
notes-export preview
notes-export preview --count-notes
notes-export export --output ./exports
```

Run directly from a local clone:

```bash
python3 scripts/notes_export.py preview
python3 scripts/notes_export.py preview --count-notes
python3 scripts/notes_export.py export --output ./exports
```

Scoped export example:

```bash
notes-export export --output ./exports --account iCloud --folder Example/Child
```

Profile a slow export:

```bash
notes-export export --output ./exports --account iCloud --folder Example/Child --profile
```

Write raw HTML sidecars:

```bash
notes-export export --output ./exports --include-raw-html
```

## Export Layout

```text
exports/
  iCloud/
    Example/
      Child/
        Example Note.md
        Example Note.meta.json
        Example Note.source.html
        Example Note.assets/
          inline-image-1.png
          attachment.pdf
```

`*.source.html` is only written when `--include-raw-html` is enabled.

## Locked Notes

Locked notes do not interrupt the main export phase by default.

The CLI will:

1. Export all currently readable notes first.
2. Record locked notes for deferred retry.
3. Prompt you at the end to unlock them in Notes.
4. Retry all deferred locked notes in one batch.
5. Let you retry again or finish without the remaining locked notes if some are still unreadable.

## Reports

`export-report.json` contains machine-readable export metadata, including:

- exported note count
- failed note count
- deferred locked note count
- locked notes exported after retry
- remaining skipped locked notes
- attachment and inline image counts
- metadata and raw HTML sidecar counts
- total duration in seconds

`export-report.txt` contains a human-readable summary.

When `--profile` is enabled for `export`, both reports also include a timing breakdown for:

- library scan time
- note lookup time
- note body fetch time
- plaintext fetch time
- attachment enumeration time
- attachment staging time
- Python-side copy, render, and write time

If `note body fetch time` dominates the profile, the bottleneck is usually Apple Notes automation itself rather than local file writing.

## Repository Notes

- Runtime prompts are in Chinese.
- Command names and flags stay in English.
- Local export directories such as `exports/` are intended as generated output and should not be committed.
- GitHub Actions CI runs the unit test suite on macOS for supported Python versions.

## Limitations

- Apple Events automation can be unavailable in sandboxes, headless sessions, or restricted remote environments.
- Export speed is primarily limited by Apple Notes scripting and Apple Events responsiveness, especially when reading note body HTML.
- Complex Apple Notes formatting can still degrade when converted to Markdown.
- Basic HTML tables are converted to Markdown tables, but very complex tables may still need manual cleanup.
- Attachment coverage has been validated on common cases, not every possible Notes attachment type.
- Notes scripting does not provide a supported API for passing a password to unlock notes automatically.

## Privacy

- The tool runs locally.
- It does not upload note contents by itself.
- Exported files are written to the output directory you choose.
- Attachments are staged briefly in the macOS temporary directory during export and removed after they are copied into the final export tree.
- If the process is force-quit mid-export, temporary staged attachment files can be left behind in the system temp directory.
