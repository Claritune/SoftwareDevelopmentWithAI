// Unit tests for the 200-only classification rule. Pure logic, no network:
// CheckResult values are constructed directly.

#include <gtest/gtest.h>

#include <string>

#include "checker.hpp"

namespace {

CheckResult make(long http_status, int curl_code) {
  CheckResult r;
  r.http_status = http_status;
  r.curl_code = curl_code;
  if (curl_code != 0) {
    r.curl_error_name = curl_error_key(curl_code);
  }
  return r;
}

}  // namespace

TEST(Classify, CompletedRequestWith200IsUp) {
  EXPECT_EQ(classify(make(200, 0)), Status::Up);
}

TEST(Classify, EveryNon200StatusIsDown) {
  EXPECT_EQ(classify(make(301, 0)), Status::Down);
  EXPECT_EQ(classify(make(404, 0)), Status::Down);
  EXPECT_EQ(classify(make(500, 0)), Status::Down);
  EXPECT_EQ(classify(make(503, 0)), Status::Down);
}

TEST(Classify, CurlFailureIsDown) {
  // 28 == CURLE_OPERATION_TIMEDOUT
  EXPECT_EQ(classify(make(0, 28)), Status::Down);
}

TEST(Classify, StatusZeroWithoutCurlErrorIsDown) {
  EXPECT_EQ(classify(make(0, 0)), Status::Down);
}

TEST(Classify, Status200WithCurlErrorIsDown) {
  EXPECT_EQ(classify(make(200, 28)), Status::Down);
}

TEST(CurlErrorKey, KnownCodesHaveStableKeys) {
  EXPECT_EQ(curl_error_key(28), "operation_timedout");
  EXPECT_EQ(curl_error_key(6), "couldnt_resolve_host");
  EXPECT_EQ(curl_error_key(7), "couldnt_connect");
}

TEST(CurlErrorKey, UnknownCodeFallsBackToNumber) {
  EXPECT_EQ(curl_error_key(9999), "curl_error_9999");
}

TEST(StatusName, NamesUsedInLogsAndStateFile) {
  EXPECT_EQ(std::string(status_name(Status::Up)), "up");
  EXPECT_EQ(std::string(status_name(Status::Down)), "down");
  EXPECT_EQ(std::string(status_name(Status::Unknown)), "unknown");
}
