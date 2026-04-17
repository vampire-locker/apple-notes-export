import pathlib
import unittest

from scripts import bridge


class BridgeModuleTests(unittest.TestCase):
    def test_notes_export_re_exports_bridge_script_path(self):
        from scripts import notes_export

        self.assertTrue(hasattr(notes_export, "BRIDGE_SCRIPT_PATH"))
        self.assertEqual(notes_export.BRIDGE_SCRIPT_PATH.name, "notes_bridge.js")

    def test_run_bridge_passes_profile_and_note_ids(self):
        captured = {}
        bridge_path = pathlib.Path(bridge.__file__).with_name("notes_bridge.js")

        def fake_subprocess(argv, capture_output, text):
            captured["argv"] = argv

            class Result:
                stdout = '{"notes": []}'
                stderr = ""
                returncode = 0

            return Result()

        bridge.run_bridge(
            "export-notes",
            note_ids=["note-1", "note-2"],
            summaries=[{"id": "note-1"}, {"id": "note-2"}],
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
                "export-notes",
                "--profile",
                "--summaries-json",
                '[{"id": "note-1"}, {"id": "note-2"}]',
                "--note-id",
                "note-1",
                "--note-id",
                "note-2",
            ],
        )

    def test_run_bridge_maps_apple_events_environment_error(self):
        def fake_subprocess(argv, capture_output, text):
            class Result:
                stdout = ""
                stderr = "Connection invalid (-1701)"
                returncode = 1

            return Result()

        with self.assertRaisesRegex(RuntimeError, "Apple Events automation is unavailable"):
            bridge.run_bridge("preview", subprocess_run=fake_subprocess)
