#include "notifier.hpp"
#include "checker.hpp"
#include <chrono>
#include <ctime>
#include <sstream>
#include <stdexcept>
#include <string>

namespace {

std::string format_timestamp(std::chrono::system_clock::time_point when) {
  const std::time_t t = std::chrono::system_clock::to_time_t(when);
  std::tm tm{};
  gmtime_r(&t, &tm);
  char buf[32];
  std::strftime(buf, sizeof(buf), "%Y-%m-%dT%H:%M:%SZ", &tm);
  return buf;
}

std::string keyword_field(TransitionKind kind) {
  if (kind == TransitionKind::Down) {
    return "DOWN";
  }
  return "UP  ";
}

std::string format_detail(const Transition& transition) {
  if (transition.kind == TransitionKind::Down) {
    return std::to_string(transition.consecutive_failures) +
           " consecutive failures, last: " + reason_text(transition.result);
  }
  return "HTTP " + std::to_string(transition.result.http_status) + ", " +
         std::to_string(transition.result.latency_ms) + "ms";
}

std::string format_line(const Transition& transition) {
  std::ostringstream line;
  line << '[' << format_timestamp(transition.when) << "] "
       << keyword_field(transition.kind) << "  " << transition.url << "  ("
       << format_detail(transition) << ")\n";
  return line.str();
}

}  // namespace

Notifier::Notifier(std::ostream& out,
                   const std::optional<std::string>& log_file)
    : out_(out) {
  if (!log_file) {
    return;
  }
  std::ofstream file(*log_file, std::ios::app);
  if (!file) {
    throw std::runtime_error("cannot open log file: " + *log_file);
  }
  log_file_ = std::move(file);
}

void Notifier::emit(const Transition& transition) {
  const std::string line = format_line(transition);
  out_ << line;
  out_.flush();
  if (log_file_) {
    *log_file_ << line;
    log_file_->flush();
  }
}