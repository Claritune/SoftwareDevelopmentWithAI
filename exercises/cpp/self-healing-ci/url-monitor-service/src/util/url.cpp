#include "util/url.hpp"

#include <cctype>

#include "util/text.hpp"

namespace urlmon {
namespace {

bool is_scheme_char(char c) {
  return std::isalnum(static_cast<unsigned char>(c)) != 0 || c == '+' || c == '-' || c == '.';
}

}  // namespace

std::variant<std::string, UrlError> normalize_http_url(std::string_view input) {
  // Leading/trailing whitespace is ignored, as browsers and most URL parsers do.
  while (!input.empty() && std::isspace(static_cast<unsigned char>(input.front())) != 0) {
    input.remove_prefix(1);
  }
  while (!input.empty() && std::isspace(static_cast<unsigned char>(input.back())) != 0) {
    input.remove_suffix(1);
  }
  if (input.empty()) {
    return UrlError{"Input should be a valid URL, input is empty"};
  }

  const auto colon = input.find(':');
  bool has_scheme = colon != std::string_view::npos && colon > 0 &&
                    std::isalpha(static_cast<unsigned char>(input.front())) != 0;
  for (std::size_t i = 0; has_scheme && i < colon; ++i) {
    has_scheme = is_scheme_char(input[i]);
  }
  if (!has_scheme) {
    return UrlError{"Input should be a valid URL, relative URL without a base"};
  }

  const std::string scheme = to_lower(input.substr(0, colon));
  if (scheme != "http" && scheme != "https") {
    return UrlError{"URL scheme should be 'http' or 'https'"};
  }

  std::string_view rest = input.substr(colon + 1);
  while (!rest.empty() && (rest.front() == '/' || rest.front() == '\\')) {
    rest.remove_prefix(1);
  }

  const auto authority_end = rest.find_first_of("/?#");
  std::string_view authority = rest.substr(0, authority_end);
  std::string_view tail =
      authority_end == std::string_view::npos ? std::string_view{} : rest.substr(authority_end);

  if (const auto at = authority.rfind('@'); at != std::string_view::npos) {
    authority.remove_prefix(at + 1);  // credentials are not kept
  }

  std::string_view host = authority;
  std::string_view port;
  if (const auto port_sep = authority.rfind(':');
      port_sep != std::string_view::npos && authority.find(']', port_sep) == std::string_view::npos) {
    host = authority.substr(0, port_sep);
    port = authority.substr(port_sep + 1);
  }
  if (host.empty()) {
    return UrlError{"Input should be a valid URL, empty host"};
  }
  for (const char c : host) {
    if (std::isspace(static_cast<unsigned char>(c)) != 0 || c == '<' || c == '>' || c == '"') {
      return UrlError{"Input should be a valid URL, invalid domain character"};
    }
  }
  for (const char c : port) {
    if (std::isdigit(static_cast<unsigned char>(c)) == 0) {
      return UrlError{"Input should be a valid URL, invalid port number"};
    }
  }
  if (port.size() > 5 || (!port.empty() && std::stol(std::string(port)) > 65535)) {
    return UrlError{"Input should be a valid URL, invalid port number"};
  }

  std::string normalized = scheme + "://" + to_lower(host);
  const bool default_port =
      (scheme == "http" && port == "80") || (scheme == "https" && port == "443");
  if (!port.empty() && !default_port) {
    normalized += ":" + std::string(port);
  }
  if (tail.empty() || tail.front() != '/') {
    normalized += "/";
  }
  normalized += tail;
  return normalized;
}

}  // namespace urlmon
