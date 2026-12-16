#include "checker.hpp"

#include <curl/curl.h>

#include <chrono>
#include <mutex>
#include <string>

namespace {

struct CurlGlobalState {
  std::mutex mu;
  int refs = 0;
  bool ready = false;
};

CurlGlobalState& curl_global_state() {
  static CurlGlobalState state;
  return state;
}

extern "C" size_t discard_body(char* ptr, size_t size, size_t nmemb, void* userdata) {
  (void)ptr;
  (void)userdata;
  return size * nmemb;
}

class EasyHandle {
 public:
  EasyHandle() : handle_(curl_easy_init()) {}
  ~EasyHandle() {
    if (handle_ != nullptr) {
      curl_easy_cleanup(handle_);
    }
  }
  EasyHandle(const EasyHandle&) = delete;
  EasyHandle& operator=(const EasyHandle&) = delete;

  CURL* get() const { return handle_; }

 private:
  CURL* handle_;
};

bool set_long(CURL* easy, CURLoption option, long value) {
  return curl_easy_setopt(easy, option, value) == CURLE_OK;
}

bool set_pointer(CURL* easy, CURLoption option, const void* value) {
  return curl_easy_setopt(easy, option, value) == CURLE_OK;
}

bool apply_options(CURL* easy, const std::string& url, int timeout_seconds) {
  if (!set_pointer(easy, CURLOPT_URL, url.c_str())) {
    return false;
  }
  if (!set_long(easy, CURLOPT_HTTPGET, 1L)) {
    return false;
  }
  if (!set_long(easy, CURLOPT_TIMEOUT, static_cast<long>(timeout_seconds))) {
    return false;
  }
  if (curl_easy_setopt(easy, CURLOPT_WRITEFUNCTION, discard_body) != CURLE_OK) {
    return false;
  }
  if (!set_pointer(easy, CURLOPT_WRITEDATA, nullptr)) {
    return false;
  }
  if (!set_long(easy, CURLOPT_SSL_VERIFYPEER, 1L)) {
    return false;
  }
  if (!set_long(easy, CURLOPT_SSL_VERIFYHOST, 2L)) {
    return false;
  }
  if (!set_long(easy, CURLOPT_FOLLOWLOCATION, 1L)) {
    return false;
  }
  if (!set_long(easy, CURLOPT_MAXREDIRS, 10L)) {
    return false;
  }
  if (!set_long(easy, CURLOPT_NOSIGNAL, 1L)) {
    return false;
  }
#if LIBCURL_VERSION_NUM >= 0x075500
  if (!set_pointer(easy, CURLOPT_REDIR_PROTOCOLS_STR, "http,https")) {
    return false;
  }
#else
  if (!set_long(easy, CURLOPT_REDIR_PROTOCOLS,
                static_cast<long>(CURLPROTO_HTTP | CURLPROTO_HTTPS))) {
    return false;
  }
#endif
  return true;
}

FailureReason failure_from(CURLcode code) {
  switch (code) {
    case CURLE_OPERATION_TIMEDOUT:
      return FailureReason::Timeout;
    case CURLE_COULDNT_RESOLVE_HOST:
    case CURLE_COULDNT_RESOLVE_PROXY:
      return FailureReason::Dns;
    case CURLE_TOO_MANY_REDIRECTS:
      return FailureReason::RedirectLimit;
    case CURLE_SSL_CONNECT_ERROR:
    case CURLE_SSL_CERTPROBLEM:
    case CURLE_PEER_FAILED_VERIFICATION:
#if LIBCURL_VERSION_NUM >= 0x071300
    case CURLE_SSL_CACERT_BADFILE:
#endif
      return FailureReason::Tls;
    default:
      return FailureReason::Connection;
  }
}

int elapsed_ms(std::chrono::steady_clock::time_point started) {
  const auto elapsed = std::chrono::duration_cast<std::chrono::milliseconds>(
      std::chrono::steady_clock::now() - started);
  if (elapsed.count() < 0) {
    return 0;
  }
  return static_cast<int>(elapsed.count());
}

}  // namespace

CurlChecker::GlobalInit::GlobalInit() {
  CurlGlobalState& state = curl_global_state();
  std::lock_guard<std::mutex> lock(state.mu);
  if (state.refs == 0 || !state.ready) {
    state.ready = curl_global_init(CURL_GLOBAL_DEFAULT) == CURLE_OK;
  }
  ++state.refs;
}

CurlChecker::GlobalInit::~GlobalInit() {
  CurlGlobalState& state = curl_global_state();
  std::lock_guard<std::mutex> lock(state.mu);
  if (state.refs > 0) {
    --state.refs;
  }
  if (state.refs == 0 && state.ready) {
    curl_global_cleanup();
    state.ready = false;
  }
}

CurlChecker::CurlChecker(int timeout_seconds)
    : global_init_(), timeout_seconds_(timeout_seconds) {}

CheckResult CurlChecker::check(std::string_view url) {
  const auto started = std::chrono::steady_clock::now();
  CheckResult result;

  EasyHandle easy;
  if (easy.get() == nullptr ||
      !apply_options(easy.get(), std::string(url), timeout_seconds_)) {
    result.ok = false;
    result.http_status = 0;
    result.reason = FailureReason::Connection;
    result.latency_ms = elapsed_ms(started);
    return result;
  }

  const CURLcode code = curl_easy_perform(easy.get());
  long http_status = 0;
  curl_easy_getinfo(easy.get(), CURLINFO_RESPONSE_CODE, &http_status);

  result.latency_ms = elapsed_ms(started);
  if (code == CURLE_OK && http_status < 400) {
    result.ok = true;
    result.http_status = static_cast<int>(http_status);
    result.reason = FailureReason::Connection;
    return result;
  }
  if (code == CURLE_OK && http_status >= 400) {
    result.ok = false;
    result.http_status = static_cast<int>(http_status);
    result.reason = FailureReason::HttpStatus;
    return result;
  }

  result.ok = false;
  result.http_status = 0;
  result.reason = failure_from(code);
  return result;
}

std::string reason_text(const CheckResult& result) {
  switch (result.reason) {
    case FailureReason::Timeout:
      return "timeout";
    case FailureReason::HttpStatus:
      return "HTTP " + std::to_string(result.http_status);
    case FailureReason::RedirectLimit:
      return "redirect limit";
    case FailureReason::Dns:
      return "DNS error";
    case FailureReason::Connection:
      return "connection error";
    case FailureReason::Tls:
      return "TLS error";
  }
  return "connection error";
}
