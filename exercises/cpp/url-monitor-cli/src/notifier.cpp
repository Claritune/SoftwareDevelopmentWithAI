#include "notifier.hpp"

Notifier::Notifier(std::ostream& out,
                   const std::optional<std::string>& log_file) {
  (void)out;
  (void)log_file;
}

void Notifier::emit(const Transition& transition) {
  (void)transition;
}