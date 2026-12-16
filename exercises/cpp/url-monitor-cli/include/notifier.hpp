#pragma once
#include "url_tracker.hpp"
#include <optional>
#include <ostream>
#include <string>

class Notifier {
 public:
  // Throws std::runtime_error if log_file is set and cannot be opened.
  Notifier(std::ostream& out, const std::optional<std::string>& log_file);
  void emit(const Transition& transition);
};