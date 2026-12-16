#include <fstream>
#include <sstream>

#include "logging.hpp"
#include "services/checker.hpp"
#include "support.hpp"

namespace urlmon::testing {
namespace {

class LoggingApiTest : public ApiTest {};
class LoggingCheckerTest : public DbTest {};

TEST_F(LoggingApiTest, RequestIsAccessLoggedWithRequestId) {
  const auto resp = client_->get("/health", {{"x-request-id", "req-abc123"}});
  EXPECT_EQ(resp.headers.at("x-request-id"), "req-abc123");

  std::ifstream in(*settings_.log_file);
  std::stringstream buffer;
  buffer << in.rdbuf();
  const std::string log_text = buffer.str();
  EXPECT_NE(log_text.find("service_started"), std::string::npos);
  EXPECT_NE(log_text.find("request method=GET path=/health"), std::string::npos);
  EXPECT_NE(log_text.find("request_id=req-abc123"), std::string::npos);
}

TEST_F(LoggingCheckerTest, CheckAndTransitionAreLogged) {
  const MonitorRow monitor = seed_monitor(*db_, settings_, {.failure_threshold = 1});
  const LogCapture capture;

  auto client = mock_transport(503);
  process_monitor_check(*db_, *client, monitor);

  const auto messages = capture.messages();
  const bool check_logged = std::any_of(messages.begin(), messages.end(), [](const auto& m) {
    return m.starts_with("check_completed") && m.find("result=fail") != std::string::npos;
  });
  const bool transition_logged = std::any_of(messages.begin(), messages.end(), [](const auto& m) {
    return m.starts_with("status_transition") &&
           m.find("from=UNKNOWN to=DOWN") != std::string::npos;
  });
  EXPECT_TRUE(check_logged);
  EXPECT_TRUE(transition_logged);
}

}  // namespace
}  // namespace urlmon::testing
