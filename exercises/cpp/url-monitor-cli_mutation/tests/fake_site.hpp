// Test doubles for the website side of urlmon. Pick whichever reads better:
//
//   FakeSite     scripted responses per URL, records every call. No gmock needed.
//   MockChecker  a gmock mock, for EXPECT_CALL-style tests.
//
// Both implement UrlChecker, so either can be passed to run_cycle/run_monitor.

#pragma once

#include <gmock/gmock.h>

#include <deque>
#include <map>
#include <string>
#include <vector>

#include "checker.hpp"

// --- Ready-made responses ---------------------------------------------------

inline CheckResult http_response(long status, double ms = 10) {
  CheckResult r;
  r.http_status = status;
  r.total_ms = ms;
  return r;
}

inline CheckResult site_up() { return http_response(200); }

// A curl-level failure (no HTTP status), e.g. 28 = timeout, 6 = DNS, 7 = refused.
inline CheckResult curl_failure(int curl_code) {
  CheckResult r;
  r.curl_code = curl_code;
  r.curl_error_name = curl_error_key(curl_code);
  return r;
}

inline CheckResult site_timeout() { return curl_failure(28); }  // CURLE_OPERATION_TIMEDOUT

// --- FakeSite -----------------------------------------------------------------

// Answers each URL from its own script, one response per check. When a URL's
// script runs out, its last response repeats. A URL with no script answers 200.
//
//   FakeSite site;
//   site.script("https://a.example", {site_up(), http_response(503)});
class FakeSite : public UrlChecker {
 public:
  void script(const std::string& url, std::vector<CheckResult> responses) {
    scripts_[url] = std::deque<CheckResult>(responses.begin(), responses.end());
  }

  CheckResult check(const UrlSpec& spec) override {
    calls_.push_back(spec);
    auto it = scripts_.find(spec.url);
    if (it == scripts_.end() || it->second.empty()) return site_up();
    CheckResult r = it->second.front();
    if (it->second.size() > 1) it->second.pop_front();
    return r;
  }

  // Every check, in order, with the UrlSpec it was given (url and timeout).
  const std::vector<UrlSpec>& calls() const { return calls_; }

 private:
  std::map<std::string, std::deque<CheckResult>> scripts_;
  std::vector<UrlSpec> calls_;
};

// --- MockChecker ----------------------------------------------------------------

//   MockChecker mock;
//   EXPECT_CALL(mock, check(::testing::Field(&UrlSpec::url, "https://a.example")))
//       .WillOnce(::testing::Return(http_response(503)));
class MockChecker : public UrlChecker {
 public:
  MOCK_METHOD(CheckResult, check, (const UrlSpec& spec), (override));
};
