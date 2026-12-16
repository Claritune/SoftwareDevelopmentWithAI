#pragma once
#include <string>
#include <string_view>

enum class FailureReason {
  Timeout, HttpStatus, RedirectLimit, Dns, Connection, Tls
};

struct CheckResult {
  bool ok = false;
  int http_status = 0;
  int latency_ms = 0;
  FailureReason reason = FailureReason::Connection;
};

std::string reason_text(const CheckResult& result);

class Checker {
 public:
  virtual ~Checker() = default;
  virtual CheckResult check(std::string_view url) = 0;
};

class CurlChecker : public Checker {
 public:
  explicit CurlChecker(int timeout_seconds);
  CheckResult check(std::string_view url) override;
};
