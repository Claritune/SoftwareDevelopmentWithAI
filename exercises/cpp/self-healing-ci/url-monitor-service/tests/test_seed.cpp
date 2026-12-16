#include <fstream>
#include <map>

#include "repositories/monitors.hpp"
#include "seed.hpp"
#include "support.hpp"

namespace urlmon::testing {
namespace {

const Json kEntries = Json::array({
    {{"url", "https://a.example.com/health"}, {"display_name", "A"}, {"tags", {"prod"}}},
    {{"url", "https://b.example.com/health"}, {"check_interval_seconds", 15}},
    {{"url", "https://c.example.com/health"}, {"enabled", false}},
});

class SeedTest : public DbTest {
 protected:
  void SetUp() override {
    DbTest::SetUp();
    seed_path_ = (tmp_.path() / "seed.json").string();
    std::ofstream(seed_path_) << kEntries.dump();
  }

  std::string seed_path_;
};

TEST_F(SeedTest, SeedCreatesMonitors) {
  const int created = load_seed_file(*db_, seed_path_, settings_);
  EXPECT_EQ(created, 3);

  const auto [rows, total] = repo::list_monitors(*db_, 50, 0);
  EXPECT_EQ(total, 3);
  std::map<std::string, MonitorRow> by_url;
  for (const auto& row : rows) {
    by_url[row.url] = row;
  }
  EXPECT_EQ(by_url.at("https://a.example.com/health").display_name, "A");
  EXPECT_EQ(by_url.at("https://a.example.com/health").tags, std::vector<std::string>{"prod"});
  EXPECT_EQ(by_url.at("https://b.example.com/health").check_interval_seconds, 15);
  EXPECT_EQ(by_url.at("https://c.example.com/health").enabled, false);
}

TEST_F(SeedTest, SeedIsIdempotent) {
  load_seed_file(*db_, seed_path_, settings_);
  const int created_again = load_seed_file(*db_, seed_path_, settings_);
  EXPECT_EQ(created_again, 0);

  const auto [rows, total] = repo::list_monitors(*db_, 50, 0);
  EXPECT_EQ(total, 3);
}

TEST_F(SeedTest, MissingSeedFileIsNotFatal) {
  const int created = load_seed_file(*db_, (tmp_.path() / "nope.json").string(), settings_);
  EXPECT_EQ(created, 0);
}

TEST_F(SeedTest, AppLoadsSeedOnStartup) {
  Settings settings = settings_;
  settings.seed_file = seed_path_;
  App app(settings);
  app.start();
  TestClient client(app);
  const auto resp = client.get("/api/v1/monitors");
  app.stop();
  EXPECT_EQ(resp.json()["total"], 3);
}

}  // namespace
}  // namespace urlmon::testing
