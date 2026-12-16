#include "http/server.hpp"

// cpp-httplib's defaults suit embedded use. A service needs a real listen
// backlog, enough worker threads to keep many client connections alive at once,
// and a keep-alive timeout longer than its clients' (httpx closes idle pooled
// connections after 5 s), so that it is always the client that closes them.
#define CPPHTTPLIB_LISTEN_BACKLOG 128
#define CPPHTTPLIB_THREAD_POOL_COUNT 64
#define CPPHTTPLIB_KEEPALIVE_TIMEOUT_SECOND 30
#define CPPHTTPLIB_KEEPALIVE_MAX_COUNT 10000
#include <httplib.h>

#include "util/text.hpp"

namespace urlmon {

struct HttpServer::Impl {
  httplib::Server server;
  Handler handler;
};

namespace {

HttpRequest to_request(const httplib::Request& in) {
  HttpRequest out;
  out.method = in.method;
  out.path = in.path;
  if (const auto q = in.target.find('?'); q != std::string::npos) {
    out.query = in.target.substr(q + 1);
  }
  for (const auto& [name, value] : in.headers) {
    out.headers[to_lower(name)] = value;
  }
  out.body = in.body;
  return out;
}

void write_response(const HttpResponse& in, httplib::Response& out) {
  out.status = in.status;
  std::string content_type = "text/plain; charset=utf-8";
  for (const auto& [name, value] : in.headers) {
    if (name == "content-type") {
      content_type = value;
    } else {
      out.set_header(name, value);
    }
  }
  if (!in.body.empty()) {
    out.set_content(in.body, content_type);
  }
}

}  // namespace

HttpServer::HttpServer(Handler handler) : impl_(std::make_unique<Impl>()) {
  impl_->handler = std::move(handler);
  const auto route = [this](const httplib::Request& req, httplib::Response& res) {
    write_response(impl_->handler(to_request(req)), res);
  };
  impl_->server.Get(".*", route);
  impl_->server.Post(".*", route);
  impl_->server.Put(".*", route);
  impl_->server.Patch(".*", route);
  impl_->server.Delete(".*", route);
  impl_->server.Options(".*", route);
}

HttpServer::~HttpServer() = default;

bool HttpServer::bind(const std::string& host, int port) {
  return impl_->server.bind_to_port(host, port);
}

void HttpServer::serve() { impl_->server.listen_after_bind(); }

void HttpServer::stop() { impl_->server.stop(); }

}  // namespace urlmon
