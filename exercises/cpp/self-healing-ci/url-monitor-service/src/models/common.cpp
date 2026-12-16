#include "models/common.hpp"

#include <charconv>
#include <cmath>
#include <format>

#include "util/text.hpp"
#include "util/url.hpp"

namespace urlmon {

std::optional<std::int64_t> parse_integer(std::string_view text) {
  if (!text.empty() && text.front() == '+') {
    text.remove_prefix(1);
  }
  std::int64_t value = 0;
  const auto [end, ec] = std::from_chars(text.data(), text.data() + text.size(), value);
  if (ec != std::errc{} || end != text.data() + text.size() || text.empty()) {
    return std::nullopt;
  }
  return value;
}

namespace {

// Lax integer parsing: JSON integers, floats without a fractional part, and
// strings holding an integer are accepted.
std::optional<std::int64_t> parse_int(const Json& value, std::string& error) {
  if (value.is_number_integer()) {
    return value.get<std::int64_t>();
  }
  if (value.is_number_float()) {
    const double number = value.get<double>();
    if (std::floor(number) != number) {
      error = "Input should be a valid integer, got a number with a fractional part";
      return std::nullopt;
    }
    return static_cast<std::int64_t>(number);
  }
  if (value.is_string()) {
    if (const auto number = parse_integer(value.get_ref<const std::string&>())) {
      return number;
    }
    error = "Input should be a valid integer, unable to parse string as an integer";
    return std::nullopt;
  }
  error = "Input should be a valid integer";
  return std::nullopt;
}

std::optional<std::int64_t> parse_int_text(const std::string& text, std::string& error) {
  return parse_int(Json(text), error);
}

}  // namespace

FieldReader::FieldReader(const Json& object, std::string loc_prefix)
    : object_(object), prefix_(std::move(loc_prefix)) {}

std::string FieldReader::loc(std::string_view name) const {
  return prefix_.empty() ? std::string(name) : std::format("{}.{}", prefix_, name);
}

bool FieldReader::has(std::string_view name) const {
  return object_.is_object() && object_.contains(name);
}

bool FieldReader::is_null(std::string_view name) const {
  return has(name) && object_.at(name).is_null();
}

void FieldReader::fail(std::string_view name, std::string msg) {
  errors_.push_back(FieldError{loc(name), std::move(msg)});
}

void FieldReader::require(std::string_view name) {
  if (!has(name)) {
    fail(name, "Field required");
  }
}

void FieldReader::throw_if_errors() const {
  if (!errors_.empty()) {
    throw ValidationError(errors_);
  }
}

std::optional<std::string> FieldReader::string_field(std::string_view name) {
  if (!has(name) || is_null(name)) {
    return std::nullopt;
  }
  const Json& value = object_.at(name);
  if (!value.is_string()) {
    fail(name, "Input should be a valid string");
    return std::nullopt;
  }
  return value.get<std::string>();
}

std::optional<std::int64_t> FieldReader::int_field(std::string_view name) {
  if (!has(name) || is_null(name)) {
    return std::nullopt;
  }
  std::string error;
  auto number = parse_int(object_.at(name), error);
  if (!number) {
    fail(name, error);
  }
  return number;
}

std::optional<bool> FieldReader::bool_field(std::string_view name) {
  if (!has(name)) {
    return std::nullopt;
  }
  const Json& value = object_.at(name);
  if (value.is_boolean()) {
    return value.get<bool>();
  }
  if (value.is_number_integer()) {
    const auto number = value.get<std::int64_t>();
    if (number == 0 || number == 1) {
      return number == 1;
    }
  }
  if (value.is_string()) {
    const std::string text = to_lower(value.get<std::string>());
    if (text == "true" || text == "1" || text == "yes" || text == "on" || text == "y" ||
        text == "t") {
      return true;
    }
    if (text == "false" || text == "0" || text == "no" || text == "off" || text == "n" ||
        text == "f") {
      return false;
    }
    fail(name, "Input should be a valid boolean, unable to interpret input");
    return std::nullopt;
  }
  fail(name, "Input should be a valid boolean");
  return std::nullopt;
}

std::optional<std::vector<std::string>> FieldReader::string_list_field(std::string_view name) {
  if (!has(name) || is_null(name)) {
    return std::nullopt;
  }
  const Json& value = object_.at(name);
  if (!value.is_array()) {
    fail(name, "Input should be a valid list");
    return std::nullopt;
  }
  std::vector<std::string> items;
  bool valid = true;
  for (std::size_t i = 0; i < value.size(); ++i) {
    if (!value[i].is_string()) {
      fail(std::format("{}.{}", name, i), "Input should be a valid string");
      valid = false;
      continue;
    }
    items.push_back(value[i].get<std::string>());
  }
  if (!valid) {
    return std::nullopt;
  }
  return items;
}

std::optional<std::string> FieldReader::url_field(std::string_view name) {
  if (!has(name) || is_null(name)) {
    return std::nullopt;
  }
  const Json& value = object_.at(name);
  if (!value.is_string()) {
    fail(name, "URL input should be a string or URL");
    return std::nullopt;
  }
  auto parsed = normalize_http_url(value.get<std::string>());
  if (const auto* error = std::get_if<UrlError>(&parsed)) {
    fail(name, error->message);
    return std::nullopt;
  }
  return std::get<std::string>(parsed);
}

void require_object(const Json& value, const std::string& loc) {
  if (!value.is_object()) {
    throw ValidationError(
        {FieldError{loc, "Input should be a valid dictionary or object to extract fields from"}});
  }
}

Pagination parse_pagination(const QueryParams& query) {
  Pagination page;
  std::vector<FieldError> errors;

  const auto read = [&](const std::string& name, std::int64_t& target, std::int64_t min,
                        std::optional<std::int64_t> max) {
    const auto it = query.find(name);
    if (it == query.end()) {
      return;
    }
    std::string error;
    const auto number = parse_int_text(it->second, error);
    if (!number) {
      errors.push_back(FieldError{"query." + name, error});
      return;
    }
    if (*number < min) {
      errors.push_back(FieldError{
          "query." + name, std::format("Input should be greater than or equal to {}", min)});
      return;
    }
    if (max && *number > *max) {
      errors.push_back(FieldError{
          "query." + name, std::format("Input should be less than or equal to {}", *max)});
      return;
    }
    target = *number;
  };

  read("limit", page.limit, 1, 200);
  read("offset", page.offset, 0, std::nullopt);
  if (!errors.empty()) {
    throw ValidationError(errors);
  }
  return page;
}

}  // namespace urlmon
