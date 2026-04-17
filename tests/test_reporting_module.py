import json
import pathlib
import tempfile
import unittest

from scripts import reporting


class ReportingModuleTests(unittest.TestCase):
    def test_format_duration_keeps_existing_output_shapes(self):
        self.assertEqual(reporting.format_duration(5.2), "5s")
        self.assertEqual(reporting.format_duration(65.4), "1m 05s")
        self.assertEqual(reporting.format_duration(3661.0), "1h 01m 01s")

    def test_notes_export_exposes_duration_helper(self):
        import scripts.notes_export as notes_export

        self.assertTrue(hasattr(notes_export, "format_duration"))
        self.assertEqual(notes_export.format_duration(5.2), "5s")

    def test_finalize_profile_report_rounds_float_values(self):
        profile = {
            "bridge": {"scan_ms": 1.234, "notes_listed": 3},
            "python": {"markdown_write_ms": 7.89},
        }

        finalized = reporting.finalize_profile_report(profile)

        self.assertEqual(finalized["bridge"]["scan_ms"], 1.2)
        self.assertEqual(finalized["bridge"]["notes_listed"], 3)
        self.assertEqual(finalized["python"]["markdown_write_ms"], 7.9)

    def test_write_report_creates_both_report_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            report = {
                "output_root": str(root),
                "exported": 1,
                "failed": 0,
                "failures": [],
                "files": ["iCloud/Projects/One.md"],
                "locked_skipped": 0,
                "assets_written": 0,
                "inline_images_written": 0,
                "metadata_files_written": 1,
                "raw_html_files_written": 0,
                "duration_seconds": 5.2,
            }

            reporting.write_report(root, report)

            self.assertTrue((root / "export-report.json").exists())
            self.assertTrue((root / "export-report.txt").exists())
            payload = json.loads((root / "export-report.json").read_text(encoding="utf-8"))
            text = (root / "export-report.txt").read_text(encoding="utf-8")
            self.assertEqual(payload["exported"], 1)
            self.assertIn("导出完成", text)
            self.assertIn("已导出元数据: 1", text)
            self.assertLess(text.index("已导出文件:"), text.index("导出完成"))
