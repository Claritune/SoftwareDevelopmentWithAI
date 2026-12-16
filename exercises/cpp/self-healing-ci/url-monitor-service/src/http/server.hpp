#pragma once

#include <functional>
#include <memory>
#include <string>

#include "http/router.hpp"

namespace urlmon {

// Serves HTTP on a socket and hands every request to one handler function.
// Built on cpp-httplib (thread pool, keep-alive); httplib stays out of this header.
class HttpServer {
 public:
  using Handler = std::function<HttpResponse(const HttpRequest&)>;

  explicit HttpServer(Handler handler);
  ~HttpServer();
  HttpServer(const HttpServer&) = delete;
  HttpServer& operator=(const HttpServer&) = delete;

  // Returns false if the address cannot be bound.
  bool bind(const std::string& host, int port);
  // Serves requests until stop() is called. Call after a successful bind().
  void serve();
  void stop();

 private:
  struct Impl;
  std::unique_ptr<Impl> impl_;
};

}  // namespace urlmon
