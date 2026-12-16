#pragma once
#include "checker.hpp"
#include <chrono>
#include <cstddef>
#include <optional>
#include <string>
#include <vector>

enum class TransitionKind { Up, Down };

struct Transition {
  TransitionKind kind;
  std::string url;
  CheckResult result;
  int consecutive_failures;
  std::chrono::system_clock::time_point when;
};

class UrlTracker {
 public:
  explicit UrlTracker(int failure_threshold, std::vector<std::string> urls);
  std::optional<Transition> observe(
      std::size_t index, const CheckResult& result,
      std::chrono::system_clock::time_point now);

 private:
  struct UrlState {
    bool down = false;
    int streak = 0;
  };

  int failure_threshold_;
  std::vector<std::string> urls_;
  std::vector<UrlState> states_;
};
