import tempfile
import unittest
from pathlib import Path

from minigit import cat_file, commit_tree, hash_object, init_repo, write_tree


class TestMiniGit(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        init_repo(self.repo)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_init_repo_structure(self) -> None:
        self.assertTrue((self.repo / ".git" / "objects").is_dir())
        self.assertTrue((self.repo / ".git" / "refs" / "heads").is_dir())
        head = (self.repo / ".git" / "HEAD").read_text(encoding="utf-8")
        self.assertEqual(head.strip(), "ref: refs/heads/main")

    def test_blob_matches_real_git_sha1(self) -> None:
        # `printf "hello world\n" | git hash-object --stdin`
        expected_sha = "3b18e512dba79e4c8300dd08aeb37f8e728b8dad"
        sha = hash_object(self.repo, b"hello world\n", obj_type="blob", write=True)
        self.assertEqual(sha, expected_sha)

        obj_path = self.repo / ".git" / "objects" / expected_sha[:2] / expected_sha[2:]
        self.assertTrue(obj_path.exists())

        obj_type, content = cat_file(self.repo, sha)
        self.assertEqual(obj_type, "blob")
        self.assertEqual(content, b"hello world\n")

    def test_hash_object_without_write(self) -> None:
        sha = hash_object(self.repo, b"ephemeral", obj_type="blob", write=False)
        obj_path = self.repo / ".git" / "objects" / sha[:2] / sha[2:]
        self.assertFalse(obj_path.exists())

    def test_write_tree_nested_directories(self) -> None:
        (self.repo / "README.md").write_bytes(b"# Hello\n")
        (self.repo / "src").mkdir()
        (self.repo / "src" / "main.py").write_bytes(b"print('hi')\n")

        tree_sha = write_tree(self.repo)
        obj_type, payload = cat_file(self.repo, tree_sha)
        self.assertEqual(obj_type, "tree")

        # Parse entries from binary tree format: "<mode> <name>\x00<20B sha>"
        parsed: dict[str, tuple[str, str]] = {}
        i = 0
        while i < len(payload):
            nul = payload.index(b"\x00", i)
            mode, name = payload[i:nul].decode("utf-8").split(" ", 1)
            raw_sha = payload[nul + 1 : nul + 21]
            self.assertEqual(len(raw_sha), 20)
            parsed[name] = (mode, raw_sha.hex())
            i = nul + 21

        self.assertEqual(set(parsed.keys()), {"README.md", "src"})
        self.assertEqual(parsed["README.md"][0], "100644")
        self.assertEqual(parsed["src"][0], "40000")

        # Verify nested subtree contains main.py
        sub_type, sub_payload = cat_file(self.repo, parsed["src"][1])
        self.assertEqual(sub_type, "tree")
        self.assertIn(b"100644 main.py\x00", sub_payload)

    def test_commit_dag_with_parent(self) -> None:
        (self.repo / "a.txt").write_bytes(b"v1\n")
        t1 = write_tree(self.repo)
        c1 = commit_tree(self.repo, t1, "Initial commit", timestamp=1700000000)

        (self.repo / "a.txt").write_bytes(b"v2\n")
        t2 = write_tree(self.repo)
        c2 = commit_tree(self.repo, t2, "Update a.txt", parent_sha=c1, timestamp=1700000060)

        c1_type, c1_body = cat_file(self.repo, c1)
        self.assertEqual(c1_type, "commit")
        self.assertIn(f"tree {t1}".encode(), c1_body)
        self.assertNotIn(b"parent ", c1_body)

        c2_type, c2_body = cat_file(self.repo, c2)
        self.assertEqual(c2_type, "commit")
        self.assertIn(f"tree {t2}".encode(), c2_body)
        self.assertIn(f"parent {c1}".encode(), c2_body)
        self.assertIn(b"Update a.txt", c2_body)


if __name__ == "__main__":
    unittest.main()
