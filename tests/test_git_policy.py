"""Exercise outgoing history in a disposable local repository, without contacting GitHub."""

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from readplate.examples import ROOT
from tools import push_check as push
from tools import repo_check as policy


class TextPolicyTest(unittest.TestCase):
    def test_only_reviewed_github_templates_are_allowed(self):
        for name in ("bug", "request"):
            policy.check(f".github/ISSUE_TEMPLATE/{name}.md", b"Use synthetic data.")
        for path in (".github/ISSUE_TEMPLATE/extra.md", ".github/workflows/publish.yml"):
            with self.assertRaisesRegex(ValueError, "not a source"):
                policy.check(path, b"")

    def test_metadata_and_generated_directories(self):
        for text in (
            "docs: useful example\n\n" + "/home/" + "synthetic/folder",
            "/mnt/c/" + "Users/example/demo",
            "C:" + r"\\Users" + r"\\example\\demo",
            "ghp_" + "x" * 36,
        ):
            with self.assertRaisesRegex(ValueError, "private path or credential"):
                policy.check_text(text)
        for path in ("docs/.private/log.md", "tests/results/draft.py", "studio/.runtime/note.py"):
            with self.assertRaisesRegex(ValueError, "generated directory"):
                policy.check(path, b"")
        policy.check_text("docs: link examples/data and describe HP1/HP2")


@unittest.skipUnless((ROOT / ".git").exists() and shutil.which("git"), "requires a Git checkout")
class GitPolicyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.folder = Path(temp.name)
        # Read only existing tracked objects. All writes, including the test
        # commits that violate policy, go into a disposable object database.
        original = subprocess.check_output(
            ["git", "rev-parse", "--path-format=absolute", "--git-path", "objects"], cwd=ROOT, text=True
        ).strip()
        tree = subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"], cwd=ROOT, text=True).strip()
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CONFIG_NOSYSTEM="1",
            GIT_AUTHOR_EMAIL="synthetic@example.invalid",
            GIT_AUTHOR_NAME="Fixture",
            GIT_COMMITTER_EMAIL="synthetic@example.invalid",
            GIT_COMMITTER_NAME="Fixture",
        )
        with patch.dict(os.environ, env, clear=True):
            subprocess.run(["git", "init", "-q", str(cls.folder)], check=True)
        env.update(
            GIT_DIR=str(cls.folder / ".git"),
            GIT_WORK_TREE=str(cls.folder),
            GIT_ALTERNATE_OBJECT_DIRECTORIES=original,
        )
        settings = patch.dict(os.environ, env, clear=True)
        settings.start()
        cls.addClassCleanup(settings.stop)
        cls.tree = tree
        cls.base = policy.git("commit-tree", tree, "-m", "test: synthetic base").decode().strip()
        cls.tip = (
            policy.git("commit-tree", tree, "-p", cls.base, "-m", "test: synthetic tip").decode().strip()
        )
        cls.url = "https://github.com/example/readplate.git"
        policy.git("remote", "add", "origin", cls.url)
        policy.git("config", "readplate.privateRepository", "example/readplate")
        policy.git("config", "readplate.privateRepositoryId", "123")

    def test_bound_destination(self):
        good = dict(
            private=True, visibility="private", full_name="example/readplate", id=123, default_branch="main"
        )
        with patch.object(push, "github", side_effect=[good, {"object": {"sha": self.base}}]):
            self.assertEqual(push.destination("origin", self.url), self.base)
        for changes in (
            dict(private=False),
            dict(visibility="public"),
            dict(id=124),
            dict(full_name="other/repo"),
        ):
            with (
                patch.object(push, "github", return_value={**good, **changes}),
                self.assertRaises(ValueError),
            ):
                push.destination("origin", self.url)
        self.addCleanup(subprocess.run, ["git", "config", "--unset", "readplate.expectedVisibility"])
        public = dict(good, private=False, visibility="public")
        for expected, accepted, refused in (("public", public, good), ("private", good, public)):
            policy.git("config", "readplate.expectedVisibility", expected)
            with patch.object(push, "github", side_effect=[accepted, {"object": {"sha": self.base}}]):
                self.assertEqual(push.destination("origin", self.url), self.base)
            for repo in (refused, {**accepted, "id": 124}, {**accepted, "full_name": "other/repo"}):
                with patch.object(push, "github", return_value=repo):
                    with self.assertRaisesRegex(ValueError, "identity or visibility"):
                        push.destination("origin", self.url)
        policy.git("config", "readplate.expectedVisibility", "any")
        with patch.object(push, "github") as api:
            with self.assertRaisesRegex(ValueError, "unapproved"):
                push.destination("origin", self.url)
            api.assert_not_called()
        with patch.object(push, "github") as api:
            for name, url in (
                ("elsewhere", self.url),
                ("origin", "../copy"),
                ("origin", "X:/copy"),
                ("origin", "//share/project"),
            ):
                with self.assertRaises(ValueError):
                    push.destination(name, url)
            api.assert_not_called()

    def test_empty_destination_requires_one_checked_root(self):
        private = dict(
            private=True,
            visibility="private",
            full_name="example/readplate",
            id=123,
            default_branch="main",
            size=0,
        )
        with patch.object(push, "github", side_effect=[private, [], []]):
            self.assertEqual(push.destination("origin", self.url), push.ZERO)
        line = f"HEAD {self.base} {push.MAIN} {push.ZERO}"
        tips = push.updates([line], push.ZERO)
        self.assertEqual(tips, {self.base})
        with patch.object(push, "check_snapshot", wraps=policy.check_snapshot) as scan:
            push.history(push.ZERO, tips)
            scan.assert_called_once()
        for invalid in (line.replace(self.base, self.tip), line.replace(push.MAIN, "refs/heads/topic")):
            with self.assertRaises(ValueError):
                push.updates([invalid], push.ZERO)

    def test_approved_names_and_ignored_outputs(self):
        shutil.copyfile(ROOT / ".gitignore", self.folder / ".gitignore")
        expected = [
            "examples/data/other.bam.bai",
            "examples/private.tsv",
            "examples/user/figure.bam",
            "examples/del4/notes.md",
        ]
        examples = policy.locked_examples((ROOT / "examples.lock").read_bytes())
        ignored = subprocess.check_output(
            ["git", "check-ignore", "--no-index", *expected, *examples, *policy.STUDY],
            cwd=self.folder,
            text=True,
        )
        self.assertEqual(ignored.splitlines(), expected)

    def test_intermediate_snapshot_and_merge_parent_are_checked(self):
        policy.git("read-tree", self.tree)
        blob = policy.git("rev-parse", self.base + ":README.md").decode().strip()
        policy.git("update-index", "--add", "--cacheinfo", f"100644,{blob},inputs/example.bam")
        bad_tree = policy.git("write-tree").decode().strip()
        bad = (
            policy.git("commit-tree", bad_tree, "-p", self.base, "-m", "test: synthetic intermediate")
            .decode()
            .strip()
        )
        clean = (
            policy.git("commit-tree", self.tree, "-p", bad, "-m", "test: remove example").decode().strip()
        )
        merge = (
            policy.git("commit-tree", self.tree, "-p", self.tip, "-p", clean, "-m", "test: merge")
            .decode()
            .strip()
        )
        for tip in (clean, merge):
            with self.assertRaisesRegex(ValueError, bad[:12]):
                push.history(self.base, {tip})
        push.history(self.base, {self.tip})

    def test_oversize_content_and_messages(self):
        blob = (
            subprocess.check_output(
                ["git", "hash-object", "-w", "--stdin"], input=b"x" * (policy.MAX_BLOB + 1)
            )
            .decode()
            .strip()
        )
        with self.assertRaisesRegex(ValueError, "oversized"):
            list(policy.blobs([blob]))
        body = "github_pat_" + "x" * 55
        bad = (
            policy.git("commit-tree", self.tree, "-p", self.base, "-m", "test: example", "-m", body)
            .decode()
            .strip()
        )
        with self.assertRaisesRegex(ValueError, bad[:12]) as caught:
            push.history(self.base, {bad})
        self.assertNotIn(body, str(caught.exception))

    def test_contributor_identities_pass_in_ci_but_not_through_the_hook(self):
        address = "contributor" + "@hospital.org"
        with patch.dict(os.environ, GIT_AUTHOR_EMAIL=address):
            signed = (
                policy.git(
                    "commit-tree",
                    self.tree,
                    "-p",
                    self.base,
                    "-m",
                    "fix: x",
                    "-m",
                    f"Signed-off-by: C <{address}>",
                )
                .decode()
                .strip()
            )
        push.history(self.base, {signed}, contributors=True)
        with self.assertRaisesRegex(ValueError, signed[:12]):
            push.history(self.base, {signed})
        leak = (
            policy.git("commit-tree", self.tree, "-p", self.base, "-m", "fix: x", "-m", "Ask " + address)
            .decode()
            .strip()
        )
        with self.assertRaisesRegex(ValueError, leak[:12]):
            push.history(self.base, {leak}, contributors=True)

    def test_main_and_release_updates(self):
        # The synthetic commit uses HEAD's tree, even when a new release is being prepared locally.
        source = policy.git("show", f"{self.tip}:readplate/__init__.py").decode()
        version = re.search(r'^__version__ = "([0-9.]+)"$', source, re.M)[1]
        tag = "v" + version
        ref = "refs/tags/" + tag
        policy.git("tag", "-a", tag, "-m", "Synthetic release", self.tip)
        oid = policy.git("rev-parse", ref).decode().strip()
        valid = f"{ref} {oid} {ref} {push.ZERO}"
        main = f"HEAD {self.tip} {push.MAIN} {self.base}"
        self.assertEqual(push.updates([valid, main], self.base), {self.tip})
        wrong = f"v{int(version.split('.')[0]) + 1}.0.0"
        policy.git("tag", "-a", wrong, "-m", "Wrong version", self.tip)
        wrong_oid = policy.git("rev-parse", "refs/tags/" + wrong).decode().strip()
        with self.assertRaisesRegex(ValueError, "versions differ"):
            push.updates([f"HEAD {wrong_oid} refs/tags/{wrong} {push.ZERO}"], self.base)
        for dest, tip, old in (
            (push.MAIN, push.ZERO, self.base),
            (push.MAIN, self.tip, push.ZERO),
            (ref, self.tip, push.ZERO),
            (ref, oid, self.base),
            (ref, push.ZERO, oid),
            (ref + "-extra", oid, push.ZERO),
            ("refs/notes/a", self.tip, push.ZERO),
        ):
            with self.assertRaises(ValueError):
                push.updates([f"HEAD {tip} {dest} {old}"], self.base)
        with self.assertRaises(subprocess.CalledProcessError):
            push.updates([f"HEAD {self.base} {push.MAIN} {self.tip}"], self.tip)
        self.assertEqual(
            push.updates([f"(delete) {push.ZERO} refs/heads/test {self.tip}"], self.base), set()
        )
