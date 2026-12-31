# G6: every difference from the original, and everything not compared (draft 7, 2026-12-31; the changes since draft 2 are not reviewed)

**G6 is not met yet.** Being on this list accepts nothing. **Open: the galaxy map (row 2)**, the points under [what neither question named](#e-what-neither-question-named), and the review of the [rule texts](g6-texts.md).

**The two last questions and their answers.** EnB-Next's coordinator asked, the first time with pictures, the owner answered (all 2026-12-31, UTC):

- **20:03, "May these differences stay?" Answer 20:08:** "1. Yes, i am aware of and have approved the first three you listed."* These are the button "Account Management" with the menu behind it (row 24), web panels with no page (row 31) and the landing in sector 2409 (row 5).
- **20:08, the same message:** "2. Approved."* These are the three rule changes: rows 12 and 17, and the closed list for this one client. The wording has its independent review first.
- **20:16, "Does your 'yes' cover all three groups?" Answer 20:18:** "The 10 items you listed may stay too"*. Five "Differences that are hard or impossible to see, most with no proven cause" (rows 3, 4, 6 to 11) and five "Things we couldn't fully compare" (rows 13 to 16, 18 to 20). "The galaxy map stays separate."

**How it was made.** The stored pictures and draw recordings of the frozen 64-bit client were compared with those of the original game. A draw recording lists everything the client asks the graphics card to draw in one picture. Nothing was run again on the original.

- 434 pairs. In 285 the compared draw fields agree (227 taken at the same frame, 58 at another), in 149 they do not. In 13 of the 285 a texture could not be compared from the stored files (rows 2, 9, 11, 15).
- The [appendix](g6-appendix.md) gives the rows of each pair. Numbers are kept when a row moves.
- **Pixels:** "off" means by more than 8 of 255 steps, in one of three colours. A picture has 1,310,720 pixels.
- **Which client a size is for:** the frozen 64-bit client, unless the row says 32-bit. Rows 8 to 11 give the texture points for both clients.
- **Cause:** "unknown (probable: ...)" means that it fits and was not proven.
- **The owner's words:** those marked * were read in the owner's own message; the others were passed on by EnB-Next's coordinator. **"Closing answer"** is "Yes, Phases 6 and 7 may be closed, with these differences"* (2026-12-31 08:44 UTC). It was given for nine named rows and for the phases.

## A. Not covered by a yes

| # | What | Would a player see it? | Where and how large | Cause | What the owner has said |
|---|---|---|---|---|---|
| 2 | **The galaxy map** | Not known | One picture. 64-bit: 16,480 pixels differ, 170 off; 32-bit: 11,443 and 77. The draws agree. The map's texture differs from the original's; how much is **not measured** | **Unknown** | **Never asked; the difference from the original was not named to the owner and is not accepted.** (The yes to "0.017 %" was for the ship's picture in the star map, row 30) |

**Approved in substance, text in review:** row 12 here, row 17 in part B.

| # | What | Would a player see it? | Where and how large | Cause | What the owner has said |
|---|---|---|---|---|---|
| 12 | **A rule of the contract:** a picture with a texture the client draws itself cannot count for condition (4) | No difference by itself | The ship's shadow, 14 landing pictures. Equal between the two renderers in all 14 | The rule, contract 13.3 | "2. Approved."* (2026-12-31 20:08 UTC). Counts once the [new text](g6-texts.md) is reviewed and merged |

## B. Not compared

| # | What | What is known |
|---|---|---|
| 13 | **Six pictures at another frame, with other draws** | The table below. **Accepted:** "The 10 items you listed may stay too"* (2026-12-31 20:18 UTC), asked as "92 pictures taken at a different moment" |
| 14 | 86 pictures at another frame | 58 of them have no draw difference. They still show another moment: 25 have more than a tenth of the picture off, at most 1,142,925 pixels (`ts_account` `back_avatar_to_class`). Of the 58, at least 33 have something standing elsewhere by more than 0.01 units, at most 31. The frames differ because the harness also counts the original's file openings while it waits. The other 28 are in rows 24, 26 and 28. **Accepted** with row 13: 6 and 86 make the 92 |
| 15 | A small texture with text in nine pictures of `sp_warp` (`nav_target`, `warping_3s`, `warping_8s`, `warped`) and `sp_flight` (the same but `nav_next1` too) | It differs; probably the scanner's text. Whether the text is the same was not checked. **Accepted:** "The 10 items you listed may stay too"* (2026-12-31 20:18 UTC), asked as "the scanner's text in nine pictures" |
| 16 | Test cells `cube_map`, `light_spot`, `fog_step` | Skipped by the owner on 2026-12-29: not passed, and that stays so. **The paper behind the skip of `fog_step` was wrong:** it says that only sector 2409 still has equal fog distances. 139 draws in 8 landing pictures have them, 19 of them in the seven others. The owner was told so ("eight landing pictures have those wrong fog values, not one") and let the skips stay: "The 10 items you listed may stay too"* (2026-12-31 20:18 UTC), asked as "the three skipped graphics tests" |
| 17 | Three planted faults in the settings of a spot light | None was planted. The game uses no spot light: none in 2,654 recordings. Leaving them out: "2. Approved."* (2026-12-31 20:08 UTC), once the text is reviewed and merged |
| 18 | What the original's recordings do not hold | Model names and checksums, where a texture came from, the corners of a draw, lights, material, viewport, render target, the program used, clears, the game's state. **Accepted:** "The 10 items you listed may stay too"* (2026-12-31 20:18 UTC), asked as "details that the original's recordings don't contain, or that our tool doesn't judge" |
| 19 | What both hold but the tool does not judge | Positions, texture positions and fog distances. Measured apart for the 285 pairs without a draw difference: fog distances never differ. At the same frame positions agree to 0.5 units, in a world of some 100,000, and texture positions to 0.00015. **Accepted:** the same item as row 18 |
| 20 | Pictures without a partner | One of the original's, `ui_chardecal_secret` (it crashes there by its own fault; ours refuses on purpose), and three of ours, `ui_chardecal_refused`. **Accepted:** "The 10 items you listed may stay too"* (2026-12-31 20:18 UTC), asked as "four pictures with no matching partner" |

### Row 13: what is known without a new run

Our two clients took each picture at the same frame. Both runs of the original give the same picture to the byte. "Other pictures" are those of the same scene.

| Picture | Frame ours / original | Draws ours / original | Pixels off, 64-bit | 32-bit | Other pictures | Cause |
|---|---|---|---|---|---|---|
| `_sb_manufacture_exit` `manu_closed` | 6489 / 6608 | 107 / 99 | 50,424 | 50,270 | three, no draw difference | Unknown (probable: another moment) |
| `sb_manufacture` `manu_item` | 5906 / 5966 | 219 / 218 | 376 | 376 | three, no draw difference | The wait cursor is still shown in ours |
| `sb_rooms` `aim_manufacture` | 9938 / 9998 | 103 / 93 | 13,966 | 10,441 | no draw difference but for rows 26 and 28 | Unknown (probable: another moment) |
| `sb_rooms` `docked` | 31870 / 32200 | 101 / 105 | 853,739 | 853,738 | the same | Unknown (probable: another arrival place). The whole view is another one |
| `sb_talk` `talk_first` | 5048 / 5198 | one draw, 6 / 8 triangles (a line of text) | 88,975 | 88,786 | one, no draw difference | Another moment: ours 1.0 s after the message, the original 3.6 s. The game lets a line of talk run in from the left (`FA_WIPE_ON_RIGHT_FAST`), so ours still lacks the last words. An older build of ours, taken as late as the original, shows them all |
| `ui_account` `quit_menu_docked` | 13644 / 13743 | 110 / 103 | 631,037 | 631,037 | sign-in pages, row 24 | The arrival place is drawn by lot |

A seventh, `sp_flight` `steered`, is closed: a kept 64-bit run with the original's input times took it at the original's frame, 9792, without a draw difference. That run also shows none in `nav_nearest`, `nav_next1`, `nav_target` and `warping_3s`, where the stored 64-bit recording had steered a little differently; the text texture of the last three stays in row 15.

## C. The owner has said yes

| # | What | Would a player see it? | Where and how large | Cause | What the owner has said |
|---|---|---|---|---|---|
| 1 | The line "EA GAMES™ is an Electronic Arts™ brand." under the opening movie is missing | Yes, in the first seconds | `_det_idle`, frames 30, 60, 100, 200: 4 draws, 1,925 pixels off | The subtitles were removed in EnB-Next `48a591ee6` (2026-12-21) | "I see your question about a missing trademark notice in the opening movie - that's OK."* (2026-12-31 16:05 UTC). For this line only |
| 3 | A gas cloud in combat looks a little different: tiny yellowish points float at other places | Hardly; faint side by side | Nine pictures of `sp_combat` and `sp_nexttarget`, from `fighting` on. 64-bit up to 11,482 pixels off, 32-bit up to 11,304. Our two clients are close to each other | **Unknown** (probable: other chance numbers for the particles; an effect's delay was repaired in this scene before, EnB-Next #444). Draws, textures and positions agree | "The 10 items you listed may stay too"* (2026-12-31 20:18 UTC), asked as "specks in the combat gas cloud" |
| 4 | Order and number of flat and world draws in the default set | Not known. What is seen in these pictures is in rows 7, 21 and 23 | Eleven pictures. In nine, 1 to 14 draws stand in another order (without `w_faction`, row 22). In `play6_home` and `quit_menu` the original has 6 draws ours lacks, and ours 4 it lacks; `play6_s1_p35` 4 and 4, `play6_s2_p27` 3 and 4 | **Unknown.** The filled shortcut bar (row 21) explains draws that are added, not those that are missing | "any order is fine"* (2026-12-24) answered a question about the parts of characters in stations only. "The 10 items you listed may stay too"* (2026-12-31 20:18 UTC), asked as "drawing order, including a few small pieces missing from ours in **four** pictures" |
| 5 | The whole ground and the own ship in one flat colour in the original, not in ours | Yes, side by side | `surface_2409`, 64-bit: 489,428 pixels off; 32-bit: none | Proven by EnB-Next: this recording sends the same start and end distance for the fog. Real servers send others | "Yes, i am aware of and have approved the first three you listed."* (2026-12-31 20:08 UTC). Asked as "the test recording contains wrong fog values. The original turns the ground and ship flat brown, while ours still shows them", with the picture |
| 6 | Pixels differ although the draws agree, same frame | No, by eye in the two station pictures looked at | 202 pictures, 64-bit. Most in stations: 18 pictures with 4,044 to 4,892 pixels off (0.31 to 0.37 %) and `aim_analyze` with 15,172 (1.16 %); 32-bit at most 16. In space at most 2,335 where no other row holds (`sp_warp`; 32-bit at most 659) | Unknown (probable: shifts of less than a pixel from last digits) | Shifts up to one pixel were accepted **between our two clients** ("Yes to all six small differences", 2026-12-30). EnB-Next's row B4 told the owner "0.00 to 0.03 %" for a station; **that is too low for these pictures**. Then "The 10 items you listed may stay too"* (2026-12-31 20:18 UTC), asked as "tiny differences in station pictures, and in some space pictures too" |
| 7 | The faint cloud background of space and a few single points | Hardly; not by eye in the three pictures looked at | 15 pictures of the default set, outside the shortcut bar: `w_skill_info` 16,158 pixels off, `w_cargo_details` 13,658, `play1_p52` 8,492, `w_faction` 5,502, `w_closed` 3,654, `w_entered` 3,424, the others 233 to 1,967. Nearly the same on 32 bits, and in our client of 24 December | **Unknown** (probable: small shifts from last digits). Older than the freeze | "The 10 items you listed may stay too"* (2026-12-31 20:18 UTC), asked as "the faint space background" |
| 8 | Ground texture of sector 3679 | No, by its size | 137 of 65,536 points of the texture, at most 2 of 255 steps. Both clients (the same texture) | Unknown (probable: ties, as in row 9) | "The 10 items you listed may stay too"* (2026-12-31 20:18 UTC), asked as "four ground textures and five ship shadows" |
| 9 | Ground texture of sector 2409 | No: 8 pixels by one step on 32 bits. On 64 bits row 5 hides it | 32-bit client: 5,353 of 262,144 points, at most 20 steps. The 64-bit client's texture differs from that one in 1 point by one step, so it is 5,352 to 5,354 points and at most 21 steps; not measured directly | For 5,351 points two light directions are exactly equally near, and rounding decides. 66 edge points were not calculated | Accepted between our two clients only (2026-12-30). "The 10 items you listed may stay too"* (2026-12-31 20:18 UTC), asked as "four ground textures and five ship shadows" |
| 10 | Ground of sector 2295 and at `launchpad_target` | No | `launchpad_target`, both clients: 20 points, one step. Sector 2295: 1 point, one step, **32-bit only; the 64-bit client's texture equals the original's** | Unknown (probable: rounding) | "The 10 items you listed may stay too"* (2026-12-31 20:18 UTC), asked as "four ground textures and five ship shadows" |
| 11 | The ship's shadow on the ground, five pictures | No | 64-bit: **three pictures.** `sp_land_cam7` `surface` 2 of 4,096 points, one step; `sp_land_pld` `surface` 4, one step; `sp_land_pld_all` `surface_1493` 4, of which two by one step and **two by up to 17 of 63**. `sp_land_cam7` `pland_2s5` and `surface_3595` equal the original's. 32-bit: all five, 1 to 3 points, one step, once 2 of 63 | Unknown (probable: rounding) | Accepted between our two clients only (2026-12-30). "The 10 items you listed may stay too"* (2026-12-31 20:18 UTC), asked as "four ground textures and five ship shadows" |
| 21 | The shortcut bar stays filled where the original's is empty | Yes | 20 pictures of the default set, 4 more draws where only this differs; about 10,000 to 20,000 pixels off inside the bar. The rest of these pictures is rows 4, 7, 22 and 23. In two also a left-over setting of an unused texture stage, 14 draws | Bar: EnB-Next #435. Setting: **unknown** | Closing answer (both named) |
| 22 | A distant crystal is missing, and a faint seam | Barely | `w_faction`: 83 pixels; 557 pixels, at most 7 steps | Crystal: the limit of triangles, proven. Seam: **unknown** | "Yes to all six small differences" (2026-12-30) |
| 23 | Sparks of a wormhole at other places | Yes, side by side | `play6_s2_p27`: 524,644 pixels off, 32-bit 985,576 | Not traced | "Yes, the wormhole sparks may stay" (2026-12-29); they saw this moment in the original and both clients |
| 24 | Sign-in and account pages | Yes. In the three looked at (`login_typed`, `acct_menu`, `code_page`): the sign-in page looks the same but for one thing: **the button "Account Management" is missing.** Its menu (edit account, register account, add game time code) and the pages behind it are not there; ours stays on the sign-in page | 70 pictures, up to 1,202,929 pixels off | Changed on purpose, by EnB-Next's papers; not checked here | "Yes, i am aware of and have approved the first three you listed."* (2026-12-31 20:08 UTC). Asked as the button removed "along with the menu behind it", with the picture of the sign-in page. Other changes of these pages were not named: the menu's own pages count as "behind it", anything else does not |
| 25 | Option pages | Yes | 4 pictures, up to 65,488 off | Our own settings | `options_graphics`: "a known accepted change" (2026-12-30). `options_interface`: "Yes, save that reference picture for the interface options." (2026-12-24 06:09 UTC), asked as "the new Interface Options page, with its added Start-up button"; `combo_interface` is that page with a list open and differs by the same 6,456 pixels. `options_sound`: the owner's own design, "Consolidate all of this on to the single original retail page, replacing the retail options." (2026-12-24 06:44 UTC). Of the option pages, after seeing them: "The options look good." (2026-12-24 18:34 UTC) |
| 26 | The game's mouse cursor over web panels | Yes | 7 pictures, 2 to 5 more draws. The panel's look is row 31 | Repair, #159 | Closing answer |
| 27 | The scanner's text on a smaller texture | No | 9 pictures, 64x64 for 128x128; up to 225 off | Repair of a wrong read | Closing answer |
| 28 | One part of a character drawn at another place in the order | No | 11 pictures. Nine stand at another frame (row 14), up to 453,084 off; the two others at most 133 | The original varies too. Our log lacks the mark, so the tool reports DIFF | "any order is fine"* (2026-12-24); closing answer |
| 29 | Recoloured textures are not compressed | No, by the owner's decision | 4 pictures here, 2,086 draws in all | EnB-Next's decision D3 | "Tend towards preserving the artist's intentions. Would we be better off converting the artwork to a different format that is safer?" (2026-12-17). The choice itself (2026-12-18) stands only in EnB-Next's papers; the exact words were not found |
| 30 | Small textures that differ on 64 bits only | No, by size | Ship's picture in the star map: 11 of 16,384 points, 2 steps. Shadow in four pictures: 1 to 5 of 4,096 points, in sector 4195 by up to 17 of 63 steps. A hidden digit of the speed number, two pictures | Unknown (probable: last digits) | Star map: yes on 2026-12-29 (PT). The others 2026-12-30. Asked for 64 against 32 bits; the 32-bit client's equal the original's here |
| 31 | The look of the web panels | Yes | The six web panels of the default set and `term_web`: 571,828 to 887,038 pixels off | In the two looked at (`browser_manual`, `term_web`) the original shows an empty white page, ours a dark one with "This page is not available on this server." The others: unknown (probable: the same) | "Yes, i am aware of and have approved the first three you listed."* (2026-12-31 20:08 UTC). Asked as "the original shows plain white; ours says the page isn't available", with the picture. It covers that, not another look |

Rows 8 to 11 were measured with our reconstruction of the original. Its texture has the same checksum as the original's in each. The 64-bit points of rows 10 and 11 come from textures with the checksum of the stored 64-bit recording (2026-12-31). The appendix names rows 10 and 11 also for the three pictures where only the 32-bit client differs.

The job board is no difference any more: repaired in `76a03f7ad`, and `jobs_accepted` equals the original's in every pixel.

## D. Only our papers, no answer needed

- `docs/test-status.md` says that nine of the ten pictures of row 4 have no differing pixel outside the shortcut bar. That does not hold against the original (row 7); to be corrected.
- **Not written down yet for G6:** that the pictures were taken without HDR and before the brightness setting. To be shown from the harness before the verdict.
- The tool cannot say "equal" for a 64-bit recording against the original, because ours holds more fields (row 18). This list used a script that leaves them out; a reviewed option of the tool is due.
- The repaired client: its 32-bit test build ran all 44 scenes, the same but for `jobs_accepted`; all 790 test pictures are the same to the byte.
- The two 32-bit builds share 1,729 object files; 6 are only in the Direct3D 8 one, 20 only in the other. 133 small functions come from another library's copy; their behaviour was not compared.

## E. What neither question named

Stated here instead of being counted as covered.

- **Row 25, one point:** no question named `combo_interface` by itself; it is counted with its page, `options_interface`.
- **Row 31, five of the seven web panels** were not looked at: `browser_credits`, `browser_petition_billing`, `browser_petition_bug`, `browser_petition_faq`, `browser_selfhelp`. They have nearly the same size as `browser_manual` (571,771 to 572,189 pixels), so probably the same two pages.
- **Row 24:** 3 of the 70 pictures were looked at. For the others, that they show the button or the menu behind it follows from their names and sizes. The sign-in pages at another frame count under row 14.
- **Row 29:** the exact words of the owner's choice were not found.
- **Row 11, size:** the question said "five ship shadows", hard or impossible to see. That two points of `surface_1493` differ by up to 17 of 63 steps was not said there; the same size between our two clients was accepted on 2026-12-30.
- **Causes.** The second question said "most with no proven cause" for rows 3, 4 and 6 to 11. For rows 13, 22 (the seam), 30 and the five panels of row 31, no question that I know of said that the cause is not proven.
