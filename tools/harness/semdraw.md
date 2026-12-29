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
- **`null` means not captured.** It never counts as equal ("Verdicts"), except a name between two native
  logs ("Comparison"). A client that can name a mesh or an asset
  writes it; one that cannot writes `null`, never a placeholder. `layout`, a texture's `w`, `h`, `form` and `hash` are
  required: with one of them null a comparison cannot pass.
- **Order.** `i` is the draw's place in the frame, from 0, over both layers. `layers` holds the `3d` and the `2d`
  draws, each in submission order. `layer` is `2d` when `view` has an identity 3x3 and a non-zero z translation
  (element 14), else `3d`.

## Fields

Top level: `format`, `shot` (the shot's name), `frame`, `counts` `{draws, 3d, 2d}`, `textures`, `layers`.

`textures[]`: `id` (its place in the table), `w`, `h`, `form`, `hash`, `src` (asset name or null).

- `kind` `"cube"` (optional): a cube texture; absent for a 2D one. Its `hash` runs on over level 0 of the six faces, in
  the order +X, -X, +Y, -Y, +Z, -Z.
- `form` `"bc1"` (DXT1), `"bc2"` (DXT2, DXT3), `"bc3"` (DXT4, DXT5): the texture stays block-compressed. `hash` is
  FNV-1a 64 of level 0's compressed blocks, row of blocks by row, no pitch padding.
- `form` `"v8u8"`: level 0's stored bytes, row by row, no padding. The shim has no hash for it.
- `form` `"rgba8"` (**harness**: every uncompressed texture, 32-bit ones included): `hash` is FNV-1a 64 of level 0 as
  R, G, B, A bytes, rows top-down, no padding. Narrow channels are widened by bit replication (5 bits
  `v << 3 | v >> 2`; 6 bits `v << 2 | v >> 4`; 4 bits `v * 17`); no alpha reads 255; luminance L reads L, L, L; A8
  reads 0, 0, 0, A. `semdraw.py:rgba8_texel` is the executable definition. A palette texture has no hash.
- The hash is 16 lower-case hex digits; FNV-1a 64 starts at `cbf29ce484222325`, prime `100000001b3`.
- `raw` `{format, hash}` (**harness**, optional, the shim's only; a native client omits it): the D3DFORMAT and the
  hash of the device's own bytes. `--exact` compares it, so DXT2 against DXT3 shows; `--discrete` notes a different
  block format of one form on its last line and does not fail on it. Where an `rgba8` hash is null on both sides
  (a log from before the capture), a different `raw` hash of the same format is a DIFF; an equal one passes nothing.
- A palette, V8U8, unknown or volume / cube texture has `form` and `hash` null in a shim-derived log.

Each draw:

| Key | Value |
|---|---|
| `i`, `layer` | above |
| `topo` | `point_list`, `line_list`, `line_strip`, `tri_list`, `tri_strip`, `tri_fan` |
| `prims`, `verts` | primitive count; vertex count (indexed draws: the NumVertices the game passed) |
| `layout` | `pos3` or `pos4t`, then `nrm3`, `col0`, `col1` as present, then `uvN:dims` for each set, in this order. A bump basis is three sets of 3 after the texture coordinates |
| `mesh` | `{name, hash}`: `CONTAINER.MESH` or null; contract 13.3's mesh hash, which a native writer must write, or null where the data could not be read. The shim has neither |
| `world`, `view`, `proj` | 16 floats each: D3D row vectors, left-handed, clip z in [0, 1] |
| `tex` | two entries, stages 0 and 1: an id in `textures`, or null when the stage has none |
| `texm` | one entry per stage (0-7) that transforms its coordinates, in stage order: `s`, `count` (1-4, nothing else), `projected` (**harness**: D3DTTFF_PROJECTED), `src` (`uv0`..`uv7`, `camera_normal`, `camera_pos`, `camera_reflect`), `m` (16 floats) |
| `mat` | below |
| `skin` | optional, `true`, **harness**, the shim's only: the skin renderer's block (baseline.py's rule #37). `raw` and `skin` are how a reader knows a log the shim derived, so a native client must never write them: it would get the shim's exceptions. No proxy writes a mesh hash yet |
| `program`, `lights`, `material`, `bump`, `viewport`, `target` | optional, a native client's only, below: all six in every draw of the log, or none |

The six all-state keys (**harness**, proposed: EnB-Next's `ENB_SEMDRAW=2`; gate G6 needs them, and the contract is to
define them): `program` a name (`"fixed"`); `lights` the active ones by rising number, each `{n, type (1 point, 2 spot,
3 directional), diffuse, specular, ambient (4 floats each), position, direction (3), range, falloff, attenuation (3),
theta, phi}`; `material` `{diffuse, ambient, specular, emissive (4 each), power}`; `bump` two of `{m (4), lscale,
loffset}`; `viewport` `{x, y, w, h, min_z, max_z}` (the last two floats); `target` `"frame"` or `{w, h, form}`.

`mat`: `blend` `{src, dst, op}` or `"off"`; `alpha_test` `{func, ref}` or `"off"`; `depth` `{func, write}` or `"off"`
(Z test off); `cull`; `fog` `{table_mode, vertex_mode, range, color, start, end}` (start, end floats) or `"off"`;
`lighting` `{on, color_vertex, diffuse_source, ambient_source, emissive_source, specular_source, ambient}`;
`color_write`; `other` (**harness**) `{fill, shade, zbias, texture_factor, stencil, specular, dither,
normalize_normals}`; `stages`, two of `{color_op, color_arg1, color_arg2, alpha_op, alpha_arg1, alpha_arg2,
texcoord_index, address_u, address_v, mag_filter, min_filter, mip_filter}`.

Beside `layers`, with the all-state keys only, all three or none (contract 1.10, proposed): `unlogged` `{sky, sky_bloom,
movie}`, how often each was drawn past the log; `ops`, the clears `{at, op: "clear", target, viewport, color, z}`
(`color` a whole number, `z` a float, null where not cleared) and copies `{at, op: "copy", source, from, target, to}`
(`source` `"frame"` or a texture's `id`; `from`, `to` `{level, face, x, y, w, h}`) in order, `at` the `i` of the next
draw; `errors`, texts, what the writer could not name. Only in a log with an error may a `target` be null. With these
keys a texture has `"drawn": true` when part of its level 0 was last written by the renderer (a clear, a copy, a draw or
a movie frame) and not uploaded: its `hash` is then the renderer's own output. Every texture in the table is used by a
draw or a copy.

The values are what the game set, also where the device would ignore them (a stage after a disabled one).

## Comparison

`--exact` (O-DRW-1): every field of every draw in order, floats bit for bit; a null against a value is a DIFF.
Between two native logs there is no exception, and a `mesh.name` or `src` that is null on both sides is equal where the
mesh's or texture's hash is known and equal (O-DRW-5). Where a log is derived by the shim, two reviewed exceptions of
the device comparison apply: the texture matrices' columns the device never reads
(`drawmask.py`), and the skin block's order (rule #37: `skin` draws that are opaque, Z-writing triangle lists of FVF
0x252 with the identity world under a rotated view, consecutive in the frame, one camera, holding the same draws).

`--exact --shim-native`: a shim-derived log against a native one. A `mesh.name`, `mesh.hash`, `tex` `src` or `raw`
that only one side holds is not a difference; nothing else is relaxed. Refused for two native logs when both hold a mesh hash.

`--discrete` (O-DRW-4): counts, states, layouts, materials and textures, paired in submission order within a layer.
Floats are not compared. How the two layers interleave is. The skin block's order
(rule #37) passes when the block holds the same draws, each equal in every field this mode compares, no required field
null. A block, in both modes, is a run of consecutive skin draws that meet the preconditions above in both logs, at the
same places, under one view and projection. No other order is relaxed.

The all-state keys, in both modes: compared when both logs hold them (`--discrete` without their floats). In one log
only they count as a required field that is null: INCOMPLETE. So write a log for a comparison against retail without
them.

`unlogged`, `ops` and `errors`, in both modes: an error in either log is NOT COMPARABLE; a number above 0 in `unlogged`
is INCOMPLETE (two different numbers: DIFF); `ops` are compared in order (`--discrete` without `z`, `min_z`, `max_z`). In
one log only: INCOMPLETE. In neither: compared as before, and the last line says so; such a pair does not count for
contract O-PIX-4 (4). `drawn` excepts nothing: another hash is a DIFF, and the last line counts such textures.

## Verdicts

The last line: the verdict, what was not compared, and what passed by a rule (`relaxed:` the masked matrix elements and
how many differed, skin draws in another order, textures compared by their device hash, block formats that differ). It
also says how many names were null on both sides, in how many logs the all-state keys were in both, one or neither (and
the same for the clears and copies), and how many uses of textures drawn into there were, and how many of those had another hash.

| Verdict | Exit | Meaning |
|---|---|---|
| `SAME` | 0 | everything compared and equal |
| `DIFF` | 1 | something differs |
| `NOT COMPARABLE` | 2 | a log is missing, malformed or foreign, or holds no draw |
| `INCOMPLETE` | 2 | nothing differs, but a required field was null: the line names it |
| `PARTIAL` | 3 | nothing differs, and only the mode's expected omissions were not compared |

Expected omissions (`semdraw.py:EXPECTED`): `--exact`: `mesh.name`, `mesh.hash`, `tex0.src`, `tex1.src`, each null on
both sides (or on one under `--shim-native`). `--discrete`: those and floats.
Anything else not compared (`layout`, a texture's `w`, `h`, `form`, `hash`, a `raw` hash, the all-state keys,
clears and copies, unlogged drawing) is INCOMPLETE.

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
"mesh":{"name":null,"hash":"4c1f0a6be27d9385"},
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

Compared with itself, `--exact` reads `SAME ... names null on both sides: 2`.
