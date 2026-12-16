#include "repositories/monitors.hpp"

#include "db/helpers.hpp"
#include "util/text.hpp"
#include "util/time.hpp"

namespace urlmon::repo {
namespace {

std::int64_t or_default(const std::optional<std::int64_t>& value, int fallback) {
  return value && *value != 0 ? *value : fallback;
}

DbValue tags_to_db(const std::optional<std::vector<std::string>>& tags) {
  if (!tags) {
    return nullptr;
  }
  return Json(*tags).dump();
}

}  // namespace

MonitorRow create_monitor(Database& db, const MonitorCreate& data, const Settings& settings) {
  const std::string now = utc_now();
  db.execute(
      "INSERT INTO monitors (url, display_name, tags, enabled, check_interval_seconds, "
      "timeout_seconds, failure_threshold, status, created_at, updated_at) "
      "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
      {
          data.url,
          nullable(data.display_name),
          tags_to_db(data.tags),
          std::int64_t{data.enabled ? 1 : 0},
          or_default(data.check_interval_seconds, settings.default_check_interval_seconds),
          or_default(data.timeout_seconds, settings.default_timeout_seconds),
          or_default(data.failure_threshold, settings.default_failure_threshold),
          std::string(to_string(MonitorStatus::Unknown)),
          now,
          now,
      });
  db.commit();
  const std::int64_t monitor_id = last_insert_id(db);
  auto row = get_monitor(db, monitor_id);
  if (!row) {
    throw std::logic_error("create_monitor: inserted monitor not found");
  }
  return *row;
}

std::pair<std::vector<MonitorRow>, std::int64_t> list_monitors(Database& db, std::int64_t limit,
                                                               std::int64_t offset) {
  const std::int64_t total = db.query_row("SELECT COUNT(*) FROM monitors").get_int(0);
  std::vector<MonitorRow> items;
  for (const auto& row :
       db.query("SELECT * FROM monitors ORDER BY id LIMIT ?, ?", {limit, offset})) {
    items.push_back(row_to_monitor_row(row));
  }
  return {items, total};
}

std::optional<MonitorRow> get_monitor(Database& db, std::int64_t monitor_id) {
  auto row = db.query_one("SELECT * FROM monitors WHERE id = ?", {monitor_id});
  if (!row) {
    return std::nullopt;
  }
  return row_to_monitor_row(*row);
}

std::optional<MonitorRow> update_monitor(Database& db, std::int64_t monitor_id,
                                         const MonitorUpdate& data) {
  auto existing = get_monitor(db, monitor_id);
  if (!existing) {
    return std::nullopt;
  }

  std::vector<std::string> fields;
  DbParams values;

  if (data.url) {
    fields.emplace_back("url = ?");
    values.emplace_back(*data.url);
  }
  if (data.display_name) {
    fields.emplace_back("display_name = ?");
    values.emplace_back(*data.display_name);
  }
  if (data.tags) {
    fields.emplace_back("tags = ?");
    values.push_back(tags_to_db(data.tags));
  }
  if (data.check_interval_seconds) {
    fields.emplace_back("check_interval_seconds = ?");
    values.emplace_back(*data.check_interval_seconds);
  }
  if (data.timeout_seconds) {
    fields.emplace_back("timeout_seconds = ?");
    values.emplace_back(*data.timeout_seconds);
  }
  if (data.failure_threshold) {
    fields.emplace_back("failure_threshold = ?");
    values.emplace_back(*data.failure_threshold);
  }
  if (data.enabled == true) {
    fields.emplace_back("enabled = ?");
    values.emplace_back(std::int64_t{*data.enabled ? 1 : 0});
  }

  if (fields.empty()) {
    return existing;
  }

  fields.emplace_back("updated_at = ?");
  values.emplace_back(utc_now());
  values.emplace_back(monitor_id);

  db.execute("UPDATE monitors SET " + join(fields, ", ") + " WHERE id = ?", values);
  db.commit();
  return get_monitor(db, monitor_id);
}

bool delete_monitor(Database& db, std::int64_t monitor_id) {
  const auto result = db.execute("DELETE FROM monitors WHERE id = ?", {monitor_id});
  db.commit();
  return result.rows_affected > 0;
}

std::vector<MonitorRow> list_enabled_monitors(Database& db) {
  std::vector<MonitorRow> monitors;
  for (const auto& row : db.query("SELECT * FROM monitors WHERE enabled = 1")) {
    monitors.push_back(row_to_monitor_row(row));
  }
  return monitors;
}

bool is_monitor_due(const MonitorRow& monitor, std::chrono::system_clock::time_point now) {
  if (!monitor.last_checked_at) {
    return true;
  }
  const auto last = parse_iso(*monitor.last_checked_at);
  const auto elapsed = std::chrono::duration<double>(now - last).count();
  return elapsed >= static_cast<double>(monitor.check_interval_seconds);
}

std::vector<MonitorRow> get_monitors_due_for_check(Database& db,
                                                   std::chrono::system_clock::time_point now) {
  std::vector<MonitorRow> due;
  for (auto& monitor : list_enabled_monitors(db)) {
    if (is_monitor_due(monitor, now)) {
      due.push_back(std::move(monitor));
    }
  }
  return due;
}

StatusSummary get_status_summary(Database& db) {
  const DbRow counts = db.query_row(
      "SELECT "
      "COUNT(*) AS total, "
      "SUM(CASE WHEN status = 'UP' THEN 1 ELSE 0 END) AS up, "
      "SUM(CASE WHEN status = 'DOWN' THEN 1 ELSE 0 END) AS down, "
      "SUM(CASE WHEN status = 'UNKNOWN' THEN 1 ELSE 0 END) AS unknown "
      "FROM monitors");

  StatusSummary summary;
  summary.total = counts.get_int("total");
  summary.up = counts.get_optional_int("up").value_or(0);
  summary.down = counts.get_optional_int("down").value_or(0);
  summary.unknown = counts.get_optional_int("unknown").value_or(0);

  for (const auto& row :
       db.query("SELECT id, url, status, consecutive_failures FROM monitors ORDER BY id")) {
    summary.monitors.push_back(MonitorSummary{
        row.get_int("id"),
        row.get_text("url"),
        parse_status(row.get_text("status")),
        row.get_int("consecutive_failures"),
    });
  }
  return summary;
}

}  // namespace urlmon::repo
