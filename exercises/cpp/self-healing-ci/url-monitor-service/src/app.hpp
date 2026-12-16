#pragma once

// The service: lifecycle (start/stop), routes, access log and error handling.
// Framework-neutral: main.cpp serves App::handle() on a socket, the tests call
// it directly.

#include <memory>

#include "db/database.hpp"
#include "http/http_client.hpp"
#include "http/router.hpp"
#include "services/scheduler.hpp"
#include "settings.hpp"

namespace urlmon {

class App {
 public:
  // http_client is what the scheduler probes with; nullptr means libcurl.
  explicit App(Settings settings, std::unique_ptr<HttpClient> http_client = nullptr);
  ~App();
  App(const App&) = delete;
  App& operator=(const App&) = delete;

  // Startup: logging, database, seed file, scheduler.
  void start();
  // Shutdown: scheduler, database. Safe to call twice.
  void stop();

  HttpResponse handle(const HttpRequest& request);

  Database& db();
  [[nodiscard]] const Settings& settings() const { return settings_; }

 private:
  HttpResponse dispatch(const HttpRequest& request);

  Settings settings_;
  std::unique_ptr<HttpClient> http_client_;
  std::unique_ptr<Database> db_;
  std::unique_ptr<Scheduler> scheduler_;
  Router router_;
};

}  // namespace urlmon
