# Brand

A vernier scale: two rows of ticks with different pitch. Exactly one pair lines up, and that pair is the reading.

## Palette

| Role | Light ground `#ffffff` | Dark ground `#0d1117` |
|---|---|---|
| Loud: the measured interval, labels | `#111111` | `#fffff5` |
| Muted: the vendor's claim, secondary labels | `#666660` | `#9a9a90` |
| Mid: the ruler in the hero | `#b9b8ab` | `#4d5662` |
| Mass: the band behind the interval | `#ecebe0` | `#212830` |
| Hairline: gridlines in the figure | `#d9d8cb` | `#2f3742` |
| Teal (the aligned pair, the estimate) | `#0b7f77` (4.87:1) | `#3ecfc2` (9.83:1) |

Flat fills and strokes, no background. Teal appears on the aligned pair in the mark and the estimate tick in the hero and nowhere else; the figure has none. Lines in the dark files are a tenth thinner, same geometry.

## Mark

`docs/assets/mark-light.svg`, `mark-dark.svg`, `viewBox="0 0 65 64"`. Every tick is 5 wide.

- Main scale, pitch 15: ticks at x = 0, 15, 30, 45, 60, from y = 10 to y = 30.
- Sliding scale, pitch 11: ticks at x = 12, 23, 34, 45, 56, from y = 34 to y = 48.
- The pair at x = 45 is the only one that lines up. Both halves are teal and run long: y = 0 to 30 and y = 34 to 64.

It carries no letters. In one colour, fill every tick with ink; the long pair still reads.

## Hero

`docs/assets/hero-light.svg`, `hero-dark.svg`, an 880 x 260 box built from the same tick, one stroke weight. It keeps the ruler and the long teal tick and draws the interval in place of the sliding scale. An illustration, not data: no position in it is read from a result file. The words are Satoshi Medium outlined to paths, one size. Mark and hero are static files with no build step; edit the paths to change them.

- Ruler: 28 ticks at pitch 30, from x = 35, in mid. One tall muted tick, "claim": a published figure, a point with no width.
- "measured interval": a mass band behind the ruler from x = 260 to 590, and a loud error bar with end caps under it.
- "estimate": one long teal tick at the centre of the interval. The claim sits inside the band, as every published value in the figure sits inside its interval.

## Figure

`docs/assets/fig-prevalence-*.svg` is drawn from `data/wave4_analysis.json`. Every number in it is formatted from that file. Published values are muted, measured ones loud.

    python3 scripts/make_readme_figure.py    # write both themes; --check fails if they are stale
