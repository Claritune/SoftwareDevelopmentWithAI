#include "util/text.hpp"

#include <cctype>
#include <random>

namespace urlmon {

std::string repr(std::string_view text) {
  const bool has_single = text.find('\'') != std::string_view::npos;
  const bool has_double = text.find('"') != std::string_view::npos;
  const char quote = (has_single && !has_double) ? '"' : '\'';
  std::string out;
  out.reserve(text.size() + 2);
  out.push_back(quote);
  for (const char c : text) {
    if (c == '\\' || c == quote) {
      out.push_back('\\');
      out.push_back(c);
    } else if (c == '\n') {
      out += "\\n";
    } else if (c == '\r') {
      out += "\\r";
    } else if (c == '\t') {
      out += "\\t";
    } else {
      out.push_back(c);
    }
  }
  out.push_back(quote);
  return out;
}

std::string repr(const std::string& text) { return repr(std::string_view(text)); }

std::string repr(const std::optional<std::string>& text) {
  return text ? repr(*text) : std::string("None");
}

std::string or_none(const std::optional<std::int64_t>& value) {
  return value ? std::to_string(*value) : std::string("None");
}

std::string join(const std::vector<std::string>& parts, std::string_view separator) {
  std::string out;
  for (std::size_t i = 0; i < parts.size(); ++i) {
    if (i > 0) {
      out += separator;
    }
    out += parts[i];
  }
  return out;
}

std::string to_lower(std::string_view text) {
  std::string out(text);
  for (char& c : out) {
    c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
  }
  return out;
}

std::string random_hex(std::size_t length) {
  static constexpr char kDigits[] = "0123456789abcdef";
  thread_local std::mt19937_64 rng{std::random_device{}()};
  std::uniform_int_distribution<int> pick(0, 15);
  std::string out(length, '0');
  for (char& c : out) {
    c = kDigits[pick(rng)];
  }
  return out;
}

}  // namespace urlmon
