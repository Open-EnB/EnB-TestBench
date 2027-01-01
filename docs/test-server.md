# The test server (test-plan section 2, phase 3S)

The unmodified retail client (or ours) logs in to a server of this project and shows character select with the
characters a test scripted: no antprox, no Net-7, no file, registry or hosts change. This page records what the
client needs for that (part 1, 2026-12-15/16), the choices made, and how the pieces are run.

Pieces: `tools/testserver/` (the server, C++20 on EnB-Next's libraries, the submodule
`tools/testserver/external/EnB-Next`), `tools/harness/detnet.c` (the in-process redirect, part of the d3d8shot
proxy), `tools/testserver/run.py` and `e2e.py --testserver SCENARIO` (the server and a client together).

## 1. How the harness starts the client today (antprox)

`clientrun.start_antprox` (tools/harness/clientrun.py) runs antprox (`antprox-rs.exe`, live with Net-7; its `/REPLAY`
with antreplay was removed with antprox 1.3.0, RS55: this server's `replay` scenario is the replay, and the default of
a run that names no server, `e2e.py` / `detrun.py`; the paragraphs below describe antprox as it was while it replayed)
with `/CLIENT:<instance>\release\client.exe` and the client's arguments as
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

The account server's other routes (EnB-Next's server interface 0.1, sections 3 to 5; the `GET /AuthLogin` and
`GET .../touchsession.jsp` above are unchanged, retail uses them):

| Route | Answer | Log lines (`auth#N`) |
|---|---|---|
| `GET <base>/ServerInfo` | Only when the scenario says `[ServerInfo] Answer=1`: `200 text/plain; charset=utf-8`, the section's other entries as `Key=Value` lines in file order. Without it: `404`, as before. | `<- GET /ServerInfo`, `-> 200 ServerInfo` (or `-> 404`) |
| `POST <base>/AuthLogin` | A form body (`application/x-www-form-urlencoded`, `Content-Length` up to 16 KiB): the same answer as the GET (`Valid=TRUE` and the scenario's Ticket, or `Valid=FALSE` for a wrong account or password). | `<- POST <path> <key>=<value> ...`, the keys percent-decoded, lower-cased and sorted as the GET's line; `password`, `lkey` and `ticket` show `(not logged)`, and the answer is `-> 200 Valid=TRUE Ticket=(not logged)` (the GET still logs its ticket, as retail's references hold it) |
| `POST <path>` of the renewal | Path: `.../touchsession.jsp`, or the path of the scenario's `LKeyUrl`. Body `lkey=<key>`: `Success` for a non-empty key, else `Failed`. | `<- POST <path> lkey=(not logged)`, `-> 200 Success` |

`<base>` is any path the server URL carries (section 1): the three routes match by their last segment. A POST
needs a `Content-Length` of 1 to 9 digits (repeats must agree; none means an empty body): malformed or conflicting
is answered `400`, over 16384 `413`, and neither is dispatched; the body is read across as many segments as it
takes. The ServerInfo reply is at most 16 KiB: a scenario over it does not start (`over 16384`).

`[ServerInfo]` (a scenario section, default none): `Answer=1` turns the route on; `Server` and `Features` default
to `EnB-TestBench-TestServer/1` and `post-auth`; every other entry (`GlobalServer`, `MasterPort`, `LKeyUrl`,
`Panel.<NAME>`, `PanelSSO`, `PanelGrant`) is one reply line as written. An empty `LKeyUrl` (the client's renewal
off) is written `LKeyUrl=(empty)`, because the INI reader drops an entry with no value. The scenarios
`serverinfo.ini` (LKeyUrl at `/renew/touch`) and `serverinfo_norenewal.ini` are what `run.py selftest --python`
checks besides the default one: ServerInfo answered and 404, POST login, POST renewal, empty LKeyUrl and the
logged fields (no password or `lkey` value in the log).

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
2042-byte GLOBAL_AVATAR_LIST from Net-7, padded to two galaxies), the store's captures (`baselines-det/inputs/captures`:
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

**Addresses**: the server picks a random loopback address of 127.100-254.x.y where all its listeners bind,
exclusively (`SO_EXCLUSIVEADDRUSE`), writes it to its ready file, and run.py gives it to the client as
`DETNET_SERVER`. No start lock is needed: binding is the claim. (Until 2026-12-17 it took the first free of
127.0.0.2 .. 254, as antprox does, so the next run got the address a run had just freed: a server received
datagrams from a client that was not its own, #47.) Three digits an octet, so every run's address is as long.
One more listener, **only when a `[ServerInfo]` value holds `@PANELHOST@`** (section 4): the panel listener, on 127.0.0.1 at
a port the OS picks (port 0, so parallel servers never collide; not exclusive, so it keeps no other user of 127.0.0.1
away). Its port is `panel_port=` in the ready file and `, panel 127.0.0.1:PORT` on the start-up log line (none of the two
without a route that uses it).

**One server, one client**: run.py names the client's PID on the control port (`client PID`) and starts the server
with `--expect-client 1` (the game's sockets are not read before that). The server takes a game datagram or
connection from that process only, by the owner of the loopback port in the system's socket tables
(`client_guard.h`); another process's is dropped before the gate counts it or anything answers it, and named in
`testserver.out` (`rejected: ...`), not in the message log the runs are compared by.

**With antprox in front (`e2e.py --front antprox`, RS56, an experiment; tools/harness/front.py, README "One proxy"):**
`run.start(..., front=fn)` starts the server without `--expect-client` and names no client (antprox's upstream sockets and
the client's account login are two processes; the guard knows one), then `fn(ready, env)` starts antprox 1.3.0
(`/NOCLIENT /BIND:<the server's address>`, OS-picked listeners beside the server's exclusively bound ports) and sets
`DETNET_SERVER` (the same address), `DETNET_GLOBAL_PORT` and `DETNET_MASTER_PORT` (antprox's); `DETNET_AUTH_PORT` and
`DETNET_CONTROL_PORT` stay the server's own.

## 4. The server (`tools/testserver/`)

- C++20, CMake; Windows (MSVC: Visual Studio's own cmake, x64 Release), Linux (GCC) and macOS (Clang), all by
  `python tools/testserver/run.py build` (off Windows CMake 3.21 or newer on PATH; `CMAKE_BUILD_PARALLEL_LEVEL` limits the compile jobs).
  `src/sockets.h` is the one place where the systems' sockets differ. EnB-Next is a
  submodule at `external/EnB-Next`, pinned to origin/main 3a4d906 (2026-12-15), used through its CMake targets
  `enb_net` (TcpStreamConnection), `enb_packets` (the session packets), `enb_rsa`, `enb_ini`; it opens no sockets
  and reads no clock, so the server owns both. Not edited here: a fix goes as a patch under `upstream/`.
- Off Windows: `--bind auto` gives each server its own loopback address on Linux as on Windows; macOS has only
  127.0.0.1, so one server at a time on the default ports. The one-client guard reads /proc
  on Linux and libproc on macOS. A socket of another user's process is refused on Linux (named as PID 0: the table
  shows it, its owner cannot be read) and let through on macOS (nothing shows it). macOS also lets a listener bind
  beside one on 0.0.0.0 at the same port: `[AuthLogin] Answer=refuse` therefore asks the port too, by connecting. The
  self-test cannot check there that the panel listener is on 127.0.0.1 only (the server is there itself) and says so.
  The self-test's default scenario (jupiter_karen) needs a world file made from a private recording
  with a Windows program: copy `.work/testserver/world` from a Windows PC (private, never into a repository).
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
- Failure answers of the sign-in (AUTH-01; `scenarios/auth_ANSWER.ini`, each charselect_two plus the two options).
  `[AuthLogin] Answer=` applies to `GET /AuthLogin` and `POST <base>/AuthLogin` alike; without it nothing changes
  (the reply bytes and log lines are the same as before). Values: `valid_false` (200, `Valid=FALSE`);
  `valid_false_code` (that, then `Code=<[AuthLogin] Code, default 1>` and `Message=<[AuthLogin] Message, default
  "Login failed">`); `valid_false_reason` (200, body lines `Valid=FALSE`, `reasoncode=<[AuthLogin] ReasonCode,
  default 1>`, `reasontext=<ReasonText, default "Login refused">` and `reasonurl=<ReasonUrl, default
  "https://example.invalid/">`; the scenario overrides all three, in that order, each ending `\r\n`; scenario `auth_valid_false_reason.ini`); `http500` (500, empty body); `no_valid` (200, body `Ticket=x`, no `Valid` key); `refuse` (the auth
  port is not listened on: the connect is refused; the other listeners start as usual); `hang` (the request is read,
  never answered, the connection kept open; when the client closes it the log says `closed by the client after N ms
  of the server's clock, unanswered`, N on the server's clock: real time under `--pace wall`); `redirect302` (302,
  `Location: <[AuthLogin] Location, default /elsewhere/AuthLogin>`, empty body). Probes: `tools/harness/e2e/_auth_probe.scn` (one shot after 60 s) and `_auth_probe_timed.scn` (shots `auth_3s`, `auth_10s`, `auth_60s` at about 3, 10 and 60 s after the login click); both click the username field, wait 1 s and empty it with 8 backspaces before typing, because the settings' prefilled `admin` was sent in 6 of 7 retail runs instead of the typed `tester` (cause not confirmed; the fix is unverified on retail). `[Log] RawAuthRequest=1` logs, for
  `/AuthLogin` requests, `raw request line:` (as received, the query's items in their order and spelling), one `raw
  header:` per header (arrival order, original case, the User-Agent as is) and `raw body keys:` (a POST's names, in
  order, as spelled). The value of `password`, `lkey` and `ticket` (name percent-decoded, any case) is `(not logged)`
  in the query and in the shown fields; the body's values are never written. The values of `Authorization`,
  `Proxy-Authorization`, `Cookie` and `Set-Cookie` are `(not logged)` (name and place kept). `raw body keys:` only for
  a `application/x-www-form-urlencoded` body (parameters allowed); any other body is `raw body: N bytes, Content-Type
  <value> (not logged)` and its `POST` log line says `(body not logged)`. With the option on, the success answer's
  ticket is `Ticket=(not logged)` on GET too (`auth_raw.ini`: no fault answer). `refuse` checks at startup that the
  auth port is free (bind, close), else the server will not start. A GET's body is not read. Selftest: `run.py selftest --python`
  runs each answer (status, body, the refused connect, the hang with a 1.5 s client timeout, the redirect) and the
  raw log's redaction; the legacy-GET pin covers the option off.
- Renewal, clock marks and panel pages (G3: AUTH-04 and WB-01, 2026-12-20; `scenarios/renewal.ini` is what `run.py selftest
  --python` checks them on). `[Renewal] FailFirst=N` answers the first N session touches `Failed` (the POST of the renewal
  and retail's `GET .../touchsession.jsp?lkey=` share the count; a POST without an `lkey` is `Failed` and a GET without
  `lkey=` is `Success`, as before, and neither is counted),
  every later one as before; the log's answer line is `-> 200 Failed`. `[Clock] Marks=MS,MS,...` (ascending, milliseconds)
  makes the server log one event line, `clock mark MS`, the first time its clock has reached MS, at the sync that moved it
  there: under `--pace gate` the clock is the client's virtual clock (section 9), so a scenario waits on the virtual time
  with `wait-event antprox 'clock mark 5460000'` and not on real seconds (a `--pace wall` run: the host's). A mark is
  never logged twice; a value that is not milliseconds, not ascending or over 12 digits, one with an empty item (a leading, doubled or trailing comma), or `FailFirst` outside 0 to 1000,
  is a start-up error. In a `[ServerInfo]` value `@SERVER@` is this server's own `host:port` (each run picks its address),
  so a scenario can name its own routes: `Panel.RNW=http://@SERVER@/panel/rnw`. With `[ServerInfo] Answer=1`, `GET
  <anything>/panel/NAME` answers `200 text/html` (a small page that names the panel) and logs `<- GET /panel/name` and
  `-> 200 panel name`, the path only (the query a client appends is not logged).
  **`@PANELHOST@`** is `127.0.0.1:PORT` of the panel listener, for the routes a web panel has to load. Why: EnB-Next's
  client shows its panels in WebView2, whose sandboxed network service (the Edge/Chromium network-service sandbox) reaches
  loopback only at 127.0.0.1; the server's own random 127.x.y.z (`@SERVER@`) gets `ERR_CONNECTION_RESET` / `_REFUSED` there, so a
  panel route `http://@SERVER@/panel/rnw` is unreachable from the panel (found in G3's first real runs). A scenario that uses
  `@PANELHOST@` makes the server open a listener on 127.0.0.1 at an OS-picked port (`panel_port=` in the ready file), which
  serves the same `GET <anything>/panel/NAME` pages and **nothing else**: any other request (`/AuthLogin`, `/ServerInfo`,
  the renewal) is `404`, no sign-in or ServerInfo is ever answered there. A path under `/panel/` is always the page, whatever
  its last segment (`GET /panel/serverinfo` is the page for "serverinfo", not the ServerInfo reply). The connection is `panel#N` in the log (`panel#1
  <- GET /panel/rnw`, `panel#1 -> 200 panel rnw`, `panel#2 <- GET /AuthLogin`, `panel#2 -> 404`), so a reader can tell it
  from `auth#N`; `wait-event antprox 'received GET /panel/rnw'` matches both. The client guard (section 3) does not apply to
  it: the page's reader is WebView2's network process, not the client, and it can only fetch these fixed pages. A scenario
  without `@PANELHOST@` opens no such listener. `@SERVER@` and the auth port's own `/panel/NAME` work as before. Selftest:
  `run.py selftest --python` (`renewal.ini`) checks the expansion, the page on 127.0.0.1, the 404s, the refused connect on the
  server's own address, the log lines and the ready file. The G3 server scenarios built on these,
  each `replay.ini` plus what its header says (`tools/test_g3_scenarios.py` fails when one drifts): `lkey_soft`,
  `lkey_hard`, `lkey_retry` and `lkey_hard_retry` (a synthetic `[GlobalLogin] LoginKey`, without which no touch is sent)
  and `panels_mixed` (RNW and PIT routed to the panel listener, `@PANELHOST@`; SUPPORT on a host that is not loopback, BUG, HELP and CREDITS unrouted).
  Judged by `tools/testserver/touchcheck.py` (the touches' times and answers from the log) and
  `tools/harness/panelrect.py` (README, "The G3 scenarios").
- A dropped connection and its reconnect (AUTH-02; `scenarios/drop_*.ini`, each charselect_two plus a `[Drop]`).
  The server ends one connection once, at a scripted point, so a client's reconnect (or its return to the login
  screen) can be tested. `[Drop]` keys: `Connection=global|master|sector` (which service; its first connection that
  reaches the point); `Opcode=N` (the client's message that counts, a number, decimal or `0x..`: 110 / 0x6E
  GLOBAL_TICKET_REQUEST, 53 / 0x35 MASTER_JOIN, 2 LOGIN); `Count=N` (default 1: the Nth such message on that kind of
  connection, counted over the run); `How=close|silent` (default `close`); `When=after|before` (default `after`); `Reconnect=1|0` (default 1). The trigger is
  a client message, not a clock: the point is the same in every run whatever the pace (`--pace wall` included), where a
  time would vary. It happens once per run. With `When=after` the server first handles the message (its reply is sent, and flushed
  before the drop); with `When=before` the message is logged and not answered (a client that is waiting for the reply
  is dropped without it: GLOBAL_CONNECT without GLOBAL_LOGIN, MASTER_JOIN without CLIENT_REDIRECT). Then: `close` ends the connection as a server would (global: the socket's FIN; master and sector:
  the queued packets, then EA-UDP's CLOSE, so the client sees it at once); `silent` keeps the connection and answers
  nothing more (global: the bytes are read and dropped; EA-UDP: its datagrams are read and not answered, no more is
  sent), so the client finds out by its own time-out. After a drop a new connection of that kind is served as any
  (`Reconnect=1`; EA-UDP: a new session, or the same session's new handshake), or refused (`Reconnect=0`: a new global
  connection is accepted and closed before the key exchange, so no RSA key is sent; a new EA-UDP handshake gets no
  answer, as if the service were gone). The other services are not touched. A bad `[Drop]` (an unknown
  `Connection` or `When`, an `Opcode` that is not a number from 0 to 65535, `Count` under 1, an unknown `How`) does not start.
  The log has one line for the drop, on the connection's own name, and one for the first reconnect:
  `global#1 -- drop: closed by the server after client message 1st GLOBAL_TICKET_REQUEST (0x006e)` (`silent from now
  on` for `How=silent`), then on the new connection `global#2 -- reconnect after the drop: accepted`, or `refused
  (closed before the key exchange)`; EA-UDP: `sector#2 -- reconnect after the drop: accepted`, or, once for each client
  port and session, `sector -- reconnect after the drop: refused (the handshake is not answered)`. The scenarios:
  `drop_global`, `drop_global_refuse`, `drop_global_silent` (110), `drop_master` (53), `drop_sector`,
  `drop_sector_refuse`, `drop_sector_silent` (2), all `When=after` and for the self-tests; and one per drop point for
  the e2e probes `_ts_drop_global`, `_ts_drop_master` and `_ts_drop_sector` (`tools/harness/e2e/`, AUTH-02's client
  side: the client's expected handling, unchanged from retail, is in each scenario's header): `drop_global_connect`
  (109 GLOBAL_CONNECT, `When=before`), `drop_master_join` (53) and `drop_sector_login` (2), both `When=before`. The
  probes were recalibrated to retail's recorded behaviour (2026-12-20, retail 249f8524 and EnB-Next b3-83a8804e8
  identical step for step, #119): a global drop at GLOBAL_CONNECT sends nothing more and the client stays up (it
  neither reconnects nor quits); a master drop gives `master#2`, MASTER_JOIN again, CLIENT_REDIRECT and the sector, with
  no new sign-in; a sector drop gives `global#2` through VERSION_RESPONSE, with no new sign-in. The probes assert only
  the server's log lines and the client's observable behaviour. 'Quit to Login' and 'Quit to Character Select' are
  the client's own and need no drop. Selftest: `run.py selftest --python` runs the three global ones
  (`selftest.py --drop`, and `global_connect` for the unanswered GLOBAL_CONNECT: the first ticket answered, then the EOF or the silence, the reconnect's whole login, a second
  ticket request not dropped, and the two log lines); `run.py selftest` (the C++ one, `testserver_selftest --drop`)
  plays the master's and the sector's six, each twice in lock-step, and compares the two server logs with their time
  column (SAME). Not covered without a game client: what retail or EnB-Next's client does after the drop.
- Key-exchange faults and silent servers: see "Key-exchange faults and silent servers" below (`[KeyFault]`, `[Silent]`).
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

### Key-exchange faults and silent servers (`[KeyFault]`, `[Silent]`)

For a client's handling of a broken or absent server, on this repo's test server only. Without either section nothing
changes. The global server's first message is `{u32 BE n, modulus, u32 BE e, exponent}`; these two lengths are all a
client reads before the RC4 stream starts. The test key gives 74 bytes: `00000041` (65), the modulus with a leading
`00`, `00000001`, `23`. Faults apply to **every** global connection, and after the fault the server sends nothing more:
what the client sends is counted and dropped.

`[KeyFault]`: `ModulusLength=V` / `ExponentLength=V` (0 to 0xFFFFFFFF) is written over that length field, every other
byte as it was (the exponent's field stays at its own offset, 69); `Send=N` sends only the first N bytes (N below 74);
`Close=1` then closes (FIN). Entries it does not know, `[Silent]` or `[Drop]` beside it, or no entry at all: no start.
`[Silent] Connection=global`: the connection is accepted and no byte is ever sent. `Connection=master`: the EA-UDP
datagrams are read and none is answered (the login and character select are served as usual).
The log has the first datagram with its first 16 bytes in hex, then every one that differs from the one before it
from the same client port (`silent: datagram N of B bytes differs: HEX`, at most 200): a new session number shows.
The client's first datagram is SYN1, 4 bytes: type `00`, protocol `14`, the session number (big-endian).

| Scenario (`scenarios/*.ini`) | What the client receives |
|---|---|
| `keyfault_mod_ffffffff`, `_80000000`, `_0`, `_100`, `_7fffffff` | the 74 bytes with bytes 0-3 = `ffffffff`, `80000000`, `00000000`, `00000100`, `7fffffff`; kept open |
| `keyfault_exp_ffffffff`, `_80000000`, `_0`, `_100`, `_7fffffff` | the 74 bytes with bytes 69-72 = the same five values; kept open |
| `keyfault_truncated` | bytes 0-39 of the message, then the close |
| `silent_global` | nothing; kept open |
| `silent_master` | (global as usual) no datagram from the master |

Log lines: `global#1 -> keyfault modulus length 0xffffffff: 74 of 74 bytes sent | <hex of what was sent>`
(`... exponent length 0x...`, `keyfault truncated: 40 of 74 bytes sent`, then `global#1 -- keyfault: closed by the
server`); `global#1 -- silent: accepted, 0 bytes sent, nothing will be sent`; while the connection is open, `keyfault:`
or `silent:` `the client sent data (not read, not answered)` and `... closed by the client after N ms, M bytes
received` (or `socket error E after ...`). Master: `master -- silent: a client's datagram of N bytes, not answered: 0
bytes sent, nothing will be`, and once none has come for 5000 ms of the server's clock `master -- silent: no datagram
from the client for 5000 ms; K read, none answered, 0 bytes sent` (a client that waits for ever keeps resending).

**Loopback and no other server.** The server refuses a fault scenario with a `--bind` outside 127.0.0.0/8;
`run.py`'s start refuses it behind a front; `e2e.py` and `detrun.py` refuse a fault server scenario, and a probe (its
`fault-probe:` header, under any spelling or path), with `--live` or `--front`. The silent ones are also refused with
`--det` or a virtual clock: the network gate waits for the client to read what it was sent, so a client that closes its
socket and stops reading would fail the run for that.

Probes (`tools/harness/e2e/`, in no default set; one per server scenario, and three more for EnB-Next below): `_ts_keyfault_*` assert the exact fault line
and byte count (74 of 74; truncated 40 of 74 and the close); `_ts_silent_global` and `_ts_silent_master` need the client
to give up within 60 s (90 s; the master one with two datagrams or more sent), else `no deadline within N s`. All then
need `alive 30 presenting` with no `CRASH:`: the client's presented-frame count (the frame map) goes on rising, else
`client stopped presenting at frame N`; a client that exits fails with its exit code. What each did (below) is a
record, not an assertion; what it shows is not recorded. Selftest: `run.py selftest --python` checks each scenario's
bytes as received (built from the key file), the silence or the close, the log lines, the unaltered message without a fault, and the refusals to start.

Recorded 2026-12-24, one run each (retail; EnB-Next main bb435402a, native binding, with the length checks of its 5d618b73a).
"Waits" = the connection was still open when the run ended the client, 30 s after the fault:

| Fault | retail | EnB-Next bb435402a |
|---|---|---|
| modulus `ffffffff`, `80000000` | crashes in 0.1 s (C00000FD, C0000005): FAIL | closes at once: PASS |
| modulus `0`, `7fffffff`; exponent `7fffffff` | closes at once: PASS | closes at once: PASS |
| exponent `0`, `80000000`, `ffffffff` | accepts the key, sends 20 bytes, waits: PASS | closes at once: PASS |
| modulus or exponent `100` | connects a second time, then waits: PASS | the same: PASS |
| truncated | keeps presenting after the server's close: PASS | the same: PASS |
| `silent_global` | no deadline within 60 s: FAIL | no deadline within 60 s: FAIL |
| `silent_master` | no end to its datagrams within 90 s: FAIL | no end to its datagrams within 90 s: FAIL (7ac27f578, b818d9c28; below) |

The native runs of bb435402a were made before `livequeue.py`: their input was posted to the window, which a native
(`-HARNESS`) client does not read (contract C-INP-1), so the start-up movie played to its end (about 82 s to the
connection; the faults were still met) and `_ts_silent_master` failed at the login, before the fault. With the input
in the client's queue, EnB-Next 7ac27f578 and b818d9c28 reach it: one run each, 2026-12-24, FAIL as retail does, and they presented no
frame from the first unanswered datagram to the run's end, 90 s later (`livequeue.py`; not measured for retail).

**EnB-Next's own deadline** (its client only; retail has none). From c33b2748a on it goes on presenting while it waits, gives up
after 90 s without a sign of life from the server, goes back to the login screen with a message, and connects anew after the
OK; Esc gives up at once, with no message, and connects anew by itself. Three probes, on the real clock:

| Scenario | Server | Asserts |
|---|---|---|
| `_ts_silent_master_next` | `silent_master` | presents for 105 s after the first unanswered datagram; it gives up after 75 s at the earliest (sector: 80 s) and 110 s at the latest; the message's OK is there; connection #2 only after the OK |
| `_ts_silent_sector_next` | `drop_sector_silent` | the same after the sector server goes silent |
| `_ts_silent_master_esc_next` | `silent_master` | Esc after 10 s: connection #2 within 10 s with nothing clicked (no message: recorded, not asserted) |

`_ts_silent_master` asks for an end within 90 s and is not changed by these. c33b2748a passes all three (2026-12-24).

### The whole route in one client process (`_whole_route`)

Login, world, dock, launch, a gate to another sector, chat, a sector connection lost during play, the return and the
logout, on the real clock (EnB-Next's Phase 7 exit row; named only, in no default set, no reference and no picture
comparison). `make_route.py` joins stored conversations (`sp_dock`, `sp_gate`, `ui_chat_rejoin`) into the recording it
plays and writes the server scenario beside it: `live` + `[Conversation]` + `[Drop]` at the 19th CLIENT_CHAT_REQUEST.
The joined recording holds the store's packets, so it stays outside every repository.

```
python tools/harness/make_route.py STORE/inputs/conversations tools/testserver/scenarios/live.ini .work/route
ENB_STATE_LOG=1-1000000 python tools/harness/e2e.py --binding native --exe EXE --testserver .work/route/whole_route.ini --out DIR run _whole_route
python tools/harness/route_check.py RUN_DIR --prove
```

The verdict is `route_check.py`'s `RES` line, not the runner's PASS. It checks:

- **the way, in order, on the right connection**: character, sector, recorded session, START and its answer, and for each
  part of the route the requests and answers its step list (`SERVER`) names; not every packet;
- **how often** the requests that move the route came (`COUNTS`), and exactly eight sector connections;
- **every sector request the test server compares with the recording** (not the contents of LOGIN, REQUEST_TIME,
  LOGOFF_REQUEST, STARBASE_AVATAR_CHANGE, DEBUG, nor master and global requests): it says when one is missing there, differs, repeats or passes
  over another. Only the lines in `KNOWN` may come, each once in its session; anything else fails;
- **the client's own account**: its messages (focus, rooms) and its state log (the views in order, a message box where
  the connection was cut and nowhere else in the game, the login window at the end);
- no crash: no `CRASH:` line, nothing in the run's `user/crashes`, no crash report in `client-stderr.txt`, and the client
  still there when `route_run.py` ends it (`e2e.py` looks only up to its last step; an end with a signal or a code other than 0
  also fails `route_run.py`'s run). A missing one of these files or the folder fails. On macOS and Linux the client
  never writes a `CRASH:` line, only the report. The `system` line of the output says where the run came from, by its own
  log; "not known" for a run off Windows from before `route_run.py` wrote it. **Not proved with a real crash of the
  client**: the signs are planted, their names and texts are read from EnB-Next's code;
- one client process started by the runner.

`--prove` damages copies of the run's own logs: each expected line out, requests changed, added or repeated, boxes, views.
Every copy must fail; it does not run on a run that fails. `note` lines are the known differences and the steps that
needed more than one click. Not covered: that the chat line is shown (pictures only), a server's own rules, sound, and
the client's own exit (the runner ends it at the login screen).

EnB-Next e9ec365fb, x64, passes twice (2026-12-27): `RES PASS 128/128 notes=12`, 272 of 272 damaged copies fail. The
twelve notes are the same in both. Six are requests the recording lacks, all met in stored retail runs too: a second
VERB_REQUEST for the last target (`sp_dock`, `sp_gate`), and SELECT_TALK_TREE after LOGOFF_REQUEST, the talk window
closing (`ui_chat_rejoin`). Six are chat requests that differ from the recording's: the first one of five sessions, in
its first two bytes, which change from run to run, and the scenario's own second line, "bye". The second run needed two
clicks at two of the character selection's Enter steps. A trial before them passed the checker of its day although its last
chat line went out before the client had reported its room; the scenario now waits for that report and the checker
requires the order.

### A late server (`[Late]`)

For a client that must keep drawing however late the server answers. The named answer waits; the server's loop does
not: other connections, acks and keep-alives go on. Without the section nothing changes. Each entry is a whole number
of milliseconds, 1 to 120000, of **real** time (not the server's clock), so `--pace gate` with `[Late]` does not start.

| Entry | What waits | While it waits |
|---|---|---|
| `Master` | ACK1, the answer to the first SYN1 of each master connection (UDP) | silent: nothing is sent to that client, its SYN1 resends get nothing |
| `Handoff` | every CLIENT_REDIRECT (UDP): also at a sector change | the connection lives: acks and keep-alives, no packet |
| `Sector` | the first message after each LOGIN, the world entry (UDP) | the same |
| `Auth` | the AuthLogin answer, GET and POST (TCP) | the OS's TCP only, no byte sent |
| `Avatars` | every GLOBAL_AVATAR_LIST (TCP); GLOBAL_LOGIN before it is not held | the same |
| `Ticket` | GLOBAL_TICKET (TCP) | the same |

What follows the held answer on the same connection waits behind it, in order. A request repeated meanwhile is not
answered again (over HTTP each request is its own connection, and each is answered after its own wait). A recorded
conversation's LOGIN replies that have delays of their own keep them from when the entry goes out. The log:
`late Sector: answer held for 8000 ms`, then `late Sector: answer sent after 8003 ms` (or `connection closed after
N ms, answer not sent`), and for the UDP entries `late Sector: meanwhile 3 datagram(s) sent to the client (acks,
keep-alives), no packet` or `meanwhile silent: ...`. Unknown entries, no value, an empty section, or `[Late]` with
`[KeyFault]`, `[Silent]` or `[Drop]`: no start.

Limits: `Master` does not see a client that gave up: over UDP nothing closes, so `answer sent` may go to nobody
(EnB-Next's client starts a new handshake with a new session number after 60 s, and that one is held anew). A clock
value in a held message is the one of the time it was built. A `[Replay]` recording runs on from LOGIN, so what fell
due during a `Sector` hold goes out at once after it. A second global request with the same opcode counts as the same
request. With a recorded conversation that has no session left, `Sector` holds the next answer there is. `[AuthLogin]
Answer=hang` or `refuse` goes before `Auth`. A run that ends during a hold leaves only the `held` line. e2e.py refuses
`[Late]` with `--det` or a virtual clock.

The client's side is `_ts_late_login.scn` (a probe, real clock), its frames `livequeue.py --from 'late \w+: answer
held' --to 'late \w+: answer sent'`.

Scenarios: `late_login` (Auth, Avatars, Ticket, Master and Sector 8000) and `late_none`, its comparison run (the
home world, no recordings). `late_sector` (Handoff and Sector 8000) is `live.ini` for a recorded conversation with a
sector change: `--testserver late_sector/sp_gate`, compared with `live/sp_gate`. `late_sector_80` is `late_none` with
Sector 80000, just inside EnB-Next's 90 s (above): its client enters the world, no message (run with `_ts_late_login`).

### A bad line (`[Line]`)

For a client whose reliable UDP must hold when datagrams are lost, doubled, late or overtaken. Every datagram between
the client and the master and the sector passes the line, on the server's side of the sockets (`src/line.h`); the login
server's TCP does not. Without the section nothing changes. Time is the server's clock, so it works under `--pace gate`:
with `--det` the delays are the client's virtual ones and two runs of a seed are the same.

| Entry | Value | What it does |
|---|---|---|
| `Seed` | 0 to 999999999, required | the decisions: from the seed and the datagram's number in its stream (direction, service, port), not from the order the system hands the sockets over in |
| `Loss` | percent, 0 to 90 | the datagram does not arrive |
| `Double` | percent, 0 to 100 | it arrives twice, each copy with a delay of its own |
| `Delay` | `MIN-MAX` ms, or one number; 0 to 10000 | how long it takes; a stream's datagrams stay in order |
| `Reorder`, `ReorderBy` | percent 0 to 90; ms | so many take `ReorderBy` ms more, and later ones pass them |
| `Direction` | `both` (default), `up`, `down` | the client's datagrams, the server's, or both |
| `Handshake` | 1 (default) or 0 | 0: the datagrams of the handshake port (SYN1 to ACK2) pass untouched |
| `Numbers` | ms, 50 to 60000 (none: off) | from START_ACK to the handoff the sector sends a chat line `line SESSION.N` so often, until the client types `/up end`: a scene types it 8 s before its end, since the client is stopped a few frames earlier or later in each run |
| `Length` | bytes, 20 to 950; only with `Numbers` | the numbered lines are filled up with words to this length. The connection sends 200 bytes a record, so a line of 900 is five records. The limit is the client's: it writes a chat line to its log through 1,024 bytes |
| `Fault` | `lose-up:N`, `double-up:N`, `lose-down:N`, `double-down:N` | the planted fault, above the connection's resends: the N-th chat message of the client, or the N-th numbered line |

Anything else in the section, no `Seed`, or `[KeyFault]`, `[Silent]`, `[Drop]`, `[Late]` or `[Log]` `Datagrams=1` (its times are
those of the reading; `line.log` has the datagrams) beside it: no start. The gate's
counts (section 9): a datagram of the client's counts when it is read, lost or not; one to the client when it leaves the
line, so a lost one never does and a doubled one does twice. `line.log` beside the server log has the settings and each
datagram's `in` (its copies and when each is due), `out` or `lost`; the planted fault is noted there only, so the
server's log looks as it would with a connection that lost or repeated the message.

`scenarios/NAME.line` holds a `[Line]` alone, for any scenario: `--testserver live+line_1/sp_gate`. `line_1` and
`line_2`: 5 % lost, 5 % doubled, 5 % overtaken, 20 to 80 ms, two seeds; `line_3`: 20 % lost, 50 to 300 ms; `line_clean`: no
fault, the numbered lines alone; `line_1_lose_up` and the three like it: `line_1` with a planted fault;
`line_handshake`: `line_3` with the handshakes. `long_clean` and `long_1`: no fault and the faults of `line_1`, with a line of 900
bytes every 150 ms, for `_line_long`.

All but `line_handshake` have `Handshake=0`, for today's clients: `UDPConnectionClass::Connect` waits for the handshake inside one
frame, in a `select` with a time-out, and the virtual clock does not move there except by the spin guard (contract
C-CLK-12), some 2 s real for 1 ms. A delayed answer takes minutes (2027-01-01: 117 ms in 185 s), a lost one, which
the client sends again after about 1 s of its time, half an hour or more. A client that polls its handshake from frame to frame, or a gate
that moves the clock in such a `select`, can take `line_handshake`.

The scenes are `_line_login`, `_line_gate` (a stargate jump, `live+LINE/sp_gate`), `_line_flight`
(`live+LINE/sp_flight`) and `_line_long` (`live+long_1/sp_gate`, judged against `live+long_clean/sp_gate`; 5 min); named runs only. **The judge is `line.py check CLEAN RUN [RUN2]`** (its docstring has the rules): a
run on a bad line is not compared with a stored one, for its times differ. Instead the run repeats itself in every
layer, the line did what its settings say, every chat message of the client's reached the server once and in order
(the typed `/up N` among them), every chat line of the server's is in the client's chat.log once and in order, and the
game ends in the state it ends in on the clean line. The planted faults must fail it. What it cannot see: a message
lost or repeated that is no chat line and leaves no trace at the end. Two clients' runs on a bad line are not
comparable either: the line is the same for both only until their datagrams differ, and from then on each meets other
losses.

**PASS means that no chat message was lost or repeated, not that the connection was healthy.** The x64 client of EnB-Next
a54bee5c0 has this fault and passed `line_1` to `line_3` in all three scenes, though `_line_gate` on `line_3` very probably met it: a record is lost, then a fragmented message's first
piece arrives after another of its pieces, then the lost record comes again. The channel's "expected" number then never
passes that first piece. Messages are still delivered, but the client asks for all later records again and again, and
4,096 records on it takes none any more, while the connection stays up. Two things show it:

- `_line_long` on `long_1` sends more than 4,096 records after the fault: the chat window stops, and `down` fails. Seeds
  1, 2 and 3 were tried on a54bee5c0 and all three stopped it, after 844, 840 and 793 of 1,310 lines. The first is kept.
  The repaired client (EnB-Next #491, 2a1f43ddf) passes all three.
- The judge's hint `swelling` (verdict HINT, exit code 3): more than 10 datagrams of 120 bytes or more from the client in
  some 10 s, above the clean run's number. The requests are encrypted and not read, so this is a sign, no proof. The
  mark comes from healthy runs, which had at most 4 (`line_3`); the stuck channel (`_line_gate` on `line_3`) had 45.

Selftests: `run.py selftest` (`line_selftest`: EnB-Next's connection on `line_handshake` and `line_3`), `tools/test_line.py`.

## 5. The world: a recorded sector entry

A scenario's `[World]` names a world file (`File`, under `.work/`: recorded game data stays out of git), made on
first use by `world_from_trace.py` from a recording in machine.py's recordings folder (`Capture`, decoded with
the store's `n7trace decode`, `tools/n7trace/`) and one of its sector connections (`Channel`). On the client's LOGIN the sector
sends the recorded server messages after the recorded LOGIN up to and with START; CLIENT_SET_TIME carries the
client's own LOGIN `time_sent` (its 4 bytes after the ticket) and the recorded server clock, so every recorded time
in what follows stays consistent; REQUEST_TIME is answered on that clock plus TestClock's milliseconds since LOGIN;
LOGOFF_REQUEST gets LOGOFF_CONFIRMATION. `scenarios/jupiter_karen.ini`: Karen's entry into Jupiter
(`session_2026-10-21_111654`, `proxy:61469#9`, 647 messages to START), the characters of `charselect_two`;
`scenarios/station_karen.ini`: her entry into the starbase Jove's Fury (sector 10701, `proxy:61469#7`, 334 messages
to START, STARBASE_SET among them; her ticket to 10701). The recorded messages name the recorded character (its
game id), so the slot's `Id` must be the recording's (Karen's 208841).

**Timed lines** (for load scenes: EnB-Next's `tools/crowd/crowd_scene.py` writes them). After the recorded lines a world
file may have `@MS s>c 0xOP NAME HEX`, in ascending order: the server sends each once, MS milliseconds after the LOGIN on
its own clock, not with the entry; a new LOGIN starts them again, a lost connection ends them (`the timed lines stop`).
The log marks them `(timed, due at MS ms)`, with the time they are queued: under `--pace wall` up to about 10 ms late. CORD
sends at most 64 KiB of new data a second and what the client's window allows, so a denser scene arrives later than the log
says, and with 4 MiB waiting a line is lost: look for `NOT SENT` after a load run. No start with an `@` line that is not a
number, not `s>c` or out of order, or in a scenario that does not serve the world file (home world, recordings,
conversation). A file without them works as before. `run.py selftest` checks it.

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
  time()); detnet_gate.txt's port numbers and the window handle in the input lines are the OS's. GLOBAL_CREATE_CHARACTER's
  padding behind the ship (bytes 512-538) is garbage too, masked since (section 10).
- **The Program Compatibility Assistant relaunches a client it thinks failed** (2026-12-16, §11): a client.exe that
  exits soon after it starts (killed at start-up, or WinMain's "already running" exit) can get a PCA resolver
  (`Microsoft-Windows-Application-Experience/Program-Compatibility-Assistant`, event 17 ResolverFiredEvent,
  `DetectorShim_ShortRunTime` and `DetectorShim_KernelDriver`), and PCA starts the same exe again a few seconds later
  through explorer.exe, without the harness's environment: no proxy keeps that client off the screen or answers its
  boxes, and no harness kills it. Twice that day the relaunch stopped at "Earth & Beyond is already running." on the
  user's screen. On this machine PCA is off since then (the user's decision: policy `DisablePCA=1` under
  `HKLM\SOFTWARE\Policies\Microsoft\Windows\AppCompat`, PcaSvc stopped). The harness guards against it anyway, for
  machines where it is on: a fresh mutex name per launch (no client of ours exits at once for a held one), and after
  each session a detached guard (clientrun.guard_relaunch) that for 90 s kills any client.exe starting from the
  instance's folder whose parent is not a harness (python, antprox), logged in the instance's relaunch_guard.log.
- A modal box before the d3d8 proxy (the terms box, WinMain's "already running") is on the user's screen and can hold
  the foreground; BM_CLICK does not reliably press a button of a dialog that is not active. With `D3D8SHOT_DESKTOP=off`
  the audio proxy (loaded before WinMain) answers them unseen (§11); without it e2e kills a client that shows the
  "Error:" box within 0.1 s and the run says CLIENT REFUSED TO START.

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
  A port's count is that of the socket that holds it now. The 2002 client keeps one UDP socket for the master and the
  sectors, so its port goes on counting from session to session; a client with a socket per connection can get a
  port back, and its new socket has read nothing. At each opening datagram the server asks the system which socket
  holds the port (`ClientGuard::udp_socket`) and starts the count again when it is another one, at what the port was sent since
  the last answer (the client holds during a sync, so that went to the new socket), with a line in testserver.out ("the client's UDP port N has another socket"); an accepted TCP connection starts at 0. Selftest:
  `run.py selftest` (`ports_selftest`).
- **The client** (detnet.c section 4): client.exe's `connect`, `send`, `sendto`, `recv`, `recvfrom`, `select`,
  `ioctlsocket` and `closesocket` imports are hooked (found by the slot's resolved address: client.exe imports
  ws2_32 by ordinal). A socket that connects or sends to the server is counted; its bytes sent make N. The client's
  first network read (select, recv, recvfrom, FIONREAD) after the virtual clock has moved sends the sync (T =
  `Detclock_Now_Ms()`, the one addition to detclock.c), reads the answer, and holds the read until each counted
  socket's bytes read + FIONREAD reach what the answer lists for its port (bounded at 2 s, logged as short). A
  `connect` to the server returns once the connection is made (loopback completes it from the server's backlog),
  so the client's next select sees it in every run. Not gated: authlogin.dll's WinINet (the account login).
  Both clients (detnet.c and EnB-Next's `net_gate.cpp`) take a socket that calls `connect` for TCP. A UDP socket that
  does so is therefore not held for its bytes, and its reads depend on real time. `detrun.py` refuses such a run: a UDP
  port the server counted that detnet.log never names as a socket of the client's is `gate_unwatched` in the run's
  health ("REAL TIME LEAKED"), and the batch fails. Behind a relay (`--front antprox`, an experiment) the server counts
  the relay's ports, which the client never names: the health line says so, and the batch does not fail for it. A client uses `sendto` and `recvfrom` under the gate.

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

What still differs, each attributed (section 10: what the exact comparison has since left out, and LOGIN byte
128 and bytes 528-538 explained):
- **Client bytes, not time**: GLOBAL_CREATE_CHARACTER bytes 87-103 (after the first and last names' NULs: what the
  client's buffers held; the server echoes them in GLOBAL_AVATAR_LIST 891-907), LOGIN bytes 96-103 (two heap
  pointers, the same value twice) and, ours only, LOGIN byte 128 (0x60 against retail's 0xB8 in every run) and
  GLOBAL_CREATE_CHARACTER bytes 528-538 (garbage in one run of three, zero in the others and in these retail runs;
  later retail runs send garbage there too, and the padding is masked now: section 10).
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
  loading outside the barrier's points). **Attributed 2026-12-16 (builder jitter; determinism-census.md, "The
  one-frame jitter and the slot click"):** the proxy's draws-stable signature, not the client. The "13 / 16 known"
  were the signatures seen since the click, not textures. At frame 5017 the client releases two 2D text textures
  and creates their successors (TextureBaseClass 0x94B020, on the main thread, the same frame in every run); the
  128x128 successor lands at the freed one's address or not as the heap (shared with real-time threads) has it, and
  the signature hashed the texture's pointer: same address, 'no change', stable at 5031; another, a new signature
  and stable only at 5108. The signature now uses the texture's creation serial: ts_account retail x5, one path in
  all five.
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

**Attributed (builder flight, 2026-12-16; determinism-census.md, the world's residue 7).** Not the gate, not the
time sync: the client entered the recording late. The loading screen presents once per packet
(`SpaceClientClass::Process_Packets`), and under the virtual clock each such Present cost a whole 60 Hz frame, so
session 2's 753 packets before START took the client to START_ACK 14.1 virtual s after LOGIN (the real clock: 6.8 s,
the recorded START at 6.66 s); the playback, paced from LOGIN, had flown most of the player's warp (8.2-15.0 s) by
then. (The final-gate shots do have 'Warp target reached' in the chat: the server's PrivateWarpState 8, not a line
of the client's own; the ship is elsewhere, Dist 1.73-1.85k.) Fixed in the clock layer
(`D3D8SHOT_CLOCK_LOADPRESENT`: the packet loop's loading Presents leave the clock) and in e2e (`wait-since` on a
server line counts virtual ms from its `t=`, recomputed until 60 frames before the target). With both, START_ACK
comes 6.9 virtual s after LOGIN and play1 passes (below, §11 of the test plan).

The earlier runs of the night, before the merge of clock2's layer (same gate): ts_charselect 6 retail runs, all
equal; ts_charcreate and ts_account without `D3D8SHOT_CLOCK_REBASE`: the creation and account pages' pixels differed
(1.1-1.2 M pixels, equal draw logs), LOGIN's TimeSent carried the host's uptime, and a model's turn on character
select (draws 164 / 169) its phase.

## 10. The client's garbage bytes: what the exact comparison does not compare

`baseline.py verify --exact` and `compare-runs` leave out the message bytes the retail client never wrote and no
server reads. The table is `tools/harness/pktmask.py` (`MASKS`), by message, field and rule, applied to retail and
ours alike; a byte belongs there only with both kinds of evidence below. Each scenario's line says what was masked
(`masked: LOGIN 24 bytes of 3 messages (22 differed)`; on a DIFF line in parentheses), and `compare-runs` ends with
the total; "differed" counts the masked bytes that were unequal between the two runs. A masked byte reads `--` in
the payload. `logcmp.py` masks none of them.

| Message | Field (payload bytes) | Rule | Why the client's bytes are garbage | Test server | Net-7 (r2935 and local changes) |
|---|---|---|---|---|---|
| LOGIN (received, 137 bytes) | `Name[28..35]` (96-103) | `pointer_pair`: only while `Name[0]` is NUL and the two halves are equal | `ClientTaskClass::Redirect_To` builds the packet on the stack with no `-GM_NAME`; `LoginPacketClass` then writes `Name[0]` and `Name[64]` only (`app/packets/pklogin.cpp`). The 8 bytes are one heap pointer twice, left on the stack | reads the ticket, TimeSent and the name up to its NUL (`main.cpp`; `playback.cpp` `on_login` bytes 64-67) | `Connection::HandleLogin` and `Player::HandleLogin` read `join_data` and `TimeSent`; nothing reads `login_data` (bytes 68-132) |
| GLOBAL_CREATE_CHARACTER (received, 539) | `first_name[20]` (77-96), `last_name[20]` (97-116) | `after_nul` | the creation screen writes the names with `Safe_Strncpy` / a NUL (`AvatarDescriptionClass`), which leaves what the buffer held; `Encode` sends all 20 bytes | keeps the 20 bytes and echoes them in the avatar list; reads up to the NUL (its log) | `AccountManager::CreateCharacter` reads them as C strings (`strlen`, the name checks, the SQL `AddData`); the avatar list is built from the database over a zeroed struct |
| GLOBAL_CREATE_CHARACTER (received, 539) | the padding behind the ship (512-538) | `unwritten_tail`: from 512 plus the length of the skeleton name at 277 (empty at creation) | `Get_Data_Size` is the ship's 194 plus 345, 27 bytes for a skeleton name, and `Encode` writes only what the name fills (client 0x864720, 0x864610; EnB-Next `legacy/enb/app/packets/pkglobalcreatecharacter.cpp`): the new packet buffer's old contents | `GlobalCreateCharacterPacket::read` takes and drops the remainder (EnB-Next `src/packets/session_packets.cpp`); `main.cpp` uses the galaxy, the slot, the name and the avatar | `GlobalCreateCharacter.unknown[27]` (`PacketStructures.h`, `Net7` and `Net7SSL`) is never accessed: `AccountManager::CreateCharacter`, reached from `HandleCreateCharacter` and `HandleAvatarCreateRequest` (UDP), copies `avatar` and `ship_data` and reads none of it |
| GLOBAL_AVATAR_LIST (sent, 1958) | the same two fields of each of the 5 slots (133 + 374 i, 153 + 374 i) | `after_nul` | the test server's echo of the row above | (writes it) | (builds the list from its database: `strcpy_s` into a zeroed struct) |

The `after_nul` rule compares the text and its NUL; a field with no NUL is compared whole. `unwritten_tail` compares
everything before the written data's end, the skeleton name and its NUL included; with no NUL in the 28 bytes from 277
nothing is masked. A message of another size is not masked at all.

**The padding behind the ship** in the 38 `ts_charcreate` runs saved by 2026-12-16 (30 retail, 8 client-exact), by
bytes: 512-523 the same in every run (`d4 43 b1 00` and zeros); 524-527 `00 44 c9 00`, and zero in five earlier runs of
both clients; 528-538 zero except in 5 retail and 2 client-exact runs, which hold the same shape of leftovers (two
equal 16-bit values among constants), no two retail runs alike. None of it is written, so the whole field is masked,
the part that has been constant too.

**Differences left compared** (every other payload byte that differed between two retail runs of 2026-12-16, in
`.work/detrun/final-gate` and in the det/gate, det/seed, det/tsrv and det/defset runs):

| Bytes | What they are | When they differed |
|---|---|---|
| LOGIN 64-67, REQUEST_TIME 0-3, CLIENT_SET_TIME | the client's clock (read by the server and echoed) | a run that took another path, or one from before the virtual clock and its rebase |
| LOGIN 104-107 and 108-125 | stale stack, but not random: a `time_t` of the client's wall clock and its date string (`03/16/04 12:00:20`); no server reads them (Net-7 names 108-125 `timestamp`) | with the wall clock (det/tsrv), a local time zone (det/gate before the UTC fix) or another virtual second |
| ADVANCED_POSITIONAL_UPDATE, AUX_DATA (sent) | the playback's times, rebased on the client's clock | with the LOGIN times |
| CLIENT_CHAT_REQUEST 0-3 (type 0x1E) | `PlayerID`, which is `rand()` after `srand(timeGetTime())` until the server's ID arrives (`client.h`) | another path or clock |
| VERB_REQUEST 4-7, STARBASE_AVATAR_CHANGE 12-23 | the object acted on, the avatar's position: behaviour | playback timing, wall-clock runs |
| MASTER_JOIN, GLOBAL_TICKET, SERVER_HANDOFF 16-23, GLOBAL_AVATAR_LIST sector (slot 2) | the server's own ticket and scenario | two builds of the test server |

**Ours' one difference stays a DIFF** (`test_pktmask.py` holds it), and it does not look like a field the
reconstruction forgot:

- **LOGIN 128** (0x60, retail 0xB8, every run). Bytes 128-131 are a pointer left on the stack, to the client's UDP message
  buffer (`udpconn.cpp`'s `Buffer`): 0x00BE96B8 in retail and 0x00BE9660 in client-exact, where the same five
  instructions (0x82D5E5, 0x82D9B2, 0x82DA79, 0x82DC06, 0x82DC34) refer to it. The difference is where client-exact's
  data lands.

GLOBAL_CREATE_CHARACTER 528-538 was listed here as ours' alone, with retail zero in every run. That came from too few
runs: retail sends leftovers there too (above), and the field is masked (EnB #705, closed as not planned).

**Measured** (2026-12-16's runs compared again, no new client runs; before the padding's row):

| Compared | Before | After |
|---|---|---|
| final-gate, retail-1 / retail-2 (26 scenarios) | 11 SAME; 3 with a LOGIN difference | 11 SAME; no payload byte differs in the 8,872 messages |
| final-gate, retail-1 / ours-1 (26) | 22 SAME; 3 with LOGIN differences | 22 SAME; LOGIN byte 128 only (10 messages) |
| `ts_charcreate`, retail / retail (det/seed S1 against S2, T1, T2; det/gate R c1 against c2, c3) | 0 of 5 SAME | 5 of 5 SAME |
| `ts_charcreate`, retail / ours (det/gate R c1 against O c1, c2, c3) | 0 of 3 | 0 of 3: 528-538 (c1), LOGIN 128 (c2, c3) |
| `ts_account`, retail / retail, one path of the slot click (det/gate R a1 / a3) | DIFF (LOGIN) | SAME |

With the padding's row (2026-12-16): the store's two retail `ts_charcreate` runs are SAME, and client-exact x2 against
them differs in LOGIN byte 128 alone, every shot, draw log and audio item equal.

The final-gate counts do not move because every scenario with a LOGIN difference there also differs in pictures, draw
logs or audio (section 11 of the test plan, items 1 and 2).

### The texture matrices' unread columns (draw logs, `drawmask.py`)

The draw logs have one such rule, `tools/harness/drawmask.py` (`MASKS`), applied by the exact comparison
(`baseline.py drawlog_exact_diff`: `verify --exact`, `compare-runs`, detrun) to retail and ours alike, under the same
review as `pktmask.MASKS`.

| Field | Rule | When | Why the device never reads it |
|---|---|---|---|
| a draw's `texm` `m` / `m_bits` (a stage's `D3DTS_TEXTUREn`, in `D3DMATRIX` order `_11 _12 _13 _14 _21 ... _44`) | `unread_columns`: the columns from COUNT on, elements `4r + c` for `c >= COUNT` | the stage's `TEXTURETRANSFORMFLAGS` is `COUNT1`, `COUNT2` or `COUNT3` (1-3), without `PROJECTED`; the flags and `TEXCOORDINDEX` are compared before any element | the fixed-function texture transform multiplies the stage's input, a row vector (the texture coordinates, or with `TCI_CAMERASPACEPOSITION` the generated camera-space position `x y z 1`), by the matrix and hands the rasterizer the first COUNT components of the result; component `c` is the input dotted with column `c` (`m[c]`, `m[4+c]`, `m[8+c]`, `m[12+c]`). So under `COUNT2` columns 2 and 3 (`m[2,3,6,7,10,11,14,15]`) are never read, whatever the input. `COUNT4`, `PROJECTED` (it divides by the last component passed on) and any other flags mask nothing |

**Evidence** (EnB-TestBench #38; `sp_land`, `sp_land_pld`, retail x2 each under `--det --testserver live/NAME`,
2026-12-16, `.work/p8b/det1`, `.work/p8b/texm_evidence.py`): 920 texm records compared (696 and 224). Every one has
`ttf` 2 (`COUNT2`); stages 0 and 1, `tci` 0, 1, 2, `0x10000` (camera-space normal), `0x20000` (camera-space position),
`0x30000` (reflection vector), FVFs `0x12`, `0x112`, `0x152`, `0x212`, `0x252`, `0x312`. One differs between the two
runs, in every pair and in both scenarios: draw 42's stage 1 (the launch pad's and the surface's effect: FVF `0x252`,
`XYZ | NORMAL | DIFFUSE | TEX2`, `tci 0x20000`, the camera-space position), at `m[2]`, `m[6]`, `m[10]`, `m[11]`,
`m[14]`, `m[15]`: bit patterns `0x04cf5c10` against `0x0104d1b0`, `0x04bd0050` against `0x04d30050` and the like, heap
and stack addresses read as floats (1e-36 and smaller), never written by the client. All six lie in columns 2 and 3; the
same draw's columns 0 and 1 and every other draw's whole matrix are equal, and the shots are pixel-equal (9 and 4).
With the rule both scenarios are SAME, retail against retail (`unread_columns` is the only rule; `test_baseline.py`
`TextureMatrices` holds it: an unread element differing is equal, a read one or other flags is not).

### Declared deviations (not masks)

A mask says a byte is garbage in both clients. A **deviation** says one build sends something else on purpose, and it
is never a mask row. `tools/harness/deviations.py` applies it, after the masks:

- **Who declares.** The build: a native client's `contract.json`, `"deviations": [...]`; for a build that writes none,
  its entry in `tools/harness/deviations.json`, keyed by build kind (`next-transitional`, `next-transitional-x64`, `next-portable`, from the
  window tag e2e logs) and exe file name. A `contract.json` replaces the table.
- **Where it applies.** The declaring build against retail or client-exact, as the entry's `against` lists. Never a
  build against itself or another run of it, never to client-exact (it must match retail's layout byte for byte), never
  retail against retail. Only the named bytes, only in messages the client sends, and only while the declaring run's
  bytes are what the rule says (`zeroed_after_nul`: zeros after the first NUL, the text and NUL equal in both;
  `zeroed`: zeros).
- **How it reads.** `SAME (N declared deviation(s))`, N the entries that covered a difference; the line and the totals
  count the bytes and messages and show the entry's reference. `compare-runs`, `verify --exact` and detrun count these
  apart from SAME. A DIFF line shows what was declared beside what still differs.
- **Review.** Adding or changing an entry goes through the same review as `pktmask.MASKS`, and cites the client's own
  record of the deviation (for EnB-Next: its migration ledger row).

| Build | Message, field (payload bytes) | Rule | Against | Reference |
|---|---|---|---|---|
| next-transitional, `enb_transitional_client.exe` | LOGIN (received, 137 bytes) `Name[65]` (68-132) | `zeroed_after_nul` | retail, client-exact | EnB-Next 6568256db, `docs/migration/ledger.md` row "LOGIN name bytes": without `-GM_NAME` retail sends 0x40 bytes of stale stack after the empty name; nothing reads past the NUL |

## 11. Several clients at once (2026-12-16, builder par)

Until 2026-12-16 every client run took the host-wide client lock alone (`C:\EnBDevelopment\EnB\.work\coord\clientlock.py`),
so a battery's runs went one after another and the builders' batteries queued behind each other on the one lock.
`detrun.py --parallel N` now runs up to N clients at once on this machine, each against a test server of its own,
under the virtual clock and the network gate, with results byte-equal to serial runs (the proof below).

**What keeps each run its own:**

| Shared thing | How a parallel run gets its own |
|---|---|
| The server's addresses and ports (3800, 3805, 3801/3101, 3500/3102, the control port 3899) | Each test server binds all its listeners on a loopback address of its own, a random one of 127.100-254.x.y (§3): the same ports on different addresses, and no address a finished run's client still knows. (The panel listener, when a scenario routes a panel to it, is on 127.0.0.1 at an OS-picked port, §4.) The client learns its server through its environment (`DETNET_*`), and the server takes the game's datagrams and connections from that client only (§3). |
| The client's folder, exe, ini and output files | An instance each (`clientrun.py`: `CLIENT_DATA_ROOT\inst\NAME`; detrun names it `NAME-LABEL` with `--parallel`), restored from its pristine snapshot at each start. The d3d8shot logs of the default set show the client writes only into the instance's own folders: `enb_client.log` and `chat.log` in its release folder and `login.ini`, `shortcut.ini` and `player*_options.ini` in `Data\client\output` (its own copy). The other `Data` folders are junctions to the shared install and only read. |
| WinMain's mutex `enb_mutex_lock` (a second holder: "Earth & Beyond is already running.", a modal box before any proxy, and exit) | run.py's `start` gives the instance's copy of every client it starts a fresh mutex name at every launch (`Inst.own_mutex`: `enb_mutex_XXXX`, same length, one no live process holds, printed with the client's pid), retail's and the exact image's copy too (antprox, which renamed retail's in memory, is not in these runs). A name per instance was not enough: an earlier client of the same instance, or a relaunch of one, held it (2026-12-16 11:19-11:27). Retail's renamed copy is stamped a second older than the source, so the next `prepare()` copies the original back for an antprox run (antprox knows retail by its bytes). The name is read only by that one `CreateMutexA`; nothing a test compares holds it. `ENB_OWN_MUTEX=0` turns it off. |
| The debug-message port (`-ENABLE_MESSAGES`) | A port of each launch's own: `clientrun.message_port` picks a free one (20000-29999) and the d3d8shot proxy makes the client's bind of 9999-10009 on it (`detnet.c` section 5; another free one if it was taken since), writing it to the run's `msgport.txt`. `msglisten.py --port-file` reads it, and the proxy holds the client at its splash until msglisten is connected: without a listener the client drops its start-up reports, "Server initialized & ready to go" among them, which failed runs on a loaded host (#46). |
| The frame counter, schedule and stamps (framesched) | A named mapping per run (`enb-frame-<pid>-<ns>`), files in the run folder. |
| The output folders | detrun's batch folder has one folder per run label; e2e's session folders are made with `makedirs` and a counter, so two sessions in one second do not share one. |
| Not separable | A live Net-7 database (battery.py, `--live`): such runs stay exclusive. (The Creator's `Avatar<N>.dat`, Common AppData, was here until 2026-12-17: the d3d8shot proxy now opens them in each run's own folder, `D3D8SHOT_CREATOR_DIR`, section 12.) |

**The lock** (`tools/harness/clientlock.py`, installed over the coordinator's copy 2026-12-16; the old one kept as
`clientlock.py.bak-20261216-exclusive`): `clientlock.py ID -- CMD` holds the machine alone as before; `clientlock.py ID
--slot -- CMD` takes one of `ENB_CLIENT_SLOTS` (4) slots for a run that needs no screen of its own (replayed input, its
own instance and test server). The slot holders hold `client.lockdir` as a group, so an older copy of the script waits
for them as for any holder; waiters take the lock in the order they came (`client.queue`, one ticket each; slot
requests share; a ticket is a file created once and kept fresh by its time stamp); holders refresh their time, so a
battery longer than 25 minutes is no longer taken over as stale. A holder is taken over only when its process does not
exist, seen twice 2 s apart (never by age, never on an owner file that cannot be read just then: the old script's
`tasklist` check once failed and ran a client beside a live holder). detrun takes a slot per run with `--parallel`,
the whole lock without it, none with `--no-lock`. The first slot version (installed 08:56) replaced its ticket files
with `os.replace`, which Windows refuses while another process reads the file: four waiters died of it (flight's P6a
and W1a, jitter's defset retail-1 and ts-miles2 retail-2) before the retry (09:33) and the rewrite (10:10); a hammer test
(`test_clientlock.py`: six processes taking exclusive holds and slots at random, heartbeats rewriting the owner file, a
reader holding the lock's files open) checks that an exclusive hold is always alone, slots never exceed N and no
waiter fails. It found one more: a released hold whose owner file a reader had open stayed behind, naming a live pid,
and every waiter waited on it; removals now retry.

**The user's desktop.** A run must not take the foreground, the keyboard focus or the mouse from the person at the
machine, nor put a window in front of them. `deskguard.py` watches every e2e session from outside (the foreground
window's process, the focus and capture of the foreground thread, the cursor clip, the client's top-level windows and
whether any part of one is on a monitor; `desktop:` lines in e2e.log, a summary line at the end). With replayed input
(`D3D8SHOT_DESKTOP=off`, set by `use_proxy` and `use_native`) it also hands the foreground back to the window that had
it, or to the desktop, when a client gets it all the same (the run still counts as TOUCHED), and:

- from the client's first instruction (mss32log.c, the audio proxy: one of client.exe's own imports, loaded before
  WinMain): the terms box and WinMain's message boxes are answered IDOK and never shown (d3d8shot's D69 rule, which
  only applies from its own later load; `early_dialogs.log` lists each); top-level windows are created off the
  screen (past the right edge of the virtual screen, x + 5184 here) with `WS_EX_NOACTIVATE`, so the system never
  hands them the foreground when another window closes; `ShowWindow` and `SetWindowPos` do not activate; a `SetFocus`
  that leaves the client in the foreground gives it back to the window that had it (WinMain's SetFocus did that in 3
  of 4 starting clients, 11:35);
- from the d3d8 proxy's load (d3d8shot.c `Hook_Desktop`): the same for windows made later, and `SetCapture` /
  `ReleaseCapture` do nothing (retail imports SetCapture; the windows are off-screen, so the real cursor is never over
  them either);
- at launch: STARTUPINFO `SW_SHOWNOACTIVATE` (run.py); the client and its test server in the harness's job object with
  KILL_ON_JOB_CLOSE (`clientrun.job`), so they die with the harness however it ends; a client showing WinMain's "Error:"
  box (a run without the audio proxy) is killed within 0.1 s and the run says CLIENT REFUSED TO START
  (`clientrun.watch_refused`); every client.exe still running from the instance's folder is killed before a start
  (`Inst.kill_stale`); after the session a detached guard kills, for 90 s, any client.exe starting from that folder
  whose parent is not a harness (the compatibility assistant's relaunch, §7).
- `click_agree` (a run without the audio proxy) moves the terms box off-screen and presses its button with
  WM_COMMAND / BN_CLICKED: BM_CLICK fails on a dialog that is not active.

A windowed client also writes its own gamma ramp to the real display, off the screen too, and leaves it there when it
is killed. `rampguard.py` puts the display's own ramp back within some milliseconds (one guard per machine, started
before a client, with a `ramp guard:` line in e2e.log).

`D3D8SHOT_DESKTOP=on` keeps the old placement. A separate desktop (`CreateDesktop`, STARTUPINFO `lpDesktop`) was not
needed and not tried: off-screen windows present and capture normally (the back buffer is read before Present).

What was measured on the way (deskguard), each now covered: the serial retail run of 07:41 (before any of this) never
took the foreground, but its 1286 x 1053 window covered the screen's top-left corner for the whole run; a terms box
shown before the proxy was on the screen and, when Windows let it (the person idle past the foreground lock timeout),
held the foreground and the focus (16 s in one parallel start, 11:10), and in 5 of 8 parallel starts was never
dismissed (BM_CLICK); WinMain's SetFocus took the foreground in 3 of 4 starting clients (11:35); an off-screen client
got the foreground for 35 s when another program's window closed (11:40); and the compatibility assistant relaunched
two instance exes through explorer, whose boxes the user saw (§7).

**Proof (2026-12-16 11:43-12:09, the code merged with main at b1f0f95 + 0b2bfbe + fd46672; `.work/par/p3` of the par
worktree).** Serial references (each run alone under the lock), then four clients at once in slots, every parallel run
compared with the serial run of its scenario and exe by `baseline.py compare-runs` (every shot and pixel, draw log with
texture matrices, audio item with its frame, packet both ways):

| What | Result |
|---|---|
| Serial, `_det_login` (fixed frames 3000, 4650, 4700), `ts_charselect`, `world_entry`: retail 1 / retail 2, ours 1 / retail 1 | all SAME (3 shots + 65 audio items + 3 packets; 3 shots + 193 items; 1 shot + 198 items) |
| 4 at once, mixed: `_det_login` retail, `ts_charselect` ours, `world_entry` retail and ours | 4 / 4 SAME |
| 4 at once of each scenario, retail 2 + ours 2 | `world_entry` 4 / 4, `ts_charselect` 4 / 4, `_det_login` 4 / 4 SAME |
| deskguard, all 22 runs | untouched in every one (no foreground, focus, capture, clip; no window on a monitor) |
| Who started each client (a watcher over every client.exe on the machine) | every one of these runs' clients: its python harness |
| Health (detrun) | no barrier timeout, no gate byte lost, no late step, no hold given up, in any run |
| A harness killed 4 s after its client started (12:07:45) | its client and test server gone within 3 s (the job); nothing relaunched in 2 minutes; no compatibility-assistant event |

Wall time against client time: 4 `world_entry` at once 39.4 s (157.1 s of client time, 4.0 x), 4 `ts_charselect` 37.0 s
(4 x about 38 s), 4 `_det_login` 97.5 s (389.5 s; its 85 s are fixed). Load with 4 clients (`hostload.csv`): their working
sets 0.36-0.51 GB together (0.1 GB each), the machine's available memory 6.9-10 GB (other builders' runs included),
the clients' CPU 1.6-5.6 % of the machine on average (peaks 8-20 %), the machine's 30-55 % on average with the other
builders. Memory and CPU leave room for more than 4; `ENB_CLIENT_SLOTS` raises the slots.

**The default set at N=1 against N=4** (2026-12-16 12:10-13:07, the same code; `.work/par/p2`): the 26 scenarios under
`--det --testserver replay`, retail 2 + ours 2, one session per run, first all four at once (`--parallel 4`), then one
after the other (each holding the lock alone):

| | N=4 | N=1 |
|---|---|---|
| Client time (the waits for the lock left out) | 596 s of wall time for the four | 2380 s (595, 595, 598, 591) |
| retail-1 against retail-2 | 26 / 26 SAME | 25 / 26 (play1) |
| ours-1, ours-2 against retail-1 | 46 / 52 (play1, play1_windows, play6 each: LOGIN byte 128, ours' known difference) | 45 / 52 (the same, and ours-2's quit_menu) |
| Health | ours-1: 1 loader-barrier timeout, otherwise nothing | ours-1: 1 loader-barrier timeout, otherwise nothing |
| deskguard | untouched (9423-9425 samples each) | untouched |
| Load | the four's working sets up to 0.77 GB, available memory down to 8.8 GB; the clients 6.9 % of the CPU on average (peak 24 %), the machine 35 % | 0.2 GB, 1.7 % |

So 4.0 x faster, and the parallel table is the serial one. The cross-comparison (each N=4 run against each N=1 run) puts
the two cells that differ on two serial runs, not on the parallel ones: the four parallel runs are SAME against serial
retail-2 (26 / 26 each, ours but for the LOGIN byte) and against serial ours-1 (ours 26 / 26); serial retail-1 differs
from all of them in play1 only (draw 245's texture matrix m[9], 0.004319127 against 0.004319187, pixels equal), serial
ours-2 in quit_menu only (draw 0's view[1], -0.104026 against -0.1040259: 6119 pixels). Neither run has a late step, a
given-up hold or a lost gate byte; a last-place float difference of this kind is left in the serial runs (test plan §11),
and parallel runs did not add one. The loader-barrier timeout came in one ours run of each mode and changed nothing
compared.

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

The hold closes it. This branch first had its own (the client held at the frame e2e had read up to, plus the offset); main's hold (builder jitter, merged 2026-12-16: `framesched.py`, d3d8shot.c `Hold_Wait`, the limit `due() - 1` outside a wait and the client's frame + 30 inside one) solves the same lateness for the serial runs' one-frame jitter and is the one kept: the parallel proofs below ran on it. detrun's health line counts e2e's late steps and the holds given up (`schedule: hold after frame N given up` in d3d8shot.log) with the barrier timeouts and lost gate bytes; each is 0 in a sound run.

## 12. The live sets on the test server (phase 8)

The live sets (test-plan section 4.11: the station sets sb_*, the space sets sp_*, the creation and account screens
ui_*) ran on the real clock against the local Net-7 through antprox. Phase 8 moves them here, under `--det`, so that
retail against retail is exact and another client is compared byte for byte. Two things stood between them and
`--det`, and both are changed:

1. **The server.** Net-7 is not deterministic and its state drifts (B-08: the database between runs, the job board,
   mob death distance, tick timing, server-side randomness in loot and combat).
2. **The pilot steps.** `walk-to`, `face`, `hold`, `rdrag`, `pose-mark` and `expect-pose` steer by the proxy's camera
   file on the real clock and post their input at once (`e2e.Pilot`), so where each input lands depends on the host's
   pace (test-plan section 2.3). Every station set walks (`_sb_home`), and sp_flight steers. B-31 was the same kind of
   fault one level down: antprox placed ours' inputs by the wire's estimate and retail's at its own frames.

### The choice: recorded conversations, keyed on the client's messages (the plan's option (c), mostly (a))

The server side of a live scenario is a **recording of one run against Net-7, played back keyed on the client's
messages**; the test server's own scripts answer only what a recording cannot hold (the login and character select,
the master's redirect, the clock, the log-off). Not an emulation of Net-7's features.

Why, from the old store's live runs (`C:\EnBDevelopment\baselines`, retail-249f8524, station and space sets of
2026-12-14 / 15, their antprox logs):

- **Station sets are request and answer.** sb_talk: STARBASE_REQUEST -> TALK_TREE; SELECT_TALK_TREE -> TALK_TREE_ACTION
  (and TALK_TREE, AUX_DATA). sb_buysell: the vendor's TALK_TREE_ACTION brings 46 ITEM_BASE and AUX_DATA; each
  INVENTORY_MOVE brings AUX_DATA, MESSAGE_STRING, PRIORITY_MESSAGE, CLIENT_SOUND. Room changes and the avatar's
  position reports (STARBASE_AVATAR_CHANGE, 54-119 a scenario) get no answer. Net-7 says nothing by itself in a
  starbase but for its time sync.
- **Space sets are not.** sp_warp's 10 s: 70 ADVANCED_POSITIONAL_UPDATE, 20 OBJECT_EFFECT, 19 OBJECT_TO_OBJECT_EFFECT,
  17 CLIENT_DAMAGE, 17 linked effects, 21 AUX_DATA: a mob attacking on Net-7's own ticks, the warp's positions on
  its clock, combat rolls. Emulating that (b) means rewriting Net-7's combat, effects, movement and item logic per
  set, with its randomness, and every set has some (vendors' item tables, jobs, refining and manufacturing results,
  talk trees, gates, docking, landing): months, and a second implementation whose differences from Net-7 would show
  as differences in what the client draws. A recording holds all of it as Net-7 sent it once, randomness included:
  the roll is pinned by being recorded.
- **What the client sends under `--det` repeats.** The control runs of phases 3S-6 give the same client messages
  every run (test-server.md section 10: every byte but the masked garbage); a recording keyed on them is answered
  the same way every run.

**How the recording is keyed.** The client's messages in the recording are sorted into:
- *triggers*, every client message but the ones below: each one in the replay is matched to the next recorded
  trigger with its opcode, and releases the server messages that followed that trigger in the recording (up to the
  next trigger), each at its recorded delay after it on TestClock (so under the gate: at a fixed virtual time after
  the client's message, whatever the host's pace);
- *chatter*, never matched: STARBASE_AVATAR_CHANGE (the avatar's position, 0x9D / 0x9E) and DEBUG by default, more by
  a recording's `chatter` line;
- *scripted*: REQUEST_TIME (answered with the recorded server clock plus TestClock since LOGIN, as section 5's
  world does; the recording's own answers are dropped) and LOGOFF_REQUEST (LOGOFF_CONFIRMATION). The session's first
  CLIENT_SET_TIME carries this client's LOGIN time, as section 5's.
- LOGIN begins the next recorded sector session; what followed the recorded LOGIN is the entry.

**A client message the recording does not have.** Matching is in order, by opcode; the payload is compared and a
difference only noted in the server's log (`conversation: SELECT_TALK_TREE is trigger 3: 4 replies; 2 of 12 bytes
differ from the recording's, the first at 4`). A trigger with the next recorded trigger's opcode takes it. One that
repeats the last matched trigger with the same payload (a click repeated until its answer came) is a *repeat* and
gets nothing, as Net-7 answered it once in the recording. Otherwise up to `lookahead` (8) recorded triggers may be
passed over to reach one of its opcode (the recording had a repeat this run does not), preferring the one whose
payload is the client's; the passed ones' answers are never sent, and the log names them. Anything else is *not in
the recording* and gets no answer: the scenario then fails at its next wait, or the comparison shows it. So:
- **retail against retail** under `--det`: the same messages, the same matches, the same answers at the same virtual
  times: exact, or a determinism leak to attribute (test-plan section 2.4);
- **client-exact or the transitional client**: a message it sends differently is matched by opcode all the same and
  its difference is in the packet comparison (the client's message is compared both ways, as for every scenario on
  this server); a message retail never sent, or one missing, shows as a passed or unexpected trigger in the server's
  log and as a DIFF. The recording is retail's: it is the oracle for what the server says, as retail is for what the
  client does. A client that leaves the recorded path is a finding, not a recording to make again.
- **the old verdicts' faults**: Net-7's drift (B-08) and its timing are out (the recording is fixed; Net-7 runs only
  to make a recording, from the store's database state, put back before each recording run as e2e's `--db-snapshot`
  does); antprox's input placement (B-31) is out (no antprox in the replayed run; the input is by frame).

**What the recording is made from.** `e2e.py --live --retail --db-snapshot N --antprox-arg=/DUMP:0000,...,00ed run
SCN` against Net-7 as the old runs were (the real clock, the old live Pilot): antprox-rs's `/DUMP` (RS27) logs every
message's payload on the sector link both ways, the server's as the client received them (after antprox's
mitigations). `conv_from_antprox.py` writes the conversation: `conv 1`, `session LABEL SECTOR`, `MS c>s|s>c 0xOP NAME
HEX` (ms since the session's LOGIN, antprox's clock), antprox's own Net-7 messages (0x2000 up) left out. One
recording per scenario: each scenario is its own session on the test server (`--testserver live/SCN`), so no
scenario's state depends on another's (the old sets chained them: sb_refinery made the Iron sb_buysell sold).
Recorded on the real clock, the client's chatter and the timing of its requests differ from a `--det` run's; the
triggers and their order do not, which is what the keying needs (a client message whose count varied with the
real clock, the click-untils, is what the repeat and pass-over rules are for).

**The database-state inputs** (`inputs/db` in the store) stay: they are what a recording is made from, and
`slots_from_db.py` makes character select's slots (`scenarios/live.ini`) from them as Net-7's AccountManager builds
its avatar list. The conversations go to the store as inputs (`inputs/conversations/SCN.conv`, hashed in its
manifest as `baseline.py inputs` does for the rest); until then they are under `.work/testserver/conv/`.

**The pilot steps by frame** (`framepilot.py`). Under the frame schedule the pilot steps run in lock-step with the
client: the client is held at an even frame F (the hold, `framesched.Schedule.manual`: the limit moves only by the
pilot), the camera file then holds F's view (d3d8shot.c writes it at every even Present, before the hold), the loop
decides from that pose, its input is queued for F + 1 and the client let go to the next even frame it must see. The
loops are `e2e.Pilot`'s with every duration a count of frames; `face`'s shortest pulse is 4 frames with a smaller
offset (Pilot's 0.04 s at the full offset would be 2 frames and 8 degrees). The step's end is the anchor of the next
step. `hold VK until SOURCE PATTERN` on the client's messages (no frame stamp) checks with the client held after
50 ms of real time. `ENB_E2E_FRAMEPILOT=0` keeps the live loops. `test_framepilot.py` drives it against a simulated
avatar (arrival, the same input in two runs).

**Pieces**: `src/conversation.{h,cpp}` (the script: loading, trigger groups, matching; `testserver_conv_test`),
`src/conv_controller.{h,cpp}` (the sector's side: matches, replies on TestClock, the scripted answers, a log line per
match, pass, repeat and surprise), `scenarios/live.ini` + `run.py`'s `live/NAME`, `conv_from_antprox.py`,
`slots_from_db.py`, `tools/harness/framepilot.py`. The server's log is in the antreplay format ('received NAME' /
'sent NAME'), so the live scenarios' steps match it as they matched antprox's named lines.

**Two corrections from the first runs.**
- *The entry goes at once.* Replayed at their recorded delays, LOGIN's replies arrived on the virtual clock later
  than the client's load wanted them (their pacing was Net-7's packet pump on the real clock). The recorded entry, up
  to START, is now sent at once, as section 5's world is; what follows START keeps its delays from START.
- *The ticket is Net-7's bytes.* The client names its options file by the id it reads from its ticket
  (`player117440576_options.ini`: Net-7 writes 0x40000007 big-endian, the client reads 0x07000040). `_login_space`
  waits for that file, so the live account's tickets carry Net-7's bytes (`TicketCharacterId`, slots_from_db.py).
  Before that, every sp_* run read `player73741831_options.ini` and failed at the login.

### What is still not exact, attributed (2026-12-16)

None of these comes from the test server: in each pair the server's log is the same line for line, time column
included, apart from LOGIN's masked bytes, and the inputs (e2e's frames, the proxy's `input:` lines) are the same.

1. **The station's avatars draw in one of two orders** (sb_buysell, sb_jobs_accept, sb_vendor; #37): attributed
   (builder leaks, 2026-12-17). The skin renderer's categories are decided by `Equal_Material`, which compares
   material CRCs that hash the texture mappers' pointer values (retail `VertexMaterialClass::Compute_CRC`
   0x92ED00): heap addresses decide whether a polygon renderer joins another avatar's category, and the order
   follows. Not stabilised in the layer (a deterministic heap for every thread, and a layout client-exact shares
   with retail); the exact compare accepts the skin block in another order when it holds the same draws
   (`baseline.py` `skin_block_reorder`, a reviewed rule; the pixels stay exact). docs/determinism-census.md, "The
   station's skin draws".
2. **Quiet waits that moved: a lost D3D device, not the loader's file opens** (Open-EnB/EnB-TestBench#36, builder
   leaks, 2026-12-16). The login shot at 956 / 964 / 976 for 967 (rep3), the talk window's anchor at 5126 / 5132 for
   5138 (rep4) and probe37's g3-1 (play1's later scenarios 101 frames off) are each a 1.7-2.2 s main-thread sleep at
   one frame: `DX8Wrapper::End_Scene`'s `Sleep_Ms(200)` after a failed Present and `KernelClass::Run_One_Cycle`'s
   task-interval sleeps while the client cannot render, which moved the virtual clock. The device was lost by the
   host: the eight clients running at 20:42 (builder live's rep4 sb_talk and sp_flight, three each; probe37's g3-1,
   two) all show it at the same real tick (411165937), each at its own frame; rep3's at 20:34 likewise. The
   loader's file opens do not move: under the loader barrier they are stamped with the frame whose barrier waits
   for them (it runs before the frame count moves), and their per-frame multiset is equal in every run (16 CPU
   burners beside 10 clients too). The extra opens of rep3's frame 196 are the login page's textures reloaded by
   the client's reset. What changed: the proxy waits a loss out
   inside the failed Present under the virtual clock (no sleep reaches the client), logs every failed Present and
   Reset, and detrun counts `device_lost` (capture runs such a run again: the reset itself falls at the host's
   frame and changes what follows); details in docs/determinism-census.md, "Lost devices".
3. **sp_flight's warp end: the same lost device, not Miles** (#42). In rep4 the three runs met the loss of 20:42 at
   frames 11537, 11538 and 11546 (a 1701 ms main-thread sleep in each). WWAudio's delayed-release pass due at
   202220 virtual ms then ran at the first Present past it in each run's shifted clock, and that pass frees the
   voice line `1645_00J_021se.mp3` and `warpexit_06.wav` (the `pause` / `pause` / `close` events at 11538, 11539,
   11547); `expect-pose moved` then saw the ship move at other frames and `warped` was taken at 11610 / 11636 /
   11644. C-AUD-6 is not the cause: the retail client imports no `AIL_register_*_callback` and no `*_status`
   function (its only Miles callbacks are the file callbacks), so no end-of-sound or status reaches it on real
   time; mss32log already answers position, length and loop-count queries from the virtual clock.
4. **sp_land, sp_land_pld: unread texture-matrix garbage.** Draw 42 (the launch pad's and the surface's effect) sets
   stage 1's texture transform with D3DTTFF_COUNT2 and camera-space-position texgen, so the device reads the matrix's
   first two columns only. The unwritten elements m[2], m[6], m[10], m[11], m[14], m[15] hold pointer-like stack values
   (0x07xxxxxx, 0x0cxxxxxx) that change from run to run; the pixels are equal. That is garbage the client never reads.
   Since 2026-12-17 a reviewed draw-log rule leaves them out (`drawmask.py`, section 10's "The texture matrices'
   unread columns", EnB-TestBench #38): both scenarios SAME.
5. **A comparison fault, fixed (logcmp.py).** The server's own loopback address was masked in every payload, and a
   recorded ITEM_BASE (sb_vendor) holds `04 00 00 7f` by chance: masked in the run whose server sat at 127.0.0.4 and
   not in the other, it read as a difference in a message the server sent. The address is now masked only in
   GLOBAL_AVATAR_LIST and CLIENT_REDIRECT, byte-aligned. Stored runs are unaffected (none held such bytes).

Not moved on 2026-12-16, each for its own reason (all taken up on 2026-12-17: "The remainder" below):
- **sb_vault_ops**: the vault's withdraw drag (`down`, a quiet wait, `up` 90 frames later) sends no INVENTORY_MOVE
  under `--det`, in every run; the deposit drag before it does.
- **sp_land_cam7, sp_land_pld_all**: their recordings failed on Net-7.
- **ui_chardecal_secret**: every client crashes in the decal library (its expected result); no exact baseline is
  stored for a crash.
- **ui_charcreate, ui_charname, ui_charcreator**: character creation needs the global server's answers recorded
  (Net-7's name refusals), the created character's entry, and the Creator's `Avatar<N>.dat`; `ts_charcreate` covers
  UI-01's path.

### Variants of a recording (2026-12-22)

A scenario that needs a server state the recording does not have, but that differs from it in a few field values,
takes a **variant**, not a second recording: `tools/testserver/scenarios/NAME.variant` names the base conversation,
one or more of its server messages (session, time, opcode, name and the payload's SHA-256) and the fields to change,
each with its recorded value. `--testserver live/NAME` builds `.work/testserver/variant/NAME.conv` from the base
(`conv_variant.py`); any other payload or recorded value, or a message not found exactly once, refuses the run. A
name without a `.variant` file is served as before, byte for byte. The C++ server is not changed. What can be changed
today: the `Visible` flags of the ManufacturingLab's categories, the decal indices of a DECAL message, the two fields that
Net-7 leaves out of a JOB_ACCEPT_REPLY, and an AUX_DATA not sent, replaced by a chat line or followed by a JOB_DELETE.

**Where sb_manufacture carries them.** `ManufacturingLab.PrimaryCategories` is 2 primaries of 5 categories of 5
subcategories, each subcategory `Name`, `ID`, `Visible` (EnB-Next's `aux_manufacturing_lab_schema`). The manufacturing
object is GameID `0xC0000006`. Every AUX_DATA of it in sb_manufacture and sb_manufacture_make decodes with that
schema to the last byte.

| Message (session antprox#1) | What it says of the categories |
|---|---|
| the create, 856 ms, 796 bytes | names and IDs; **no `Visible` value** (the client's default: false) |
| 76671 ms, 152 bytes: Net-7's answer to the first click in the window | `Visible` for all 50, every one `01` (the unnamed slots too) |
| the other five | nothing |

In the 152-byte payload (offsets from the payload's first byte, the GameID), primary `p`, category `c`, subcategory
`s` is the byte at `19 + 68p + 13c + 2s`: 19 to 79 for primary 0, 87 to 147 for primary 1.

**sb_manufacture_visible** sets 45 of them to `00` (the variant file's header gives the pattern and why). Its
conversation is otherwise sb_manufacture's. Scenario `tools/harness/e2e/sb_manufacture_visible.scn`, named only.
Retail passes 2 of 2 with equal runs (2026-12-22): one, three and two buttons (two under Weapons too), packed from
the top, and the hidden rows do nothing. Nothing is stored for it: run retail in the same batch as the client under test
(`detrun.py sb_manufacture_visible --det --retail 1 --ours 1 --testserver live/sb_manufacture_visible`).

### The replies to Accept Job (2026-12-30)

JOB_ACCEPT_REPLY (0x0096) is JobID, AcceptStatus and SecondsRemaining, 12 bytes. Net-7 sends the JobID alone, whether the job
is given or refused (`PlayerConnection.cpp`, STARBASE_REQUEST 8). The original's constructor (0x896F60) then leaves the two
other fields as the memory was, and its handler shows nothing for a status above 3. A client that clears the memory first reads
status 0: "Job Accepted". Eight scenarios say what must happen, each up to the picture after the click. They are for EnB-Next's clients
and run only when named.

| Scenario | The server's answer | Expected, and where the original does it |
|---|---|---|
| `sb_jobs_reply_4` | 4 bytes, then the mission: sb_jobs_fixed's recording as it is | nothing shown, the job stays (0x5A4066), the button goes dark (0x5A4249); both stored runs of the original show this |
| `sb_jobs_reply_4_refused` | 4 bytes, then "Job unavailable." in the chat, no mission | the same |
| `sb_jobs_reply_4_delete` | 4 bytes, the mission, then JOB_DELETE (0x0095) for the job: the order of a recorded Net-7 session (session_2026-10-19_115352) | the job goes with JOB_DELETE (0x5A4430), its text and reward stay |
| `sb_jobs_reply_empty` | 0 bytes, then the mission. Net-7 sends this on leaving the terminal (STARBASE_REQUEST 9) | as `sb_jobs_reply_4` |
| `sb_jobs_reply_0` | 12 bytes, status 0, then the mission | "Job Accepted" (0x5A40AD), the job goes (0x5A41AB). On the Trade tab the text is "Acquiring Trade Job" (0x5A4073); this job is on the Explore tab, and Trade is not tested |
| `sb_jobs_reply_1` | status 1, no mission | "Job no longer available" (0x5A40DE), the job goes (0x5A41AB) |
| `sb_jobs_reply_2` | status 2, no mission | "Cannot Accept another mission" (0x5A410F), the job stays (0x5A419B) |
| `sb_jobs_reply_3` | status 3, 45 seconds, no mission | "Cannot Accept another mission now." with the seconds (0x5A4120), the job stays (0x5A419B) |

All but the first are **hand-made**: variants of that recording, never sent by a server. The original was not run with them;
what is expected is read from its code. That its status is not 0 to 3 after 4 bytes or none is what the stored runs show, not a
rule of the code: the memory decides.

The check counts bright pixels (`expect-ink`, with a maximum) in boxes: the text, the list's first and second row and the reward. The limits for the four texts are around the counts measured on EnB-Next's client (2,374, 5,264,
5,583 and 5,347), whose pictures were read by eye against the original's strings; the counts of 1 and 3 are close, the list tells
them apart. With status 0 to 3 the original clears the reward too: its handler gives an empty one to the function that a job's
description fills with text and reward (0x5A3930, called from 0x5A3F10).

Results of 2026-12-30, EnB-Next's frozen client (d14eaa86d, x64), hidden, one run each: status 0 to 3 pass (run again after the
limits were set from the pictures of the first runs); the four others
fail, as they must: that client reads a reply shorter than 12 bytes as status 0, shows "Job Accepted" and takes the job off the
list. They pass when it is repaired. They are no part of a stored reference.

### Runs (2026-12-16, retail 249f8524 and client-exact, `--det --testserver live/NAME`, this machine)

Recordings: 34 runs against Net-7 (one each, `--db-snapshot` 6 or 7, Net-7 restarted after each space run). Stored:
`baseline.py capture` (two retail runs each, compared exactly), store commit d76f33d. client-exact: one run each,
`baseline.py verify --exact --run` against the stored runs.

| Scenario | Retail x2 | client-exact against the store | Stored |
|---|---|---|---|
| sb_talk, sb_dismantle, sb_emote, sb_jobs, sb_jobs_fixed, sb_manufacture, sb_manufacture_make, _sb_manufacture_exit, sb_refinery, sb_vault | SAME | SAME | yes |
| sb_emote_dock | SAME | LOGIN byte 128 only (EnB#703; its second LOGIN, after undocking, falls in its own steps) | yes |
| sb_rooms | SAME (after one retry: the first pair diverged in the walk, item 2 above) | not run | yes |
| sb_buysell, sb_jobs_accept, sb_vendor | the skin draw order (item 1): SAME under the skin rule (2026-12-17). Capture of 2026-12-17 00:37 (`.staging/20261217-003700` of the store): sb_buysell and sb_jobs_accept DIFF by the character-select split (determinism-census.md, "Lost devices" section 2: one run of each pair on each path); sb_vendor's two runs equal, both on the second path, so not committed (every unit stored before is on the first). The split was the machine-wide Character Creator folder (#45, per run since PR #48); stored by builder split, store d68c1ae | SAME within the same order (sb_buysell, detrun) | yes |
| sb_vault_ops | the scenario fails (the withdraw drag) | - | no |
| sp_warp, sp_flight, sp_chat_private, sp_galaxymap | SAME | SAME | yes |
| sp_dock, sp_gate, sp_starmap | SAME | LOGIN byte 128 only | yes |
| sp_land, sp_land_pld | DIFF: unread texture-matrix garbage (item 4) | - | no |
| sp_nexttarget, sp_combat | not usable: a late step after a shot, every run (below) | - | no |
| ui_account | SAME | LOGIN byte 128 only | yes |
| ui_chat_rejoin, ui_cargo_equip, ui_chardecal_swatch | SAME | SAME (ui_chat_rejoin not run) | yes |

**The late step** (sp_nexttarget, sp_combat): `shot mob_targeted` at frame 2322, then `click ... until` targets 2325
and the client is already at 2325 in every run, so detrun counts a late step and no verdict is drawn. A click-until
directly after a shot (GAP 3 frames) meets the until-loop's wait lease before its first post; it is the harness's
schedule, not the server. Fixed 2026-12-17 (below, EnB-TestBench #39).

### The remainder (2026-12-17, builder phase8b: EnB-TestBench #38, #39, #40, #41)

**The global side recorded** (#41: ui_charcreate, ui_charname, ui_charcreator). Character creation talks to the
global server: GLOBAL_CREATE_CHARACTER is answered with GLOBAL_ERROR (Net-7's name checks: too short 10, a letter
three times 12, no vowel 11, taken 8) or a new GLOBAL_AVATAR_LIST, then GLOBAL_TICKET_REQUEST, GLOBAL_DELETE_CHARACTER
and the reconnects at the quit to character select. antprox-rs's `/DUMP` logged the sector link only, so:
- **antprox-rs RS28** (AntaresProxy-Rust, branch `rs28-global-dump`, d6ddc93, on 6a5fe60, the store's build): `/DUMP`
  logs the login connections too, `Global #N [0xOPCODE] from the client, N bytes: HEX` as the client sent it and
  `... for the client ...` as the client got it (after the GLOBAL_LOGIN stand-in and the galaxy address rewrite).
  The recordings of 2026-12-17 ran it (`ANTPROX_EXE`); the store's `tools/antprox` keeps RS27 (nothing else changed).
- **`conv_from_antprox.py`** writes those lines as the file's first session, `session global 0`: every login
  connection in order, its times from the first.
- **The test server** (`conversation.{h,cpp}`, `main.cpp handle_global_recorded`): a conversation with a global
  session answers the global side from it, a second script over that one session matched as the sector's are (in
  order by opcode, repeats, the look-ahead; payload differences noted). The replies go at once (the scripted global
  side answers at once too; the recorded delays are Net-7's database work on the real clock). A recorded
  GLOBAL_AVATAR_LIST gets this server's address in place, every other byte the recording's: the entries are read from
  the front (the five slots, the count, 84 bytes a galaxy, its address 68 bytes in, a loopback in the recording).
  Net-7 sends its one galaxy in room for two, the second zeroed (2042 bytes, the scripted list 1958), which the strict
  decoder refuses; read from the end, as first written, the address stayed antprox's and the client dialled another
  server's master after its ticket (ui_charcreator's first runs). A conversation without a global session keeps the
  scripted global side, so every recording before these plays as it did. `testserver_conv_test` and
  `test_testserver.py` hold both.

**The Creator's files, one folder per run.** The client reads `<Common AppData>\Westwood Studios\Earth and
Beyond\Character and Starship Creator\Avatar<N>.dat` for every slot the server's list leaves empty, and the creation
pages write one (`Avatar4.dat`, `OPEN_ALWAYS`, in ui_charname's and ui_charcreate's runs); ui_charcreator's header wrote
its file there too. The folder is the machine's, shared by every client on the host, so with runs side by side one
run's file showed as a character in another's character select: client-exact's ui_charname of 2026-12-17 00:49 read a
0-byte `Avatar4.dat` a creation run had left at 00:45, saw slot 3 taken and never reached the class page (removed by
hand at 00:53; runs by any builder between 00:45 and 00:53 whose character select shows slot 3 may have seen it). The
d3d8shot proxy now opens these files in the run's own folder, `D3D8SHOT_CREATOR_DIR` (e2e: `<session>/creator`, empty
at the start; `creator-avatar` writes there), and its log line keeps the client's path. The program's CreateFileA,
CreateFileW, DeleteFileA and DeleteFileW of a Creator path all go there (the deletes from builder split, #45:
Delete_Avatar ends in wwlib's `RawFileClass::Delete`, which checks through the redirected open and then deletes the
client's path), and it fails closed: a folder value that does not fit, or a path that does not, makes the open fail
(logged), never the machine's folder. This is the one Creator-isolation mechanism (split's own was dropped for it);
#45's phantom fourth avatar was this leak. ui_charname and ui_charcreator
side by side are then SAME, retail against retail and against the stored runs (made with the machine's folder empty
at each start), and the machine's folder stays empty.

ui_charname's recording: 11 client and 13 server messages on the login connections in 105 s (VERSION_REQUEST,
GLOBAL_CONNECT, four refused names, the accepted one, the ticket, the reconnect, the delete), then the new
character's sector entry. ui_charcreate: 7 and 9; ui_charcreator: 6 and 8. `db-avatars` is skipped on the test server
(e2e says so): its rows were Net-7's, compared once when recorded.

**sp_land_cam7** (#41) needs the B-01 Net-7 build (Net-7 sends CAMERA_CONTROL 1 after a landing only with
`landing_camera=1`); the first recording ran stock Net-7, so its `expect-event` for that message failed. `bin_local`'s
Net7.exe is the B-01 build already (the same SHA-256, 493bef892051, as `bin_local_b01`'s); only the config line was
missing. The recording run (`.work/p8b/record.py`) copies the B-01 files in, adds `landing_camera=1`, restarts Net-7
and puts the three files back after the run. The scenario's check also matches the test server's own line (`sent
CAMERA_CONTROL 0x0092, 8 bytes: ... | 0000000100000000`).

**sp_land_pld_all** (#41): Net-7 refuses `/wormhole` out of a surface unless the avatar's admin level is exactly 90
(`Player::HandleWormholeRequest`), and the store's rows have 100: the first recording stopped at the second hop. The
recording run sets 90 first and 100 after (`pldcheck.admin_level`, as `pldcheck.py --admin-level 90` does); the
recorded session holds the level-90 avatar's entries, nine sector sessions in all.

**ui_chardecal_secret** (#41, B-42, Open-EnB/EnB#717): a scenario header `expect-crash: PATTERN` makes a known crash the
expected result: the always-on CRASH check passes the scenario at the first CRASH line matching PATTERN (the steps
after it are not run) and fails it on any other crash, or when the steps end with none. The scenario expects
`^CRASH: code C0000005 at 0075CC75 \(address 00000005\)`, retail's and client-exact's address; on the test server the
recording's DECAL packet carries 1000, so the stored runs are the crash's: the messages and frames up to it, the
crash record itself (code, faulting instruction, address: `baseline.crash_record`, compared and named on the verdict
line), and the audio up to the last step's frame (the scenario's audio cut ends there, as every scenario's does; what
plays between that frame and the crash is not compared). The scenario's own `expect-no` watches are checked before
the expected crash, so one of them still fails it.
EnB-Next's client has that crash repaired and can never pass this scenario: it refuses the index, and then waits for a
START the recording does not have. It is left out of that client's sets, with this reason, and **ui_chardecal_refused** takes
its place: the client logs the refusal, enters space and lives on. Its conversation is a variant of ui_chardecal_swatch's
with the index 1000 in the DECAL message; there is no run of the original for it.

**The click-until's lease** (#39, sp_nexttarget, sp_combat). Under the hold, a click-until waiting for its line let
the client run at once to the frame before its next click (`allow(due - 1)`, 1.5-2 s of frames). When the line came
at once the limit stayed there (it only rises), past the steps after the match: their anchor is the click itself, so
`shot mob_targeted` went to 2322 and the next click-until to 2325, with the client already at 2325. The loop now
leases the client as a wait does (`framesched.lease_to`: the client's frame + LEASE, at most the frame before the next
click). Only how far the client may run ahead of e2e changes, not the frames it draws or gets its input at, so stored
runs stand. `test_framesched.py` replays the numbers. sp_combat then ran on to a second, unrelated fault: its hulk
check waited for a 24-byte VERB_UPDATE on the test server's line, which gives the payload's 20 (antprox's `[0018]`
counts the 4-byte head); fixed.

Under load (10 clients on the host, 2026-12-17's first capture) the lease alone was not enough: a click-until's anchor
is its click, its line comes some frames later and e2e reads it later still, so the client could be 30 frames past a
frame well beyond the click + OFFSET the next steps go to (sp_combat: the key at 4711, `shot hulk_targeted` at 4771,
the next click-until at 4774 with the client at 4776, in both runs of a pair). A wait-quiet's quiet frame is the same
kind of anchor, fixed after the fact (sp_land_pld: quiet at 3363, read with the client at 3371, the key after the next
shot at 3426 with the client at 3427). So both now stop the lease short of the steps after them:
- a click-until first leases the client only to `until_cap`, the click + OFFSET - 1, and reads on there for SETTLE
  (0.25 s; the server is gated on the client's frames, so nothing more comes while it is held) before it lets the
  client on towards the next click;
- a wait-quiet whose quiet frame is known so far (drawn) caps the lease at that frame + OFFSET - 1 (`wait_cap`; the
  frame can only move later, and before the draws-stable line the lease alone, as the line needs the client to run).
Neither changes an anchor, a target or a decision (the line seen by the frame before the next click or not), so the
stored runs stand; `test_framesched.py` replays both cases. (The wait-quiet change is in the lease only, beside builder
leaks' change to the quiet signature, #36.)

**The vault withdraw** (#40, sb_vault_ops). The withdraw press came 3 frames after the `vault_deposited` shot (GAP), as
the deposit's press comes 3 frames after `vault_open`, with the same input shape (move, press 3 frames later, move and
release 91 frames on). The deposit's drag sends INVENTORY_MOVE; the withdraw's picks up nothing and sends none, in
every run. Three variants, retail, `--det --testserver live/sb_vault_ops`: unchanged, fails; the pointer moved onto
the vault slot and a quiet spell (0.5 s) before the press, passes; `alive 3` before the press, passes. So the vault slot
the deposit filled does not take a drag at that point; given time, with or without the pointer on it, it does. The
client-side cause (the slot's or the drag's state after the AUX_DATA) is not pinned. The scenario now rests on the
vault slot first, as a person's drag would; under the real clock e2e's own pace gave it that time.

### Runs (2026-12-17, retail 249f8524 and client-exact, `--det --testserver live/NAME`, this machine)

Recordings against Net-7 (one each, the store's database state applied first, Net-7 restarted): ui_charname,
ui_charcreate, ui_charcreator (`--db-snapshot schema`), sp_land_pld_all (avatar 7, admin level 90), sp_land_cam7 (avatar
7, the B-01 build's `landing_camera=1`); antprox-rs RS28. Stored: `baseline.py capture` (two retail runs each, compared
exactly), store commits 76cde8e and 79370e4 (Open-EnB/baselines-det). client-exact (linked 2026-12-16 14:08, sha256
9b102ff9): one run each, `baseline.py verify --exact --run` against the stored runs.

| Scenario | Retail x2 | client-exact against the store | Stored |
|---|---|---|---|
| sp_nexttarget | SAME | SAME (a first run differed in the pixels of three shots from the explosion on, `mob_destroyed`, `next_target_1`, `next_target_2`, 11-21 thousand pixels, with packets, draw logs, inputs and the server's log equal; a second run SAME: an unattributed one-off, not filed) | 76cde8e |
| sp_land | SAME (with drawmask) | LOGIN byte 128 only | 76cde8e |
| sp_land_pld | SAME (with drawmask) | LOGIN byte 128 only | 79370e4 |
| sp_combat | SAME | SAME | 79370e4 |
| sb_vault_ops | SAME | SAME | 79370e4 |
| ui_chardecal_secret | SAME (the expected crash, `expect-crash`) | LOGIN byte 128 only (the same crash, at retail's address) | 79370e4 |
| ui_charname, ui_charcreate | SAME | LOGIN byte 128 only | 79370e4 |
| ui_charcreator | SAME | LOGIN byte 128 only | 79370e4 |
| sp_land_pld_all | SAME | LOGIN byte 128 only | 79370e4 |
| sp_land_cam7 | SAME | LOGIN byte 128 only | 79370e4 |
| sb_rooms, ui_chat_rejoin (stored by builder live, d76f33d) | - | LOGIN byte 128 only | - |

The first capture (2026-12-16 22:49, with 10 clients on the host) stored sp_nexttarget and sp_land; sp_land_pld,
sb_vault_ops and ui_chardecal_secret were left out because their retail pair differed from the login screen on by one
frame (`sfx_mouse_over_21` at 1467 against 1468, the quiet wait's anchor of item 2 above, builder leaks' #36), and
sp_combat because of its late steps and its 20-byte line (above). The second capture (2026-12-17 00:34) stored the other
nine. The first client-exact runs of six of them, beside 9 other clients, showed the same one-frame drift at the
login screen and no other attribution; run again with fewer clients they read as the table says.

Retired from the old store (`Open-EnB/baselines`, real clock): sp_combat, sp_land, ui_charcreate, ui_charcreator and
ui_charname now have `--det` runs. What still needs it: sb_buysell, sb_jobs_accept and sb_vendor (the station's two
avatars' skin order, item 1, builder leaks' #37); the old store's `station` set holds them.

### Masked secrets in a recorded conversation (`src/conv_secrets.cpp`)

antprox-rs (from its RS29 step) masks the secrets of its `/DUMP` lines in place, with `*` (0x2A) bytes of the same
length, so a conversation recorded from it holds `*` runs in three server-to-client messages. When the server replays
one (the global side in `handle_global_recorded`, the sector's in `ConversationController::tick`) and a field the packet
layout names as a secret consists **entirely** of `*` bytes, it sends a fixed test value of the same length instead:

| Message | Field | Where (EnB-Next `src/packets/session_packets.*`) | Value |
|---|---|---|---|
| GLOBAL_LOGIN 0x76 | the ticket (`ea_ticket`) | the 2nd counted string (u16 LE length, then the bytes), after `ea_customer` | the scenario's ticket (`testbench-1`), truncated, or padded with NULs to the field length |
| GLOBAL_LOGIN | the lkey (`login_key`) | the 5th field: after the i64 and `metrics_id` | `TESTBENCH-LKEY-00001`, fitted the same way |
| GLOBAL_LOGIN | the e-mail (`email`) | the next counted string | `tester@example.invalid`, fitted the same way |
| GLOBAL_TICKET 0x6F | the join-record ticket (the character ticket's 20-byte digest) | byte 4 (after the status) + 44 = 48 | `TESTBENCH-JOIN-00001` |
| SERVER_HANDOFF 0x3A | the join-record ticket | byte 44 | `TESTBENCH-JOIN-00001` |

The client echoes the GLOBAL_TICKET ticket in MASTER_JOIN and the SERVER_HANDOFF one in the next sector LOGIN; the value
is the same on every run and never a secret. A counted string counts as masked when its bytes, trailing NULs aside, are
all `*` and there is at least one; the digest, when all 20 bytes are `*`. Any other field is never touched: a
conversation recorded without masking replays byte for byte as before (`conversation_test` runs the three opcodes of
every stored conversation, `tools/test_testserver.py` hands it the store's `inputs/conversations`, read-only). One line
per substitution goes to `testserver.log`, for example `conversation: masked ticket in GLOBAL_TICKET replaced (20
bytes)`, `masked lkey in GLOBAL_LOGIN replaced (20 bytes)`, `masked e-mail in GLOBAL_LOGIN replaced (30 bytes)`.

## 13. Two opt-in options for motion measurements (2026-12-19)

Both are off by default. With them off the server's every output is what it was (the self-test compares the server
log with and without the keys, and with each key set to 0); a stored run does not change.

### `[Replay] RebaseAdvTime=1`: the replayed ADVANCED_POSITIONAL_UPDATEs on the client's game clock

**The problem.** The playback rebases CLIENT_SET_TIME's client field onto the client's clock and keeps the recorded
server clock (section 8), but it sends every other message as recorded. An ADVANCED_POSITIONAL_UPDATE's `TimeStamp`
(payload bytes 6-9: the flags u16, GameID i32, then TimeStamp u32) is on the recording's own stamp clock, about 10.4 s
behind the server clock the recording's CLIENT_SET_TIME gave (and the replay gives the client). The client takes each
update as old.

**The option.** The key is read from the scenario's `[Replay]` section, so one place covers `--testserver replay` and
`--testserver live/NAME` (a live scenario is a base scenario plus a conversation). Each ADV's TimeStamp is rewritten to
the game clock the client was given, **at the message's recorded moment**:

- replay: the recording's server clock from its CLIENT_SET_TIME (bytes 8-11, kept as recorded) plus the recorded time
  of the ADV after that message. This is the clock REQUEST_TIME's answers show at that moment. An ADV before the
  recording's first CLIENT_SET_TIME is sent as recorded.
- live conversation: the recorded server clock (`ConversationScript::recorded_server_clock`) plus the virtual ms since
  the client's LOGIN at the moment the reply was due, the clock `world_clock()` answers REQUEST_TIME with. Only an ADV
  sent after a CLIENT_SET_TIME (or a scripted REQUEST_TIME answer) has gone to the client since its LOGIN, in send
  order, is re-based; one queued before it, as the entry's are, goes as recorded. No recorded clock: as recorded.

**Why not "the recording's own offset" or "the clock now".** Keeping the offset the recording had between its
CLIENT_SET_TIME and the ADV reproduces the 10.4 s lag (the recorded stamps are that far behind in the recording
too). The clock at the moment the message is due, not the tick that sends it, keeps the stamp the same in runs whose
ticks fall differently, and equals the server's game time at send when the playback is on schedule.

**Late on purpose.** `AdvTimeLate=MS` beside it (0 to 10000, a recorded conversation only) takes MS from each of those
TimeStamps, and nothing else changes. To the client that is an update that was MS on its way: retail's client moves its
own clock when they are more than 50 ms late on average, over more than 64 updates. A second note line in the log says so.
That count starts again at each answer about the time, and the client asks at START and at every 33rd update of its own
ship. So a conversation for this needs 65 updates and more between two answers, most of them of other ships; the stored
ones have at most about 55. 0x08 updates count too and are not re-based. The game clock must be above MS.

**`[Replay] ShiftAdvTime=1`** (a recorded conversation only, in place of `RebaseAdvTime`) keeps what a server meant by its
stamps. EnB-Server's are its step's clock, up to about 100 ms behind the moment of sending, and at a warp's start and
end about 500 ms ahead of it (the server lane's description, 2026-12-29; to be checked in the first recording). Each ADV keeps the
distance its TimeStamp had from the recorded server's clock, on the clock REQUEST_TIME answers with. The recorded clock
comes from the file: `# clock LABEL VALUE` after a `session` line, the server's clock in ms at MS 0 of that session, which
EnB-Server writes. The server does not start with `RebaseAdvTime` beside it, without a conversation, or when a sector
session has no clock line, no CLIENT_SET_TIME between LOGIN and START, one more than 1000 ms from the clock line, or an ADV too
short for a TimeStamp. The recording's `# Features` line is not compared with the scenario's: do that when recording.
Only this message is moved. OBJECT_EFFECT, OBJECT_TO_OBJECT_EFFECT and AUX_DATA can hold times too and go as recorded.

Its bases are `scenarios/formations.ini` (all five of the server interface's tokens) and `formations_plain.ini` (none), for the
planned formation scenarios: `form_*` and `gate_*` run against `formations/NAME`, `form_plain` against
`formations_plain/form_plain` (`baseline.det_server_of`). Character select comes from the recording's `session global 0`.

**Log.** One note line in testserver.log at startup (`note: [Replay] RebaseAdvTime=1: ...`); none without the option.
Self-test: `run.py selftest --playback` (a synthetic recording whose session 2 has CLIENT_SET_TIME 9000 and an ADV
stamped 1000 at 10 ms: 1000 without the option or with it 0, 9010 with it) and `--conv-adv` (the live fixture
`tools/testserver/scenarios/conv_adv.conv`: an ADV, CLIENT_SET_TIME 5000, an ADV, START, an ADV 5 ms later; on: 1000,
5000, 5005; off: 1000 three times; with
`AdvTimeLate=200`: 1000, 4800, 4805; with `ShiftAdvTime=1`: 1001, 999, 998). Off equals origin/main: `selftest --playback --baseline-exe PATH` (PATH: a
`testserver.exe` built from origin/main's tools/testserver, its `testserver_selftest.exe` beside it) runs the self-test
scenario and the synthetic playback against both builds and compares every message of the two logs, payloads in hex.

### `[Log] Datagrams=1` and `tools/testserver/datagrams.py join RUN`: when the client sent each datagram

**datagrams.log** (beside testserver.log, only with the option) has a line for each datagram the server read from the
run's client on the game's UDP sockets (the master's and the sector's, handshake datagrams and acks included; a
datagram from another process, refused by the client guard, is not read and not listed):

```
t=<virtual ms read> cum=<every game-socket byte read so far, this datagram's included, and those counted lost> lost=<bytes counted lost so far> size=<bytes> ack=<0|1> svc=<master|sector> ops=<opcodes in order, or ->
```

`ack=1`: a data datagram from which no complete packet came out, so an ack or keep-alive, but also a part of a packet
larger than one datagram until its last part arrives (the packet's opcode is then on that last datagram). A handshake
datagram is `ack=0` and has no opcodes. `cum` is the byte count the det gate's rows use (below). When a sync gives up on
bytes that never came (`sync_short`: the answer says so in the server log), they are counted into `cum` from then on
(`lost=` is their total), so `cum` stays on the basis of the gate's SENT.

**The send time** is known only to the gate. `detnet_gate.txt` has a row `FRAMES T SENT ANSWER` for each sync that
moved bytes (section 9): SENT is every byte the client had sent on all its sockets (TCP included) when it synced at
virtual ms T. The server reads exactly SENT bytes before it answers a sync (`in=` in the answer), so a datagram's
`cum` falls in one sync's interval: the first row with SENT >= `cum`. Its T is the datagram's `sent_ms`: the client
sent it after the row before's T and at or before this one, and the gate saw it at T (the server reads it then, so
`read_ms` equals `sent_ms` under `--pace gate`; under `--pace manual` or `wall` there is no gate file).

`python tools/testserver/datagrams.py join RUN` reads RUN/datagrams.log and RUN/detnet_gate.txt and writes
RUN/datagrams.txt: `sent_ms read_ms size ack_only opcodes` (a header line, then one line per datagram, opcodes as
decimal numbers separated by commas). It prints `datagrams.txt: N datagram(s), M matched, UNMATCHED K`; a datagram
beyond the last gate row, or all of them without detnet_gate.txt, get `-` for sent_ms and are counted in K. Lines of
datagrams.log that are no datagram lines are left out and counted apart. The exit code is 0 either way: the count is
the verdict. A datagram read after bytes were counted lost (`lost=` above 0) is matched, but the match may be one row
early or late if a lost datagram turns up after all: its `sent_ms` is marked `~` (`250~`) and the summary adds
`UNCERTAIN K`.

Tests: `tools/test_datagrams.py` (the join, with fixture files); `run.py selftest` and `selftest --python` (no file
without the option, a valid one with it, the server log unchanged); `selftest --playback` (the datagram file the same
in two runs).
