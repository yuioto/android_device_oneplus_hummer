# SPDX-License-Identifier: Apache-2.0
"""Check Hummer's advertised VP9 points against the declared block budget."""
from pathlib import Path
import tempfile
import unittest
from xml.etree import ElementTree

from test_boot_fixups import FIXUPS

SAMPLE = """<MediaCodec name="c2.qti.vp9.decoder" type="video/x-vnd.on2.vp9" >
    <Limit name="block-size" value="16x16" />
    <Limit name="blocks-per-second" min="36" max="2211840" />
    <Limit name="frame-rate" range="1-120" />
    <Limit name="performance-point-3840x2160" value="120" />
    <Limit name="performance-point-4096x2160" value="120" />
    <Limit name="measured-frame-rate-3840x2160" range="52-70" />
</MediaCodec>"""


def apply(name, xml):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / name
        fix = FIXUPS["module"].blob_fixups["vendor/etc/" + name]
        path.write_text(xml)
        fix.run(None, None, str(path))
        text = path.read_text()
        fix.run(None, None, str(path))
        if path.read_text() != text:
            raise AssertionError("repeated VP9 fixup changed the file")
        return text


class MediaFixups(unittest.TestCase):
    def test_performance_points(self):
        for name in ("media_codecs.xml", "media_codecs_sun.xml"):
            for suffix in ("", ".low_latency"):
                original = SAMPLE.replace("vp9.decoder", "vp9.decoder" + suffix)
                fixed = apply(name, original)
                self.assertEqual(fixed, original.replace('value="120"', 'range="60-120"'))
                for node in ElementTree.fromstring(fixed).findall("Limit"):
                    point = node.get("name")
                    if point.startswith("performance-point-"):
                        width, height = map(int, point.removeprefix("performance-point-").split("x"))
                        blocks = ((width + 15) // 16) * ((height + 15) // 16)
                        self.assertLessEqual(blocks * 60, 2211840)
                        self.assertGreater(blocks * 120, 2211840)
                self.assertLessEqual(120 * 68 * 120, 2211840)  # 1920 x 1080 at 120 fps

    def test_different_profiles(self):
        for other in (SAMPLE.replace("vp9", "av1"), SAMPLE.replace("decoder", "encoder"),
                      SAMPLE.replace("16x16", "32x32"), SAMPLE.replace("2211840", "4423680"),
                      SAMPLE.replace("1-120", "1-60"), "<!--" + SAMPLE + "-->",
                      SAMPLE.replace("<Limit", "<!-- profile -->\n    <Limit")):
            with self.subTest(profile=other):
                self.assertEqual(apply("media_codecs.xml", other), other)


if __name__ == "__main__":
    unittest.main()
