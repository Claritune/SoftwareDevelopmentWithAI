#pragma once

#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

#include "db/database.hpp"
#include "models/common.hpp"

namespace urlmon {

enum class MonitorStatus { Unknown, Up, Down };

std::string_view to_string(MonitorStatus status);
// Throws std::invalid_argument for anything but "UNKNOWN", "UP" or "DOWN".
MonitorStatus parse_status(std::string_view text);

// A monitors table row: configuration plus runtime state.
struct MonitorRow {
  std::int64_t id = 0;
  std::string url;
  std::optional<std::string> display_name;
  std::vector<std::string> tags;
  bool enabled = true;
  std::int64_t check_interval_seconds = 0;
  std::int64_t timeout_seconds = 0;
  std::int64_t failure_threshold = 0;
  MonitorStatus status = MonitorStatus::Unknown;
  std::int64_t consecutive_failures = 0;
  std::optional<std::string> last_checked_at;
  std::string created_at;
  std::string updated_at;
};

// Body of POST /api/v1/monitors (and one seed file entry).
struct MonitorCreate {
  std::string url;
  std::optional<std::string> display_name;
  std::optional<std::vector<std::string>> tags;
  std::optional<std::int64_t> check_interval_seconds;
  std::optional<std::int64_t> timeout_seconds;
  std::optional<std::int64_t> failure_threshold;
  bool enabled = true;

  // Throws ValidationError. loc_prefix is "body" for requests, "" for seed entries.
  static MonitorCreate from_json(const Json& body, const std::string& loc_prefix = "body");
};

// Body of PATCH /api/v1/monitors/{id}. A field that is absent or null is left
// unchanged.
struct MonitorUpdate {
  std::optional<std::string> url;
  std::optional<std::string> display_name;
  std::optional<std::vector<std::string>> tags;
  std::optional<std::int64_t> check_interval_seconds;
  std::optional<std::int64_t> timeout_seconds;
  std::optional<std::int64_t> failure_threshold;
  std::optional<bool> enabled;
  // Names of the known fields present in the body, sorted (for the log).
  std::vector<std::string> fields_set;

  static MonitorUpdate from_json(const Json& body, const std::string& loc_prefix = "body");
};

std::vector<std::string> tags_from_db(const std::optional<std::string>& raw);
MonitorRow row_to_monitor_row(const DbRow& row);

OrderedJson to_json(const MonitorRow& row);

}  // namespace urlmon
