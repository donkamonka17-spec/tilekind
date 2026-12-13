"""Make one fixture per kind. Usage: python3 gen_fixtures.py OUTDIR [LOOMWORK.py]

Pillow-made: equal.png, periodic.png, mirrored.png, none.png (deterministic, no random).
With a loomwork.py path: loom_mirrored.png (default) and loom_periodic.png (--periodic),
plus loom_*_normal.png (their --normal maps).
"""
import math
import os
import subprocess
import sys

from PIL import Image


def smooth(x, y, px, py):
    """Smooth non-symmetric function; period px in x, py in y."""
    a = 2 * math.pi * x / px
    b = 2 * math.pi * y / py
    return (math.sin(a + 0.7) + math.sin(2 * b + 0.3 * math.sin(a)) + math.sin(a + b + 1.1)) / 3


def build(size, px, py, f=smooth):
    img = Image.new("RGB", (size, size))
    pix = img.load()
    for y in range(size):
        for x in range(size):
            v = f(x, y, px, py)
            pix[x, y] = (int(127 + 120 * v), int(127 + 100 * math.sin(3 * v + 1)),
                         int(127 + 90 * math.cos(2 * v)))
    return img


def make(outdir, size=64, loomwork=None):
    os.makedirs(outdir, exist_ok=True)
    out = {}
    # equal edges: period w-1, so last line == first line, no mirror symmetry
    out["equal.png"] = build(size, size - 1, size - 1)
    # periodic: period w, first and last lines differ by one step
    out["periodic.png"] = build(size, size, size)
    # mirrored: a quadrant flipped into the other three
    q = build(size // 2, 4 * size, 4 * size)  # smooth quadrant, not itself periodic
    m = Image.new("RGB", (size, size))
    m.paste(q, (0, 0))
    m.paste(q.transpose(Image.FLIP_LEFT_RIGHT), (size // 2, 0))
    m.paste(q.transpose(Image.FLIP_TOP_BOTTOM), (0, size // 2))
    m.paste(q.transpose(Image.ROTATE_180), (size // 2, size // 2))
    out["mirrored.png"] = m
    # none: the pattern's period does not match the tile (a seam at the join)
    out["none.png"] = build(size, size * 0.8, size * 0.8)
    for name, im in out.items():
        im.save(os.path.join(outdir, name))
    if loomwork:
        for tag, extra in (("mirrored", []), ("periodic", ["--periodic"])):
            base = os.path.join(outdir, "loom_" + tag)
            subprocess.run([sys.executable, loomwork, "--seed", "3", "--size", str(size),
                            "--out", base + ".png", "--normal", base + "_normal.png"] + extra,
                           check=True, stdout=subprocess.DEVNULL)
    return sorted(os.listdir(outdir))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("usage: gen_fixtures.py OUTDIR [LOOMWORK.py]")
    print("\n".join(make(sys.argv[1], loomwork=sys.argv[2] if len(sys.argv) > 2 else None)))
