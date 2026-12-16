#pragma once

#include <cstdint>
#include <string>

#include "http/router.hpp"
#include "models/common.hpp"

namespace urlmon {

class App;

void add_health_routes(Router& router, App& app);
void add_monitor_routes(Router& router, App& app);
void add_status_routes(Router& router, App& app);

// Shared request helpers for route handlers. Both throw ValidationError.
Json parse_json_body(const HttpRequest& request);
std::int64_t path_int(const PathParams& params, const std::string& name);

}  // namespace urlmon
