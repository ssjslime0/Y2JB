"""Host-side tests for appinfo_editor.py.

The editor is a top-level script with no importable functions, so each test
runs it as a subprocess in a temporary directory containing a synthetic
appinfo.db, and asserts on the exit code, output and resulting database.

Run with:  python -m unittest -v test_appinfo_editor
"""

import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "appinfo_editor.py")
TITLES = ("PPSA01650", "PPSA01651", "PPSA01652")
FIXED_VERSION = "99.999.999"
FIXED_URI = "http://127.0.0.2"


class AppinfoEditorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="appinfo-editor-test-")
        self.db = os.path.join(self.tmp, "appinfo.db")
        self.backup = os.path.join(self.tmp, "appinfo.org.db")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # -- helpers ---------------------------------------------------------

    def make_db(self, rows):
        conn = sqlite3.connect(self.db)
        try:
            conn.execute("CREATE TABLE tbl_appinfo (titleId TEXT, key TEXT, val TEXT)")
            conn.executemany("INSERT INTO tbl_appinfo VALUES (?,?,?)", rows)
            conn.commit()
        finally:
            conn.close()

    def make_schema(self, table):
        conn = sqlite3.connect(self.db)
        try:
            conn.execute("CREATE TABLE %s (a INTEGER)" % table)
            conn.commit()
        finally:
            conn.close()

    def run_editor(self):
        return subprocess.run(
            [sys.executable, SCRIPT],
            cwd=self.tmp,
            capture_output=True,
            text=True,
            timeout=60,
        )

    def db_rows(self):
        conn = sqlite3.connect(self.db)
        try:
            return sorted(conn.execute("SELECT titleId, key, val FROM tbl_appinfo").fetchall())
        finally:
            conn.close()

    @staticmethod
    def full_rows():
        return [
            (title_id, key, value)
            for title_id in TITLES
            for key, value in (
                ("CONTENT_VERSION", "01.000.030"),
                ("VERSION_FILE_URI", "https://example.test/update"),
            )
        ]

    def assert_no_traceback(self, result):
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn("Traceback", result.stdout)

    # -- rewriting -------------------------------------------------------

    def test_rewrites_all_three_titles(self):
        self.make_db(self.full_rows())
        with open(self.db, "rb") as handle:
            original = handle.read()

        result = self.run_editor()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        expected = sorted(
            [(title_id, "CONTENT_VERSION", FIXED_VERSION) for title_id in TITLES]
            + [(title_id, "VERSION_FILE_URI", FIXED_URI) for title_id in TITLES]
        )
        self.assertEqual(self.db_rows(), expected)
        self.assertTrue(os.path.exists(self.backup), "backup was not created")
        with open(self.backup, "rb") as handle:
            self.assertEqual(handle.read(), original, "backup is not the pre-edit database")

    def test_one_title_is_enough(self):
        self.make_db([row for row in self.full_rows() if row[0] == "PPSA01650"])

        result = self.run_editor()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Skipping PPSA01651", result.stdout)
        self.assertIn("Skipping PPSA01652", result.stdout)
        self.assertIn(("PPSA01650", "CONTENT_VERSION", FIXED_VERSION), self.db_rows())

    # -- zero updates must fail -----------------------------------------

    def test_empty_table_exits_one(self):
        self.make_db([])

        result = self.run_editor()

        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertEqual(result.stdout.count("Skipping"), 3)
        self.assertIn("no titles were updated", result.stdout)

    def test_unrelated_rows_exit_one(self):
        self.make_db([
            ("PPSA99999", "CONTENT_VERSION", "01.000.000"),
            ("PPSA99999", "VERSION_FILE_URI", "https://example.test/other"),
        ])

        result = self.run_editor()

        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertEqual(result.stdout.count("Skipping"), 3)
        self.assertIn("no titles were updated", result.stdout)

    # -- unreadable databases -------------------------------------------

    def test_wrong_schema_fails_cleanly(self):
        self.make_schema("unrelated")
        with open(self.backup, "wb") as handle:
            handle.write(b"PREVIOUS_BACKUP")

        result = self.run_editor()

        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("tbl_appinfo", result.stdout)
        self.assert_no_traceback(result)
        with open(self.backup, "rb") as handle:
            self.assertEqual(handle.read(), b"PREVIOUS_BACKUP", "a failed run replaced the backup")

    def test_non_sqlite_file_fails_cleanly(self):
        with open(self.db, "wb") as handle:
            handle.write(b"this is not a database" * 40)

        result = self.run_editor()

        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("not a readable sqlite database", result.stdout)
        self.assert_no_traceback(result)

    def test_missing_db_exits_one(self):
        result = self.run_editor()

        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("appinfo.db file not found", result.stdout)


if __name__ == "__main__":
    unittest.main()
