#pragma once

#include <chrono>
#include <string>
#include <string_view>

namespace urlmon {

using SystemClock = std::chrono::system_clock;

// Current UTC time as ISO 8601 with microseconds and offset,
// e.g. "2026-12-14T09:30:01.123456+00:00". Stored in the database.
std::string utc_now();

std::string format_iso(SystemClock::time_point tp);

// Parses the format written by format_iso(). Also accepts a trailing "Z" and a
// missing fractional part. Throws std::invalid_argument on anything else.
SystemClock::time_point parse_iso(std::string_view text);

// Log line timestamp, e.g. "2026-12-14T09:30:01.123Z".
std::string log_timestamp(SystemClock::time_point tp);

}  // namespace urlmon
