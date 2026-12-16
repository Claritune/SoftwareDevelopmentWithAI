#include "models/monitors.hpp"

#include <algorithm>
#include <format>
#include <stdexcept>

namespace urlmon {

std::string_view to_string(MonitorStatus status) {
  switch (status) {
    case MonitorStatus::Unknown:
      return "UNKNOWN";
    case MonitorStatus::Up:
      return "UP";
    case MonitorStatus::Down:
      return "DOWN";
  }
  return "UNKNOWN";
}

MonitorStatus parse_status(std::string_view text) {
  if (text == "UNKNOWN") {
    return MonitorStatus::Unknown;
  }
  if (text == "UP") {
    return MonitorStatus::Up;
  }
  if (text == "DOWN") {
    return MonitorStatus::Down;
  }
  throw std::invalid_argument(std::format("'{}' is not a valid MonitorStatus", text));
}

MonitorCreate MonitorCreate::from_json(const Json& body, const std::string& loc_prefix) {
  require_object(body, loc_prefix);
  FieldReader reader(body, loc_prefix);
  MonitorCreate data;

  reader.require("url");
  if (reader.is_null("url")) {
    reader.fail("url", "URL input should be a string or URL");
  } else if (auto url = reader.url_field("url")) {
    data.url = *url;
  }
  data.display_name = reader.string_field("display_name");
  data.tags = reader.string_list_field("tags");
  data.check_interval_seconds = reader.int_field("check_interval_seconds");
  data.timeout_seconds = reader.int_field("timeout_seconds");
  data.failure_threshold = reader.int_field("failure_threshold");
  if (reader.is_null("enabled")) {
    reader.fail("enabled", "Input should be a valid boolean");
  } else if (auto enabled = reader.bool_field("enabled")) {
    data.enabled = *enabled;
  }

  reader.throw_if_errors();
  return data;
}

MonitorUpdate MonitorUpdate::from_json(const Json& body, const std::string& loc_prefix) {
  require_object(body, loc_prefix);
  FieldReader reader(body, loc_prefix);
  MonitorUpdate data;

  data.url = reader.url_field("url");
  data.display_name = reader.string_field("display_name");
  data.tags = reader.string_list_field("tags");
  data.check_interval_seconds = reader.int_field("check_interval_seconds");
  data.timeout_seconds = reader.int_field("timeout_seconds");
  data.failure_threshold = reader.int_field("failure_threshold");
  if (!reader.is_null("enabled")) {
    data.enabled = reader.bool_field("enabled");
  }

  for (const char* name : {"url", "display_name", "tags", "check_interval_seconds",
                           "timeout_seconds", "failure_threshold", "enabled"}) {
    if (reader.has(name)) {
      data.fields_set.emplace_back(name);
    }
  }
  std::sort(data.fields_set.begin(), data.fields_set.end());

  reader.throw_if_errors();
  return data;
}

std::vector<std::string> tags_from_db(const std::optional<std::string>& raw) {
  if (!raw) {
    return {};
  }
  return Json::parse(*raw).get<std::vector<std::string>>();
}

MonitorRow row_to_monitor_row(const DbRow& row) {
  MonitorRow m;
  m.id = row.get_int("id");
  m.url = row.get_text("url");
  m.display_name = row.get_optional_text("display_name");
  m.tags = tags_from_db(row.get_optional_text("tags"));
  m.enabled = row.get_int("enabled") != 0;
  m.check_interval_seconds = row.get_int("check_interval_seconds");
  m.timeout_seconds = row.get_int("timeout_seconds");
  m.failure_threshold = row.get_int("failure_threshold");
  m.status = parse_status(row.get_text("status"));
  m.consecutive_failures = row.get_int("consecutive_failures");
  m.last_checked_at = row.get_optional_text("last_checked_at");
  m.created_at = row.get_text("created_at");
  m.updated_at = row.get_text("updated_at");
  return m;
}

namespace {

OrderedJson optional_json(const std::optional<std::string>& value) {
  return value ? OrderedJson(*value) : OrderedJson(nullptr);
}

}  // namespace

OrderedJson to_json(const MonitorRow& row) {
  OrderedJson out;
  out["id"] = row.id;
  out["url"] = row.url;
  out["display_name"] = optional_json(row.display_name);
  out["tags"] = row.tags;
  out["enabled"] = row.enabled;
  out["check_interval_seconds"] = row.check_interval_seconds;
  out["timeout_seconds"] = row.timeout_seconds;
  out["failure_threshold"] = row.failure_threshold;
  out["status"] = to_string(row.status);
  out["consecutive_failures"] = row.consecutive_failures;
  out["last_checked_at"] = optional_json(row.last_checked_at);
  out["created_at"] = row.created_at;
  out["updated_at"] = row.updated_at;
  return out;
}

}  // namespace urlmon
