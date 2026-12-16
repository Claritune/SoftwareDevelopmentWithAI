#pragma once

#include <cstdint>
#include <optional>
#include <string>
#include <vector>

#include "models/common.hpp"
#include "models/monitors.hpp"

namespace urlmon {

// Outcome of one probe, before it is stored. Like the request models, it checks
// its invariants on construction and throws std::invalid_argument if they do
// not hold.
struct CheckResult {
  CheckResult(bool success, std::optional<std::int64_t> http_status,
              std::int64_t response_time_ms, std::optional<std::string> error_message);

  bool success;
  std::optional<std::int64_t> http_status;
  std::int64_t response_time_ms;
  std::optional<std::string> error_message;
};

struct CheckRow {
  std::int64_t id = 0;
  std::int64_t monitor_id = 0;
  std::string checked_at;
  std::optional<std::int64_t> http_status;
  std::int64_t response_time_ms = 0;
  bool success = false;
  std::optional<std::string> error_message;
};

struct TransitionRow {
  std::int64_t id = 0;
  std::int64_t monitor_id = 0;
  std::string transitioned_at;
  MonitorStatus from_status = MonitorStatus::Unknown;
  MonitorStatus to_status = MonitorStatus::Unknown;
  std::int64_t check_id = 0;
};

struct MonitorSummary {
  std::int64_t id = 0;
  std::string url;
  MonitorStatus status = MonitorStatus::Unknown;
  std::int64_t consecutive_failures = 0;
};

struct StatusSummary {
  std::int64_t total = 0;
  std::int64_t up = 0;
  std::int64_t down = 0;
  std::int64_t unknown = 0;
  std::vector<MonitorSummary> monitors;
};

OrderedJson to_json(const CheckRow& row);
OrderedJson to_json(const TransitionRow& row);
OrderedJson to_json(const StatusSummary& summary);

}  // namespace urlmon
