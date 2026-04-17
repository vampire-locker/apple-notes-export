import io
import json
import pathlib
import tempfile
import unittest
from unittest import mock

from scripts import exporter
from scripts import notes_export


class ExporterModuleTests(unittest.TestCase):
    def test_list_export_notes_passes_account_folder_and_profile(self):
        calls = []

        def fake_bridge(mode, **kwargs):
            calls.append((mode, kwargs))
            return {"notes": []}

        payload = exporter.list_export_notes(
            fake_bridge,
            account="iCloud",
            folder="Projects",
            profile=True,
        )

        self.assertEqual(payload, {"notes": []})
        self.assertEqual(
            calls,
            [("export-list", {"account": "iCloud", "folder": "Projects", "profile": True})],
        )


class FlushTrackingStream:
    def __init__(self):
        self._pending = []
        self._flushed = []

    def write(self, text):
        self._pending.append(text)
        return len(text)

    def flush(self):
        self._flushed.extend(self._pending)
        self._pending.clear()

    def getvalue(self):
        return "".join(self._flushed)


class ExportPipelineTests(unittest.TestCase):
    def test_export_lists_notes_before_fetching_each_note(self):
        calls = []

        def fake_bridge(mode, **kwargs):
            calls.append((mode, kwargs))
            if mode == "export-list":
                return {
                    "notes": [
                        {
                            "id": "note-1",
                            "account": "iCloud",
                            "folder_path": ["Projects"],
                            "title": "One",
                            "locked": False,
                        }
                    ]
                }
            if mode == "export-note":
                return {
                    "note": {
                        "id": "note-1",
                        "account": "iCloud",
                        "folder_path": ["Projects"],
                        "title": "One",
                        "body_html": "<div>Hello</div>",
                        "locked": False,
                        "attachments": [],
                    }
                }
            raise AssertionError(mode)

        with tempfile.TemporaryDirectory() as tmp:
            exit_code = notes_export.main(
                ["export", "--output", tmp, "--account", "iCloud", "--folder", "Projects"],
                bridge_runner=fake_bridge,
                stdout=io.StringIO(),
            )

        self.assertEqual(exit_code, 0)
        self.assertEqual(
            calls,
            [
                ("export-list", {"account": "iCloud", "folder": "Projects"}),
                (
                    "export-note",
                    {
                        "note_id": "note-1",
                        "summaries": [
                            {
                                "id": "note-1",
                                "account": "iCloud",
                                "folder_path": ["Projects"],
                                "title": "One",
                                "locked": False,
                            }
                        ],
                    },
                ),
            ],
        )

    def test_export_fetches_multiple_unlocked_notes_in_batches(self):
        calls = []

        def fake_bridge(mode, **kwargs):
            calls.append((mode, kwargs))
            if mode == "export-list":
                return {
                    "notes": [
                        {
                            "id": "note-1",
                            "account": "iCloud",
                            "folder_path": ["Projects"],
                            "title": "One",
                            "locked": False,
                        },
                        {
                            "id": "note-2",
                            "account": "iCloud",
                            "folder_path": ["Projects"],
                            "title": "Two",
                            "locked": False,
                        },
                    ]
                }
            if mode == "export-notes":
                self.assertEqual(kwargs["note_ids"], ["note-1", "note-2"])
                return {
                    "notes": [
                        {
                            "id": "note-1",
                            "account": "iCloud",
                            "folder_path": ["Projects"],
                            "title": "One",
                            "body_html": "<div>One</div>",
                            "locked": False,
                            "attachments": [],
                        },
                        {
                            "id": "note-2",
                            "account": "iCloud",
                            "folder_path": ["Projects"],
                            "title": "Two",
                            "body_html": "<div>Two</div>",
                            "locked": False,
                            "attachments": [],
                        },
                    ]
                }
            raise AssertionError((mode, kwargs))

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            exit_code = notes_export.main(
                ["export", "--output", tmp],
                bridge_runner=fake_bridge,
                stdout=io.StringIO(),
            )
            self.assertEqual(exit_code, 0)
            self.assertTrue((root / "iCloud/Projects/One.md").exists())
            self.assertTrue((root / "iCloud/Projects/Two.md").exists())
            self.assertEqual(
                calls,
                [
                    ("export-list", {"account": None, "folder": None}),
                    (
                        "export-notes",
                        {
                            "note_ids": ["note-1", "note-2"],
                            "summaries": [
                                {
                                    "id": "note-1",
                                    "account": "iCloud",
                                    "folder_path": ["Projects"],
                                    "title": "One",
                                    "locked": False,
                                },
                                {
                                    "id": "note-2",
                                    "account": "iCloud",
                                    "folder_path": ["Projects"],
                                    "title": "Two",
                                    "locked": False,
                                },
                            ],
                        },
                    ),
                ],
            )

    def test_export_uses_stable_batch_size_for_many_unlocked_notes(self):
        calls = []
        note_summaries = [
            {
                "id": f"note-{index}",
                "account": "iCloud",
                "folder_path": ["Projects"],
                "title": f"Note {index}",
                "locked": False,
            }
            for index in range(1, 26)
        ]

        def fake_bridge(mode, **kwargs):
            calls.append((mode, kwargs))
            if mode == "export-list":
                return {"notes": note_summaries}
            if mode == "export-notes":
                expected_batches = [
                    [f"note-{index}" for index in range(1, 11)],
                    [f"note-{index}" for index in range(11, 21)],
                    [f"note-{index}" for index in range(21, 26)],
                ]
                self.assertIn(kwargs["note_ids"], expected_batches)
                return {
                    "notes": [
                        {
                            "id": summary["id"],
                            "account": summary["account"],
                            "folder_path": summary["folder_path"],
                            "title": summary["title"],
                            "body_html": f"<div>{summary['title']}</div>",
                            "locked": False,
                            "attachments": [],
                        }
                        for summary in note_summaries
                        if summary["id"] in kwargs["note_ids"]
                    ]
                }
            raise AssertionError((mode, kwargs))

        with tempfile.TemporaryDirectory() as tmp:
            exit_code = notes_export.main(
                ["export", "--output", tmp],
                bridge_runner=fake_bridge,
                stdout=io.StringIO(),
            )

        self.assertEqual(exit_code, 0)
        export_note_calls = [call for call in calls if call[0] == "export-notes"]
        self.assertEqual(len(export_note_calls), 3)

    def test_export_command_writes_markdown_assets_and_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            source_dir = root / "bridge-staging"
            source_dir.mkdir()
            staged_attachment = source_dir / "image-1.png"
            staged_attachment.write_bytes(b"fake")
            payload = {
                "notes": [
                    {
                        "account": "iCloud",
                        "folder_path": ["Projects"],
                        "title": "Launch Plan",
                        "body_html": "<div><b>Bold</b></div>",
                        "locked": False,
                        "attachments": [
                            {
                                "filename": "image-1.png",
                                "source_path": str(staged_attachment),
                                "relative_path": "",
                                "is_image": True,
                            }
                        ],
                    },
                    {
                        "account": "iCloud",
                        "folder_path": ["Projects"],
                        "title": "Launch Recap",
                        "body_html": "<div>Done</div>",
                        "locked": False,
                        "attachments": [],
                    }
                ]
            }

            stdout = io.StringIO()
            with mock.patch("scripts.notes_export.time.monotonic", side_effect=[100.0, 165.4]):
                exit_code = notes_export.main(
                    ["export", "--output", str(root)],
                    bridge_runner=lambda mode, **_: payload,
                    stdout=stdout,
                )
            markdown = (root / "iCloud/Projects/Launch Plan.md").read_text()
            asset = root / "iCloud/Projects/Launch Plan.assets/image-1.png"
            report_json = root / "export-report.json"
            report_txt = root / "export-report.txt"

            self.assertEqual(exit_code, 0)
            output = stdout.getvalue()
            self.assertIn("**Bold**", markdown)
            self.assertTrue(asset.exists())
            self.assertTrue(staged_attachment.exists())
            self.assertTrue(report_json.exists())
            self.assertTrue(report_txt.exists())
            report = json.loads(report_json.read_text())
            report_text = report_txt.read_text(encoding="utf-8")
            self.assertEqual(report["exported"], 2)
            self.assertEqual(report["assets_written"], 1)
            self.assertEqual(report["inline_images_written"], 0)
            self.assertEqual(report["output_root"], str(root))
            self.assertEqual(report["duration_seconds"], 65.4)
            self.assertEqual(report["locked_deferred"], 0)
            self.assertEqual(report["locked_exported_after_retry"], 0)
            normalized_output = output.replace("\r", "")
            self.assertIn("正在扫描 Apple Notes... 笔记较多时可能需要一段时间。", normalized_output)
            self.assertIn(f"开始导出 2 条笔记到 {root}", normalized_output)
            self.assertIn("正在导出 1/2...", normalized_output)
            self.assertIn("[1/2] iCloud/Projects/Launch Plan.md", normalized_output)
            self.assertIn("正在导出 2/2...", normalized_output)
            self.assertIn("[2/2] iCloud/Projects/Launch Recap.md", normalized_output)
            self.assertIn("导出完成", normalized_output)
            self.assertIn("已导出笔记: 2", normalized_output)
            self.assertIn("延期锁定笔记: 0", normalized_output)
            self.assertIn("延期后成功导出: 0", normalized_output)
            self.assertIn("已跳过锁定笔记: 0", normalized_output)
            self.assertIn("已导出附件: 1", normalized_output)
            self.assertIn("已提取内嵌图片: 0", normalized_output)
            self.assertIn("总时长: 1m 05s", normalized_output)
            self.assertIn(f"输出目录: {root}", normalized_output)
            self.assertIn(f"报告文件: {report_json}", normalized_output)
            self.assertLess(
                normalized_output.index("[2/2] iCloud/Projects/Launch Recap.md"),
                normalized_output.index("导出完成"),
            )
            self.assertIn("导出完成", report_text)
            self.assertIn("已导出笔记: 2", report_text)
            self.assertIn("延期锁定笔记: 0", report_text)
            self.assertIn("延期后成功导出: 0", report_text)
            self.assertIn("已跳过锁定笔记: 0", report_text)
            self.assertIn("已导出附件: 1", report_text)
            self.assertIn("已提取内嵌图片: 0", report_text)
            self.assertIn("总时长: 1m 05s", report_text)
            self.assertIn(f"输出目录: {root}", report_text)
            self.assertIn("已导出文件:", report_text)
            self.assertIn("iCloud/Projects/Launch Plan.md", report_text)
            self.assertLess(report_text.index("已导出文件:"), report_text.index("导出完成"))

    def test_export_command_flushes_final_summary_to_stdout(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = {
                "notes": [
                    {
                        "account": "iCloud",
                        "folder_path": ["Projects"],
                        "title": "Launch Plan",
                        "body_html": "<div>Done</div>",
                        "locked": False,
                        "attachments": [],
                    }
                ]
            }
            stdout = FlushTrackingStream()

            exit_code = notes_export.main(
                ["export", "--output", tmp],
                bridge_runner=lambda mode, **_: payload,
                stdout=stdout,
            )

            self.assertEqual(exit_code, 0)
            text = stdout.getvalue().replace("\r", "")
            self.assertIn("导出完成", text)
            self.assertIn("输出目录:", text)
            self.assertIn("报告文件:", text)

    def test_export_keeps_completed_files_when_later_note_fetch_fails(self):
        def fake_bridge(mode, **kwargs):
            if mode == "export-list":
                return {
                    "notes": [
                        {
                            "id": "note-1",
                            "account": "iCloud",
                            "folder_path": ["Projects"],
                            "title": "One",
                            "locked": False,
                        },
                        {
                            "id": "note-2",
                            "account": "iCloud",
                            "folder_path": ["Projects"],
                            "title": "Two",
                            "locked": False,
                        },
                    ]
                }
            if mode == "export-notes":
                raise RuntimeError("batch fetch failed")
            if mode == "export-note" and kwargs["note_id"] == "note-1":
                return {
                    "note": {
                        "id": "note-1",
                        "account": "iCloud",
                        "folder_path": ["Projects"],
                        "title": "One",
                        "body_html": "<div>One</div>",
                        "locked": False,
                        "attachments": [],
                    }
                }
            if mode == "export-note" and kwargs["note_id"] == "note-2":
                raise RuntimeError("fetch failed for note-2")
            raise AssertionError((mode, kwargs))

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            stdout = io.StringIO()

            exit_code = notes_export.main(
                ["export", "--output", str(root)],
                bridge_runner=fake_bridge,
                stdout=stdout,
            )

            report = json.loads((root / "export-report.json").read_text(encoding="utf-8"))
            self.assertEqual(exit_code, 0)
            self.assertTrue((root / "iCloud/Projects/One.md").exists())
            self.assertFalse((root / "iCloud/Projects/Two.md").exists())
            self.assertEqual(report["exported"], 1)
            self.assertEqual(report["failed"], 1)
            self.assertEqual(report["failures"][0]["id"], "note-2")
            self.assertIn("fetch failed for note-2", report["failures"][0]["error"])

    def test_export_summary_reports_failures_without_hiding_successes(self):
        def fake_bridge(mode, **kwargs):
            if mode == "export-list":
                return {
                    "notes": [
                        {
                            "id": "note-1",
                            "account": "iCloud",
                            "folder_path": ["Projects"],
                            "title": "One",
                            "locked": False,
                        },
                        {
                            "id": "note-2",
                            "account": "iCloud",
                            "folder_path": ["Projects"],
                            "title": "Two",
                            "locked": False,
                        },
                    ]
                }
            if mode == "export-notes":
                raise RuntimeError("batch fetch failed")
            if mode == "export-note" and kwargs["note_id"] == "note-1":
                return {
                    "note": {
                        "id": "note-1",
                        "account": "iCloud",
                        "folder_path": ["Projects"],
                        "title": "One",
                        "body_html": "<div>One</div>",
                        "locked": False,
                        "attachments": [],
                    }
                }
            if mode == "export-note" and kwargs["note_id"] == "note-2":
                raise RuntimeError("fetch failed for note-2")
            raise AssertionError((mode, kwargs))

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            stdout = io.StringIO()

            exit_code = notes_export.main(
                ["export", "--output", str(root)],
                bridge_runner=fake_bridge,
                stdout=stdout,
            )
            report_text = (root / "export-report.txt").read_text(encoding="utf-8")

            self.assertEqual(exit_code, 0)
            self.assertIn("已导出笔记: 1", stdout.getvalue())
            self.assertIn("导出失败笔记: 1", stdout.getvalue())
            self.assertIn("失败笔记:", report_text)
            self.assertIn("- Two: fetch failed for note-2", report_text)

    def test_export_command_prints_scan_status_before_bridge_work(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = {"notes": []}
            stdout = io.StringIO()

            exit_code = notes_export.main(
                ["export", "--output", tmp],
                bridge_runner=lambda mode, **_: payload,
                stdout=stdout,
            )

            self.assertEqual(exit_code, 0)
            self.assertTrue(
                stdout.getvalue().startswith(
                    "正在扫描 Apple Notes... 笔记较多时可能需要一段时间。\n"
                )
            )

    def test_export_command_extracts_inline_data_images(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            payload = {
                "notes": [
                    {
                        "account": "iCloud",
                        "folder_path": ["Projects"],
                        "title": "Inline",
                        "body_html": (
                            '<div>Before</div><div><img src="data:image/png;base64,ZmFrZQ==" />'
                            "</div><div>After</div>"
                        ),
                        "locked": False,
                        "attachments": [],
                    }
                ]
            }

            exit_code = notes_export.main(
                ["export", "--output", str(root)],
                bridge_runner=lambda mode, **_: payload,
                stdout=io.StringIO(),
            )
            markdown = (root / "iCloud/Projects/Inline.md").read_text(encoding="utf-8")
            inline_asset = root / "iCloud/Projects/Inline.assets/inline-image-1.png"

            self.assertEqual(exit_code, 0)
            self.assertTrue(inline_asset.exists())
            self.assertIn("Before", markdown)
            self.assertIn("After", markdown)
            self.assertIn("![inline-image-1.png](Inline.assets/inline-image-1.png)", markdown)

    def test_export_command_keeps_duplicate_attachment_names_distinct(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            source_dir = root / "bridge-staging"
            source_dir.mkdir()
            staged_attachment_1 = source_dir / "duplicate-1.png"
            staged_attachment_2 = source_dir / "duplicate-2.png"
            staged_attachment_1.write_bytes(b"first")
            staged_attachment_2.write_bytes(b"second")
            payload = {
                "notes": [
                    {
                        "account": "iCloud",
                        "folder_path": ["Projects"],
                        "title": "Duplicate Assets",
                        "body_html": "<div>Assets</div>",
                        "locked": False,
                        "attachments": [
                            {
                                "filename": "image.png",
                                "source_path": str(staged_attachment_1),
                                "relative_path": "",
                                "is_image": True,
                            },
                            {
                                "filename": "image.png",
                                "source_path": str(staged_attachment_2),
                                "relative_path": "",
                                "is_image": True,
                            },
                        ],
                    }
                ]
            }

            exit_code = notes_export.main(
                ["export", "--output", str(root)],
                bridge_runner=lambda mode, **_: payload,
                stdout=io.StringIO(),
            )
            markdown = (root / "iCloud/Projects/Duplicate Assets.md").read_text(
                encoding="utf-8"
            )
            asset_1 = root / "iCloud/Projects/Duplicate Assets.assets/image.png"
            asset_2 = root / "iCloud/Projects/Duplicate Assets.assets/image-2.png"

            self.assertEqual(exit_code, 0)
            self.assertTrue(asset_1.exists())
            self.assertTrue(asset_2.exists())
            self.assertIn("![image.png](Duplicate Assets.assets/image.png)", markdown)
            self.assertIn("![image-2.png](Duplicate Assets.assets/image-2.png)", markdown)

    def test_export_command_removes_managed_staged_attachments_after_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            managed_source_dir = root / "notes-export-staging" / "session-1"
            managed_source_dir.mkdir(parents=True)
            staged_attachment = managed_source_dir / "image-1.png"
            staged_attachment.write_bytes(b"fake")
            payload = {
                "notes": [
                    {
                        "account": "iCloud",
                        "folder_path": ["Projects"],
                        "title": "Managed Staging",
                        "body_html": "<div>Body</div>",
                        "locked": False,
                        "attachments": [
                            {
                                "filename": "image-1.png",
                                "source_path": str(staged_attachment),
                                "relative_path": "",
                                "is_image": True,
                                "managed_source": True,
                            }
                        ],
                    }
                ]
            }

            exit_code = notes_export.main(
                ["export", "--output", str(root)],
                bridge_runner=lambda mode, **_: payload,
                stdout=io.StringIO(),
            )

            self.assertEqual(exit_code, 0)
            self.assertFalse(staged_attachment.exists())
            self.assertFalse(managed_source_dir.exists())
            self.assertTrue(
                (root / "iCloud/Projects/Managed Staging.assets/image-1.png").exists()
            )

    def test_export_command_with_profile_writes_profile_summary_and_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            payloads = {
                "export-list": {
                    "notes": [
                        {
                            "id": "note-1",
                            "account": "iCloud",
                            "folder_path": ["Projects"],
                            "title": "Profiled Note",
                            "locked": False,
                        }
                    ],
                    "profile": {
                        "mode": "export-list",
                        "duration_ms": 12.5,
                        "folder_count": 1,
                        "note_count": 1,
                    },
                },
                "export-note": {
                    "note": {
                        "id": "note-1",
                        "account": "iCloud",
                        "folder_path": ["Projects"],
                        "title": "Profiled Note",
                        "body_html": "<div>Hello</div>",
                        "locked": False,
                        "attachments": [],
                    },
                    "profile": {
                        "mode": "export-note",
                        "duration_ms": 20.0,
                        "note_count": 1,
                        "attachment_count": 0,
                        "metadata_ms": 4.0,
                        "note_lookup_ms": 2.5,
                        "body_ms": 8.0,
                        "plaintext_ms": 3.0,
                        "attachment_list_ms": 1.5,
                        "attachment_stage_ms": 0.0,
                    },
                },
            }

            calls = []

            def fake_bridge(mode, **kwargs):
                calls.append((mode, kwargs))
                return payloads[mode]

            stdout = io.StringIO()
            exit_code = notes_export.main(
                ["export", "--output", str(root), "--profile"],
                bridge_runner=fake_bridge,
                stdout=stdout,
            )

            self.assertEqual(exit_code, 0)
            self.assertEqual(
                calls,
                [
                    ("export-list", {"account": None, "folder": None, "profile": True}),
                    (
                        "export-note",
                        {
                            "note_id": "note-1",
                            "profile": True,
                            "summaries": [
                                {
                                    "id": "note-1",
                                    "account": "iCloud",
                                    "folder_path": ["Projects"],
                                    "title": "Profiled Note",
                                    "locked": False,
                                }
                            ],
                        },
                    ),
                ],
            )
            report = json.loads((root / "export-report.json").read_text(encoding="utf-8"))
            text = stdout.getvalue()
            self.assertIn("性能分析", text)
            self.assertIn("扫描耗时: 12.5 ms", text)
            self.assertIn("取正文耗时: 20.0 ms", text)
            self.assertIn("查找笔记耗时: 2.5 ms", text)
            self.assertIn("正文 body 耗时: 8.0 ms", text)
            self.assertIn("plaintext 耗时: 3.0 ms", text)
            self.assertIn("附件枚举耗时: 1.5 ms", text)
            self.assertEqual(report["profile"]["bridge"]["scan_ms"], 12.5)
            self.assertEqual(report["profile"]["bridge"]["fetch_ms"], 20.0)
            self.assertEqual(report["profile"]["bridge"]["note_lookup_ms"], 2.5)
            self.assertEqual(report["profile"]["bridge"]["body_ms"], 8.0)
            self.assertEqual(report["profile"]["bridge"]["plaintext_ms"], 3.0)
            self.assertEqual(report["profile"]["bridge"]["attachment_list_ms"], 1.5)
            self.assertEqual(report["profile"]["bridge"]["notes_fetched"], 1)

    def test_export_profile_tolerates_null_bridge_timing_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            payloads = {
                "export-list": {
                    "notes": [
                        {
                            "id": "note-1",
                            "account": "iCloud",
                            "folder_path": ["Projects"],
                            "title": "Nullable Profile",
                            "locked": False,
                        }
                    ],
                    "profile": {
                        "mode": "export-list",
                        "duration_ms": 5.0,
                        "folder_count": 1,
                        "note_count": 1,
                    },
                },
                "export-note": {
                    "note": {
                        "id": "note-1",
                        "account": "iCloud",
                        "folder_path": ["Projects"],
                        "title": "Nullable Profile",
                        "body_html": "<div>Hello</div>",
                        "locked": False,
                        "attachments": [],
                    },
                    "profile": {
                        "mode": "export-note",
                        "duration_ms": 10.0,
                        "note_count": 1,
                        "attachment_count": 0,
                        "metadata_ms": None,
                        "note_lookup_ms": None,
                        "body_ms": 4.0,
                        "plaintext_ms": None,
                        "attachment_list_ms": None,
                        "attachment_stage_ms": 0.0,
                    },
                },
            }

            exit_code = notes_export.main(
                ["export", "--output", str(root), "--profile"],
                bridge_runner=lambda mode, **_: payloads[mode],
                stdout=io.StringIO(),
            )

            self.assertEqual(exit_code, 0)
            report = json.loads((root / "export-report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["profile"]["bridge"]["fetch_ms"], 10.0)
            self.assertEqual(report["profile"]["bridge"]["metadata_ms"], 0.0)
            self.assertEqual(report["profile"]["bridge"]["note_lookup_ms"], 0.0)
            self.assertEqual(report["profile"]["bridge"]["plaintext_ms"], 0.0)
            self.assertEqual(report["profile"]["bridge"]["attachment_list_ms"], 0.0)

    def test_export_command_writes_metadata_sidecar_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            payload = {
                "notes": [
                    {
                        "id": "note-1",
                        "account": "iCloud",
                        "folder_path": ["Projects"],
                        "title": "Launch Plan",
                        "body_html": "<div><b>Bold</b></div>",
                        "locked": False,
                        "attachments": [],
                    }
                ]
            }

            exit_code = notes_export.main(
                ["export", "--output", str(root)],
                bridge_runner=lambda mode, **_: payload,
                stdout=io.StringIO(),
            )

            self.assertEqual(exit_code, 0)
            meta_path = root / "iCloud/Projects/Launch Plan.meta.json"
            self.assertTrue(meta_path.exists())
            metadata = json.loads(meta_path.read_text(encoding="utf-8"))
            self.assertEqual(metadata["source_format"], "apple-notes")
            self.assertEqual(metadata["note_id"], "note-1")
            self.assertEqual(metadata["title"], "Launch Plan")
            self.assertEqual(metadata["account"], "iCloud")
            self.assertEqual(metadata["folder_path"], ["Projects"])
            self.assertEqual(metadata["markdown_path"], "Launch Plan.md")
            self.assertEqual(metadata["attachments"], [])
            self.assertIn("exported_at", metadata)

    def test_export_metadata_sidecar_uses_final_deduplicated_basename(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            payload = {
                "notes": [
                    {
                        "id": "note-1",
                        "account": "iCloud",
                        "folder_path": ["Projects"],
                        "title": "Same",
                        "body_html": "<div>One</div>",
                        "locked": False,
                        "attachments": [],
                    },
                    {
                        "id": "note-2",
                        "account": "iCloud",
                        "folder_path": ["Projects"],
                        "title": "Same",
                        "body_html": "<div>Two</div>",
                        "locked": False,
                        "attachments": [],
                    },
                ]
            }

            exit_code = notes_export.main(
                ["export", "--output", str(root)],
                bridge_runner=lambda mode, **_: payload,
                stdout=io.StringIO(),
            )

            self.assertEqual(exit_code, 0)
            self.assertTrue((root / "iCloud/Projects/Same.md").exists())
            self.assertTrue((root / "iCloud/Projects/Same.meta.json").exists())
            self.assertTrue((root / "iCloud/Projects/Same-2.md").exists())
            self.assertTrue((root / "iCloud/Projects/Same-2.meta.json").exists())

    def test_export_does_not_write_raw_html_sidecar_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            payload = {
                "notes": [
                    {
                        "id": "note-1",
                        "account": "iCloud",
                        "folder_path": ["Projects"],
                        "title": "Plain",
                        "body_html": "<div>Hello</div>",
                        "locked": False,
                        "attachments": [],
                    }
                ]
            }

            notes_export.main(
                ["export", "--output", str(root)],
                bridge_runner=lambda mode, **_: payload,
                stdout=io.StringIO(),
            )

            self.assertFalse((root / "iCloud/Projects/Plain.source.html").exists())

    def test_export_writes_raw_html_sidecar_when_requested(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            payload = {
                "notes": [
                    {
                        "id": "note-1",
                        "account": "iCloud",
                        "folder_path": ["Projects"],
                        "title": "Plain",
                        "body_html": "<div>Hello</div>",
                        "locked": False,
                        "attachments": [],
                    }
                ]
            }

            exit_code = notes_export.main(
                ["export", "--output", str(root), "--include-raw-html"],
                bridge_runner=lambda mode, **_: payload,
                stdout=io.StringIO(),
            )

            self.assertEqual(exit_code, 0)
            html_path = root / "iCloud/Projects/Plain.source.html"
            self.assertTrue(html_path.exists())
            self.assertEqual(html_path.read_text(encoding="utf-8"), "<div>Hello</div>")
            metadata = json.loads(
                (root / "iCloud/Projects/Plain.meta.json").read_text(encoding="utf-8")
            )
            self.assertEqual(metadata["source_html_path"], "Plain.source.html")
            report = json.loads((root / "export-report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["metadata_files_written"], 1)
            self.assertEqual(report["raw_html_files_written"], 1)

    def test_export_streaming_writes_report_with_duration_and_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            note_summary = {
                "id": "note-1",
                "account": "iCloud",
                "folder_path": ["Projects"],
                "title": "Profiled Note",
                "locked": False,
            }

            def fetch_note(summary):
                return {
                    "id": summary["id"],
                    "account": summary["account"],
                    "folder_path": summary["folder_path"],
                    "title": summary["title"],
                    "body_html": "<div>profiled</div>",
                    "locked": False,
                    "attachments": [],
                }

            def fetch_notes(summaries):
                return [fetch_note(summaries[0])]

            profile_report = notes_export.create_profile_report(True)
            notes_export.export_streaming(
                [note_summary],
                fetch_note,
                fetch_notes,
                root,
                profile_report=profile_report,
            )

            report_path = root / "export-report.json"
            self.assertTrue(report_path.exists())
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertIn("duration_seconds", report)
            self.assertGreaterEqual(report["duration_seconds"], 0)
            self.assertIn("profile", report)
            self.assertIn("bridge", report["profile"])

    def test_export_command_reads_staged_body_html_from_bridge_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            staged_dir = root / "notes-export-staging" / "body-1"
            staged_dir.mkdir(parents=True)
            staged_body = staged_dir / "body.html"
            staged_body.write_text("<div>From staged body</div>", encoding="utf-8")
            payload = {
                "notes": [
                    {
                        "account": "iCloud",
                        "folder_path": ["Projects"],
                        "title": "Body From File",
                        "body_html": "",
                        "body_html_path": str(staged_body),
                        "managed_body_html": True,
                        "managed_body_html_root": str(staged_dir),
                        "locked": False,
                        "attachments": [],
                    }
                ]
            }

            exit_code = notes_export.main(
                ["export", "--output", str(root)],
                bridge_runner=lambda mode, **_: payload,
                stdout=io.StringIO(),
            )

            self.assertEqual(exit_code, 0)
            markdown = (root / "iCloud/Projects/Body From File.md").read_text(encoding="utf-8")
            self.assertIn("From staged body", markdown)
            self.assertFalse(staged_body.exists())


if __name__ == "__main__":
    unittest.main()
