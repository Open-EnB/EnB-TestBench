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
The exception covers our clients among themselves. Against the original the shadow is rows 11 and 30 of the list, the rule itself row 12.

## Point 3. Against the original: contract and test plan together

The test plan alone is not enough: O-DRW-4 asks for equal draws and O-DRW-5 says that INCOMPLETE "never counts". Both stay as they are for every other client.

**Contract, one sentence under O-DRW-5:**

> **1.14, for one client only** ([owner, date, words]): for gate G6 the comparison of EnB-Next's `d14eaa86d` (the job board scenes: `76a03f7ad`) with the original counts by the closed table `docs/g6-differences.md`, in place of O-DRW-4's demand for equal draws and of this rule's verdict. The tools go on saying DIFF and INCOMPLETE. For every other client both rules hold unchanged.

**Test plan, row G6, at the end:**

> **Against the original** (1.14; [owner, date, words]). The gate counts when every difference and everything not compared between that one client and the original has a row in `docs/g6-differences.md`: where, how large, its cause or "unknown", and the owner's acceptance of that row. A row whose cause is "unknown" counts only if the owner's yes named that cause as unknown. The size is the row's own measure (pixels off, texture points, draws, or the named pictures); a row "not measured" or "not compared" holds only for the stored files it names, by their checksum. A difference in those stored recordings without a row, or larger than its row, fails the gate. The table is closed with the verdict. No later build may use it: a later build is compared with the frozen client's own recordings (O-DRW-1), and an intended change there is a new baseline under section 7.2. If a later build is compared with the original, O-DRW-4 holds in full.

It changes no comparator, no tolerance and no deviation. `docs/g6-differences.md` comes in the same pull request.

## Point 4. Test plan, row G6, after "One that is not caught fails the gate ..."

> `falloff`, `theta` and `phi` are fields of a spot light only. The game draws none in any stored log, and the cell `light_spot` is skipped (*owner, 2026-12-29*), so
> no fault is planted in them ([owner, date, words]). The day a log holds a spot light, the cell and the three faults are due before that log counts.

Checked 2026-12-31: 2,654 logs hold 394,294 directional and 86,784 point lights, no spot light.

## Correction, no approval of a rule: `tools/harness/gfxjudge.md:36-38`

It says that only `surface_2409` still has equal fog distances. Counted: 139 draws in 8 pictures: `surface_2409` 120; `sp_land` launchpad_target 3, surface 3; `sp_land_cam7` pland_1s 3, pland_2s5 3, surface 3; `sp_land_pld` surface 3; `sp_land_pld_all` surface_1493 1.
The owner's skip of `fog_step` rested on the old sentence, so the owner is told with the list.
