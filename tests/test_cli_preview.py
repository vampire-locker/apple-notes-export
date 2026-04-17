import io
import json
import pathlib
import tempfile
import unittest
from unittest import mock

from scripts import notes_export


class PreviewCommandTests(unittest.TestCase):
    def test_parser_help_describes_preview_and_export_usage(self):
        help_text = notes_export.build_parser().format_help()

        self.assertIn("Preview Apple Notes folders", help_text)
        self.assertIn("Export Apple Notes", help_text)
        self.assertIn("preview", help_text)
        self.assertIn("export", help_text)

    def test_preview_does_not_require_output(self):
        payload = {"accounts": [{"name": "iCloud", "folders": []}]}
        stdout = io.StringIO()

        exit_code = notes_export.main(
            ["preview"],
            bridge_runner=lambda mode, **_: payload,
            stdout=stdout,
        )

        self.assertEqual(exit_code, 0)
        self.assertIn("Account: iCloud", stdout.getvalue())

    def test_preview_omits_counts_by_default(self):
        payload = {
            "accounts": [
                {
                    "name": "iCloud",
                    "folders": [
                        {
                            "path": ["Projects"],
                            "note_count": None,
                        }
                    ],
                }
            ]
        }
        stdout = io.StringIO()

        exit_code = notes_export.main(
            ["preview"],
            bridge_runner=lambda mode, **_: payload,
            stdout=stdout,
        )

        self.assertEqual(exit_code, 0)
        self.assertIn("Projects", stdout.getvalue())
        self.assertNotIn("notes=", stdout.getvalue())

    def test_preview_formats_folder_counts(self):
        payload = {
            "accounts": [
                {
                    "name": "iCloud",
                    "folders": [
                        {
                            "path": ["Projects"],
                            "note_count": 2,
                        }
                    ],
                }
            ]
        }
        stdout = io.StringIO()

        exit_code = notes_export.main(
            ["preview", "--count-notes", "--account", "iCloud", "--folder", "Projects"],
            bridge_runner=lambda mode, **_: payload,
            stdout=stdout,
        )

        self.assertEqual(exit_code, 0)
        text = stdout.getvalue()
        self.assertIn("iCloud", text)
        self.assertIn("Projects", text)
        self.assertIn("notes=2", text)
        self.assertIn("Total notes: 2", text)
        self.assertNotIn("locked=", text)
        self.assertNotIn("attachments=", text)

    def test_preview_formats_scoped_total_note_count_across_accounts(self):
        payload = {
            "accounts": [
                {
                    "name": "iCloud",
                    "folders": [
                        {
                            "path": ["Projects"],
                            "note_count": 2,
                        },
                        {
                            "path": ["Inbox"],
                            "note_count": 3,
                        },
                    ],
                },
                {
                    "name": "On My Mac",
                    "folders": [
                        {
                            "path": ["Archive"],
                            "note_count": 4,
                        }
                    ],
                },
            ]
        }
        stdout = io.StringIO()

        exit_code = notes_export.main(
            ["preview", "--count-notes"],
            bridge_runner=lambda mode, **_: payload,
            stdout=stdout,
        )

        self.assertEqual(exit_code, 0)
        self.assertIn("Total notes: 9", stdout.getvalue())

    def test_preview_returns_nonzero_and_prints_bridge_error(self):
        stdout = io.StringIO()

        exit_code = notes_export.main(
            ["preview"],
            bridge_runner=lambda mode, **_: (_ for _ in ()).throw(
                RuntimeError("Apple Events automation is unavailable in this execution environment.")
            ),
            stdout=stdout,
        )

        self.assertEqual(exit_code, 1)
        self.assertIn("Apple Events automation is unavailable", stdout.getvalue())

    def test_resolve_cli_version_prefers_installed_distribution(self):
        with mock.patch("scripts.notes_export.importlib_metadata.version", return_value="0.1.0"):
            version = notes_export.resolve_cli_version()

        self.assertEqual(version, "0.1.0")

    def test_resolve_cli_version_falls_back_to_pyproject(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            pyproject_path = root / "pyproject.toml"
            pyproject_path.write_text(
                '[project]\nname = "apple-notes-export"\nversion = "9.9.9"\n',
                encoding="utf-8",
            )

            with mock.patch(
                "scripts.notes_export.importlib_metadata.version",
                side_effect=notes_export.importlib_metadata.PackageNotFoundError,
            ):
                version = notes_export.resolve_cli_version(pyproject_path=pyproject_path)

        self.assertEqual(version, "9.9.9")

    def test_version_flag_prints_cli_version(self):
        stdout = io.StringIO()

        with mock.patch("scripts.notes_export.resolve_cli_version", return_value="1.2.3"):
            with self.assertRaises(SystemExit) as exc:
                with mock.patch("sys.stdout", stdout):
                    notes_export.build_parser().parse_args(["--version"])

        self.assertEqual(exc.exception.code, 0)
        self.assertEqual(stdout.getvalue().strip(), "notes-export 1.2.3")


class BridgeRunnerTests(unittest.TestCase):
    def test_export_subcommand_help_mentions_output_directory(self):
        parser = notes_export.build_parser()
        preview_parser = parser._subparsers._group_actions[0].choices["preview"]
        export_parser = parser._subparsers._group_actions[0].choices["export"]

        self.assertIn("--count-notes", preview_parser.format_help())
        self.assertIn("Include note counts", preview_parser.format_help())
        self.assertIn("--output", export_parser.format_help())
        self.assertIn("--profile", export_parser.format_help())
        self.assertIn("--include-raw-html", export_parser.format_help())
        self.assertIn("raw HTML sidecar", export_parser.format_help())
        self.assertIn("Output directory", export_parser.format_help())

    def test_export_parser_accepts_include_raw_html_flag(self):
        parser = notes_export.build_parser()

        args = parser.parse_args(["export", "--output", "./exports", "--include-raw-html"])

        self.assertTrue(args.include_raw_html)

    def test_run_bridge_passes_count_notes_flag(self):
        captured = {}
        bridge_path = pathlib.Path(notes_export.__file__).with_name("notes_bridge.js")

        def fake_subprocess(argv, capture_output, text):
            captured["argv"] = argv

            class Result:
                stdout = '{"accounts": []}'
                stderr = ""
                returncode = 0

            return Result()

        notes_export.run_bridge(
            "preview",
            count_notes=True,
            subprocess_run=fake_subprocess,
        )

        self.assertEqual(
            captured["argv"],
            [
                "osascript",
                "-l",
                "JavaScript",
                str(bridge_path),
                "preview",
                "--count-notes",
            ],
        )

    def test_run_bridge_passes_folder_filter_without_account(self):
        captured = {}
        bridge_path = pathlib.Path(notes_export.__file__).with_name("notes_bridge.js")

        def fake_subprocess(argv, capture_output, text):
            captured["argv"] = argv

            class Result:
                stdout = '{"accounts": []}'
                stderr = ""
                returncode = 0

            return Result()

        notes_export.run_bridge(
            "preview",
            folder="Projects/Subfolder",
            subprocess_run=fake_subprocess,
        )

        self.assertEqual(
            captured["argv"],
            [
                "osascript",
                "-l",
                "JavaScript",
                str(bridge_path),
                "preview",
                "--folder",
                "Projects/Subfolder",
            ],
        )

    def test_run_bridge_passes_profile_flag(self):
        captured = {}
        bridge_path = pathlib.Path(notes_export.__file__).with_name("notes_bridge.js")

        def fake_subprocess(argv, capture_output, text):
            captured["argv"] = argv

            class Result:
                stdout = '{"notes": []}'
                stderr = ""
                returncode = 0

            return Result()

        notes_export.run_bridge(
            "export-list",
            profile=True,
            subprocess_run=fake_subprocess,
        )

        self.assertEqual(
            captured["argv"],
            [
                "osascript",
                "-l",
                "JavaScript",
                str(bridge_path),
                "export-list",
                "--profile",
            ],
        )

    def test_run_bridge_passes_summary_metadata_and_plaintext_flag(self):
        captured = {}
        bridge_path = pathlib.Path(notes_export.__file__).with_name("notes_bridge.js")
        summaries = [
            {
                "id": "note-1",
                "account": "iCloud",
                "folder_path": ["Projects"],
                "title": "One",
                "locked": True,
            }
        ]

        def fake_subprocess(argv, capture_output, text):
            captured["argv"] = argv

            class Result:
                stdout = '{"note": {"id": "note-1", "body_html": "<div>Hello</div>", "attachments": []}}'
                stderr = ""
                returncode = 0

            return Result()

        notes_export.run_bridge(
            "export-note",
            note_id="note-1",
            summaries=summaries,
            include_plaintext=True,
            subprocess_run=fake_subprocess,
        )

        self.assertEqual(
            captured["argv"],
            [
                "osascript",
                "-l",
                "JavaScript",
                str(bridge_path),
                "export-note",
                "--include-plaintext",
                "--summaries-json",
                json.dumps(summaries, ensure_ascii=False),
                "--note-id",
                "note-1",
            ],
        )

    def test_run_bridge_resolves_bridge_script_relative_to_module(self):
        captured = {}

        def fake_subprocess(argv, capture_output, text):
            captured["argv"] = argv

            class Result:
                stdout = '{"accounts": []}'
                stderr = ""
                returncode = 0

            return Result()

        notes_export.run_bridge("preview", subprocess_run=fake_subprocess)

        self.assertEqual(
            pathlib.Path(captured["argv"][3]),
            pathlib.Path(notes_export.__file__).with_name("notes_bridge.js"),
        )

    def test_run_bridge_parses_json_from_osascript(self):
        fixture_path = pathlib.Path("tests/fixtures/preview_payload.json")
        fixture_text = fixture_path.read_text()

        def fake_subprocess(argv, capture_output, text):
            class Result:
                stdout = fixture_text
                stderr = ""
                returncode = 0

            return Result()

        payload = notes_export.run_bridge("preview", subprocess_run=fake_subprocess)

        self.assertEqual(payload["accounts"][0]["name"], "iCloud")
        self.assertEqual(payload["accounts"][0]["folders"][0]["path"], ["Projects"])

    def test_run_bridge_accepts_single_note_payload(self):
        fixture_text = (
            '{"note": {"id": "note-1", "account": "iCloud", "folder_path": ["Projects"], '
            '"title": "One", "body_html": "<div>Hello</div>", "locked": false, "attachments": []}}'
        )

        def fake_subprocess(argv, capture_output, text):
            class Result:
                stdout = fixture_text
                stderr = ""
                returncode = 0

            return Result()

        payload = notes_export.run_bridge("export-note", subprocess_run=fake_subprocess)

        self.assertEqual(payload["note"]["id"], "note-1")

    def test_run_bridge_passes_multiple_note_ids_for_batch_fetch(self):
        argv_seen = None
        bridge_path = pathlib.Path(notes_export.__file__).with_name("notes_bridge.js")
        fixture_text = (
            '{"notes": [{"id": "note-1", "account": "iCloud", "folder_path": ["Projects"], '
            '"title": "One", "body_html": "<div>Hello</div>", "locked": false, "attachments": []}, '
            '{"id": "note-2", "account": "iCloud", "folder_path": ["Projects"], '
            '"title": "Two", "body_html": "<div>World</div>", "locked": false, "attachments": []}]}'
        )

        def fake_subprocess(argv, capture_output, text):
            nonlocal argv_seen
            argv_seen = argv

            class Result:
                stdout = fixture_text
                stderr = ""
                returncode = 0

            return Result()

        payload = notes_export.run_bridge(
            "export-notes",
            note_ids=["note-1", "note-2"],
            subprocess_run=fake_subprocess,
        )

        self.assertEqual(payload["notes"][0]["id"], "note-1")
        self.assertEqual(
            argv_seen,
            [
                "osascript",
                "-l",
                "JavaScript",
                str(bridge_path),
                "export-notes",
                "--note-id",
                "note-1",
                "--note-id",
                "note-2",
            ],
        )

    def test_run_bridge_surfaces_automation_failure_clearly(self):
        def fake_subprocess(argv, capture_output, text):
            class Result:
                stdout = ""
                stderr = "Connection invalid\nscripts/notes_bridge.js: execution error: Error: Error: 缺少参数。 (-1701)"
                returncode = 1

            return Result()

        with self.assertRaisesRegex(
            RuntimeError,
            "Apple Events automation is unavailable in this execution environment",
        ):
            notes_export.run_bridge("preview", subprocess_run=fake_subprocess)


if __name__ == "__main__":
    unittest.main()
