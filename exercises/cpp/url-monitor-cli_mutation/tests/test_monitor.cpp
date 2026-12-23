// Unit tests for one monitor cycle, with the website replaced by a test double
// (see fake_site.hpp). No network, no sleeping, no signals.

#include <gmock/gmock.h>
#include <gtest/gtest.h>

#include <string>

#include "fake_site.hpp"
#include "monitor.hpp"

using ::testing::Field;
using ::testing::HasSubstr;
using ::testing::IsEmpty;
using ::testing::Return;

namespace {

const std::string kA = "https://a.example";
const std::string kB = "https://b.example";

MonitorContext context_for(std::initializer_list<std::string> urls) {
  MonitorContext ctx;
  ctx.config.check_interval_seconds = 60;
  for (const auto& url : urls) ctx.config.urls.push_back(UrlSpec{url, 10});
  return ctx;
}

// Runs one cycle and returns what it printed to stdout.
std::string run_cycle_output(MonitorContext& ctx, UrlChecker& checker) {
  ::testing::internal::CaptureStdout();
  run_cycle(ctx, checker);
  return ::testing::internal::GetCapturedStdout();
}

}  // namespace

TEST(RunCycle, ChecksEveryUrlInConfigOrder) {
  MonitorContext ctx = context_for({kB, kA});
  FakeSite site;

  run_cycle(ctx, site);

  ASSERT_EQ(site.calls().size(), 2u);
  EXPECT_EQ(site.calls()[0].url, kB);
  EXPECT_EQ(site.calls()[1].url, kA);
}

TEST(RunCycle, FirstCheckSetsBaselineSilently) {
  MonitorContext ctx = context_for({kA});
  FakeSite site;
  site.script(kA, {http_response(503)});

  const std::string out = run_cycle_output(ctx, site);

  EXPECT_THAT(out, IsEmpty());
  EXPECT_EQ(ctx.state.urls.at(kA).status, Status::Down);
  EXPECT_FALSE(ctx.state.urls.at(kA).last_checked.empty());
}

TEST(RunCycle, UpToDownEmitsDownTransition) {
  MonitorContext ctx = context_for({kA});
  FakeSite site;
  site.script(kA, {site_up(), http_response(503)});

  run_cycle_output(ctx, site);  // baseline: up
  const std::string out = run_cycle_output(ctx, site);

  EXPECT_THAT(out, HasSubstr("DOWN"));
  EXPECT_THAT(out, HasSubstr(kA));
  EXPECT_THAT(out, HasSubstr("HTTP 503"));
  EXPECT_EQ(ctx.state.urls.at(kA).status, Status::Down);
}

TEST(RunCycle, RecordsStatsForEveryCheck) {
  MonitorContext ctx = context_for({kA});
  FakeSite site;
  site.script(kA, {site_up(), site_timeout()});

  run_cycle_output(ctx, site);
  run_cycle_output(ctx, site);

  const UrlStats& s = ctx.state.urls.at(kA).stats;
  EXPECT_EQ(s.total_checks, 2);
  EXPECT_EQ(s.up_checks, 1);
  EXPECT_EQ(s.down_checks, 1);
  EXPECT_EQ(s.curl_error.at("operation_timedout"), 1);
}

// The same idea with a gmock mock instead of FakeSite.
TEST(RunCycle, PassesConfiguredTimeoutToChecker) {
  MonitorContext ctx;
  ctx.config.urls.push_back(UrlSpec{kA, 3});
  MockChecker mock;

  EXPECT_CALL(mock, check(Field(&UrlSpec::timeout_seconds, 3))).WillOnce(Return(site_up()));

  run_cycle(ctx, mock);
}
