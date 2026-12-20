#include "conv_secrets.h"

#include "packets/packet_codec.h"
#include "packets/session_packets.h"

#include <algorithm>
#include <cstring>

namespace testserver {
namespace {
constexpr std::size_t kDigestAt = 44; // in CharacterTicket: 3 ints, the i64 id, six ints
constexpr std::size_t kDigestSize = 20;

// bytes up to the last non-NUL are all '*' (and there is at least one)
bool masked(const std::uint8_t *p, std::size_t n) {
    while (n > 0 && p[n - 1] == 0) {
        --n;
    }
    return n > 0 && std::all_of(p, p + n, [](std::uint8_t b) { return b == '*'; });
}

// the value fitted to the field: truncated, or padded with NULs (a counted string's buffer is NUL-padded)
void fit(std::uint8_t *p, std::size_t n, const std::string &value) {
    for (std::size_t i = 0; i < n; ++i) {
        p[i] = i < value.size() ? static_cast<std::uint8_t>(value[i]) : 0;
    }
}

void note(std::vector<std::string> &out, const char *what, const char *msg, std::size_t n) {
    out.push_back(std::string("masked ") + what + " in " + msg + " replaced (" + std::to_string(n) + " bytes)");
}

// a ticket at `at` in the payload: only its digest is the secret
void digest(std::vector<std::uint8_t> &payload, std::size_t at, const char *msg, std::vector<std::string> &out) {
    if (payload.size() < at + kDigestSize ||
        !std::all_of(payload.begin() + static_cast<std::ptrdiff_t>(at),
                     payload.begin() + static_cast<std::ptrdiff_t>(at + kDigestSize),
                     [](std::uint8_t b) { return b == '*'; })) {
        return; // all 20 bytes or none
    }
    fit(&payload[at], kDigestSize, kMaskedJoinTicket);
    note(out, "ticket", msg, kDigestSize);
}
} // namespace

std::vector<std::string> unmask_secrets(std::uint16_t opcode, std::vector<std::uint8_t> &payload, const std::string &ticket) {
    std::vector<std::string> out;
    using Op = enb::PacketOpcode;
    if (opcode == static_cast<std::uint16_t>(Op::global_ticket)) {
        const auto d = enb::decode_payload<enb::GlobalTicketPacket>(payload);
        if (d.value) {
            digest(payload, 4 + kDigestAt, "GLOBAL_TICKET", out);
        }
    } else if (opcode == static_cast<std::uint16_t>(Op::server_handoff)) {
        const auto d = enb::decode_payload<enb::ServerHandoffPacket>(payload);
        if (d.value) {
            digest(payload, kDigestAt, "SERVER_HANDOFF", out);
        }
    } else if (opcode == static_cast<std::uint16_t>(Op::global_login)) {
        // walk the layout (GlobalLoginPacket::read): customer, ticket, i64, metrics id, login key, e-mail, ...
        enb::PacketDecoder in(payload);
        struct Field { const char *what; std::size_t at = 0, size = 0; };
        Field fields[3] = {{"ticket"}, {"lkey"}, {"e-mail"}};
        const auto counted = [&](Field *f) {
            const std::size_t start = in.position();
            (void)in.counted_string();
            if (f && in.ok()) {
                f->at = start + 2;
                f->size = in.position() - start - 2;
            }
        };
        counted(nullptr);       // ea_customer
        counted(&fields[0]);    // ea_ticket
        (void)in.i64();         // unknown_20
        counted(nullptr);       // metrics_id
        counted(&fields[1]);    // login_key
        counted(&fields[2]);    // email
        counted(nullptr);       // alias
        counted(nullptr);       // entitlement_expiry
        counted(nullptr);       // approval_code
        counted(nullptr);       // approval_message
        (void)in.i32();         // create_time
        (void)in.i16();         // referral_available
        (void)in.i32();         // total_referral_points
        (void)in.i32();         // spent_referral_points
        if (!in.ok()) {
            return out; // truncated or malformed: nothing is touched
        }
        const std::string values[3] = {ticket, kMaskedLoginKey, kMaskedEmail};
        for (int i = 0; i < 3; ++i) {
            if (fields[i].size > 0 && masked(&payload[fields[i].at], fields[i].size)) {
                fit(&payload[fields[i].at], fields[i].size, values[i]);
                note(out, fields[i].what, "GLOBAL_LOGIN", fields[i].size);
            }
        }
    }
    return out;
}
} // namespace testserver
