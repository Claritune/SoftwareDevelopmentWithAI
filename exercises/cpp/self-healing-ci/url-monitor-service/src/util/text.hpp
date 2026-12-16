#pragma once

#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace urlmon {

// Log value helpers. repr() quotes free text for key=value log lines:
// strings in single quotes, a missing value as None.
std::string repr(std::string_view text);
std::string repr(const std::string& text);
std::string repr(const std::optional<std::string>& text);
std::string or_none(const std::optional<std::int64_t>& value);

std::string join(const std::vector<std::string>& parts, std::string_view separator);

std::string to_lower(std::string_view text);

// Random lowercase hex string, used for generated request ids.
std::string random_hex(std::size_t length);

}  // namespace urlmon
