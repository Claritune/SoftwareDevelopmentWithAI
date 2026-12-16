#include "repositories/transitions.hpp"

#include "util/time.hpp"

namespace urlmon::repo {

TransitionRow row_to_transition_row(const DbRow& row) {
  TransitionRow transition;
  transition.id = row.get_int("id");
  transition.monitor_id = row.get_int("monitor_id");
  transition.transitioned_at = row.get_text("transitioned_at");
  transition.from_status = parse_status(row.get_text("from_status"));
  transition.to_status = parse_status(row.get_text("to_status"));
  transition.check_id = row.get_int("check_id");
  return transition;
}

void insert_transition(Database& db, std::int64_t monitor_id, MonitorStatus from_status,
                       MonitorStatus to_status, std::int64_t check_id) {
  db.execute(
      "INSERT INTO transitions (monitor_id, transitioned_at, from_status, to_status, check_id) "
      "VALUES (?, ?, ?, ?, ?)",
      {monitor_id, utc_now(), std::string(to_string(from_status)),
       std::string(to_string(to_status)), check_id});
  db.commit();
}

std::pair<std::vector<TransitionRow>, std::int64_t> list_transitions(Database& db,
                                                                     std::int64_t monitor_id,
                                                                     std::int64_t limit,
                                                                     std::int64_t offset) {
  const std::int64_t total =
      db.query_row("SELECT COUNT(*) FROM transitions WHERE monitor_id = ?", {monitor_id}).get_int(0);

  std::vector<TransitionRow> items;
  for (const auto& row : db.query(
           "SELECT * FROM transitions WHERE monitor_id = ? "
           "ORDER BY transitioned_at DESC LIMIT ? OFFSET ?",
           {monitor_id, limit, offset})) {
    items.push_back(row_to_transition_row(row));
  }
  return {items, total};
}

}  // namespace urlmon::repo
