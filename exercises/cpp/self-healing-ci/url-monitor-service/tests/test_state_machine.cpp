#include "repositories/monitors.hpp"
#include "services/checker.hpp"
#include "support.hpp"

namespace urlmon::testing {
namespace {

using Pairs = std::vector<std::pair<std::string, std::string>>;

class StateMachineTest : public DbTest {
 protected:
  void run_checks(std::int64_t monitor_id, int status_code, int times) {
    auto client = mock_transport(status_code);
    for (int i = 0; i < times; ++i) {
      const auto monitor = repo::get_monitor(*db_, monitor_id);
      ASSERT_TRUE(monitor.has_value());
      process_monitor_check(*db_, *client, *monitor);
    }
  }
};

std::string threshold_name(const ::testing::TestParamInfo<int>& info) {
  return "Threshold" + std::to_string(info.param);
}

class DownAfterExactlyThresholdFailuresTest : public StateMachineTest,
                                              public ::testing::WithParamInterface<int> {};

TEST_P(DownAfterExactlyThresholdFailuresTest, StateMachine) {
  const int threshold = GetParam();
  const MonitorRow monitor = seed_monitor(
      *db_, settings_, {.status = MonitorStatus::Up, .failure_threshold = threshold});
  run_checks(monitor.id, 500, threshold);

  const auto updated = repo::get_monitor(*db_, monitor.id);
  ASSERT_TRUE(updated.has_value());
  EXPECT_EQ(updated->status, MonitorStatus::Down);
  EXPECT_EQ(updated->consecutive_failures, threshold);
  EXPECT_EQ(transition_pairs(*db_, monitor.id), (Pairs{{"UP", "DOWN"}}));
}

INSTANTIATE_TEST_SUITE_P(StateMachine, DownAfterExactlyThresholdFailuresTest,
                         ::testing::Values(1, 2, 3, 4, 5), threshold_name);

class NotDownOneFailureBeforeThresholdTest : public StateMachineTest,
                                             public ::testing::WithParamInterface<int> {};

TEST_P(NotDownOneFailureBeforeThresholdTest, StateMachine) {
  const int threshold = GetParam();
  const MonitorRow monitor = seed_monitor(
      *db_, settings_, {.status = MonitorStatus::Up, .failure_threshold = threshold});
  run_checks(monitor.id, 500, threshold - 1);

  const auto updated = repo::get_monitor(*db_, monitor.id);
  ASSERT_TRUE(updated.has_value());
  EXPECT_EQ(updated->status, MonitorStatus::Up);
  EXPECT_EQ(transition_pairs(*db_, monitor.id), Pairs{});
}

INSTANTIATE_TEST_SUITE_P(StateMachine, NotDownOneFailureBeforeThresholdTest,
                         ::testing::Values(2, 3, 4, 5), threshold_name);

TEST_F(StateMachineTest, SuccessResetsFailureCounter) {
  const MonitorRow monitor = seed_monitor(
      *db_, settings_, {.status = MonitorStatus::Up, .failure_threshold = 3});
  run_checks(monitor.id, 500, 2);
  run_checks(monitor.id, 200, 1);
  run_checks(monitor.id, 500, 2);

  const auto updated = repo::get_monitor(*db_, monitor.id);
  ASSERT_TRUE(updated.has_value());
  EXPECT_EQ(updated->status, MonitorStatus::Up);
  EXPECT_EQ(updated->consecutive_failures, 2);
}

TEST_F(StateMachineTest, DownMonitorFailingAgainRecordsNoNewTransition) {
  const MonitorRow monitor = seed_monitor(
      *db_, settings_, {.status = MonitorStatus::Up, .failure_threshold = 2});
  run_checks(monitor.id, 503, 6);

  EXPECT_EQ(transition_pairs(*db_, monitor.id), (Pairs{{"UP", "DOWN"}}));
}

TEST_F(StateMachineTest, FullOutageCycle) {
  const MonitorRow monitor = seed_monitor(*db_, settings_, {.failure_threshold = 3});
  run_checks(monitor.id, 200, 2);
  run_checks(monitor.id, 503, 4);
  run_checks(monitor.id, 200, 1);

  EXPECT_EQ(transition_pairs(*db_, monitor.id),
            (Pairs{{"UNKNOWN", "UP"}, {"UP", "DOWN"}, {"DOWN", "UP"}}));
}

TEST_F(StateMachineTest, RecoveryRequiresTwoConsecutiveSuccesses) {
  const MonitorRow monitor =
      seed_monitor(*db_, settings_,
                   {.status = MonitorStatus::Down, .consecutive_failures = 3, .failure_threshold = 3});
  run_checks(monitor.id, 200, 1);

  auto updated = repo::get_monitor(*db_, monitor.id);
  ASSERT_TRUE(updated.has_value());
  EXPECT_EQ(updated->status, MonitorStatus::Down);

  run_checks(monitor.id, 200, 1);
  updated = repo::get_monitor(*db_, monitor.id);
  ASSERT_TRUE(updated.has_value());
  EXPECT_EQ(updated->status, MonitorStatus::Up);
}

}  // namespace
}  // namespace urlmon::testing
