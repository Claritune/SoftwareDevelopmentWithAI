// Smoke test against the simulated fleet (scripts/fake_fleet.py).

#include "services/checker.hpp"
#include "support.hpp"

namespace urlmon::testing {
namespace {

const std::string kFleetUrl = "http://127.0.0.1:8900";


TEST(FleetSmokeTest, HealthyFleetServiceIsUp) {
  CurlHttpClient client;
  const CheckResult result = check_url(client, kFleetUrl + "/payments-api/health", 3.0);
  EXPECT_TRUE(result.success);
  EXPECT_EQ(result.http_status, 200);
}

}  // namespace
}  // namespace urlmon::testing
