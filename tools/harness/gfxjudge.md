# Gate G6's judge

`gfxjudge.py` judges the renderer's test scene (test plan G6, RD-07): for each of its cells, the picture that Direct3D 8
draws against the one that SDL_GPU draws, on the same card.

**The picture verdict passes: 787 of 787 judged cells. Gate G6 as a whole is not met:** the coverage
rests in part on a listed exception (Coverage, below); conditions (4) and (5) of contract O-PIX-4 are open. 5 planted
mistakes of EnB-Next's 72 kinds are not caught; the gate names these five as exceptions (owner, 2026-12-29). Of TestBench's own
87 mistakes 24 pairs of mistake and cell are not caught, 20 of them new; the gate names these too (owner, 2026-12-30).

The owner accepted the limits on 2026-12-29 ("Yes, and I accept the limits you proposed"), knowing that they were set
after the results were seen, on one card, and that 5 planted mistakes get through. That was for a file of 778 cells. The
same day the owner accepted a limit of 1 step for one cell more, `fog_wide`, calculated by the same
rule; its pictures already existed, on one card. Eleven more cells cover states of the game that
no cell had. Their limits were calculated by the same rule and written down before anything of them was drawn; the owner
accepted them with contract 1.11 on 2026-12-30. Afterwards only `depth_far`'s background changed, no cell line and no limit.
The other limits are unchanged. `gfxlimits.txt` holds them, for one
cell file: per cell the limit and the sum of its calculated limits per pixel. Every run calculates them again. Limits
that come out different are not judged (exit code 2), and another cell file gets `NO GATE VERDICT`. A change to
`gfxlimits.txt` needs the owner's approval and an integrity review.

## What it compares

- Red, green and blue of every pixel. Each must keep the cell's limit. No average, no share of allowed misses, no pixel
  left out, no mark for pixels at an edge: a cell whose edge differs is refused and has to be explained.
- Cells with a computed answer: both pictures must show it.
- The verdicts that EnB-Next writes into its index are not read.
- Pictures from uncommitted source, from another cell file, from a replaced Direct3D 8, or with a wrong SHA-256 are not
  judged (exit code 2). Nor is a draw state for which there is no rule. Both pictures must come from one card and
  driver, SDL_GPU's from Direct3D 12, and lie under their cell's own name. The output names revision, card and driver.
- Three cells are skipped by the owner's decision of 2026-12-29. They are listed in `SKIPPED` in `gfxjudge.py`, and every
  run prints them with the reason. A skipped cell has not passed and is not an accepted difference.
  - `cube_map`: not used by the game or its art.
  - `light_spot`: not used by the client's code or the 2004 art. The code creates only point and directional lights, and
    none of the art's 6,371 `.w3d` files holds a light (EnB-Next's check).
  - `fog_step`: fog that starts and ends at the same distance is to be corrected in the scene configurations. EnB-Server
    refuses a planet with equal distances. Of our scenes the old recordings still have them in 139 draws of 8 pictures:
    `sp_land_pld_all` `surface_2409` 120 and `surface_1493` 1; `sp_land` `launchpad_target` 3 and `surface` 3; `sp_land_cam7` `pland_1s` 3,
    `pland_2s5` 3 and `surface` 3; `sp_land_pld` `surface` 3. (A correction of a fact, made 2026-12-31: this note
    named `surface_2409` only. It is none of contract 1.14's three changes. The owner was told, "eight landing pictures have those wrong
    fog values, not one", and let the skipped cells stay: "The 10 items you listed may stay too", 2026-12-31.)

## Coverage

A cell fits a drawn state when 17 axes are equal. Not among them are the set of lights, the viewport's depth range, the
world matrix's scale, the fog's two distances, the bump values and the cell's setup. Most combinations of the first four
with the other axes have no cell of their own. **These four are an exception, listed here axis by axis**, because the
renderer handles the axis separately from all others, or only together with the axes named. The code is that of the
frozen client (EnB-Next `d14eaa86d`, `src/platform/sdl/`).

| Axis | What the renderer does with it | Pairs that matter | Check |
|---|---|---|---|
| Set of lights | constants of the one vertex program (`gfx_sdl.cpp`, `lighting_block`); in no pipeline key and in no variant of the pixel program. The program adds each light to the vertex colours, nothing else | with the world's scale (its row) and with the colour sources (material or vertex colour), as both make the vertex colours. The game draws lit surfaces without specular | 545 lit cells, each with the 6 sets the game draws (none; point; 1, 2 and 4 directional; point and 2 directional) |
| Depth range | `min_depth` and `max_depth` of the viewport, nothing else; for vertices that are already transformed the renderer uses 0..1 (the game draws 7 such draws, all in 0..1 without a depth test). No program reads it. Fog comes from the distance, not from the depth | with the depth test, which both programs leave to the card, and with the **depth offset: not independent** (below) | the 673 cells without a setup of their own, each with the 9 ranges the game draws |
| World scale | part of the matrices of the one vertex program (`object_block`); in no pipeline key | with the **lights: not independent**. The program does not normalize the normal, so the scale changes the light. The game draws 1,069 lit draws with an even scale from 0.5 to below 1, all other 55,471 lit draws with 1. All 1,069 have no light switched on, so in them the scale changes no light. A further 1,231 draws without lighting have an uneven scale (0.12 to 244), all with fog: no cell and no check covers them, so for them the exception rests on reading the code alone. The normal also makes the camera texture coordinates; no scaled draw uses these. The cell is `scaled_normals` (scale 2) | the 544 lit cells with the usual world, each at scale 2 and at the game's 0.5 and 0.783 |
| Fog distances | two constants of the vertex program, which makes one factor from them; in no pipeline key | with the kind of fog, which has its cells. Equal distances are a case of their own: `fog_step`, skipped | the 119 cells with fog and the usual distances, each with those of `fog_wide` |

Bump values need no exception: none of the 76,709 draws of the 64-bit recording uses a bump operation. A setup is not a
state of the game but the cell's own surface, texture or target; 117 cells have one. 38 of the recording's 633 drawn
states have only such cells, and 29 of these are drawn in a range other than 0..1. For them the exception rests on the
code alone.

**Check** (2026-12-30, one card): these cells were drawn again by both renderers with the other values. The cell file is
that of EnB-Next `ca2165c00` (SHA256 `c4903fd26e939bd68422791115b22a28b5b00bfbcb122424a970d44f9240d085`), changed in
the one axis. The scripts and pictures are on the test PC only (`.work/cross`: `make.py`, `make2.py`, `cmp2.py`,
`cmp3.py`, `cmp4.py`, `cmp5.py`, `seen.py`, `seenf.py`, `seens.py`). The pictures are not evidence for the gate, only a test of the reasoning
above. **Its limits:** one axis was changed at a time, never two together, and not for the cells
with a setup.

- Lights: no pair of pictures is over its cell's limit. The planted mistake `lights.missing` (the last light is lost)
  shows in 519 of 545 cells for each of the 4 sets with a directional light, and is refused in 514 to 516. The colour sources
  exchanged (`light.dif`, `light.amb`, `light.emi`) show in 125 cells, and are refused in 117 to 122; without any
  light, `light.dif` shows in 42 and is refused in all.
- No planted mistake loses a **point light**: `lights.missing` takes the last light of a set, and that is always a
  directional one; for a point light alone the mistake is another kind of light (`lights`). The game draws with a point
  light alone 6,403 times and with a point and two directional lights 4,963 times. The reviewer therefore compared
  Direct3D 8's own pictures with and without the point light: it changes 516 of the cells that have a limit, and all 516
  go over it, alone and beside two directional lights. So the limits would refuse a lost point light in these cells.
- World scale: no pair of pictures is over its cell's limit at scale 2, 0.5 or 0.783; 539, 538 and 534 of 544 are
  equal. The rest differ by one step, but for skipped cells (all three at 0.5 and 0.783; at scale 2 `cube_map` is equal). The game draws 876 of its 1,069
  scaled lit draws at 0.5, and 0.783 is the middle one of the others. The limits are the usual cells' own, unchanged. At
  0.5 and at 0.783 the planted mistake `light.dif` shows in 123 cells and is refused in 119 (not in the three skipped
  ones and `log341`); `lights.missing` shows in 5 and is refused in all. Not drawn: these scales with other sets of
  lights than the cell's own, no light at all among them, though that is how the game draws them; and uneven scales.
- Fog distances: no pair of pictures is over its cell's limit with the distances of `fog_wide`; 107 of 119 are equal, 12
  differ by one step. The limits were calculated before drawing. The planted mistakes `fog`, `fog.range` and `fogdist`
  each show in all 119 and are refused in all.
- Depth range: the only picture over its limit is `wireframe` in the range 1..1. The game draws no wireframe (none of
  the draws of either recording). The planted mistake `setup.range` (the range is lost) shows in 557 of 673 cells in
  each of the 8 ranges other than 0..1, and is refused in 554.
- What shows and is not refused: the three skipped cells, and some cells where the mistake changes less than their limit.
- Not redrawn: the cells with a setup of their own (other texture contents and sizes, render targets, and some with their
  own depth range or viewport).

**No exception for the depth offset in a depth range; it has a cell, `bias_range`.** The card adds the offset after the viewport: its constant part
does not shrink with the range, its part from the slope does. In the redrawn cells both renderers agree, but there the
planted mistake `depth.bias` shows only in the range 0..1, so this proves nothing. The game draws an offset of 1 in the
range 0..0.95 and in no other (191 draws). `bias_range` has both, with the surface below in the same range. There the offset
left out, one step too large, and the range lost for the decal are each refused.

## Colour

**Limit = E + 1.2, rounded down.** E is the most the two renderers may differ before they round, in steps of 1/255. The
1.2 is what Direct3D 12 allows for the rounding, 0.6 on each side. E comes from the cell's draw state alone, never from
a picture.

| Part of the state | Adds to E | Reason |
|---|---|---|
| Uncompressed or compressed texel, constant colour | 0 | the same numbers, decoded by the same card |
| Texture with 5 bits a colour | 0.7 | two usual ways to widen it to 8 bits |
| Vertex colour | 0.1 | corners lie on a grid of 1/256 pixel; no colour of the scene changes by more than 25 steps a pixel |
| Lighting | 0.5 | the vertex colour may be held in 8 bits (assumed) |
| Specular | 1 | the same, and its power function (assumed) |
| Linear or anisotropic filter | 2 | the place between two texels has 8 bits, in two directions |
| Linear between mip levels | 1 | the same |
| Fog | 0.5 | the fog amount may have 8 bits (assumed) |

The later steps carry E on: a product or a sum adds the errors of its arguments, a doubling doubles them, a blend adds
the error of its factors.

**Limit 0** where E is 0, where the blend leaves the background or gives black, and for a colour channel that is masked
off.

**Cap:** 1 step, +1 each for blending, vertex colour, lighting, specular, fog and mip levels, +2 for a filter, doubled
by a doubling step.

## A smaller limit per pixel

One number for a cell has to hold for its worst pixel. `gfxpixel.py` calculates 697 of the 790 cells from the scene's
geometry, textures, lights and states: for every pixel the lowest and the highest value each colour can have. The errors
above then count only as far as they can matter there:

- a filter's error is a share of the range of the texels it can reach, not of the whole scale;
- a product weighs each factor's error with the other factor's highest value, a blend with its real factors;
- a colour that is held at black or white by more than its error has none left.

The pixel's limit is its E + 1.2, rounded down, and never more than the cell's. A pixel takes the largest E of itself and
its neighbours, because an edge may lie on either side of it.

**Pictures and limits:** no picture goes into a range or an E. Direct3D 8's picture is used for one check: it has to lie
inside the calculated range (2 steps of room). The plain background counts as inside, and so does either of the two
mixed a quarter with the pink of the probe drawn last. A pixel outside keeps the cell's limit, and a cell with
more of them than on 2026-12-29 (`OUTSIDE`: two each in `log187`, `log377` and `log405`, else none) fails: its picture is not the cell's
drawing. SDL_GPU's picture has no influence.

**Not calculated,** so the cell's limit holds in every pixel: 93 cells (3 of them skipped), among them those with an exact answer, the
receding plane, cube and bump maps, specular light, the spot light and the dot product. `judge` lists them by reason.

## Is a limit too wide?

`planted` answers it with the mistakes that `enb_gfx_scene render --fault` draws, one part of the state changed to the
nearest wrong value. Every mistake that changes SDL_GPU's picture at all must be refused, except the five named below, and every cell must refuse at
least one. It needs the full set: each of the 72 kinds (`KINDS`) once, drawn in every cell, from the same source, card
and driver as the pictures, and under the accepted limits. Otherwise there is no verdict. The output also says how many
are refused clearly, by 16 pixels beyond twice the limit.

## TestBench's own mistakes

The kinds above are EnB-Next's. The gate asks for mistakes that TestBench chooses, at least one per field of `mat`, `texm`,
`lights`, `material`, `bump`, `viewport` and `target` and per texture form, listed before their runs. They are the 87 of `gfxfaults.h`,
which sits between the scene and the renderer and says how it is built in. `own` judges them by the same rule:

- The program first draws every cell without a mistake. All 790 pictures must equal the stored ones to the byte.
- Every mistake must be drawn, once, by that same program on the same card and driver. A folder's name says which mistake it has.
  Two of different names with the same pictures are refused (exit code 2), unless they change nothing. An exchange of two whole
  folders would not be noticed.
- Every mistake must be refused in at least one cell, but the two in `OWN_WITHOUT_EFFECT`. These must change none of
  the 790 pictures, the skipped cells' included; one that does fails.
- A picture that shows a mistake and is not refused fails, unless the pair is listed here and is no larger.

Result on 2026-12-30, drawn by the 64-bit client's renderer (EnB-Next `5c2c974cf`, whose scene files are those of `3411dc3eb`),
all 87 by one program: 17,441 visible pictures of 85 mistakes, 17,417 refused, 24 not.

**20 are new.** The owner saw a sheet with them on 2026-12-30: "The 20 new mistakes are accepted and pass."
`OWN_SEEN` holds the pairs with these numbers:

| Mistake | Cell | Pixels | Largest step |
|---|---|---|---|
| `mat.stage0.alpha_op`: stage 0 alpha: the first argument alone | `bias_range` | 875 | 5 |
| `lights.diffuse`: diffuse colour with red and blue exchanged | `log022` | 1,530 | 3 |
| the same | `log104` | 1,441 | 7 |
| the same | `log287` | 907 | 5 |
| the same | `log499` | 1,001 | 3 |
| the same | `log564` | 846 | 3 |
| the same | `bias_range` | 631 | 11 |
| `lights.ambient`: the light's own ambient colour lost | `bias_range` | 836 | 12 |
| `lights.position`: position with z negated | `log341` | 21 | 2 |
| `material.diffuse`: diffuse colour with red and blue exchanged | `log022` | 1,887 | 3 |
| the same | `log341` | 17 | 2 |
| the same | `log499` | 1,299 | 3 |
| the same | `bias_range` | 759 | 10 |
| `material.diffuse_alpha`: opacity always 1 | `bias_range` | 875 | 5 |
| `material.ambient`: the diffuse colour is used as ambient | `log341` | 12 | 2 |
| the same | `bias_range` | 849 | 12 |
| `material.emissive`: emissive colour lost | `bias_range` | 791 | 13 |
| `tex.bgr565`: red and blue exchanged | `log341` | 3 | 1 |
| `mat.stage1.min_point`: stage 1 is reduced by single points | `log341` | 9 | 3 |
| the same | `shadow_redrawn` | 63 | 4 |

**4 were accepted before** under EnB-Next's names (`misc.spec`, `s1samp.min`; State, 1). They are in the same cells and no larger. `OWN_SEEN_BEFORE`:

| Mistake | Cell | Pixels | Largest step |
|---|---|---|---|
| `mat.other.specular`: the highlight is added always | `log341` | 2 | 1 |
| the same | `scaled_normals` | 29 | 1 |
| `mat.stage1.min_point`: stage 1 is reduced by single points | `log582` | 374 | 5 |
| the same | `log660` | 545 | 3 |

All 24 hold for these cells and limits only. Another cell file ends them.

**The program opens the graphics device without SDL's validation,** as the client that ships does (EnB-Next `sdl_device.cpp:136`: only with
`ENB_GPU_VALIDATE`). With it `target.frame` and `target.frame_fitted` stop the program: an SDL assertion finds the viewport larger than the
target. A first run on 2026-12-30 was drawn that way, and had no pictures of these two; the other 85 gave the same counts.

Without effect: `mat.color_write.reversed` (the one cell with a mask writes both red
and blue) and `mat.stage1.min_filter` (no cell filters the second texture anisotropically). `mat.color_write.lost` and
`mat.stage1.min_point` replace them, as the gate allows.

## The same as before?

`gfxjudge.py same --cells CELLS REFERENCE RENDER` compares two folders of SDL_GPU's pictures to the byte: a later build's
with stored ones of the frozen client (contract 1.12). All 790 cells count, also those that the judge skips. Both
must come from committed source, the same cell file, card and driver version, without a planted mistake; otherwise the exit
code is 2. Only a stored reference is accepted: `REFERENCES` in `gfxjudge.py` holds the SHA-256 of its `manifest.json`, so any other clean
render in its place is refused too. A difference (exit code 1) names its cells and needs a cause. It is no verdict of gate G6: pictures equal to the
stored ones can be equally wrong, and `judge` against Direct3D 8's pictures decides that.

Two of the stored references come from software renderers, so a computer without a graphics card can use them (test plan, gate G6: "self-exact baselines
on lavapipe and WARP"):

| Folder in `inputs/gfx-refs` | Drawn by | Repeats |
|---|---|---|
| `next-x64-d14eaa86d-warp` | WARP (Windows), the frozen 64-bit client's own renderer libraries | 3 runs, one in reversed order: 790 of 790 equal |
| `next-linux-3411dc3eb-lavapipe` | lavapipe (Linux, Mesa 25.2.8), built from `3411dc3eb`, whose renderer source is the frozen client's | 4 runs, one reversed, one with one thread: 790 of 790 equal |

Each is compared only with pictures of the same software renderer in the same version. **They say nothing about right or wrong:** against
Direct3D 8's pictures from the card 461 (WARP) and 593 (lavapipe) of 787 judged cells go beyond the cells' own limits, 671 and 705 beyond the judge's limits per pixel, cause not
examined. `judge`, `planted` and `own` refuse their pictures.

## State on 2026-12-30

Pictures of EnB-Next `3411dc3eb`, 790 cells, one card (RTX 3060 Ti). Against `d14eaa86d` (the client frozen on 2026-12-29)
only the test scene, its build and documents changed. The 1,558 pictures of the 779 older cells are the same to the byte, and so are the ten cells of `ca2165c00`:

- 787 cells are judged and all pass. Of these, 780 are equal, the eleven new ones among them, and 7 differ by one step in one pixel.
  The owner looked at these 7 (`log003`, `log046`, `log073`, `log386`, `log411`, `log566`, `log577`) and passed them
  (2026-12-29).
- The three skipped cells did not pass before the owner's decision, and no limit was widened for them (rows B3, B2 and A5
  of EnB-Next's `phase-6-acceptance.md`):
  - `cube_map` failed: 59 pixels, up to 85 steps. Checked with a calculation of our own: all 59 lie within half a texel of
    an edge between two sides of the cube, where a linear filter reaches across; 79 of the patch's pixels lie there.
  - `light_spot` failed: 210 pixels over the limit, up to 30 steps. Checked: one corner of the patch lies inside the inner
    cone, the card lets the falloff run on there (1.28 times the light by the formula), and Direct3D 8 is the brighter
    one in every differing value.
  - `fog_step` was open: its fog starts and ends at the same distance.
- The calculation fits: in 694 of its 697 cells no pixel of Direct3D 8's picture lies outside the range, in the other
  three (`log187`, `log377`, `log405`) two pixels each do.
- The limits per pixel are on average about half of the cell's limit.
- Planted mistakes: 72 kinds, 24,347 visible in the judged cells, 24,342 refused, 5 not. Every judged cell refuses at least
  one. With one limit per cell 46 were not refused (counted with the 67 kinds and 779 cells of 2026-12-29). The five kinds
  new since then: `setup.viewport` is refused in 742 cells, `setup.target` in 7, `lights.missing` in 5, `setup.range` in 4, `depth.bias_more` in 5. One kind, `fogdist`, shows in one judged cell only,
  `fog_wide`, and is refused there.

**What is missing, or was accepted as it is:**

1. **The 5**, accepted. The errors the rules allow are as large there; no rule was changed to get rid of them.

   | Mistake | Cell | Pixels | Largest step | The owner saw a difference |
   |---|---|---|---|---|
   | `s1samp.min`: the second texture reduced by single points | `log582` | 374 | 5 | yes, subtle |
   | the same | `log660` | 545 | 3 | yes, subtle |
   | `misc.spec`: a highlight colour that should be off | `log341` | 84 | 2 | no |
   | the same | `scaled_normals` | 29 | 1 | no |
   | `s1samp.mag`: the second texture enlarged in blocks | `log341` | 5 | 1 | no |

   The owner looked at the pictures, enlarged 8 times, on 2026-12-29: "I cannot see any difference in rows 3-5. I do see
   the difference in row 1 and 2, but it's subtle. If that was hidden in a small 64x64 area on screen I likely would not
   notice". Asked whether the test plan may name exactly these 5 as known exceptions: "Yes". `SEEN` holds the pairs
   with these numbers. Any other mistake that passes, or one of these with more pixels or a larger step, fails. They
   hold for these cells and limits only, in the file of 778 cells and, carried over once by contract 1.11 (owner, 2026-12-30), that of 790.
   Another cell file ends them.
2. **Five cells show one single colour** in Direct3D 8's picture: `alpha_x8r8g8b8`, `alpha_r5g6b5`, `alpha_x1r5g5b5`,
   `alpha_l8` and `unwritten_keyed`. Mistakes are still refused in them, but fewer kinds can show.
3. **The spread between several known-good cards** that G6 asks for. There is one card.
4. **The results were known** when this was written, also when the limits per pixel were. No number was fitted to them,
   and where two sets existed the smaller number was taken. Direct3D 8's pictures did help to find faults in the
   calculation (which triangle's slope counts, who owns a pixel on an edge, how a compressed block is rounded). G6 asks
   for limits set before any result is seen. The owner accepted these limits knowing that. For the eleven cells of
   2026-12-30 the limits came first; the rule was made before, with the older cells' results known.
5. **`gfxlimits.txt` holds a sum per cell.** Limits that move between the pixels of a cell and keep the sum would not be
   noticed. A checksum of all limits is better. It was to go in with the next change of that file; contract 1.11 only
   adds cells to the file and leaves it out. It goes in with the next change of the judge.
6. **`log309` is a little too wide.** The error for a 5-bit colour also goes to the texture's alpha, which has none in
   three formats. Its sum would be 15875 instead of 17261. The owner accepted the present number.

    python tools/harness/gfxjudge.py limits --cells cells.txt [--store]
    python tools/harness/gfxjudge.py judge --cells cells.txt PICTURES
    python tools/harness/gfxjudge.py planted --cells cells.txt PICTURES RENDER...
    python tools/harness/gfxjudge.py own --cells cells.txt PICTURES CLEAN RENDER...
