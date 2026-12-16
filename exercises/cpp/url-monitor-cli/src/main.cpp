#include "checker.hpp"
#include "monitor.hpp"

#include <atomic>
#include <csignal>
#include <iostream>
#include <stdexcept>
#include <variant>

#include <cerrno>
#include <unistd.h>

namespace {

std::atomic<bool> g_stop{false};

static_assert(std::atomic<bool>::is_always_lock_free,
              "stop flag is stored from a signal handler");

// Async-signal-safe: store the flag and write one byte. No allocation, no logging.
void handle_stop_signal(int) {
  g_stop.store(true, std::memory_order_release);
  const int fd = wake_pipe_write_fd();
  if (fd < 0) {
    return;
  }
  const char byte = 1;
  for (;;) {
    if (::write(fd, &byte, 1) >= 0 || errno != EINTR) {
      return;
    }
  }
}

void install_stop_handlers() {
  struct sigaction action {};
  action.sa_handler = handle_stop_signal;
  sigemptyset(&action.sa_mask);
  action.sa_flags = 0;
  sigaction(SIGINT, &action, nullptr);
  sigaction(SIGTERM, &action, nullptr);
}

}  // namespace

int main(int argc, char* argv[]) {
  const auto parsed = parse_args(argc, argv);
  if (const auto* error = std::get_if<ParseError>(&parsed)) {
    std::cerr << error->message << '\n';
    return 1;
  }
  const Config& config = std::get<Config>(parsed);

  CurlChecker checker(config.timeout_seconds);
  try {
    Notifier notifier(std::cout, config.log_file);
    g_stop.store(false, std::memory_order_relaxed);
    open_wake_pipe();
    install_stop_handlers();
    return run_monitor(config, checker, notifier, g_stop);
  } catch (const std::runtime_error& ex) {
    std::cerr << ex.what() << '\n';
    return 1;
  }
}
