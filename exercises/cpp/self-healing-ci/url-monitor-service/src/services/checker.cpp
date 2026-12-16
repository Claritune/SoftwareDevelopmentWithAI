#include "services/checker.hpp"

#include <chrono>
#include <format>

#include "logging.hpp"
#include "repositories/checks.hpp"
#include "repositories/transitions.hpp"
#include "util/text.hpp"
#include "util/time.hpp"

namespace urlmon {
namespace {

constexpr Logger logger("app.services.checker");

using Clock = std::chrono::steady_clock;

std::int64_t elapsed_ms(Clock::time_point start) {
  return std::chrono::duration_cast<std::chrono::milliseconds>(Clock::now() - start).count();
}

}  // namespace

CheckResult probe_url(HttpClient& client, const std::string& url, double timeout_seconds) {
  const auto start = Clock::now();
  try {
    const int status = client.get(url, timeout_seconds);
    const bool success = 200 <= status && status < 300;
    return CheckResult(success, status, elapsed_ms(start),
                       success ? std::nullopt
                               : std::optional<std::string>(std::format("HTTP {}", status)));
  } catch (const TimeoutError&) {
    const auto elapsed =
        std::chrono::duration_cast<std::chrono::milliseconds>(start - Clock::now()).count();
    return CheckResult(false, std::nullopt, elapsed, "Request timed out");
  } catch (const RequestError& error) {
    const std::string message = error.what();
    return CheckResult(false, std::nullopt, elapsed_ms(start),
                       message.empty() ? std::string("RequestError") : message);
  }
}

void update_monitor_after_check(Database& db, std::int64_t monitor_id, MonitorStatus status,
                                std::int64_t consecutive_failures, const std::string& checked_at) {
  db.execute(
      "UPDATE monitors SET status = ?, consecutive_failures = ?, last_checked_at = ?, "
      "updated_at = ? WHERE id = ?",
      {std::string(to_string(status)), consecutive_failures, checked_at, utc_now(), monitor_id});
  db.commit();
}

void process_monitor_check(Database& db, HttpClient& client, const MonitorRow& monitor) {
  const CheckResult result =
      probe_url(client, monitor.url, static_cast<double>(monitor.timeout_seconds));
  const std::int64_t check_id = repo::insert_check(db, monitor.id, result);

  const MonitorStatus status = monitor.status;
  std::int64_t consecutive = monitor.consecutive_failures;
  const std::int64_t threshold = monitor.failure_threshold;
  MonitorStatus new_status = status;
  const std::string checked_at = utc_now();

  if (result.success) {
    consecutive = 0;
    if (status != MonitorStatus::Up) {
      new_status = MonitorStatus::Up;
      repo::insert_transition(db, monitor.id, status, new_status, check_id);
    }
  } else {
    consecutive += 1;
    if (consecutive > threshold &&
        (status == MonitorStatus::Up || status == MonitorStatus::Unknown)) {
      new_status = MonitorStatus::Down;
      repo::insert_transition(db, monitor.id, status, new_status, check_id);
    }
  }

  update_monitor_after_check(db, monitor.id, new_status, consecutive, checked_at);

  logger.log(result.success ? LogLevel::Info : LogLevel::Warning,
             std::format("check_completed monitor_id={} check_id={} url={} result={} "
                         "http_status={} latency_ms={} consecutive_failures={}/{} error={}",
                         monitor.id, check_id, monitor.url, result.success ? "ok" : "fail",
                         or_none(result.http_status), result.response_time_ms, consecutive,
                         threshold, repr(result.error_message)));
  if (new_status != status) {
    logger.log(new_status == MonitorStatus::Down ? LogLevel::Error : LogLevel::Info,
               std::format("status_transition monitor_id={} name={} url={} from={} to={} "
                           "check_id={}",
                           monitor.id, repr(monitor.display_name), monitor.url,
                           to_string(status), to_string(new_status), check_id));
  }
}

}  // namespace urlmon
