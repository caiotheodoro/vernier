# Brand

A vernier scale: two rows of ticks with different pitch. Exactly one pair lines up, and that pair is the reading.

## Palette

| Role | Light ground `#ffffff` | Dark ground `#0d1117` |
|---|---|---|
| Ink | `#111111` | `#fffff5` |
| Muted | `#666660` | `#9a9a90` |
| Teal (the aligned pair only) | `#0b7f77` (4.87:1) | `#3ecfc2` (9.83:1) |

Flat fills only. Teal appears on the aligned pair in the mark and hero and nowhere else; the figure is ink and muted.

## Mark

`docs/assets/mark-light.svg`, `mark-dark.svg`, `viewBox="0 0 65 64"`. Every tick is 5 wide.

- Main scale, pitch 15: ticks at x = 0, 15, 30, 45, 60, from y = 10 to y = 30.
- Sliding scale, pitch 11: ticks at x = 12, 23, 34, 45, 56, from y = 34 to y = 48.
- The pair at x = 45 is the only one that lines up. Both halves are teal and run long: y = 0 to 30 and y = 34 to 64.

It carries no letters. In one colour, fill every tick with ink; the long pair still reads.

## Hero

`docs/assets/hero-light.svg`, `hero-dark.svg`, a 900 x 300 box built from the same tick, 7 wide.

- Main scale: 29 ticks at pitch 30, from x = 30. Muted, except one tall ink tick: a published claim, a point with no width.
- Sliding scale: 13 ink ticks at pitch 27, a span below the main scale: a measured interval.
- One pair lines up, in teal, as in the mark. The words "claim" and "measured" are Satoshi Medium outlined to paths.

The hero is an illustration, not data: no position in it is read from a result file. Mark and hero are static files with no build step; edit the paths to change them.

## Figure

`docs/assets/fig-prevalence-*.svg` is drawn from `data/wave4_analysis.json`. Every number in it is formatted from that file.

    python3 scripts/make_readme_figure.py            # write both themes
    python3 scripts/make_readme_figure.py --check    # fail if they are stale
