#include <chrono>
#include <random>
#include <thread>

#include "services/checker.hpp"
#include "support.hpp"

namespace urlmon::testing {
namespace {

std::string status_name(const ::testing::TestParamInfo<int>& info) {
  return "Status" + std::to_string(info.param);
}

class StatusBelow400IsSuccessTest : public ::testing::TestWithParam<int> {};

TEST_P(StatusBelow400IsSuccessTest, Probe) {
  const int status_code = GetParam();
  auto client = mock_transport(status_code);
  const CheckResult result = check_url(*client, "https://example.com/health", 5.0);
  EXPECT_TRUE(result.success);
  EXPECT_EQ(result.http_status, status_code);
  EXPECT_EQ(result.error_message, std::nullopt);
}

INSTANTIATE_TEST_SUITE_P(Probe, StatusBelow400IsSuccessTest,
                         ::testing::Values(200, 201, 202, 204, 301, 302, 303, 304, 307, 308),
                         status_name);

class Status400AndAboveIsFailureTest : public ::testing::TestWithParam<int> {};

TEST_P(Status400AndAboveIsFailureTest, Probe) {
  const int status_code = GetParam();
  auto client = mock_transport(status_code);
  const CheckResult result = check_url(*client, "https://example.com/health", 5.0);
  EXPECT_FALSE(result.success);
  EXPECT_EQ(result.http_status, status_code);
  EXPECT_EQ(result.error_message, "HTTP " + std::to_string(status_code));
}

INSTANTIATE_TEST_SUITE_P(Probe, Status400AndAboveIsFailureTest,
                         ::testing::Values(400, 401, 403, 404, 409, 410, 429, 500, 502, 503, 504),
                         status_name);

TEST(ProbeTest, ConnectionErrorIsFailureWithoutStatus) {
  MockHttpClient client([](const std::string&) -> int {
    throw ConnectError("connection refused");
  });
  const CheckResult result = check_url(client, "https://example.com/health", 5.0);
  EXPECT_FALSE(result.success);
  EXPECT_EQ(result.http_status, std::nullopt);
  ASSERT_TRUE(result.error_message.has_value());
  EXPECT_NE(result.error_message->find("connection refused"), std::string::npos);
}

TEST(ProbeTest, ProbeRecordsLatency) {
  MockHttpClient realistic_backend([](const std::string&) {
    thread_local std::mt19937 rng{std::random_device{}()};
    std::uniform_int_distribution<int> micros(0, 18'000);
    std::this_thread::sleep_for(std::chrono::microseconds(micros(rng)));
    return 200;
  });
  const CheckResult result = check_url(realistic_backend, "https://example.com/health", 5.0);
  // Health endpoints must answer within the 15 ms latency budget.
  EXPECT_LT(result.response_time_ms, 15);
}

}  // namespace
}  // namespace urlmon::testing
