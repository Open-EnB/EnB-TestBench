#include "home_aux.h"

#include <utility>
#include <vector>

namespace testserver {
enb::AuxSender build_home_aux_sender(const enb::AuxTree &tree) {
    const auto root = tree.name(0);
    std::vector<enb::AuxPolicyRule> rules;
    if (root == "Hull") {
        rules = {
            {"Hull.SecureInventory", enb::AuxAction::exclude, 0},
            {"Hull.VendorInventory", enb::AuxAction::exclude, 0},
            {"Hull.RewardInventory", enb::AuxAction::exclude, 0},
            {"Hull.OverflowInventory", enb::AuxAction::exclude, 0},
            {"Hull.RPGInfo.Skills", enb::AuxAction::exclude, 0},
            {"Hull.RPGInfo.SkillAbilities", enb::AuxAction::exclude, 0},
            {"Hull.Missions", enb::AuxAction::exclude, 0},
            {"Hull.Reputation.Faction", enb::AuxAction::exclude, 0},
            {"Hull.GroupInfo.Members", enb::AuxAction::exclude, 0},
            {"Hull", enb::AuxAction::include, 0},
        };
    } else if (root == "Ship") {
        rules = {
            {"Ship.Inventory", enb::AuxAction::exclude, 0},
            {"Ship.GuildRankName", enb::AuxAction::exclude, 0},
            {"Ship", enb::AuxAction::include, 0},
        };
    } else {
        return enb::AuxSender::include_all(tree);
    }

    if (auto sender = enb::AuxSender::create(tree, {{std::move(rules), true}})) {
        return *sender;
    }
    return enb::AuxSender::include_all(tree);
}
} // namespace testserver
