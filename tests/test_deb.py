from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).parents[1]


@unittest.skipUnless(shutil.which("dpkg-deb"), "需要 dpkg-deb")
class DebTests(unittest.TestCase):
    def test_directory_permissions_do_not_depend_on_umask(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            for mask in ("002", "077"):
                target = output / mask
                subprocess.run(
                    [
                        "bash",
                        "-c",
                        'umask "$1"; bash "$2" "$3"',
                        "test",
                        mask,
                        str(ROOT / "scripts/build-deb.sh"),
                        str(target),
                    ],
                    check=True,
                    capture_output=True,
                )
                package = next(target.glob("*.deb"))
                subprocess.run(
                    ["python3", str(ROOT / "scripts/check-deb.py"), str(package)],
                    check=True,
                    capture_output=True,
                )
                with subprocess.Popen(
                    ["dpkg-deb", "--fsys-tarfile", str(package)], stdout=subprocess.PIPE
                ) as proc:
                    with tarfile.open(fileobj=proc.stdout, mode="r|") as archive:
                        directories = [member for member in archive if member.isdir()]
                    self.assertEqual(proc.wait(), 0)
                self.assertTrue(directories)
                self.assertTrue(all(member.mode == 0o755 for member in directories))
            self.assertEqual(
                next((output / "002").glob("*.deb")).read_bytes(),
                next((output / "077").glob("*.deb")).read_bytes(),
            )
