#include "repositories/checks.hpp"
#include "repositories/transitions.hpp"
#include "support.hpp"

namespace urlmon::testing {
namespace {

class ApiHistoryTest : public ApiTest {};

TEST_F(ApiHistoryTest, ListChecksEmpty) {
  const auto create_resp = client_->post("/api/v1/monitors", {{"url", "https://example.com"}});
  const auto monitor_id = create_resp.json()["id"].get<std::int64_t>();

  const auto resp = client_->get("/api/v1/monitors/" + std::to_string(monitor_id) + "/checks");
  ASSERT_EQ(resp.status, 200);
  const Json data = resp.json();
  EXPECT_EQ(data["items"], Json::array());
  EXPECT_EQ(data["total"], 0);
}

TEST_F(ApiHistoryTest, ListChecksAfterManualInsert) {
  const auto create_resp = client_->post("/api/v1/monitors", {{"url", "https://example.com"}});
  const auto monitor_id = create_resp.json()["id"].get<std::int64_t>();

  repo::insert_check(*db_, monitor_id, CheckResult(true, 200, 42, std::nullopt));

  const auto resp = client_->get("/api/v1/monitors/" + std::to_string(monitor_id) + "/checks");
  ASSERT_EQ(resp.status, 200);
  const Json data = resp.json();
  EXPECT_EQ(data["total"], 1);
  EXPECT_EQ(data["items"][0]["http_status"], 200);
  EXPECT_EQ(data["items"][0]["success"], true);
}

TEST_F(ApiHistoryTest, ListTransitions) {
  const auto create_resp = client_->post("/api/v1/monitors", {{"url", "https://example.com"}});
  const auto monitor_id = create_resp.json()["id"].get<std::int64_t>();

  const auto check_id =
      repo::insert_check(*db_, monitor_id, CheckResult(true, 200, 10, std::nullopt));
  repo::insert_transition(*db_, monitor_id, MonitorStatus::Unknown, MonitorStatus::Up, check_id);

  const auto resp =
      client_->get("/api/v1/monitors/" + std::to_string(monitor_id) + "/transitions");
  ASSERT_EQ(resp.status, 200);
  const Json data = resp.json();
  EXPECT_EQ(data["total"], 1);
  EXPECT_EQ(data["items"][0]["from_status"], "UNKNOWN");
  EXPECT_EQ(data["items"][0]["to_status"], "UP");
}

TEST_F(ApiHistoryTest, StatusSummary) {
  client_->post("/api/v1/monitors", {{"url", "https://example.com"}});
  client_->post("/api/v1/monitors", {{"url", "https://example.org"}});

  const auto resp = client_->get("/api/v1/status/summary");
  ASSERT_EQ(resp.status, 200);
  const Json data = resp.json();
  EXPECT_EQ(data["total"], 2);
  EXPECT_EQ(data["unknown"], 2);
  EXPECT_EQ(data["monitors"].size(), 2U);
}

TEST_F(ApiHistoryTest, ChecksNotFoundMonitor) {
  const auto resp = client_->get("/api/v1/monitors/999/checks");
  EXPECT_EQ(resp.status, 404);
}

}  // namespace
}  // namespace urlmon::testing
