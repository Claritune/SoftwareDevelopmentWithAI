#pragma once

#include <string>
#include <string_view>
#include <variant>

namespace urlmon {

struct UrlError {
  std::string message;
};

// Validates an absolute http/https URL and returns it in normalised form:
// lowercase scheme and host, default port removed, "/" as the path when empty.
//   "https://Example.com"  -> "https://example.com/"
//   "not-a-url"            -> UrlError{"Input should be a valid URL, relative URL without a base"}
std::variant<std::string, UrlError> normalize_http_url(std::string_view input);

}  // namespace urlmon
