#pragma once

// Request models: parsing and validation of JSON bodies and query strings.
// Invalid input raises ValidationError with one FieldError per problem, worded
// like the original service's validation messages.

#include <cstdint>
#include <map>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

#include <nlohmann/json.hpp>

#include "errors.hpp"

namespace urlmon {

using Json = nlohmann::json;
using OrderedJson = nlohmann::ordered_json;
using QueryParams = std::map<std::string, std::string>;

// Whole-string integer parse ("42", "-1", "+7"); nullopt otherwise.
std::optional<std::int64_t> parse_integer(std::string_view text);

// Reads typed fields from a JSON object and collects every problem it finds.
// Each getter returns nullopt when the field is absent, null, or invalid; an
// invalid value also records a FieldError.
class FieldReader {
 public:
  // loc_prefix is prepended to field names in errors ("body" -> "body.url").
  FieldReader(const Json& object, std::string loc_prefix);

  [[nodiscard]] bool has(std::string_view name) const;
  [[nodiscard]] bool is_null(std::string_view name) const;

  std::optional<std::string> string_field(std::string_view name);
  std::optional<std::int64_t> int_field(std::string_view name);
  std::optional<bool> bool_field(std::string_view name);
  std::optional<std::vector<std::string>> string_list_field(std::string_view name);
  std::optional<std::string> url_field(std::string_view name);

  void fail(std::string_view name, std::string msg);
  void require(std::string_view name);

  [[nodiscard]] bool ok() const { return errors_.empty(); }
  // Throws ValidationError if any field was invalid.
  void throw_if_errors() const;

 private:
  [[nodiscard]] std::string loc(std::string_view name) const;

  const Json& object_;
  std::string prefix_;
  std::vector<FieldError> errors_;
};

// Throws ValidationError unless value is a JSON object.
void require_object(const Json& value, const std::string& loc);

// ?limit=&offset= on list endpoints.
struct Pagination {
  std::int64_t limit = 50;
  std::int64_t offset = 0;
};

// limit 1..200 (default 50), offset >= 0 (default 0). Throws ValidationError.
Pagination parse_pagination(const QueryParams& query);

}  // namespace urlmon
