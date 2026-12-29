# SPDX-License-Identifier: Apache-2.0
"""Host-side GSI layout, metadata and compatibility result checks."""
import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_gsi_vintf as gsi


class GsiVintfTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.image = self.root / "gsi.img"
        for path in ("META", "VENDOR/etc/vintf", "ODM/etc/vintf", "result"):
            (self.root / path).mkdir(parents=True)
        for part in ("VENDOR", "ODM"):
            (self.root / part / "etc/vintf/manifest.xml").write_text("<manifest/>")
        (self.root / "VENDOR/build.prop").write_text("ro.board.platform=sun\nro.product.first_api_level=35\n")
        (self.root / "META/kernel_version.txt").write_text("7.3.2-4k-gdeadbeef\n")
        (self.root / "META/kernel_configs.txt").write_text("CONFIG_ARM64=y\n")

    def test_raw_images(self):
        for magic, offset, name in ((b"\x53\xef", 1080, "ext4"), (b"\xe2\xe1\xf5\xe0", 1024, "erofs")):
            self.image.write_bytes(bytes(offset) + magic)
            self.assertEqual(gsi.image_format(self.image), name)
        link = self.root / "link"
        link.symlink_to(self.image)
        for bad in (self.root, link):
            with self.assertRaises(ValueError):
                gsi.image_format(bad)
        for data in (b"", bytes(4096), b"\x3a\xff\x26\xed" + self.image.read_bytes()[4:]):
            self.image.write_bytes(data)
            with self.assertRaises(ValueError):
                gsi.image_format(self.image)

    def test_target_metadata(self):
        gsi.check_inputs(self.root)
        for path, value in (
            ("VENDOR/build.prop", "ro.board.platform=sun\nro.product.first_api_level=34"),
            ("VENDOR/build.prop", "ro.board.platform=other\nro.product.first_api_level=35"),
            ("VENDOR/build.prop", "ro.board.platform=sun\nro.board.platform=other\nro.product.first_api_level=35"),
            ("META/kernel_version.txt", "7.30.2-4k"),
            ("META/kernel_version.txt", "7.3."),
            ("META/kernel_configs.txt", ""),
        ):
            with self.subTest(path=path):
                file = self.root / path
                prev = file.read_bytes()
                file.write_text(value)
                with self.assertRaises(ValueError):
                    gsi.check_inputs(self.root)
                file.write_bytes(prev)
        (self.root / "ODM/etc/vintf/manifest.xml").unlink()
        with self.assertRaises(ValueError):
            gsi.check_inputs(self.root)

    def test_existing_matrix(self):
        matrix = self.root / "ODM/etc/vintf" / gsi.MATRIX
        matrix.write_text("existing")
        with self.assertRaises(ValueError):
            gsi.supplement({"system_ext": self.root / "ODM"}, self.root, self.root, self.root)
        self.assertEqual(matrix.read_text(), "existing")

    def test_both_skus(self):
        for i, (code, text, expected) in enumerate((
            (0, b"COMPATIBLE\n", True), (0, b"INCOMPATIBLE\n", False), (65, b"COMPATIBLE\n", False)
        )):
            folder = self.root / "result" / str(i)
            folder.mkdir()
            seen = []

            def run(args, stdout, stderr):
                seen.append(args[-1])
                self.assertIn("--kernel", args)
                self.assertIn("ro.product.first_api_level=35", args)
                stdout.write(text if len(seen) == 2 else b"COMPATIBLE\n")
                return gsi.subprocess.CompletedProcess(args, code if len(seen) == 2 else 0)

            with contextlib.redirect_stdout(io.StringIO()), patch.object(gsi.subprocess, "run", run):
                self.assertEqual(gsi.check({}, self.root, self.root, folder), expected)
            self.assertEqual(seen, ["ro.boot.product.vendor.sku=", "ro.boot.product.vendor.sku=sun"])


if __name__ == "__main__":
    unittest.main()
