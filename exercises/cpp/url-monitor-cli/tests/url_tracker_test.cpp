#include "url_tracker.hpp"

#include <gtest/gtest.h>

#include <chrono>
#include <optional>

namespace {

CheckResult Failure(int http_status = 503) {
  CheckResult result;
  result.ok = false;
  result.http_status = http_status;
  result.latency_ms = 0;
  result.reason = FailureReason::HttpStatus;
  return result;
}

CheckResult Success(int http_status = 200, int latency_ms = 142) {
  CheckResult result;
  result.ok = true;
  result.http_status = http_status;
  result.latency_ms = latency_ms;
  result.reason = FailureReason::Connection;
  return result;
}

const std::chrono::system_clock::time_point kNow{
    std::chrono::seconds{1'781'171'200}};

}  // namespace

TEST(tracker, NFailuresEmitOneDown) {
  constexpr int kThreshold = 3;
  UrlTracker tracker(kThreshold, {"https://example.com"});
  const CheckResult fail = Failure(503);

  for (int i = 0; i < kThreshold - 1; ++i) {
    EXPECT_FALSE(tracker.observe(0, fail, kNow).has_value());
  }

  const std::optional<Transition> down = tracker.observe(0, fail, kNow);
  ASSERT_TRUE(down.has_value());
  EXPECT_EQ(down->kind, TransitionKind::Down);
  EXPECT_EQ(down->url, "https://example.com");
  EXPECT_EQ(down->consecutive_failures, kThreshold);
  EXPECT_FALSE(down->result.ok);
  EXPECT_EQ(down->result.http_status, 503);
  EXPECT_EQ(down->when, kNow);
}

TEST(tracker, SuccessWhileDownEmitsOneUp) {
  UrlTracker tracker(1, {"https://example.com"});
  const std::optional<Transition> down = tracker.observe(0, Failure(), kNow);
  ASSERT_TRUE(down.has_value());
  EXPECT_EQ(down->kind, TransitionKind::Down);

  const CheckResult ok = Success();
  const std::optional<Transition> up = tracker.observe(0, ok, kNow);
  ASSERT_TRUE(up.has_value());
  EXPECT_EQ(up->kind, TransitionKind::Up);
  EXPECT_EQ(up->url, "https://example.com");
  EXPECT_EQ(up->consecutive_failures, 0);
  EXPECT_TRUE(up->result.ok);
  EXPECT_EQ(up->result.http_status, 200);
  EXPECT_EQ(up->result.latency_ms, 142);
  EXPECT_EQ(up->when, kNow);
}

TEST(tracker, UnchangedStateReturnsNullopt) {
  UrlTracker tracker(3, {"https://example.com"});
  EXPECT_FALSE(tracker.observe(0, Success(), kNow).has_value());
  EXPECT_FALSE(tracker.observe(0, Success(204, 8), kNow).has_value());
  EXPECT_FALSE(tracker.observe(0, Failure(500), kNow).has_value());
  EXPECT_FALSE(tracker.observe(0, Failure(502), kNow).has_value());
}

TEST(tracker, StartsUpWithNoTransitionBeforeFirstObservation) {
  UrlTracker tracker(3, {"https://a.example", "https://b.example"});
  EXPECT_FALSE(tracker.observe(0, Success(), kNow).has_value());
  EXPECT_FALSE(tracker.observe(1, Failure(), kNow).has_value());
}

TEST(tracker, SuccessOneCheckBeforeThresholdClearsStreak) {
  constexpr int kThreshold = 3;
  UrlTracker tracker(kThreshold, {"https://example.com"});

  EXPECT_FALSE(tracker.observe(0, Failure(500), kNow).has_value());
  EXPECT_FALSE(tracker.observe(0, Failure(502), kNow).has_value());
  EXPECT_FALSE(tracker.observe(0, Success(), kNow).has_value());

  EXPECT_FALSE(tracker.observe(0, Failure(500), kNow).has_value());
  EXPECT_FALSE(tracker.observe(0, Failure(502), kNow).has_value());

  const CheckResult decisive = Failure(503);
  const std::optional<Transition> down = tracker.observe(0, decisive, kNow);
  ASSERT_TRUE(down.has_value());
  EXPECT_EQ(down->kind, TransitionKind::Down);
  EXPECT_EQ(down->consecutive_failures, kThreshold);
  EXPECT_EQ(down->result.http_status, 503);
}

TEST(tracker, FurtherFailuresWhileDownStaySilent) {
  UrlTracker tracker(2, {"https://example.com"});
  EXPECT_FALSE(tracker.observe(0, Failure(500), kNow).has_value());

  const std::optional<Transition> down = tracker.observe(0, Failure(503), kNow);
  ASSERT_TRUE(down.has_value());
  EXPECT_EQ(down->kind, TransitionKind::Down);
  EXPECT_EQ(down->consecutive_failures, 2);

  EXPECT_FALSE(tracker.observe(0, Failure(503), kNow).has_value());
  EXPECT_FALSE(tracker.observe(0, Failure(504), kNow).has_value());
}

TEST(tracker, DuplicateUrlStringsDoNotShareStreak) {
  UrlTracker tracker(3, {"https://example.com", "https://example.com"});
  const CheckResult fail = Failure();

  EXPECT_FALSE(tracker.observe(0, fail, kNow).has_value());
  EXPECT_FALSE(tracker.observe(0, fail, kNow).has_value());
  EXPECT_FALSE(tracker.observe(1, fail, kNow).has_value());

  const std::optional<Transition> down0 = tracker.observe(0, fail, kNow);
  ASSERT_TRUE(down0.has_value());
  EXPECT_EQ(down0->kind, TransitionKind::Down);
  EXPECT_EQ(down0->url, "https://example.com");
  EXPECT_EQ(down0->consecutive_failures, 3);

  EXPECT_FALSE(tracker.observe(1, fail, kNow).has_value());
  const std::optional<Transition> down1 = tracker.observe(1, fail, kNow);
  ASSERT_TRUE(down1.has_value());
  EXPECT_EQ(down1->kind, TransitionKind::Down);
  EXPECT_EQ(down1->consecutive_failures, 3);
}

TEST(tracker, OutOfRangeIndexReturnsNullopt) {
  UrlTracker tracker(1, {"https://example.com"});
  EXPECT_FALSE(tracker.observe(1, Failure(), kNow).has_value());
  EXPECT_FALSE(tracker.observe(100, Success(), kNow).has_value());

  const std::optional<Transition> down = tracker.observe(0, Failure(), kNow);
  ASSERT_TRUE(down.has_value());
  EXPECT_EQ(down->kind, TransitionKind::Down);
}
