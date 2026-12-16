#include "monitor.hpp"

#include "url_tracker.hpp"

#include <chrono>
#include <climits>
#include <mutex>

#include <cerrno>
#include <fcntl.h>
#include <poll.h>
#include <unistd.h>

namespace {

std::atomic<int> g_wake_read{-1};
std::atomic<int> g_wake_write{-1};
std::once_flag g_wake_once;

static_assert(std::atomic<int>::is_always_lock_free,
              "wake-pipe fds are read from a signal handler");
static_assert(std::atomic<bool>::is_always_lock_free,
              "stop flag is stored from a signal handler");

bool set_nonblocking_cloexec(int fd) {
  const int flags = ::fcntl(fd, F_GETFL);
  if (flags < 0 || ::fcntl(fd, F_SETFL, flags | O_NONBLOCK) < 0) {
    return false;
  }
  const int fd_flags = ::fcntl(fd, F_GETFD);
  if (fd_flags < 0 || ::fcntl(fd, F_SETFD, fd_flags | FD_CLOEXEC) < 0) {
    return false;
  }
  return true;
}

void drain_wake_pipe(int fd) {
  if (fd < 0) {
    return;
  }
  char buffer[64];
  while (true) {
    const ssize_t n = ::read(fd, buffer, sizeof(buffer));
    if (n < 0) {
      if (errno == EINTR) {
        continue;
      }
      return;
    }
    if (n == 0) {
      return;
    }
  }
}

void wait_until(std::chrono::steady_clock::time_point deadline,
                const std::atomic<bool>& stop) {
  open_wake_pipe();
  const int fd = g_wake_read.load(std::memory_order_acquire);
  drain_wake_pipe(fd);

  while (!stop.load(std::memory_order_acquire)) {
    const auto now = std::chrono::steady_clock::now();
    if (now >= deadline) {
      return;
    }
    const auto remaining =
        std::chrono::duration_cast<std::chrono::milliseconds>(deadline - now);
    if (remaining.count() <= 0) {
      return;
    }
    const int timeout_ms = remaining.count() > INT_MAX
                               ? INT_MAX
                               : static_cast<int>(remaining.count());

    pollfd ready{};
    ready.fd = fd;
    ready.events = POLLIN;
    const int rc = fd < 0 ? ::poll(nullptr, 0, timeout_ms)
                          : ::poll(&ready, 1, timeout_ms);
    if (rc > 0) {
      drain_wake_pipe(fd);
      return;
    }
    if (rc == 0) {
      return;
    }
    if (errno != EINTR) {
      return;
    }
  }
}

}  // namespace

void open_wake_pipe() {
  std::call_once(g_wake_once, [] {
    int fds[2] = {-1, -1};
    if (::pipe(fds) != 0) {
      return;
    }
    if (!set_nonblocking_cloexec(fds[0]) || !set_nonblocking_cloexec(fds[1])) {
      ::close(fds[0]);
      ::close(fds[1]);
      return;
    }
    g_wake_read.store(fds[0], std::memory_order_relaxed);
    g_wake_write.store(fds[1], std::memory_order_release);
  });
}

int wake_pipe_write_fd() {
  return g_wake_write.load(std::memory_order_acquire);
}

int run_monitor(const Config& config, Checker& checker, Notifier& notifier,
                const std::atomic<bool>& stop) {
  open_wake_pipe();
  UrlTracker tracker(config.failure_threshold, config.urls);
  const auto interval = std::chrono::seconds(config.interval_seconds);

  while (true) {
    const auto round_start = std::chrono::steady_clock::now();

    for (std::size_t index = 0; index < config.urls.size(); ++index) {
      if (stop.load(std::memory_order_acquire)) {
        return 0;
      }
      const CheckResult result = checker.check(config.urls[index]);
      if (const auto transition = tracker.observe(
              index, result, std::chrono::system_clock::now())) {
        notifier.emit(*transition);
      }
      if (stop.load(std::memory_order_acquire)) {
        return 0;
      }
    }

    const auto deadline = round_start + interval;
    if (std::chrono::steady_clock::now() >= deadline) {
      continue;
    }
    wait_until(deadline, stop);
    if (stop.load(std::memory_order_acquire)) {
      return 0;
    }
  }
}
