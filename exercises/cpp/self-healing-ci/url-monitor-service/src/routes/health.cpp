#include "app.hpp"
#include "routes/routes.hpp"

namespace urlmon {

void add_health_routes(Router& router, App& app) {
  router.add("GET", "/health", [](const HttpRequest&, const PathParams&) {
    return json_response(200, R"({"status":"ok"})");
  });

  router.add("GET", "/ready", [&app](const HttpRequest&, const PathParams&) {
    app.db().query("SELECT 1");
    return json_response(200, R"({"status":"ready"})");
  });

  router.add("GET", "/hello-world", [](const HttpRequest&, const PathParams&) {
    return json_response(200, "null");
  });

  router.add("GET", "/hello-world2", [](const HttpRequest&, const PathParams&) {
    return json_response(200, "null");
  });
}

}  // namespace urlmon
