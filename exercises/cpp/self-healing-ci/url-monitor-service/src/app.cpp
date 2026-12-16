#include "app.hpp"

#include <chrono>
#include <format>
#include <stdexcept>

#include "db/schema.hpp"
#include "errors.hpp"
#include "logging.hpp"
#include "models/common.hpp"
#include "routes/routes.hpp"
#include "seed.hpp"
#include "util/text.hpp"

namespace urlmon {
namespace {

constexpr Logger logger("app.main");
constexpr Logger access_logger("app.access");

std::string or_none(const std::optional<std::string>& value) {
  return value ? *value : std::string("None");
}

}  // namespace

App::App(Settings settings, std::unique_ptr<HttpClient> http_client)
    : settings_(std::move(settings)), http_client_(std::move(http_client)) {
  add_health_routes(router_, *this);
  add_monitor_routes(router_, *this);
  add_status_routes(router_, *this);
}

App::~App() { stop(); }

Database& App::db() {
  if (!db_) {
    throw std::logic_error("App::db() called before start()");
  }
  return *db_;
}

void App::start() {
  configure_logging(settings_.log_level, settings_.log_file);
  logger.info(std::format(
      "service_starting database={} tick_s={} default_interval_s={} default_timeout_s={} "
      "default_threshold={} seed_file={} log_file={}",
      settings_.database_path, settings_.coordinator_tick_seconds,
      settings_.default_check_interval_seconds, settings_.default_timeout_seconds,
      settings_.default_failure_threshold, or_none(settings_.seed_file),
      or_none(settings_.log_file)));

  db_ = std::make_unique<Database>(settings_.database_path);
  init_schema(*db_);
  if (settings_.seed_file && !settings_.seed_file->empty()) {
    load_seed_file(*db_, *settings_.seed_file, settings_);
  }
  if (!http_client_) {
    http_client_ = std::make_unique<CurlHttpClient>();
  }
  scheduler_ = std::make_unique<Scheduler>(*db_, *http_client_, settings_);
  scheduler_->start();
  logger.info("service_started");
}

void App::stop() {
  if (!db_) {
    return;
  }
  logger.info("service_stopping");
  if (scheduler_) {
    scheduler_->stop();
    scheduler_.reset();
  }
  db_.reset();
  logger.info("service_stopped");
}

HttpResponse App::dispatch(const HttpRequest& request) {
  try {
    return router_.dispatch(request);
  } catch (const AppError& error) {
    OrderedJson body;
    body["error"] = error.code();
    body["message"] = error.what();
    return json_response(error.status(), body.dump());
  } catch (const ValidationError& error) {
    logger.info(
        std::format("validation_error path={} detail={}", request.path, repr(std::string_view(error.what()))));
    OrderedJson body;
    body["error"] = "VALIDATION_ERROR";
    body["message"] = error.what();
    return json_response(422, body.dump());
  }
}

HttpResponse App::handle(const HttpRequest& request) {
  std::string request_id = request.header("x-request-id").value_or("");
  if (request_id.empty()) {
    request_id = random_hex(12);
  }
  const auto start = std::chrono::steady_clock::now();
  const auto duration_ms = [&start] {
    return std::chrono::duration_cast<std::chrono::milliseconds>(
               std::chrono::steady_clock::now() - start)
        .count();
  };

  HttpResponse response;
  try {
    response = dispatch(request);
  } catch (const std::exception error) {
    access_logger.exception(
        std::format("request_failed method={} path={} duration_ms={} request_id={}",
                    request.method, request.path, duration_ms(), request_id),
        error);
    response.status = 500;
    response.body = "Internal Server Error";
    response.headers["content-type"] = "text/plain; charset=utf-8";
    return response;
  }

  access_logger.log(
      response.status >= 500 ? LogLevel::Warning : LogLevel::Info,
      std::format("request method={} path={} query={} status={} duration_ms={} request_id={}",
                  request.method, request.path, repr(request.query), response.status,
                  duration_ms(), request_id));
  response.headers["x-request-id"] = request_id;
  return response;
}

}  // namespace urlmon
