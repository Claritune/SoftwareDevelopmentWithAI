#include "repositories/checks.hpp"
#include "services/scheduler.hpp"
#include "support.hpp"

namespace urlmon::testing {
namespace {

class IntegrationTest : public ApiTest {
 protected:
  void clear_last_checked(std::int64_t monitor_id) {
    db_->execute("UPDATE monitors SET last_checked_at = NULL WHERE id = ?", {monitor_id});
    db_->commit();
  }
};

TEST_F(IntegrationTest, CreateMonitorCheckViaScheduler) {
  const auto create_resp = client_->post(
      "/api/v1/monitors",
      {{"url", "https://example.com"}, {"failure_threshold", 3}, {"check_interval_seconds", 2}});
  const auto monitor_id = create_resp.json()["id"].get<std::int64_t>();
  auto http_client = mock_transport(500);

  for (int i = 0; i < 3; ++i) {
    clear_last_checked(monitor_id);
    run_cycle(*db_, *http_client, settings_);
  }

  const auto detail_resp = client_->get("/api/v1/monitors/" + std::to_string(monitor_id));
  EXPECT_EQ(detail_resp.json()["status"], "DOWN");

  const auto checks_resp =
      client_->get("/api/v1/monitors/" + std::to_string(monitor_id) + "/checks");
  EXPECT_EQ(checks_resp.json()["total"], 3);
}

TEST_F(IntegrationTest, DisableStopsChecks) {
  const auto create_resp = client_->post(
      "/api/v1/monitors", {{"url", "https://example.org"}, {"check_interval_seconds", 1}});
  const auto monitor_id = create_resp.json()["id"].get<std::int64_t>();
  auto http_client = mock_transport(200);

  run_cycle(*db_, *http_client, settings_);
  const auto count_after_first = repo::count_checks_for_monitor(*db_, monitor_id);
  ASSERT_EQ(count_after_first, 1);

  client_->patch("/api/v1/monitors/" + std::to_string(monitor_id), {{"enabled", false}});
  clear_last_checked(monitor_id);
  run_cycle(*db_, *http_client, settings_);

  EXPECT_EQ(repo::count_checks_for_monitor(*db_, monitor_id), count_after_first);
}

TEST_F(IntegrationTest, DeleteMonitorRemovesHistory) {
  const auto create_resp = client_->post(
      "/api/v1/monitors", {{"url", "https://example.net"}, {"check_interval_seconds", 1}});
  const auto monitor_id = create_resp.json()["id"].get<std::int64_t>();
  auto http_client = mock_transport(200);

  run_cycle(*db_, *http_client, settings_);

  const auto delete_resp = client_->del("/api/v1/monitors/" + std::to_string(monitor_id));
  EXPECT_EQ(delete_resp.status, 204);

  const auto checks_resp =
      client_->get("/api/v1/monitors/" + std::to_string(monitor_id) + "/checks");
  EXPECT_EQ(checks_resp.status, 404);
}

}  // namespace
}  // namespace urlmon::testing
