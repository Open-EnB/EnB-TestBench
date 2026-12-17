# Moving the bug ledger to GitHub issues (2026-12-16)

**Approved by the user and filed, 2026-12-16:** the EnB issues as `Open-EnB/EnB` #694 to #717, the TestBench issues
as `Open-EnB/EnB-TestBench` #19 to #23. The proposal follows as it was approved.

The test plan's bug ledger (B-01 to B-43, test-plan.md section 5 up to bc8eb9d) moves to GitHub issues: the
reconstruction's bugs to `Open-EnB/EnB`, the test bed's to `Open-EnB/EnB-TestBench` (test-plan.md section 5 has the
policy). Nothing here is filed yet: the coordinator files it after the user approves.

Section 1 reviews every entry for a conclusion resting on a wrong assumption of the old test method. Section 2 lists
the labels to create. Sections 3 and 4 are the issues, ready to file. Section 5 lists what is not filed, and why.

## 1. The review

The old method's wrong assumptions (test-plan.md section 2.6): real-clock timing and frame jitter taken for noise; a
stored run compared with a spread that included itself (fixed in 27b2029); antprox placing inputs alike (B-31); Net-7's
state and timing taken as fixed; spread-based RETAIL-UNSTABLE verdicts that were the harness's (LATE steps, texture
pointers in the draws-stable signature, WWAudio's release thread on real time, Miles' sleep); heap-garbage bytes taken
for behaviour; proxies older than their fixes.

Verdicts: **valid** (the conclusion stands on bytes, the client's code, a deterministic observation, or a person's
report, independent of those assumptions); **re-check** (it rests partly on real-clock or spread evidence: repeat under
`--det`); **artifact** (the observed effect was likely the old method's).

| B | Where | Conclusion | Verdict | Reason | Disposition |
|---|---|---|---|---|---|
| B-01 | camctrl_pland 0x794A90 | fixed; exercised by `sp_land_cam7` on a changed Net-7, retail and ours PASS | valid | the fix is from the client's bytes (L1); the exercise ran on Net-7's real clock | done; re-exercise under `--det` in TB-4 |
| B-02 | camctrl_takeoff 0x796920, 0x796440 | fixed; unreachable in play | valid | the cockpit disables the warp button in view mode 1 (0x5821C0, at 0x582540), read from the code | dropped |
| B-03 | galaxy_map_render 0x7AC130 | fixed; `sp_starmap` same as retail's stored runs | re-check | the fix is L1, but the exercise leaned on the spread (galaxy_zoom_in RETAIL-UNSTABLE) | done; TB-4 |
| B-04 | ui_shipcust 0x622180 | fixed; the four tutorial lines in order, ours 2 / 2, retail 4 / 4 | valid | the order of four voice lines does not depend on frame jitter | done |
| B-05 | ui_manu 0x5B2480 | fixed; shots equal; audio RETAIL-UNSTABLE | re-check | the shots cannot show the call; the audio residue is the hangar's random picks on the real clock (soundlib's weighted pick), which repeat under the virtual clock | done; TB-4 |
| B-06 | inv_transaction 0x690D20 | fixed; no message sent while the query is open, the next swaps go out | valid | a message-level observation, not timing | done |
| B-07 | the user's nine gaps | six fixed, one working, two the server's | valid | reported by a person playing, each proven live | done (the scenarios move to the test server in phase 8) |
| B-08 | the live station set | retail failures were the test state | artifact | Net-7's database drifted between runs (avatar 6's cargo); the client was never at fault | dropped |
| B-09 | ui_talkt | crash on talking to a vendor, fixed | valid | a crash, deterministic | done |
| B-10 | ui_ptmis / ptnew / ptppl | fixed; never built in retail | valid | ui_pterm 0x5DDCA0 has no caller | dropped |
| B-11 | ui_chat_panel 0x56DEE0 | fixed, not exercised | valid | L1 (callback type descriptors) | EnB-1 |
| B-12 | StarmapDataClass::Create_Mesh 0x7BEF50 | fixed; texture lifetimes equal at every shot | valid | texture counts at each shot equal on every retail run and ours: not a spread verdict | done |
| B-13 | 0x466B20 | fixed; retail's 193 draws in retail's order | valid | an exact draw-order match | done |
| B-14 | Random Appearance 0x557290 | fixed; the stored character equal to retail's in 2 / 2 runs | re-check | retail itself drew another body in 1 of 5 runs: the generator on the real clock; under `--det` it repeats and the check becomes exact | done; TB-4 |
| B-15 | Talk tree 0x64BCA0 | fixed; `sb_talk` "every difference retail's noise or timing" | re-check | a spread verdict | done; TB-4 |
| B-16 | ui_mount 0x5C77A0 | fixed, not exercised | valid | L1 | EnB-2 |
| B-17 | /resetship 0x74ABC0 | fixed; the box's text equal | valid | a string in a shot | done |
| B-18 | short strings (several) | fixed, not exercised | valid | L1 literal scan | EnB-3 |
| B-19 | packed constants (several) | fixed, not exercised | valid | L1 | EnB-4 |
| B-20 | FontSys::Update_Text 0x6D64C0 | fixed, not exercised | valid | L1 (FPU order) | EnB-5 |
| B-21 | SClient 0x749ED0 | fixed; `/gen hi` byte for byte retail's | valid | byte-exact messages | done |
| B-22 | ShipEquipPipClass 0x542A10 | fixed, not exercised | valid | L1; a last-bit difference the exact draw log can now show | EnB-6 |
| B-23 | 0x7D4E30 Add_Param | kept: retail's own | valid | read from the client's code | EnB-F1 |
| B-24 | UIComboBoxClass 0x5789E0 | fixed; no visible effect with the game's callers | valid | L1; no oracle can show it | dropped (closed on L1) |
| B-25 | RegistrationPages 0xB85F08 | fixed; no visible effect | valid | L1; state 0x18 returns first | dropped (closed on L1) |
| B-26 | CameraController02 0x7987F0, 0x7981B0 | fixed, not exercised | valid | L1; last bits of the camera, which the exact draw log's views can now show | EnB-7 |
| B-27 | ui_friends 0x58FBA0 | fixed; a lifetime, no visible effect | valid | L1 | dropped (closed on L1) |
| B-28 | ui_line_display `$E338` / `$E350` | open: the delta types' IDs in another order | valid | static; under the memory-layout rule (client-exact matches retail's memory too) it is a live deviation | EnB-8 |
| B-29 | LandClass 0x46F120 | fixed; no index flips in the shipped data | valid | the .pld tables are the client's own output, compared table by table | done |
| B-30 | LandClass 0x4733C0 | kept: retail reads two unwritten heap bytes | valid | the mechanism is read from the code; the varying cells are genuine heap garbage in retail, not the harness's | EnB-F2 |
| B-31 | the warp's start | not ours: antprox's input placement | artifact | antprox placed ours by the wire's estimate (D322 fixed it); no client code involved | dropped; SP-13 measured again on the test server |
| B-32 | 0x56B700 | fixed; the rejoin requests byte for byte retail's | valid | byte-exact messages | done |
| B-33 | 0x5908B0 | kept: friends sorted with `strcoll` | valid | read from the code | EnB-F3 |
| B-34 | 0x493620 | kept: an unused allocation | valid | read from the code | EnB-F4 |
| B-35 | CordMgr::Pump_Connections 0x858A60 | kept: use after free | valid | confirmed against client.exe's bytes | EnB-F5 |
| B-36 | CordMgr::Pump 0x857F20 | kept: port logged unswapped | valid | bytes | EnB-F6 |
| B-37 | CordMgr::Cancel_Connect 0x8595B0 | kept: a dangling pending pointer | valid | bytes | EnB-F7 |
| B-38 | CordCon::pump 0x853560 | kept: the Ready_ search steps wrong | valid | bytes | EnB-F8 |
| B-39 | CordStatsClass 0x85BF30-0x85C560 | kept: shared statics, the day test | valid | bytes | EnB-F9 |
| B-40 | CordMgr::Process_CORD_Packet 0x85A000 | kept: an 8-byte key for one `%d` | valid | bytes | EnB-F10 |
| B-41 | ParticleBufferClass 0x95D8E0 / 0x95DA60 | kept: stale particle quads tint a shot; frequencies 1 / 8, 0 / 8, 0 / 11 | re-check | the mechanism was read from the code, not traced; the frequencies were real-clock (the LOD path and WWAudio's release thread, now under the release barrier), and client-exact's particle-batch difference (EnB-11) may touch the same buffers | EnB-F11 |
| B-42 | the secret decal list | kept: decal 1000 crashes every client | valid | a deterministic crash, retail included | EnB-F12 |
| B-43 | JPEGWriterClass::Write 0x9E3870 | fixed, not exercised | valid | L1 (behaviour audit) | EnB-9 |

**Totals.** Valid 36, re-check 5 (B-03, B-05, B-14, B-15, B-41), artifact 2 (B-08, B-31). Filed: 8 open `needs-case`
and 1 open bug from the ledger, 3 new open bugs (EnB-10 to EnB-12; EnB-12 closed since), 12 `faithful` (filed closed), 5 TestBench issues.
Not filed: 15 done (fixed and exercised; 5 of them re-exercised under TB-4), 7 dropped.

Open differences that were not ledger rows, reviewed the same way:

| Item | Verdict | Disposition |
|---|---|---|
| client-exact's LOGIN byte 128 (a stack pointer to the UDP buffer at another address) | valid: exact under `--det`, attributed to `.bss` layout | EnB-10 |
| client-exact's particle batch (315 against 246 triangles at play1's frame 3345, 266 against 211 from 4432) and the texture-matrix ulps it brings | valid, fixed: EnB 65dfe63d1 (PR #693) | EnB-11 (closed) |
| client-exact's GLOBAL_CREATE_CHARACTER bytes 528-538 (padding no client writes) | not a client-exact difference: retail's vary too | EnB-12 (closed as not planned) |
| UI-02's `code_back`: the narrator's head on the one-stage link | the one-stage link is no test target (D326); client-exact matches retail | dropped |
| AU-01's `sb_manufacture_make` hangar ambience | artifact: soundlib's random picks on the real clock | dropped; compared again when the scenario moves to the test server |
| SP-11's earlier ours / retail gap (CS4) | artifact: Net-7's mob death distance; gone in 50 runs | dropped |
| `sb_jobs_accept` failing on boards without an Explore job | the server's random board | dropped; `sb_jobs_fixed` and the test server's scripted board |

## 2. Labels to create

`Open-EnB/EnB` has GitHub's defaults plus `needs-vc6`, `no-vc6`, `claim`, `claim-expired`. Add:

| Label | Colour | Meaning |
|---|---|---|
| `behaviour` | `#D93F0B` | the client behaves unlike retail (found by a test or an audit) |
| `client-exact` | `#5319E7` | the exact image's layout, link or data differs from retail's |
| `faithful` | `#C5DEF5` | retail's own bug, kept by the reconstruction on purpose; a port decides |
| `needs-case` | `#FBCA04` | fixed or known, but no case reaches it yet |

`Open-EnB/EnB-TestBench` has GitHub's defaults. Add `test-bed` (`#0E8A16`, a harness, test-server or store bug), `det`
(`#1D76DB`, a determinism leak: a run that is not exact) and `needs-case` (as above).

## 3. Issues for Open-EnB/EnB

Each body ends with: `Migrated from EnB-TestBench docs/test-plan.md's ledger (B-xx), bc8eb9d.` (left out below).

### Open

**EnB-1. B-11: the chat panel's back-gadget callbacks (0x56DEE0) are not exercised**
Labels: `bug`, `behaviour`, `needs-case`
- What: dragging a chat-panel window by its back never laid out the option-font sliders; the callbacks were typed
  DestroyGadgetEvent where the client's are MovableUIBackGadget(Moved).
- Evidence: L1 audit of callback type descriptors, 2026-11-25.
- Status: fixed in the reconstruction (2026-11-25); no run reaches it.
- Case: UI-08 with a new step: drag the chat panel by its back, shot after; under `--det` against retail's shot and
  draw log.

**EnB-2. B-16: ui_mount's matrix initialisers (0x5C77A0) are not exercised**
Labels: `bug`, `behaviour`, `needs-case`
- What: two undefined externs are Matrix3D::Identity 0xBF9330 and RotateZ90 0xBF92D0, in the initialisers' order.
- Evidence: functional entry reading, 2026-11-25.
- Status: fixed; not exercised.
- Case: a new case opening the mount window in each view; the draw log's world matrices exact under `--det`.

**EnB-3. B-18: short strings where the client passes " " or "?" are not exercised**
Labels: `bug`, `behaviour`, `needs-case`
- What: `""` where the client passes `" "` (0xB6E948) or `"?"`: the chat font label 0x56C7E0, ChatFontSys 0x67E670,
  trade texts 0x68FE10 / 0x6902E0, ephemeral-line ini defaults 0x5A4B50 / 0x5A5DA0, starbase light labels 0x6474C0, a
  nameless skill 0x817070, "Dest: ?" 0x7C91A0.
- Evidence: L1 literal scan, 2026-11-25.
- Status: fixed; not exercised.
- Case: UI-08 (font label), UI-03 (light labels), UI-07 (nameless skill), SP-05 ("Dest: ?"); a new case for the
  ephemeral-line defaults; shots exact under `--det`.

**EnB-4. B-19: constants as packed bytes (land vertex colours, tolerances) are not exercised**
Labels: `bug`, `behaviour`, `needs-case`
- What: Get_Vertex_Color 0x470EF0 and its 27 copies in 0x470F80 (1/255 as 0x3B808080), 0x473780 / 0x473BC0
  (0.7071068f), float-widened tolerances in fp_tt 0x449540 / 0x449EA0, 0x447E20, ui_mount, 0x8494C0, the exact double
  in ship_pip 0x80CE10: last-bit differences in land vertex colours and some tolerances.
- Evidence: L1 (relocation targets and constants), 2026-11-25.
- Status: fixed; not exercised.
- Case: `sp_land` on the test server with a draw dump of the surface (vertex colours) against retail's, exact.

**EnB-5. B-20: FontSys::Update_Text's line height (0x6D64C0) is not exercised**
Labels: `bug`, `behaviour`, `needs-case`
- What: the line height was ((float)U * Scale) * 480 / H where the client computes (Scale * 480) * U / H (0x6D664D);
  under D3D8's single-precision FPU a scaled font's line could round a pixel off.
- Evidence: Opus round and behaudit's FPU check, 2026-11-25.
- Status: fixed; not exercised.
- Case: UI-10: a font with Scale != 1, several lines, shot exact against retail under `--det`.

**EnB-6. B-22: ShipEquipPipClass's orbit camera (0x542A10) is not exercised**
Labels: `bug`, `behaviour`, `needs-case`
- What: the six Translate rows summed (m2z + m1y) + m0x where the client sums (m0x + m2z) + m1y: a last-bit rounding
  of the pip's camera when the ship is dragged.
- Evidence: Fable round (W3DView's to_object rotation as reference), 2026-11-26.
- Status: fixed in 7afb8511d; not exercised.
- Case: UI-05 with a drag of the equipment pip; the draw log's view matrix exact under `--det` (a last-bit difference
  is now visible there).

**EnB-7. B-26: CameraController02's row order (0x7987F0, 0x7981B0) is not exercised; row 2's load order open**
Labels: `bug`, `behaviour`, `needs-case`
- What: matrix rows summed in another order: last-bit positions that could flip the nearer-candidate choice on a tie.
  0x7981B0's row 2 load order was still open (raw 4).
- Evidence: Opus round on not-exact functions, 2026-11-26.
- Status: fixed except row 2's order; not exercised.
- Case: `sp_flight`'s warp on the test server under `--det`: the warp camera's view matrix exact against retail's
  (SP-13).

**EnB-8. B-28: ui_line_display's delta type IDs are assigned in another order**
Labels: `bug`, `client-exact`
- What: the initialisers `$E338` 0x5AA540 and `$E350` 0x5AADA0 take UnknownGlobal IDs from one counter (0xBE3B44)
  in another order than the client's (DeltaTemplateClass<int>, <SkillLevelAvailable>, <bool> rotated;
  DeltaItemArrayClass too). The IDs are compared for equality only, so no visible effect is expected, but the values
  in memory differ from retail's.
- Evidence: behaudit (ledger fallback), 2026-11-26.
- Status: open on 2026-11-26; check whether a later landing fixed it.
- Case: none possible above L1 unless the state hook (C15) reads the IDs.

**EnB-9. B-43: JPEGWriterClass::Write (0x9E3870) opens through the wrong file factory; not exercised**
Labels: `bug`, `behaviour`, `needs-case`
- What: the JPEG the client writes was opened through `_TheWritingFileFactory`; retail opens it through
  `_TheFileFactory` (0xBC77DC), so ours could write it elsewhere or not at all.
- Evidence: EnB behaviour audit, run/2026-12-16.
- Status: fixed on run/2026-12-16; not exercised.
- Case: a client action that writes a JPEG (a screenshot key, if the client has one): the file's place and bytes
  against retail's (the output-files diff, C4).

**EnB-10. client-exact: LOGIN byte 128 differs from retail's (`.bss` layout)**
Labels: `bug`, `client-exact`
- What: byte 128 of the sector LOGIN is part of a pointer left on the stack, to the UDP message buffer, which sits at
  another address in client-exact (0xBE9688 against retail's 0xBE96B8 after the first fixes; 0x30 left).
- Evidence: `--det` runs on the test server; every LOGIN of ours differs there, retail's runs equal (test-server.md
  section 10); the stack slot traced to udpconn.obj's `.bss` order.
- Status: udpconn's order and about 175 of 216 objects' `.bss` fixed on run/2026-12-16; paused (the user: client-exact
  matches retail's memory layout too).
- Case: the default set's play1, play1_windows and play6, and `ts_*`, under `--det` against retail: LOGIN equal.

**EnB-11. client-exact: one particle batch draws more triangles than retail's (play1, frames 3345 and 4432 on)**
Labels: `bug`, `client-exact`
- What: one particle batch draws 315 triangles against retail's 246 at play1's frame 3345, and 266 against 211 from
  4432 on; then the LOD optimizer's TotalCost rises by 69 and an HLod drops a level; texture-matrix ulps (1-3 pixels)
  follow in play1, play1_windows and play6.
- Evidence: TestBench's draw trace and LOD trace (PRs #8, #11) under `--det`; the same in every run of ours, retail
  runs equal; client-exact equal to retail statically (every float constant and table); EA retail equals Net-7 retail
  there.
- Status: fixed in EnB 65dfe63d1 (PR #693). Cause: CameraClass's two FOV getters had their names swapped in the
  source (0x945970 reads the view plane's width, 0x945990 its height, as EA's camera.cpp orders them); 9 app calls got the
  other angle, DebrisFieldClass::Render set MinDist from 73.7 degrees instead of 90 at frame 976 (8.833 against 9.819), and
  its LOD cost followed. The masked byte match had accepted either body at either address. Rerun 2026-12-16: play1,
  play1_windows and play6 equal to retail in every shot, draw log and audio item. File it closed, as completed.
- Case: play1 under `--det` with `D3D8SHOT_DRAWTRACE` over frames 3300-3350 and 4400-4450; the draw logs exact.

**EnB-12. client-exact: GLOBAL_CREATE_CHARACTER bytes 528-538 differ from retail's** (EnB #705)
Labels: `bug`, `client-exact`
- What: bytes 528-538 are padding no client writes; ours and retail's hold different leftovers.
- Evidence: `ts_charcreate` under `--det` (test-server.md section 10).
- Status: closed as not planned, 2026-12-16. The premise was wrong: retail's bytes are not equal run to run (ten
  `--det` runs: five zero, five with leftovers, no two alike). The padding (512-538) is masked for both clients
  (`pktmask.py`, TestBench 813bf15); client-exact's `ts_charcreate` differs from the stored retail runs in LOGIN byte
  128 alone (EnB-10).
- Case: `ts_charcreate` under `--det`.

### Faithful (filed closed as "not planned")

Each records a bug of retail's own that the reconstruction keeps on purpose, so a port can decide. Labels: `bug`,
`faithful`.

**EnB-F1. B-23: SubsRequestClass's Add_Param (0x7D4E30) reads the string's refcount byte**
- What: `Add_Param` reads `*Query.rend()`, the VC6 string's refcount byte `_Ptr[-1]`, for an empty first parameter.
  (0x81AEB0's guild sort is `strcoll` on the narrow names, an ordinary compare: an earlier `wcscoll` reading rested on
  a wrong symbol name.)
- Evidence: Fable / Opus rounds (B10, B13), 2026-11-26; coordinator calls c14, c26.
- A fork: fix on purpose. Cases: UI-12 (the request byte for byte), UI-13 (the guild order).

**EnB-F2. B-30: LandClass's +x horizon scan (0x4733C0) reads two unwritten heap bytes**
- What: the scan's first sample at x = i + 1 is unmasked; at the last column of rows 254 and 255 it reads
  heights[Count], the buffer's tail that nothing writes (Load_PGM 0x4637C0 allocates Count * 2 + 0x3E). Six edge cells'
  horizon and sky colours (+0x1EC..+0x1F8) take heap garbage: a terrain vertex at a map's wrap seam differs from one
  first load to the next.
- Evidence: CS9's SP-12 captures; A11 from client.exe's code, 2026-11-26.
- A fork: zero the buffer's tail (heights[Count] = 0 gives the floor of retail's values and keeps every other cell).
  A 64-bit port must align with `uintptr_t` (Load_PGM casts the pointer to unsigned int); a buffer of exactly Count
  makes the read a true out-of-bounds one. Case: SP-12 (`pldcheck.py`, the six cells left out).

**EnB-F3. B-33: the friends list sorts narrow names with strcoll (0x5908B0)**
- Evidence: B27, 2026-11-27 (`_wcscoll` for 0xA297A7 was a wrong name). A fork: a locale-aware compare.
- Case: needs one: a friends list with names of odd and even length, the order against retail's.

**EnB-F4. B-34: Setup_Static_Directional_Shadow (0x493620) leaks a SpecialRenderInfoClass**
- Evidence: B32, 2026-11-27. A fork: drop the allocation. Case: none (a long-session memory case would show it).

**EnB-F5. B-35: CordMgr::Pump_Connections (0x858A60) reads a deleted connection**
- What: a timed-out pending connection becomes a CordCon and its CordConnectingClass is deleted, then `c->State` is
  read without a `continue` (0x858C38 after the delete at 0x858BD3).
- Evidence: udpn review, confirmed against client.exe's bytes, 2026-12-04. A fork: `continue` after the delete. A port
  under AddressSanitizer will report it. Case: a connect that times out while pending, under a debug allocator.

**EnB-F6. B-36: CordMgr::Pump (0x857F20) logs the port in network order**
- Evidence: as EnB-F5 (0x85825F-0x85827C). A fork: `ntohs`. Log text only.

**EnB-F7. B-37: CordMgr::Cancel_Connect (0x8595B0) leaves a dangling pointer in Pending_**
- Evidence: as EnB-F5. A fork: remove the element. A port under AddressSanitizer will report it. Case: cancel a connect
  during the handshake.

**EnB-F8. B-38: CordCon::pump (0x853560) steps the Ready_ search by the wrong index**
- Evidence: as EnB-F5 (`[esp+0x60]` at 0x853881). A fork: `r++`. Case: a closed channel with queued receive data and
  another channel ahead of it in Ready_.

**EnB-F9. B-39: CordStatsClass keeps per-round state in shared statics and tests the day's milliseconds**
- What: five function-local statics (0xBB1DB4, 0xBB1DB8, 0xBB1DBC, 0xBF411C, 0xBF4120) shared by every CordCon;
  Allow's window test is `getMsec() >= 1000` (0x85C479), the milliseconds into the day.
- Evidence: as EnB-F5. A fork: per-instance fields, `getDay()` in the test. Case: two simultaneous connections.

**EnB-F10. B-40: CordMgr::Process_CORD_Packet (0x85A000) logs an 8-byte key with one `%d`**
- Evidence: as EnB-F5 (0x85A11B). A fork: `%I64d`. Log text only.

**EnB-F11. B-41: ParticleBufferClass draws stale particles at the lowest LOD**
- What: at DecimationThreshold 2 (LodCount 3 for a 3-particle emitter) Render 0x95D8E0 skips
  Update_Visual_Particle_State while Generate_APT 0x95DA60 still draws the three particles: stale heap sizes and
  colours, now and then a quad of 1e21-1e29 that tints the screen. EA's ww3d2 part_buf.cpp, the same in Renegade and
  Generals.
- Evidence: `_play3`'s play3_s2_p120 (`dumpquads.py`), 2026-12-14; retail draws it too. The mechanism was read from the
  code, not traced. The tint frequencies (one-stage link 1 of 8, client-exact 0 of 8, retail 0 of 11) were measured on
  the real clock and are to be measured again under `--det`; check it against EnB-11 (the same particle buffers).
- A fork: update the visual state at every LOD. Case: `_play3_dump` under `--det` on the test server's playback.

**EnB-F12. B-42: a ship with decal 1000 crashes the client**
- What: the secret decal list (Get_Decal_Material, retail +0x165 = 0x75CC75) is loaded from section Decal0000, but the
  shipped file's only section is Decal0124, so the list stays empty and the bounds check lets index 0 through.
- Evidence: `ui_chardecal_secret`, 2026-12-14: retail, client-exact and the one-stage link crash alike.
- A fork: load the list from the file's own section, or check the empty list. Case: `ui_chardecal_secret` (FAIL
  expected).

## 4. Issues for Open-EnB/EnB-TestBench

**TB-1. One loader-barrier timeout in one run of client-exact per mode**
Labels: `bug`, `det`
- What: in the parallel proof (2026-12-16) one run of ours per mode (serial and parallel) had a loader-barrier
  timeout; the run still compared SAME. A timeout is a leak of real time (C-BGW-5).
- Evidence: test-server.md section 11 (the health rows of the default set at N=1 and N=4).
- Case: the default set under `detrun --parallel 4`, ours x4; `run_health` must read 0 timeouts.

**TB-2. `detrun --parallel` does not keep creator-avatar scenarios exclusive**
Labels: `bug`, `test-bed`
- What: a scenario with a `creator-avatar:` header writes the Creator's `Avatar<N>.dat` in Common AppData, one file
  for the machine, so two such clients at once read each other's. test-server.md section 11 says these runs stay
  exclusive, but nothing in `detrun.py` or `e2e.py` enforces it.
- Evidence: test-server.md section 11 ("Not separable"); `e2e.py`'s `creator-avatar` step.
- Fix: run a scenario with `creator-avatar:` under the exclusive hold, or refuse it in a slot.
- Case: `ui_charcreator` in two slots at once.

**TB-3. Runs do not record or check every proxy's build**
Labels: `bug`, `test-bed`
- What: a battery on 2026-12-16 ran with an mss32log and a d3d8shot older than their fixes. The manifest records
  `d3d8.dll`'s SHA-256 only; mss32log's and the test server's builds are not recorded, and nothing checks that a build
  is current with the harness commit.
- Evidence: the coordinator's log of 2026-12-16 (builder jitter's finding).
- Fix: record every proxy's and the test server's build (and the source commit) in the manifest and in detrun's run
  folder; refuse a build older than its sources (gate G1).

**TB-4. Re-exercise under `--det` the fixes whose exercise rested on the old method**
Labels: `needs-case`
- What: these fixes were exercised on the real clock, on Net-7 or against the stored spread: B-01 (`sp_land_cam7`, a
  changed Net-7), B-03 (`sp_starmap`), B-05 (`_sb_manufacture_exit`), B-14 (`ui_charcreate`'s stored character), B-15
  (`sb_talk`).
- Case: each scenario once it runs on the test server (phase 8): retail's control exact, then client-exact. Close each
  item when its exact comparison reads SAME, or file the difference in EnB.

**TB-5. play6 run alone parts at the login by 24 frames**
Labels: `bug`, `det`
- What: two runs of play6 alone differed by 24 frames from the login (one run had an 899 ms main-thread sleep at
  frame 976); not attributed. Later serial and parallel batteries read play6 SAME, so it may be gone with the release
  barrier.
- Case: play6 alone, retail x5 under `--det`; close if all equal.

## 5. Not filed

**Done** (fixed and exercised; the record stays in git history at bc8eb9d): B-04, B-06, B-07, B-09, B-12, B-13,
B-17, B-21, B-29, B-32; and B-01, B-03, B-05, B-14, B-15, whose re-exercise is TB-4.

**Dropped:**

| Item | Why |
|---|---|
| B-02 | unreachable in retail (the cockpit disables the warp button in view mode 1); no case possible |
| B-08 | not a client bug: Net-7's database drifted; database restores and then the test server removed the cause |
| B-10 | unreachable: the petition terminal is never built |
| B-24, B-25, B-27 | fixed; no visible, message, state or bit-level effect any oracle can show; closed on their L1 evidence |
| B-31 | not ours: antprox's input placement (D322); SP-13 is measured again on the test server |
| UI-02's `code_back` on the one-stage link | not a test target (D326); client-exact matches retail |
| AU-01's `sb_manufacture_make` ambience | real-clock random picks; compared again when the scenario moves |
| SP-11's earlier gap, `sb_jobs_accept`'s board | Net-7's randomness, now scripted |
| Last-digit floats in serial runs (play1 texm, quit_menu view) | attributed to WWAudio's release thread and gone with the release barrier |
| The unattributed explorer-parented client of 11:40:48 | the compatibility assistant is off and the relaunch guard is in; no recurrence |
| A free Present in the last 60 frames before a `wait-since` target | none in any scenario; a limitation noted in the status doc |
| The space runs' large `messages.log` | the old store is replaced scenario by scenario under `--det` |
| The seven scenario steps matching failed probes | harness work listed in the contract (appendix C 5), not a bug |
