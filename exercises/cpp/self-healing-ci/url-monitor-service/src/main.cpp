// Runs the service: ./build/url-monitor
//
// Configuration comes from the environment (see settings.hpp and README.md).
// SIGINT or SIGTERM stops the service gracefully: the server stops accepting
// requests, the scheduler finishes its current cycle, the database is closed.

#include <csignal>
#include <format>
#include <iostream>
#include <thread>

#include <pthread.h>
#include <unistd.h>

#include "app.hpp"
#include "http/server.hpp"
#include "logging.hpp"
#include "settings.hpp"

namespace {

constexpr urlmon::Logger logger("app.main");

}  // namespace

int main() {
  using namespace urlmon;

  Settings settings;
  try {
    settings = Settings::from_env();
  } catch (const std::exception& error) {
    std::cerr << "invalid configuration: " << error.what() << '\n';
    return 2;
  }
  configure_logging(settings.log_level, settings.log_file);

  // Every thread started from here on inherits this mask; only signal_thread
  // receives SIGINT/SIGTERM, through sigwait(). A shell starts background jobs
  // with SIGINT ignored, and an ignored signal never reaches sigwait(), so the
  // default dispositions are restored first.
  std::signal(SIGINT, SIG_DFL);
  std::signal(SIGTERM, SIG_DFL);
  sigset_t signals;
  sigemptyset(&signals);
  sigaddset(&signals, SIGINT);
  sigaddset(&signals, SIGTERM);
  pthread_sigmask(SIG_BLOCK, &signals, nullptr);

  App app(settings);
  try {
    app.start();
  } catch (const std::exception& error) {
    logger.exception("service_start_failed", error);
    app.stop();
    shutdown_logging();
    return 3;
  }

  HttpServer server([&app](const HttpRequest& request) { return app.handle(request); });

  std::thread signal_thread([&signals, &server] {
    int signal_number = 0;
    sigwait(&signals, &signal_number);
    logger.info(std::format("shutdown_requested signal={}",
                            signal_number == SIGINT ? "SIGINT" : "SIGTERM"));
    server.stop();
  });

  int exit_code = 0;
  if (server.bind(settings.host, settings.port)) {
    logger.info(std::format("server_listening host={} port={}", settings.host, settings.port));
    server.serve();
  } else {
    logger.error(std::format("server_bind_failed host={} port={}", settings.host, settings.port));
    exit_code = 1;
    kill(getpid(), SIGTERM);  // releases signal_thread
  }

  signal_thread.join();
  app.stop();
  shutdown_logging();
  return exit_code;
}
