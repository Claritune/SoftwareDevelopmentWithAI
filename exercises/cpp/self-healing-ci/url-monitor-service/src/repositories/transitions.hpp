#pragma once

#include <cstdint>
#include <utility>
#include <vector>

#include "db/database.hpp"
#include "models/checks.hpp"

namespace urlmon::repo {

TransitionRow row_to_transition_row(const DbRow& row);

void insert_transition(Database& db, std::int64_t monitor_id, MonitorStatus from_status,
                       MonitorStatus to_status, std::int64_t check_id);

// One page of a monitor's transitions, newest first, plus the total number.
std::pair<std::vector<TransitionRow>, std::int64_t> list_transitions(Database& db,
                                                                     std::int64_t monitor_id,
                                                                     std::int64_t limit,
                                                                     std::int64_t offset);

}  // namespace urlmon::repo
