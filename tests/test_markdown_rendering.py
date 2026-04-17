import pathlib
import tempfile
import unittest

from scripts import notes_export
from scripts import rendering


class RenderingModuleTests(unittest.TestCase):
    def test_extract_inline_images_writes_assets_and_rewrites_markdown_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            assets_dir = root / "Inline.assets"
            body_html = (
                '<div>Before</div>'
                '<div><img src="data:image/png;base64,ZmFrZQ==" /></div>'
                '<div>After</div>'
            )

            seen_paths = set()
            rewritten_html, count = rendering.extract_inline_images(
                body_html,
                assets_dir,
                assets_dir.name,
                seen_paths,
            )

            self.assertEqual(count, 1)
            self.assertTrue((assets_dir / "inline-image-1.png").exists())
            self.assertIn(
                "![inline-image-1.png](Inline.assets/inline-image-1.png)",
                rewritten_html,
            )


class MarkdownRenderingTests(unittest.TestCase):
    def test_render_note_markdown_keeps_common_formatting_and_assets(self):
        note = {
            "body_html": "<div><b>Bold</b><br/><ul><li>One</li></ul></div>",
            "attachments": [
                {
                    "filename": "image-1.png",
                    "relative_path": "Launch Plan.assets/image-1.png",
                    "is_image": True,
                },
                {
                    "filename": "brief.pdf",
                    "relative_path": "Launch Plan.assets/brief.pdf",
                    "is_image": False,
                },
            ],
        }

        markdown = notes_export.render_note_markdown(note)

        self.assertIn("**Bold**", markdown)
        self.assertIn("- One", markdown)
        self.assertIn("![image-1.png](Launch Plan.assets/image-1.png)", markdown)
        self.assertIn("[brief.pdf](Launch Plan.assets/brief.pdf)", markdown)

    def test_render_note_markdown_converts_basic_table_to_markdown(self):
        note = {
            "body_html": (
                "<div>Before</div>"
                "<table><tr><th>Compiler</th><th>Lang</th></tr>"
                "<tr><td>LLVM</td><td>C++</td></tr></table>"
                "<div>After</div>"
            ),
            "attachments": [],
        }

        markdown = notes_export.render_note_markdown(note)

        self.assertIn("Before", markdown)
        self.assertIn("| Compiler | Lang |", markdown)
        self.assertIn("| --- | --- |", markdown)
        self.assertIn("| LLVM | C++ |", markdown)
        self.assertIn("After", markdown)

    def test_render_note_markdown_decodes_html_entities_in_text(self):
        note = {
            "body_html": "<div>他说：&quot;Hello&quot; &amp; goodbye</div>",
            "attachments": [],
        }

        markdown = notes_export.render_note_markdown(note)

        self.assertIn('他说："Hello" & goodbye', markdown)


if __name__ == "__main__":
    unittest.main()
