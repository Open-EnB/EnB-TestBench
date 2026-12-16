#include "home_aux.h"
#include "home_entry.h"
#include "scenario.h"

#include "packets/packet_codec.h"
#include "protocol/auxdata_packet.h"
#include "protocol/auxdata_schemas.h"

#include <cstdlib>
#include <filesystem>
#include <iostream>
#include <string>

namespace {
void require(bool ok, const char *what) {
    if (!ok) {
        std::cerr << "FAILED: " << what << "\n";
        std::exit(1);
    }
}
} // namespace

int main(int argc, char **argv) {
    require(argc == 2, "usage: testserver_home_test <replay.ini>");
    std::string error;
    const std::filesystem::path ini_path(argv[1]);
    const auto scenario = testserver::load_scenario(ini_path.string(), error, ini_path.parent_path().string());
    require(scenario.has_value(), error.c_str());

    // replay.ini's TicketCharacterId produces 3375301440 (0xC92F0340), matching antreplay's big-endian
    // wire encoding of 0x40032FC9 so OptionManagerClass loads player375301440_options.ini.
    require(scenario->tickets[0].character_id == 3375301440LL, "TicketCharacterId 3375301440");
    require(scenario->tickets[0].character_id % 1000000000LL == 375301440LL, "options id 375301440");

    const auto pilot_schema = *enb::AuxTree::create(enb::aux_player_schema());
    const auto pilot_sender = testserver::build_home_aux_sender(pilot_schema);
    for (const auto *excluded :
         {"SecureInventory.0.Price", "VendorInventory.0.Price", "RewardInventory.0.Price",
          "OverflowInventory.0.Price", "RPGInfo.Skills.0.Level", "RPGInfo.SkillAbilities.0.HasAbility",
          "Missions.0.Name", "Reputation.Faction.0.Name", "GroupInfo.Members.0.Name"}) {
        const auto id = pilot_schema.find(excluded);
        require(id.has_value() && pilot_sender.action(*id) == enb::AuxAction::exclude, excluded);
    }
    const auto ship_schema = *enb::AuxTree::create(enb::aux_ship_schema());
    const auto ship_sender = testserver::build_home_aux_sender(ship_schema);
    for (const auto *excluded : {"Inventory.Cargo.0.Price", "GuildRankName"}) {
        const auto id = ship_schema.find(excluded);
        require(id.has_value() && ship_sender.action(*id) == enb::AuxAction::exclude, excluded);
    }

    const auto msgs = testserver::build_home_entry(*scenario, 0, 751816767u);
    std::vector<std::uint8_t> pilot_payload;
    std::vector<std::uint8_t> ship_payload;
    std::int32_t create_ship_id = 0;
    for (const auto &m : msgs) {
        if (m.opcode == enb::opcode_aux_data) {
            if (pilot_payload.empty()) {
                pilot_payload = m.payload;
            } else {
                ship_payload = m.payload;
            }
        } else if (m.opcode == static_cast<std::uint16_t>(enb::PacketOpcode::create) && m.payload.size() >= 4) {
            create_ship_id = static_cast<std::int32_t>(
                static_cast<std::uint32_t>(m.payload[0]) | (static_cast<std::uint32_t>(m.payload[1]) << 8) |
                (static_cast<std::uint32_t>(m.payload[2]) << 16) | (static_cast<std::uint32_t>(m.payload[3]) << 24));
        }
    }
    require(!pilot_payload.empty() && !ship_payload.empty(), "two AUX_DATA packets");
    const auto pilot_pkt = enb::decode_aux_data_payload(pilot_payload);
    const auto ship_pkt = enb::decode_aux_data_payload(ship_payload);
    require(pilot_pkt.has_value() && pilot_pkt->game_id == 0, "decoded pilot AUX_DATA");
    require(ship_pkt.has_value() && ship_pkt->game_id == static_cast<std::int32_t>(0x40032FC9u), "decoded ship AUX_DATA");

    auto pilot_rx = *enb::AuxTree::create(enb::aux_player_schema());
    require(enb::apply_aux_update(pilot_rx, pilot_pkt->data, 0).has_value(), "apply pilot update");
    require(pilot_rx.present(*pilot_rx.find("Money")), "Money present");
    require(pilot_rx.present(*pilot_rx.find("SectorName")), "SectorName present");
    for (const auto *omitted :
         {"SecureInventory", "VendorInventory", "RewardInventory", "OverflowInventory", "RPGInfo.Skills",
          "RPGInfo.SkillAbilities", "Missions", "Reputation.Faction", "GroupInfo.Members"}) {
        require(!pilot_rx.present(*pilot_rx.find(omitted)), omitted);
    }

    auto ship_rx = *enb::AuxTree::create(enb::aux_ship_schema());
    require(enb::apply_aux_update(ship_rx, ship_pkt->data, 0).has_value(), "apply ship update");
    require(ship_rx.present(*ship_rx.find("Name")), "Ship.Name present");
    require(!ship_rx.present(*ship_rx.find("Inventory")), "Ship.Inventory omitted");
    require(!ship_rx.present(*ship_rx.find("GuildRankName")), "Ship.GuildRankName omitted");
    require(create_ship_id == static_cast<std::int32_t>(0x40032FC9u), "CREATE ship id 0x40032FC9");
    std::cout << "OK\n";
    return 0;
}
