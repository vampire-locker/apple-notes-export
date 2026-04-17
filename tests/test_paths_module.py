import pathlib
import tempfile
import unittest

from scripts import paths


class PathsModuleTests(unittest.TestCase):
    def test_sanitize_component_normalizes_invalid_characters(self):
        self.assertEqual(
            paths.sanitize_component("Plan: launch/alpha?"),
            "Plan launch-alpha",
        )

    def test_build_sidecar_paths_uses_expected_suffixes(self):
        md_path = pathlib.Path("/tmp/Launch Plan.md")

        sidecars = paths.build_sidecar_paths(md_path)

        self.assertEqual(sidecars["metadata"], pathlib.Path("/tmp/Launch Plan.meta.json"))
        self.assertEqual(sidecars["raw_html"], pathlib.Path("/tmp/Launch Plan.source.html"))

    def test_build_note_paths_keeps_duplicate_names_stable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            note = {
                "account": "iCloud",
                "folder_path": ["Projects", "Q2/Launch"],
                "title": "Plan: launch/alpha?",
            }

            seen_paths = set()
            md_path_1, assets_dir_1 = paths.build_note_paths(root, note, seen_paths)
            md_path_2, _ = paths.build_note_paths(root, note, seen_paths)

            self.assertEqual(
                md_path_1.relative_to(root).as_posix(),
                "iCloud/Projects/Q2-Launch/Plan launch-alpha.md",
            )
            self.assertEqual(
                assets_dir_1.relative_to(root).as_posix(),
                "iCloud/Projects/Q2-Launch/Plan launch-alpha.assets",
            )
            self.assertEqual(
                md_path_2.relative_to(root).as_posix(),
                "iCloud/Projects/Q2-Launch/Plan launch-alpha-2.md",
            )


if __name__ == "__main__":
    unittest.main()
