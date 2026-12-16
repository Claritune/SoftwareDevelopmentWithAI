#pragma once

#include "checker.hpp"
#include "config.hpp"
#include "notifier.hpp"

#include <atomic>

// Returns 0. Stays free of curl types so tests can inject a fake Checker.
int run_monitor(const Config& config, Checker& checker, Notifier& notifier,
                const std::atomic<bool>& stop);

// Opens the nonblocking self-pipe (both ends) that wakes the interval sleep.
// Idempotent. main calls this before installing SIGINT/SIGTERM. run_monitor
// calls it when a test did not. The signal handler may write one byte to
// wake_pipe_write_fd() and must not do anything else with the pipe.
void open_wake_pipe();

// Write end of the wake pipe, or -1 if it is not open.
int wake_pipe_write_fd();
