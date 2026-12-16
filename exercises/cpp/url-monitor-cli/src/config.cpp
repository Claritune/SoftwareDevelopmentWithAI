#include "config.hpp"

#include <cctype>
#include <climits>
#include <optional>
#include <string>
#include <string_view>

namespace {

bool is_http_or_https_url(const std::string& url) {
  const auto has_prefix = [&](std::string_view prefix) {
    return url.size() >= prefix.size() &&
           url.compare(0, prefix.size(), prefix) == 0;
  };
  return has_prefix("http://") || has_prefix("https://");
}

std::optional<int> parse_positive_int(const std::string& text) {
  if (text.empty()) {
    return std::nullopt;
  }
  if (text[0] == '-' || text[0] == '+') {
    return std::nullopt;
  }
  long value = 0;
  for (char ch : text) {
    if (!std::isdigit(static_cast<unsigned char>(ch))) {
      return std::nullopt;
    }
    value = value * 10 + (ch - '0');
    if (value > INT_MAX) {
      return std::nullopt;
    }
  }
  if (value <= 0) {
    return std::nullopt;
  }
  return static_cast<int>(value);
}

enum class FlagKind {
  Interval,
  Timeout,
  FailureThreshold,
  LogFile,
};

std::optional<FlagKind> flag_kind(std::string_view name) {
  if (name == "--interval") {
    return FlagKind::Interval;
  }
  if (name == "--timeout") {
    return FlagKind::Timeout;
  }
  if (name == "--failure-threshold") {
    return FlagKind::FailureThreshold;
  }
  if (name == "--log-file") {
    return FlagKind::LogFile;
  }
  return std::nullopt;
}

const char* flag_label(FlagKind kind) {
  switch (kind) {
    case FlagKind::Interval:
      return "--interval";
    case FlagKind::Timeout:
      return "--timeout";
    case FlagKind::FailureThreshold:
      return "--failure-threshold";
    case FlagKind::LogFile:
      return "--log-file";
  }
  return "";
}

}  // namespace

std::variant<Config, ParseError> parse_args(int argc, char* argv[]) {
  Config config;

  for (int i = 1; i < argc; ++i) {
    const std::string arg = argv[i];
    if (arg.size() >= 2 && arg[0] == '-' && arg[1] == '-') {
      if (arg.find('=') != std::string::npos) {
        return ParseError{
            "flags must use a separate value argument, not --flag=value"};
      }

      const std::optional<FlagKind> kind = flag_kind(arg);
      if (!kind.has_value()) {
        return ParseError{"unknown flag: " + arg};
      }

      if (i + 1 >= argc) {
        return ParseError{
            std::string("missing value for flag ") + flag_label(*kind)};
      }

      const std::string value = argv[++i];
      if (value.size() >= 2 && value[0] == '-' && value[1] == '-') {
        return ParseError{
            std::string("missing value for flag ") + flag_label(*kind)};
      }

      switch (*kind) {
        case FlagKind::Interval: {
          const std::optional<int> parsed = parse_positive_int(value);
          if (!parsed.has_value()) {
            return ParseError{
                "--interval requires a positive integer"};
          }
          config.interval_seconds = *parsed;
          break;
        }
        case FlagKind::Timeout: {
          const std::optional<int> parsed = parse_positive_int(value);
          if (!parsed.has_value()) {
            return ParseError{"--timeout requires a positive integer"};
          }
          config.timeout_seconds = *parsed;
          break;
        }
        case FlagKind::FailureThreshold: {
          const std::optional<int> parsed = parse_positive_int(value);
          if (!parsed.has_value()) {
            return ParseError{
                "--failure-threshold requires a positive integer"};
          }
          config.failure_threshold = *parsed;
          break;
        }
        case FlagKind::LogFile:
          config.log_file = value;
          break;
      }
      continue;
    }

    if (!is_http_or_https_url(arg)) {
      return ParseError{
          "URL must use http:// or https:// scheme: " + arg};
    }
    config.urls.push_back(arg);
  }

  if (config.urls.empty()) {
    return ParseError{"at least one URL is required"};
  }

  return config;
}