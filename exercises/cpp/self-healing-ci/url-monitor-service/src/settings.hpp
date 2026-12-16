#pragma once

#include <optional>
#include <string>

namespace urlmon {

// Service configuration. Every field can be set with the environment variable
// of the same name in upper case (DATABASE_PATH, PORT, ...) or in a .env file in
// the working directory. Environment variables win over the .env file.
struct Settings {
  std::string database_path = "url_monitor.db";
  int coordinator_tick_seconds = 5;
  int default_check_interval_seconds = 60;
  int default_timeout_seconds = 10;
  int default_failure_threshold = 3;
  std::string host = "127.0.0.1";
  int port = 8000;

  // Logging: every log record goes to stderr and, when log_file is set and not
  // empty, to that file.
  std::string log_level = "INFO";
  std::optional<std::string> log_file = "logs/url-monitor.log";

  // Optional JSON file with monitors to load at startup (see data/monitors.seed.json).
  std::optional<std::string> seed_file;

  // Throws std::invalid_argument when a numeric variable is not a number.
  static Settings from_env(const std::string& env_file = ".env");
};

}  // namespace urlmon
