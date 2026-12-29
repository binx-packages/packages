"""python3 -m unittest discover tools"""

import subprocess
import tempfile
import unittest
from pathlib import Path

import seen


class Seen(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.repo = Path(self.dir.name) / "money"
        self.git("init", "-q", str(self.repo), at=self.dir.name)
        self.packages = [("github.com/acme/money", str(self.repo))]

    def tearDown(self):
        self.dir.cleanup()

    def git(self, *args, at=None):
        who = ["-c", "user.name=Test", "-c", "user.email=test@example.com", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false"]
        return subprocess.run(["git", *who, *args], cwd=at or self.repo, check=True, capture_output=True, text=True).stdout.strip()

    def release(self, tag, *how):
        self.git("commit", "-q", "--allow-empty", "-m", tag)
        self.git("tag", *how, tag)
        return self.git("rev-parse", "HEAD")

    def test_a_day_that_is_written_stays(self):
        first = self.release("v1.0.0")
        known = {}
        self.assertEqual(seen.look(known, self.packages, "2027-01-01"), (["github.com/acme/money v1.0.0"], [], []))

        second = self.release("v1.1.0")
        seen.look(known, self.packages, "2027-01-05")
        self.assertEqual(known["github.com/acme/money"], {"v1.0.0": f"2027-01-01 {first}", "v1.1.0": f"2027-01-05 {second}"})
        self.assertEqual(seen.look(known, self.packages, "2027-01-09"), ([], [], []))

    def test_an_annotated_tag_gives_the_commit_and_not_the_tag(self):
        commit = self.release("v1.0.0", "-a", "-m", "the first")
        self.assertNotEqual(self.git("rev-parse", "v1.0.0"), commit)
        self.assertEqual(seen.versions(str(self.repo)), {"v1.0.0": commit})

    def test_other_code_under_the_same_version_is_new_and_told(self):
        self.release("v1.0.0")
        known = {}
        seen.look(known, self.packages, "2027-01-01")

        other = self.release("v1.0.0", "-f")
        new, moved, failed = seen.look(known, self.packages, "2027-01-20")
        self.assertEqual((new, len(moved), failed), ([], 1, []))
        self.assertEqual(known["github.com/acme/money"]["v1.0.0"], f"2027-01-20 {other}")

    def test_what_cannot_be_reached_or_is_gone_keeps_its_days(self):
        self.release("v1.0.0")
        known = {}
        seen.look(known, self.packages, "2027-01-01")
        before = seen.written(known)

        gone = [("github.com/acme/money", str(self.repo) + "-gone")] + self.packages
        new, moved, failed = seen.look(known, gone, "2027-01-02")
        self.assertEqual((new, moved, len(failed)), ([], [], 1))

        self.git("tag", "-d", "v1.0.0")
        self.assertEqual(seen.look(known, self.packages, "2027-01-03"), ([], [], []))
        self.assertEqual(seen.written(known), before)

    def test_only_versions_count(self):
        for tag in ["latest", "v1", "v1.0.0-beta.1", "1.0.0"]:
            self.release(tag)
        self.assertEqual(set(seen.versions(str(self.repo))), {"v1.0.0-beta.1", "1.0.0"})

        self.assertEqual(seen.look({}, [], "2027-01-01"), ([], [], []))

    def test_a_package_without_versions_is_not_listed(self):
        known = {}
        seen.look(known, self.packages, "2027-01-01")
        self.assertEqual(known, {})

    def test_versions_are_written_in_their_order(self):
        entry = "2027-01-01 " + "a" * 40
        tags = ["v0.10.0", "v0.9.0", "v1.0.0", "v1.0.0-beta"]
        text = seen.written({"b": dict.fromkeys(tags, entry), "a": {"v1.0.0": entry}})
        places = [text.index(f'"{t}"') for t in ["v0.9.0", "v0.10.0", "v1.0.0-beta"]]
        self.assertEqual(places, sorted(places))
        self.assertLess(text.index('"a"'), text.index('"b"'))

    def test_a_damaged_file_is_refused(self):
        entry = "2027-01-01 " + "a" * 40
        self.assertIsNone(seen.wrong({"seen": {"github.com/acme/money": {"v1.0.0": entry}}}))
        for bad in [[], {}, {"seen": 1}, {"seen": {"GitHub.com/a/b": {"v1.0.0": entry}}}, {"seen": {"a": {}}},
                    {"seen": {"a": {"v1.0.0": "soon"}}}, {"seen": {"a": {"latest": entry}}}, {"seen": {"a": {"v1.0.0": 1}}}]:
            self.assertIsNotNone(seen.wrong(bad), bad)


if __name__ == "__main__":
    unittest.main()
