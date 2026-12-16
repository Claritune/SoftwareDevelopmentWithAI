#pragma once
#include <optional>
#include <string>
#include <variant>
#include <vector>

struct Config {
  int interval_seconds = 30;
  int timeout_seconds = 10;
  int failure_threshold = 3;
  std::optional<std::string> log_file;
  std::vector<std::string> urls;
};

struct ParseError { std::string message; };

std::variant<Config, ParseError> parse_args(int argc, char* argv[]);