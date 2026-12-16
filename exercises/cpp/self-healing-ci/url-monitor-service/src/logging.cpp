#include "logging.hpp"

#include <cxxabi.h>

#include <atomic>
#include <cstdlib>
#include <filesystem>
#include <format>
#include <fstream>
#include <iostream>
#include <map>
#include <memory>
#include <mutex>
#include <typeinfo>

#include "util/text.hpp"
#include "util/time.hpp"

namespace urlmon {
namespace {

struct LogState {
  std::mutex mutex;
  std::atomic<int> min_level{static_cast<int>(LogLevel::Info)};
  std::unique_ptr<std::ofstream> file;
  std::map<int, std::vector<LogRecord>> captures;
  int next_capture_id = 1;
};

LogState& state() {
  static LogState instance;
  return instance;
}

std::string demangle(const char* mangled) {
  int status = 0;
  std::unique_ptr<char, decltype(&std::free)> demangled(
      abi::__cxa_demangle(mangled, nullptr, nullptr, &status), &std::free);
  std::string name = status == 0 && demangled ? demangled.get() : mangled;
  // libc++ and libstdc++ put std types in inline namespaces; drop them.
  for (const std::string_view inline_ns : {"::__1", "::__cxx11"}) {
    for (auto pos = name.find(inline_ns); pos != std::string::npos; pos = name.find(inline_ns)) {
      name.erase(pos, inline_ns.size());
    }
  }
  return name;
}

void describe_into(const std::exception& error, std::string& out, int depth) {
  out += depth == 0 ? "Exception: " : "Caused by: ";
  out += std::format("{}: {}", demangle(typeid(error).name()), error.what());
  try {
    std::rethrow_if_nested(error);
  } catch (const std::exception& nested) {
    out += "\n";
    describe_into(nested, out, depth + 1);
  } catch (...) {
    out += "\nCaused by: <non-standard exception>";
  }
}

}  // namespace

std::string_view level_name(LogLevel level) {
  switch (level) {
    case LogLevel::Debug:
      return "DEBUG";
    case LogLevel::Info:
      return "INFO";
    case LogLevel::Warning:
      return "WARNING";
    case LogLevel::Error:
      return "ERROR";
  }
  return "INFO";
}

LogLevel parse_level(std::string_view name) {
  const std::string lower = to_lower(name);
  if (lower == "debug") {
    return LogLevel::Debug;
  }
  if (lower == "warning" || lower == "warn") {
    return LogLevel::Warning;
  }
  if (lower == "error") {
    return LogLevel::Error;
  }
  return LogLevel::Info;
}

std::string format_record(const LogRecord& record) {
  std::string line = std::format("{} {:<5} {} {}", log_timestamp(record.time),
                                 level_name(record.level), record.logger, record.message);
  if (!record.details.empty()) {
    std::string_view rest = record.details;
    while (!rest.empty()) {
      const auto end = rest.find('\n');
      line += "\n  ";
      line += rest.substr(0, end);
      rest = end == std::string_view::npos ? std::string_view{} : rest.substr(end + 1);
    }
  }
  return line;
}

void configure_logging(std::string_view level, const std::optional<std::string>& log_file) {
  LogState& s = state();
  std::lock_guard lock(s.mutex);
  if (s.file) {
    s.file->flush();
    s.file.reset();
  }
  if (log_file && !log_file->empty()) {
    const std::filesystem::path path(*log_file);
    if (path.has_parent_path()) {
      std::filesystem::create_directories(path.parent_path());
    }
    s.file = std::make_unique<std::ofstream>(path, std::ios::app);
  }
  s.min_level = static_cast<int>(parse_level(level));
}

void shutdown_logging() {
  LogState& s = state();
  std::lock_guard lock(s.mutex);
  if (s.file) {
    s.file->flush();
    s.file.reset();
  }
}

std::string describe_exception(const std::exception& error) {
  std::string out;
  describe_into(error, out, 0);
  return out;
}

bool Logger::is_enabled_for(LogLevel level) const {
  return static_cast<int>(level) >= state().min_level.load();
}

void Logger::log(LogLevel level, std::string_view message, std::string_view details) const {
  if (!is_enabled_for(level)) {
    return;
  }
  LogRecord record{std::chrono::system_clock::now(), level, std::string(name_), std::string(message),
                   std::string(details)};
  const std::string line = format_record(record);

  LogState& s = state();
  std::lock_guard lock(s.mutex);
  std::cerr << line << '\n';
  if (s.file) {
    *s.file << line << '\n';
    s.file->flush();
  }
  for (auto& [id, records] : s.captures) {
    records.push_back(record);
  }
}

void Logger::exception(std::string_view message, const std::exception& error) const {
  log(LogLevel::Error, message, describe_exception(error));
}

LogCapture::LogCapture() {
  LogState& s = state();
  std::lock_guard lock(s.mutex);
  id_ = s.next_capture_id++;
  s.captures[id_] = {};
}

LogCapture::~LogCapture() {
  LogState& s = state();
  std::lock_guard lock(s.mutex);
  s.captures.erase(id_);
}

std::vector<LogRecord> LogCapture::records() const {
  LogState& s = state();
  std::lock_guard lock(s.mutex);
  return s.captures.at(id_);
}

std::vector<std::string> LogCapture::messages() const {
  std::vector<std::string> out;
  for (const auto& record : records()) {
    out.push_back(record.message);
  }
  return out;
}

}  // namespace urlmon
