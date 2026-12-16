#include "support.hpp"

namespace urlmon::testing {
namespace {

class HealthTest : public ApiTest {};

TEST_F(HealthTest, HealthReturnsOk) {
  const auto resp = client_->get("/health");
  ASSERT_EQ(resp.status, 200);
  EXPECT_EQ(resp.json(), Json({{"status", "ok"}}));
}

TEST_F(HealthTest, ReadyReturnsReady) {
  const auto resp = client_->get("/ready");
  ASSERT_EQ(resp.status, 200);
  EXPECT_EQ(resp.json(), Json({{"status", "ready"}}));
}

}  // namespace
}  // namespace urlmon::testing
