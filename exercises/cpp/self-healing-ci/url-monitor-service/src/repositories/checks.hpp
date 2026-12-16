#pragma once

#include <cstdint>
#include <utility>
#include <vector>

#include "db/database.hpp"
#include "models/checks.hpp"

namespace urlmon::repo {

CheckRow row_to_check_row(const DbRow& row);

// Stores one check and returns its id.
std::int64_t insert_check(Database& db, std::int64_t monitor_id, const CheckResult& result);

// One page of a monitor's checks, newest first, plus the total number of checks.
std::pair<std::vector<CheckRow>, std::int64_t> list_checks(Database& db, std::int64_t monitor_id,
                                                           std::int64_t limit,
                                                           std::int64_t offset);

std::int64_t count_checks_for_monitor(Database& db, std::int64_t monitor_id);

}  // namespace urlmon::repo
