import json
from pathlib import Path


def _build_summary_lines(report, report_path):
    return [
        "导出完成",
        f"已导出笔记: {report['exported']}",
        f"导出失败笔记: {report.get('failed', 0)}",
        f"延期锁定笔记: {report.get('locked_deferred', 0)}",
        f"延期后成功导出: {report.get('locked_exported_after_retry', 0)}",
        f"已跳过锁定笔记: {report['locked_skipped']}",
        f"已导出附件: {report['assets_written']}",
        f"已提取内嵌图片: {report['inline_images_written']}",
        f"已导出元数据: {report.get('metadata_files_written', 0)}",
        f"已导出原始 HTML: {report.get('raw_html_files_written', 0)}",
        f"总时长: {format_duration(report.get('duration_seconds', 0.0))}",
        f"输出目录: {report['output_root']}",
        f"报告文件: {report_path}",
        *format_profile_lines(report.get("profile")),
    ]


def _build_detail_lines(report):
    failed = report.get("failed", 0)
    failures = report.get("failures", [])
    return [
        "已导出文件:",
        *report["files"],
        *(
            ["", "失败笔记:"]
            + [f"- {item['title']}: {item['error']}" for item in failures]
            if failures
            else []
        ),
        *(
            ["", "最终未导出的锁定笔记:"]
            + [f"- {item['title']}" for item in report.get("remaining_locked_notes", [])]
            if report.get("remaining_locked_notes")
            else []
        ),
    ]


def _build_report_lines(report, report_path):
    return [
        *_build_detail_lines(report),
        "",
        *_build_summary_lines(report, report_path),
        "",
    ]


def write_report(root, report):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    report_path = root / "export-report.json"
    report_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (root / "export-report.txt").write_text(
        "\n".join(_build_report_lines(report, report_path)),
        encoding="utf-8",
    )


def format_export_summary(report, output_root):
    report_path = Path(output_root) / "export-report.json"
    return "\n".join(_build_report_lines(report, report_path)) + "\n"


def format_duration(seconds):
    total_seconds = max(0, int(seconds))
    minutes, remaining_seconds = divmod(total_seconds, 60)
    hours, remaining_minutes = divmod(minutes, 60)
    if hours > 0:
        return f"{hours}h {remaining_minutes:02d}m {remaining_seconds:02d}s"
    if minutes > 0:
        return f"{minutes}m {remaining_seconds:02d}s"
    return f"{remaining_seconds}s"


def create_profile_report(enabled):
    if not enabled:
        return None
    return {
        "bridge": {
            "scan_ms": 0.0,
            "fetch_ms": 0.0,
            "metadata_ms": 0.0,
            "note_lookup_ms": 0.0,
            "body_ms": 0.0,
            "plaintext_ms": 0.0,
            "attachment_list_ms": 0.0,
            "attachment_stage_ms": 0.0,
            "notes_fetched": 0,
            "attachments_staged": 0,
            "folders_scanned": 0,
            "notes_listed": 0,
            "batch_calls": 0,
            "single_calls": 0,
        },
        "python": {
            "attachment_copy_ms": 0.0,
            "inline_image_extract_ms": 0.0,
            "markdown_render_ms": 0.0,
            "markdown_write_ms": 0.0,
        },
    }


def merge_bridge_profile(profile_report, payload_profile):
    if profile_report is None or not payload_profile:
        return

    def as_float(value):
        if value is None:
            return 0.0
        return float(value)

    def as_int(value):
        if value is None:
            return 0
        return int(value)

    bridge = profile_report["bridge"]
    mode = payload_profile.get("mode")
    if mode == "export-list":
        bridge["scan_ms"] += as_float(payload_profile.get("duration_ms", 0.0))
        bridge["folders_scanned"] += as_int(payload_profile.get("folder_count", 0))
        bridge["notes_listed"] += as_int(payload_profile.get("note_count", 0))
        return

    bridge["fetch_ms"] += as_float(payload_profile.get("duration_ms", 0.0))
    bridge["metadata_ms"] += as_float(payload_profile.get("metadata_ms", 0.0))
    bridge["note_lookup_ms"] += as_float(payload_profile.get("note_lookup_ms", 0.0))
    bridge["body_ms"] += as_float(payload_profile.get("body_ms", 0.0))
    bridge["plaintext_ms"] += as_float(payload_profile.get("plaintext_ms", 0.0))
    bridge["attachment_list_ms"] += as_float(payload_profile.get("attachment_list_ms", 0.0))
    bridge["attachment_stage_ms"] += as_float(payload_profile.get("attachment_stage_ms", 0.0))
    bridge["notes_fetched"] += as_int(payload_profile.get("note_count", 0))
    bridge["attachments_staged"] += as_int(payload_profile.get("attachment_count", 0))
    if mode == "export-note":
        bridge["single_calls"] += 1
    elif mode == "export-notes":
        bridge["batch_calls"] += 1


def merge_python_profile(
    profile_report,
    attachment_copy_ms=0.0,
    inline_image_extract_ms=0.0,
    markdown_render_ms=0.0,
    markdown_write_ms=0.0,
):
    if profile_report is None:
        return

    python_profile = profile_report["python"]
    python_profile["attachment_copy_ms"] += float(attachment_copy_ms)
    python_profile["inline_image_extract_ms"] += float(inline_image_extract_ms)
    python_profile["markdown_render_ms"] += float(markdown_render_ms)
    python_profile["markdown_write_ms"] += float(markdown_write_ms)


def finalize_profile_report(profile_report):
    if profile_report is None:
        return None

    finalized = {"bridge": {}, "python": {}}
    for section, values in profile_report.items():
        for key, value in values.items():
            if isinstance(value, float):
                finalized[section][key] = round(value, 1)
            else:
                finalized[section][key] = value
    return finalized


def format_profile_lines(profile_report):
    if not profile_report:
        return []

    bridge = profile_report["bridge"]
    python_profile = profile_report["python"]
    return [
        "",
        "性能分析",
        f"扫描耗时: {bridge['scan_ms']:.1f} ms",
        f"取正文耗时: {bridge['fetch_ms']:.1f} ms",
        f"查找笔记耗时: {bridge['note_lookup_ms']:.1f} ms",
        f"正文 body 耗时: {bridge['body_ms']:.1f} ms",
        f"plaintext 耗时: {bridge['plaintext_ms']:.1f} ms",
        f"附件枚举耗时: {bridge['attachment_list_ms']:.1f} ms",
        f"附件暂存耗时: {bridge['attachment_stage_ms']:.1f} ms",
        f"Python 附件复制耗时: {python_profile['attachment_copy_ms']:.1f} ms",
        f"Python Markdown 渲染耗时: {python_profile['markdown_render_ms']:.1f} ms",
        f"Python Markdown 写盘耗时: {python_profile['markdown_write_ms']:.1f} ms",
    ]
