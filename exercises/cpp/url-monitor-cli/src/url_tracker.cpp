#include "url_tracker.hpp"

UrlTracker::UrlTracker(int failure_threshold, std::vector<std::string> urls)
    : failure_threshold_(failure_threshold),
      urls_(std::move(urls)),
      states_(urls_.size()) {}

std::optional<Transition> UrlTracker::observe(
    std::size_t index, const CheckResult& result,
    std::chrono::system_clock::time_point now) {
  if (index >= states_.size()) {
    return std::nullopt;
  }

  UrlState& state = states_[index];
  if (!result.ok) {
    ++state.streak;
    if (!state.down && state.streak == failure_threshold_) {
      state.down = true;
      return Transition{TransitionKind::Down, urls_[index], result,
                        state.streak, now};
    }
    return std::nullopt;
  }

  if (state.down) {
    state.down = false;
    state.streak = 0;
    return Transition{TransitionKind::Up, urls_[index], result, 0, now};
  }

  state.streak = 0;
  return std::nullopt;
}
