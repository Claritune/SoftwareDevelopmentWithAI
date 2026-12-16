#include "repositories/checks.hpp"
#include "repositories/monitors.hpp"
#include "services/checker.hpp"
#include "support.hpp"

namespace urlmon::testing {
namespace {

class CheckerTest : public DbTest {};

TEST_F(CheckerTest, SuccessUnknownToUp) {
  const MonitorRow monitor = seed_monitor(*db_, settings_);
  auto client = mock_transport(200);

  process_monitor_check(*db_, *client, monitor);

  const auto updated = repo::get_monitor(*db_, monitor.id);
  ASSERT_TRUE(updated.has_value());
  EXPECT_EQ(updated->status, MonitorStatus::Up);
  EXPECT_EQ(updated->consecutive_failures, 0);
  EXPECT_TRUE(updated->last_checked_at.has_value());

  EXPECT_EQ(repo::count_checks_for_monitor(*db_, monitor.id), 1);
  EXPECT_EQ(count_transitions(*db_, monitor.id), 1);
}

TEST_F(CheckerTest, FailureThresholdUnknownToDown) {
  MonitorRow monitor = seed_monitor(*db_, settings_, {.failure_threshold = 3});
  auto client = mock_transport(500);

  for (int i = 0; i < 3; ++i) {
    auto current = repo::get_monitor(*db_, monitor.id);
    ASSERT_TRUE(current.has_value());
    process_monitor_check(*db_, *client, *current);
  }

  const auto updated = repo::get_monitor(*db_, monitor.id);
  ASSERT_TRUE(updated.has_value());
  EXPECT_EQ(updated->status, MonitorStatus::Down);
  EXPECT_EQ(count_transitions(*db_, monitor.id), 1);
}

TEST_F(CheckerTest, DownToUpOnSingleSuccess) {
  const MonitorRow monitor = seed_monitor(
      *db_, settings_, {.status = MonitorStatus::Down, .consecutive_failures = 3});
  auto client = mock_transport(200);

  process_monitor_check(*db_, *client, monitor);

  const auto updated = repo::get_monitor(*db_, monitor.id);
  ASSERT_TRUE(updated.has_value());
  EXPECT_EQ(updated->status, MonitorStatus::Up);
  EXPECT_EQ(updated->consecutive_failures, 0);

  const auto last = db_->query_one(
      "SELECT to_status FROM transitions WHERE monitor_id = ? ORDER BY id DESC LIMIT 1",
      {monitor.id});
  ASSERT_TRUE(last.has_value());
  EXPECT_EQ(last->get_text("to_status"), "UP");
}

TEST_F(CheckerTest, UpStaysUpBelowThreshold) {
  const MonitorRow monitor = seed_monitor(
      *db_, settings_, {.status = MonitorStatus::Up, .failure_threshold = 3});
  auto client = mock_transport(500);

  for (int i = 0; i < 2; ++i) {
    auto current = repo::get_monitor(*db_, monitor.id);
    ASSERT_TRUE(current.has_value());
    process_monitor_check(*db_, *client, *current);
  }

  const auto updated = repo::get_monitor(*db_, monitor.id);
  ASSERT_TRUE(updated.has_value());
  EXPECT_EQ(updated->status, MonitorStatus::Up);
  EXPECT_EQ(updated->consecutive_failures, 2);
  EXPECT_EQ(count_transitions(*db_, monitor.id), 0);
}

}  // namespace
}  // namespace urlmon::testing
