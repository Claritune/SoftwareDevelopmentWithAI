#include "util/time.hpp"

#include <cctype>
#include <ctime>
#include <format>
#include <stdexcept>

namespace urlmon {
namespace {

std::tm to_utc_tm(std::time_t seconds) {
  std::tm tm{};
  gmtime_r(&seconds, &tm);
  return tm;
}

int parse_digits(std::string_view text, std::size_t& pos, std::size_t count) {
  if (pos + count > text.size()) {
    throw std::invalid_argument(std::format("Invalid isoformat string: '{}'", text));
  }
  int value = 0;
  for (std::size_t i = 0; i < count; ++i) {
    const char c = text[pos + i];
    if (std::isdigit(static_cast<unsigned char>(c)) == 0) {
      throw std::invalid_argument(std::format("Invalid isoformat string: '{}'", text));
    }
    value = value * 10 + (c - '0');
  }
  pos += count;
  return value;
}

void expect(std::string_view text, std::size_t& pos, char c) {
  if (pos >= text.size() || text[pos] != c) {
    throw std::invalid_argument(std::format("Invalid isoformat string: '{}'", text));
  }
  ++pos;
}

}  // namespace

std::string format_iso(SystemClock::time_point tp) {
  using namespace std::chrono;
  const auto micros = duration_cast<microseconds>(tp.time_since_epoch()).count();
  auto seconds = micros / 1'000'000;
  auto fraction = micros % 1'000'000;
  if (fraction < 0) {
    fraction += 1'000'000;
    --seconds;
  }
  const std::tm tm = to_utc_tm(static_cast<std::time_t>(seconds));
  return std::format("{:04}-{:02}-{:02}T{:02}:{:02}:{:02}.{:06}+00:00", tm.tm_year + 1900,
                     tm.tm_mon + 1, tm.tm_mday, tm.tm_hour, tm.tm_min, tm.tm_sec, fraction);
}

std::string utc_now() { return format_iso(SystemClock::now()); }

SystemClock::time_point parse_iso(std::string_view text) {
  std::size_t pos = 0;
  std::tm tm{};
  tm.tm_year = parse_digits(text, pos, 4) - 1900;
  expect(text, pos, '-');
  tm.tm_mon = parse_digits(text, pos, 2) - 1;
  expect(text, pos, '-');
  tm.tm_mday = parse_digits(text, pos, 2);
  expect(text, pos, 'T');
  tm.tm_hour = parse_digits(text, pos, 2);
  expect(text, pos, ':');
  tm.tm_min = parse_digits(text, pos, 2);
  expect(text, pos, ':');
  tm.tm_sec = parse_digits(text, pos, 2);

  long micros = 0;
  if (pos < text.size() && text[pos] == '.') {
    ++pos;
    int digits = 0;
    while (pos < text.size() && std::isdigit(static_cast<unsigned char>(text[pos])) != 0) {
      if (digits < 6) {
        micros = micros * 10 + (text[pos] - '0');
      }
      ++digits;
      ++pos;
    }
    if (digits == 0) {
      throw std::invalid_argument(std::format("Invalid isoformat string: '{}'", text));
    }
    for (; digits < 6; ++digits) {
      micros *= 10;
    }
  }

  long offset_seconds = 0;
  if (pos < text.size() && text[pos] == 'Z') {
    ++pos;
  } else if (pos < text.size() && (text[pos] == '+' || text[pos] == '-')) {
    const int sign = text[pos] == '-' ? -1 : 1;
    ++pos;
    const int hours = parse_digits(text, pos, 2);
    expect(text, pos, ':');
    const int minutes = parse_digits(text, pos, 2);
    offset_seconds = sign * (hours * 3600L + minutes * 60L);
  }
  if (pos != text.size()) {
    throw std::invalid_argument(std::format("Invalid isoformat string: '{}'", text));
  }

  const std::time_t seconds = timegm(&tm) - offset_seconds;
  return SystemClock::time_point{std::chrono::seconds{seconds} + std::chrono::microseconds{micros}};
}

std::string log_timestamp(SystemClock::time_point tp) {
  using namespace std::chrono;
  const auto millis = duration_cast<milliseconds>(tp.time_since_epoch()).count();
  const std::tm tm = to_utc_tm(static_cast<std::time_t>(millis / 1000));
  return std::format("{:04}-{:02}-{:02}T{:02}:{:02}:{:02}.{:03}Z", tm.tm_year + 1900,
                     tm.tm_mon + 1, tm.tm_mday, tm.tm_hour, tm.tm_min, tm.tm_sec, millis % 1000);
}

}  // namespace urlmon
