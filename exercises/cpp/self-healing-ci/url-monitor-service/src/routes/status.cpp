#include "app.hpp"
#include "repositories/monitors.hpp"
#include "routes/routes.hpp"

namespace urlmon {

void add_status_routes(Router& router, App& app) {
  router.add("GET", "/api/v1/status/summary", [&app](const HttpRequest&, const PathParams&) {
    return json_response(200, to_json(repo::get_status_summary(app.db())).dump());
  });
}

}  // namespace urlmon
