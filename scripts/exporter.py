from datetime import datetime, timezone
import json
import shutil
import sys
import termios
import time
import tty
from pathlib import Path

from scripts.paths import (
    build_note_paths,
    build_sidecar_paths,
    sanitize_component,
    unique_path,
)
from scripts.rendering import extract_inline_images, render_note_markdown
from scripts.reporting import (
    finalize_profile_report,
    merge_bridge_profile,
    merge_python_profile,
    write_report,
)

DEFAULT_FETCH_BATCH_SIZE = 10
LOCKED_NOTE_ACTIONS = [
    ("resume", "继续重试"),
    ("skip", "跳过当前"),
    ("skip_all", "跳过全部锁定笔记"),
]
DEFERRED_LOCKED_NOTE_ACTIONS = [
    ("retry", "开始重试锁定笔记"),
    ("finish", "结束并跳过锁定笔记"),
]
RETRY_REMAINING_LOCKED_NOTE_ACTIONS = [
    ("retry", "再次重试"),
    ("finish", "结束并跳过这些笔记"),
]


def flush_output(stream):
    flush = getattr(stream, "flush", None)
    if callable(flush):
        flush()


def format_preview(payload):
    lines = []
    total_notes = 0
    has_note_counts = False
    for account in payload.get("accounts", []):
        lines.append(f"Account: {account['name']}")
        for folder in account.get("folders", []):
            path = "/".join(folder["path"])
            note_count = folder.get("note_count")
            if note_count is None:
                lines.append(f"  {path}")
            else:
                has_note_counts = True
                total_notes += note_count
                lines.append(f"  {path} notes={note_count}")
    if has_note_counts:
        lines.append(f"Total notes: {total_notes}")
    return "\n".join(lines) + "\n"


def format_exported_at():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def write_note_sidecars(md_path, note, rendered_attachments, include_raw_html=False):
    sidecar_paths = build_sidecar_paths(md_path)
    raw_html_path = sidecar_paths["raw_html"]
    raw_html_written = 0
    if include_raw_html:
        raw_html_path.write_text(note.get("body_html", ""), encoding="utf-8")
        raw_html_written = 1

    metadata = {
        "source_format": "apple-notes",
        "note_id": note.get("id"),
        "title": note.get("title"),
        "account": note.get("account"),
        "folder_path": note.get("folder_path", []),
        "markdown_path": md_path.name,
        "attachments": rendered_attachments,
        "exported_at": format_exported_at(),
    }
    if include_raw_html:
        metadata["source_html_path"] = raw_html_path.name

    sidecar_paths["metadata"].write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return {
        "metadata_written": 1,
        "raw_html_written": raw_html_written,
    }


def write_attachment(assets_dir, attachment, seen_paths):
    assets_dir.mkdir(parents=True, exist_ok=True)
    asset_path = unique_path(
        assets_dir / sanitize_component(attachment["filename"]),
        seen_paths,
    )
    try:
        shutil.copy2(attachment["source_path"], asset_path)
    finally:
        cleanup_managed_attachment_source(attachment)
    return asset_path


def cleanup_managed_path(source_path, managed_root=None):
    source_path = Path(source_path)
    managed_root = Path(managed_root or source_path.parent)
    try:
        source_path.relative_to(managed_root)
    except ValueError:
        managed_root = source_path.parent

    try:
        if source_path.exists():
            source_path.unlink()
    except OSError:
        return

    stop_parent = managed_root.parent
    current = source_path.parent
    while current != stop_parent:
        try:
            current.rmdir()
        except OSError:
            break
        current = current.parent


def cleanup_managed_attachment_source(attachment):
    if not attachment.get("managed_source"):
        return

    cleanup_managed_path(
        attachment["source_path"],
        attachment.get("managed_root"),
    )


def materialize_note_body_html(note):
    body_path = note.get("body_html_path")
    if not body_path:
        return note

    body_file = Path(body_path)
    note["body_html"] = body_file.read_text(encoding="utf-8")
    if note.get("managed_body_html"):
        cleanup_managed_path(
            body_file,
            note.get("managed_body_html_root"),
        )
    note.pop("body_html_path", None)
    note.pop("managed_body_html", None)
    note.pop("managed_body_html_root", None)
    return note


def save_state(state_path, note):
    state_path.write_text(
        json.dumps(
            {
                "blocked_note": note["title"],
                "account": note["account"],
                "folder_path": note["folder_path"],
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )


def read_menu_key(stdin):
    fd = stdin.fileno()
    previous_mode = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        key = stdin.read(1)
        if key == "\x1b":
            key += stdin.read(1)
            if key.endswith("["):
                key += stdin.read(1)
        return key
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, previous_mode)


def render_menu(stdout, header_lines, actions, selected_index, redraw=False):
    if redraw:
        stdout.write(f"\x1b[{len(header_lines) + len(actions)}F\x1b[J")
    for line in header_lines:
        stdout.write(f"{line}\n")
    for index, (_, label) in enumerate(actions):
        prefix = "> " if index == selected_index else "  "
        stdout.write(f"{prefix}{label}\n")
    stdout.flush()


def prompt_with_menu(header_lines, actions, stdin=None, stdout=None, read_key=None):
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    read_key = read_key or read_menu_key
    selected_index = 0
    render_menu(stdout, header_lines, actions, selected_index)
    while True:
        key = read_key(stdin)
        if key in ("\r", "\n"):
            stdout.write("\n")
            stdout.flush()
            return actions[selected_index][0]
        if key == "\x1b[A":
            selected_index = (selected_index - 1) % len(actions)
            render_menu(stdout, header_lines, actions, selected_index, redraw=True)
            continue
        if key == "\x1b[B":
            selected_index = (selected_index + 1) % len(actions)
            render_menu(stdout, header_lines, actions, selected_index, redraw=True)
            continue


def prompt_for_locked_note(note, stdin=None, stdout=None, read_key=None):
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    is_tty = bool(getattr(stdin, "isatty", lambda: False)() and getattr(stdout, "isatty", lambda: False)())
    if is_tty:
        return prompt_with_menu(
            [
                f"遇到锁定笔记: {note['title']} ({note['account']}/{'/'.join(note['folder_path'])})",
                "请先在备忘录中解锁，再用上下键选择操作并按回车确认。",
            ],
            LOCKED_NOTE_ACTIONS,
            stdin=stdin,
            stdout=stdout,
            read_key=read_key,
        )

    stdout.write(
        "遇到锁定笔记: "
        f"{note['title']} ({note['account']}/{'/'.join(note['folder_path'])})\n"
    )
    stdout.write(
        "请先在备忘录中解锁，然后按回车继续，输入 'skip' 跳过当前，"
        "或输入 'skip-all' 跳过全部锁定笔记: "
    )
    stdout.flush()
    response = stdin.readline().strip().lower()
    if response == "skip-all":
        return "skip_all"
    if response == "skip":
        return "skip"
    return "resume"


def prompt_for_deferred_locked_notes(remaining_notes, stdin=None, stdout=None, read_key=None, remaining=False):
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    count = len(remaining_notes)
    is_tty = bool(getattr(stdin, "isatty", lambda: False)() and getattr(stdout, "isatty", lambda: False)())
    if remaining:
        header_lines = [
            f"仍有 {count} 条锁定笔记暂时无法读取。",
            "请在备忘录中确认已统一解锁，再选择后续操作。",
        ]
        actions = RETRY_REMAINING_LOCKED_NOTE_ACTIONS
    else:
        header_lines = [
            f"已延期 {count} 条锁定笔记。",
            "请在备忘录中统一解锁后，再选择是否开始重试。",
        ]
        actions = DEFERRED_LOCKED_NOTE_ACTIONS

    if is_tty:
        return prompt_with_menu(
            header_lines,
            actions,
            stdin=stdin,
            stdout=stdout,
            read_key=read_key,
        )

    stdout.write("\n".join(header_lines) + "\n")
    if remaining:
        stdout.write("按回车再次重试，或输入 'finish' 结束并跳过这些笔记: ")
    else:
        stdout.write("按回车开始重试，或输入 'finish' 结束并跳过锁定笔记: ")
    stdout.flush()
    raw_response = stdin.readline()
    if raw_response == "":
        return "finish"
    response = raw_response.strip().lower()
    return "finish" if response == "finish" else "retry"


def list_export_notes(bridge_runner, account=None, folder=None, profile=False):
    kwargs = {"account": account, "folder": folder}
    if profile:
        kwargs["profile"] = True
    return bridge_runner("export-list", **kwargs)


class ExportProgressReporter:
    def __init__(self, stdout):
        self.stdout = stdout
        self.total = 0
        self.status_active = False

    def _flush(self):
        flush_output(self.stdout)

    def start(self, total, output_root):
        self.total = total
        self.stdout.write(f"开始导出 {total} 条笔记到 {output_root}\n")
        self._flush()

    def update(self, index):
        self.stdout.write(f"\r正在导出 {index}/{self.total}...")
        self.status_active = True
        self._flush()

    def before_prompt(self):
        if self.status_active:
            self.stdout.write("\n")
            self.status_active = False
            self._flush()

    def complete(self, index, relative_path):
        if self.status_active:
            self.stdout.write("\n")
        self.stdout.write(f"[{index}/{self.total}] {relative_path}\n")
        self.status_active = False
        self._flush()

    def skip_locked(self, index, note):
        if self.status_active:
            self.stdout.write("\n")
        self.stdout.write(f"[{index}/{self.total}] 已跳过锁定笔记: {note['title']}\n")
        self.status_active = False
        self._flush()

    def defer_locked(self, index, note):
        if self.status_active:
            self.stdout.write("\n")
        self.stdout.write(f"[{index}/{self.total}] 已延期锁定笔记: {note['title']}\n")
        self.status_active = False
        self._flush()

    def message(self, text):
        if self.status_active:
            self.stdout.write("\n")
            self.status_active = False
        self.stdout.write(text.rstrip("\n") + "\n")
        self.status_active = False
        self._flush()

    def fail(self, index, note, error):
        if self.status_active:
            self.stdout.write("\n")
        self.stdout.write(f"[{index}/{self.total}] 导出失败: {note['title']} ({error})\n")
        self.status_active = False
        self._flush()

    def finish(self):
        if self.status_active:
            self.stdout.write("\n")
            self.status_active = False
            self._flush()


def export_payload(
    payload,
    root,
    state_path=None,
    lock_handler=None,
    progress_reporter=None,
    include_raw_html=False,
):
    root = Path(root)
    notes = payload.get("notes", [])
    seen_paths = set()
    exported = []
    locked_skipped = 0
    skip_remaining_locked = False
    assets_written = 0
    inline_images_written = 0
    metadata_files_written = 0
    raw_html_files_written = 0
    if progress_reporter is not None:
        progress_reporter.start(len(notes), root)

    for index, note in enumerate(notes, start=1):
        if progress_reporter is not None:
            progress_reporter.update(index)
        if note.get("locked"):
            if skip_remaining_locked:
                locked_skipped += 1
                if progress_reporter is not None:
                    progress_reporter.skip_locked(index, note)
                continue
            if state_path is not None:
                save_state(Path(state_path), note)
            action = lock_handler(note) if lock_handler else "pause"
            if action == "skip_all":
                skip_remaining_locked = True
            if action != "resume":
                locked_skipped += 1
                if progress_reporter is not None:
                    progress_reporter.skip_locked(index, note)
                continue

        export_result = export_single_note(
            note,
            root,
            seen_paths,
            state_path=state_path,
            include_raw_html=include_raw_html,
        )
        assets_written += export_result["assets_written"]
        inline_images_written += export_result["inline_images_written"]
        metadata_files_written += export_result["metadata_files_written"]
        raw_html_files_written += export_result["raw_html_files_written"]
        relative_path = export_result["relative_path"]
        exported.append(relative_path)
        if progress_reporter is not None:
            progress_reporter.complete(index, relative_path)

    if progress_reporter is not None:
        progress_reporter.finish()

    report = {
        "output_root": str(root),
        "exported": len(exported),
        "failed": 0,
        "failures": [],
        "files": exported,
        "locked_skipped": locked_skipped,
        "assets_written": assets_written,
        "inline_images_written": inline_images_written,
        "metadata_files_written": metadata_files_written,
        "raw_html_files_written": raw_html_files_written,
    }
    write_report(root, report)
    return report


def export_single_note(
    note,
    root,
    seen_paths,
    state_path=None,
    profile_report=None,
    include_raw_html=False,
):
    note = materialize_note_body_html(note)
    md_path, assets_dir = build_note_paths(root, note, seen_paths)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    asset_seen_paths = set()

    rendered_attachments = []
    assets_written = 0
    attachment_copy_ms = 0.0
    for attachment in note.get("attachments", []):
        attachment_started = time.monotonic() if profile_report is not None else None
        asset_path = write_attachment(assets_dir, attachment, asset_seen_paths)
        if attachment_started is not None:
            attachment_copy_ms += (time.monotonic() - attachment_started) * 1000
        rendered_attachments.append(
            {
                "filename": asset_path.name,
                "relative_path": asset_path.relative_to(md_path.parent).as_posix(),
                "is_image": attachment.get("is_image", False),
            }
        )
        assets_written += 1

    inline_started = time.monotonic() if profile_report is not None else None
    body_html, note_inline_images = extract_inline_images(
        note.get("body_html", ""),
        assets_dir,
        assets_dir.name,
        asset_seen_paths,
    )
    inline_image_extract_ms = (
        (time.monotonic() - inline_started) * 1000 if inline_started is not None else 0.0
    )

    render_started = time.monotonic() if profile_report is not None else None
    markdown = render_note_markdown(
        {
            "body_html": body_html,
            "attachments": rendered_attachments,
        }
    )
    markdown_render_ms = (
        (time.monotonic() - render_started) * 1000 if render_started is not None else 0.0
    )
    write_started = time.monotonic() if profile_report is not None else None
    md_path.write_text(markdown, encoding="utf-8")
    markdown_write_ms = (
        (time.monotonic() - write_started) * 1000 if write_started is not None else 0.0
    )
    sidecar_result = write_note_sidecars(
        md_path,
        note,
        rendered_attachments,
        include_raw_html=include_raw_html,
    )
    merge_python_profile(
        profile_report,
        attachment_copy_ms=attachment_copy_ms,
        inline_image_extract_ms=inline_image_extract_ms,
        markdown_render_ms=markdown_render_ms,
        markdown_write_ms=markdown_write_ms,
    )
    if state_path is not None and Path(state_path).exists():
        Path(state_path).unlink()
    return {
        "relative_path": md_path.relative_to(root).as_posix(),
        "assets_written": assets_written,
        "inline_images_written": note_inline_images,
        "metadata_files_written": sidecar_result["metadata_written"],
        "raw_html_files_written": sidecar_result["raw_html_written"],
    }


def note_has_exportable_content(note):
    body_html = (note.get("body_html") or "").strip()
    plaintext = (note.get("plaintext") or "").strip()
    attachments = note.get("attachments") or []
    return bool(body_html or plaintext or attachments)


def fetch_note_until_unlocked(summary, fetch_note, state_path=None, lock_handler=None):
    while True:
        if state_path is not None:
            save_state(Path(state_path), summary)
        action = lock_handler(summary) if lock_handler else "pause"
        if action == "skip_all":
            return "skip_all"
        if action != "resume":
            return None
        note = fetch_note(summary)
        if not note.get("locked") or note_has_exportable_content(note):
            return note


def retry_deferred_locked_notes(
    deferred_notes,
    fetch_note,
    root,
    seen_paths,
    state_path=None,
    retry_handler=None,
    progress_reporter=None,
    profile_report=None,
    include_raw_html=False,
):
    remaining = list(deferred_notes)
    exported_paths = []
    assets_written = 0
    inline_images_written = 0
    metadata_files_written = 0
    raw_html_files_written = 0
    locked_exported_after_retry = 0
    failed = []
    first_round = True

    while remaining:
        action = (
            retry_handler(remaining, remaining=not first_round)
            if retry_handler
            else "finish"
        )
        if action != "retry":
            break

        if progress_reporter is not None:
            progress_reporter.message(
                f"开始统一重试 {len(remaining)} 条锁定笔记。"
            )

        next_remaining = []
        for summary in remaining:
            try:
                note = fetch_note(summary)
            except RuntimeError as error:
                failed.append(
                    {
                        "id": summary["id"],
                        "title": summary["title"],
                        "error": str(error),
                    }
                )
                continue

            if note.get("locked") and not note_has_exportable_content(note):
                next_remaining.append(summary)
                continue

            export_result = export_single_note(
                note,
                root,
                seen_paths,
                state_path=state_path,
                profile_report=profile_report,
                include_raw_html=include_raw_html,
            )
            exported_paths.append(export_result["relative_path"])
            assets_written += export_result["assets_written"]
            inline_images_written += export_result["inline_images_written"]
            metadata_files_written += export_result["metadata_files_written"]
            raw_html_files_written += export_result["raw_html_files_written"]
            locked_exported_after_retry += 1
            if progress_reporter is not None:
                progress_reporter.message(
                    f"已导出延期锁定笔记: {export_result['relative_path']}"
                )

        remaining = next_remaining
        first_round = False

    return {
        "remaining": remaining,
        "failed": failed,
        "files": exported_paths,
        "assets_written": assets_written,
        "inline_images_written": inline_images_written,
        "metadata_files_written": metadata_files_written,
        "raw_html_files_written": raw_html_files_written,
        "locked_exported_after_retry": locked_exported_after_retry,
    }


def export_streaming(
    note_summaries,
    fetch_note,
    fetch_notes,
    root,
    state_path=None,
    retry_locked_handler=None,
    progress_reporter=None,
    fetch_batch_size=DEFAULT_FETCH_BATCH_SIZE,
    profile_report=None,
    include_raw_html=False,
    start_time=None,
):
    root = Path(root)
    if start_time is None:
        start_time = time.monotonic()
    seen_paths = set()
    exported = []
    locked_skipped = 0
    locked_deferred = 0
    locked_exported_after_retry = 0
    deferred_locked_notes = []
    failed = []
    assets_written = 0
    inline_images_written = 0
    metadata_files_written = 0
    raw_html_files_written = 0
    if progress_reporter is not None:
        progress_reporter.start(len(note_summaries), root)

    index = 0
    while index < len(note_summaries):
        summary = note_summaries[index]
        current_index = index + 1
        if progress_reporter is not None:
            progress_reporter.update(current_index)
        if summary.get("locked"):
            locked_deferred += 1
            deferred_locked_notes.append(summary)
            if progress_reporter is not None:
                progress_reporter.defer_locked(current_index, summary)
            index += 1
            continue
        batch_end = index + 1
        batch_summaries = [summary]
        while (
            batch_end < len(note_summaries)
            and len(batch_summaries) < fetch_batch_size
            and not note_summaries[batch_end].get("locked")
        ):
            batch_summaries.append(note_summaries[batch_end])
            batch_end += 1

        try:
            notes = fetch_notes(batch_summaries)
        except RuntimeError:
            notes = None

        if notes is None:
            for offset, batch_summary in enumerate(batch_summaries):
                current_index = index + offset + 1
                if offset > 0 and progress_reporter is not None:
                    progress_reporter.update(current_index)
                try:
                    note = fetch_note(batch_summary)
                    export_result = export_single_note(
                        note,
                        root,
                        seen_paths,
                        state_path=state_path,
                        profile_report=profile_report,
                        include_raw_html=include_raw_html,
                    )
                except RuntimeError as error:
                    failed.append(
                        {
                            "id": batch_summary["id"],
                            "title": batch_summary["title"],
                            "error": str(error),
                        }
                    )
                    if progress_reporter is not None:
                        progress_reporter.fail(current_index, batch_summary, error)
                    continue

                exported.append(export_result["relative_path"])
                assets_written += export_result["assets_written"]
                inline_images_written += export_result["inline_images_written"]
                metadata_files_written += export_result["metadata_files_written"]
                raw_html_files_written += export_result["raw_html_files_written"]
                if progress_reporter is not None:
                    progress_reporter.complete(current_index, export_result["relative_path"])
            index = batch_end
            continue

        for offset, note in enumerate(notes):
            current_index = index + offset + 1
            if offset > 0 and progress_reporter is not None:
                progress_reporter.update(current_index)
            export_result = export_single_note(
                note,
                root,
                seen_paths,
                state_path=state_path,
                profile_report=profile_report,
                include_raw_html=include_raw_html,
            )
            exported.append(export_result["relative_path"])
            assets_written += export_result["assets_written"]
            inline_images_written += export_result["inline_images_written"]
            metadata_files_written += export_result["metadata_files_written"]
            raw_html_files_written += export_result["raw_html_files_written"]
            if progress_reporter is not None:
                progress_reporter.complete(current_index, export_result["relative_path"])
        index = batch_end

    deferred_retry_result = retry_deferred_locked_notes(
        deferred_locked_notes,
        fetch_note,
        root,
        seen_paths,
        state_path=state_path,
        retry_handler=retry_locked_handler,
        progress_reporter=progress_reporter,
        profile_report=profile_report,
        include_raw_html=include_raw_html,
    )
    exported.extend(deferred_retry_result["files"])
    assets_written += deferred_retry_result["assets_written"]
    inline_images_written += deferred_retry_result["inline_images_written"]
    metadata_files_written += deferred_retry_result["metadata_files_written"]
    raw_html_files_written += deferred_retry_result["raw_html_files_written"]
    locked_exported_after_retry += deferred_retry_result["locked_exported_after_retry"]
    failed.extend(deferred_retry_result["failed"])
    locked_skipped += len(deferred_retry_result["remaining"])

    if progress_reporter is not None:
        progress_reporter.finish()

    report = {
        "output_root": str(root),
        "exported": len(exported),
        "failed": len(failed),
        "failures": failed,
        "files": exported,
        "locked_deferred": locked_deferred,
        "locked_exported_after_retry": locked_exported_after_retry,
        "locked_skipped": locked_skipped,
        "remaining_locked_notes": [
            {
                "id": note["id"],
                "title": note["title"],
                "account": note["account"],
                "folder_path": note["folder_path"],
            }
            for note in deferred_retry_result["remaining"]
        ],
        "assets_written": assets_written,
        "inline_images_written": inline_images_written,
        "metadata_files_written": metadata_files_written,
        "raw_html_files_written": raw_html_files_written,
    }
    report["duration_seconds"] = round(time.monotonic() - start_time, 1)
    if profile_report is not None:
        report["profile"] = finalize_profile_report(profile_report)
    write_report(root, report)
    return report


def fetch_note_from_summary_or_bridge(summary, bridge_runner, profile_report=None, profile=False):
    if "body_html" in summary or "attachments" in summary:
        return materialize_note_body_html(summary)
    kwargs = {"note_id": summary["id"]}
    kwargs["summaries"] = [summary]
    if summary.get("locked"):
        kwargs["include_plaintext"] = True
    if profile:
        kwargs["profile"] = True
    payload = bridge_runner("export-note", **kwargs)
    merge_bridge_profile(profile_report, payload.get("profile"))
    return materialize_note_body_html(payload["note"])


def fetch_notes_from_summaries_or_bridge(summaries, bridge_runner, profile_report=None, profile=False):
    if not summaries:
        return []
    if all("body_html" in summary or "attachments" in summary for summary in summaries):
        return [materialize_note_body_html(summary) for summary in summaries]
    if len(summaries) == 1:
        return [
            fetch_note_from_summary_or_bridge(
                summaries[0],
                bridge_runner,
                profile_report=profile_report,
                profile=profile,
            )
        ]

    kwargs = {"note_ids": [summary["id"] for summary in summaries]}
    kwargs["summaries"] = summaries
    if profile:
        kwargs["profile"] = True
    payload = bridge_runner("export-notes", **kwargs)
    merge_bridge_profile(profile_report, payload.get("profile"))
    notes = payload.get("notes", [])
    notes_by_id = {note["id"]: note for note in notes}
    ordered = []
    missing = []

    for summary in summaries:
        note = notes_by_id.get(summary["id"])
        if note is None:
            missing.append(summary["id"])
            continue
        ordered.append(materialize_note_body_html(note))

    if missing:
        raise RuntimeError(
            "Batch fetch returned incomplete results for note ids: "
            + ", ".join(missing)
        )
    return ordered
