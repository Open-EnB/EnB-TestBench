#pragma once

#include "protocol/auxdata_send.h"
#include "protocol/auxdata_tree.h"

namespace testserver {
// Send policy matching antreplay's HomeEntry: omit untouched pilot/ship subtrees so client UI checks
// such as !ad_missions and !future_weapons behave identically to antreplay.
enb::AuxSender build_home_aux_sender(const enb::AuxTree &tree);
} // namespace testserver
