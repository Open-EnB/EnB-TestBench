# Gate G6's judge (draft)

`gfxjudge.py` judges the renderer's test scene (test plan G6, RD-07): for each of its cells, the picture that Direct3D 8
draws against the one that SDL_GPU draws, on the same card.

**Everything here is proposed.** The owner has not accepted the rules, so the tool prints `NO GATE VERDICT` whatever it
finds. On acceptance `STATUS` in `gfxjudge.py` changes, in the same change as the test plan, and the limits are stored.

## What it compares

- Red, green and blue of every pixel. Each must keep the cell's limit. No average, no share of allowed misses, no pixel
  left out, no mark for pixels at an edge: a cell whose edge differs is refused and has to be explained.
- Cells with a computed answer: both pictures must show it.
- The verdicts that EnB-Next writes into its index are not read.
- Pictures from uncommitted source, from another cell file, from a replaced Direct3D 8, or with a wrong SHA-256 are not
  judged (exit code 2). Nor is a draw state for which there is no rule.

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

**Open:** a cell whose fog starts and ends at the same distance neither passes nor fails. What is right there is the
owner's open decision.

## Is a limit too wide?

`planted` answers it with the mistakes that `enb_gfx_scene render --fault` draws, one part of the state changed to the
nearest wrong value. Every mistake that changes SDL_GPU's picture at all must be refused, and every cell must refuse at
least one. The output also says how many are refused clearly, by 16 pixels beyond twice the limit.

## State on 2026-12-29

Pictures of EnB-Next `ddc9f87a4`, 778 cells, one card (RTX 3060 Ti):

- 775 pass. Of these, 768 are equal and 7 differ by one step in one pixel.
- Three cells do not pass. EnB-Next explains each; the owner's decision on them is open (rows B3, B2 and A5 of its
  `phase-6-acceptance.md`). They stay refused or open until then, and no limit is widened for them.
  - `cube_map` fails: 59 pixels, up to 85 steps. Checked with a calculation of our own: all 59 lie within half a texel of
    an edge between two sides of the cube, where a linear filter reaches across; 79 of the patch's pixels lie there.
  - `light_spot` fails: 210 pixels over the limit, up to 30 steps. Checked: one corner of the patch lies inside the inner
    cone, the card lets the falloff run on there (1.28 times the light by the formula), and Direct3D 8 is the brighter
    one in every differing value.
  - `fog_step` is open: its fog starts and ends at the same distance.
- Planted mistakes: 67 kinds, 23,403 visible, 23,357 refused, 46 not. Every cell refuses at least one.

**What is missing:**

1. **The 46.** They lie in 31 cells with limits from 3 to 14; 17 of them are the second texture's reducing filter, 14 an
   argument of the first stage's alpha. The limits are wide because one number has to hold for the worst pixel of the
   cell. The rule was meant per pixel, from a picture calculated in double precision; that can only give a smaller E.
   The calculation is not written, so it is not known how many of the 46 it would refuse.
2. **Five cells show one single colour** in Direct3D 8's picture: `alpha_x8r8g8b8`, `alpha_r5g6b5`, `alpha_x1r5g5b5`,
   `alpha_l8` and `unwritten_keyed`. Mistakes are still refused in them, but fewer kinds can show.
3. **The spread between several known-good cards** that G6 asks for. There is one card.
4. **The results were known** when this was written. No number was fitted to them, and where two sets existed the
   smaller number was taken, but G6 asks for limits set before any result is seen. The owner has to accept that too.

    python tools/harness/gfxjudge.py limits --cells cells.txt
    python tools/harness/gfxjudge.py judge --cells cells.txt PICTURES
    python tools/harness/gfxjudge.py planted --cells cells.txt PICTURES RENDER...
