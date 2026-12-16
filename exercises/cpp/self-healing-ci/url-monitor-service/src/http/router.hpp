#pragma once

// Framework-neutral HTTP request/response types and a small router.
// The App handles HttpRequest -> HttpResponse; http/server.cpp adapts it to a
// real socket server, and the tests call App::handle() directly.

#include <functional>
#include <map>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace urlmon {

struct HttpRequest {
  std::string method;  // "GET", "POST", ...
  std::string path;    // decoded path, no query string
  std::string query;   // raw query string, without '?'
  std::map<std::string, std::string> headers;  // lowercase names
  std::string body;

  [[nodiscard]] std::optional<std::string> header(std::string_view name) const;
  [[nodiscard]] std::map<std::string, std::string> query_params() const;
};

struct HttpResponse {
  int status = 200;
  std::string body;
  std::map<std::string, std::string> headers;  // lowercase names
};

HttpResponse json_response(int status, const std::string& json_text);

using PathParams = std::map<std::string, std::string>;
using RouteHandler = std::function<HttpResponse(const HttpRequest&, const PathParams&)>;

// Routes are matched in the order they were added. A pattern segment written
// "{name}" matches any single path segment and is passed in PathParams.
class Router {
 public:
  void add(std::string method, const std::string& pattern, RouteHandler handler);

  // 404 {"detail": "Not Found"} when no pattern matches the path,
  // 405 {"detail": "Method Not Allowed"} when one matches but not the method.
  [[nodiscard]] HttpResponse dispatch(const HttpRequest& request) const;

 private:
  struct Route {
    std::string method;
    std::vector<std::string> segments;
    RouteHandler handler;
  };
  std::vector<Route> routes_;
};

std::string url_decode(std::string_view text, bool plus_as_space);

}  // namespace urlmon
