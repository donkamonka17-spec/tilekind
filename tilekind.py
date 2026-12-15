"""tilekind: say which edge convention a tile image uses. Standard library plus Pillow.

    python3 tilekind.py TILE.png [--json]

Kinds (decided per axis, then combined; rules are in README.md):
    mirrored   the tile is its own mirror image (palindromic) along the axis
    equal      first and last line are identical (not mirrored)
    periodic   first and last line differ, but the step across the wrap is
               no bigger than a typical step inside the tile
    none       none of the above: a seam is likely
Exit 0 on a verdict (any kind), 2 if the file cannot be read, is not a regular file, or is over 2048 px a side.
"""
import argparse
import json
import os
import stat
import sys
import unicodedata

MAX_SIDE = 2048   # larger images are refused (memory: a tuple per line)
MIN_SIDE = 8      # below this the rules do not mean much
RATIO = 2.0       # wrap step <= max(FLOOR, RATIO * mean interior step) -> periodic
FLOOR = 2.0
NEAR_LO, NEAR_HI = 0.75, 1.25   # wrap/limit band reported as "near the cutoff"


_ESC_CATS = ("Cc", "Cf", "Zl", "Zp", "Cs")


def esc(text):
    """text with every Cc, Cf, Zl, Zp character and every lone surrogate written as a
    backslash escape (\\x1b, \\u2028, \\udc80), so printed text cannot move the cursor,
    start a new line or hide anything. Other characters (letters, spaces, NBSP) are kept."""
    out = []
    for c in str(text):
        if unicodedata.category(c) in _ESC_CATS:
            n = ord(c)
            out.append("\\x%02x" % n if n < 0x100 else "\\u%04x" % n if n < 0x10000 else "\\U%08x" % n)
        else:
            out.append(c)
    return "".join(out)


def name(text):
    """esc() for a name or path; if the result would read as a workflow command at a
    line start (after leading whitespace, '::' or '##['), it gets a './' prefix."""
    t = esc(text)
    return "./" + t if t.lstrip().startswith(("::", "##[")) else t


def say(msg, file):
    """Print one line made of fixed text plus escaped parts. As a last guard, a line that
    would begin (after leading whitespace) with '::' or '##[' gets a fixed label."""
    if msg.lstrip().startswith(("::", "##[")):
        msg = "tilekind: text " + msg
    print(msg, file=file)


class _Parser(argparse.ArgumentParser):
    """usage errors go through esc(); argparse echoes unknown arguments raw otherwise."""

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, "%s: error: %s\n" % (self.prog, esc(message)))


def _lines(img, axis):
    """List of lines along `axis`: axis 'x' gives columns, 'y' gives rows. Each is a tuple."""
    w, h = img.size
    px = img.load()
    if axis == "x":
        return [tuple(px[x, y] for y in range(h)) for x in range(w)]
    return [tuple(px[x, y] for x in range(w)) for y in range(h)]


def _flat(a):
    return [c for p in a for c in p]


def _step(a, b):
    fa, fb = _flat(a), _flat(b)
    return sum(abs(p - q) for p, q in zip(fa, fb)) / len(fa)


def axis_kind(lines):
    n = len(lines)
    if all(l == lines[0] for l in lines):
        return "uniform", {}
    if all(lines[i] == lines[n - 1 - i] for i in range(n)):
        return "mirrored", {}
    if lines[0] == lines[-1]:
        return "equal", {}
    if all(lines[i] == lines[(n - i) % n] for i in range(n)):
        return "periodic", {"rule": "cyclic reflection about line 0"}
    inner = [_step(lines[i], lines[i + 1]) for i in range(n - 1)]
    mean = sum(inner) / len(inner)
    wrap = _step(lines[-1], lines[0])
    limit = max(FLOOR, RATIO * mean)
    info = {"wrap_step": round(wrap, 2), "interior_mean": round(mean, 2),
            "limit": round(limit, 2)}
    info["near_cutoff"] = NEAR_LO <= wrap / limit <= NEAR_HI
    return ("periodic" if wrap <= limit else "none"), info


def classify(img):
    img = img.convert("RGB")
    w, h = img.size
    if min(w, h) < MIN_SIDE:
        return {"kind": "unknown", "reason": "smaller than %d pixels on a side" % MIN_SIDE,
                "size": [w, h]}
    kx, ix = axis_kind(_lines(img, "x"))
    ky, iy = axis_kind(_lines(img, "y"))
    if kx == ky:
        kind = kx
    elif "uniform" in (kx, ky):
        # one axis carries no information; use the other
        kind = ky if kx == "uniform" else kx
    else:
        kind = "mixed"
    return {"kind": kind, "left_right": kx, "top_bottom": ky, "size": [w, h],
            "detail": {"left_right": ix, "top_bottom": iy},
            "near_cutoff": bool(ix.get("near_cutoff") or iy.get("near_cutoff"))}


# Flags checked by running the tools on the fixtures (tests/test_tilekind.py, README table).
# Kinds absent here get no suggestion. No normcheck flag is suggested: normcheck --tiling
# gave "ok" on good loomwork normal maps but also on the shifted (seamed) copy tried (one case), so it
# did not separate good from bad (README, "Suggested flags").
SUGGEST = {
    "equal": ["seamcheck.py TILE.png --exact"],
    "mirrored": ["seamcheck.py TILE.png --exact"],
    "periodic": ["seamcheck.py TILE.png   (without --exact, which fails this kind)"],
}


def main(argv=None):
    ap = _Parser(prog=name(os.path.basename(sys.argv[0]) or "tilekind.py"), description="classify a tile's edge convention")
    ap.add_argument("file")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        st = os.stat(a.file)
    except OSError:
        st = None  # missing or unreadable: the normal open reports it
    if st is not None and not stat.S_ISREG(st.st_mode) and not stat.S_ISDIR(st.st_mode):
        say("tilekind: cannot read %s as an image (not a regular file)" % name(a.file), sys.stderr)
        return 2
    try:
        from PIL import Image
        with Image.open(a.file) as im:
            if max(im.size) > MAX_SIDE:
                print("tilekind: image is %dx%d, larger than %d pixels on a side"
                      % (im.size[0], im.size[1], MAX_SIDE), file=sys.stderr)
                return 2
            im.load()
            res = classify(im)
    except Exception as e:  # unreadable or not an image
        say("tilekind: cannot read %s: %s" % (name(a.file), type(e).__name__), sys.stderr)
        return 2
    sug = SUGGEST.get(res["kind"], [])
    if a.json:
        res["suggested"] = sug
        print(json.dumps(res, sort_keys=True))
        return 0
    if res["kind"] == "unknown":
        print("kind: unknown (%s)" % res["reason"])
        return 0
    print("kind: %s (left/right %s, top/bottom %s)" % (res["kind"], res["left_right"], res["top_bottom"]))
    if res["near_cutoff"]:
        print("note: a wrap step is near the cutoff; look at the tile")
    for s in sug:
        print("suggest: python3 " + s)
    if not sug:
        print("suggest: none (no flag verified for this kind)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
