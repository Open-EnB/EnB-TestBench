// The sockets of the system the server is built for: Winsock on Windows, POSIX elsewhere (Linux, macOS). What the two
// name alike (socket, bind, recvfrom, select, ...) is called as it is, with Winsock's type and constants; what differs
// is one function here, and the comments say where the promise is not the same.
#pragma once

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#else
#include <arpa/inet.h>
#include <cerrno>
#include <csignal>
#include <fcntl.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <unistd.h>

using SOCKET = int;
inline constexpr SOCKET INVALID_SOCKET = -1;
inline constexpr int SOCKET_ERROR = -1;
inline int closesocket(SOCKET s) { return ::close(s); }
#endif

namespace testserver {
#ifdef _WIN32
inline void start_sockets() {
    WSADATA wsa;
    WSAStartup(MAKEWORD(2, 2), &wsa);
}
inline void stop_sockets() { WSACleanup(); }
inline int last_socket_error() { return WSAGetLastError(); }
inline bool would_block() { return WSAGetLastError() == WSAEWOULDBLOCK; }
inline void nonblocking(SOCKET s) {
    u_long on = 1;
    ioctlsocket(s, FIONBIO, &on);
}
// Before bind: nobody else may take this address and port while the socket holds it
inline void claim_address(SOCKET s, int /*type*/) {
    BOOL on = TRUE;
    setsockopt(s, SOL_SOCKET, SO_EXCLUSIVEADDRUSE, reinterpret_cast<const char *>(&on), sizeof(on));
}
// A client port gone away must not end a UDP socket's reads (WSAECONNRESET on the next recvfrom)
inline void ignore_gone_peers(SOCKET s) {
    BOOL no_reset = FALSE;
    DWORD returned = 0;
    WSAIoctl(s, _WSAIOW(IOC_VENDOR, 12) /* SIO_UDP_CONNRESET */, &no_reset, sizeof(no_reset), nullptr, 0, &returned,
             nullptr, nullptr);
}
// Never asked here: the exclusive bind has already failed beside any other listener, and a refused connect takes seconds
inline bool is_answered(std::uint32_t /*address*/, std::uint16_t /*port*/) { return false; }
inline void end_sending(SOCKET s) { shutdown(s, SD_SEND); }
inline void send_at_once(SOCKET /*s*/) {} // left as it always was: the self-test's two logs agree without it
// An fd_set holds a list of sockets here: any socket fits
inline bool selectable(SOCKET /*s*/) { return true; }
inline unsigned long process_id() { return GetCurrentProcessId(); }
#else
// A send to a closed connection returns an error, as on Windows, instead of ending the process
inline void start_sockets() { std::signal(SIGPIPE, SIG_IGN); }
inline void stop_sockets() {}
inline int last_socket_error() { return errno; }
inline bool would_block() { return errno == EWOULDBLOCK || errno == EAGAIN; }
inline void nonblocking(SOCKET s) { ::fcntl(s, F_SETFL, ::fcntl(s, F_GETFL, 0) | O_NONBLOCK); }
// A bound address and port is one socket's own unless both sockets ask otherwise. UDP therefore asks for nothing
// (SO_REUSEADDR would let a second server share the port). TCP asks for SO_REUSEADDR: it lets a new run listen while
// the last run's connections are in TIME_WAIT, and never beside another listener on the same address. The one gap: on
// macOS a listener on 0.0.0.0 at the same port is not noticed (it no longer gets this address's connections; where it
// would matter, [AuthLogin] Answer=refuse, is_answered asks).
inline void claim_address(SOCKET s, int type) {
    if (type == SOCK_STREAM) {
        const int on = 1;
        setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &on, sizeof(on));
    }
}
// An fd_set is a bit for each number below FD_SETSIZE here: FD_SET beyond it writes past the set
inline bool selectable(SOCKET s) { return s < FD_SETSIZE; }
// Does a listener hold this loopback address (host order) and port? A free port refuses at once; no answer within a
// second is a listener whose queue is full
inline bool is_answered(std::uint32_t address, std::uint16_t port) {
    const SOCKET s = ::socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (s == INVALID_SOCKET) {
        return false;
    }
    sockaddr_in a{};
    a.sin_family = AF_INET;
    a.sin_addr.s_addr = htonl(address);
    a.sin_port = htons(port);
    nonblocking(s);
    bool answered = ::connect(s, reinterpret_cast<const sockaddr *>(&a), sizeof(a)) == 0;
    if (!answered && errno == EINPROGRESS && selectable(s)) {
        fd_set writable;
        FD_ZERO(&writable);
        FD_SET(s, &writable);
        timeval limit{1, 0};
        int error = 0;
        socklen_t size = sizeof(error);
        answered = ::select(s + 1, nullptr, &writable, nullptr, &limit) == 0 ||
                   (::getsockopt(s, SOL_SOCKET, SO_ERROR, &error, &size) == 0 && error == 0);
    }
    ::close(s);
    return answered;
}
inline void ignore_gone_peers(SOCKET /*s*/) {} // an unconnected UDP socket is not told
inline void end_sending(SOCKET s) { shutdown(s, SHUT_WR); }
// A TCP connection's small messages leave when they are written. Without it the second one waits for the first one's
// acknowledgement (some 40 ms of real time on Linux), after a "sync" has said that everything is on the wire
inline void send_at_once(SOCKET s) {
    const int on = 1;
    setsockopt(s, IPPROTO_TCP, TCP_NODELAY, &on, sizeof(on));
}
inline unsigned long process_id() { return static_cast<unsigned long>(::getpid()); }
#endif
} // namespace testserver
