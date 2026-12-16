#include "support.hpp"

namespace urlmon::testing {
namespace {

class ApiMonitorsTest : public ApiTest {};

TEST_F(ApiMonitorsTest, HelloWorld) {
  const auto resp = client_->get("/api/v1/monitors/hello-world");
  ASSERT_EQ(resp.status, 200);
  EXPECT_EQ(resp.json(), Json({{"message", "hello-world"}}));
}

TEST_F(ApiMonitorsTest, CreateMonitorReturnsUnknownStatus) {
  const auto resp = client_->post("/api/v1/monitors", {{"url", "https://example.com"}});
  ASSERT_EQ(resp.status, 201);
  const Json data = resp.json();
  EXPECT_EQ(data["status"], "UNKNOWN");
  EXPECT_EQ(data["url"], "https://example.com/");
}

TEST_F(ApiMonitorsTest, ListMonitorsPaginated) {
  client_->post("/api/v1/monitors", {{"url", "https://example.com"}});
  client_->post("/api/v1/monitors", {{"url", "https://example.org"}});

  const auto resp = client_->get("/api/v1/monitors?limit=1&offset=0");
  ASSERT_EQ(resp.status, 200);
  const Json data = resp.json();
  EXPECT_EQ(data["total"], 2);
  EXPECT_EQ(data["items"].size(), 1U);
  EXPECT_EQ(data["limit"], 1);
  EXPECT_EQ(data["offset"], 0);
}

TEST_F(ApiMonitorsTest, GetMonitorNotFound) {
  const auto resp = client_->get("/api/v1/monitors/999");
  ASSERT_EQ(resp.status, 404);
  EXPECT_EQ(resp.json(), Json({{"error", "NOT_FOUND"}, {"message", "Monitor 999 not found"}}));
}

TEST_F(ApiMonitorsTest, UpdateMonitor) {
  const auto create_resp = client_->post("/api/v1/monitors", {{"url", "https://example.com"}});
  const auto monitor_id = create_resp.json()["id"].get<std::int64_t>();

  const auto resp = client_->patch("/api/v1/monitors/" + std::to_string(monitor_id),
                                   {{"display_name", "Example"}, {"enabled", false}});
  ASSERT_EQ(resp.status, 200);
  const Json data = resp.json();
  EXPECT_EQ(data["display_name"], "Example");
  EXPECT_EQ(data["enabled"], false);
}

TEST_F(ApiMonitorsTest, DeleteMonitor) {
  const auto create_resp = client_->post("/api/v1/monitors", {{"url", "https://example.com"}});
  const auto monitor_id = create_resp.json()["id"].get<std::int64_t>();

  const auto delete_resp = client_->del("/api/v1/monitors/" + std::to_string(monitor_id));
  EXPECT_EQ(delete_resp.status, 204);

  const auto get_resp = client_->get("/api/v1/monitors/" + std::to_string(monitor_id));
  EXPECT_EQ(get_resp.status, 404);
}

TEST_F(ApiMonitorsTest, CreateMonitorWithTags) {
  const auto resp = client_->post(
      "/api/v1/monitors", {{"url", "https://example.com"}, {"tags", {"prod", "api"}}});
  ASSERT_EQ(resp.status, 201);
  EXPECT_EQ(resp.json()["tags"], Json({"prod", "api"}));
}

TEST_F(ApiMonitorsTest, CreateMonitorWithoutTagsReturnsEmptyList) {
  const auto resp = client_->post("/api/v1/monitors", {{"url", "https://example.com"}});
  ASSERT_EQ(resp.status, 201);
  EXPECT_EQ(resp.json()["tags"], Json::array());
}

TEST_F(ApiMonitorsTest, UpdateMonitorTags) {
  const auto create_resp = client_->post("/api/v1/monitors", {{"url", "https://example.com"}});
  const auto monitor_id = create_resp.json()["id"].get<std::int64_t>();

  const auto resp = client_->patch("/api/v1/monitors/" + std::to_string(monitor_id),
                                   {{"tags", {"staging"}}});
  ASSERT_EQ(resp.status, 200);
  EXPECT_EQ(resp.json()["tags"], Json({"staging"}));
}

TEST_F(ApiMonitorsTest, DuplicateUrlReturnsConflict) {
  client_->post("/api/v1/monitors", {{"url", "https://example.com"}});
  const auto resp = client_->post("/api/v1/monitors", {{"url", "https://example.com"}});
  ASSERT_EQ(resp.status, 409);
  EXPECT_EQ(resp.json()["error"], "CONFLICT");
}

}  // namespace
}  // namespace urlmon::testing
