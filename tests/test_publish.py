import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace


SPEC = importlib.util.spec_from_file_location(
    "publish", Path(__file__).parents[1] / "scripts/publish.py"
)
release = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(release)


class Store:
    def __init__(self):
        self.objects = {}
        self.writes = []
        self.fail = None

    def get(self, key):
        return self.objects.get(key)

    def put(self, key, data, content_type, immutable=False):
        if self.fail and self.fail in key:
            raise release.PublishError("模拟网络失败")
        self.objects[key] = data
        self.writes.append(key)


class PublishTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dist = Path(self.temp.name)
        for name in (
            "ubuntu-pad-companion_0.1.0_all.deb",
            "ubuntu_pad_companion-0.1.0-py3-none-any.whl",
            "ubuntu_pad_companion-0.1.0.tar.gz",
        ):
            (self.dist / name).write_bytes(name.encode())
        self.store = Store()

    def plan(self, ref="refs/heads/main", run=20, sha="a" * 40):
        return release.release_plan(self.dist, "0.1.0", sha, ref, run, "123")

    def test_stable_and_preview(self):
        self.assertEqual(self.plan()["channel"], "preview")
        stable = self.plan("refs/tags/v0.1.0")
        self.assertEqual(stable["prefix"], "releases/0.1.0")
        self.assertEqual(stable["channel"], "stable")
        self.assertEqual(len(stable["files"]), 3)
        self.assertEqual(len(stable["files"][0]["sha256"]), 64)

    def test_prerelease_uses_python_normalized_filenames(self):
        for name in (
            "ubuntu-pad-companion_0.2.0-rc.1_all.deb",
            "ubuntu_pad_companion-0.2.0rc1-py3-none-any.whl",
            "ubuntu_pad_companion-0.2.0rc1.tar.gz",
        ):
            (self.dist / name).write_bytes(b"preview")
        plan = release.release_plan(
            self.dist, "0.2.0-rc.1", "a" * 40, "refs/tags/v0.2.0-rc.1", 20, "123"
        )
        self.assertEqual(plan["channel"], "preview")

    def test_untrusted_refs_tag_mismatch_bad_sha_and_missing_file_rejected(self):
        for ref in ("refs/pull/1/merge", "refs/heads/evil", "refs/tags/v0.2.0"):
            with self.assertRaises(release.PublishError):
                self.plan(ref)
        with self.assertRaises(release.PublishError):
            self.plan(sha="../bad")
        (self.dist / "ubuntu-pad-companion_0.1.0_all.deb").unlink()
        with self.assertRaises(release.PublishError):
            self.plan()

    def test_pointer_written_last_and_checksum_exact(self):
        manifest = self.plan()
        release.publish(self.store, self.dist, manifest)
        self.assertEqual(self.store.writes[-1], "channels/preview.json")
        self.assertEqual(
            json.loads(self.store.objects["channels/preview.json"])["commit"], "a" * 40
        )
        sums = self.store.objects[f"{manifest['prefix']}/SHA256SUMS"].decode()
        for file in manifest["files"]:
            self.assertIn(f"{file['sha256']}  {file['name']}\n", sums)

    def test_partial_failure_does_not_promote(self):
        self.store.fail = ".whl"
        with self.assertRaises(release.PublishError):
            release.publish(self.store, self.dist, self.plan())
        self.assertNotIn("channels/preview.json", self.store.objects)

    def test_same_content_is_idempotent_but_different_content_rejected(self):
        release.publish(self.store, self.dist, self.plan("refs/tags/v0.1.0"))
        initial = self.store.objects["releases/0.1.0/manifest.json"]
        release.publish(self.store, self.dist, self.plan("refs/tags/v0.1.0", run=21))
        self.assertEqual(self.store.objects["releases/0.1.0/manifest.json"], initial)
        (self.dist / "ubuntu-pad-companion_0.1.0_all.deb").write_bytes(b"changed")
        with self.assertRaises(release.PublishError):
            release.publish(self.store, self.dist, self.plan("refs/tags/v0.1.0"))

    def test_old_build_cannot_replace_newer_pointer(self):
        release.publish(self.store, self.dist, self.plan(run=30, sha="b" * 40))
        release.publish(self.store, self.dist, self.plan(run=20))
        self.assertEqual(
            json.loads(self.store.objects["channels/preview.json"])["commit"], "b" * 40
        )

    def test_higher_stable_version_is_not_downgraded(self):
        self.store.objects["channels/stable.json"] = release.json_bytes(
            {
                "run_number": 1,
                "version": "1.0.0",
                "commit": "b" * 40,
            }
        )
        release.publish(self.store, self.dist, self.plan("refs/tags/v0.1.0"))
        self.assertEqual(
            json.loads(self.store.objects["channels/stable.json"])["version"], "1.0.0"
        )

    def test_bucket_and_auth_failures_are_not_treated_as_missing_object(self):
        store = release.WranglerStore("ubuntu-pad-companion", Path("web"))
        for message in (
            "The specified bucket does not exist.",
            "Authentication error",
            "HTTP 403",
        ):
            with patch.object(
                store,
                "command",
                return_value=SimpleNamespace(returncode=1, stdout=message, stderr=""),
            ):
                with self.assertRaises(release.PublishError):
                    store.get("channels/stable.json")
        with patch.object(
            store,
            "command",
            return_value=SimpleNamespace(
                returncode=1, stdout="The specified key does not exist.", stderr=""
            ),
        ):
            self.assertIsNone(store.get("channels/stable.json"))


if __name__ == "__main__":
    unittest.main()
