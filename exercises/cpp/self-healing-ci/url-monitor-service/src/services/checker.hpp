#pragma once

#include <cstdint>
#include <string>

#include "db/database.hpp"
#include "http/http_client.hpp"
#include "models/checks.hpp"
#include "models/monitors.hpp"

namespace urlmon {

// One HTTP GET of url (see docs/spec.md section 2).
CheckResult probe_url(HttpClient& client, const std::string& url, double timeout_seconds);

void update_monitor_after_check(Database& db, std::int64_t monitor_id, MonitorStatus status,
                                std::int64_t consecutive_failures, const std::string& checked_at);

// Probes the monitor, stores the check, applies the UP/DOWN state machine
// (docs/spec.md section 3) and logs the result.
void process_monitor_check(Database& db, HttpClient& client, const MonitorRow& monitor);

}  // namespace urlmon
