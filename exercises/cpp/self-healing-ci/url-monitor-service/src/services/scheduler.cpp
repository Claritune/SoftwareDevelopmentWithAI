#include "services/scheduler.hpp"

#include <chrono>
#include <format>
#include <future>
#include <vector>

#include "logging.hpp"
#include "repositories/monitors.hpp"
#include "services/checker.hpp"

namespace urlmon {
namespace {

constexpr Logger logger("app.services.scheduler");

}  // namespace

void safe_check(Database& db, HttpClient& client, const MonitorRow& monitor) {
  try {
    process_monitor_check(db, client, monitor);
  } catch (const std::exception& error) {
    logger.exception(
        std::format("check_crashed monitor_id={} url={}", monitor.id, monitor.url), error);
  }
}

void run_cycle(Database& db, HttpClient& client, const Settings& /*settings*/) {
  const auto due = repo::get_monitors_due_for_check(db, std::chrono::system_clock::now());
  if (due.empty()) {
    return;
  }
  const auto started = std::chrono::steady_clock::now();
  logger.debug(std::format("cycle_started due={}", due.size()));

  std::vector<std::future<void>> checks;
  checks.reserve(due.size());
  for (const auto& monitor : due) {
    checks.push_back(std::async(std::launch::async, [&db, &client, &monitor] {
      safe_check(db, client, monitor);
    }));
  }
  for (auto& check : checks) {
    check.get();
  }

  logger.info(std::format(
      "cycle_finished checked={} duration_ms={}", due.size(),
      std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() -
                                                            started)
          .count()));
}

Scheduler::Scheduler(Database& db, HttpClient& client, const Settings& settings)
    : db_(db), client_(client), settings_(settings) {}

Scheduler::~Scheduler() { stop(); }

void Scheduler::start() {
  logger.info(std::format("scheduler_started tick_s={}", settings_.coordinator_tick_seconds));
  {
    std::lock_guard lock(mutex_);
    stopping_ = false;
  }
  thread_ = std::thread([this] { loop(); });
}

void Scheduler::stop() {
  if (!thread_.joinable()) {
    return;
  }
  {
    std::lock_guard lock(mutex_);
    stopping_ = true;
  }
  wake_.notify_all();
  thread_.join();
  logger.info("scheduler_stopped");
}

void Scheduler::loop() {
  const auto tick = std::chrono::seconds(settings_.coordinator_tick_seconds);
  while (true) {
    {
      std::unique_lock lock(mutex_);
      if (wake_.wait_for(lock, tick, [this] { return stopping_; })) {
        return;
      }
    }
    try {
      run_cycle(db_, client_, settings_);
    } catch (const std::exception& error) {
      logger.exception("cycle_crashed", error);
    }
  }
}

}  // namespace urlmon
