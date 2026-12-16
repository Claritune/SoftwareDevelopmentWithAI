#include "http/router.hpp"

#include <cctype>

#include "util/text.hpp"

namespace urlmon {
namespace {

std::vector<std::string> split_path(std::string_view path) {
  std::vector<std::string> segments;
  std::size_t start = 0;
  if (!path.empty() && path.front() == '/') {
    start = 1;
  }
  while (start <= path.size()) {
    const auto end = path.find('/', start);
    segments.emplace_back(path.substr(start, end == std::string_view::npos ? end : end - start));
    if (end == std::string_view::npos) {
      break;
    }
    start = end + 1;
  }
  return segments;
}

int hex_value(char c) {
  if (c >= '0' && c <= '9') {
    return c - '0';
  }
  if (c >= 'a' && c <= 'f') {
    return c - 'a' + 10;
  }
  if (c >= 'A' && c <= 'F') {
    return c - 'A' + 10;
  }
  return -1;
}

}  // namespace

std::string url_decode(std::string_view text, bool plus_as_space) {
  std::string out;
  out.reserve(text.size());
  for (std::size_t i = 0; i < text.size(); ++i) {
    const char c = text[i];
    if (c == '%' && i + 2 < text.size()) {
      const int hi = hex_value(text[i + 1]);
      const int lo = hex_value(text[i + 2]);
      if (hi >= 0 && lo >= 0) {
        out.push_back(static_cast<char>(hi * 16 + lo));
        i += 2;
        continue;
      }
    }
    out.push_back(plus_as_space && c == '+' ? ' ' : c);
  }
  return out;
}

std::optional<std::string> HttpRequest::header(std::string_view name) const {
  const auto it = headers.find(to_lower(name));
  if (it == headers.end()) {
    return std::nullopt;
  }
  return it->second;
}

std::map<std::string, std::string> HttpRequest::query_params() const {
  std::map<std::string, std::string> params;
  std::string_view rest = query;
  while (!rest.empty()) {
    const auto amp = rest.find('&');
    const std::string_view pair = rest.substr(0, amp);
    rest = amp == std::string_view::npos ? std::string_view{} : rest.substr(amp + 1);
    if (pair.empty()) {
      continue;
    }
    const auto eq = pair.find('=');
    const std::string key = url_decode(pair.substr(0, eq), true);
    const std::string value =
        eq == std::string_view::npos ? std::string{} : url_decode(pair.substr(eq + 1), true);
    params[key] = value;  // the last occurrence wins
  }
  return params;
}

HttpResponse json_response(int status, const std::string& json_text) {
  HttpResponse response;
  response.status = status;
  response.body = json_text;
  response.headers["content-type"] = "application/json";
  return response;
}

void Router::add(std::string method, const std::string& pattern, RouteHandler handler) {
  routes_.push_back(Route{std::move(method), split_path(pattern), std::move(handler)});
}

HttpResponse Router::dispatch(const HttpRequest& request) const {
  const auto segments = split_path(request.path);
  bool path_matched = false;
  for (const auto& route : routes_) {
    if (route.segments.size() != segments.size()) {
      continue;
    }
    PathParams params;
    bool match = true;
    for (std::size_t i = 0; i < segments.size() && match; ++i) {
      const std::string& pattern = route.segments[i];
      if (pattern.size() > 2 && pattern.front() == '{' && pattern.back() == '}') {
        if (segments[i].empty()) {
          match = false;
        } else {
          params[pattern.substr(1, pattern.size() - 2)] = segments[i];
        }
      } else if (pattern != segments[i]) {
        match = false;
      }
    }
    if (!match) {
      continue;
    }
    const bool method_ok =
        route.method == request.method || (route.method == "GET" && request.method == "HEAD");
    if (!method_ok) {
      path_matched = true;
      continue;
    }
    return route.handler(request, params);
  }
  if (path_matched) {
    return json_response(405, R"({"detail":"Method Not Allowed"})");
  }
  return json_response(404, R"({"detail":"Not Found"})");
}

}  // namespace urlmon
