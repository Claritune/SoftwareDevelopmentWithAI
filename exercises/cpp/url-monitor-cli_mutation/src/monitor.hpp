#pragma once

#include <string>

#include "checker.hpp"
#include "config.hpp"
#include "state.hpp"

struct MonitorContext {
  Config config;
  StateStore state;        // last known status per URL, persisted each cycle
  std::string state_path;  // JSON sidecar location
  bool verbose = false;
};

// Checks every configured URL once, in config order: updates status, stats and
// last_checked in ctx.state and logs transitions. The first check of a URL sets
// its baseline silently. Does not save state or sleep.
void run_cycle(MonitorContext& ctx, UrlChecker& checker);

// Runs check cycles until SIGINT/SIGTERM, saving state after each one. On
// shutdown it saves state, prints a stats summary, and returns the exit code (0).
int run_monitor(MonitorContext& ctx, UrlChecker& checker);

bool shutdown_requested();
