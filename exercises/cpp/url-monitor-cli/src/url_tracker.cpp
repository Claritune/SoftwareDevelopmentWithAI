#include "url_tracker.hpp"

UrlTracker::UrlTracker(int failure_threshold, std::vector<std::string> urls) {
  (void)failure_threshold;
  (void)urls;
}

std::optional<Transition> UrlTracker::observe(
    std::size_t index, const CheckResult& result,
    std::chrono::system_clock::time_point now) {
  (void)index;
  (void)result;
  (void)now;
  return std::nullopt;
}
