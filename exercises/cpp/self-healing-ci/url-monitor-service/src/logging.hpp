#pragma once

// Process-wide logging.
//
// Format (one record per line; exception details follow on indented lines):
//
//   2026-12-14T09:30:01.123Z INFO  app.services.checker check_completed monitor_id=4 ...
//
// The message is an event name followed by key=value pairs, so the log can be
// filtered with grep/awk as well as read by people.

#include <chrono>
#include <exception>
#include <functional>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace urlmon {

enum class LogLevel { Debug = 10, Info = 20, Warning = 30, Error = 40 };

std::string_view level_name(LogLevel level);
LogLevel parse_level(std::string_view name);  // "INFO", "debug", ... ; unknown -> Info

struct LogRecord {
  std::chrono::system_clock::time_point time;
  LogLevel level;
  std::string logger;
  std::string message;
  // Extra lines printed after the record, e.g. exception details. May be empty.
  std::string details;
};

std::string format_record(const LogRecord& record);

// Attaches stderr (and, when log_file is set and non-empty, file) output.
// Safe to call more than once: earlier outputs are replaced, so tests that
// create several apps do not duplicate output. The file is opened for append.
void configure_logging(std::string_view level, const std::optional<std::string>& log_file);

// Flushes and closes the log file, if any. stderr output stays on.
void shutdown_logging();

// Describes an exception for the log: its dynamic type and what(), followed by
// any exceptions nested inside it (std::throw_with_nested), one per line.
std::string describe_exception(const std::exception& error);

class Logger {
 public:
  explicit constexpr Logger(std::string_view name) noexcept : name_(name) {}

  [[nodiscard]] bool is_enabled_for(LogLevel level) const;

  void log(LogLevel level, std::string_view message, std::string_view details = {}) const;
  void debug(std::string_view message) const { log(LogLevel::Debug, message); }
  void info(std::string_view message) const { log(LogLevel::Info, message); }
  void warning(std::string_view message) const { log(LogLevel::Warning, message); }
  void error(std::string_view message) const { log(LogLevel::Error, message); }
  // Logs at ERROR with the exception's description on the following lines.
  void exception(std::string_view message, const std::exception& error) const;

  [[nodiscard]] std::string_view name() const { return name_; }

 private:
  std::string_view name_;
};

// Test helper: collects every record emitted while it is alive.
class LogCapture {
 public:
  LogCapture();
  ~LogCapture();
  LogCapture(const LogCapture&) = delete;
  LogCapture& operator=(const LogCapture&) = delete;

  [[nodiscard]] std::vector<LogRecord> records() const;
  [[nodiscard]] std::vector<std::string> messages() const;

 private:
  int id_;
};

}  // namespace urlmon
