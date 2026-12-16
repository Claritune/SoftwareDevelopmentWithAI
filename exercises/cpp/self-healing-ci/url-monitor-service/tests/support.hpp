#pragma once

// Shared test fixtures and helpers.
//
//   DbTest   a temporary directory, test Settings and db_ (a database
//            connection of its own, like the API and the scheduler would have).
//   ApiTest  DbTest plus a started App (app_) and a TestClient (client_) that
//            calls App::handle() directly, without sockets.

#include <gtest/gtest.h>

#include <cstdint>
#include <filesystem>
#include <functional>
#include <map>
#include <memory>
#include <optional>
#include <string>
#include <utility>
#include <vector>

#include "app.hpp"
#include "db/database.hpp"
#include "http/http_client.hpp"
#include "models/monitors.hpp"
#include "settings.hpp"

namespace urlmon::testing {

class TempDir {
 public:
  TempDir();
  ~TempDir();
  TempDir(const TempDir&) = delete;
  TempDir& operator=(const TempDir&) = delete;

  [[nodiscard]] const std::filesystem::path& path() const { return path_; }

 private:
  std::filesystem::path path_;
};

// database_path and log_file inside dir, no seed file, other values default.
Settings make_test_settings(const TempDir& dir);

// HttpClient whose answers come from a function instead of the network.
// The handler returns a status code or throws a RequestError subclass.
class MockHttpClient : public HttpClient {
 public:
  using Handler = std::function<int(const std::string& url)>;
  explicit MockHttpClient(Handler handler) : handler_(std::move(handler)) {}
  int get(const std::string& url, double /*timeout_seconds*/) override { return handler_(url); }

 private:
  Handler handler_;
};

// A client that answers every request with status_code.
std::unique_ptr<MockHttpClient> mock_transport(int status_code);

struct SeedOptions {
  std::string url = "https://example.com";
  std::optional<MonitorStatus> status;
  std::optional<std::int64_t> consecutive_failures;
  std::optional<std::string> last_checked_at;
  std::optional<std::int64_t> check_interval_seconds;
  std::optional<std::int64_t> failure_threshold;
  std::optional<bool> enabled;
};

// Creates a monitor through the repository, then forces the runtime fields
// (status, consecutive_failures, last_checked_at) that are set.
MonitorRow seed_monitor(Database& db, const Settings& settings, const SeedOptions& options = {});

std::int64_t count_transitions(Database& db, std::int64_t monitor_id);
std::vector<std::pair<std::string, std::string>> transition_pairs(Database& db,
                                                                  std::int64_t monitor_id);

struct TestResponse {
  int status = 0;
  std::map<std::string, std::string> headers;
  std::string body;

  [[nodiscard]] Json json() const;
};

class TestClient {
 public:
  explicit TestClient(App& app) : app_(app) {}

  TestResponse get(const std::string& target,
                   const std::map<std::string, std::string>& headers = {});
  TestResponse post(const std::string& target, const Json& body);
  TestResponse patch(const std::string& target, const Json& body);
  TestResponse del(const std::string& target);
  TestResponse request(const std::string& method, const std::string& target,
                       const std::string& body,
                       const std::map<std::string, std::string>& headers = {});

 private:
  App& app_;
};

class DbTest : public ::testing::Test {
 protected:
  void SetUp() override;

  TempDir tmp_;
  Settings settings_;
  std::unique_ptr<Database> db_;
};

class ApiTest : public DbTest {
 protected:
  void SetUp() override;
  void TearDown() override;

  std::unique_ptr<App> app_;
  std::unique_ptr<TestClient> client_;
};

}  // namespace urlmon::testing
