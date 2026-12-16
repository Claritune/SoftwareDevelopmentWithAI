#pragma once

#include <cstdint>
#include <format>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace urlmon {

// Domain errors raised by route handlers. App maps them to
// {"error": code, "message": message} responses.
class AppError : public std::runtime_error {
 public:
  AppError(const std::string& message, std::string code, int status)
      : std::runtime_error(message), code_(std::move(code)), status_(status) {}

  [[nodiscard]] const std::string& code() const { return code_; }
  [[nodiscard]] int status() const { return status_; }

 private:
  std::string code_;
  int status_;
};

class NotFoundError : public AppError {
 public:
  NotFoundError(std::string_view resource, std::int64_t id)
      : AppError(std::format("{} {} not found", resource, id), "NOT_FOUND", 404) {}
};

class ConflictError : public AppError {
 public:
  explicit ConflictError(const std::string& message) : AppError(message, "CONFLICT", 409) {}
};

// One problem with a request field. loc is dotted, e.g. "body.url" or "query.limit".
struct FieldError {
  std::string loc;
  std::string msg;
};

// Invalid request input (body, query or path). App maps it to a 422
// VALIDATION_ERROR response; the seed loader reports it as an invalid entry.
class ValidationError : public std::runtime_error {
 public:
  explicit ValidationError(std::vector<FieldError> errors)
      : std::runtime_error(summarize(errors)), errors_(std::move(errors)) {}

  [[nodiscard]] const std::vector<FieldError>& errors() const { return errors_; }

 private:
  static std::string summarize(const std::vector<FieldError>& errors) {
    std::string out;
    for (const auto& e : errors) {
      if (!out.empty()) {
        out += "; ";
      }
      out += e.loc.empty() ? e.msg : e.loc + ": " + e.msg;
    }
    return out;
  }

  std::vector<FieldError> errors_;
};

}  // namespace urlmon
