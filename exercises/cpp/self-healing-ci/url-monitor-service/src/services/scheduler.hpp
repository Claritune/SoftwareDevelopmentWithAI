#pragma once

#include <atomic>
#include <condition_variable>
#include <mutex>
#include <thread>

#include "db/database.hpp"
#include "http/http_client.hpp"
#include "models/monitors.hpp"
#include "settings.hpp"

namespace urlmon {

// Checks one monitor; logs check_crashed instead of letting an error escape.
void safe_check(Database& db, HttpClient& client, const MonitorRow& monitor);

// One coordinator cycle: checks every due monitor concurrently and returns when
// all of them are done.
void run_cycle(Database& db, HttpClient& client, const Settings& settings);

// Background loop: every coordinator_tick_seconds, run_cycle().
class Scheduler {
 public:
  Scheduler(Database& db, HttpClient& client, const Settings& settings);
  ~Scheduler();
  Scheduler(const Scheduler&) = delete;
  Scheduler& operator=(const Scheduler&) = delete;

  void start();
  // Waits for the running cycle (if any) to finish, then stops the loop.
  void stop();

 private:
  void loop();

  Database& db_;
  HttpClient& client_;
  const Settings& settings_;
  std::thread thread_;
  std::mutex mutex_;
  std::condition_variable wake_;
  bool stopping_ = false;
};

}  // namespace urlmon
