# The original against the frozen client: every difference, and everything not compared

**In force with contract 1.14.** Every row has the owner's yes. The last ones came on 2026-12-31 at 21:44 UTC: the galaxy map (row 2), five pictures of `sp_flight` steered a little differently (row 32),
the [points that the first two answers did not name](#d-what-the-first-two-answers-did-not-name), and that an acceptance may stand in place of a proven cause. Whether gate G6 is met stands in [test-status.md](test-status.md), not here.

The table is closed with the gate's verdict in [test-status.md](test-status.md); after that nothing changes. Until then a row is added, or its pictures, size, cause or acceptance
changed, only by a PR with an independent review and the owner's words for it.

**Which client.** EnB-Next's 64-bit client frozen at `d14eaa86d`; for the job board scenes (`sb_jobs_accept`, `sb_jobs_fixed`) the same client with one repair, `76a03f7ad`.
No other client and no later build may use this table. The rules are in the [contract](client-contract.md), O-DRW-5, and the [test plan](test-plan.md), section 9, G6.

**Which recordings.** The store `baselines-det` at commit `abd7b6b5026fd9dc9613815dcfb52cf74364f593`. The commit fixes the content of every file, so it stands for the files' checksums.

| | Folder under `runs/` | Job board scenes |
|---|---|---|
| The original | `retail-249f8524` | the same |
| 64-bit client; the table is about this one | `next-transitional-x64-b052ad3d` | `next-transitional-x64-13991573` |
| 32-bit client, for information | `next-transitional-910d9713` | `next-transitional-be06b189` |

**What is accepted.** A row holds for its pictures, up to its size. A cause "unknown" or "probable" is not an attribution. The rows under "not compared" are here because the owner's
second answer named them; they say what nobody has checked, not that it is equal. Row 16 is no comparison with the original: it rests on the owner's own words about the test cells, not on the rule change.

**The three last questions and their answers.** EnB-Next's coordinator asked, the first and the last time with pictures, the owner answered (all 2026-12-31, UTC):

- **20:03, "May these differences stay?" Answer 20:08:** "1. Yes, i am aware of and have approved the first three you listed."* These are the button "Account Management" with the menu behind it (row 24), web panels with no page (row 31) and the landing in sector 2409 (row 5).
- **20:08, the same message:** "2. Approved."* These are the three rule changes: rows 12 and 17, and the closed list for this one client.
- **20:16, "Does your 'yes' cover all three groups?" Answer 20:18:** "The 10 items you listed may stay too"*. Five "Differences that are hard or impossible to see, most with no proven cause" (rows 3, 4, 6 to 11) and five "Things we couldn't fully compare" (rows 13 to 16, 18 to 20). "The galaxy map stays separate."
- **21:42, three questions. Answer 21:44:** "yes to all three"*. The questions:
  1. "May your acceptance count where the cause isn't proven?", with this sentence of the contract: "For those rows of the table, for gate G6 only, the owner's acceptance stands in its place, if the owner was told that the cause isn't proven."
  2. "May these stay too?" Row 32 and the points of part D.
  3. "May the galaxy map stay as it is?" Row 2.

**How it was made.** The stored pictures and draw recordings of the frozen 64-bit client were compared with those of the original game. A draw recording lists everything the client asks the graphics card to draw in one picture. Nothing was run again on the original.

- 434 pairs. In 287 the compared draw fields agree (228 taken at the same frame, 59 at another), in 147 they do not. (Before the repair of the job board 285 and 149.) In 13 of the 287 a texture could not be compared from the stored files (rows 2, 9, 11, 15).
- The [appendix](#appendix-all-434-pairs-of-draw-recordings) gives the rows of each pair. Numbers are kept when a row moves.
- **Pixels:** "off" means by more than 8 of 255 steps, in one of three colours. A picture has 1,310,720 pixels.
- **Which client a size is for:** the frozen 64-bit client, unless the row says 32-bit. Rows 8 to 11 give the texture points for both clients.
- **Cause:** "unknown (probable: ...)" means that it fits and was not proven.
- **The owner's words:** those marked * were read in the owner's own message; the others were passed on by EnB-Next's coordinator. **"Closing answer"** is "Yes, Phases 6 and 7 may be closed, with these differences"* (2026-12-31 08:44 UTC). It was given for nine named rows and for the phases.

## A. Accepted last, and a rule

| # | What | Would a player see it? | Where and how large | Cause | What the owner has said |
|---|---|---|---|---|---|
| 2 | **The galaxy map** | Not known | One picture. 64-bit: 16,480 pixels differ, 170 off; 32-bit: 11,443 and 77. The draws agree. The map's texture differs from the original's; how much is **not measured** | **Unknown** | **Accepted:** "yes to all three"* (2026-12-31 21:44 UTC), asked with the picture: "May the galaxy map stay as it is?" "About 16,500 pixels differ, but only 170 by more than 8 of 255 steps. I can't see a difference by eye. One texture in it also differs; we haven't measured by how much, and the cause is unknown." (The yes to "0.017 %" was for the ship's picture in the star map, row 30) |
| 32 | `sp_flight`: the ship was steered a little differently, so what it sees stands a little elsewhere | Yes, side by side | Five pictures, 64-bit recording. `steered` (frame 9790, the original 9792): 30,566 pixels off; `nav_nearest` 8,975, `nav_next1` 8,913, `nav_target` 7,488, `warping_3s` 409,962. The numbers of triangles and corners differ. In `nav_nearest` and `nav_target` a texture differs too: in `nav_target` the text of row 15; in `nav_nearest` it was not identified. 32-bit: 1,684, 1,644, 1,764, 1,850 and 5 | The input fell on other frames. Shown by a kept run of the same 64-bit client with the 32-bit recording's input: `steered` at the original's frame 9792, no draw difference in the five pictures but for the text of row 15 (so the texture of `nav_nearest` agrees there; why it differs in the stored recording: **unknown**, probable: the same steering), and 178 pixels off in `steered` | **Accepted:** "yes to all three"* (2026-12-31 21:44 UTC), asked with pictures: "The ship is steered slightly differently because the key presses landed on different frames. The largest difference is during warp, where about 410,000 of 1.3 million pixels are clearly off because the planet sits a little differently. The other four have about 7,500 to 30,600 pixels off. In one of those, a texture also differs, and we don't know why." The stored recording counts, not the kept run (next lines) |

**Row 32, why the stored recording counts.** The kept run is not in the store, was made to find the cause, and had its input handed to it. Choosing it instead would be choosing the
better of two recordings. It lies on the test PC (`sem2/x64fed`), SHA-256 of its logs: `steered` `7200662248423b8f4eb21a4c362fd756b8ed95264ec58d1754eea7e972bbb644`,
`nav_nearest` `8e329fca0d96b60bdc48e3dee5bf27c48478040c3ba7745cd5612b8addd3bf4b`, `nav_next1` `233c8a1c8000fd8d57ab9acac87e38e759fa9f6dd8c52417201c3117c345b01c`,
`nav_target` `574eb24915862be3892b90a359fce268b92b1c68d0d9432cfa1675f80ec3cd22`, `warping_3s` `0db173d757acd4b220097f64aa30eef96ebb993f7fe84d9b1dbd416efe442f93`.

**Two rule changes of contract 1.14:** row 12 here, row 17 in part B.

| # | What | Would a player see it? | Where and how large | Cause | What the owner has said |
|---|---|---|---|---|---|
| 12 | **A rule of the contract:** a picture with a texture the client draws itself cannot count for condition (4) | No difference by itself | The ship's shadow, 14 landing pictures. Equal between the two renderers in all 14 | The rule, contract 13.3 | "2. Approved."* (2026-12-31 20:08 UTC). In force with contract 1.14 |

## B. Not compared

| # | What | What is known |
|---|---|---|
| 13 | **Six pictures at another frame, with other draws** | The table below. **Accepted:** "The 10 items you listed may stay too"* (2026-12-31 20:18 UTC), asked as "92 pictures taken at a different moment". That the cause isn't proven: "yes to all three"* (2026-12-31 21:44 UTC), asked as "six of the pictures taken at a different moment" |
| 14 | 87 pictures at another frame | 59 of them have no draw difference; one, `sb_jobs_accept` `jobs_accepted`, joined them with the repair and equals the original in every pixel. Of the 58 others 16 equal the original in every pixel; the rest show another moment. 25 of the 58 have more than a tenth of the picture off, at most 1,142,925 pixels (`ts_account` `back_avatar_to_class`). Of the 58, at least 33 have something standing elsewhere by more than 0.01 units, at most 31. The frames differ because the harness also counts the original's file openings while it waits. The other 28 are in rows 24, 26 and 28. **Accepted** with row 13: 6 and 86 made the 92; the 87th is the repaired one, equal in every pixel |
| 15 | A small texture with text in nine pictures of `sp_warp` (`nav_target`, `warping_3s`, `warping_8s`, `warped`) and `sp_flight` (the same but `nav_next1` too) | It differs; probably the scanner's text. Whether the text is the same was not checked. **Accepted:** "The 10 items you listed may stay too"* (2026-12-31 20:18 UTC), asked as "the scanner's text in nine pictures". That the cause isn't proven: "yes to all three"* (2026-12-31 21:44 UTC), asked in the same words |
| 16 | Test cells `cube_map`, `light_spot`, `fog_step` | No comparison with the original. Skipped by the owner on 2026-12-29 ("The other types that are never used in the current client or art can be skipped"; for `fog_step` "The fog issue should be corrected in our scene configurations"): not passed, and that stays so. **The paper behind the skip of `fog_step` was wrong:** it says that only sector 2409 still has equal fog distances. 139 draws in 8 landing pictures have them, 19 of them in the seven others. The owner was told so ("eight landing pictures have those wrong fog values, not one") and let the skips stay: "The 10 items you listed may stay too"* (2026-12-31 20:18 UTC), asked as "the three skipped graphics tests" |
| 17 | Three planted faults in the settings of a spot light | None was planted. The game uses no spot light: none in 2,654 recordings. Leaving them out: "2. Approved."* (2026-12-31 20:08 UTC), in force with contract 1.14 |
| 18 | What the original's recordings do not hold | Model names and checksums, where a texture came from, the corners of a draw, lights, material, viewport, render target, the program used, clears, the game's state. Holds for all 434 pairs, also those marked "none". Because of it the store's tool reports INCOMPLETE where it finds no difference (235 pairs), never SAME. It reports DIFF for 199, in 59 of them only because the frame number differs. The 235 are the 228 pairs at the same frame with no difference and 7 where only a texture's content differs: the original's recordings hold only a checksum of the raw texture, which that tool can't compare with ours. A script outside the store's tools did (`.work/d6/tc.py` on the test PC, SHA-256 `e2a84fdfa83b48738ea574ec5d0fa5f4daf6f5246d74483c68a5789ca5133f53`): it took the raw textures with the same checksum from other recordings, converted them, and compared the checksums of the result. **Accepted:** "The 10 items you listed may stay too"* (2026-12-31 20:18 UTC), asked as "details that the original's recordings don't contain, or that our tool doesn't judge" |
| 19 | What both hold but the tool does not judge | Positions, texture positions and fog distances. Measured apart for the 285 pairs without a draw difference (without the two repaired ones): fog distances never differ. At the same frame positions agree to 0.5 units, in a world of some 100,000, and texture positions to 0.00015. **Accepted:** the same item as row 18 |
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

A seventh, `sp_flight` `steered`, has its own row, 32.

## C. The owner has said yes

| # | What | Would a player see it? | Where and how large | Cause | What the owner has said |
|---|---|---|---|---|---|
| 1 | The line "EA GAMES™ is an Electronic Arts™ brand." under the opening movie is missing | Yes, in the first seconds | `_det_idle`, frames 30, 60, 100, 200: 4 draws, 1,925 pixels off | The subtitles were removed in EnB-Next `48a591ee6` (2026-12-21) | "I see your question about a missing trademark notice in the opening movie - that's OK."* (2026-12-31 16:05 UTC). For this line only |
| 3 | A gas cloud in combat looks a little different: tiny yellowish points float at other places | Hardly; faint side by side | Nine pictures of `sp_combat` and `sp_nexttarget`, from `fighting` on. 64-bit up to 11,482 pixels off, 32-bit up to 11,304. Our two clients are close to each other | **Unknown** (probable: other chance numbers for the particles; an effect's delay was repaired in this scene before, EnB-Next #444). Draws, textures and positions agree | "The 10 items you listed may stay too"* (2026-12-31 20:18 UTC), asked as "specks in the combat gas cloud" |
| 4 | Order and number of flat and world draws in the default set | Not known. What is seen in these pictures is in rows 7, 21 and 23 | Eleven pictures. In nine, 1 to 14 draws stand in another order (without `w_faction`, row 22). The number of world draws is the same in all eleven. Flat draws in the other pictures: ours has the 4 of row 21 more. In four pictures flat draws have no equal in the other client: `play6_home` and `quit_menu` 6 of the original's and 4 of ours, `play6_s1_p35` 4 and 4, `play6_s2_p27` 3 and 4. Ours' 4 are the four of row 21. In each, three of them are the same kind of draw with another texture (icons); the rest are 3 against 1, 1 against 1 and 0 against 1. So the totals are 115 against the original's 117, 127 against 129, 147 against 147 and 134 against 133 | **Unknown.** The filled shortcut bar (row 21) explains draws that are added, not those that are missing | "any order is fine"* (2026-12-24) answered a question about the parts of characters in stations only. "The 10 items you listed may stay too"* (2026-12-31 20:18 UTC), asked as "drawing order, including a few small pieces missing from ours in **four** pictures" |
| 5 | The whole ground and the own ship in one flat colour in the original, not in ours | Yes, side by side | `surface_2409`, 64-bit: 489,428 pixels off; 32-bit: none | Proven by EnB-Next: this recording sends the same start and end distance for the fog. Real servers send others | "Yes, i am aware of and have approved the first three you listed."* (2026-12-31 20:08 UTC). Asked as "the test recording contains wrong fog values. The original turns the ground and ship flat brown, while ours still shows them", with the picture |
| 6 | Pixels differ although the draws agree, same frame | No, by eye in the two station pictures looked at | 202 pictures, 64-bit. The largest in stations: 18 pictures with 4,044 to 4,892 pixels off (0.31 to 0.37 %) and `aim_analyze` with 15,172 (1.16 %); 32-bit at most 16. In space at most 1,270 where no other row holds (`sp_dock` `launched`; 32-bit at most 659). 48 pictures are from the six scenes of character selection and creation, at most 230 off | Unknown (probable: shifts of less than a pixel from last digits) | Shifts up to one pixel were accepted **between our two clients** ("Yes to all six small differences", 2026-12-30). EnB-Next's row B4 told the owner "0.00 to 0.03 %" for a station; **that is too low for these pictures**. The owner was then told the right sizes (2026-12-31, UTC). 19:34: "For the 64-bit client, TestBench now finds about 0.37 % clearly off in some station pictures, and 1.16 % in one. They look the same by eye, and the likely cause is a shift of less than a pixel, but that isn't proven." 20:03: "station pictures (the number I corrected earlier)". Then "The 10 items you listed may stay too"* (2026-12-31 20:18 UTC), asked as "tiny differences in station pictures, and in some space pictures too". The character screens: "yes to all three"* (2026-12-31 21:44 UTC), asked as "48 pictures differ, each by at most 230 pixels" |
| 7 | The faint cloud background of space and a few single points | Hardly; not by eye in the three pictures looked at | 15 pictures of the default set, outside the shortcut bar: `w_skill_info` 16,158 pixels off, `w_cargo_details` 13,658, `play1_p52` 8,492, `w_faction` 5,502, `w_closed` 3,654, `w_entered` 3,424, the others 233 to 1,967. Nearly the same on 32 bits, and in our client of 24 December | **Unknown** (probable: small shifts from last digits). Older than the freeze | "The 10 items you listed may stay too"* (2026-12-31 20:18 UTC), asked as "the faint space background" |
| 8 | Ground texture of sector 3679 | No, by its size | 137 of 65,536 points of the texture, at most 2 of 255 steps. Both clients (the same texture) | Unknown (probable: ties, as in row 9) | "The 10 items you listed may stay too"* (2026-12-31 20:18 UTC), asked as "four ground textures and five ship shadows" |
| 9 | Ground texture of sector 2409 | No: 8 pixels by one step on 32 bits. On 64 bits row 5 hides it | 32-bit client: 5,353 of 262,144 points, at most 20 steps. The 64-bit client's texture differs from that one in 1 point by one step, so it is 5,352 to 5,354 points and at most 21 steps; not measured directly | 5,351 of the 5,353 points have another stored light direction; why the other 2 differ is unknown. In the whole table of directions 5,427 of 262,144 points differ between the clients: 5,361 inside, all recalculated: two directions are exactly equally near, and rounding decides; and 66 at the edge, not calculated. So this cause is proven for at least 5,285 of the 5,351 | Accepted between our two clients only (2026-12-30). "The 10 items you listed may stay too"* (2026-12-31 20:18 UTC), asked as "four ground textures and five ship shadows" |
| 10 | Ground of sector 2295 and at `launchpad_target` | No | `launchpad_target`, both clients: 20 points, one step. Sector 2295: 1 point, one step, **32-bit only; the 64-bit client's texture equals the original's** | Unknown (probable: rounding) | "The 10 items you listed may stay too"* (2026-12-31 20:18 UTC), asked as "four ground textures and five ship shadows" |
| 11 | The ship's shadow on the ground, five pictures | No | 64-bit: **three pictures.** `sp_land_cam7` `surface` 2 of 4,096 points, one step; `sp_land_pld` `surface` 4, one step; `sp_land_pld_all` `surface_1493` 4, of which two by one step and **two by up to 17 of 63**. `sp_land_cam7` `pland_2s5` and `surface_3595` equal the original's. 32-bit: all five, 1 to 3 points, one step, once 2 of 63 | Unknown (probable: rounding) | Accepted between our two clients only (2026-12-30). "The 10 items you listed may stay too"* (2026-12-31 20:18 UTC), asked as "four ground textures and five ship shadows". The size: "yes to all three"* (2026-12-31 21:44 UTC), asked as "in two of them, a few points are off by up to 17 of 63 brightness steps" |
| 21 | The shortcut bar stays filled where the original's is empty | Yes | 20 pictures of the default set, 4 more draws where only this differs; about 10,000 to 20,000 pixels off inside the bar. The rest of these pictures is rows 4, 7, 22, 23 and 29. In two also a left-over setting of an unused texture stage, 14 draws | Bar: EnB-Next #435. Setting: **unknown** | Closing answer (both named). That the setting's cause isn't proven: "yes to all three"* (2026-12-31 21:44 UTC), asked as "a leftover texture setting in two pictures with the shortcut bar" |
| 22 | A distant crystal is missing, and a faint seam | Barely | `w_faction`: 83 pixels; 557 pixels, at most 7 steps | Crystal: the limit of triangles, proven. Seam: **unknown** | "Yes to all six small differences" (2026-12-30). That the seam's cause isn't proven: "yes to all three"* (2026-12-31 21:44 UTC), asked as "the faint seam near the distant crystal" |
| 23 | Sparks of a wormhole at other places | Yes, side by side | `play6_s2_p27`: 524,644 pixels off, 32-bit 985,576 | **Unknown** (not traced) | "Yes, the wormhole sparks may stay" (2026-12-29); they saw this moment in the original and both clients. That the cause isn't proven: "yes to all three"* (2026-12-31 21:44 UTC), asked as "the wormhole sparks" |
| 24 | Sign-in and account pages | Yes. In the three looked at (`login_typed`, `acct_menu`, `code_page`): the sign-in page looks the same but for one thing: **the button "Account Management" is missing.** Its menu (edit account, register account, add game time code) and the pages behind it are not there; ours stays on the sign-in page | 70 pictures, up to 1,202,929 pixels off | Changed on purpose, by EnB-Next's papers; not checked here | "Yes, i am aware of and have approved the first three you listed."* (2026-12-31 20:08 UTC). Asked as the button removed "along with the menu behind it", with the picture of the sign-in page. Other changes of these pages were not named: the menu's own pages count as "behind it", anything else does not. How much was looked at: "yes to all three"* (2026-12-31 21:44 UTC), asked as "we looked at only 3 of the 70 pictures by eye" |
| 25 | Option pages | Yes | 4 pictures, up to 65,488 off | Our own settings | `options_graphics`: "a known accepted change" (2026-12-30). `options_interface`: "Yes, save that reference picture for the interface options." (2026-12-24 06:09 UTC), asked as "the new Interface Options page, with its added Start-up button"; `combo_interface` is that page with a list open and differs by the same 6,456 pixels. `options_sound`: the owner's own design, "Consolidate all of this on to the single original retail page, replacing the retail options." (2026-12-24 06:44 UTC). Of the option pages, after seeing them: "The options look good." (2026-12-24 18:34 UTC). `combo_interface` by itself: "yes to all three"* (2026-12-31 21:44 UTC), asked as "one more picture shows that page with a list open" |
| 26 | The game's mouse cursor over web panels | Yes | 7 pictures, 2 to 5 more draws. The panel's look is row 31 | Repair, #159 | Closing answer |
| 27 | The scanner's text on a smaller texture | No | 9 pictures, 64x64 for 128x128; up to 225 off | Repair of a wrong read | Closing answer |
| 28 | One part of a character drawn at another place in the order | No | 11 pictures. Nine stand at another frame (row 14), up to 453,084 off; the two others at most 133 | The original varies too. Our log lacks the mark, so the tool reports DIFF | "any order is fine"* (2026-12-24); closing answer |
| 29 | Recoloured textures are not compressed | No, by the owner's decision | 20 pictures, 2,086 or 2,087 draws in all (it depends on how the draws are paired): 16 of the default set, where rows 4, 7 and 21 to 23 hold too, and `sp_combat` `fighting`, `sp_nexttarget` `fighting`, `sp_land_pld_all` `surface_2295` and `surface_3679` | EnB-Next's decision D3 | "Tend towards preserving the artist's intentions. Would we be better off converting the artwork to a different format that is safer?" (2026-12-17). The choice itself (2026-12-18) stands only in EnB-Next's papers; the exact words were not found. Asked again: "yes to all three"* (2026-12-31 21:44 UTC), asked as "we store them uncompressed to keep the artists' colours, which affects 20 pictures. Our papers say you chose this on 18 December, but we can't find your exact words" |
| 30 | Small textures that differ on 64 bits only | No, by size | Ship's picture in the star map: 11 of 16,384 points, 2 steps. Shadow in four pictures: 1 to 5 of 4,096 points, in sector 4195 by up to 17 of 63 steps. A hidden digit of the speed number, two pictures | Unknown (probable: last digits) | Star map: yes on 2026-12-29 (PT). The others 2026-12-30. Asked for 64 against 32 bits; the 32-bit client's equal the original's here. That the cause isn't proven: "yes to all three"* (2026-12-31 21:44 UTC), asked as "small textures that differ only in the 64-bit client: the ship on the star map, four ship shadows and a hidden digit of the speed number". The size in sector 4195: the same answer, asked as in row 11 |
| 31 | The look of the web panels | Yes | The six web panels of the default set and `term_web`: 571,828 to 887,038 pixels off | In the two looked at (`browser_manual`, `term_web`) the original shows an empty white page, ours a dark one with "This page is not available on this server." The others: unknown (probable: the same) | "Yes, i am aware of and have approved the first three you listed."* (2026-12-31 20:08 UTC). Asked as "the original shows plain white; ours says the page isn't available", with the picture. It covers that, not another look. The five not looked at: "yes to all three"* (2026-12-31 21:44 UTC), asked as "we looked at only 2 of the 7 by eye. The others probably show the same "not available" page" |

Rows 8 to 11 were measured with our reconstruction of the original. Its texture has the same checksum as the original's in each. The 64-bit points of rows 10 and 11 come from textures with the checksum of the stored 64-bit recording (2026-12-31). The appendix names rows 10 and 11 also for the three pictures where only the 32-bit client differs.

The job board is no difference any more: repaired in `76a03f7ad`, and `jobs_accepted` equals the original's in every pixel.

## D. What the first two answers did not name

A record: this was missing after the answers of 20:08 and 20:18. **All of it was asked at 21:42 and answered at 21:44** (2026-12-31, UTC): "yes to all three"*. The rows give the words of the question.

- **Row 32:** neither question named it. It was called closed in the drafts because of the kept run; the stored recording differs all the same.
- **Row 25, one point:** neither question named `combo_interface` by itself; it is counted with its page, `options_interface`.
- **Row 31, five of the seven web panels** were not looked at: `browser_credits`, `browser_petition_billing`, `browser_petition_bug`, `browser_petition_faq`, `browser_selfhelp`. They have nearly the same size as `browser_manual` (571,828 to 572,189 pixels), so probably the same two pages.
- **Row 24:** 3 of the 70 pictures were looked at. For the others, that they show the button or the menu behind it follows from their names and sizes. The sign-in pages at another frame count under row 14.
- **Row 29:** the exact words of the owner's choice were not found.
- **Row 11, size:** the question said "five ship shadows", hard or impossible to see. That two points of `surface_1493` differ by up to 17 of 63 steps was not said there; the same size between our two clients was accepted on 2026-12-30.
- **Row 6, the character screens:** the question named station pictures and some space pictures. It did not name the 48 pictures from the scenes of character selection and creation (`ts_charcreate`, `ts_charselect`, `ui_charcreate`, `ui_charcreator`, `ui_chardecal_swatch`, `ui_charname`), at most 230 pixels off. By their names, four of them already show the world after the character was made.
- **Causes.** The second question said "most with no proven cause" for rows 3, 4 and 6 to 11. For rows 13, 15, 21 (the left-over texture setting), 22 (the seam), 23 (the sparks), 30 and the five panels of row 31, no question before 21:42 that I know of said that the cause is not proven. For the five panels the question then said "probably"; for the other rows it said that the owner had never been told.

## Appendix: all 434 pairs of draw recordings

Made by a script. "Rows" are the rows of the tables above that hold for the picture; "none" means that neither the compared draw fields nor the pixels differ. "Fields that differ" names the draw fields, or gives their number and the [group](#the-groups-of-fields) that names them. Pixels: that differ / largest step of 255 / off by more than 8, original against the stored client. The two lines `jobs_accepted` show the repaired client `76a03f7ad`; before the repair 11 fields differed there, and 19,934 and 17,692 pixels were off.

| Scene | Picture | Frame ours / original | Rows | Fields that differ | Pixels, 64-bit | Pixels, 32-bit |
|---|---|---|---|---|---|---|
| _det_idle | frame | 30 / 30 | 1 | 3d draws | 1925 / 255 / 1925 | 1925 / 255 / 1925 |
| _det_idle | frame | 60 / 60 | 1 | 3d draws | 1925 / 255 / 1925 | 1925 / 255 / 1925 |
| _det_idle | frame | 100 / 100 | 1 | 3d draws | 1925 / 255 / 1925 | 1925 / 255 / 1925 |
| _det_idle | frame | 200 / 200 | 1 | 3d draws | 1925 / 255 / 1925 | 1925 / 255 / 1925 |
| _det_idle | frame | 300 / 300 | none | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| _det_idle | frame | 400 / 400 | none | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| _det_idle | frame | 600 / 600 | none | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| _det_idle | frame | 800 / 800 | none | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| _det_idle | frame | 1000 / 1000 | none | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| _det_idle | frame | 1200 / 1200 | none | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| _det_idle | frame | 1500 / 1500 | none | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| _det_idle | frame | 1800 / 1800 | none | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| _det_idle | frame | 2100 / 2100 | none | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| _det_idle | frame | 2400 / 2400 | none | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| _det_idle | frame | 2600 / 2600 | none | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| _det_idle | frame | 2700 / 2700 | none | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| _det_idle | frame | 2850 / 2850 | none | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| _det_idle | frame | 3000 / 3000 | none | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| _det_input | det_account_menu | 5579 / 5579 | 24 | 20 (F6) | 226989 / 255 / 221598 | 226901 / 255 / 221597 |
| _det_input | det_back | 6491 / 6561 | 14, 24 | 19 (F5) | 1291551 / 255 / 1145970 | 1291551 / 255 / 1145971 |
| _det_input | det_login | 4665 / 4665 | 24 | 19 (F5) | 14147 / 166 / 13405 | 14071 / 166 / 13405 |
| _det_input | det_password | 5177 / 5177 | 24 | 21 (F8) | 14179 / 251 / 13656 | 14069 / 251 / 13656 |
| _det_input | det_register | 5795 / 5979 | 14, 24 | 20 (F6) | 1284284 / 255 / 1037779 | 1284283 / 255 / 1037782 |
| _det_input | det_register_cancel | 6197 / 6410 | 14, 24 | 19 (F5) | 1298920 / 255 / 1159186 | 1298920 / 255 / 1159186 |
| _det_input | det_register_page2 | 6011 / 6224 | 14, 24 | 20 (F6) | 1274733 / 255 / 1060126 | 1274737 / 255 / 1060126 |
| _det_input | det_tabbed | 5273 / 5273 | 24 | 19 (F5) | 14206 / 250 / 13732 | 14062 / 250 / 13732 |
| _det_input | det_user | 4983 / 4983 | 24 | 21 (F8) | 14169 / 252 / 13525 | 14065 / 252 / 13525 |
| _det_login | frame | 3000 / 3000 | none | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| _det_login | frame | 4606 / 4606 | 24 | 17 (F4) | 14210 / 160 / 13363 | 14063 / 160 / 13362 |
| _det_login | frame | 4650 / 4650 | 24 | 19 (F5) | 14151 / 187 / 13396 | 14064 / 187 / 13396 |
| _det_login | frame | 4700 / 4700 | 24 | 19 (F5) | 14271 / 162 / 13427 | 14078 / 162 / 13427 |
| _det_login | frame | 5000 / 5000 | 24 | 21 (F8) | 14221 / 252 / 13531 | 14062 / 252 / 13531 |
| _sb_manufacture_exit | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| _sb_manufacture_exit | manu_closed | 6489 / 6608 | 13 | 37 (F27) | 319508 / 255 / 50424 | 259159 / 255 / 50270 |
| _sb_manufacture_exit | manu_exit_hover | 6229 / 6301 | 14 | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| _sb_manufacture_exit | manu_item_go | 6076 / 6148 | 14 | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| _sb_manufacture_exit | manu_open | 5209 / 5270 | 14 | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| default | browser_credits | 3995 / 3995 | 26, 31 | 2d draws | 584893 / 255 / 572189 | 580158 / 255 / 572132 |
| default | browser_credits_closed | 4181 / 4181 | 6 | 0 | 32098 / 179 / 342 | 14344 / 114 / 83 |
| default | browser_manual | 4615 / 4615 | 26, 31 | 2d draws | 584858 / 245 / 572179 | 580124 / 245 / 572122 |
| default | browser_manual_closed | 4801 / 4801 | 6 | 0 | 32042 / 179 / 342 | 14285 / 114 / 83 |
| default | browser_petition_billing | 5455 / 5455 | 26, 31 | 2d draws | 584403 / 255 / 571828 | 579669 / 255 / 571771 |
| default | browser_petition_billing_closed | 5641 / 5641 | 6 | 0 | 31488 / 179 / 342 | 13356 / 114 / 83 |
| default | browser_petition_bug | 6484 / 6484 | 26, 31 | 2d draws | 584403 / 255 / 571828 | 579669 / 255 / 571771 |
| default | browser_petition_bug_closed | 6670 / 6670 | 6 | 0 | 31440 / 179 / 342 | 13392 / 114 / 83 |
| default | browser_petition_faq | 7510 / 7510 | 26, 31 | 2d draws | 584403 / 255 / 571828 | 579669 / 255 / 571771 |
| default | browser_petition_faq_closed | 7696 / 7696 | 6 | 0 | 31370 / 179 / 342 | 13329 / 114 / 83 |
| default | browser_selfhelp | 8410 / 8410 | 26, 31 | 2d draws | 584808 / 237 / 572142 | 580073 / 237 / 572085 |
| default | browser_selfhelp_closed | 8596 / 8596 | 6 | 0 | 32162 / 179 / 342 | 14370 / 114 / 83 |
| default | cargo_open | 3115 / 3115 | 6 | 0 | 31845 / 179 / 342 | 14026 / 114 / 83 |
| default | chat_channels | 8893 / 8893 | 6 | 0 | 31536 / 179 / 342 | 13522 / 114 / 83 |
| default | chat_typed | 3402 / 3402 | 6 | 0 | 32034 / 179 / 342 | 14333 / 114 / 83 |
| default | combo_interface | 15881 / 15881 | 25 | 17 (F3) | 38134 / 227 / 6456 | 20105 / 227 / 6197 |
| default | group_findleave | 11126 / 11126 | 6 | 0 | 19147 / 179 / 217 | 10795 / 114 / 83 |
| default | group_friends | 11686 / 11686 | 6 | 0 | 27699 / 179 / 263 | 12621 / 114 / 82 |
| default | group_guild | 12094 / 12094 | 6 | 0 | 32126 / 179 / 342 | 14292 / 114 / 83 |
| default | group_looking | 10484 / 10484 | 6 | 0 | 31691 / 179 / 356 | 13720 / 114 / 97 |
| default | handoff_loading | 19421 / 19421 | none | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| default | help_commands | 12532 / 12532 | 6 | 0 | 31776 / 179 / 342 | 13733 / 114 / 83 |
| default | help_gethelp | 12940 / 12940 | 6 | 0 | 31357 / 179 / 342 | 13342 / 114 / 83 |
| default | help_log | 13348 / 13348 | 6 | 0 | 28541 / 179 / 266 | 13099 / 114 / 82 |
| default | hot_keys | 13744 / 13744 | 6 | 0 | 32260 / 179 / 342 | 14366 / 114 / 83 |
| default | option_control | 14027 / 14027 | 6 | 0 | 13132 / 75 / 101 | 8414 / 62 / 43 |
| default | option_control_closed | 14213 / 14213 | 6 | 0 | 32035 / 179 / 342 | 14220 / 114 / 83 |
| default | options_fonts | 15472 / 15472 | 6 | 0 | 31591 / 179 / 342 | 13547 / 114 / 83 |
| default | options_graphics | 14848 / 14848 | 25 | 20 (F7) | 97037 / 255 / 65488 | 78057 / 255 / 64342 |
| default | options_interface | 14536 / 14536 | 25 | 17 (F3) | 38172 / 227 / 6456 | 20131 / 227 / 6197 |
| default | options_open | 2112 / 2112 | 6 | 0 | 31623 / 179 / 342 | 13657 / 114 / 83 |
| default | options_sound | 15160 / 15160 | 25 | 21 (F9) | 60192 / 254 / 28579 | 42202 / 254 / 28320 |
| default | pda_character | 2422 / 2422 | 6 | 0 | 31734 / 179 / 342 | 13797 / 114 / 83 |
| default | pda_equipment | 2884 / 2884 | 6 | 0 | 17029 / 179 / 151 | 9806 / 114 / 66 |
| default | pda_faction | 17425 / 17425 | 6 | 0 | 31922 / 179 / 342 | 13780 / 114 / 83 |
| default | pda_missions | 2653 / 2653 | 6 | 0 | 31694 / 179 / 342 | 13758 / 114 / 83 |
| default | petition_player | 19009 / 19009 | 6 | 0 | 14049 / 179 / 114 | 8728 / 114 / 56 |
| default | petition_stuck | 18046 / 18046 | 6 | 0 | 21457 / 179 / 230 | 10959 / 114 / 74 |
| default | play1_entered | 19947 / 19947 | none | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| default | play1_p52 | 23650 / 23650 | 4, 7, 21, 29 | 24 (F12) | 891087 / 253 / 17788 | 903145 / 253 / 17960 |
| default | play1_stopped | 24611 / 24611 | 21 | 30 (F16) | 14874 / 136 / 10178 | 14711 / 136 / 10179 |
| default | play6_home | 37249 / 37249 | 4, 21 | 30 (F16) | 28070 / 199 / 19365 | 22213 / 199 / 19365 |
| default | play6_s1_p35 | 32959 / 32959 | 4, 7, 21, 29 | 29 (F15) | 111454 / 254 / 13134 | 235880 / 254 / 13069 |
| default | play6_s2_p27 | 36194 / 36194 | 4, 21, 23, 29 | 34 (F21) | 1129030 / 247 / 524644 | 1158876 / 248 / 985576 |
| default | quit_menu | 37432 / 37432 | 4, 21 | 30 (F16) | 26735 / 199 / 19366 | 22117 / 199 / 19366 |
| default | starmap_closed | 1866 / 1866 | 6 | 0 | 32064 / 179 / 342 | 14417 / 114 / 83 |
| default | starmap_open | 1680 / 1680 | 30 | tex0.hash | 21166 / 179 / 155 | 10395 / 114 / 71 |
| default | w_cargo | 28884 / 28884 | 7, 21, 29 | 28 (F14) | 801699 / 253 / 11136 | 814305 / 253 / 11322 |
| default | w_cargo_details | 29052 / 29052 | 7, 21, 29 | 30 (F17) | 781269 / 252 / 22731 | 793773 / 252 / 22881 |
| default | w_closed | 29160 / 29160 | 7, 21, 29 | 22 (F11) | 890960 / 253 / 12910 | 903189 / 253 / 13081 |
| default | w_entered | 26708 / 26708 | 4, 7, 21, 29 | 25 (F13) | 901656 / 255 / 14317 | 887048 / 255 / 14271 |
| default | w_equip_details | 28653 / 28653 | 7, 21, 29 | 31 (F18) | 446359 / 250 / 10023 | 454760 / 250 / 10162 |
| default | w_equipment | 28461 / 28461 | 4, 7, 21, 29 | 34 (F22) | 509301 / 244 / 10150 | 500040 / 244 / 9841 |
| default | w_faction | 27944 / 27944 | 7, 21, 22, 29 | 42 (F28) | 781305 / 244 / 14790 | 789999 / 250 / 14941 |
| default | w_missions | 28230 / 28230 | 4, 7, 21, 29 | 36 (F24) | 746306 / 251 / 10481 | 734123 / 251 / 10114 |
| default | w_skill_info | 27671 / 27671 | 4, 7, 21, 29 | 37 (F26) | 820763 / 248 / 25286 | 825266 / 231 / 25262 |
| default | w_skill_info_closed | 27776 / 27776 | 4, 7, 21, 29 | 37 (F26) | 735329 / 252 / 10972 | 745317 / 252 / 11158 |
| default | w_skills | 27445 / 27445 | 4, 7, 21, 29 | 35 (F23) | 60403 / 105 / 10717 | 59823 / 101 / 10645 |
| default | w_stopped | 30159 / 30159 | 21 | 30 (F16) | 14843 / 136 / 10179 | 14655 / 136 / 10180 |
| default | w_symbolchat | 29328 / 29328 | 7, 21, 29 | 32 (F19) | 895695 / 252 / 11116 | 907905 / 252 / 11088 |
| default | w_symbolchat_closed | 29496 / 29496 | 7, 21, 29 | 32 (F19) | 865103 / 254 / 10713 | 877078 / 254 / 10879 |
| default | world | 1128 / 1128 | 6 | 0 | 32082 / 179 / 342 | 14358 / 114 / 83 |
| sb_buysell | bought | 6812 / 7009 | 14, 28 | 8 (F2) | 334007 / 255 / 204247 | 301041 / 255 / 204117 |
| sb_buysell | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sb_buysell | sold | 7052 / 7257 | 14, 28 | 8 (F2) | 362091 / 253 / 211792 | 322032 / 253 / 211667 |
| sb_dismantle | dismantle_back | 5055 / 5116 | 14 | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| sb_dismantle | dismantle_open | 4689 / 4750 | 14 | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| sb_dismantle | dismantle_placed | 4916 / 4977 | 14 | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| sb_dismantle | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sb_emote | emote_bow | 3824 / 3824 | 6 | 0 | 297019 / 255 / 4797 | 2110 / 232 / 7 |
| sb_emote | emote_list | 3624 / 3624 | 6 | 0 | 266068 / 255 / 4044 | 2030 / 216 / 6 |
| sb_emote | emote_salute | 5011 / 5011 | 6 | 0 | 299493 / 255 / 4688 | 2103 / 214 / 7 |
| sb_emote | emote_wave | 4417 / 4417 | 6 | 0 | 299017 / 255 / 4879 | 2009 / 232 / 7 |
| sb_emote | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sb_emote_dock | dock_emote_bow | 5477 / 5477 | 6 | 0 | 305 / 90 / 1 | 40 / 4 / 0 |
| sb_emote_dock | dock_emote_list | 5271 / 5271 | 6 | 0 | 331 / 8 / 0 | 36 / 4 / 0 |
| sb_emote_dock | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sb_jobs | jobs_closed | 7406 / 7465 | 14, 28 | 8 (F2) | 394627 / 254 / 52539 | 145324 / 254 / 48513 |
| sb_jobs | jobs_combat | 7277 / 7336 | 14 | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| sb_jobs | jobs_explore | 7148 / 7207 | 14 | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| sb_jobs | jobs_open | 6890 / 6949 | 14 | 0 | 5435 / 6 / 0 | 5435 / 6 / 0 |
| sb_jobs | jobs_trade | 7019 / 7078 | 14 | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| sb_jobs | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sb_jobs_accept | forfeit_ask | 8574 / 8634 | 14, 28 | 8 (F2) | 290203 / 254 / 11318 | 66115 / 254 / 7920 |
| sb_jobs_accept | forfeited | 8733 / 8793 | 14, 28 | 8 (F2) | 338295 / 254 / 22585 | 88724 / 254 / 17400 |
| sb_jobs_accept | jobs_accepted | 7952 / 8012 | 14 | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| sb_jobs_accept | jobs_combat | 7178 / 7232 | 14 | 0 | 9369 / 70 / 8007 | 9369 / 70 / 8007 |
| sb_jobs_accept | jobs_explore | 7754 / 7814 | 14 | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| sb_jobs_accept | jobs_trade | 7466 / 7526 | 14 | 0 | 4138 / 82 / 4117 | 4138 / 82 / 4117 |
| sb_jobs_accept | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sb_jobs_accept | mission_selected | 8445 / 8505 | 14, 28 | 8 (F2) | 335204 / 254 / 38531 | 97748 / 254 / 34431 |
| sb_jobs_fixed | forfeit_ask | 8974 / 8974 | 6 | 0 | 108596 / 251 / 415 | 4335 / 106 / 9 |
| sb_jobs_fixed | forfeited | 9133 / 9133 | 6 | 0 | 124860 / 251 / 648 | 5508 / 126 / 13 |
| sb_jobs_fixed | jobs_accepted | 8306 / 8306 | none | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| sb_jobs_fixed | jobs_combat | 7520 / 7520 | none | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| sb_jobs_fixed | jobs_explore | 8102 / 8102 | none | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| sb_jobs_fixed | jobs_trade | 7814 / 7814 | none | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| sb_jobs_fixed | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sb_jobs_fixed | mission_selected | 8845 / 8845 | 6 | 0 | 118013 / 251 / 445 | 5164 / 126 / 12 |
| sb_manufacture | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sb_manufacture | manu_item | 5906 / 5966 | 13 | 7 (F1) | 1159 / 13 / 376 | 1159 / 13 / 376 |
| sb_manufacture | manu_level1 | 5382 / 5443 | 14 | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| sb_manufacture | manu_list | 5765 / 5825 | 14 | 0 | 1232 / 16 / 544 | 1232 / 16 / 544 |
| sb_manufacture | manu_open | 5117 / 5178 | 14 | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| sb_manufacture_make | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sb_manufacture_make | manu_item | 7011 / 7011 | none | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| sb_manufacture_make | manu_level1 | 6442 / 6442 | none | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| sb_manufacture_make | manu_list | 6827 / 6827 | none | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| sb_manufacture_make | manu_made | 7279 / 7279 | none | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| sb_manufacture_make | manu_open | 6134 / 6134 | none | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| sb_manufacture_make | vesta_selected | 11459 / 11459 | 28 | 8 (F2) | 61648 / 235 / 132 | 153742 / 235 / 492 |
| sb_manufacture_make | vesta_sold | 11621 / 11621 | 28 | 8 (F2) | 60363 / 235 / 133 | 154508 / 235 / 486 |
| sb_refinery | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sb_refinery | refinery_closed | 6034 / 6046 | 14 | 0 | 448019 / 255 / 117735 | 255637 / 254 / 116280 |
| sb_refinery | refinery_iron | 5632 / 5642 | 14 | 0 | 518 / 97 / 431 | 518 / 97 / 431 |
| sb_refinery | refinery_open | 5442 / 5503 | 14 | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| sb_refinery | refinery_refined | 5905 / 5917 | 14 | 0 | 440 / 25 / 408 | 440 / 25 / 408 |
| sb_rooms | aim_analyze | 7950 / 7950 | 6 | 0 | 467122 / 254 / 15172 | 8411 / 150 / 16 |
| sb_rooms | aim_jobs | 22328 / 22430 | 14 | 0 | 350703 / 253 / 7288 | 284733 / 253 / 5240 |
| sb_rooms | aim_manufacture | 9938 / 9998 | 13 | 37 (F27) | 317901 / 255 / 13966 | 114536 / 246 / 10441 |
| sb_rooms | aim_refinery | 13216 / 13336 | 14 | 0 | 330090 / 255 / 51935 | 112190 / 215 / 46617 |
| sb_rooms | docked | 31870 / 32200 | 13 | 36 (F25) | 1264989 / 254 / 853739 | 1264988 / 254 / 853738 |
| sb_rooms | launched | 30614 / 30842 | 14 | 0 | 51861 / 254 / 2447 | 53262 / 254 / 3066 |
| sb_rooms | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sb_rooms | room0_door | 28116 / 28344 | 14 | 0 | 670774 / 255 / 273424 | 651956 / 255 / 273265 |
| sb_rooms | room0_ship | 29284 / 29512 | 14 | 0 | 680118 / 255 / 190456 | 687981 / 255 / 189279 |
| sb_rooms | room1_home | 3648 / 3648 | 6 | 0 | 297310 / 255 / 4821 | 2232 / 232 / 7 |
| sb_rooms | room1_npc | 5252 / 5252 | 6 | 0 | 106433 / 254 / 281 | 2502 / 54 / 3 |
| sb_rooms | room2_door | 15970 / 16090 | 14, 28 | 8 (F2) | 699968 / 205 / 25259 | 715321 / 205 / 27840 |
| sb_rooms | room2_vendors | 17110 / 17230 | 14, 28 | 8 (F2) | 240847 / 254 / 38888 | 171712 / 254 / 35661 |
| sb_rooms | room3_door | 20246 / 20348 | 14 | 0 | 864172 / 255 / 52877 | 873347 / 255 / 55981 |
| sb_rooms | room3_web | 23812 / 23988 | 14 | 0 | 370954 / 254 / 36624 | 326738 / 254 / 38310 |
| sb_rooms | term_analyze | 8079 / 8140 | 14 | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| sb_rooms | term_jobs | 22457 / 22618 | 14 | 0 | 5527 / 88 / 5408 | 5527 / 88 / 5408 |
| sb_rooms | term_manufacture | 10067 / 10187 | 14 | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| sb_rooms | term_refinery | 13404 / 13524 | 14 | 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| sb_rooms | term_web | 24060 / 24236 | 14, 26, 31 | 2d draws | 887040 / 255 / 887038 | 887040 / 255 / 887038 |
| sb_rooms | term_web_closed | 24189 / 24416 | 14 | 0 | 455340 / 253 / 32437 | 493684 / 253 / 33220 |
| sb_talk | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sb_talk | talk_first | 5048 / 5198 | 13 | prims, verts | 391305 / 254 / 88975 | 215003 / 254 / 88786 |
| sb_talk | talk_second | 5251 / 5375 | 14 | 0 | 400079 / 255 / 114557 | 223352 / 255 / 114302 |
| sb_vault | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sb_vault | ping_off | 4115 / 4115 | 6 | 0 | 296955 / 255 / 4892 | 2082 / 232 / 6 |
| sb_vault | ping_on | 3983 / 3983 | 6 | 0 | 296356 / 255 / 4571 | 2277 / 216 / 7 |
| sb_vault | vault_before | 3528 / 3528 | 6 | 0 | 296478 / 255 / 4813 | 2129 / 232 / 6 |
| sb_vault | vault_closed | 3851 / 3851 | 6 | 0 | 296590 / 255 / 4473 | 2157 / 226 / 6 |
| sb_vault | vault_open | 3665 / 3665 | 6 | 0 | 245125 / 255 / 4568 | 1731 / 190 / 6 |
| sb_vault_ops | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sb_vault_ops | vault_closed | 8401 / 8401 | 6 | 0 | 280072 / 255 / 4846 | 2051 / 202 / 7 |
| sb_vault_ops | vault_deposited | 4071 / 4071 | 6 | 0 | 244937 / 255 / 4776 | 1699 / 232 / 6 |
| sb_vault_ops | vault_open | 3754 / 3754 | 6 | 0 | 244312 / 255 / 4764 | 1768 / 232 / 5 |
| sb_vault_ops | vault_reverse | 6517 / 6517 | 6 | 0 | 247040 / 255 / 4830 | 1689 / 232 / 5 |
| sb_vault_ops | vault_sort0 | 8181 / 8181 | 6 | 0 | 247759 / 255 / 4497 | 1732 / 226 / 5 |
| sb_vault_ops | vault_sort1 | 4701 / 4701 | 6 | 0 | 245268 / 255 / 4595 | 1794 / 226 / 5 |
| sb_vault_ops | vault_sort2 | 5609 / 5609 | 6 | 0 | 245658 / 255 / 4733 | 1870 / 204 / 6 |
| sb_vault_ops | vault_withdrawn | 4480 / 4480 | 6 | 0 | 244843 / 255 / 4836 | 1667 / 232 / 5 |
| sb_vendor | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sb_vendor | vendor_trade | 6555 / 6494 | 14, 28 | 8 (F2) | 644574 / 246 / 453084 | 642576 / 246 / 453065 |
| sp_chat_private | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sp_chat_private | private_channels | 2374 / 2374 | 6 | 0 | 24577 / 159 / 214 | 16476 / 163 / 82 |
| sp_chat_private | private_existing_typed | 3399 / 3399 | 6 | 0 | 23502 / 159 / 189 | 16657 / 163 / 82 |
| sp_chat_private | private_new | 2628 / 2628 | 6 | 0 | 27796 / 159 / 225 | 16942 / 163 / 81 |
| sp_chat_private | private_still_none | 3873 / 3873 | 6 | 0 | 24624 / 159 / 214 | 16476 / 163 / 82 |
| sp_chat_private | space_entered | 1963 / 1963 | 6 | 0 | 27915 / 159 / 220 | 18709 / 163 / 87 |
| sp_combat | fighting | 4098 / 4098 | 3, 29 | tex0.form | 58269 / 170 / 1753 | 35422 / 174 / 1619 |
| sp_combat | hulk_targeted | 4771 / 4771 | 3, 6 | 0 | 100772 / 200 / 9428 | 80909 / 163 / 9197 |
| sp_combat | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sp_combat | loot_window | 4918 / 4918 | 3, 6 | 0 | 117562 / 198 / 11482 | 101115 / 159 / 11304 |
| sp_combat | looted | 5257 / 5257 | 3, 6 | 0 | 65014 / 185 / 1456 | 48984 / 203 / 1325 |
| sp_combat | mob_created | 2244 / 2244 | 6 | 0 | 29192 / 186 / 239 | 16835 / 163 / 82 |
| sp_combat | mob_destroyed | 4705 / 4705 | 3, 6 | 0 | 56833 / 171 / 6233 | 38928 / 163 / 6073 |
| sp_combat | mob_targeted | 2322 / 2322 | 6 | 0 | 33716 / 205 / 254 | 17868 / 163 / 83 |
| sp_combat | pda_dragged | 3593 / 3593 | 6 | 0 | 28819 / 188 / 239 | 17375 / 188 / 88 |
| sp_combat | pda_skills | 3388 / 3388 | 6 | 0 | 33807 / 204 / 303 | 23345 / 207 / 140 |
| sp_combat | skill_rally | 3804 / 3804 | 6 | 0 | 47899 / 172 / 231 | 25008 / 163 / 78 |
| sp_combat | skill_repair | 3948 / 3948 | 6 | 0 | 56596 / 191 / 246 | 31616 / 163 / 98 |
| sp_combat | skill_slot4 | 2406 / 2406 | 6 | 0 | 29363 / 205 / 221 | 15558 / 163 / 77 |
| sp_combat | skill_slot5 | 2544 / 2544 | 6 | 0 | 30170 / 159 / 227 | 18598 / 163 / 79 |
| sp_combat | space_entered | 1963 / 1963 | 6 | 0 | 27916 / 159 / 220 | 18689 / 163 / 87 |
| sp_dock | at_station | 3678 / 3678 | 27 | prims, tex0.h, tex0.w, verts | 6461 / 104 / 6 | 159345 / 107 / 506 |
| sp_dock | dock_2s5 | 3852 / 3852 | 6 | 0 | 65462 / 225 / 1139 | 468 / 97 / 9 |
| sp_dock | docked | 4800 / 4800 | 6 | 0 | 1264 / 16 / 1 | 224 / 27 / 1 |
| sp_dock | launched | 8361 / 8361 | 6 | 0 | 60625 / 230 / 1270 | 8661 / 108 / 51 |
| sp_dock | launched_1s | 8061 / 8061 | 6 | 0 | 60646 / 230 / 1270 | 8704 / 108 / 51 |
| sp_dock | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sp_dock | space_entered | 1963 / 1963 | 6 | 0 | 27883 / 159 / 220 | 18691 / 163 / 87 |
| sp_dock | station_target | 2440 / 2440 | 27 | prims, tex0.h, tex0.w, verts | 27095 / 159 / 220 | 16976 / 163 / 81 |
| sp_flight | arrows | 7562 / 7562 | 6 | 0 | 48288 / 201 / 665 | 42028 / 255 / 659 |
| sp_flight | gadget_forward | 2610 / 2610 | 6 | 0 | 12245 / 192 / 257 | 4357 / 42 / 5 |
| sp_flight | gadget_reverse | 3690 / 3690 | 6 | 0 | 15716 / 127 / 734 | 4658 / 84 / 47 |
| sp_flight | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sp_flight | nav_nearest | 9902 / 9902 | 32 | prims, tex0.hash, verts | 199583 / 255 / 8975 | 65990 / 255 / 1644 |
| sp_flight | nav_next1 | 10017 / 10017 | 15, 32 | prims, verts | 199159 / 255 / 8913 | 64927 / 255 / 1764 |
| sp_flight | nav_target | 10131 / 10131 | 15, 32 | prims, tex0.hash, verts | 197691 / 255 / 7488 | 65124 / 255 / 1850 |
| sp_flight | space_entered | 1963 / 1963 | 6 | 0 | 27926 / 159 / 221 | 18717 / 163 / 87 |
| sp_flight | steered | 9790 / 9792 | 32 | prims, verts | 227093 / 255 / 30566 | 65881 / 236 / 1684 |
| sp_flight | warped | 11610 / 11610 | 6, 15 | 0 | 38554 / 240 / 687 | 19094 / 240 / 356 |
| sp_flight | warping_3s | 10536 / 10536 | 15, 32 | prims, verts | 1174305 / 253 / 409962 | 6045 / 235 / 5 |
| sp_flight | warping_8s | 10896 / 10896 | 6, 15 | 0 | 233726 / 234 / 2025 | 59195 / 217 / 49 |
| sp_galaxymap | dump_galaxymap_open | 2269 / 2269 | 2, 6 | 0 | 16480 / 132 / 170 | 11443 / 104 / 77 |
| sp_galaxymap | galaxymap_closed | 2575 / 2575 | 6 | 0 | 27589 / 159 / 221 | 17480 / 163 / 82 |
| sp_galaxymap | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sp_galaxymap | space_entered | 1963 / 1963 | 6 | 0 | 27867 / 159 / 220 | 18697 / 163 / 87 |
| sp_gate | at_gate | 4110 / 4110 | 27 | prims, tex0.h, tex0.w, verts | 4534 / 73 / 8 | 119 / 2 / 0 |
| sp_gate | gate_open | 4314 / 4314 | 6 | 0 | 87717 / 239 / 307 | 95369 / 242 / 428 |
| sp_gate | gate_target | 2590 / 2590 | 27 | prims, tex0.h, tex0.w, verts | 27843 / 159 / 225 | 18085 / 163 / 83 |
| sp_gate | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sp_gate | saturn | 5605 / 5605 | 30 | tex0.hash | 20841 / 250 / 368 | 21420 / 255 / 439 |
| sp_gate | saturn_entry | 5305 / 5305 | 30 | tex0.hash | 21500 / 250 / 371 | 20243 / 255 / 437 |
| sp_gate | space_entered | 1963 / 1963 | 6 | 0 | 27879 / 159 / 220 | 18702 / 163 / 87 |
| sp_land | at_planet | 5045 / 5045 | 27 | prims, tex0.h, tex0.w, verts | 2395 / 254 / 45 | 3428 / 254 / 52 |
| sp_land | endriago_space | 8228 / 8228 | 6 | 0 | 9417 / 138 / 60 | 15269 / 108 / 74 |
| sp_land | land_1s | 5117 / 5117 | 6 | 0 | 21724 / 250 / 50 | 19399 / 250 / 43 |
| sp_land | land_2s5 | 5207 / 5207 | 6 | 0 | 9993 / 37 / 4 | 3744 / 5 / 0 |
| sp_land | launchpad_target | 6610 / 6610 | 10, 12, 16, 30 | tex0.hash | 9470 / 217 / 56 | 9138 / 217 / 52 |
| sp_land | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sp_land | planet_target | 3435 / 3435 | 27 | prims, tex0.h, tex0.w, verts | 19925 / 138 / 181 | 33394 / 155 / 567 |
| sp_land | space_entered | 1969 / 1969 | 6 | 0 | 27638 / 179 / 221 | 18745 / 179 / 88 |
| sp_land | surface | 6410 / 6410 | 12, 16, 30 | tex0.hash | 9412 / 217 / 55 | 9146 / 217 / 53 |
| sp_land_cam7 | at_planet | 5015 / 5015 | 27 | prims, tex0.h, tex0.w, verts | 1621 / 254 / 76 | 3878 / 254 / 63 |
| sp_land_cam7 | land_1s | 5087 / 5087 | 6 | 0 | 23662 / 247 / 46 | 21157 / 203 / 43 |
| sp_land_cam7 | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sp_land_cam7 | pland_1s | 6074 / 6074 | 6, 12, 16 | 0 | 7683 / 114 / 1 | 2785 / 1 / 0 |
| sp_land_cam7 | pland_2s5 | 6164 / 6164 | 6, 11, 12, 16 | 0 | 15519 / 6 / 0 | 7372 / 1 / 0 |
| sp_land_cam7 | planet_target | 3441 / 3441 | 27 | prims, tex0.h, tex0.w, verts | 19920 / 137 / 177 | 33418 / 155 / 581 |
| sp_land_cam7 | space_entered | 1969 / 1969 | 6 | 0 | 27644 / 179 / 221 | 18723 / 179 / 88 |
| sp_land_cam7 | surface | 6374 / 6374 | 6, 11, 12, 16 | 0 | 9456 / 217 / 54 | 9233 / 217 / 53 |
| sp_land_pld | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sp_land_pld | planet_target | 3423 / 3423 | 27 | prims, tex0.h, tex0.w, verts | 19930 / 138 / 179 | 33408 / 155 / 574 |
| sp_land_pld | space_entered | 1963 / 1963 | 6 | 0 | 27866 / 159 / 220 | 18681 / 163 / 87 |
| sp_land_pld | surface | 6392 / 6392 | 6, 11, 12, 16 | 0 | 9361 / 217 / 54 | 9123 / 217 / 52 |
| sp_land_pld_all | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sp_land_pld_all | space_entered | 1969 / 1969 | 6 | 0 | 27591 / 179 / 221 | 18685 / 179 / 88 |
| sp_land_pld_all | surface_1309 | 4552 / 4552 | 6, 12 | 0 | 28490 / 234 / 65 | 39564 / 235 / 145 |
| sp_land_pld_all | surface_1493 | 11272 / 11272 | 6, 11, 12, 16 | 0 | 16415 / 126 / 184 | 10439 / 126 / 147 |
| sp_land_pld_all | surface_2290 | 12540 / 12540 | 12, 30 | tex0.hash | 18778 / 174 / 109 | 12512 / 174 / 87 |
| sp_land_pld_all | surface_2295 | 3287 / 3287 | 10, 12, 29 | tex0.form | 99270 / 236 / 68 | 96676 / 249 / 74 |
| sp_land_pld_all | surface_2409 | 9872 / 9872 | 5, 6, 9, 12, 16 | 0 | 547806 / 165 / 489428 | 8 / 1 / 0 |
| sp_land_pld_all | surface_3595 | 5867 / 5867 | 6, 11, 12 | 0 | 5180 / 103 / 8 | 5608 / 86 / 8 |
| sp_land_pld_all | surface_3679 | 7401 / 7401 | 8, 12, 29 | tex0.form, tex1.form | 33499 / 174 / 93 | 39996 / 181 / 130 |
| sp_land_pld_all | surface_4195 | 8674 / 8674 | 12, 30 | tex0.hash | 11298 / 182 / 54 | 2536 / 182 / 8 |
| sp_nexttarget | fighting | 4008 / 4008 | 3, 29 | tex0.form | 62975 / 173 / 2018 | 42717 / 160 / 1799 |
| sp_nexttarget | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sp_nexttarget | mob_created | 2244 / 2244 | 6 | 0 | 29149 / 186 / 237 | 16845 / 163 / 82 |
| sp_nexttarget | mob_destroyed | 4591 / 4591 | 3, 6 | 0 | 57575 / 192 / 4991 | 40227 / 191 / 4839 |
| sp_nexttarget | mob_targeted | 2322 / 2322 | 6 | 0 | 33728 / 205 / 254 | 17862 / 163 / 83 |
| sp_nexttarget | next_target_1 | 4692 / 4692 | 3, 6 | 0 | 70576 / 202 / 5443 | 51881 / 173 / 5286 |
| sp_nexttarget | next_target_2 | 4842 / 4842 | 3, 6 | 0 | 63718 / 251 / 1141 | 45345 / 163 / 976 |
| sp_nexttarget | pda_dragged | 3507 / 3507 | 6 | 0 | 29108 / 215 / 252 | 18832 / 215 / 104 |
| sp_nexttarget | pda_skills | 3302 / 3302 | 6 | 0 | 31692 / 191 / 271 | 22093 / 185 / 211 |
| sp_nexttarget | skill_rally | 3714 / 3714 | 6 | 0 | 45595 / 181 / 215 | 29379 / 181 / 91 |
| sp_nexttarget | skill_repair | 3852 / 3852 | 6 | 0 | 53274 / 208 / 280 | 31963 / 173 / 117 |
| sp_nexttarget | skill_slot4 | 2406 / 2406 | 6 | 0 | 29349 / 205 / 222 | 15541 / 163 / 77 |
| sp_nexttarget | skill_slot5 | 2544 / 2544 | 6 | 0 | 30182 / 159 / 227 | 18604 / 163 / 79 |
| sp_nexttarget | space_entered | 1963 / 1963 | 6 | 0 | 27865 / 159 / 220 | 18693 / 163 / 87 |
| sp_starmap | galaxy | 4606 / 4606 | 6 | 0 | 16350 / 132 / 137 | 11530 / 104 / 72 |
| sp_starmap | galaxy_full_out | 5606 / 5606 | 6 | 0 | 15937 / 132 / 139 | 11333 / 104 / 76 |
| sp_starmap | galaxy_out | 5356 / 5356 | 6 | 0 | 16143 / 132 / 138 | 12021 / 104 / 71 |
| sp_starmap | galaxy_pick_1 | 4856 / 4856 | 6 | 0 | 16462 / 132 / 138 | 11379 / 104 / 68 |
| sp_starmap | galaxy_pick_sector | 5106 / 5106 | 6 | 0 | 15708 / 173 / 137 | 11229 / 173 / 75 |
| sp_starmap | galaxy_zoom_in | 5847 / 5847 | 6 | 0 | 15190 / 132 / 135 | 11156 / 104 / 73 |
| sp_starmap | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sp_starmap | map_back | 6098 / 6098 | 6 | 0 | 20471 / 132 / 175 | 13768 / 104 / 79 |
| sp_starmap | map_closed_1 | 3616 / 3616 | 6 | 0 | 30912 / 159 / 229 | 18865 / 163 / 95 |
| sp_starmap | map_closed_2 | 4172 / 4172 | 6 | 0 | 30982 / 186 / 224 | 18487 / 163 / 87 |
| sp_starmap | map_closed_endriago | 7870 / 7870 | 6 | 0 | 19764 / 138 / 177 | 32634 / 155 / 580 |
| sp_starmap | map_endriago | 7592 / 7592 | 6 | 0 | 11525 / 137 / 126 | 23193 / 92 / 357 |
| sp_starmap | map_open | 2546 / 2546 | 6 | 0 | 19746 / 132 / 169 | 12884 / 104 / 77 |
| sp_starmap | map_open_2 | 3894 / 3894 | 6 | 0 | 19576 / 132 / 170 | 12850 / 104 / 77 |
| sp_starmap | map_pan | 3338 / 3338 | 6 | 0 | 20212 / 132 / 174 | 13187 / 104 / 81 |
| sp_starmap | map_zoom_in | 2787 / 2787 | 6 | 0 | 20292 / 132 / 176 | 13022 / 104 / 90 |
| sp_starmap | map_zoom_out | 3027 / 3027 | 6 | 0 | 19450 / 132 / 171 | 13346 / 104 / 79 |
| sp_starmap | space_entered | 1969 / 1969 | 6 | 0 | 27626 / 179 / 221 | 18720 / 179 / 88 |
| sp_warp | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| sp_warp | nav_target | 2991 / 2991 | 6, 15 | 0 | 37513 / 180 / 226 | 23459 / 164 / 90 |
| sp_warp | skill_1s | 2436 / 2436 | 6 | 0 | 55855 / 178 / 224 | 33698 / 163 / 81 |
| sp_warp | skill_3s | 2616 / 2616 | 6 | 0 | 32699 / 188 / 270 | 19970 / 163 / 81 |
| sp_warp | space_entered | 1969 / 1969 | 6 | 0 | 27654 / 179 / 221 | 18703 / 179 / 88 |
| sp_warp | warped | 4428 / 4428 | 6, 15 | 0 | 67754 / 232 / 1875 | 4378 / 232 / 133 |
| sp_warp | warping_3s | 3396 / 3396 | 6, 15 | 0 | 20364 / 150 / 339 | 23708 / 201 / 405 |
| sp_warp | warping_8s | 3756 / 3756 | 6, 15 | 0 | 540842 / 238 / 2335 | 10153 / 220 / 281 |
| ts_account | account_select | 4334 / 4572 | 14 | 0 | 513961 / 248 / 294570 | 513933 / 248 / 294558 |
| ts_account | acct_closed | 1210 / 1210 | 24 | 21 (F8) | 14137 / 251 / 13500 | 14119 / 251 / 13500 |
| ts_account | acct_edit_box | 822 / 822 | 24 | 22 (F10) | 296086 / 254 / 289359 | 296026 / 254 / 289358 |
| ts_account | acct_edit_no | 1024 / 1024 | 24 | 22 (F10) | 226912 / 255 / 221208 | 226859 / 255 / 221208 |
| ts_account | acct_menu | 636 / 636 | 24 | 22 (F10) | 226899 / 255 / 221299 | 226869 / 255 / 221299 |
| ts_account | back_all_to_select | 11116 / 11413 | 14 | 0 | 442366 / 243 / 272403 | 442321 / 243 / 272383 |
| ts_account | back_avatar_to_class | 7282 / 7578 | 14 | 0 | 1282750 / 255 / 1142925 | 1282750 / 255 / 1142925 |
| ts_account | back_class | 5692 / 5988 | 14 | 0 | 1258016 / 244 / 1061607 | 1258016 / 244 / 1061607 |
| ts_account | back_name_to_ship | 10048 / 10345 | 14 | 0 | 1216378 / 249 / 1081276 | 1216968 / 249 / 1081280 |
| ts_account | back_ship_to_avatar | 8572 / 8869 | 14 | 0 | 1222977 / 248 / 1084135 | 1223529 / 248 / 1084136 |
| ts_account | back_to_login | 11632 / 11929 | 14, 24 | 22 (F10) | 1289366 / 255 / 1153865 | 1289366 / 255 / 1153864 |
| ts_account | back_to_select | 6088 / 6384 | 14 | 0 | 1042366 / 255 / 788629 | 1042366 / 255 / 788627 |
| ts_account | code_back | 3011 / 3387 | 14, 24 | 21 (F8) | 1291169 / 255 / 1164535 | 1291169 / 255 / 1164535 |
| ts_account | code_page | 2795 / 3069 | 14, 24 | 22 (F10) | 1306515 / 255 / 1202929 | 1306515 / 255 / 1202929 |
| ts_account | quit_menu | 13687 / 13924 | 14 | 0 | 53717 / 179 / 372 | 35712 / 145 / 112 |
| ts_account | quit_to_login | 14044 / 14281 | 14, 24 | 21 (F8) | 26119 / 255 / 14286 | 26097 / 255 / 14286 |
| ts_account | reg_cancelled | 2149 / 2443 | 14, 24 | 21 (F8) | 1284626 / 255 / 1093964 | 1284627 / 255 / 1093965 |
| ts_account | reg_notice | 1717 / 1881 | 14, 24 | 22 (F10) | 1274551 / 255 / 1034861 | 1274553 / 255 / 1034859 |
| ts_account | reg_page2 | 1933 / 2126 | 14, 24 | 22 (F10) | 1285391 / 255 / 1081366 | 1285391 / 255 / 1081366 |
| ts_account | select_again | 12821 / 13058 | 14 | 0 | 567717 / 245 / 198525 | 567641 / 245 / 198517 |
| ts_account | server_list | 9532 / 9829 | 14 | 0 | 1249783 / 255 / 1071158 | 1249695 / 255 / 1071156 |
| ts_account | slot0 | 4658 / 4895 | 14 | 0 | 639289 / 255 / 255225 | 639287 / 255 / 255234 |
| ts_account | slot2 | 5110 / 5347 | 14 | 0 | 263459 / 179 / 97025 | 253545 / 179 / 97022 |
| ts_account | slot3 | 5296 / 5592 | 14 | 0 | 1054506 / 255 / 804375 | 1054493 / 255 / 804369 |
| ts_charcreate | avatar_enter | 1768 / 1768 | 6 | 0 | 659 / 50 / 2 | 498 / 86 / 3 |
| ts_charcreate | class_enter | 1366 / 1366 | 6 | 0 | 92 / 2 / 0 | 2 / 1 / 0 |
| ts_charcreate | class_tradesman | 1552 / 1552 | 6 | 0 | 125 / 106 / 2 | 48 / 1 / 0 |
| ts_charcreate | name_enter | 2374 / 2374 | 6 | 0 | 49 / 7 / 0 | 15 / 1 / 0 |
| ts_charcreate | name_ready | 2881 / 2881 | 6 | 0 | 59 / 1 / 0 | 1 / 1 / 0 |
| ts_charcreate | select_start | 1024 / 1024 | 6 | 0 | 1075 / 38 / 7 | 930 / 40 / 5 |
| ts_charcreate | ship_enter | 2086 / 2086 | 6 | 0 | 139 / 8 / 0 | 1 / 1 / 0 |
| ts_charselect | charselect | 1024 / 1024 | 6 | 0 | 1075 / 38 / 7 | 930 / 40 / 5 |
| ts_charselect | charselect_slot0 | 1575 / 1575 | 6 | 0 | 1104 / 32 / 2 | 994 / 42 / 8 |
| ts_charselect | charselect_slot1 | 1300 / 1300 | 6 | 0 | 2104 / 173 / 10 | 1522 / 173 / 11 |
| ui_account | account_select | 4334 / 4572 | 14 | 0 | 519150 / 255 / 297652 | 519111 / 255 / 297645 |
| ui_account | acct_closed | 1210 / 1210 | 24 | 21 (F8) | 14137 / 251 / 13500 | 14119 / 251 / 13500 |
| ui_account | acct_edit_box | 822 / 822 | 24 | 22 (F10) | 296086 / 254 / 289359 | 296026 / 254 / 289358 |
| ui_account | acct_edit_no | 1024 / 1024 | 24 | 22 (F10) | 226912 / 255 / 221208 | 226859 / 255 / 221208 |
| ui_account | acct_menu | 636 / 636 | 24 | 22 (F10) | 226899 / 255 / 221299 | 226869 / 255 / 221299 |
| ui_account | back_all_to_select | 11297 / 11440 | 14 | 0 | 582119 / 255 / 275850 | 582229 / 255 / 275854 |
| ui_account | back_avatar_to_class | 7368 / 7605 | 14 | 0 | 1193753 / 246 / 1060103 | 1193752 / 246 / 1060104 |
| ui_account | back_class | 5751 / 5988 | 14 | 0 | 1280293 / 253 / 1118956 | 1280293 / 253 / 1118957 |
| ui_account | back_name_to_ship | 10229 / 10372 | 14 | 0 | 1225299 / 236 / 1075659 | 1225708 / 236 / 1075661 |
| ui_account | back_ship_to_avatar | 8753 / 8896 | 14 | 0 | 1217775 / 245 / 1089335 | 1218233 / 245 / 1089337 |
| ui_account | back_to_login | 11813 / 11956 | 14, 24 | 22 (F10) | 1291838 / 255 / 1143577 | 1291838 / 255 / 1143577 |
| ui_account | back_to_select | 6174 / 6411 | 14 | 0 | 874302 / 255 / 740178 | 874127 / 255 / 740178 |
| ui_account | code_back | 3011 / 3387 | 14, 24 | 21 (F8) | 1291169 / 255 / 1164535 | 1291169 / 255 / 1164535 |
| ui_account | code_page | 2795 / 3069 | 14, 24 | 22 (F10) | 1306515 / 255 / 1202929 | 1306515 / 255 / 1202929 |
| ui_account | quit_menu_docked | 13644 / 13743 | 13 | 33 (F20) | 1109924 / 228 / 631037 | 1109923 / 228 / 631037 |
| ui_account | quit_to_login | 14002 / 14104 | 14, 24 | 21 (F8) | 16436 / 254 / 13976 | 16416 / 254 / 13976 |
| ui_account | reg_cancelled | 2149 / 2443 | 14, 24 | 21 (F8) | 1284626 / 255 / 1093964 | 1284627 / 255 / 1093965 |
| ui_account | reg_notice | 1717 / 1881 | 14, 24 | 22 (F10) | 1274551 / 255 / 1034861 | 1274553 / 255 / 1034859 |
| ui_account | reg_page2 | 1933 / 2126 | 14, 24 | 22 (F10) | 1285391 / 255 / 1081366 | 1285391 / 255 / 1081366 |
| ui_account | select_again | 13001 / 13085 | 14 | 0 | 650985 / 252 / 288993 | 651111 / 252 / 288984 |
| ui_account | server_list | 9714 / 9856 | 14 | 0 | 1270599 / 255 / 1067564 | 1270599 / 255 / 1067566 |
| ui_account | slot0 | 4609 / 4847 | 14 | 0 | 615443 / 254 / 250386 | 615405 / 254 / 250395 |
| ui_account | slot2 | 5158 / 5395 | 14 | 0 | 482610 / 255 / 239104 | 480743 / 255 / 239088 |
| ui_account | slot3 | 5355 / 5592 | 14 | 0 | 438709 / 254 / 205148 | 435719 / 254 / 205144 |
| ui_cargo_equip | cargo_right | 4687 / 4687 | 6 | 0 | 12838 / 132 / 139 | 9649 / 104 / 71 |
| ui_cargo_equip | dump_in_query | 3627 / 3627 | 6 | 0 | 12482 / 132 / 138 | 9659 / 104 / 70 |
| ui_cargo_equip | equipped | 2673 / 2673 | 6 | 0 | 12508 / 132 / 137 | 9695 / 104 / 70 |
| ui_cargo_equip | equipped_back | 3015 / 3015 | 6 | 0 | 12472 / 132 / 137 | 9657 / 104 / 70 |
| ui_cargo_equip | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| ui_cargo_equip | pda_closed | 6083 / 6083 | 6 | 0 | 27820 / 159 / 222 | 16525 / 163 / 81 |
| ui_cargo_equip | pda_open | 2310 / 2310 | 6 | 0 | 12814 / 132 / 138 | 9939 / 104 / 71 |
| ui_cargo_equip | query_no | 3877 / 3877 | 6 | 0 | 12504 / 132 / 137 | 9665 / 104 / 70 |
| ui_cargo_equip | resetship_query | 3286 / 3286 | 6 | 0 | 12449 / 132 / 137 | 9677 / 104 / 70 |
| ui_cargo_equip | space_entered | 1969 / 1969 | 6 | 0 | 27606 / 179 / 221 | 18695 / 179 / 88 |
| ui_cargo_equip | split | 5259 / 5259 | 6 | 0 | 12547 / 132 / 138 | 9678 / 104 / 70 |
| ui_cargo_equip | split_number | 5011 / 5011 | 6 | 0 | 12554 / 132 / 138 | 9626 / 104 / 70 |
| ui_cargo_equip | stacked | 5740 / 5740 | 6 | 0 | 13240 / 164 / 139 | 9617 / 104 / 71 |
| ui_cargo_equip | swapped_after_query | 4466 / 4466 | 6 | 0 | 13545 / 134 / 140 | 10613 / 104 / 71 |
| ui_charcreate | avatar_body | 6343 / 6343 | 6 | 0 | 154 / 58 / 1 | 217 / 1 / 0 |
| ui_charcreate | avatar_body_random | 6531 / 6531 | 6 | 0 | 315 / 7 / 0 | 255 / 42 / 1 |
| ui_charcreate | avatar_enter | 3845 / 3845 | 6 | 0 | 42 / 65 / 2 | 52 / 65 / 2 |
| ui_charcreate | avatar_female | 4031 / 4031 | 6 | 0 | 205 / 24 / 2 | 151 / 24 / 2 |
| ui_charcreate | avatar_head | 5321 / 5321 | 6 | 0 | 431 / 5 / 0 | 1093 / 7 / 0 |
| ui_charcreate | avatar_head_random | 5509 / 5509 | 6 | 0 | 753 / 53 / 2 | 704 / 53 / 2 |
| ui_charcreate | class_enter | 1885 / 1885 | 6 | 0 | 572 / 10 / 1 | 250 / 2 / 0 |
| ui_charcreate | class_jenquai | 3019 / 3019 | 6 | 0 | 209 / 65 / 4 | 317 / 65 / 2 |
| ui_charcreate | class_progen | 3629 / 3629 | 6 | 0 | 1626 / 67 / 4 | 1519 / 67 / 5 |
| ui_charcreate | class_terran | 2409 / 2409 | 6 | 0 | 2028 / 152 / 12 | 1939 / 152 / 8 |
| ui_charcreate | delete_confirm | 13406 / 13406 | 6 | 0 | 2142 / 90 / 5 | 1850 / 26 / 3 |
| ui_charcreate | login_typed | 971 / 971 | 24 | 21 (F8) | 14087 / 251 / 13408 | 14062 / 251 / 13408 |
| ui_charcreate | name_enter | 10973 / 10973 | 6 | 0 | 70 / 1 / 0 | 19 / 1 / 0 |
| ui_charcreate | name_ready | 11522 / 11522 | 6 | 0 | 86 / 1 / 0 | 67 / 1 / 0 |
| ui_charcreate | select_deleted | 13693 / 13693 | 6 | 0 | 1421 / 204 / 8 | 1321 / 40 / 5 |
| ui_charcreate | select_new | 13130 / 13130 | 6 | 0 | 2000 / 63 / 4 | 1775 / 16 / 3 |
| ui_charcreate | select_start | 1471 / 1471 | 6 | 0 | 1317 / 138 / 11 | 1132 / 138 / 11 |
| ui_charcreate | ship_decal | 10575 / 10575 | 6 | 0 | 10025 / 231 / 33 | 12894 / 231 / 47 |
| ui_charcreate | ship_enter | 8940 / 8940 | 6 | 0 | 5777 / 232 / 37 | 8437 / 232 / 45 |
| ui_charcreate | ship_hull | 9192 / 9192 | 6 | 0 | 6352 / 198 / 45 | 9099 / 157 / 51 |
| ui_charcreate | ship_name | 10263 / 10263 | 6 | 0 | 8756 / 197 / 45 | 11956 / 184 / 59 |
| ui_charcreate | ship_paint | 9768 / 9768 | 6 | 0 | 7796 / 218 / 40 | 9846 / 218 / 52 |
| ui_charcreate | world_new | 12480 / 12480 | 6 | 0 | 3141 / 165 / 50 | 46 / 88 / 1 |
| ui_charcreator | login_typed | 971 / 971 | 24 | 21 (F8) | 14087 / 251 / 13408 | 14062 / 251 / 13408 |
| ui_charcreator | name_creator | 2142 / 2142 | 6 | 0 | 57 / 1 / 0 | 2 / 1 / 0 |
| ui_charcreator | name_ready | 2691 / 2691 | 6 | 0 | 32 / 1 / 0 | 2 / 1 / 0 |
| ui_charcreator | select_creator | 1746 / 1746 | 6 | 0 | 1117 / 39 / 3 | 1021 / 15 / 2 |
| ui_charcreator | select_deleted | 4817 / 4817 | 6 | 0 | 1865 / 46 / 11 | 1679 / 109 / 8 |
| ui_charcreator | world_new | 3916 / 3916 | 6 | 0 | 387 / 8 / 0 | 359 / 8 / 0 |
| ui_chardecal_swatch | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |
| ui_chardecal_swatch | ship_swatch | 2149 / 2149 | 6 | 0 | 31009 / 171 / 230 | 18307 / 163 / 84 |
| ui_chardecal_swatch | space_entered | 1969 / 1969 | 6 | 0 | 29449 / 179 / 218 | 20446 / 179 / 89 |
| ui_charname | err_repeat | 3726 / 3726 | 6 | 0 | 121 / 1 / 0 | 1 / 1 / 0 |
| ui_charname | err_short | 3005 / 3005 | 6 | 0 | 41 / 1 / 0 | 23 / 1 / 0 |
| ui_charname | err_short_ok | 3241 / 3241 | 6 | 0 | 2 / 1 / 0 | 3 / 1 / 0 |
| ui_charname | err_taken | 5013 / 5013 | 6 | 0 | 69 / 1 / 0 | 97 / 1 / 0 |
| ui_charname | err_vowel | 4363 / 4363 | 6 | 0 | 131 / 1 / 0 | 15 / 148 / 1 |
| ui_charname | login_typed | 971 / 971 | 24 | 21 (F8) | 14087 / 251 / 13408 | 14062 / 251 / 13408 |
| ui_charname | name_enter | 2457 / 2457 | 6 | 0 | 146 / 1 / 0 | 2 / 1 / 0 |
| ui_charname | name_ready | 5541 / 5541 | 6 | 0 | 1 / 1 / 0 | 1 / 1 / 0 |
| ui_charname | select_deleted | 7833 / 7833 | 6 | 0 | 1644 / 66 / 10 | 1473 / 66 / 7 |
| ui_charname | world_new | 6743 / 6743 | 6 | 0 | 2598 / 106 / 7 | 2235 / 162 / 5 |
| ui_chat_rejoin | channels_general_ticked | 2203 / 2203 | 6 | 0 | 638 / 92 / 2 | 15 / 1 / 0 |
| ui_chat_rejoin | login_typed | 967 / 967 | 24 | 21 (F8) | 14133 / 251 / 13409 | 14073 / 251 / 13409 |

### The groups of fields

A number with a group (F1, F2, ...) in the column "Fields that differ" stands for exactly these field names, as the comparison prints them.
The list for every pair is in a file on the test PC, `apx.json`, SHA-256 `da6e4267401c9dcb969a57e6cc599f37098779cf8f25539aa00e59163c20c7e9` (made before the job board's repair, so it still holds the 11 fields of the two pictures `jobs_accepted`).

| Group | Pairs | Number | Fields |
|---|---|---|---|
| F1 | 1 | 7 | `2d draws`, `mat.stages[0].alpha_arg2`, `mat.stages[0].alpha_op`, `mat.stages[0].color_arg2`, `mat.stages[0].color_op`, `tex0.form`, `tex0.hash` |
| F2 | 11 | 8 | `mat.stages[1].alpha_op`, `mat.stages[1].color_op`, `mat.stages[1].texcoord_index`, `prims`, `tex0.hash`, `tex1`, `texm1`, `verts` |
| F3 | 2 | 17 | `2d draws`, `layout`, `mat.alpha_test`, `mat.blend`, `mat.depth.write`, `mat.lighting.on`, `mat.stages[0].alpha_arg2`, `mat.stages[0].alpha_op`, `mat.stages[0].color_arg2`, `mat.stages[0].color_op`, `mat.stages[1].texcoord_index`, `prims`, `tex0.form`, `tex0.h`, `tex0.hash`, `tex0.w`, `verts` |
| F4 | 1 | 17 | `2d draws`, `layout`, `mat.lighting.ambient`, `mat.lighting.on`, `mat.stages[0].address_u`, `mat.stages[0].address_v`, `mat.stages[0].alpha_arg2`, `mat.stages[0].alpha_op`, `mat.stages[0].color_arg2`, `mat.stages[0].color_op`, `mat.stages[1].texcoord_index`, `prims`, `tex0.form`, `tex0.h`, `tex0.hash`, `tex0.w`, `verts` |
| F5 | 6 | 19 | `2d draws`, `layout`, `mat.blend.dst`, `mat.blend.src`, `mat.lighting.ambient`, `mat.lighting.on`, `mat.stages[0].address_u`, `mat.stages[0].address_v`, `mat.stages[0].alpha_arg2`, `mat.stages[0].alpha_op`, `mat.stages[0].color_arg2`, `mat.stages[0].color_op`, `mat.stages[1].texcoord_index`, `prims`, `tex0.form`, `tex0.h`, `tex0.hash`, `tex0.w`, `verts` |
| F6 | 3 | 20 | `2d draws`, `layout`, `mat.blend.dst`, `mat.blend.src`, `mat.lighting.ambient`, `mat.lighting.on`, `mat.stages[0].address_u`, `mat.stages[0].address_v`, `mat.stages[0].alpha_arg2`, `mat.stages[0].alpha_op`, `mat.stages[0].color_arg2`, `mat.stages[0].color_op`, `mat.stages[0].mip_filter`, `mat.stages[1].texcoord_index`, `prims`, `tex0.form`, `tex0.h`, `tex0.hash`, `tex0.w`, `verts` |
| F7 | 1 | 20 | `2d draws`, `layout`, `mat.blend`, `mat.depth.write`, `mat.lighting.on`, `mat.stages[0].address_u`, `mat.stages[0].address_v`, `mat.stages[0].alpha_arg2`, `mat.stages[0].alpha_op`, `mat.stages[0].color_arg2`, `mat.stages[0].color_op`, `mat.stages[0].mip_filter`, `mat.stages[1].texcoord_index`, `prims`, `tex0`, `tex0.form`, `tex0.h`, `tex0.hash`, `tex0.w`, `verts` |
| F8 | 46 | 21 | `2d draws`, `layout`, `mat.blend.dst`, `mat.blend.src`, `mat.cull`, `mat.lighting.ambient`, `mat.lighting.on`, `mat.stages[0].address_u`, `mat.stages[0].address_v`, `mat.stages[0].alpha_arg2`, `mat.stages[0].alpha_op`, `mat.stages[0].color_arg2`, `mat.stages[0].color_op`, `mat.stages[1].texcoord_index`, `prims`, `tex0`, `tex0.form`, `tex0.h`, `tex0.hash`, `tex0.w`, `verts` |
| F9 | 1 | 21 | `2d draws`, `layout`, `mat.alpha_test`, `mat.blend`, `mat.depth.write`, `mat.lighting.on`, `mat.stages[0].address_u`, `mat.stages[0].address_v`, `mat.stages[0].alpha_arg2`, `mat.stages[0].alpha_op`, `mat.stages[0].color_arg2`, `mat.stages[0].color_op`, `mat.stages[0].mip_filter`, `mat.stages[1].texcoord_index`, `prims`, `tex0`, `tex0.form`, `tex0.h`, `tex0.hash`, `tex0.w`, `verts` |
| F10 | 14 | 22 | `2d draws`, `layout`, `mat.blend.dst`, `mat.blend.src`, `mat.cull`, `mat.lighting.ambient`, `mat.lighting.on`, `mat.stages[0].address_u`, `mat.stages[0].address_v`, `mat.stages[0].alpha_arg2`, `mat.stages[0].alpha_op`, `mat.stages[0].color_arg2`, `mat.stages[0].color_op`, `mat.stages[0].mip_filter`, `mat.stages[1].texcoord_index`, `prims`, `tex0`, `tex0.form`, `tex0.h`, `tex0.hash`, `tex0.w`, `verts` |
| F11 | 1 | 22 | `2d draws`, `layout`, `mat.lighting.on`, `mat.stages[0].address_u`, `mat.stages[0].address_v`, `mat.stages[0].alpha_arg2`, `mat.stages[0].alpha_op`, `mat.stages[0].color_arg2`, `mat.stages[0].color_op`, `mat.stages[1].address_u`, `mat.stages[1].address_v`, `mat.stages[1].alpha_op`, `mat.stages[1].color_op`, `mat.stages[1].mip_filter`, `mat.stages[1].texcoord_index`, `tex0.form`, `tex0.h`, `tex0.hash`, `tex0.w`, `tex1`, `tex1.form`, `texm1` |
| F12 | 1 | 24 | `2d draws`, `layout`, `mat.lighting.on`, `mat.stages[0].address_u`, `mat.stages[0].address_v`, `mat.stages[0].alpha_arg2`, `mat.stages[0].alpha_op`, `mat.stages[0].color_arg2`, `mat.stages[0].color_op`, `mat.stages[1].address_u`, `mat.stages[1].address_v`, `mat.stages[1].alpha_op`, `mat.stages[1].color_op`, `mat.stages[1].mip_filter`, `mat.stages[1].texcoord_index`, `prims`, `tex0.form`, `tex0.h`, `tex0.hash`, `tex0.w`, `tex1`, `tex1.form`, `texm1`, `verts` |
| F13 | 1 | 25 | `2d draws`, `layout`, `mat.lighting.on`, `mat.stages[0].address_u`, `mat.stages[0].address_v`, `mat.stages[0].alpha_arg2`, `mat.stages[0].alpha_op`, `mat.stages[0].color_arg2`, `mat.stages[0].color_op`, `mat.stages[1].address_u`, `mat.stages[1].address_v`, `mat.stages[1].alpha_op`, `mat.stages[1].color_op`, `mat.stages[1].mip_filter`, `mat.stages[1].texcoord_index`, `prims`, `tex0.form`, `tex0.h`, `tex0.hash`, `tex0.w`, `tex1`, `tex1.form`, `texm0`, `texm1`, `verts` |
| F14 | 1 | 28 | `2d draws`, `layout`, `mat.alpha_test`, `mat.blend`, `mat.depth.write`, `mat.lighting.on`, `mat.stages[0].address_u`, `mat.stages[0].address_v`, `mat.stages[0].alpha_arg2`, `mat.stages[0].alpha_op`, `mat.stages[0].color_arg2`, `mat.stages[0].color_op`, `mat.stages[1].address_u`, `mat.stages[1].address_v`, `mat.stages[1].alpha_op`, `mat.stages[1].color_op`, `mat.stages[1].mip_filter`, `mat.stages[1].texcoord_index`, `prims`, `tex0`, `tex0.form`, `tex0.h`, `tex0.hash`, `tex0.w`, `tex1`, `tex1.form`, `texm1`, `verts` |
| F15 | 1 | 29 | `layout`, `mat.alpha_test`, `mat.blend`, `mat.blend.dst`, `mat.blend.src`, `mat.depth.write`, `mat.lighting.on`, `mat.stages[0].address_u`, `mat.stages[0].address_v`, `mat.stages[0].alpha_op`, `mat.stages[0].color_op`, `mat.stages[0].mip_filter`, `mat.stages[1].address_u`, `mat.stages[1].address_v`, `mat.stages[1].alpha_op`, `mat.stages[1].color_op`, `mat.stages[1].mip_filter`, `mat.stages[1].texcoord_index`, `prims`, `tex0`, `tex0.form`, `tex0.h`, `tex0.hash`, `tex0.w`, `tex1`, `tex1.form`, `texm0`, `texm1`, `verts` |
| F16 | 4 | 30 | `2d draws`, `layout`, `mat.alpha_test`, `mat.blend`, `mat.blend.dst`, `mat.blend.src`, `mat.depth.func`, `mat.depth.write`, `mat.lighting.on`, `mat.stages[0].address_u`, `mat.stages[0].address_v`, `mat.stages[0].alpha_arg2`, `mat.stages[0].alpha_op`, `mat.stages[0].color_arg2`, `mat.stages[0].color_op`, `mat.stages[1].address_u`, `mat.stages[1].address_v`, `mat.stages[1].alpha_op`, `mat.stages[1].color_op`, `mat.stages[1].mip_filter`, `mat.stages[1].texcoord_index`, `prims`, `tex0`, `tex0.form`, `tex0.h`, `tex0.hash`, `tex0.w`, `tex1`, `texm1`, `verts` |
| F17 | 1 | 30 | `2d draws`, `layout`, `mat.alpha_test`, `mat.blend`, `mat.blend.dst`, `mat.blend.src`, `mat.depth.write`, `mat.lighting.on`, `mat.stages[0].address_u`, `mat.stages[0].address_v`, `mat.stages[0].alpha_arg2`, `mat.stages[0].alpha_op`, `mat.stages[0].color_arg2`, `mat.stages[0].color_op`, `mat.stages[1].address_u`, `mat.stages[1].address_v`, `mat.stages[1].alpha_op`, `mat.stages[1].color_op`, `mat.stages[1].mip_filter`, `mat.stages[1].texcoord_index`, `prims`, `tex0`, `tex0.form`, `tex0.h`, `tex0.hash`, `tex0.w`, `tex1`, `tex1.form`, `texm1`, `verts` |
| F18 | 1 | 31 | `2d draws`, `layout`, `mat.alpha_test`, `mat.blend`, `mat.blend.dst`, `mat.blend.src`, `mat.depth.func`, `mat.depth.write`, `mat.lighting.on`, `mat.stages[0].address_u`, `mat.stages[0].address_v`, `mat.stages[0].alpha_arg2`, `mat.stages[0].alpha_op`, `mat.stages[0].color_arg2`, `mat.stages[0].color_op`, `mat.stages[1].address_u`, `mat.stages[1].address_v`, `mat.stages[1].alpha_op`, `mat.stages[1].color_op`, `mat.stages[1].mip_filter`, `mat.stages[1].texcoord_index`, `prims`, `tex0`, `tex0.form`, `tex0.h`, `tex0.hash`, `tex0.w`, `tex1`, `tex1.form`, `texm1`, `verts` |
| F19 | 2 | 32 | `2d draws`, `layout`, `mat.blend`, `mat.blend.dst`, `mat.blend.src`, `mat.cull`, `mat.depth.func`, `mat.depth.write`, `mat.lighting.on`, `mat.stages[0].address_u`, `mat.stages[0].address_v`, `mat.stages[0].alpha_arg2`, `mat.stages[0].alpha_op`, `mat.stages[0].color_arg2`, `mat.stages[0].color_op`, `mat.stages[0].texcoord_index`, `mat.stages[1].address_u`, `mat.stages[1].address_v`, `mat.stages[1].alpha_op`, `mat.stages[1].color_op`, `mat.stages[1].mip_filter`, `mat.stages[1].texcoord_index`, `prims`, `tex0.form`, `tex0.h`, `tex0.hash`, `tex0.w`, `tex1`, `tex1.form`, `texm0`, `texm1`, `verts` |
| F20 | 1 | 33 | `3d draws`, `layout`, `mat.blend`, `mat.blend.dst`, `mat.blend.src`, `mat.cull`, `mat.depth.write`, `mat.lighting.ambient`, `mat.lighting.diffuse_source`, `mat.lighting.on`, `mat.stages[0].alpha_op`, `mat.stages[0].color_op`, `mat.stages[0].texcoord_index`, `mat.stages[1].address_u`, `mat.stages[1].address_v`, `mat.stages[1].alpha_op`, `mat.stages[1].color_op`, `mat.stages[1].texcoord_index`, `prims`, `tex0`, `tex0.form`, `tex0.h`, `tex0.hash`, `tex0.w`, `tex1`, `tex1.form`, `tex1.h`, `tex1.hash`, `tex1.w`, `texm0`, `texm1`, `texm1.src`, `verts` |
| F21 | 1 | 34 | `2d draws`, `layout`, `mat.alpha_test`, `mat.blend`, `mat.blend.dst`, `mat.blend.src`, `mat.depth.func`, `mat.depth.write`, `mat.lighting.on`, `mat.stages[0].address_u`, `mat.stages[0].address_v`, `mat.stages[0].alpha_arg2`, `mat.stages[0].alpha_op`, `mat.stages[0].color_arg2`, `mat.stages[0].color_op`, `mat.stages[1].address_u`, `mat.stages[1].address_v`, `mat.stages[1].alpha_op`, `mat.stages[1].color_op`, `mat.stages[1].mip_filter`, `mat.stages[1].texcoord_index`, `prims`, `tex0`, `tex0.form`, `tex0.h`, `tex0.hash`, `tex0.w`, `tex1`, `tex1.form`, `tex1.hash`, `texm0`, `texm1`, `texm1.src`, `verts` |
| F22 | 1 | 34 | `2d draws`, `layout`, `mat.alpha_test`, `mat.blend`, `mat.cull`, `mat.depth.func`, `mat.depth.write`, `mat.lighting.on`, `mat.stages[0].address_u`, `mat.stages[0].address_v`, `mat.stages[0].alpha_arg2`, `mat.stages[0].alpha_op`, `mat.stages[0].color_arg2`, `mat.stages[0].color_op`, `mat.stages[1].address_u`, `mat.stages[1].address_v`, `mat.stages[1].alpha_op`, `mat.stages[1].color_op`, `mat.stages[1].mip_filter`, `mat.stages[1].texcoord_index`, `prims`, `tex0`, `tex0.form`, `tex0.h`, `tex0.hash`, `tex0.w`, `tex1`, `tex1.form`, `tex1.h`, `tex1.hash`, `tex1.w`, `texm0`, `texm1`, `verts` |
| F23 | 1 | 35 | `2d draws`, `layout`, `mat.alpha_test`, `mat.blend`, `mat.blend.dst`, `mat.blend.src`, `mat.depth.func`, `mat.depth.write`, `mat.lighting.on`, `mat.stages[0].address_u`, `mat.stages[0].address_v`, `mat.stages[0].alpha_arg2`, `mat.stages[0].alpha_op`, `mat.stages[0].color_arg2`, `mat.stages[0].color_op`, `mat.stages[0].mip_filter`, `mat.stages[1].address_u`, `mat.stages[1].address_v`, `mat.stages[1].alpha_op`, `mat.stages[1].color_op`, `mat.stages[1].mip_filter`, `mat.stages[1].texcoord_index`, `prims`, `tex0`, `tex0.form`, `tex0.h`, `tex0.hash`, `tex0.w`, `tex1`, `tex1.form`, `tex1.h`, `tex1.w`, `texm0`, `texm1`, `verts` |
| F24 | 1 | 36 | `2d draws`, `layout`, `mat.alpha_test`, `mat.blend`, `mat.blend.dst`, `mat.blend.src`, `mat.cull`, `mat.depth.func`, `mat.depth.write`, `mat.lighting.on`, `mat.stages[0].address_u`, `mat.stages[0].address_v`, `mat.stages[0].alpha_arg2`, `mat.stages[0].alpha_op`, `mat.stages[0].color_arg2`, `mat.stages[0].color_op`, `mat.stages[1].address_u`, `mat.stages[1].address_v`, `mat.stages[1].alpha_op`, `mat.stages[1].color_op`, `mat.stages[1].mip_filter`, `mat.stages[1].texcoord_index`, `prims`, `tex0`, `tex0.form`, `tex0.h`, `tex0.hash`, `tex0.w`, `tex1`, `tex1.form`, `tex1.h`, `tex1.hash`, `tex1.w`, `texm0`, `texm1`, `verts` |
| F25 | 1 | 36 | `3d draws`, `layout`, `mat.blend`, `mat.blend.dst`, `mat.blend.src`, `mat.cull`, `mat.depth.write`, `mat.lighting.ambient`, `mat.lighting.diffuse_source`, `mat.lighting.on`, `mat.stages[0].address_u`, `mat.stages[0].address_v`, `mat.stages[0].alpha_op`, `mat.stages[0].color_op`, `mat.stages[0].texcoord_index`, `mat.stages[1].address_u`, `mat.stages[1].address_v`, `mat.stages[1].alpha_op`, `mat.stages[1].color_op`, `mat.stages[1].mip_filter`, `mat.stages[1].texcoord_index`, `prims`, `tex0`, `tex0.form`, `tex0.h`, `tex0.hash`, `tex0.w`, `tex1`, `tex1.form`, `tex1.h`, `tex1.hash`, `tex1.w`, `texm0`, `texm1`, `texm1.src`, `verts` |
| F26 | 2 | 37 | `2d draws`, `layout`, `mat.alpha_test`, `mat.blend`, `mat.blend.dst`, `mat.blend.src`, `mat.cull`, `mat.depth.func`, `mat.depth.write`, `mat.lighting.on`, `mat.stages[0].address_u`, `mat.stages[0].address_v`, `mat.stages[0].alpha_arg2`, `mat.stages[0].alpha_op`, `mat.stages[0].color_arg2`, `mat.stages[0].color_op`, `mat.stages[0].mip_filter`, `mat.stages[1].address_u`, `mat.stages[1].address_v`, `mat.stages[1].alpha_op`, `mat.stages[1].color_op`, `mat.stages[1].mip_filter`, `mat.stages[1].texcoord_index`, `prims`, `tex0`, `tex0.form`, `tex0.h`, `tex0.hash`, `tex0.w`, `tex1`, `tex1.form`, `tex1.h`, `tex1.hash`, `tex1.w`, `texm0`, `texm1`, `verts` |
| F27 | 2 | 37 | `3d draws`, `layout`, `mat.blend`, `mat.blend.dst`, `mat.blend.src`, `mat.cull`, `mat.depth.write`, `mat.lighting.ambient`, `mat.lighting.diffuse_source`, `mat.lighting.on`, `mat.stages[0].address_u`, `mat.stages[0].address_v`, `mat.stages[0].alpha_arg2`, `mat.stages[0].alpha_op`, `mat.stages[0].color_arg2`, `mat.stages[0].color_op`, `mat.stages[0].texcoord_index`, `mat.stages[1].address_u`, `mat.stages[1].address_v`, `mat.stages[1].alpha_op`, `mat.stages[1].color_op`, `mat.stages[1].texcoord_index`, `prims`, `tex0`, `tex0.form`, `tex0.h`, `tex0.hash`, `tex0.w`, `tex1`, `tex1.form`, `tex1.h`, `tex1.hash`, `tex1.w`, `texm0`, `texm1`, `texm1.src`, `verts` |
| F28 | 1 | 42 | `2d draws`, `3d draws`, `layout`, `mat.alpha_test`, `mat.blend`, `mat.blend.dst`, `mat.blend.src`, `mat.cull`, `mat.depth.func`, `mat.depth.write`, `mat.lighting.ambient`, `mat.lighting.diffuse_source`, `mat.lighting.on`, `mat.stages[0].address_u`, `mat.stages[0].address_v`, `mat.stages[0].alpha_arg2`, `mat.stages[0].alpha_op`, `mat.stages[0].color_arg2`, `mat.stages[0].color_op`, `mat.stages[0].texcoord_index`, `mat.stages[1].address_u`, `mat.stages[1].address_v`, `mat.stages[1].alpha_op`, `mat.stages[1].color_op`, `mat.stages[1].mip_filter`, `mat.stages[1].texcoord_index`, `prims`, `tex0`, `tex0.form`, `tex0.h`, `tex0.hash`, `tex0.w`, `tex1`, `tex1.form`, `tex1.h`, `tex1.hash`, `tex1.w`, `texm0`, `texm0.src`, `texm1`, `texm1.src`, `verts` |
