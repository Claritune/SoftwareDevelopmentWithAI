#include <format>

#include "app.hpp"
#include "errors.hpp"
#include "logging.hpp"
#include "repositories/checks.hpp"
#include "repositories/monitors.hpp"
#include "repositories/transitions.hpp"
#include "routes/routes.hpp"
#include "util/text.hpp"

namespace urlmon {
namespace {

constexpr Logger logger("app.routes.monitors");

constexpr const char* kPrefix = "/api/v1/monitors";

std::string route(std::string_view suffix) { return std::string(kPrefix) + std::string(suffix); }

template <typename Row>
OrderedJson page(const std::vector<Row>& rows, std::int64_t total, const Pagination& pagination) {
  OrderedJson out;
  out["items"] = OrderedJson::array();
  for (const auto& row : rows) {
    out["items"].push_back(to_json(row));
  }
  out["total"] = total;
  out["limit"] = pagination.limit;
  out["offset"] = pagination.offset;
  return out;
}

HttpResponse create_monitor_endpoint(App& app, const HttpRequest& request) {
  const MonitorCreate data = MonitorCreate::from_json(parse_json_body(request));
  MonitorRow row;
  try {
    row = repo::create_monitor(app.db(), data, app.settings());
  } catch (const IntegrityError&) {
    logger.info(std::format("monitor_create_conflict url={}", data.url));
    throw ConflictError(std::format("Monitor with url {} already exists", data.url));
  }
  logger.info(std::format(
      "monitor_created monitor_id={} url={} interval_s={} timeout_s={} threshold={}", row.id,
      row.url, row.check_interval_seconds, row.timeout_seconds, row.failure_threshold));
  return json_response(201, to_json(row).dump());
}

HttpResponse list_monitors_endpoint(App& app, const HttpRequest& request) {
  const Pagination pagination = parse_pagination(request.query_params());
  const auto [items, total] = repo::list_monitors(app.db(), pagination.limit, pagination.offset);
  return json_response(200, page(items, total, pagination).dump());
}

HttpResponse get_monitor_endpoint(App& app, std::int64_t monitor_id) {
  const auto row = repo::get_monitor(app.db(), monitor_id);
  if (!row) {
    throw NotFoundError("Monitor", monitor_id);
  }
  return json_response(200, to_json(*row).dump());
}

HttpResponse update_monitor_endpoint(App& app, std::int64_t monitor_id,
                                     const HttpRequest& request) {
  const MonitorUpdate data = MonitorUpdate::from_json(parse_json_body(request));
  std::optional<MonitorRow> row;
  try {
    row = repo::update_monitor(app.db(), monitor_id, data);
  } catch (const IntegrityError&) {
    throw ConflictError(
        std::format("Monitor with url {} already exists", data.url.value_or("None")));
  }
  if (!row) {
    throw NotFoundError("Monitor", monitor_id);
  }
  logger.info(std::format("monitor_updated monitor_id={} fields={}", monitor_id,
                          join(data.fields_set, ",")));
  return json_response(200, to_json(*row).dump());
}

HttpResponse delete_monitor_endpoint(App& app, std::int64_t monitor_id) {
  if (!repo::delete_monitor(app.db(), monitor_id)) {
    throw NotFoundError("Monitor", monitor_id);
  }
  logger.info(std::format("monitor_deleted monitor_id={}", monitor_id));
  HttpResponse response;
  response.status = 204;
  return response;
}

HttpResponse list_checks_endpoint(App& app, std::int64_t monitor_id, const HttpRequest& request) {
  const Pagination pagination = parse_pagination(request.query_params());
  if (!repo::get_monitor(app.db(), monitor_id)) {
    throw NotFoundError("Monitor", monitor_id);
  }
  const auto [rows, total] =
      repo::list_checks(app.db(), monitor_id, pagination.limit, pagination.offset);
  return json_response(200, page(rows, total, pagination).dump());
}

HttpResponse list_transitions_endpoint(App& app, std::int64_t monitor_id,
                                       const HttpRequest& request) {
  const Pagination pagination = parse_pagination(request.query_params());
  if (!repo::get_monitor(app.db(), monitor_id)) {
    throw NotFoundError("Monitor", monitor_id);
  }
  const auto [rows, total] =
      repo::list_transitions(app.db(), monitor_id, pagination.limit, pagination.offset);
  return json_response(200, page(rows, total, pagination).dump());
}

}  // namespace

Json parse_json_body(const HttpRequest& request) {
  if (request.body.empty()) {
    throw ValidationError({FieldError{"body", "Field required"}});
  }
  try {
    return Json::parse(request.body);
  } catch (const Json::parse_error&) {
    throw ValidationError({FieldError{"body", "JSON decode error"}});
  }
}

std::int64_t path_int(const PathParams& params, const std::string& name) {
  if (const auto value = parse_integer(params.at(name))) {
    return *value;
  }
  throw ValidationError({FieldError{
      "path." + name, "Input should be a valid integer, unable to parse string as an integer"}});
}

void add_monitor_routes(Router& router, App& app) {
  router.add("POST", kPrefix, [&app](const HttpRequest& request, const PathParams&) {
    return create_monitor_endpoint(app, request);
  });
  router.add("GET", kPrefix, [&app](const HttpRequest& request, const PathParams&) {
    return list_monitors_endpoint(app, request);
  });
  router.add("GET", route("/hello-world"), [](const HttpRequest&, const PathParams&) {
    return json_response(200, R"({"message":"hello-world"})");
  });
  router.add("GET", route("/{monitor_id}"), [&app](const HttpRequest&, const PathParams& params) {
    return get_monitor_endpoint(app, path_int(params, "monitor_id"));
  });
  router.add("PATCH", route("/{monitor_id}"),
             [&app](const HttpRequest& request, const PathParams& params) {
               return update_monitor_endpoint(app, path_int(params, "monitor_id"), request);
             });
  router.add("DELETE", route("/{monitor_id}"),
             [&app](const HttpRequest&, const PathParams& params) {
               return delete_monitor_endpoint(app, path_int(params, "monitor_id"));
             });
  router.add("GET", route("/{monitor_id}/checks"),
             [&app](const HttpRequest& request, const PathParams& params) {
               return list_checks_endpoint(app, path_int(params, "monitor_id"), request);
             });
  router.add("GET", route("/{monitor_id}/transitions"),
             [&app](const HttpRequest& request, const PathParams& params) {
               return list_transitions_endpoint(app, path_int(params, "monitor_id"), request);
             });
}

}  // namespace urlmon
