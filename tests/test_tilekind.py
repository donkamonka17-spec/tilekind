import os
import subprocess
import sys
import tempfile
import unicodedata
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


class Injection(unittest.TestCase):
    """Printed names and argparse echoes are escaped; no line starts with a workflow command."""
    BAD = ["\x1b", "\u2028", "\u2029", "\x85", "\u202e", "\u200b", "\x0b", "\x0c", "\r", "\x7f", "\ufeff"]

    def run_args(self, *args, prog=None):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        cmd = [sys.executable, "-B", os.path.join(ROOT, "tilekind.py")] + list(args)
        r = subprocess.run(cmd, capture_output=True, env=env, timeout=20, cwd=self.d)
        return r.returncode, r.stdout.decode("utf-8", "surrogateescape"), r.stderr.decode("utf-8", "surrogateescape")

    def setUp(self):
        self._t = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.d = self._t.name

    def tearDown(self):
        self._t.cleanup()

    def check(self, text):
        for line in text.splitlines():
            self.assertFalse(line.lstrip().startswith(("::", "##[")), repr(line))
        for c in text:
            if c == "\n":
                continue
            self.assertNotIn(unicodedata.category(c), ("Cc", "Cf", "Zl", "Zp", "Cs"), repr(c))
        # splitlines splits on more than LF: the lines must be the same as an LF split
        self.assertEqual(len(text.splitlines()), len(text.split("\n")) - (1 if text.endswith("\n") else 0))

    def test_lf_forged_command_missing_file(self):
        rc, out, err = self.run_args("no\n::error::x.png")
        self.assertEqual(rc, 2)
        self.check(err)
        self.assertEqual(len(err.splitlines()), 1)
        self.assertIn("no\\x0a::error::x.png", err)

    def test_each_odd_character_in_a_missing_name(self):
        for c in self.BAD:
            rc, out, err = self.run_args("a" + c + "::error::b")
            self.assertEqual(rc, 2, repr(c))
            self.check(out + err)
            self.assertEqual(len(err.splitlines()), 1, repr(c))

    def test_nbsp_before_prefix_in_name_and_argparse(self):
        rc, out, err = self.run_args("\u00a0::error::x")
        self.check(err)
        self.assertIn("./", err)
        rc, out, err = self.run_args("x.png", "\u00a0::error::x")
        self.assertEqual(rc, 2)
        self.check(err)

    def test_leading_prefix_gets_dot_slash(self):
        for n in ("::error::x", "##[error]x", "  ::warning::x"):
            rc, out, err = self.run_args(n)
            self.check(err)
            self.assertIn("cannot read ./" + n, err)

    def test_non_image_file_and_directory(self):
        for c in ("\n", "\x1b", "\u2028", "\x85", "\u202e"):
            nm = "f" + c + "::error::x"
            with open(os.path.join(self.d, nm), "w") as f:
                f.write("not an image")
            rc, out, err = self.run_args(nm)
            self.assertEqual(rc, 2)
            self.check(err)
            self.assertIn("UnidentifiedImageError", err)
            dn = "d" + c + "::error::x"
            os.mkdir(os.path.join(self.d, dn))
            rc, out, err = self.run_args(dn)
            self.check(err)
            self.assertEqual(len(err.splitlines()), 1)

    def test_fifo_name_escaped(self):
        nm = "p\n::error::x"
        os.mkfifo(os.path.join(self.d, nm))
        rc, out, err = self.run_args(nm)
        self.assertEqual(rc, 2)
        self.assertIn("not a regular file", err)
        self.check(err)

    def test_invalid_bytes_in_name(self):
        raw = b"bad\xff\xfe::x"
        nm = os.fsdecode(raw)
        rc, out, err = self.run_args(nm)
        self.assertEqual(rc, 2)
        self.check(err)
        self.assertIn("\\udcff", err)

    def test_argparse_echoes(self):
        for c in ("\n", "\x1b", "\u2028", "\x85", "\u202e", "\u00a0"):
            for extra in ("--bogus" + c + "::error::x", "--json=" + c + "::x", "--jsn" + c + "##[error]x"):
                rc, out, err = self.run_args("x.png", extra)
                self.assertEqual(rc, 2, repr(extra))
                self.check(out + err)
        rc, out, err = self.run_args("x.png", "--bogus\n::error::x")
        self.assertIn("--bogus\\x0a::error::x", err)

    def test_argv0_escaped(self):
        code = ("import sys; sys.argv[0] = '\\n::error::p\\x1b'; sys.path.insert(0, %r); "
                "import tilekind; sys.exit(tilekind.main(['--nope']))" % ROOT)
        r = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, timeout=20,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        err = r.stderr.decode("utf-8", "surrogateescape")
        self.assertEqual(r.returncode, 2)
        self.check(err)
        self.assertIn("\\x0a::error::p\\x1b", err)

    def test_esc_unit(self):
        self.assertEqual(t.esc("a\u2028b\udc80c\u00a0d\U000e0001"), "a\\u2028b\\udc80c\u00a0d\\U000e0001")
        self.assertEqual(t.name("::a"), "./::a")
        self.assertEqual(t.name("a::"), "a::")


if __name__ == "__main__":
    unittest.main()
