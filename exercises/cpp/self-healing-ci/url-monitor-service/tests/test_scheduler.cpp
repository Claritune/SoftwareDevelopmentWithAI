#include "repositories/checks.hpp"
#include "repositories/monitors.hpp"
#include "services/scheduler.hpp"
#include "support.hpp"
#include "util/time.hpp"

namespace urlmon::testing {
namespace {

class SchedulerTest : public DbTest {
 protected:
  void clear_last_checked(std::int64_t monitor_id) {
    db_->execute("UPDATE monitors SET last_checked_at = NULL WHERE id = ?", {monitor_id});
    db_->commit();
  }
};

TEST_F(SchedulerTest, RunCycleChecksDueMonitors) {
  const MonitorRow monitor = seed_monitor(*db_, settings_, {.check_interval_seconds = 1});
  auto client = mock_transport(200);

  run_cycle(*db_, *client, settings_);

  const auto updated = repo::get_monitor(*db_, monitor.id);
  ASSERT_TRUE(updated.has_value());
  EXPECT_EQ(updated->status, MonitorStatus::Up);
  EXPECT_TRUE(updated->last_checked_at.has_value());
  EXPECT_EQ(repo::count_checks_for_monitor(*db_, monitor.id), 1);
}

TEST_F(SchedulerTest, RunCycleSkipsDisabled) {
  const MonitorRow monitor = seed_monitor(*db_, settings_, {.enabled = false});
  auto client = mock_transport(200);

  run_cycle(*db_, *client, settings_);

  EXPECT_EQ(repo::count_checks_for_monitor(*db_, monitor.id), 0);
}

TEST_F(SchedulerTest, RunCycleRespectsInterval) {
  const MonitorRow monitor = seed_monitor(
      *db_, settings_, {.last_checked_at = utc_now(), .check_interval_seconds = 60});
  auto client = mock_transport(200);

  run_cycle(*db_, *client, settings_);

  EXPECT_EQ(repo::count_checks_for_monitor(*db_, monitor.id), 0);
}

TEST_F(SchedulerTest, RunCycleFailureThenRecovery) {
  const MonitorRow monitor =
      seed_monitor(*db_, settings_, {.check_interval_seconds = 1, .failure_threshold = 3});
  auto fail_client = mock_transport(500);

  for (int i = 0; i < 3; ++i) {
    clear_last_checked(monitor.id);
    run_cycle(*db_, *fail_client, settings_);
  }

  const auto updated = repo::get_monitor(*db_, monitor.id);
  ASSERT_TRUE(updated.has_value());
  EXPECT_EQ(updated->status, MonitorStatus::Down);

  clear_last_checked(monitor.id);
  auto ok_client = mock_transport(200);
  run_cycle(*db_, *ok_client, settings_);

  const auto recovered = repo::get_monitor(*db_, monitor.id);
  ASSERT_TRUE(recovered.has_value());
  EXPECT_EQ(recovered->status, MonitorStatus::Up);
  EXPECT_EQ(repo::count_checks_for_monitor(*db_, monitor.id), 4);
}

}  // namespace
}  // namespace urlmon::testing
