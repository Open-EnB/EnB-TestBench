# The test server (test-plan §11, phase 3S)

The unmodified retail client (or ours) logs in to a server of this project and shows character select with the
characters a test scripted: no antprox, no Net-7, no file, registry or hosts change. This page records what the
client needs for that (part 1, 2026-12-15/16), the choices made, and how the pieces are run.

Pieces: `tools/testserver/` (the server, C++20 on EnB-Next's libraries, the submodule
`tools/testserver/external/EnB-Next`), `tools/harness/detnet.c` (the in-process redirect, part of the d3d8shot
proxy), `tools/testserver/run.py` and `e2e.py --testserver SCENARIO` (the server and a client together).

## 1. How the harness starts the client today (antprox)

`clientrun.start_antprox` (tools/harness/clientrun.py) runs antprox (`antprox-rs.exe`, live with Net-7, or
`/REPLAY` with antreplay) with `/CLIENT:<instance>\release\client.exe` and the client's arguments as
`/CLIENTOP:X` (antprox adds the `-`). antprox then (AntaresProxy-Rust `crates/antprox/src`):

- **Picks a loopback address of its own**: the first of 127.0.0.2 .. 127.0.0.254 where every one of its listeners
  binds (`core/loopback.rs:9-26`, `net7/session/startup.rs:181-251`; 127.0.0.1 is never picked; `/BIND:` forces
  one). Listeners: the global (login) server on TCP `[GlobalServer_Client] Port` (3805), the master on
  `[MasterServer] Port` (3801, EA-UDP), a sector port the OS picks. Several antprox (and their clients) so run side
  by side; a start lock (`%TEMP%\enb-antprox-start.lock`, clientrun.py) keeps two from picking at once.
- **Writes the client's ini files** (only with `/SERVER:<host>`, `win/setup.rs:9-75`): `auth.ini [General]`
  `AAIUrl=<host>`, `LKeyUrl=https://<host>/misc/touchsession.jsp?lkey=%s`; `rg_regdata.ini [Connection]`
  `regserverurl`; `network.ini` `Name=<host>` in 11 sections. The registry value
  `HKLM\SOFTWARE\Westwood Studios\Earth and Beyond\Registration\Registered=1` (32-bit view; already 1 on this
  machine, read 2026-12-15).
- **Starts the client suspended** (`win/process.rs:345-399`: `CREATE_SUSPENDED`, a kill-on-close job, the exe's
  folder as working directory, no DLL injection) with `client.exe -PROTOCOL UDP -SERVER_ADDR <bind> -GLOBAL_ADDR
  <bind> -<CLIENTOP>...` (`win/launch.rs:30-61`).
- **Writes client memory** (only for the one build it knows, SHA-256 249f8524, checked byte by byte first):
  - the mutex name `enb_mutex_lock` at 0xB70418 (4 bytes, so several clients run; clientrun does the same to an
    instance's copy of ours on disk);
  - Net-7's manifest (`data/net7.patches.json`): a store for memory-read positions (0xB6E5A8, caves at 0x888278,
    0x98F0E5, 0x767009, 0x582EF9 / 0x582D3B), TCP-mode lag and game-id fixes (0x7379E2, 0x733620, never applied by
    default), Net-7 content (the Scout / Privateer / Seeker class names and flags 0xBF2820, 0xB7DBFC..0xB7DC98;
    Net-7's tattoos 10 and up, 0x785B83 / 0x785B2B / 0x4BED61 / 0x4BEE79). **All Net-7-only**: none touches
    networking, a server speaking the client's own protocol needs none of them;
  - the core manifest, off by default (`/PATCHES:`): cursor confinement 0x431C5C, the Rules of Conduct box
    0x526E8A, the splash delay 0x5272AC, the render size 0x924249 / 0x92425D, fast-login caves. Conveniences only;
  - **authlogin.dll** (3.3.0.6), only when its account server is not HTTPS on 443 (`/AUTHPORT:`, `/AUTHHTTP`;
    antreplay's case): the `INTERNET_FLAG_SECURE` byte at base+0x8328 (0xC0 -> 0x40) and the port at base+0x82AD
    (`win/setup.rs:154-195`, `net7/patches.rs:219-255`).
- **Rewrites two login messages** on the way: the galaxy entry's master address in GLOBAL_AVATAR_LIST (0x70) to its
  bind address (Net-7 sends 127.0.0.1), and SERVER_REDIRECT (0x36)'s sector address and port; it injects a
  GLOBAL_LOGIN (0x76) before the first avatar list, which Net-7 never sends (without it the login screen's trial
  check 0x5AEA60 reads an unset creation time and crashes at 0x5AEBCE).

So the maintainer's summary holds (coordinator, 2026-12-15): **memory patches are for Net-7's features only; the
client needs none against a server speaking its own protocol.** What any server needs is: the client told the
server's address (and ports), and the account login reachable (authlogin.dll's HTTPS, see §2).

## 2. The login path, launch to character select

| # | Who | Transport | Where from | What |
|---|---|---|---|---|
| 1 | authlogin.dll (`LoginTaskClass::Fetch_EA_Ticket` 0x76A7B0) | WinINet HTTPS, port 443, flags 0x84C03000: an expired or misnamed certificate passes, an untrusted root does not | `auth.ini [General] AAIUrl` (host), `AAIBase` (path, `AuthLogin`) | `GET /AuthLogin?username=..&password=..&serviceID=..&version=..` -> `200`, `Valid=TRUE\r\nTicket=<t>\r\n` |
| 2 | client.exe login task (`Create_Connection("GlobalServer_Client")` 0x821000) | Westwood TCP, always TCP | `network.ini [GlobalServer_Client] Name, Port` (3805); `-GLOBAL_ADDR` / `-SERVER_ADDR` replace the name | RSA key exchange, RC4 both ways, then the global messages below |
| 3 | client.exe after character select | EA-UDP (CORD) with `-PROTOCOL UDP`, else TCP | the galaxy entry's address in GLOBAL_AVATAR_LIST, `[MasterServer] Port` (3801) | MASTER_JOIN (0x35) -> SERVER_REDIRECT (0x36) to a sector; not needed for character select |
| 4 | LKeyUrl (client.exe's WinINet, a full URL) | HTTP(S) | `auth.ini [General] LKeyUrl` | the session keep-alive `touchsession.jsp`, answered `Success` |

The global connection (EnB-Next `src/net/tcp_stream.*`, `src/crypto/rsa.*`; Net-7 `Net7SSL/Connection.cpp`,
`WestwoodRSA.cpp`):

1. The server sends first, in the clear: `{u32 BE length, modulus, u32 BE length, exponent}` (74 bytes for a
   512-bit modulus and e = 35). The client encrypts a random 64-bit session key (padded) to it and answers
   `{u32 BE length, number}`; the server's RSA decrypt gives the key (its low 64 bits). The client takes **any**
   key the server sends: the test server uses its own (`tools/testserver/keys/test_rsa.ini`, made by
   `make_key.py`), not EA's or Net-7's (proven 2026-12-15 by the self-test and by retail, §5).
2. Then one RC4 stream each way, both keyed with the 8 key bytes (little-endian), over frames
   `{u16 LE size counting the 4-byte header, u16 LE opcode, payload}`.

| Dir | Opcode | Message | Content |
|---|---|---|---|
| c->s | 0x0000 | VERSION_REQUEST | BE major, minor |
| s->c | 0x0001 | VERSION_RESPONSE | status (LE): 0 accepted |
| c->s | 0x006D | GLOBAL_CONNECT | the EA ticket from step 1 and "123456" (u32-prefixed C strings) |
| s->c | 0x0076 | GLOBAL_LOGIN | the account's ticket information; its creation time must be set (see §1) |
| s->c | 0x0070 | GLOBAL_AVATAR_LIST | 5 slots (`CharacterInfo` 133 bytes BE + `AvatarDescription` 241 bytes + the skeleton name; a slot of zeros is a "new character" slot), a BE galaxy count, 84-byte galaxy entries (name, id, the master's address as `a<<24|b<<16|c<<8|d` little-endian, ...) |
| c->s | 0x006E | GLOBAL_TICKET_REQUEST | BE slot (the client sends it on Enter) |
| s->c | 0x006F | GLOBAL_TICKET | BE status (0; 1000 not authorised) and the 64-byte character ticket |
| c->s | 0x0072 / 0x0071 | GLOBAL_CREATE_CHARACTER / GLOBAL_DELETE_CHARACTER | each answered with a new avatar list |

The client closes the global connection itself after the ticket; a server that closes first gets "Lost connection
to the global server". Recorded references: antprox's logs of past runs (`EnB/.work/e2e/*/antprox-logs`, e.g. a
2042-byte GLOBAL_AVATAR_LIST from Net-7, padded to two galaxies), the store's captures (`baselines/inputs/captures`:
EA-UDP only, no TCP login), antreplay's `GlobalLoginServer.cs` / `HomeCharacter.cs` (Karen, recorded in
`session_2026-10-21_111654`).

## 3. Pointing the client at the test server: in-process, from the d3d8 proxy

**Choice: hook the client's configuration reads in-process** (detnet.c, in the d3d8shot proxy, which every harness
run already puts beside the client). Not a launcher that patches memory (no patch is needed, §1), not the
command line's `-SERVER_ADDR` (it covers network.ini's names only, not auth.ini or the ports), not the ini files
on disk (antprox's way; the coordinator's direction 2026-12-15: nothing edited on disk). Why: the client's own
code and data stay as they are, the same hook serves retail and ours (it is at the import table, not at an
address), and the server's address and ports reach the client through its environment only, so any number of
client / server pairs can run at once on loopback addresses of their own.

**Where the client reads its configuration** (no `GetPrivateProfileString` import): its own `INIClass`:
`INIClass::Load(const char *)` 0x9C82E0 -> the file factory (`_TheFileFactory`, the search path `.\`,
`..\data\client\art\`, ... `..\data\client\ini\`) -> `RawFileClass::Open` 0x6841A0 -> client.exe's `CreateFileA`
import, then `ReadFile`, `GetFileSize`, `SetFilePointer`, `CloseHandle` (and `GetFileInformationByHandle`);
`INIClass::Get_String` 0x9CAEA0 / 0x9CB020 and `Get_Int` 0x9CA1C0 read the parsed values. d3d8shot's log shows each
ini opened 4 times through that import (`..\data\client\ini\network.ini`, `auth.ini`).

| File | Read by | Keys |
|---|---|---|
| network.ini | `NetworkINIClass::Get_Network_INI` 0x821B40 for `Create_Connection(server_type)` 0x821000 | `[MasterServer] Name, Port`; `[GlobalServer_Client] Name, Port`; `Name` of RegisterServer, ReporterServer, GlobalServer_Directory, GlobalServer_Register, GlobalServer_Parent, ChatServer, ChatServer_Basic, GroupServer, GuildServer (antprox's 11) |
| auth.ini | `LoginTaskClass::Fetch_EA_Ticket` 0x76A7B0 | `[General] AAIUrl` (authlogin.dll's host), `LKeyUrl` (a full URL) |

**detnet.c** (off unless `DETNET_SERVER` is set; `Detnet_Init` at the proxy's `DLL_PROCESS_ATTACH`, before WinMain):

1. client.exe's six file imports are hooked; a read-only `OPEN_EXISTING` of a file named `network.ini` or
   `auth.ini` reads the real file, replaces (or adds) the keys above with `DETNET_SERVER`, `DETNET_GLOBAL_PORT`,
   `DETNET_MASTER_PORT` and `LKeyUrl=http://<server>:<DETNET_AUTH_PORT>/misc/touchsession.jsp?lkey=%s`, and hands
   the client a handle of its own (an event: unique, closable) whose reads, size, seeks and information come from
   that text in memory. Every other handle passes through.
2. authlogin.dll's `WININET` imports: `InternetConnectA` to `DETNET_SERVER` gets `DETNET_AUTH_PORT`,
   `HttpOpenRequestA` on that connection loses `INTERNET_FLAG_SECURE`, and a failing `InternetSetOptionA` on that
   request (its certificate flags) answers TRUE. This is antreplay's authlogin byte patch done at the import table
   (no certificate to install: an untrusted root is refused by authlogin's flags, §2).
3. The registration state antprox writes to the registry (`Registered=1`): a `RegCreateKeyExA` / `RegOpenKeyExA` of
   `HKLM\...\Earth and Beyond\Registration` gets a handle of detnet's own that never reaches the registry
   (`Registered` reads 1, `Trial` 0, other values are missing, writes are dropped and logged), so a run no longer
   depends on what a past antprox run left there.
4. `<D3D8SHOT_DIR>\detnet.log` lists what it served and every redirected call.

**When detnet starts**: client.exe does not import d3d8.dll (its import table has no d3d8); the renderer loads it,
so the proxy's `DLL_PROCESS_ATTACH` runs after WinMain's first steps: `CreateMutexA("enb_mutex_lock")` (0x526E3D)
and the first `Trial` read (0x526E68) come before it. Everything the server needs is read later (the ini files at
the first connection, the registration state again at login). The mutex therefore cannot be renamed from the proxy
(antprox renames it in memory, clientrun on an instance's copy of ours). Since 2026-12-16 run.py's `start` renames it
in the instance's copy of every client it starts, retail's and the exact image's too (`Inst.own_mutex`; §10), so
several clients of any kind run against test servers side by side.

**Addresses**: the server picks its loopback address as antprox does (the first of 127.0.0.2 .. 254 where all its
listeners bind, exclusively: `SO_EXCLUSIVEADDRUSE`), writes it to its ready file, and run.py gives it to the client
as `DETNET_SERVER`. No start lock is needed: binding is the claim.

## 4. The server (`tools/testserver/`)

- C++20, CMake, MSVC (`python tools/testserver/run.py build`: Visual Studio's own cmake, x64 Release). EnB-Next is a
  submodule at `external/EnB-Next`, pinned to origin/main 3a4d906 (2026-12-15), used through its CMake targets
  `enb_net` (TcpStreamConnection), `enb_packets` (the session packets), `enb_rsa`, `enb_ini`; it opens no sockets
  and reads no clock, so the server owns both. Not edited here: a fix goes as a patch under `upstream/`.
- One thread: one `select` loop over every socket. Time is `TestClock` only (`advance(ms)`); the loop's pacing
  driver moves it by the host's elapsed time with `--pace wall`, only on the control port's `advance N` and `sync T`
  with `--pace manual`, or by the client's virtual clock with `--pace gate` (the network gate, §9).
- Listeners on its address: the account login (HTTP, 3800), the global server (TCP 3805), the master (EA-UDP:
  handshake port 3801, data port 3101), a sector (EA-UDP: 3500, data 3102), the control port (TCP 3899, lines
  answered `t=NOW`: `advance N` by N ms; `sync T` to time T, then everything already received is served and the
  EA-UDP services pumped before the answer, so the caller knows the server's replies are on the wire: the network
  gate's server half, §11 point 4, with `sync T N` and its byte counts under `--pace gate`, §9; `time`; `quit`). The two EA-UDP services (`src/cord_service.*`) run EnB-Next's `CordConnection`
  server side per client port: ACK1 / ACK2 leave from the handshake port, everything else from the data port; the
  cookies come from a counter, so every run sends the same. Each CORD message holds game packets (the TCP frame
  layout); every packet is logged, the datagrams and acks under them are not. The master answers MASTER_JOIN (0x35)
  with CLIENT_REDIRECT (0x36: the ticket's sector, the server's address, the sector port); the sector logs the
  client's LOGIN (0x02). The world (what a sector sends after LOGIN) is not served yet.
- A scenario is an INI file (`scenarios/*.ini`, read with EnB-Next's Westwood INI reader): `[Account]` (Name and
  Password: empty accepts any; the Ticket handed out), `[GlobalLogin]`, `[Galaxy]`, `[Slot0]` .. `[Slot4]` (a
  character each: CharacterInfo and AvatarDescription fields by name; no section, an empty slot). Created and
  deleted characters change the server's copy for the run.
- Its log (`--log`, `testserver.log` in a run folder) has one line per message in and out: virtual time, a running
  number, the connection, the direction, the message's name, size and decoded summary, and its payload in hex. No
  wall time and no OS-chosen value is written (the `t=` column is the TestClock's: with `--pace wall` it varies,
  compare without it).
- `run.py selftest` plays the client's whole path without the game: `testserver_selftest` (C++, EnB-Next's client
  side of both transports: the account login, the global server's key exchange, RC4 and messages to the ticket, the
  master's EA-UDP handshake and MASTER_JOIN, the sector's handshake, LOGIN, the recorded entry to START,
  LOGOFF_REQUEST) in lock-step with the server under `--pace manual` (each step of its clock is sent to the control
  port as `sync T`), twice, and compares the two server logs with their time column: SAME (jupiter_karen 682
  lines, station_karen 366 lines, 2026-12-16; logcmp masks the server's own loopback address, which a run picks).
  Its random input is fixed. `--python` runs the older `selftest.py` (the login and the global server only).

## 5. The world: a recorded sector entry

A scenario's `[World]` names a world file (`File`, under `.work/`: recorded game data stays out of git), made on
first use by `world_from_trace.py` from a recording in machine.py's recordings folder (`Capture`, decoded with
AntaresProxy's `n7trace decode`) and one of its sector connections (`Channel`). On the client's LOGIN the sector
sends the recorded server messages after the recorded LOGIN up to and with START; CLIENT_SET_TIME carries the
client's own LOGIN `time_sent` (its 4 bytes after the ticket) and the recorded server clock, so every recorded time
in what follows stays consistent; REQUEST_TIME is answered on that clock plus TestClock's milliseconds since LOGIN;
LOGOFF_REQUEST gets LOGOFF_CONFIRMATION. `scenarios/jupiter_karen.ini`: Karen's entry into Jupiter
(`session_2026-10-21_111654`, `proxy:61469#9`, 647 messages to START), the characters of `charselect_two`;
`scenarios/station_karen.ini`: her entry into the starbase Jove's Fury (sector 10701, `proxy:61469#7`, 334 messages
to START, STARBASE_SET among them; her ticket to 10701). The recorded messages name the recorded character (its
game id), so the slot's `Id` must be the recording's (Karen's 208841).

## 6. Runs (2026-12-15/16, this machine, e2e.py --testserver, the client lock)

| Scenario (e2e) | Server scenario | What it covers | Retail 249f8524 | Ours (client-exact) |
|---|---|---|---|---|
| `ts_charselect` | charselect_two | login, character select, both characters picked | PASS 6 of 6 | PASS 2 of 2 |
| `ts_charcreate` | charselect_two | an empty slot, class, avatar, ship and name pages, Play Game: GLOBAL_CREATE_CHARACTER, the new list, the ticket, the master | PASS 3 of 3 | PASS 2 of 2 |
| `ts_enter` | charselect_two | Enter: GLOBAL_TICKET, the master (EA-UDP handshake, MASTER_JOIN, CLIENT_REDIRECT), the sector's handshake and LOGIN | PASS 2 (and 1 FAIL on the old last step, fixed) | PASS 2 of 2 |
| `ts_world` | jupiter_karen | the recorded entry: the client in space at Jupiter, START_ACK back | PASS 5 of 5 | PASS 3 of 3 |
| `ts_station` | station_karen | the recorded starbase entry: the client docked in Jove's Fury, the quit menu | PASS 2 of 2 | PASS 2 of 2 |
| `ts_account` | jupiter_karen | UI-02's steps (ui_account.scn): the account menu, registration pages, every Previous out of creation, the server list, the world, Quit to Login | PASS 2 (and 1 FAIL on an opcode name, fixed) | PASS 2 of 2 |

The last pass (2026-12-16 01:00, the final binaries): all six scenarios PASS on retail and on ours.

**What differs between runs** (`logcmp.py`, the server's message logs without the time column): every
`ts_charselect` run of the night, retail and ours, is the SAME line for line (16 lines; the banner line aside, which
names the server's listeners and changed with the master and sector). From the sector's LOGIN on, retail against
retail and ours against retail differ only in values the client produces from its clock or its memory: LOGIN's
`time_sent` (bytes 64-65) and bytes 96-128 of LOGIN, the echo in CLIENT_SET_TIME, CLIENT_CHAT_REQUEST's and
REQUEST_TIME's first bytes, the server-clock answer (TestClock under `--pace wall`); GLOBAL_CREATE_CHARACTER's bytes
after the NUL in the first and last name fields (87-102: what the client's buffers held) and the created
character's appearance (avatar list bytes 754-809: the creation pages' random start). The shots differ run to run
(frame numbers at one step 23,649 to 42,145): the client's clock is the host's until builder `clock`'s layer is in.
These are the inputs §11 points 2 and 4 virtualise; the server adds none of its own.

Commands:

    python tools/testserver/run.py build
    python tools/testserver/run.py selftest
    ENB_VC6_LOCAL=1 python tools/harness/run_reference.py build        # the proxy with detnet.c
    python C:/EnBDevelopment/EnB/.work/coord/clientlock.py ID --wait 60 -- \
        python tools/harness/e2e.py --testserver charselect_two --retail --instance NAME run ts_charselect
    python tools/testserver/logcmp.py RUN_A RUN_B                      # two runs' server logs

## 7. Traps

- The ticket's character id: the client's `htonll` (0x8B4510) discards its two `htonl` results, so an int64 goes
  as two little-endian halves, high first (EnB-Next's `i64`). Net-7 writes the id big-endian at ticket+16, which the
  client reads as 0xC92F0340 for 0x40032FC9; it only echoes the ticket, so both work.
- GLOBAL_CREATE_CHARACTER's 65-byte name is the account's (`LoginTaskClass::Unknown_48` sends `Username`); the
  character's name is the avatar's first name.
- After a create the client asks for the new character's ticket by itself, about 10 s later (a live retail run: 11 s).
- The login screen's name field is disabled for a returning user: typing into it changes nothing; the account
  comes from the instance's login.ini (`admin`). The server accepts any account unless `[Account] Name` is set.
- Space never goes draws-stable (the planet turns): `wait-quiet proxy` there times out; use `alive N`.
- d3d8shot.c's note "the program imports d3d8.dll, so before its WinMain" holds for VIDTEST, not for client.exe:
  the proxy arrives with the renderer, after WinMain's mutex, its first registry reads and the terms dialog.
- clientlock.py runs `bash` as WSL's (System32), not Git Bash: hold the lock over a Python batch (`.work/batch.py`).
- EnB-Next names opcode 152 `galaxy_map_init` (n7trace: GALAXY_MAP_REQUEST).
- An EA-UDP reply goes to the address the client's datagram came from: the game binds its socket to any address,
  so replies to the server's own address with the client's port also reached it, which hid that bug until the
  self-test (bound to 127.0.0.1) did not get its ACK1.
- client.exe imports ws2_32.dll by ordinal (pefile prints names for it): an import hook by name finds no slot;
  detnet.c matches the slot's resolved address (`Dn_Slot_Of`).
- Under the frame schedule a scenario cannot end, wait quietly or shoot after the client stops presenting: after
  the sector LOGIN of a scenario without a world it loops in `SpaceClientClass::Render`'s early return (0x7446B4)
  and presents nothing, so ts_charcreate ends at that LOGIN and a gated wait anchors at the last presented frame.
- What still differs in gated retail runs comes from the client: GLOBAL_CREATE_CHARACTER's bytes after the names'
  NULs (its buffers), LOGIN bytes 96-102, and the EA-UDP handshake's length by a byte (the session key from
  `SecureRandomClass::Generate_Seed` 0x9E36E0, which mixes GetDiskFreeSpaceA, GetComputerNameA, GetUserNameA and
  time()); detnet_gate.txt's port numbers and the window handle in the input lines are the OS's.

## 8. Recorded playback (the antreplay stand-in, phase 3R)

### How `antreplay` plays a recording

`Antares.Replay` (`ReplayServer`, `HomeEntry`, `RecordingReader`, `Playback`, `SectorServer`) replaces Net-7 for
offline client tests:

- **Home world (`HomeCharacter.Karen` / `HomeEntry.Karen`):** an account login opens character select with Karen
  (`id 208841`, slot 0, Sunrise galaxy). Entering the world puts her in an empty Jupiter (`sector 1070`, no planet
  or scene objects so the renderer stabilizes and `wait-quiet proxy` passes) with 22 messages: `CLIENT_SET_TIME`
  (`751796671`), `CLIENT_TYPE`, server `AUX_DATA`, `CREATE`, `SUBPARTS`, 8-region `COLORIZATION`, `CLIENT_AVATAR`,
  `CLIENT_SHIP`, 260-byte `AVATAR_DESCRIPTION`, `DECAL`, `NAME_DECAL`, `RELATIONSHIP`,
  `ADVANCED_POSITIONAL_UPDATE`, ship `AUX_DATA`, `SERVER_PARAMETERS`, welcome + 5 command help `MESSAGE_STRING`
  packets (color 5), and `START`.
- **Recordings (`RecordingReader` / `RecordingLibrary`):** reads decoded packet traces—EA captures (`ea:*`
  channels, `ClientToServer` / `ServerToClient`) and Net-7 captures (`proxy:*` channels, `ClientToProxy` /
  `ProxyToClient`, skipping sessions where the server sent nothing after `LOGIN`)—groups sector sessions by
  `LOGIN`'s `AvatarIdLow`, orders them chronologically, and measures each `s>c` packet's timestamp in milliseconds
  from that session's `LOGIN`.
- **Playback state machine (`Playback` / `SectorServer`):**
  - Answers chat slash commands from `CLIENT_CHAT` (`0x0033`) and slash-prefixed `AVATAR_EMOTE` (`0x005e`):
    `/help`, `/list`, `/play <id>`, `/pause`, `/resume`, and `/stop`.
  - `/play <id>` sends a `SERVER_HANDOFF` (`0x003a`) to session 1's sector; the client asks the master for
    `MASTER_JOIN` (`0x0035`), gets `CLIENT_REDIRECT` (`0x0036`), and connects to the sector with a fresh `LOGIN`.
    `EaUdpServerTransport` keys handshakes by `(endpoint, session)` because `client.exe` reuses its local UDP
    socket across sector handoffs with a new 16-bit CORD session ID.
  - Each due `s>c` packet is sent at its offset from `LOGIN` minus paused duration (`TimeProvider`); `CLIENT_SET_TIME`
    (`0x0034`) keeps the recorded server clock while rewriting `client_sent` to the live client's extrapolated clock
    (and anchors `REQUEST_TIME` / `0x0044` answers to the recording's clock, pausing with playback).
  - A recorded `SERVER_HANDOFF` ends the session and queues the next recorded sector session (or returns home after
    the last session); reaching the end or a recorded `LOGOFF_CONFIRMATION` sends a synthesized `SERVER_HANDOFF` to
    the next session or back to Jupiter (`1070`). `/stop` returns home via `SERVER_HANDOFF`.

### How `tools/testserver/` implements it

- **`tools/testserver/replay_from_trace.py`:** invokes `n7trace.exe decode` on a `.pcapng` (or reads `.trace.jsonl`)
  and writes a `.replay` text file (`avatar`, `date`, `kind`, `file`, `session <chan> <sector> <dur_ms>`, and
  `<ms> s>c 0x<op> <NAME> <hex>` lines). `run.py`'s `replay_files()` generates missing `.replay` files under
  `.work/testserver/replay/` on first launch. `ReplayFromTraceTest` in `tools/test_testserver.py` covers the extractor.
- **`tools/testserver/src/home_entry.{h,cpp}`:** builds the 22 `HomeEntry` messages from `enb_packets` and
  `enb_auxdata` (`aux_player_schema()`, `aux_ship_schema()`), writing the 8-region `COLORIZATION` payload and
  260-byte `AVATAR_DESCRIPTION` matching `HomeEntry.cs`.
- **`tools/testserver/src/playback.{h,cpp}`:** lazy-loads recording headers at startup (~0.2 s across all 10
  default recordings) and parses hex payloads on `/play`. `ReplayController` drives playback strictly on `TestClock`
  from `Server::poll()` and `finish_sync()`, never host time.
- **`tools/testserver/src/cord_service.{h,cpp}`:** extracts the plaintext 16-bit CORD `session` ID from `SYN1`,
  `SYN2`, `from_client`, and `go_away` datagrams and keys `peers_` by `(address << 32) | (port << 16) | session`,
  matching EA-UDP reconnects on a reused client port without dropping lingering closes on prior sessions.
- **`tools/testserver/src/msglog.{h,cpp}` & `scenario.{h,cpp}`:** `[World] Mode=home`, `[Replay] LogFormat=antreplay`,
  and `[RecordingN]` config keys. `LogFormat=antreplay` keeps the default server log format untouched for existing
  scenarios (`jupiter_karen`, `station_karen`, `charselect_two`) while emitting `antreplay`-compatible `testserver.log`
  lines (`scenarios/replay.ini`) for the default `e2e.py` scenarios.
- **`tools/testserver/run.py selftest --playback`:** runs a synthetic 2-session `.replay` through home entry,
  `/list`, `/play 1`, session 1 `CLIENT_SET_TIME` rebase and handoff, session 2 `/pause`, recording-clock
  `REQUEST_TIME`, `/resume`, `/stop`, and return to Jupiter in lock-step (`--pace manual`), twice (`SAME`, 137 lines,
  `53150 ms` on the shared clock).

### Runs

Verified against `tools/testserver/scenarios/replay.ini` via `e2e.py --testserver replay`:

| Scenario (`e2e`) | Server scenario | What it covers | Retail (`client.exe`) | Ours (`client-exact.exe`) |
|---|---|---|---|---|
| `world_entry` | `replay` | login, Karen home entry (`1070`, 22 messages, `START_ACK`), `wait-quiet proxy`, world idle | PASS (`27.3 s`, `20261216-021330-session`) | PASS (`28.8 s`, `20261216-022040-session`) |
| `play1` | `replay` | `/play 1` (`ea/alex3`), session 1 (`141` msgs, `45051`) -> session 2 (`4505`), `play1_p52` ink (`461` retail / `451` ours bright px, min `250`), `/stop` back home (`2918` msgs) | PASS (`71.4 s`, `20261216-021330-session`) | PASS (`71.4 s`, `20261216-022040-session`) |
| `play1_windows` | `replay` | `/play 1` with PDA/skill/faction/missions/equipment/cargo/group/symbol-chat windows (`w_skill_info` `1818`, `w_symbolchat` `593` bright px), `/stop` back home | PASS (`76.4 s`, `20261216-025109-session`) | PASS (`55.5 s`, `20261216-022040-session`) |
| `play6` | `replay` | `/play 6` (`Zanor`, Net-7), session 1 (`1485` msgs, `4520`) -> session 2 (`543` msgs, `4510`), natural end-of-recording handoff home to `1070` | PASS (`98.4 s`, `20261216-025109-session`) | PASS (`98.4 s`, `20261216-022040-session`) |

`e2e.py` ran untouched, and both retail (`client.exe`) and ours (`client-exact.exe`, `0 gen hit, 0 own`) completed with zero test-server errors or unexpected messages.

## 9. The network gate (§11 point 4): the server on the client's virtual clock

On whenever the clock layer's virtual clock is (`D3D8SHOT_CLOCK=virtual`): run.py then starts the server with
`--pace gate` and gives the client `DETNET_CONTROL_PORT`; `DETNET_GATE=0` keeps the wall pace. Two halves:

- **The server** (`--pace gate`, main.cpp): between syncs it serves only the control port and the account login's
  HTTP; the game's sockets (the global server's TCP, the master's and the sector's EA-UDP, the replay's ticks) are
  not read, accepted, pumped or ticked, so nothing reaches the client between two syncs. A sync is `sync T N`: the
  clock to T (never back), the game's sockets read until the N bytes the client says it has sent them have all
  arrived (bounded at 1 s real: the rest is then counted lost and logged as a `gate` event), everything served at
  T, the EA-UDP services pumped, and the answer `t=T out=tPORT:BYTES,...,uPORT:BYTES in=R`: every byte sent to each
  client port so far (TCP `t`, UDP `u`) and every byte received. TestClock moves only by syncs, so every stamp the
  server writes (the recorded entry's CLIENT_SET_TIME, REQUEST_TIME's answer `world_clock()` = the recorded server
  clock + T - T at LOGIN, the log's `t=` column) is a function of the client's virtual ms: the census's
  ServerTimeOffset spec, alternative 4 (the shared virtual clock + K).
- **The client** (detnet.c section 4): client.exe's `connect`, `send`, `sendto`, `recv`, `recvfrom`, `select`,
  `ioctlsocket` and `closesocket` imports are hooked (found by the slot's resolved address: client.exe imports
  ws2_32 by ordinal). A socket that connects or sends to the server is counted; its bytes sent make N. The client's
  first network read (select, recv, recvfrom, FIONREAD) after the virtual clock has moved sends the sync (T =
  `Detclock_Now_Ms()`, the one addition to detclock.c), reads the answer, and holds the read until each counted
  socket's bytes read + FIONREAD reach what the answer lists for its port (bounded at 2 s, logged as short). A
  `connect` to the server returns once the connection is made (loopback completes it from the server's backlog),
  so the client's next select sees it in every run. Not gated: authlogin.dll's WinINet (the account login).

§11's design put the sync at each Present; it sits at the first network read after the clock moves instead: the
same for what the client reads (no read comes between the clock's move and that sync), with no round trip in
frames that read nothing, and one in the sector load's cycles, which present nothing but read the network (a sync
at Present only would leave the load waiting for a sector that is never served). Cost: about 130 us real a sync.
`detnet_gate.txt` (beside detnet.log) lists each sync that moved bytes: `FRAMES T SENT ANSWER`, FRAMES the frames
presented before it.

**Waits on the server's log** (e2e `wait-event antprox ...` with `--testserver`): the line's `t=` is the T of the
sync that served it, and the first line of `detnet_gate.txt` at or after it gives the last frame the client
presented before its reads saw it; e2e anchors the wait there instead of rounding the frame at which it saw the line
up to a multiple of 60. The frame being built is not used: after the sector LOGIN of a scenario without a world the
client never presents it, and e2e's end-of-scenario reach would wait for it.

The runs also need the clock layer's `D3D8SHOT_CLOCK_REBASE` (Get_Milliseconds' origin: without it LOGIN's and
REQUEST_TIME's TimeSent carry the host's uptime, 0x4B8820B8 against 223905, and the account pages' backdrop differs
in 1.1-1.2 M pixels) and `D3D8SHOT_CLOCK_NOADVANCE` (`detcensus.py barrier` prints both per exe).

### Runs (2026-12-16, retail 249f8524 and ours client-exact of 2026-12-14, the merged det/lockstep layer)

Each scenario three times under `D3D8SHOT_CLOCK=virtual`, the loader barrier, `D3D8SHOT_BARRIER_EXIT`,
`D3D8SHOT_CLOCK_NOADVANCE` and `D3D8SHOT_CLOCK_REBASE` (each exe's from `detcensus.py barrier`), e2e's frame schedule
(`.work/batch.py`, run folders `.work/runs/R` retail and `.work/runs/O` ours of the det/gate worktree). Compared run 1
against runs 2 and 3: `detcensus.py shots` (every shot's draw log and pixels), `logcmp.py --time` (the server's log:
every message both ways, payload in hex, and its `t=`), `baseline.py compare-runs`, e2e.log's anchors and target
frames, and the proxy's `input:` lines (window handle masked).

| Scenario | Exe | Result | Shots (draw logs + pixels) | Server log, time included | Anchors, input |
|---|---|---|---|---|---|
| `ts_charselect` | retail | PASS 3 of 3 | 6 of 6 equal, both pairs | SAME (15 lines), both pairs | same |
| `ts_charcreate` | retail | PASS 3 of 3 | 14 of 14 equal, both pairs | 3 of 30 lines differ, in client bytes only (below) | same |
| `ts_account` | retail | PASS 3 of 3 | runs 1 / 3: 48 of 48 equal; run 2 took the slot click's other path (below): 22 of 48 | 1 / 3: 1 of 732 lines (LOGIN's client bytes); 2: the `t=` after the click | 1 / 3 same; 2 parts at the click |
| `ts_charselect` | ours | PASS 3 of 3 | 6 of 6 equal; and against retail | SAME; and against retail | same; and against retail |
| `ts_charcreate` | ours | PASS 3 of 3 | 14 of 14 equal; and against retail | 3 of 30 lines, client bytes only; against retail the same 3 lines | same; and against retail |
| `ts_account` | ours | PASS 3 of 3 | runs 2 / 3: 48 of 48 equal; run 1 took the other path: 22 of 48 | 2 / 3: 1 of 732 lines (LOGIN's client bytes) | 2 / 3 same |

Within one path of the slot click every pair is equal, retail and ours alike: retail 1 / 3, ours 2 / 3, retail 1 /
ours 2, retail 1 / ours 3 and retail 2 / ours 1 (the other path) each give 48 of 48 shots (the world's at Jupiter
included, `quit_menu`: 193 draws), 1 of 732 server lines (LOGIN's client bytes; ours
also byte 128), the same anchors and input lines. ts_account tonight, 14 runs (11 retail, 3 ours): 5 one path, 9 the
other.

What still differs, each attributed:
- **Client bytes, not time**: GLOBAL_CREATE_CHARACTER bytes 87-103 (after the first and last names' NULs: what the
  client's buffers held; the server echoes them in GLOBAL_AVATAR_LIST 891-907), LOGIN bytes 96-103 (two heap
  pointers, the same value twice) and, ours only, LOGIN byte 128 (0x60 against retail's 0xB8 in every run) and
  GLOBAL_CREATE_CHARACTER bytes 528-538 (garbage in one run of three, zero in the others and in every retail run).
  Every `t=` is equal: the server answered every message at the same virtual ms in all runs.
- **The client's random keys** (fixed the same morning): the global server's RSA-wrapped RC4 key and the EA-UDP
  handshake's session key were one byte longer or shorter from run to run (detnet_gate.txt's `in=`: 80 / 81,
  750 / 751): `SecureRandomClass::Generate_Seed` (0x9E36E0) mixes GetDiskFreeSpaceA, GetComputerNameA, GetUserNameA
  (all 128 bytes of each name buffer), time(), GetCurrentProcessId and GetTickCount. The two clocks were virtual;
  under `virtual*` detclock.c now answers the other four in the program's own imports with constants
  (`Patch_Seed`; the process id only for the call after GetUserNameA). The server logs what the client sent for
  each key exchange (the `key exchange done` / `handshake done` lines' payload), so `logcmp.py` compares the keys:
  two retail `ts_charcreate` runs (2026-12-16 05:19-05:21) give all three equal (80, 89 and 88 bytes), `in=` equal
  in every sync, 14 of 14 shots equal, and 3 of 30 server lines differing in the client bytes above (names'
  leftovers, heap pointers) only. Ours not run.
- **The character-select slot click** (`ts_account` step 55, `click gadget select.slot1`): runs take one of two
  paths. In one, the proxy logs a draws-stable line at frame 5031 (80 draws) and the next quiet wait ends at 5077;
  in the other, the draws do not settle until 5108 and the shots after it come 73-121 frames later. Retail
  ts_account tonight, 11 runs: 4 one way, 7 the other. Not the gate: no sync moved a byte between frames 4800 and
  5400, the file opens are equal frame for frame, both paths start the same six threads (the loader, two Bink I/O
  threads binkw32+0x1D940, WWAudio, two BrowserEngine), barrier waits 23 / 24 with no timeout; at frame 5108 the
  proxy knows 13 textures in one path and 16 in the other. Not attributed (candidates: Bink's I/O threads, texture
  loading outside the barrier's points).
- **OS-chosen values**: the client's port numbers in detnet_gate.txt, the window handle in the input lines.

The recorded playback (§8) under the gate: `world_entry` against `--testserver replay`, retail twice (`.work/runs/W`):
PASS both, its world shot equal (draw log and pixels), the server's log 1 of 71 lines (LOGIN bytes 96-102, the
client's heap pointers), the same anchors and input lines. `play1` (one run): FAIL at its `expect-ink play1_p52`
(208 bright pixels, min 250), and the same with the gate off under the same virtual clock (`DETNET_GATE=0`: 207):
not the gate. The
check is right and stays: the box holds the target's nameplate, and under the virtual clock the nameplate is not
there (the 207 pixels are effects). At the same 52 s of the playback (p1's frame 4715 is virtual 52.0 s after it
began) the virtual runs have the target at 1.73k and no `Warp target reached` chat line (a line of the client's own);
five stored retail runs on antreplay and one on this server's playback on the real clock (2026-12-16 05:22: PASS,
448 bright pixels) have 3.59k / 3.58k and the line. So the client flies differently under the virtual clock: not
attributed. Not run: ours on replay.

The earlier runs of the night, before the merge of clock2's layer (same gate): ts_charselect 6 retail runs, all
equal; ts_charcreate and ts_account without `D3D8SHOT_CLOCK_REBASE`: the creation and account pages' pixels differed
(1.1-1.2 M pixels, equal draw logs), LOGIN's TimeSent carried the host's uptime, and a model's turn on character
select (draws 164 / 169) its phase.

## 10. Several clients at once (2026-12-16, builder par)

Until 2026-12-16 every client run took the host-wide client lock alone (`C:\EnBDevelopment\EnB\.work\coord\clientlock.py`),
so a battery's runs went one after another and the builders' batteries queued behind each other on the one lock.
`detrun.py --parallel N` now runs up to N clients at once on this machine, each against a test server of its own,
under the virtual clock and the network gate, with results byte-equal to serial runs (the proof below).

**What keeps each run its own:**

| Shared thing | How a parallel run gets its own |
|---|---|
| The server's addresses and ports (3800, 3805, 3801/3101, 3500/3102, the control port 3899) | Each test server binds all its listeners on a loopback address of its own, the first of 127.0.0.2 .. 254 where all of them bind exclusively (§3): the same ports on different addresses. The client learns its server through its environment (`DETNET_*`). |
| The client's folder, exe, ini and output files | An instance each (`clientrun.py`: `CLIENT_DATA_ROOT\inst\NAME`; detrun names it `NAME-LABEL` with `--parallel`), restored from its pristine snapshot at each start. The d3d8shot logs of the default set show the client writes only into the instance's own folders: `enb_client.log` and `chat.log` in its release folder and `login.ini`, `shortcut.ini` and `player*_options.ini` in `Data\client\output` (its own copy). The other `Data` folders are junctions to the shared install and only read. |
| WinMain's mutex `enb_mutex_lock` (a second client shows a message box and stops before the proxy loads) | run.py's `start` gives the instance's copy of every client it starts a mutex name of its own (`Inst.own_mutex`: the string rewritten in the copy, same length). Retail's and the exact image's copy too: antprox, which renamed retail's in memory, is not in these runs. Their renamed copy is stamped a second older than the source, so the next `prepare()` copies the original back for an antprox run (antprox knows retail by its bytes). The name is read only by that one `CreateMutexA`; nothing a test compares holds it (the comparison below: world_entry equal to the night's stored run). `ENB_OWN_MUTEX=0` turns it off. |
| The debug-message port (`-ENABLE_MESSAGES`) | The client listens on the first free TCP port of 9999-10009 without SO_REUSEADDR; `msglisten.py --pid` finds each client's by its pid. |
| The frame counter, schedule and stamps (framesched) | A named mapping per run (`enb-frame-<pid>-<ns>`), files in the run folder. |
| The output folders | detrun's batch folder has one folder per run label; e2e's session folders are made with `makedirs` and a counter, so two sessions in one second do not share one. |
| Not separable | The Creator's `Avatar<N>.dat` (`creator-avatar:` scenarios, Common AppData) and a live Net-7 database (battery.py, `--live`): such runs stay exclusive. |

**The lock** (`tools/harness/clientlock.py`, installed over the coordinator's copy 2026-12-16; the old one kept as
`clientlock.py.bak-20261216-exclusive`): `clientlock.py ID -- CMD` holds the machine alone as before; `clientlock.py ID
--slot -- CMD` takes one of `ENB_CLIENT_SLOTS` (4) slots for a run that needs no screen of its own (replayed input, its
own instance and test server). The slot holders hold `client.lockdir` as a group, so an older copy of the script waits
for them as for any holder; waiters take the lock in the order they came (`client.queue`, one ticket each; slot
requests share); holders refresh their time, so a battery longer than 25 minutes is no longer taken over as stale.
detrun takes a slot per run with `--parallel`, the whole lock without it, none with `--no-lock`.

**The user's desktop.** A run must not take the foreground, the keyboard focus or the mouse from the person at the
machine. `deskguard.py` watches every e2e session from outside (the foreground window's process, the focus and
capture of the foreground thread, the cursor clip, the client's top-level windows and whether any part of one is on a
monitor; `desktop:` lines in e2e.log, a summary line at the end). With replayed input the proxy's
`D3D8SHOT_DESKTOP=off` (d3d8shot.c `Hook_Desktop`) makes the client's `ShowWindow` and `SetWindowPos` non-activating,
`SetCapture` / `ReleaseCapture` no-ops (retail imports SetCapture; with the windows off-screen the real cursor is never
over them either), and puts its top-level windows past the right edge of the virtual screen (x + 5184 on this
5120-wide desktop). The test server's launch passes `STARTUPINFO` `SW_SHOWNOACTIVATE`. The retail terms box comes
before the proxy is loaded: `click_agree` moves it off-screen (not activated) when it finds it, within a 10 ms poll.
`D3D8SHOT_DESKTOP=on` keeps the old placement.

Measured: the serial retail run of 07:41 (before the guard) never took the foreground or focus, but its 1286 x 1053
window covered the screen's top-left corner for the whole run. A client stopped by another holder of
`enb_mutex_lock` (08:27-08:29, `ENB_OWN_MUTEX=0`) showed WinMain's message box, which held the foreground and the
keyboard focus for 10 s (201 of 967 samples) before the run's end: the message box comes before the proxy, so only
the mutex rename prevents it. With the guard, every run below reports `desktop: untouched` except the retail terms box,
seen on screen in one 50 ms sample per retail run before it was moved (the poll is 10 ms since). A separate desktop
(`CreateDesktop`, STARTUPINFO `lpDesktop`) was not needed and not tried: off-screen windows present and capture
normally (the back buffer is read before Present).

**The finding: the harness fell behind the client (fixed by the hold).** The first proof run (2026-12-16 09:57-10:02,
`.work/par/p1-nohold` of the par worktree; serial references 08:56-09:57) gave `_det_login` (no input) SAME in every
pair, 1 to 4 clients at once, retail and ours; ts_charselect and world_entry differed from their serial runs in
every parallel run: the login music (`AvatarSelect1.mp3`) opened at frame 185-237 instead of 195, and in most runs
the model's or the planet's turn (draw 7) and the pixels after it. Every serial run was equal to every other (retail
1 and ours 1, this morning's and last night's final-gate world_entry: shots, draw logs, 193 / 198 audio items). The
virtual clock was equal frame by frame (detclock_frames.txt: the same virtual ms at every frame, no barrier timeout, no
gate byte lost); e2e.log said why: `LATE: frame 156, the client at 186: this run's frames differ`. Under CPU contention
(the machine at 85-96 % with four clients and other builders' runs) the Python harness saw the line its wait was
for after the client had already run past the frame of the step that follows it (the anchor + 60), so the step
went in at a later frame, a different one in every run. Serially the client was never that far ahead, so the gap
never showed; any load spike could have shown it.

The hold closes it: framesched's frame map has a second word, the last frame the client may present, and the proxy
waits at a Present while it has reached it (`Schedule_Hold`, real time; the virtual clock does not move; gadget
queries and marks are answered meanwhile). e2e raises the limit after each poll of its sources to the frame the
client had presented when the poll before began, plus the step offset (60): every line of the frames up to it was
read by then, so a line seen for the first time is of a later frame and the step scheduled from it lies past the
limit until it is queued. A hold that runs 30 s without a raise lets the client go on and says so (`schedule: HOLD
TIMEOUT` in d3d8shot.log); detrun's health line counts those and e2e's late steps with the barrier timeouts and lost
gate bytes. `ENB_E2E_HOLD=0` turns the hold off.
