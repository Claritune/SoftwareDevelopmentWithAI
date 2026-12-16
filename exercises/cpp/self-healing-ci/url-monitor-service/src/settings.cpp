#include "settings.hpp"

#include <cctype>
#include <cstdlib>
#include <format>
#include <fstream>
#include <map>
#include <stdexcept>

namespace urlmon {
namespace {

std::string trim(const std::string& text) {
  const auto begin = text.find_first_not_of(" \t\r\n");
  if (begin == std::string::npos) {
    return "";
  }
  const auto end = text.find_last_not_of(" \t\r\n");
  return text.substr(begin, end - begin + 1);
}

std::map<std::string, std::string> read_env_file(const std::string& path) {
  std::map<std::string, std::string> values;
  std::ifstream in(path);
  std::string line;
  while (std::getline(in, line)) {
    line = trim(line);
    if (line.empty() || line.front() == '#') {
      continue;
    }
    if (line.starts_with("export ")) {
      line = trim(line.substr(7));
    }
    const auto eq = line.find('=');
    if (eq == std::string::npos) {
      continue;
    }
    std::string key = trim(line.substr(0, eq));
    std::string value = trim(line.substr(eq + 1));
    if (value.size() >= 2 && (value.front() == '"' || value.front() == '\'') &&
        value.back() == value.front()) {
      value = value.substr(1, value.size() - 2);
    }
    for (char& c : key) {
      c = static_cast<char>(std::toupper(static_cast<unsigned char>(c)));
    }
    values[key] = value;
  }
  return values;
}

class Source {
 public:
  explicit Source(const std::string& env_file) : file_values_(read_env_file(env_file)) {}

  [[nodiscard]] std::optional<std::string> get(const std::string& key) const {
    if (const char* value = std::getenv(key.c_str()); value != nullptr) {
      return std::string(value);
    }
    if (const auto it = file_values_.find(key); it != file_values_.end()) {
      return it->second;
    }
    return std::nullopt;
  }

  void read(const std::string& key, std::string& target) const {
    if (auto value = get(key)) {
      target = *value;
    }
  }

  void read(const std::string& key, std::optional<std::string>& target) const {
    if (auto value = get(key)) {
      target = *value;
    }
  }

  void read(const std::string& key, int& target) const {
    const auto value = get(key);
    if (!value) {
      return;
    }
    std::size_t used = 0;
    try {
      target = std::stoi(*value, &used);
    } catch (const std::exception&) {
      used = 0;
    }
    if (used == 0 || used != value->size()) {
      throw std::invalid_argument(
          std::format("{}: Input should be a valid integer, got '{}'", key, *value));
    }
  }

 private:
  std::map<std::string, std::string> file_values_;
};

}  // namespace

Settings Settings::from_env(const std::string& env_file) {
  const Source source(env_file);
  Settings s;
  source.read("DATABASE_PATH", s.database_path);
  source.read("COORDINATOR_TICK_SECONDS", s.coordinator_tick_seconds);
  source.read("DEFAULT_CHECK_INTERVAL_SECONDS", s.default_check_interval_seconds);
  source.read("DEFAULT_TIMEOUT_SECONDS", s.default_timeout_seconds);
  source.read("DEFAULT_FAILURE_THRESHOLD", s.default_failure_threshold);
  source.read("HOST", s.host);
  source.read("PORT", s.port);
  source.read("LOG_LEVEL", s.log_level);
  source.read("LOG_FILE", s.log_file);
  source.read("SEED_FILE", s.seed_file);
  return s;
}

}  // namespace urlmon
