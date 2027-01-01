// One server, one client (#47): the game's datagrams and connections are taken only from the client the run started.
// run.py names it over the control port ("client PID"); the owner of a loopback port is looked up in the system's
// socket tables (Windows: iphlpapi; Linux: /proc; macOS: libproc). Another run's client (or one an earlier run left
// behind) is refused and named in testserver.out, which no compare reads; the message log stays the run's own. Until a client is named, everything is taken (the
// self-tests, which are their own client).
#pragma once

#include <cstdint>
#include <map>
#include <string>

namespace testserver {
class ClientGuard {
public:
    void set_client(unsigned long pid) { client_ = pid; }
    [[nodiscard]] unsigned long client() const { return client_; }

    // False when another process than the client owns the peer's UDP port (a port nobody owns any more, the client's
    // own closed socket, is let through). A port of another user's process: refused as PID 0 on Linux, whose table
    // shows the socket but not its owner; let through on macOS, which shows neither. Each refusal is counted and
    // reported.
    bool allows_udp(const std::string &service, std::uint32_t peer_address, std::uint16_t peer_port);
    // False when another process than the client made the TCP connection from the peer to this server. Addresses in
    // host order: parallel servers listen on the same ports, so the ports alone can name another run's connection.
    bool allows_tcp(const std::string &service, std::uint32_t peer_address, std::uint16_t peer_port,
                    std::uint32_t server_address, std::uint16_t server_port);
    [[nodiscard]] std::uint64_t refused() const { return refused_; }
    // The system's own name for the socket that holds the peer's UDP port: another socket on the same port has another
    // one. 0: nobody holds the port any more, or the system does not say. A handle may be taken again once its socket
    // is closed (Linux, macOS: the kernel's number for it; Windows: the time it was bound, which
    // two sockets bound within about 1 ms can share: the count then goes on, and the client logs bytes counted lost).
    [[nodiscard]] std::uint64_t udp_socket(std::uint32_t peer_address, std::uint16_t peer_port) const;

private:
    void report(const std::string &service, const char *what, std::uint16_t port, unsigned long pid);

    unsigned long client_ = 0;
    std::uint64_t refused_ = 0;
    std::map<std::string, std::uint64_t> counts_; // by service, port and owner: the first of each and every 100th said
};
} // namespace testserver
