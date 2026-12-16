#pragma once

#include <condition_variable>
#include <cstdint>
#include <mutex>

namespace urlmon {

// A mutex that is granted in arrival order (ticket lock). std::mutex lets a
// thread that releases it take it straight back, so a burst of checks from the
// scheduler could keep API requests waiting; this one cannot (docs/spec.md §4:
// API requests and the scheduler must not block each other for long).
// Usable with std::lock_guard and std::unique_lock.
class FairMutex {
 public:
  void lock() {
    std::unique_lock guard(mutex_);
    const std::uint64_t ticket = next_ticket_++;
    turn_.wait(guard, [this, ticket] { return now_serving_ == ticket; });
  }

  void unlock() {
    {
      std::lock_guard guard(mutex_);
      ++now_serving_;
    }
    turn_.notify_all();
  }

 private:
  std::mutex mutex_;
  std::condition_variable turn_;
  std::uint64_t next_ticket_ = 0;
  std::uint64_t now_serving_ = 0;
};

}  // namespace urlmon
