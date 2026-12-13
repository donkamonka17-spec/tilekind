import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from PIL import Image  # noqa: E402

import gen_fixtures as g  # noqa: E402
import tilekind as t  # noqa: E402


class Refusals(unittest.TestCase):
    def run_cli(self, path):
        return subprocess.run([sys.executable, os.path.join(ROOT, "tilekind.py"), path],
                              capture_output=True, text=True, timeout=20)

    def test_fifo_refused(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
            f = os.path.join(d, "pipe")
            os.mkfifo(f)
            r = self.run_cli(f)
        self.assertEqual(r.returncode, 2)
        self.assertIn("not a regular file", r.stderr)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1)

    def test_device_refused(self):
        r = self.run_cli(os.devnull)
        self.assertEqual(r.returncode, 2)
        self.assertIn("not a regular file", r.stderr)

    def test_size_cap(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
            f = os.path.join(d, "wide.png")
            Image.new("RGB", (t.MAX_SIDE + 1, 8), (1, 2, 3)).save(f)
            r = self.run_cli(f)
            Image.new("RGB", (t.MAX_SIDE, 8), (1, 2, 3)).save(f)
            ok = self.run_cli(f)
        self.assertEqual(r.returncode, 2)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1)
        self.assertEqual(ok.returncode, 0)


class Kinds(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.addCleanup(self.tmp.cleanup)
        g.make(self.tmp.name)

    def kind(self, name):
        return t.classify(Image.open(os.path.join(self.tmp.name, name)))["kind"]

    def test_each_kind(self):
        for name in ("equal", "periodic", "mirrored", "none"):
            self.assertEqual(self.kind(name + ".png"), name)

    def test_mixed_axes(self):
        im = g.build(64, 63, 64 * 0.8)
        r = t.classify(im)
        self.assertEqual((r["kind"], r["left_right"], r["top_bottom"]), ("mixed", "equal", "none"))

    def test_small_tile_unknown(self):
        self.assertEqual(t.classify(g.build(7, 7, 7))["kind"], "unknown")

    def test_uniform(self):
        self.assertEqual(t.classify(Image.new("RGB", (16, 16), (9, 9, 9)))["kind"], "uniform")

    def test_one_pixel_off_breaks_exact_rule(self):
        im = Image.open(os.path.join(self.tmp.name, "equal.png")).convert("RGB")
        im.putpixel((63, 5), (0, 0, 0))
        self.assertNotEqual(t.classify(im)["left_right"], "equal")

    def test_mirrored_is_also_equal_edges_but_reports_mirrored(self):
        im = Image.open(os.path.join(self.tmp.name, "mirrored.png"))
        self.assertEqual(im.getpixel((0, 3)), im.getpixel((63, 3)))
        self.assertEqual(t.classify(im)["kind"], "mirrored")

    def test_cli_and_exit_codes(self):
        p = os.path.join(self.tmp.name, "equal.png")
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tilekind.py"), p],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertIn("kind: equal", r.stdout)
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tilekind.py"), p + ".missing"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)

    def test_none_gets_no_suggestion(self):
        p = os.path.join(self.tmp.name, "none.png")
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tilekind.py"), p],
                           capture_output=True, text=True)
        self.assertIn("suggest: none", r.stdout)


class SeamcheckFlags(unittest.TestCase):
    """The suggestions in SUGGEST were checked by these runs (exit code 0 = TILES)."""

    def setUp(self):
        if not os.environ.get("TILEKIND_SEAMCHECK"):
            self.skipTest("set TILEKIND_SEAMCHECK to the seamcheck.py path")
        self.tmp = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.addCleanup(self.tmp.cleanup)
        g.make(self.tmp.name)

    def rc(self, name, *flags):
        p = os.path.join(self.tmp.name, name + ".png")
        return subprocess.run([sys.executable, "-I", os.environ["TILEKIND_SEAMCHECK"], p, "--quiet", *flags]).returncode

    def test_suggested_flags_give_tiles(self):
        self.assertEqual(self.rc("equal", "--exact"), 0)
        self.assertEqual(self.rc("mirrored", "--exact"), 0)
        self.assertEqual(self.rc("periodic"), 0)

    def test_exact_is_wrong_for_periodic(self):
        self.assertEqual(self.rc("periodic", "--exact"), 1)

    def test_none_fails_every_mode(self):
        for f in ([], ["--exact"], ["--lenient"]):
            self.assertEqual(self.rc("none", *f), 1)


class NormcheckFlags(unittest.TestCase):
    def setUp(self):
        if not (os.environ.get("TILEKIND_NORMCHECK") and os.environ.get("TILEKIND_LOOMWORK")):
            self.skipTest("set TILEKIND_NORMCHECK and TILEKIND_LOOMWORK")

    def test_tiling_ok_on_loomwork_normals_but_misses_a_shifted_one(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
            g.make(d, loomwork=os.environ["TILEKIND_LOOMWORK"])
            def nc(name):
                r = subprocess.run([sys.executable, "-I", os.environ["TILEKIND_NORMCHECK"],
                                    os.path.join(d, name), "--tiling"], capture_output=True, text=True)
                return r.returncode, r.stdout
            for name, kind in (("loom_mirrored_normal.png", "equal"), ("loom_periodic_normal.png", "periodic")):
                self.assertEqual(t.classify(Image.open(os.path.join(d, name)))["kind"], kind)
                rc, out = nc(name)
                self.assertEqual(rc, 0, out)
            # no-wrap shift of 7 columns: filled from the edge, so a seam
            im = Image.open(os.path.join(d, "loom_periodic_normal.png")).convert("RGB")
            w, h = im.size
            sh = Image.new("RGB", (w, h))
            sh.paste(im.crop((0, 0, w - 7, h)), (7, 0))
            sh.paste(im.crop((0, 0, 1, h)).resize((7, h)), (0, 0))
            sh.save(os.path.join(d, "shift.png"))
            # known limit: a normal map's interior steps are large, so tilekind misses this seam
            self.assertEqual(t.classify(sh)["left_right"], "periodic")
            rc, out = nc("shift.png")
            # known limit: normcheck --tiling also says ok here, so it is not suggested
            self.assertEqual(rc, 0, out)


if __name__ == "__main__":
    unittest.main()
