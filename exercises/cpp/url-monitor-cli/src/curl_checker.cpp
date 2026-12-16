#include "checker.hpp"

CurlChecker::CurlChecker(int timeout_seconds) {
  (void)timeout_seconds;
}

CheckResult CurlChecker::check(std::string_view url) {
  (void)url;
  CheckResult result;
  result.ok = false;
  result.http_status = 0;
  result.latency_ms = 0;
  result.reason = FailureReason::Connection;
  return result;
}

std::string reason_text(const CheckResult& result) {
  (void)result;
  return "connection error";
}
