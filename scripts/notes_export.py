import argparse
from importlib import metadata as importlib_metadata
import re
import sys
import time
from pathlib import Path

# Support `python3 scripts/notes_export.py ...` (sys.path[0] is `scripts/` in that mode).
if __name__ == "__main__" and __package__ is None:
    repo_root = Path(__file__).resolve().parent.parent
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))

from scripts.bridge import BRIDGE_SCRIPT_PATH, run_bridge
from scripts.exporter import (
    DEFAULT_FETCH_BATCH_SIZE,
    DEFERRED_LOCKED_NOTE_ACTIONS,
    LOCKED_NOTE_ACTIONS,
    RETRY_REMAINING_LOCKED_NOTE_ACTIONS,
    ExportProgressReporter,
    cleanup_managed_attachment_source,
    cleanup_managed_path,
    export_payload,
    export_single_note,
    export_streaming,
    fetch_note_from_summary_or_bridge,
    fetch_notes_from_summaries_or_bridge,
    fetch_note_until_unlocked,
    flush_output,
    format_exported_at,
    format_preview,
    list_export_notes,
    materialize_note_body_html,
    note_has_exportable_content,
    prompt_for_deferred_locked_notes,
    prompt_for_locked_note,
    prompt_with_menu,
    read_menu_key,
    render_menu,
    retry_deferred_locked_notes,
    save_state,
    write_attachment,
    write_note_sidecars,
)
from scripts.paths import build_note_paths, build_sidecar_paths, sanitize_component, unique_path
from scripts.rendering import render_note_markdown
from scripts.reporting import (
    create_profile_report,
    finalize_profile_report,
    format_duration,
    format_export_summary,
    format_profile_lines,
    merge_bridge_profile,
    merge_python_profile,
    write_report,
)


def resolve_cli_version(pyproject_path=None):
    try:
        return importlib_metadata.version("apple-notes-export")
    except importlib_metadata.PackageNotFoundError:
        pass

    pyproject_path = Path(pyproject_path or Path(__file__).resolve().parent.parent / "pyproject.toml")
    current_section = None
    for line in pyproject_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            current_section = stripped
            continue
        if current_section != "[project]":
            continue
        match = re.match(r'version\s*=\s*"([^"]+)"', stripped)
        if match:
            return match.group(1)
    raise RuntimeError(f"Unable to determine CLI version from {pyproject_path}")


def build_parser():
    parser = argparse.ArgumentParser(
        prog="notes-export",
        description="Preview Apple Notes folders and export them with Markdown-first output on macOS.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {resolve_cli_version()}",
    )
    subparsers = parser.add_subparsers(dest="command", required=True, title="commands")

    preview = subparsers.add_parser(
        "preview",
        help="Preview Apple Notes folders",
        description="Preview Apple Notes accounts and folders before export.",
    )
    preview.add_argument(
        "--count-notes",
        action="store_true",
        help="Include note counts in preview output.",
    )
    preview.add_argument("--account", help="Limit preview to a single Notes account.")
    preview.add_argument("--folder", help="Limit preview to a folder path inside the account.")

    export_cmd = subparsers.add_parser(
        "export",
        help="Export Apple Notes",
        description="Export Apple Notes to Markdown files and sibling .assets folders.",
    )
    export_cmd.add_argument("--output", required=True, help="Output directory for exported files.")
    export_cmd.add_argument("--account", help="Limit export to a single Notes account.")
    export_cmd.add_argument("--folder", help="Limit export to a folder path inside the account.")
    export_cmd.add_argument(
        "--profile",
        action="store_true",
        help="Collect timing breakdowns for export diagnostics.",
    )
    export_cmd.add_argument(
        "--include-raw-html",
        action="store_true",
        help="Write a raw HTML sidecar for each exported note.",
    )

    return parser


def render_locked_note_menu(stdout, note, selected_index, redraw=False):
    render_menu(
        stdout,
        [
            f"遇到锁定笔记: {note['title']} ({note['account']}/{'/'.join(note['folder_path'])})",
            "请先在备忘录中解锁，再用上下键选择操作并按回车确认。",
        ],
        LOCKED_NOTE_ACTIONS,
        selected_index,
        redraw=redraw,
    )


def main(argv=None, bridge_runner=None, stdout=None, stdin=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    stdout = stdout or sys.stdout
    stdin = stdin or sys.stdin
    bridge_runner = bridge_runner or run_bridge

    try:
        if args.command == "preview":
            payload = bridge_runner(
                "preview",
                account=args.account,
                folder=args.folder,
                count_notes=args.count_notes,
            )
            stdout.write(format_preview(payload))
            return 0

        start_time = time.monotonic()
        profile_report = create_profile_report(args.profile)
        stdout.write("正在扫描 Apple Notes... 笔记较多时可能需要一段时间。\n")
        flush_output(stdout)
        payload = list_export_notes(
            bridge_runner,
            account=args.account,
            folder=args.folder,
            profile=args.profile,
        )
        merge_bridge_profile(profile_report, payload.get("profile"))
        note_summaries = payload.get("notes", [])
        progress_reporter = ExportProgressReporter(stdout)
        report = export_streaming(
            note_summaries,
            lambda summary: fetch_note_from_summary_or_bridge(
                summary,
                bridge_runner,
                profile_report=profile_report,
                profile=args.profile,
            ),
            lambda summaries: fetch_notes_from_summaries_or_bridge(
                summaries,
                bridge_runner,
                profile_report=profile_report,
                profile=args.profile,
            ),
            Path(args.output),
            state_path=Path(args.output) / ".notes-export.state.json",
            retry_locked_handler=lambda remaining_notes, remaining=False: (
                progress_reporter.before_prompt(),
                prompt_for_deferred_locked_notes(
                    remaining_notes,
                    stdin=stdin,
                    stdout=stdout,
                    remaining=remaining,
                ),
            )[1],
            progress_reporter=progress_reporter,
            profile_report=profile_report,
            include_raw_html=args.include_raw_html,
            start_time=start_time,
        )
        stdout.write(format_export_summary(report, args.output))
        flush_output(stdout)
        return 0
    except RuntimeError as error:
        stdout.write(f"{error}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
