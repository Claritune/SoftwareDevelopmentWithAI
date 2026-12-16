#include "repositories/checks.hpp"

#include "util/time.hpp"

namespace urlmon::repo {

CheckRow row_to_check_row(const DbRow& row) {
  CheckRow check;
  check.id = row.get_int("id");
  check.monitor_id = row.get_int("monitor_id");
  check.checked_at = row.get_text("checked_at");
  check.http_status = row.get_int("http_status");
  check.response_time_ms = row.get_int("response_time_ms");
  check.success = row.get_int("success") != 0;
  check.error_message = row.get_optional_text("error_message");
  return check;
}

std::int64_t insert_check(Database& db, std::int64_t monitor_id, const CheckResult& result) {
  const std::string now = utc_now();
  const auto inserted = db.execute(
      "INSERT INTO checks (monitor_id, checked_at, http_status, response_time_ms, success, "
      "error_message) VALUES (?, ?, ?, ?, ?, ?)",
      {
          monitor_id,
          now,
          nullable(result.http_status),
          result.response_time_ms,
          std::int64_t{result.success ? 1 : 0},
          nullable(result.error_message),
      });
  db.commit();
  return inserted.last_row_id;
}

std::pair<std::vector<CheckRow>, std::int64_t> list_checks(Database& db, std::int64_t monitor_id,
                                                           std::int64_t limit,
                                                           std::int64_t offset) {
  const std::int64_t total =
      db.query_row("SELECT COUNT(*) FROM checks WHERE monitor_id = ?", {monitor_id}).get_int(0);

  std::vector<CheckRow> items;
  for (const auto& row : db.query(
           "SELECT * FROM checks WHERE monitor_id = ? ORDER BY checked_at DESC LIMIT ? OFFSET ?",
           {monitor_id, limit, offset})) {
    items.push_back(row_to_check_row(row));
  }
  return {items, total};
}

std::int64_t count_checks_for_monitor(Database& db, std::int64_t monitor_id) {
  return db.query_row("SELECT COUNT(*) FROM checks WHERE monitor_id = ?", {monitor_id}).get_int(0);
}

}  // namespace urlmon::repo
