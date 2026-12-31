# G6: the smallest text changes for the open points 2, 3 and 4 (DRAFT, not in force)

None of this is agreed. It needs the owner's approval, a fresh review, and EnB-Next's 0003 in the same step.
`[...]` marks what is filled in only with the owner's own words.

## Point 2. Contract 13.3, the last sentence before the O-DRW table

Now: "A scene in which it happens can't meet O-PIX-4 (4)."

New:

> A scene in which it happens can't meet O-PIX-4 (4). **1.14, one named exception** ([owner, date, words]): the ship's shadow, one
> 64x64 texture, in 14 pictures of `sp_land`, `sp_land_cam7`, `sp_land_pld` and `sp_land_pld_all`. It counts there because its hash is equal in all 14
> between the two renderers of one build. In 9 of them the 64-bit client's hash differs, at the sizes in test-status.md, which the
> owner accepted on 2026-12-30. It holds for the recordings of the frozen client only. Another drawn texture, another picture, or a
> shadow that differs between the two renderers, ends it for that scene.

Checked 2026-12-31: `sp_land` launchpad_target, surface; `sp_land_cam7` pland_1s, pland_2s5, surface; `sp_land_pld` surface; `sp_land_pld_all` surface_ 1309, 1493, 2290, 2295, 2409, 3595, 3679, 4195.
The exception covers our clients among themselves. Against the original the shadow is rows 7 and 23 of the list.

## Point 3. Test plan, row G6, one sentence at the end

> **Against retail** (1.14; [owner, date, words]). O-DRW-4 asks for equal draws, and EnB-Next's frozen client `d14eaa86d`, with the job board
> scenes from `76a03f7ad`, does not have them everywhere. For this one client the comparison counts for the gate when every difference stands in the table
> `docs/g6-differences.md`: scene and picture, what differs, its size, its cause or the word "unknown", and the owner's
> acceptance of that row. A difference that is not in the table, or is larger than its row says, fails the gate. A thing that was not compared is a
> row of its own, "not compared". The table is closed with this verdict: no later build may use it, and a later build is compared with
> the frozen client's own recordings (O-DRW-1).

Notes
- It changes no comparator, no tolerance and no deviation: the tools go on saying DIFF.
- The table is made from the comparison itself, not by hand from papers. A row without a size is not allowed. A row whose cause is only probable says "unknown (probable: ...)".

## Point 4. Test plan, row G6, after "One that is not caught fails the gate ..."

> `falloff`, `theta` and `phi` are fields of a spot light only. The game draws none in any stored log, and the cell `light_spot` is skipped (*owner, 2026-12-29*), so
> no fault is planted in them ([owner, date, words]). The day a log holds a spot light, the cell and the three faults are due before that log counts.

Checked 2026-12-31: 2,654 logs hold 394,294 directional and 86,784 point lights, no spot light.

## Correction, no approval of a rule: `tools/harness/gfxjudge.md:36-38`

It says that only `surface_2409` still has equal fog distances. Counted: 139 draws in 8 pictures: `surface_2409` 120; `sp_land` launchpad_target 3, surface 3; `sp_land_cam7` pland_1s 3, pland_2s5 3, surface 3; `sp_land_pld` surface 3; `sp_land_pld_all` surface_1493 1.
The owner's skip of `fog_step` rested on the old sentence, so the owner is told with the list.
