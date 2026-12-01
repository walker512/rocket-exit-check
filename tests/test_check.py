import contextlib
import io
import json
import stat
import tempfile
import unittest
import warnings
from pathlib import Path
from zipfile import ZipFile, ZipInfo
from unittest.mock import patch

import rocket_exit_check as check

GOOD = {"site/package.json": '{"scripts":{"build":"vite build"}}',
        "site/package-lock.json": "{}",
        "site/.env.example": "API_KEY=placeholder\n",
        "site/src/app.js": "const key = process.env.API_KEY;"}

class Check(unittest.TestCase):
    def run_zip(self, mapping):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "private-project.zip"
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                with ZipFile(path, "w") as z:
                    for name, item in mapping.items():
                        z.writestr(name, item)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = check.main([str(path)])
            return code, json.loads(buf.getvalue())

    def test_clean(self):
        code, report = self.run_zip(GOOD)
        self.assertEqual(0, code)
        self.assertIn("deployment", report["not_verified"])
        self.assertEqual(1, report["counts"]["env_refs"])

    def test_private_values_omitted(self):
        code, report = self.run_zip({**GOOD,
            "site/.env": "OTHER=private_password",
            "site/src/member-x.ts": "process.env.HIDDEN_NAME; import.meta.env['dynamic'];"})
        self.assertEqual(3, code)
        self.assertIn("possible_private_config_present", report["findings"])
        self.assertIn("dynamic_env_references", report["findings"])
        self.assertEqual(1, report["counts"]["env_refs_not_in_template"])
        for private in ["private_password", "member-x", "HIDDEN_NAME", "private-project"]:
            self.assertNotIn(private, json.dumps(report))

    def test_no_node(self):
        self.assertEqual(3, self.run_zip({"index.html": ""})[0])

    def test_paths(self):
        for name in ("../escape", "C:/foo", "/absolute", "a\\bad", "a/./b"):
            with self.subTest(name=name):
                self.assertEqual(2, self.run_zip({**GOOD, name: "bad"})[0])

    def test_case_collision(self):
        self.assertEqual(2, self.run_zip({**GOOD, "SITE/PACKAGE.JSON": "{}"})[0])

    def test_file_directory_conflict(self):
        self.assertEqual(2, self.run_zip({**GOOD,"site/src":"x"})[0])

    def test_file_directory_conflict_reverse(self):
        self.assertEqual(2, self.run_zip({"site/src":"x", **GOOD})[0])

    def test_symbolic_link(self):
        link = ZipInfo("sym")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        self.assertEqual(2, self.run_zip({**GOOD, link: "target"})[0])

    def test_entry_budget(self):
        with patch.object(check,"MAX_ENTRIES",2):
            self.assertEqual(2,self.run_zip(GOOD)[0])

    def test_scan_budget_is_not_green(self):
        with patch.object(check,"MAX_SCAN",0):
            code, report = self.run_zip(GOOD)
            self.assertEqual(3, code)
            self.assertIn("scan_incomplete", report["findings"])

    def test_lifecycle_hooks(self):
        code, report = self.run_zip({**GOOD, "site/package.json":
                                       '{"scripts":{"postinstall":"anything","build":"anything"}}'})
        self.assertEqual(3,code)
        self.assertIn("install_hooks_require_review",report["findings"])

    def test_duplicate_json_keys(self):
        self.assertEqual(2, self.run_zip({**GOOD,
            "site/package.json":'{"scripts":{},"scripts":{}}'})[0])

    def test_multiple_roots(self):
        self.assertEqual(3, self.run_zip({**GOOD, "other/package.json": "{}"})[0])

    def test_lock_conflict(self):
        code, report = self.run_zip({**GOOD, "site/yarn.lock": "",
            "site/package.json":'{"scripts":{"build":"vite build"},"packageManager":"pnpm@9"}'})
        self.assertEqual(3, code)
        self.assertIn("multiple_lockfiles",report["findings"])
        self.assertIn("lockfile_manager_mismatch",report["findings"])

if __name__ == "__main__":
    unittest.main()
