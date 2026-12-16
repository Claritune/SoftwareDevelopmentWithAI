#pragma once

#include <chrono>
#include <cstdint>
#include <optional>
#include <utility>
#include <vector>

#include "db/database.hpp"
#include "models/checks.hpp"
#include "models/monitors.hpp"
#include "settings.hpp"

namespace urlmon::repo {

// Throws IntegrityError when the URL already exists.
MonitorRow create_monitor(Database& db, const MonitorCreate& data, const Settings& settings);

// One page of monitors ordered by id, plus the total number of monitors.
std::pair<std::vector<MonitorRow>, std::int64_t> list_monitors(Database& db, std::int64_t limit,
                                                               std::int64_t offset);

std::optional<MonitorRow> get_monitor(Database& db, std::int64_t monitor_id);

// nullopt when the monitor does not exist. Throws IntegrityError on a URL clash.
std::optional<MonitorRow> update_monitor(Database& db, std::int64_t monitor_id,
                                         const MonitorUpdate& data);

bool delete_monitor(Database& db, std::int64_t monitor_id);

std::vector<MonitorRow> list_enabled_monitors(Database& db);

bool is_monitor_due(const MonitorRow& monitor, std::chrono::system_clock::time_point now);

std::vector<MonitorRow> get_monitors_due_for_check(Database& db,
                                                   std::chrono::system_clock::time_point now);

StatusSummary get_status_summary(Database& db);

}  // namespace urlmon::repo
