#include "monitor.hpp"

int run_monitor(const Config& config, Checker& checker, Notifier& notifier,
                const std::atomic<bool>& stop) {
  (void)config;
  (void)checker;
  (void)notifier;
  (void)stop;
  return 0;
}
