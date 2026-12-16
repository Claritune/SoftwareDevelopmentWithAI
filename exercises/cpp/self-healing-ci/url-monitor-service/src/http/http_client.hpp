#pragma once

// Outbound HTTP used by the check engine. The interface lets tests replace the
// network with a scripted client (see tests/support.hpp, MockHttpClient).

#include <stdexcept>
#include <string>

namespace urlmon {

// No response arrived (DNS failure, connection refused, TLS error, ...).
class RequestError : public std::runtime_error {
 public:
  using std::runtime_error::runtime_error;
};

class ConnectError : public RequestError {
 public:
  using RequestError::RequestError;
};

// The request did not complete within its timeout.
class TimeoutError : public RequestError {
 public:
  using RequestError::RequestError;
};

class HttpClient {
 public:
  virtual ~HttpClient() = default;

  // Sends GET url without following redirects and returns the status code.
  // Throws TimeoutError or another RequestError when no response arrives.
  virtual int get(const std::string& url, double timeout_seconds) = 0;
};

// libcurl-based client. Safe to use from several threads at once.
class CurlHttpClient : public HttpClient {
 public:
  CurlHttpClient();
  int get(const std::string& url, double timeout_seconds) override;
};

}  // namespace urlmon
