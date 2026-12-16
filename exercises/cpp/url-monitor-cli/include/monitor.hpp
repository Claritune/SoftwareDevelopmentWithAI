#pragma once

#include "checker.hpp"
#include "config.hpp"
#include "notifier.hpp"

#include <atomic>

// Returns 0. Stays free of curl types so tests can inject a fake Checker.
int run_monitor(const Config& config, Checker& checker, Notifier& notifier,
                const std::atomic<bool>& stop);
