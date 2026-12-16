#include "monitor.hpp"

#include <atomic>
#include <chrono>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

#include <gtest/gtest.h>

namespace {

class BlockingChecker : public Checker {
 public:
  explicit BlockingChecker(std::atomic<bool>& stop) : stop_(stop) {}

  CheckResult check(std::string_view url) override {
    urls_.emplace_back(url);
    entered_.fetch_add(1, std::memory_order_release);
    while (!stop_.load(std::memory_order_acquire)) {
      std::this_thread::sleep_for(std::chrono::milliseconds(1));
    }
    CheckResult result;
    result.ok = false;
    result.reason = FailureReason::Connection;
    return result;
  }

  int entered() const { return entered_.load(std::memory_order_acquire); }

  const std::vector<std::string>& urls() const { return urls_; }

 private:
  std::atomic<bool>& stop_;
  std::atomic<int> entered_{0};
  std::vector<std::string> urls_;
};

class RecordingChecker : public Checker {
 public:
  RecordingChecker(std::atomic<bool>& stop, int sleep_ms, bool stop_on_second)
      : stop_(stop), sleep_ms_(sleep_ms), stop_on_second_(stop_on_second) {}

  CheckResult check(std::string_view) override {
    starts_.push_back(std::chrono::steady_clock::now());
    const int call = ++calls_;
    if (stop_on_second_ && call >= 2) {
      stop_.store(true, std::memory_order_release);
    } else if (sleep_ms_ > 0) {
      std::this_thread::sleep_for(std::chrono::milliseconds(sleep_ms_));
    }
    if (call == 1) {
      ends_.push_back(std::chrono::steady_clock::now());
    }
    CheckResult result;
    result.ok = true;
    result.http_status = 200;
    result.latency_ms = 1;
    return result;
  }

  const std::vector<std::chrono::steady_clock::time_point>& starts() const {
    return starts_;
  }

  const std::vector<std::chrono::steady_clock::time_point>& ends() const {
    return ends_;
  }

 private:
  std::atomic<bool>& stop_;
  int sleep_ms_;
  bool stop_on_second_;
  int calls_ = 0;
  std::vector<std::chrono::steady_clock::time_point> starts_;
  std::vector<std::chrono::steady_clock::time_point> ends_;
};

Config make_config(int interval_seconds, int failure_threshold,
                   std::vector<std::string> urls) {
  Config config;
  config.interval_seconds = interval_seconds;
  config.failure_threshold = failure_threshold;
  config.urls = std::move(urls);
  return config;
}

}  // namespace

TEST(monitor, StopDuringCheckSkipsRemainingUrls) {
  std::atomic<bool> stop{false};
  BlockingChecker checker(stop);
  std::ostringstream out;
  Notifier notifier(out, std::nullopt);
  const Config config = make_config(
      30, 1, {"http://one.example", "http://two.example"});

  int code = -1;
  std::thread worker([&] { code = run_monitor(config, checker, notifier, stop); });

  const auto give_up = std::chrono::steady_clock::now() + std::chrono::seconds(5);
  while (checker.entered() == 0 && std::chrono::steady_clock::now() < give_up) {
    std::this_thread::sleep_for(std::chrono::milliseconds(1));
  }
  stop.store(true, std::memory_order_release);
  worker.join();

  ASSERT_EQ(checker.entered(), 1);
  ASSERT_EQ(checker.urls().size(), 1u);
  EXPECT_EQ(checker.urls()[0], "http://one.example");
  EXPECT_EQ(code, 0);
  const std::string output = out.str();
  EXPECT_NE(output.find("DOWN"), std::string::npos);
  EXPECT_NE(output.find("http://one.example"), std::string::npos);
  EXPECT_NE(output.find("1 consecutive failures, last: connection error"),
            std::string::npos);
  EXPECT_EQ(output.find("http://two.example"), std::string::npos);
}

TEST(monitor, IntervalWaitBetweenRounds) {
  std::atomic<bool> stop{false};
  RecordingChecker checker(stop, 0, true);
  std::ostringstream out;
  Notifier notifier(out, std::nullopt);
  const Config config = make_config(1, 3, {"http://one.example"});

  const int code = run_monitor(config, checker, notifier, stop);

  ASSERT_EQ(checker.starts().size(), 2u);
  const auto gap = std::chrono::duration_cast<std::chrono::milliseconds>(
      checker.starts()[1] - checker.starts()[0]);
  EXPECT_GE(gap.count(), 900);
  EXPECT_EQ(code, 0);
}

TEST(monitor, OverrunStartsNextRoundImmediately) {
  std::atomic<bool> stop{false};
  RecordingChecker checker(stop, 1200, true);
  std::ostringstream out;
  Notifier notifier(out, std::nullopt);
  const Config config = make_config(1, 3, {"http://one.example"});

  const int code = run_monitor(config, checker, notifier, stop);

  ASSERT_EQ(checker.starts().size(), 2u);
  ASSERT_EQ(checker.ends().size(), 1u);
  const auto gap = std::chrono::duration_cast<std::chrono::milliseconds>(
      checker.starts()[1] - checker.ends()[0]);
  EXPECT_LT(gap.count(), 500);
  EXPECT_EQ(code, 0);
}
