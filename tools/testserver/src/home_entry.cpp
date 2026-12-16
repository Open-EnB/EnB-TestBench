#include "home_entry.h"
#include "home_aux.h"

#include "packets/gameplay_packets.h"
#include "packets/packet_codec.h"
#include "packets/session_packets.h"
#include "packets/social_packets.h"
#include "packets/world_packets.h"
#include "protocol/auxdata_packet.h"
#include "protocol/auxdata_schemas.h"
#include "protocol/auxdata_send.h"

#include <array>
#include <string>

namespace testserver {
namespace {
constexpr std::string_view kHelpLines[] = {
    "Replay server: watch a recorded session in this game.",
    "/list - the recordings: id, date, avatar name",
    "/play (id) - play that recording: you are moved into its first sector",
    "/pause and /resume - hold and continue the playback",
    "/stop - end the playback and come back here",
    "/help - this text",
};

void set_aux(enb::AuxTree &tree, std::string_view path, enb::AuxValue value) {
    if (const auto id = tree.find(path)) {
        (void)tree.set(*id, std::move(value));
    }
}

void validate_aux(enb::AuxTree &tree, std::string_view path) {
    if (const auto id = tree.find(path)) {
        (void)tree.validate(*id);
    }
}

template <typename P> void push_packet(std::vector<HomeMessage> &out, const P &packet) {
    if (const auto payload = enb::encode_payload(packet); payload.value) {
        out.push_back({static_cast<std::uint16_t>(P::opcode), *payload.value});
    }
}

void push_aux(std::vector<HomeMessage> &out, std::int32_t game_id, const enb::AuxTree &tree, std::uint32_t now) {
    auto sender = build_home_aux_sender(tree);
    const auto encoded = sender.encode_changes(tree, now);
    if (encoded.status != enb::AuxSendStatus::sent) {
        return;
    }
    if (const auto payload = enb::encode_aux_data_payload({game_id, encoded.bytes})) {
        out.push_back({enb::opcode_aux_data, *payload});
    }
}

enb::AuxTree build_pilot_tree(const Scenario &scenario) {
    auto tree = *enb::AuxTree::create(enb::aux_player_schema());
    set_aux(tree, "Money", std::int64_t{29597354});
    set_aux(tree, "MusicID", std::int32_t{-1});
    set_aux(tree, "PIPAvatarID", std::int32_t{-1});
    set_aux(tree, "RegistrationStarbase", std::string("Net-7 SOL"));
    set_aux(tree, "RegistrationStarbaseSector", std::string("Saturn Sector (Sol System)"));
    set_aux(tree, "SectorName", scenario.home_sector_name);
    set_aux(tree, "SectorNum", scenario.home_sector);
    for (const auto p : {"XPDebt", "CommunityEventFlags", "ClientSendUITriggers"}) {
        validate_aux(tree, p);
    }
    for (const auto p : {"RPGInfo.Profession", "RPGInfo.TotalSkillPoints", "RPGInfo.SkillPowerupStart",
                         "RPGInfo.SkillPowerupEnd"}) {
        validate_aux(tree, p);
    }
    set_aux(tree, "RPGInfo.Race", scenario.slots[0].avatar.race);
    set_aux(tree, "RPGInfo.SkillPoints", std::int32_t{6});
    set_aux(tree, "RPGInfo.CombatExp", 0.721195f);
    set_aux(tree, "RPGInfo.CombatLevel", std::int32_t{50});
    set_aux(tree, "RPGInfo.TradeExp", 0.271588f);
    set_aux(tree, "RPGInfo.TradeLevel", std::int32_t{50});
    set_aux(tree, "RPGInfo.ExploreExp", 0.941011f);
    set_aux(tree, "RPGInfo.ExploreLevel", std::int32_t{50});
    set_aux(tree, "RPGInfo.HullUpgradeLevel", std::int32_t{6});
    set_aux(tree, "RPGInfo.SkillPowerupAbilityNumber", std::int32_t{-1});
    set_aux(tree, "Reputation.Affiliation", std::string("Shinwa Warriors"));
    for (const auto p : {"GroupInfo.FormationName", "GroupInfo.Formation", "GroupInfo.Position"}) {
        validate_aux(tree, p);
    }
    set_aux(tree, "GroupInfo.IsGroupLeader", false);
    set_aux(tree, "GroupInfo.LookingForGroup", false);
    set_aux(tree, "GroupInfo.AllowGroupInvite", true);
    set_aux(tree, "GroupInfo.ShowNonCombatActivities", true);
    set_aux(tree, "GroupInfo.ForceAutoSplit", true);
    set_aux(tree, "GroupInfo.RestrictedLootingRights", false);
    set_aux(tree, "GroupInfo.AutoReleaseLootingRestrictions", false);
    return tree;
}

void set_stats(enb::AuxTree &tree, std::string_view prefix, std::int32_t missile_defense, std::int32_t speed,
               std::optional<std::int32_t> warp_speed, std::int32_t warp_power, std::int32_t turn_rate,
               std::int32_t scan_range, std::int32_t visibility) {
    const auto p = std::string(prefix) + ".";
    set_aux(tree, p + "MissileDefense", missile_defense);
    set_aux(tree, p + "Speed", speed);
    if (warp_speed) {
        set_aux(tree, p + "WarpSpeed", *warp_speed);
    }
    set_aux(tree, p + "WarpPowerLevel", warp_power);
    set_aux(tree, p + "TurnRate", turn_rate);
    set_aux(tree, p + "ScanRange", scan_range);
    set_aux(tree, p + "Visibility", visibility);
}

enb::AuxTree build_ship_tree(const std::string &name, std::uint32_t server_now) {
    auto tree = *enb::AuxTree::create(enb::aux_ship_schema());
    const std::size_t count = tree.child_count(0);
    for (std::size_t i = 0; i < count; ++i) {
        const auto cid = tree.child(0, i);
        if (cid && tree.name(*cid) != "Inventory" && tree.name(*cid) != "GuildRankName") {
            (void)tree.validate(*cid);
        }
    }
    const std::int64_t t = static_cast<std::int32_t>(server_now);
    set_aux(tree, "Name", name);
    set_aux(tree, "Owner", name);
    set_aux(tree, "Rank", std::string("Ken'shao"));
    set_aux(tree, "EnergyPercent.EndTime", t);
    set_aux(tree, "EnergyPercent.ChangePerTick", 1.8381652e-5f);
    set_aux(tree, "EnergyPercent.StartValue", 0.9999967f);
    set_aux(tree, "MaxEnergyPower", 4622.0f);
    set_aux(tree, "ShieldPercent.EndTime", t);
    set_aux(tree, "ShieldPercent.ChangePerTick", 1.1359558e-5f);
    set_aux(tree, "ShieldPercent.StartValue", 0.999998f);
    set_aux(tree, "MaxShieldPower", 53050.37f);
    set_aux(tree, "HullPoints", 65500.0f);
    set_aux(tree, "MaxHullPoints", 65500.0f);
    set_aux(tree, "MaxTiltRate", 1.158f);
    set_aux(tree, "MaxTurnRate", 1.9195f);
    set_aux(tree, "MaxSpeed", 1000.0f);
    set_aux(tree, "MinSpeed", -500.0f);
    set_aux(tree, "Acceleration", 97.5f);
    set_aux(tree, "TargetGameID", std::int32_t{-1});
    set_aux(tree, "TargetThreat", std::string("Even"));
    set_aux(tree, "WarpAvailable", std::int32_t{2});
    set_aux(tree, "WarpTriggerTime", t);
    struct LegoSlot {
        int slot;
        const char *bone;
        std::int32_t assets;
    };
    for (const auto &l : std::array<LegoSlot, 4>{{{0, "~WEAP_05", 2296},
                                                {1, "~02/~WEAP_04", 2224},
                                                {3, "~02/~WEAP_02", 1341},
                                                {4, "~02/~WEAP_01", 762}}}) {
        const std::string p = "Legos.Attachments." + std::to_string(l.slot) + ".";
        set_aux(tree, p + "BoneName", std::string(l.bone));
        set_aux(tree, p + "Type", std::int32_t{2});
        set_aux(tree, p + "Assets", l.assets);
    }
    set_stats(tree, "BaseStats", 10, 82, std::nullopt, 6, 50, 6250, 500);
    set_stats(tree, "CurrentStats", 10, 1000, 4500, 6, 110, 6250, 349);
    set_aux(tree, "EngineTrailType", std::int32_t{10});
    set_aux(tree, "FactionIdentifier", std::string("JW"));
    return tree;
}

HomeMessage build_colorization(std::int32_t ship_id) {
    // 8 ColorizationItem entries (4 regions * 2 halves); EnB-Next's ColorizationPacket::write sends 4 instead of 8.
    enb::PacketEncoder enc;
    enc.le_i32(ship_id);
    enc.le_i16(8);
    const enb::Vector3 hsv{0.0f, 0.26f, 0.086f};
    for (int i = 0; i < 8; ++i) {
        if (i % 2 == 0) {
            enc.le_i32(2);
            enc.le_vector3(hsv);
        } else {
            enc.le_i32(0);
            enc.le_vector3({});
        }
    }
    return {static_cast<std::uint16_t>(enb::PacketOpcode::colorization), enc.take()};
}

HomeMessage build_avatar_desc(std::int32_t ship_id, const enb::AvatarDescription &avatar) {
    // Net-7 / recorded 260-byte layout: ship_id + AvatarDescription + 7 zeros + two 1.0f floats.
    enb::PacketEncoder enc;
    enc.le_i32(ship_id);
    avatar.write(enc);
    enc.zeros(7);
    enc.le_f32(1.0f);
    enc.le_f32(1.0f);
    return {static_cast<std::uint16_t>(enb::PacketOpcode::avatar_desc), enc.take()};
}
} // namespace

std::span<const std::string_view> replay_help_lines() { return kHelpLines; }

std::vector<HomeMessage> build_home_entry(const Scenario &scenario, std::uint32_t client_sent,
                                          std::uint32_t server_now) {
    const auto &slot = scenario.slots[0];
    const auto player_id = static_cast<std::int32_t>(slot.character.id);
    const auto ship_id = static_cast<std::int32_t>(0x40000000u | static_cast<std::uint32_t>(player_id));
    const std::string name(slot.avatar.first_name.view());

    std::vector<HomeMessage> out;
    push_packet(out, enb::SetClientTimePacket{client_sent, server_now, server_now});
    push_packet(out, enb::SetClientTypePacket{0});
    push_aux(out, 0, build_pilot_tree(scenario), server_now);

    push_packet(out, enb::CreatePacket{ship_id, 1.0f, 1614, 1, {}});
    push_packet(out, enb::SubPartsPacket{ship_id, {{"~01", 1641}, {"~01/~03_01", 1686}, {"~01/~03_02", 1686},
                                                   {"~02", 1668}}});
    out.push_back(build_colorization(ship_id));
    push_packet(out, enb::ClientAvatarPacket{ship_id});
    push_packet(out, enb::ClientShipPacket{ship_id});
    out.push_back(build_avatar_desc(ship_id, slot.avatar));
    push_packet(out, enb::DecalPacket{ship_id, {{1, 147, {1.0f, 1.0f, 1.0f, 1.0f}},
                                                {2, 147, {1.0f, 1.0f, 1.0f, 1.0f}}}});
    push_packet(out, enb::NameDecalPacket{ship_id, {}, {1.0f, 1.0f, 1.0f}});
    push_packet(out, enb::PlayerObjectRelationshipPacket{ship_id, 2, false});

    enb::AdvancedPositionalUpdatePacket pos;
    pos.game_id = ship_id;
    pos.time_stamp = server_now;
    pos.position = {117522.515625f, -225654.484375f, 0.0f};
    pos.orientation = {0.0f, 0.0f, -0.9238796830177307f, 0.382683128118515f};
    push_packet(out, pos);
    push_aux(out, ship_id, build_ship_tree(name, server_now), server_now);

    enb::ServerParametersPacket params;
    params.zband_min = -50000.0f;
    params.zband_max = 50000.0f;
    params.min = {-400000.0f, -341500.0f};
    params.max = {400000.0f, 341500.0f};
    params.fog_near = 100000.0f;
    params.fog_far = 100000.0f;
    params.max_tilt = 1.221369981765747f;
    params.auto_level = true;
    params.decay_velocity = 9.330329895019531f;
    params.decay_spin = 9.330329895019531f;
    params.backdrop_base_asset = 378;
    params.sector_num = static_cast<std::uint32_t>(scenario.home_sector);
    push_packet(out, params);

    for (const auto line : kHelpLines) {
        push_packet(out, enb::MessageStringPacket{5, std::string(line)});
    }
    push_packet(out, enb::StartPacket{player_id});
    return out;
}
} // namespace testserver
