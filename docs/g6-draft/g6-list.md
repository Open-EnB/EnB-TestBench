# G6: every difference from the original, and everything not compared (draft for review, 2026-12-31)

**G6 is not met yet.** This list is what stands between the comparison and "met". Nothing in it is accepted by being listed.

- **Our side:** EnB-Next's frozen 64-bit client `d14eaa86d` (`next-transitional-x64-b052ad3d`); the job board scenes from `76a03f7ad`. "32-bit" is the frozen 32-bit client on Direct3D 8 (`next-transitional-910d9713`).
- **The original:** `retail-249f8524`. Its own two runs were compared in the six pictures of row 13 and in the nine of row 14: equal to the byte.
- **How:** stored recordings only, no new run of the original. All 434 pairs of draw logs, by script; the [appendix](g6-appendix.md) gives each pair its row. A pair without a row stops the script; there is none.
- **Result:** 285 pairs show no difference in the draw fields that were compared (227 at the same frame, 58 at another), 149 differ. In 13 of the 285 a texture could not be compared from the stored files: rows 9, 10 and 12.
- **Pixels** are given as: pixels that differ / largest step of 255 / pixels off by more than 8. A picture has 1,310,720.
- "Unknown (probable: ...)" means that the cause fits but was not proven.
- The owner's words marked * were read in the owner's own message; the others were passed on by EnB-Next's coordinator. **"Closing answer"** is the owner's "Yes, Phases 6 and 7 may be closed, with these differences"* (2026-12-31 08:44 UTC). It answered for the phases and for the nine rows shown then; it did not name G6.

## A. No yes from the owner for this difference

| # | What | Where | Size | Cause | What the owner has said |
|---|---|---|---|---|---|
| 1 | **A line of text under the opening movie is missing** (a trademark notice) | `_det_idle`, frames 30, 60, 100, 200 | 4 draws; 1,925 / up to 255 / 1,925 | Unknown (probable: subtitles were removed as unused, EnB-Next D4) | Not asked. On 22 December the owner said that legal notices are never removed |
| 2 | **Galaxy map** | `sp_galaxymap`, `dump_galaxymap_open` | 64-bit 16,480 / 132 / 170; 32-bit 11,443 / 104 / 77. The draws are equal at the same frame. The map's own texture (256x256) differs; how much is **not measured** | **Unknown** | **The difference from the original was not named to the owner and is not accepted.** The owner's yes of 2026-12-30 was about 0.017 % of the pixels between the 32-bit and the 64-bit client |
| 3 | **A gas cloud at a destroyed enemy** looks a little different. New today | `sp_combat` and `sp_nexttarget`, nine pictures from `fighting` on | 64-bit up to 117,562 / 198 / 11,482, 32-bit up to 101,115 / 159 / 11,304 (`loot_window`). Average change of these pixels -3 to +7 steps | **Unknown** (probable: other chance numbers for the particles). Draws and textures agree, the matrices to the last digits in the three pictures checked; the original's logs do not hold a draw's corners | Not named |
| 4 | Ground texture of sector 3679 | `sp_land_pld_all`, `surface_3679` | 137 of 65,536 texels, at most 2 of 255. Whole picture on 32 bits 39,996 / 181 / 130 | The 137 texels have another stored light direction; why is unknown (probable: ties, as in row 5) | Not named |
| 5 | Ground texture of sector 2409 against the original | `surface_2409` | 5,353 of 262,144 texels, at most 20 of 255. Seen on 32 bits: 8 pixels by one step | 5,351 have another stored light direction: two directions are exactly equally near and rounding decides. 66 edge cells were not calculated | Accepted 64 against 32 bits only (the 14 results, 2026-12-30) |
| 6 | Ground of sector 2295 and of `launchpad_target` | `sp_land_pld_all`, `sp_land` | 1 texel, and 20 texels, by one step | Unknown (probable: rounding) | Not named against the original |
| 7 | The ship's shadow against the original | five pictures: `surface_1493`, `surface_3595`, `sp_land_pld` surface, `sp_land_cam7` surface and `pland_2s5` | 1 to 3 of 4,096 texels, one step, once 2 of 63 | Unknown (probable: rounding) | Accepted 64 against 32 bits only (2026-12-30) |

Rows 4 to 7 were measured with our reconstruction of the original, whose texture has the same hash as the original's in each of them.

## B. Not compared

| # | What | Where | What is known |
|---|---|---|---|
| 8 | Skipped test cells `cube_map`, `light_spot`, `fog_step` | test scene | Neither passed nor accepted; the owner skipped them on 2026-12-29. No stored log holds a spot light: 2,654 logs hold 394,294 directional and 86,784 point lights. **`fog_step`:** the paper behind the skip says that only sector 2409 still has equal fog distances. That is wrong: 139 draws in 8 pictures have them, 120 in 2409 and 19 in seven other landing pictures |
| 9 | The map's texture | row 2 | Not measured |
| 10 | Six pictures with a text texture (128x128) of another hash | `sp_warp` `nav_target`, `warping_3s`, `warping_8s`, `warped`; `sp_flight` `warping_8s`, `warped` | Unknown (probable: the scanner's text, as in row 20). Whether the text is the same was not checked |
| 11 | Mesh names and hashes, texture sources, a draw's corners, state logs | all | The original's recordings do not hold them |
| 12 | Three planted faults: `falloff`, `theta`, `phi` | test scene | Fields of a spot light only; no fault was planted in them |
| 13 | **Six pictures at another frame** | below | No comparison at the same moment exists |

### Row 13: what is known without a new run

The frames differ because the harness also counts the original's file openings while it waits, not because of the client's speed. Our two clients took each picture at the same frame. Both of the original's runs give the same picture to the byte.

| Picture | Frame ours / original | Draws ours / original | Picture, 64-bit | Picture, 32-bit | Other pictures of the same scene | Cause of the difference |
|---|---|---|---|---|---|---|
| `_sb_manufacture_exit` `manu_closed` | 6489 / 6608 | 3D 107 / 99 | 319,508 / 255 / 50,424 | 259,159 / 255 / 50,270 | the other three have equal draws | Unknown (probable: another moment of the room's animation) |
| `sb_manufacture` `manu_item` | 5906 / 5966 | 2D 219 / 218 | 1,159 / 13 / 376 | 1,159 / 13 / 376 | the other three have equal draws | The wait cursor is the draw more; the moment |
| `sb_rooms` `aim_manufacture` | 9938 / 9998 | 3D 103 / 93 | 317,901 / 255 / 13,966 | 114,536 / 246 / 10,441 | equal but for rows 19 and 21 | Unknown (probable: another moment) |
| `sb_rooms` `docked` | 31870 / 32200 | 3D 101 / 105 | 1,264,989 / 254 / 853,739 | 1,264,988 / 254 / 853,738 | as above | Unknown (probable: another arrival place). The whole view is another one |
| `sb_talk` `talk_first` | 5048 / 5198 | one 2D draw 6 / 8 triangles | 391,305 / 254 / 88,975 | 215,003 / 254 / 88,786 | `talk_second` has equal draws | Unknown (probable: another moment) |
| `ui_account` `quit_menu_docked` | 13644 / 13743 | 3D 110 / 103 | 1,109,924 / 228 / 631,037 | 1,109,923 / 228 / 631,037 | sign-in pages, row 17 | The arrival place is drawn by lot |

The seventh, `sp_flight` `steered`, is **closed**: the 32-bit client and a kept 64-bit run with the original's input times took it at the original's frame, 9792, and have no difference in the draws.
The same run closes `nav_nearest`, `nav_next1`, `nav_target` and `warping_3s`: the stored 64-bit recording steered a little differently there.

## C. Differences with an earlier yes

| # | What | Pictures | Size | Cause | The owner's words |
|---|---|---|---|---|---|
| 14 | Pixels differ although the draws agree | 244 of the 285 pairs; 25 of the 227 at the same frame are equal to the byte | Same frame, 64-bit: `surface_2409` 547,806 / 165 / 489,428 (32-bit 8 / 1 / 0); then `aim_analyze` 467,122 / 254 / 15,172 and about 4,800 pixels off by more than 8 in station pictures (32-bit: under 20) | 2409: its fog starts and ends at the same distance. Stations: shifts under a pixel, by their size, not traced draw by draw. The nine combat pictures are row 3 | 2409: "The fog issue should be corrected in our scene configurations - we need not build exceptions ..." (2026-12-29); the picture itself is **not judged** (EnB-Next A5). Shifts: "Yes to all six small differences" (2026-12-30). **EnB-Next's row B4 told the owner "0.00 to 0.03 %" for stations; here it is up to 0.37 %, and 1.16 % in `aim_analyze`** |
| 15 | The shortcut bar stays filled | 20 pictures of `default` | 4 more 2D draws; in ten pictures also 1 to 14 draws in another order, and in two a left-over setting of an unused texture stage (14 draws) | Bar: EnB-Next #435. Order and setting: **unknown** | Closing answer. Order: "any order is fine."* (2026-12-24) |
| 16 | A distant crystal and a seam in the faction list | `w_faction` | 83 pixels; 557 pixels, at most 7 steps | Crystal: the triangle limit, proven. Seam: **unknown** | "Yes to all six small differences" (2026-12-30) |
| 17 | Sign-in and account pages | 69 pairs | whole pages | Redesign, EnB-Next A2 and A3 | Decided earlier; the words are in EnB-Next's papers |
| 18 | Option pages | 4 | whole pages | #159, #195, #239 | "a known accepted change" (graphics page, 2026-12-30); the others earlier |
| 19 | Mouse cursor over web panels | 7 | 2 to 5 more 2D draws | #159 | Closing answer |
| 20 | Scanner's text on a smaller texture | 9 | 64x64 instead of 128x128 | Repair of a wrong read | Closing answer |
| 21 | One skin part drawn at another place in the order | 11 | no draw more or less | Rule #37. The log has no mark for it, so the tool reports DIFF | Closing answer; "any order is fine."* |
| 22 | Recoloured textures without compression | 4 here, 2,086 draws in all | form only | EnB-Next D3 | Owner's decision, 2026-12-18 |
| 23 | Small textures the client draws or writes itself, on 64 bits only; the 32-bit client's equal the original's here | own ship's picture: `default` `starmap_open`; a hidden digit of the speed number: `sp_gate` two; the ship's shadow: `sp_land` two, `sp_land_pld_all` `surface_2290` and `surface_4195` | ship: 11 of 16,384 texels, at most 2 steps; shadow: 1 to 5 of 4,096 texels, in 4195 one or two of them by up to 17 of 63. Digit: no size stored | Last digits, by size; not traced | "Yes to all, start the recording tonight"* (star map) and the other textures on 2026-12-30, both asked for 64 against 32 bits |

The job board (`jobs_accepted`, two pairs) is not a difference any more: repaired in `76a03f7ad`, and the picture equals the original's in every pixel.

## D. Only text, no answer needed

- The tool cannot say "equal" against the original for a 64-bit log, because ours holds fields the original's does not. The appendix was made with a script that leaves those out; a reviewed option of the tool is due.
- The repaired client: its 32-bit test build ran all 44 scenes, equal but for `jobs_accepted`; all 790 test pictures are equal to the byte.
- The two 32-bit builds share 1,729 object files; 6 are only in the Direct3D 8 one, 20 only in the other. Same object files, not the same machine code everywhere: 133 small functions come from another library's copy, their behaviour not compared.
- `ui_chardecal_secret`: the original crashes there by its own fault, ours refuses on purpose (B-42).
