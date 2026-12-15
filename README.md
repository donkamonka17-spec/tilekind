# tilekind

Says which edge convention a tile image uses: **mirrored**, **equal** edges, **periodic** wrap, or **none**.
One file, `tilekind.py`; Python 3 and Pillow. MIT licence.

## Install

    python3 -c "import PIL"
    # if that prints nothing, Pillow is already there: skip the next line
    python3 -m pip install Pillow
    # then copy tilekind.py anywhere; there is nothing else to install

## Usage

    python3 tilekind.py TILE.png [--json]

`TILE.png` stands for your own image file. Only PNG, JPEG, BMP, GIF, TIFF and WEBP files are read
(chosen by file content, not by name); any other format, such as EPS, is refused with one line and exit 2,
and is never handed to an external converter. One file at a time: a directory is not looked into (it
ends as `cannot read DIR: IsADirectoryError`, exit 2), and stdin is not supported (`-` is taken as a file name).
An animated GIF, or any file with several frames, is judged on its first frame only. 16-bit gray images
(PNG) are scaled to 8-bit (value x 255 / 65535) before the comparison, so differences smaller than 1/256 of the
range are not seen; modes I and F (reachable through TIFF) are kept if already 0 to 255, else stretched from their own
minimum and maximum onto 0 to 255 (a constant one reads as uniform). Because the stretch uses the image's own minimum and maximum, a single extreme outlier pixel can flatten the rest to near zero and hide a seam (measured: one 100000 pixel in an otherwise normal I image turned a `mixed` verdict into `equal`). If Pillow is missing the message is
`tilekind: Pillow is required (python3 -m pip install Pillow)`, exit 2. Run every command in this README from the root of the clone.

Exit 0 whenever it gives a verdict (including `unknown`), 2 if the file cannot be read, is not a regular file (a FIFO or device is refused with one line),
or is more than 2048 pixels on a side (refused with one line; a 2000 px square would use about 400 MB).

## Examples

The `suggest:` lines name `seamcheck.py`, a separate tool that is not in this repo; `TILE.png` there is again a placeholder.

Make four synthetic 64 px tiles, then classify them (output below is from a real run):

    python3 gen_fixtures.py ex

    $ python3 tilekind.py ex/equal.png
    kind: equal (left/right equal, top/bottom equal)
    suggest: python3 seamcheck.py TILE.png --exact

    $ python3 tilekind.py ex/none.png
    kind: none (left/right none, top/bottom none)
    suggest: none (no flag verified for this kind)

    $ python3 tilekind.py ex/mirrored.png --json
    {"detail": {"left_right": {}, "top_bottom": {}}, "kind": "mirrored", "left_right": "mirrored", "near_cutoff": false, "size": [64, 64], "suggested": ["seamcheck.py TILE.png --exact"], "top_bottom": "mirrored"}

A side under 8 pixels gives a shorter JSON object: only `kind` (`unknown`), `reason`, `size` and `suggested` (an empty list); the other keys
(`left_right`, `top_bottom`, `detail`, `near_cutoff`) are absent, so check `kind` first.

A missing file prints `tilekind: cannot read ex/nope.png: FileNotFoundError` and exits 2.

## What is escaped in printed text

Every file name, path or argument tilekind prints (the two "cannot read" messages, and what argparse
echoes in a usage error, and the program name taken from argv[0]) is written with a backslash escape
for each character in the Unicode categories Cc (controls: LF, CR, ESC, TAB, VT, FF, NEL, DEL and so on),
Cf (format: RLO, ZWSP, BOM and so on), Zl (line separator), Zp (paragraph separator) and for lone
surrogates (what an invalid byte in a name becomes), for example `\x0a`, `\u2028`, `\udcff`.
Nothing else is changed: letters, ordinary spaces and NBSP print as they are. If an escaped name
would still begin (after leading whitespace, including NBSP) with `::` or `##[`, it is printed with a
`./` prefix. A last check puts the fixed label `tilekind: text ` in front of any such line.
Not covered: the JSON output holds no names; Pillow's own warnings are not rewritten; other unprintable
categories (Co private use, Cn unassigned) are printed as they are.

## Why

`seamcheck --exact` wants identical first and last lines, the default wants a smooth wrap, and
loomwork makes either kind depending on `--periodic`. A tile that fails the wrong mode looks broken
when it is not. None of the tools checked (textriage, texrepeat, seamcheck, loomwork and normcheck)
name the convention.

## The rules (exact, in this order, per axis; then combined)

Take the lines along an axis (columns for left/right, rows for top/bottom), n of them, RGB.

1. all lines identical: `uniform`.
2. line i equals line n-1-i for every i: `mirrored` (palindromic; its first and last lines are equal too).
3. first line equals last line: `equal`.
4. line i equals line (n-i) mod n for every i (loomwork `--periodic`: reflection about line 0): `periodic`.
5. otherwise compare the step across the wrap (mean absolute difference of last and first line) with
   `max(2.0, 2 x mean step between neighbouring lines)`: not above it is `periodic`, above it is `none`.

Both axes the same: that kind. One axis `uniform`: the other axis. Otherwise `mixed`.
A side under 8 pixels: `unknown`. No score is printed. A `note:` line appears when a wrap step lies
between 0.75 and 1.25 times the limit of rule 5 (a near-tie): look at the tile.

"Mirrored" means the tile itself is symmetric, which is what loomwork makes by default. A tile meant
to be placed with flipped copies is not detectable: any image can be tiled that way.

## Suggested flags

Printed only where the flag was run on a fixture of that kind and gave the intended verdict:

| kind | printed | checked result |
|---|---|---|
| equal | `seamcheck.py TILE --exact` | TILES |
| mirrored | `seamcheck.py TILE --exact` | TILES |
| periodic | `seamcheck.py TILE` (not `--exact`) | TILES; `--exact` gives DOES NOT TILE |
| none | nothing | seamcheck says DOES NOT TILE in every mode, so there is nothing to choose |
| mixed, uniform, unknown | nothing | not tried |
| any | no normcheck flag | `normcheck --tiling` said ok on loomwork normal maps, but also on the shifted (seamed) copy of one that the test tries (one case), so there it did not separate good from bad |

Run on one 64 px fixture per kind plus loomwork seed 3 (default and `--periodic`), seamcheck and normcheck
as published. See `tests/test_tilekind.py` (the flag tests run only
when `TILEKIND_SEAMCHECK` and friends point at the tools).

## Fixtures

    python3 gen_fixtures.py OUTDIR [LOOMWORK.py]

Makes `equal.png`, `periodic.png`, `mirrored.png`, `none.png` with Pillow; with a loomwork path also
`loom_mirrored.png`, `loom_periodic.png` and their `--normal` maps. A loomwork default normal map
classifies as `equal`, not `mirrored` (it is not symmetric).

## Limits (measured on synthetic tiles only)

- Rules 1 to 4 are exact pixel equality. A JPEG copy (quality 95) of an equal tile read `periodic`, of
  a mirrored tile `mixed`; a 48 px resize of mirrored still read `mirrored`, of equal read `periodic`.
- Rule 5 is a seamcheck-like heuristic and is blunt. Under about 32 px a seam of 20 percent of the
  period still read `periodic` (sizes 8 and 16); at 64 a 5 percent mismatch read `mixed`, at 128 and above it read `none`.
  So `periodic` means "no step bigger than usual", not "proved to wrap", and not "wraps without a
  doubled or shifted line".
- A rolled tile (a 37 px roll) read `periodic` or `mixed` here. The default seamcheck passes it and
  `seamcheck --exact` fails it: the doubled first/last line moves inside the tile, where this tool does not look.
  The suggestion for `periodic` therefore proves little; look at the tile.
- Noise at 8 px reads `periodic` and gets the seamcheck suggestion, which is a weak check there.
- Noise reads `periodic` (all steps are big). A seamed normal map (shifted 7 px) also read `periodic`.
- A smooth 64 px periodic tile came out near the cutoff because the floor of 2.0 dominates.
- Brick or checker tiles with a hard edge on the join may read `none` though they tile.
- Alpha is dropped (RGB only). 16-bit gray is reduced to 8-bit (see Usage). Real textures were barely tried (two photos, see the next point).
- The verdict describes the edge pixels only. It does not say the image is a tile: a 1024 px photograph that is
  not a tile read `periodic` and got the seamcheck suggestion, and a 32 px JPEG read `periodic` with the
  near-cutoff note. Look at the image.
- This repo does not include seamcheck. It is a separate tool, named seamcheck.

## Tests and skipped tests

    python3 -m unittest discover -s tests

33 tests. Without any environment variables 29 run and 4 are skipped (OK, skipped=4). The skips are the
tests that run the other tools, which are not bundled:

- `SeamcheckFlags` (3 tests: `test_suggested_flags_give_tiles`, `test_exact_is_wrong_for_periodic`,
  `test_none_fails_every_mode`) are skipped unless `TILEKIND_SEAMCHECK` is set to the path of `seamcheck.py`.
- `NormcheckFlags` (1 test: `test_tiling_ok_on_loomwork_normals_but_misses_a_shifted_one`) is skipped unless both
  `TILEKIND_NORMCHECK` (path of `normcheck.py`) and `TILEKIND_LOOMWORK` (path of `loomwork.py`) are set.

The CI workflow sets none of these, so CI runs 29 tests and skips these 4. The skipped tests were run once by hand with
all three variables pointing at local copies of seamcheck, normcheck and loomwork: all 15 tests the file held then passed (it holds 33 now). That run has not been repeated since, by hand or by CI.
