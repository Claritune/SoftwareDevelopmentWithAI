#include "config.hpp"

std::variant<Config, ParseError> parse_args(int argc, char* argv[]) {
  (void)argc;
  (void)argv;
  return ParseError{"stub"};
}