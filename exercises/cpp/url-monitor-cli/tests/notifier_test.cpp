#include "checker.hpp"
#include "notifier.hpp"
#include <chrono>
#include <cstdio>
#include <ctime>
#include <fstream>
#include <sstream>
#include <string>

#include <gtest/gtest.h>

namespace {

std::chrono::system_clock::time_point utc_time(int year, int month, int day, int hour,
                                                 int minute, int second) {
  std::tm tm{};
  tm.tm_year = year - 1900;
  tm.tm_mon = month - 1;
  tm.tm_mday = day;
  tm.tm_hour = hour;
  tm.tm_min = minute;
  tm.tm_sec = second;
#if defined(_WIN32)
  const std::time_t t = _mkgmtime(&tm);
#else
  const std::time_t t = timegm(&tm);
#endif
  return std::chrono::system_clock::from_time_t(t);
}

std::string down_expected_line() {
  CheckResult result;
  result.ok = false;
  result.http_status = 503;
  result.reason = FailureReason::HttpStatus;

  const std::string detail =
      std::to_string(3) + " consecutive failures, last: " + reason_text(result);
  return "[2026-06-11T10:00:00Z] DOWN  https://example.com  (" + detail + ")\n";
}

std::string up_expected_line() {
  return "[2026-06-11T10:02:00Z] UP    https://example.com  (HTTP 200, 142ms)\n";
}

Transition make_down_transition() {
  Transition t;
  t.kind = TransitionKind::Down;
  t.url = "https://example.com";
  t.consecutive_failures = 3;
  t.result.ok = false;
  t.result.http_status = 503;
  t.result.reason = FailureReason::HttpStatus;
  t.when = utc_time(2026, 6, 11, 10, 0, 0);
  return t;
}

Transition make_up_transition() {
  Transition t;
  t.kind = TransitionKind::Up;
  t.url = "https://example.com";
  t.consecutive_failures = 0;
  t.result.ok = true;
  t.result.http_status = 200;
  t.result.latency_ms = 142;
  t.when = utc_time(2026, 6, 11, 10, 2, 0);
  return t;
}

}  // namespace

TEST(notifier, EmitDownExactLayout) {
  std::ostringstream out;
  Notifier notifier(out, std::nullopt);
  notifier.emit(make_down_transition());
  EXPECT_EQ(out.str(), down_expected_line());
}

TEST(notifier, EmitUpExactLayout) {
  std::ostringstream out;
  Notifier notifier(out, std::nullopt);
  notifier.emit(make_up_transition());
  EXPECT_EQ(out.str(), up_expected_line());
}

TEST(notifier, EmitWritesSameBytesToLogFile) {
  const std::string path = "notifier_test_emit.log";
  std::remove(path.c_str());

  std::ostringstream out;
  Notifier notifier(out, path);
  notifier.emit(make_down_transition());
  notifier.emit(make_up_transition());
  notifier.emit(make_down_transition());

  const std::string expected = down_expected_line() + up_expected_line() + down_expected_line();
  EXPECT_EQ(out.str(), expected);

  std::ifstream file(path);
  ASSERT_TRUE(file.is_open());
  std::ostringstream logged;
  logged << file.rdbuf();
  EXPECT_EQ(logged.str(), expected);

  std::remove(path.c_str());
}

TEST(notifier, EmitFlushesLogBeforeDestruction) {
  const std::string path = "notifier_test_flush.log";
  std::remove(path.c_str());

  std::ostringstream out;
  Notifier notifier(out, path);
  notifier.emit(make_up_transition());

  std::ifstream reader(path);
  ASSERT_TRUE(reader.is_open());
  std::string on_disk;
  std::getline(reader, on_disk);
  EXPECT_EQ(on_disk + '\n', up_expected_line());

  std::remove(path.c_str());
}

TEST(notifier, UnopenableLogFileThrowsAndLeavesOutEmpty) {
  std::ostringstream out;
  EXPECT_THROW(
      Notifier(out, std::optional<std::string>{"/no/such/dir/monitor.log"}),
      std::runtime_error);
  EXPECT_TRUE(out.str().empty());
}