# The semantic draw log, `enb-semdraw 1`

For a client that emits it (EnB-Next above SDL_GPU) and for anyone comparing two. The obligations are contract
C-DRW-2, C-DRW-3, section 13.3, O-DRW-1 and O-DRW-4; this file is the file format `semdraw.py` reads. Where it says
more than the contract (marked **harness**), the contract wording is still to be agreed.

One file per shot, `sem_NAME_FFFFF.json`, beside the shot. Emit one entry for each draw where the renderer receives it
from the game's scene layer, before any backend translation and before batching.

```
python tools/harness/semdraw.py derive RUN_DIR --out DIR      # from the proxy's device logs
python tools/harness/semdraw.py compare --exact A B           # one client, run to run
python tools/harness/semdraw.py compare --discrete A B        # against retail
```

## Rules

- **Numbers.** Every float is its IEEE-754 binary32 bits as 8 lower-case hex digits (`1.0` is `"3f800000"`, `-0.0` is
  `"80000000"`). Everything else is a whole number. D3D enums and states are D3D8's numeric values.
- **Exactly these keys.** A missing or extra key makes the log NOT COMPARABLE. Optional keys are named below.
- **`null` means not captured.** It never counts as equal ("Verdicts"). A client that can name a mesh or an asset
  writes it; one that cannot writes `null`, never a placeholder. `layout`, a texture's `w`, `h`, `form` and `hash` are
  required: with one of them null a comparison cannot pass.
- **Order.** `i` is the draw's place in the frame, from 0, over both layers. `layers` holds the `3d` and the `2d`
  draws, each in submission order. `layer` is `2d` when `view` has an identity 3x3 and a non-zero z translation
  (element 14), else `3d`.

## Fields

Top level: `format`, `shot` (the shot's name), `frame`, `counts` `{draws, 3d, 2d}`, `textures`, `layers`.

`textures[]`: `id` (its place in the table), `w`, `h`, `form`, `hash`, `src` (asset name or null).

- `form` `"bc"`: the texture stays block-compressed (DXT1-5). `hash` is FNV-1a 64 of level 0's compressed blocks, row
  of blocks by row, no pitch padding.
- `form` `"rgba8"` (**harness**: every uncompressed texture, 32-bit ones included): `hash` is FNV-1a 64 of level 0 as
  R, G, B, A bytes, rows top-down, no padding. Narrow channels are widened by bit replication (5 bits
  `v << 3 | v >> 2`; 6 bits `v << 2 | v >> 4`; 4 bits `v * 17`); no alpha reads 255; luminance L reads L, L, L; A8
  reads 0, 0, 0, A. `semdraw.py:rgba8_texel` is the executable definition. A palette texture has no hash.
- The hash is 16 lower-case hex digits; FNV-1a 64 starts at `cbf29ce484222325`, prime `100000001b3`.
- `raw` `{format, hash}` (**harness**, optional, the shim's only; a native client omits it): the D3DFORMAT and the
  hash of the device's own bytes. `--exact` compares it, so DXT2 against DXT3 shows; `--discrete` notes a different
  block format on its last line and does not fail on it (both are `bc`). Where an `rgba8` hash is null on both sides
  (a log from before the capture), a different `raw` hash of the same format is a DIFF; an equal one passes nothing.
- A palette, unknown or volume / cube texture has `form` and `hash` null in a shim-derived log.

Each draw:

| Key | Value |
|---|---|
| `i`, `layer` | above |
| `topo` | `point_list`, `line_list`, `line_strip`, `tri_list`, `tri_strip`, `tri_fan` |
| `prims`, `verts` | primitive count; vertex count (indexed draws: the NumVertices the game passed) |
| `layout` | `pos3` or `pos4t`, then `nrm3`, `col0`, `col1` as present, then `uvN:dims` for each set |
| `mesh` | `{name, hash}`: `CONTAINER.MESH` or null; a content hash of 16 hex digits or null (its canonical form is not yet defined, so write null) |
| `world`, `view`, `proj` | 16 floats each: D3D row vectors, left-handed, clip z in [0, 1] |
| `tex` | two entries, stages 0 and 1: an id in `textures`, or null when the stage has none |
| `texm` | one entry per stage (0-7) that transforms its coordinates, in stage order: `s`, `count` (1-4, nothing else), `projected` (**harness**: D3DTTFF_PROJECTED), `src` (`uv0`..`uv7`, `camera_normal`, `camera_pos`, `camera_reflect`), `m` (16 floats) |
| `mat` | below |
| `sort` | optional, `"depth"`: the game ordered this draw by a depth sort on float distances (O-DRW-4) |
| `skin` | optional, `true`, **harness**, the shim's only: the skin renderer's block (baseline.py's rule #37) |

`mat`: `blend` `{src, dst, op}` or `"off"`; `alpha_test` `{func, ref}` or `"off"`; `depth` `{func, write}` or `"off"`
(Z test off); `cull`; `fog` `{table_mode, vertex_mode, range, color, start, end}` (start, end floats) or `"off"`;
`lighting` `{on, color_vertex, diffuse_source, ambient_source, emissive_source, specular_source, ambient}`;
`color_write`; `other` (**harness**) `{fill, shade, zbias, texture_factor, stencil, specular, dither,
normalize_normals}`; `stages`, two of `{color_op, color_arg1, color_arg2, alpha_op, alpha_arg1, alpha_arg2,
texcoord_index, address_u, address_v, mag_filter, min_filter, mip_filter}`.

The values are what the game set, also where the device would ignore them (a stage after a disabled one).

## Comparison

`--exact` (O-DRW-1): every field of every draw in order, floats bit for bit; a null against a value is a DIFF. Two
reviewed exceptions of the device comparison apply: the texture matrices' columns the device never reads
(`drawmask.py`), and the skin block's order (rule #37: `skin` draws that are opaque, Z-writing triangle lists of FVF
0x252 with the identity world under a rotated view, consecutive in the frame, one camera, holding the same draws).

`--exact --shim-native`: a shim-derived log against a native one. A `mesh.name`, `mesh.hash`, `tex` `src` or `raw`
that only one side holds is not a difference; nothing else is relaxed.

`--discrete` (O-DRW-4): counts, states, layouts, materials and textures, paired in submission order within a layer.
Floats are not compared. A run of places where either log marks `sort: depth` is compared as a multiset: a largest
one-to-one matching of draws that do not differ. The skin block's order
(rule #37) passes when the block holds the same draws, each equal in every field this mode compares, no required field
null. A block, in both modes, is a run of consecutive skin draws that meet the preconditions above in both logs, at the
same places, under one view and projection. No other order is relaxed.

## Verdicts

The last line: the verdict, what was not compared, and what passed by a rule (`relaxed:` the masked matrix elements and
how many differed, skin draws and depth-sorted draws in another order, textures compared by their device hash, block
formats that differ).

| Verdict | Exit | Meaning |
|---|---|---|
| `SAME` | 0 | everything compared and equal |
| `DIFF` | 1 | something differs |
| `NOT COMPARABLE` | 2 | a log is missing, malformed or foreign, or holds no draw |
| `INCOMPLETE` | 2 | nothing differs, but a required field was null: the line names it |
| `PARTIAL` | 3 | nothing differs, and only the mode's expected omissions were not compared |

Expected omissions (`semdraw.py:EXPECTED`): `--exact`: `mesh.name`, `mesh.hash`, `tex0.src`, `tex1.src`, each null on
both sides (or on one under `--shim-native`). `--discrete`: those, floats, and how the `3d` and `2d` draws interleave.
Anything else not compared (`layout`, a texture's `w`, `h`, `form`, `hash`, a `raw` hash) is INCOMPLETE.

`--discrete` never reads SAME, and neither does a comparison of logs derived from retail (no mesh, no asset name).
A log derived from a device log written before the `rgba8` capture is INCOMPLETE wherever it draws an uncompressed
texture.

## Worked example

A frame of one draw: a HUD quad, alpha blended, with one 8 x 8 texture that was A4R4G4B4 on the device.

```json
{"format":"enb-semdraw 1","shot":"w_cargo","frame":28884,
"counts":{"draws":1,"3d":0,"2d":1},
"textures":[{"id":0,"w":8,"h":8,"form":"rgba8","hash":"9a0e1b5c44d2f7a1","src":null}],
"layers":{"3d":[],"2d":[
{"i":0,"layer":"2d","topo":"tri_list","prims":2,"verts":4,"layout":["pos3","col0","uv0:2"],
"mesh":{"name":null,"hash":null},
"world":["3f800000","00000000","00000000","00000000","00000000","3f800000","00000000","00000000","00000000","00000000","3f800000","00000000","c39e0000","00000000","00000000","3f800000"],
"view":["3f800000","00000000","00000000","00000000","00000000","3f800000","00000000","00000000","00000000","00000000","3f800000","00000000","00000000","00000000","c3a00000","3f800000"],
"proj":["3f800000","00000000","00000000","00000000","00000000","3faaaaab","00000000","00000000","00000000","00000000","bfb6db6e","bf800000","00000000","00000000","c3d64925","00000000"],
"tex":[0,null],"texm":[],
"mat":{"blend":{"src":5,"dst":6,"op":1},"alpha_test":"off","depth":{"func":8,"write":0},"cull":2,"fog":"off",
"lighting":{"on":0,"color_vertex":1,"diffuse_source":1,"ambient_source":0,"emissive_source":0,"specular_source":0,"ambient":8355711},
"color_write":15,
"other":{"fill":3,"shade":2,"zbias":0,"texture_factor":0,"stencil":0,"specular":0,"dither":0,"normalize_normals":0},
"stages":[
{"color_op":4,"color_arg1":2,"color_arg2":0,"alpha_op":4,"alpha_arg1":2,"alpha_arg2":0,"texcoord_index":0,"address_u":3,"address_v":3,"mag_filter":2,"min_filter":2,"mip_filter":0},
{"color_op":1,"color_arg1":2,"color_arg2":1,"alpha_op":1,"alpha_arg1":2,"alpha_arg2":1,"texcoord_index":1,"address_u":1,"address_v":1,"mag_filter":1,"min_filter":1,"mip_filter":0}]}}
]}}
```

Compared with itself, `--exact` reads `PARTIAL ... NOT COMPARED: mesh.hash (1), mesh.name (1), tex0.src (1)`.
