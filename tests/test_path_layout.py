import pathlib
import tempfile
import unittest

from scripts import notes_export


class PathLayoutTests(unittest.TestCase):
    def test_note_and_assets_paths_are_sanitized_and_stable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            note = {
                "account": "iCloud",
                "folder_path": ["Projects", "Q2/Launch"],
                "title": "Plan: launch/alpha?",
            }

            seen_paths = set()
            md_path, assets_dir = notes_export.build_note_paths(root, note, seen_paths)
            md_path_2, _ = notes_export.build_note_paths(root, note, seen_paths)

            self.assertEqual(
                md_path.relative_to(root).as_posix(),
                "iCloud/Projects/Q2-Launch/Plan launch-alpha.md",
            )
            self.assertEqual(
                assets_dir.relative_to(root).as_posix(),
                "iCloud/Projects/Q2-Launch/Plan launch-alpha.assets",
            )
            self.assertEqual(
                md_path_2.relative_to(root).as_posix(),
                "iCloud/Projects/Q2-Launch/Plan launch-alpha-2.md",
            )

    def test_notes_export_exposes_path_helpers(self):
        self.assertEqual(
            notes_export.sanitize_component("Plan: launch/alpha?"),
            "Plan launch-alpha",
        )

        seen_paths = set()
        base_path = pathlib.Path("/tmp/Example Note.md")
        first_path = notes_export.unique_path(base_path, seen_paths)
        self.assertEqual(first_path, base_path)
        second_path = notes_export.unique_path(base_path, seen_paths)
        self.assertEqual(second_path, pathlib.Path("/tmp/Example Note-2.md"))

        sidecars = notes_export.build_sidecar_paths(first_path)
        self.assertEqual(sidecars["metadata"], pathlib.Path("/tmp/Example Note.meta.json"))
        self.assertEqual(sidecars["raw_html"], pathlib.Path("/tmp/Example Note.source.html"))


if __name__ == "__main__":
    unittest.main()
