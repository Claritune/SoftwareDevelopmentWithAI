#include "models/checks.hpp"

#include <format>
#include <stdexcept>

namespace urlmon {

CheckResult::CheckResult(bool success_, std::optional<std::int64_t> http_status_,
                         std::int64_t response_time_ms_,
                         std::optional<std::string> error_message_)
    : success(success_),
      http_status(http_status_),
      response_time_ms(response_time_ms_),
      error_message(std::move(error_message_)) {
  if (response_time_ms < 0) {
    throw std::invalid_argument(std::format(
        "1 validation error for CheckResult: response_time_ms should be greater than or equal "
        "to 0 [input_value={}]",
        response_time_ms));
  }
  if (http_status && (*http_status < 100 || *http_status > 599)) {
    throw std::invalid_argument(std::format(
        "1 validation error for CheckResult: http_status should be between 100 and 599 "
        "[input_value={}]",
        *http_status));
  }
}

OrderedJson to_json(const CheckRow& row) {
  OrderedJson out;
  out["id"] = row.id;
  out["monitor_id"] = row.monitor_id;
  out["checked_at"] = row.checked_at;
  out["http_status"] = row.http_status ? OrderedJson(*row.http_status) : OrderedJson(nullptr);
  out["response_time_ms"] = row.response_time_ms;
  out["success"] = row.success;
  out["error_message"] =
      row.error_message ? OrderedJson(*row.error_message) : OrderedJson(nullptr);
  return out;
}

OrderedJson to_json(const TransitionRow& row) {
  OrderedJson out;
  out["id"] = row.id;
  out["monitor_id"] = row.monitor_id;
  out["transitioned_at"] = row.transitioned_at;
  out["from_status"] = to_string(row.from_status);
  out["to_status"] = to_string(row.to_status);
  out["check_id"] = row.check_id;
  return out;
}

OrderedJson to_json(const StatusSummary& summary) {
  OrderedJson out;
  out["total"] = summary.total;
  out["up"] = summary.up;
  out["down"] = summary.down;
  out["unknown"] = summary.unknown;
  out["monitors"] = OrderedJson::array();
  for (const auto& m : summary.monitors) {
    OrderedJson item;
    item["id"] = m.id;
    item["url"] = m.url;
    item["status"] = to_string(m.status);
    item["consecutive_failures"] = m.consecutive_failures;
    out["monitors"].push_back(std::move(item));
  }
  return out;
}

}  // namespace urlmon
