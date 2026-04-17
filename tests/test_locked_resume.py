import pathlib
import tempfile
import unittest
import io

from scripts import notes_export


class TtyStringIO(io.StringIO):
    def isatty(self):
        return True


class LockedResumeTests(unittest.TestCase):
    def test_locked_note_text_prompt_supports_skip_all(self):
        stdout = io.StringIO()
        stdin = io.StringIO("skip-all\n")

        action = notes_export.prompt_for_locked_note(
            {"title": "Locked Note", "account": "iCloud", "folder_path": ["Projects"]},
            stdin=stdin,
            stdout=stdout,
        )

        self.assertEqual(action, "skip_all")
        self.assertIn("跳过全部锁定笔记", stdout.getvalue())

    def test_locked_note_tty_prompt_supports_arrow_key_menu(self):
        stdout = TtyStringIO()
        stdin = TtyStringIO()
        keys = iter(["\x1b[B", "\x1b[B", "\r"])

        action = notes_export.prompt_for_locked_note(
            {"title": "Locked Note", "account": "iCloud", "folder_path": ["Projects"]},
            stdin=stdin,
            stdout=stdout,
            read_key=lambda _stdin: next(keys),
        )

        self.assertEqual(action, "skip_all")
        self.assertIn("跳过全部锁定笔记", stdout.getvalue())

    def test_deferred_locked_prompt_defaults_to_finish_on_eof(self):
        stdout = io.StringIO()
        stdin = io.StringIO("")

        action = notes_export.prompt_for_deferred_locked_notes(
            [{"id": "locked-1", "title": "Locked Note"}],
            stdin=stdin,
            stdout=stdout,
        )

        self.assertEqual(action, "finish")
        self.assertIn("已延期 1 条锁定笔记。", stdout.getvalue())

    def test_locked_notes_are_deferred_until_final_retry_phase(self):
        calls = []

        def fake_bridge(mode, **kwargs):
            calls.append((mode, kwargs))
            if mode == "export-list":
                return {
                    "notes": [
                        {
                            "id": "locked-1",
                            "account": "iCloud",
                            "folder_path": ["Projects"],
                            "title": "Locked Note",
                            "locked": True,
                        },
                        {
                            "id": "open-1",
                            "account": "iCloud",
                            "folder_path": ["Projects"],
                            "title": "Open Note",
                            "locked": False,
                        },
                    ]
                }
            if mode == "export-note" and kwargs["note_id"] == "open-1":
                return {
                    "note": {
                        "id": "open-1",
                        "account": "iCloud",
                        "folder_path": ["Projects"],
                        "title": "Open Note",
                        "body_html": "<div>Visible</div>",
                        "locked": False,
                        "attachments": [],
                    }
                }
            raise AssertionError((mode, kwargs))

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            stdout = io.StringIO()
            stdin = io.StringIO("finish\n")

            exit_code = notes_export.main(
                ["export", "--output", str(root)],
                bridge_runner=fake_bridge,
                stdout=stdout,
                stdin=stdin,
            )

            self.assertEqual(exit_code, 0)
            self.assertTrue((root / "iCloud/Projects/Open Note.md").exists())
            self.assertFalse((root / "iCloud/Projects/Locked Note.md").exists())
            self.assertNotIn("遇到锁定笔记: Locked Note", stdout.getvalue())
            self.assertIn("已延期 1 条锁定笔记。", stdout.getvalue())
            self.assertEqual(
                calls,
                [
                    ("export-list", {"account": None, "folder": None}),
                    (
                        "export-note",
                        {
                            "note_id": "open-1",
                            "summaries": [
                                {
                                    "id": "open-1",
                                    "account": "iCloud",
                                    "folder_path": ["Projects"],
                                    "title": "Open Note",
                                    "locked": False,
                                }
                            ],
                        },
                    ),
                ],
            )

    def test_locked_notes_do_not_interrupt_main_export_progress(self):
        payload = {
            "notes": [
                {
                    "id": "locked-1",
                    "account": "iCloud",
                    "folder_path": ["Projects"],
                    "title": "Locked Note",
                    "body_html": "<div>Secret</div>",
                    "locked": True,
                    "attachments": [],
                },
                {
                    "id": "open-1",
                    "account": "iCloud",
                    "folder_path": ["Projects"],
                    "title": "Open Note",
                    "body_html": "<div>Visible</div>",
                    "locked": False,
                    "attachments": [],
                },
            ]
        }

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            stdout = io.StringIO()
            stdin = io.StringIO("finish\n")

            exit_code = notes_export.main(
                ["export", "--output", str(root)],
                bridge_runner=lambda mode, **_: payload,
                stdout=stdout,
                stdin=stdin,
            )

            self.assertEqual(exit_code, 0)
            normalized = stdout.getvalue().replace("\r", "")
            self.assertIn("正在导出 1/2...\n[1/2] 已延期锁定笔记: Locked Note", normalized)
            self.assertNotIn("遇到锁定笔记:", normalized)

    def test_locked_note_creates_state_file_and_skips_until_resume(self):
        payload = {
            "notes": [
                {
                    "account": "iCloud",
                    "folder_path": ["Projects"],
                    "title": "Locked Note",
                    "body_html": "<div>Secret</div>",
                    "locked": True,
                    "attachments": [],
                }
            ]
        }

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            state_path = root / ".notes-export.state.json"
            report = notes_export.export_payload(
                payload,
                root,
                state_path=state_path,
                lock_handler=lambda note: "skip",
            )

            self.assertTrue(state_path.exists())
            self.assertEqual(report["locked_skipped"], 1)
            self.assertIn("Locked Note", state_path.read_text())

    def test_still_locked_deferred_note_is_not_exported_blank_after_final_finish(self):
        calls = []

        def fake_bridge(mode, **kwargs):
            calls.append((mode, kwargs))
            if mode == "export-list":
                return {
                    "notes": [
                        {
                            "id": "locked-1",
                            "account": "iCloud",
                            "folder_path": ["Projects"],
                            "title": "Locked Note",
                            "locked": True,
                        }
                    ]
                }
            if mode == "export-note" and kwargs["note_id"] == "locked-1":
                return {
                    "note": {
                        "id": "locked-1",
                        "account": "iCloud",
                        "folder_path": ["Projects"],
                        "title": "Locked Note",
                        "body_html": "",
                        "locked": True,
                        "attachments": [],
                    }
                }
            raise AssertionError((mode, kwargs))

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            stdout = io.StringIO()
            stdin = io.StringIO("finish\n")

            exit_code = notes_export.main(
                ["export", "--output", str(root)],
                bridge_runner=fake_bridge,
                stdout=stdout,
                stdin=stdin,
            )

            report = (root / "export-report.json").read_text(encoding="utf-8")
            self.assertEqual(exit_code, 0)
            self.assertFalse((root / "iCloud/Projects/Locked Note.md").exists())
            self.assertIn('"locked_skipped": 1', report)
            self.assertEqual(
                calls,
                [
                    ("export-list", {"account": None, "folder": None}),
                ],
            )

    def test_still_locked_deferred_note_with_eof_stdin_finishes_and_prints_summary(self):
        calls = []

        def fake_bridge(mode, **kwargs):
            calls.append((mode, kwargs))
            if mode == "export-list":
                return {
                    "notes": [
                        {
                            "id": "locked-1",
                            "account": "iCloud",
                            "folder_path": ["Projects"],
                            "title": "Locked Note",
                            "locked": True,
                        }
                    ]
                }
            if mode == "export-note" and kwargs["note_id"] == "locked-1":
                return {
                    "note": {
                        "id": "locked-1",
                        "account": "iCloud",
                        "folder_path": ["Projects"],
                        "title": "Locked Note",
                        "body_html": "",
                        "plaintext": "",
                        "locked": True,
                        "attachments": [],
                    }
                }
            raise AssertionError((mode, kwargs))

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            stdout = io.StringIO()
            stdin = io.StringIO("")

            exit_code = notes_export.main(
                ["export", "--output", str(root)],
                bridge_runner=fake_bridge,
                stdout=stdout,
                stdin=stdin,
            )

            normalized = stdout.getvalue().replace("\r", "")
            self.assertEqual(exit_code, 0)
            self.assertFalse((root / "iCloud/Projects/Locked Note.md").exists())
            self.assertIn("导出完成", normalized)
            self.assertIn("已跳过锁定笔记: 1", normalized)

    def test_deferred_locked_notes_can_finish_without_final_retry(self):
        calls = []

        def fake_bridge(mode, **kwargs):
            calls.append((mode, kwargs))
            if mode == "export-list":
                return {
                    "notes": [
                        {
                            "id": "locked-1",
                            "account": "iCloud",
                            "folder_path": ["Projects"],
                            "title": "Locked One",
                            "locked": True,
                        },
                        {
                            "id": "open-1",
                            "account": "iCloud",
                            "folder_path": ["Projects"],
                            "title": "Open Note",
                            "locked": False,
                        },
                        {
                            "id": "locked-2",
                            "account": "iCloud",
                            "folder_path": ["Projects"],
                            "title": "Locked Two",
                            "locked": True,
                        },
                    ]
                }
            if mode == "export-note" and kwargs["note_id"] == "open-1":
                return {
                    "note": {
                        "id": "open-1",
                        "account": "iCloud",
                        "folder_path": ["Projects"],
                        "title": "Open Note",
                        "body_html": "<div>Visible</div>",
                        "locked": False,
                        "attachments": [],
                    }
                }
            raise AssertionError((mode, kwargs))

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            stdout = io.StringIO()
            stdin = io.StringIO("finish\n")

            exit_code = notes_export.main(
                ["export", "--output", str(root)],
                bridge_runner=fake_bridge,
                stdout=stdout,
                stdin=stdin,
            )

            report = (root / "export-report.json").read_text(encoding="utf-8")
            self.assertEqual(exit_code, 0)
            self.assertTrue((root / "iCloud/Projects/Open Note.md").exists())
            self.assertFalse((root / "iCloud/Projects/Locked One.md").exists())
            self.assertFalse((root / "iCloud/Projects/Locked Two.md").exists())
            self.assertIn('"locked_deferred": 2', report)
            self.assertIn('"locked_skipped": 2', report)
            self.assertEqual(stdout.getvalue().count("遇到锁定笔记:"), 0)
            self.assertIn("已延期 2 条锁定笔记。", stdout.getvalue())
            self.assertEqual(
                calls,
                [
                    ("export-list", {"account": None, "folder": None}),
                    (
                        "export-note",
                        {
                            "note_id": "open-1",
                            "summaries": [
                                {
                                    "id": "open-1",
                                    "account": "iCloud",
                                    "folder_path": ["Projects"],
                                    "title": "Open Note",
                                    "locked": False,
                                }
                            ],
                        },
                    ),
                ],
            )

    def test_deferred_locked_notes_can_retry_them_after_unlocking(self):
        fetch_counts = {"locked-1": 0, "locked-2": 0}

        def fake_bridge(mode, **kwargs):
            if mode == "export-list":
                return {
                    "notes": [
                        {
                            "id": "locked-1",
                            "account": "iCloud",
                            "folder_path": ["Projects"],
                            "title": "Locked One",
                            "locked": True,
                        },
                        {
                            "id": "open-1",
                            "account": "iCloud",
                            "folder_path": ["Projects"],
                            "title": "Open Note",
                            "locked": False,
                        },
                        {
                            "id": "locked-2",
                            "account": "iCloud",
                            "folder_path": ["Projects"],
                            "title": "Locked Two",
                            "locked": True,
                        },
                    ]
                }
            if mode == "export-note" and kwargs["note_id"] == "open-1":
                return {
                    "note": {
                        "id": "open-1",
                        "account": "iCloud",
                        "folder_path": ["Projects"],
                        "title": "Open Note",
                        "body_html": "<div>Visible</div>",
                        "locked": False,
                        "attachments": [],
                    }
                }
            if mode == "export-note" and kwargs["note_id"] in fetch_counts:
                fetch_counts[kwargs["note_id"]] += 1
                return {
                    "note": {
                        "id": kwargs["note_id"],
                        "account": "iCloud",
                        "folder_path": ["Projects"],
                        "title": "Locked One" if kwargs["note_id"] == "locked-1" else "Locked Two",
                        "body_html": "<div>Unlocked</div>",
                        "plaintext": "Unlocked",
                        "locked": True,
                        "attachments": [],
                    }
                }
            raise AssertionError((mode, kwargs))

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            stdout = io.StringIO()
            stdin = io.StringIO("\n")

            exit_code = notes_export.main(
                ["export", "--output", str(root)],
                bridge_runner=fake_bridge,
                stdout=stdout,
                stdin=stdin,
            )

            report = (root / "export-report.json").read_text(encoding="utf-8")
            self.assertEqual(exit_code, 0)
            self.assertTrue((root / "iCloud/Projects/Open Note.md").exists())
            self.assertTrue((root / "iCloud/Projects/Locked One.md").exists())
            self.assertTrue((root / "iCloud/Projects/Locked Two.md").exists())
            self.assertIn('"locked_deferred": 2', report)
            self.assertIn('"locked_exported_after_retry": 2', report)
            self.assertIn('"locked_skipped": 0', report)
            self.assertEqual(fetch_counts["locked-1"], 1)
            self.assertEqual(fetch_counts["locked-2"], 1)

    def test_password_protected_note_with_readable_content_exports_after_enter(self):
        calls = []

        def fake_bridge(mode, **kwargs):
            calls.append((mode, kwargs))
            if mode == "export-list":
                return {
                    "notes": [
                        {
                            "id": "locked-1",
                            "account": "iCloud",
                            "folder_path": ["Notes"],
                            "title": "账号汇总",
                            "locked": True,
                        }
                    ]
                }
            if mode == "export-note" and kwargs["note_id"] == "locked-1":
                return {
                    "note": {
                        "id": "locked-1",
                        "account": "iCloud",
                        "folder_path": ["Notes"],
                        "title": "账号汇总",
                        "body_html": "<div>真实内容</div>",
                        "plaintext": "真实内容",
                        "locked": True,
                        "attachments": [],
                    }
                }
            raise AssertionError((mode, kwargs))

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            stdout = io.StringIO()
            stdin = io.StringIO("\n")

            exit_code = notes_export.main(
                ["export", "--output", str(root)],
                bridge_runner=fake_bridge,
                stdout=stdout,
                stdin=stdin,
            )

            self.assertEqual(exit_code, 0)
            self.assertTrue((root / "iCloud/Notes/账号汇总.md").exists())
            self.assertIn("真实内容", (root / "iCloud/Notes/账号汇总.md").read_text(encoding="utf-8"))
            self.assertEqual(
                calls,
                [
                    ("export-list", {"account": None, "folder": None}),
                    (
                        "export-note",
                        {
                            "note_id": "locked-1",
                            "include_plaintext": True,
                            "summaries": [
                                {
                                    "id": "locked-1",
                                    "account": "iCloud",
                                    "folder_path": ["Notes"],
                                    "title": "账号汇总",
                                    "locked": True,
                                }
                            ],
                        },
                    ),
                ],
            )


if __name__ == "__main__":
    unittest.main()
