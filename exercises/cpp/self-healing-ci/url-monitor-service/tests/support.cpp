#include "support.hpp"

#include <unistd.h>

#include <stdexcept>

#include "db/schema.hpp"
#include "logging.hpp"
#include "repositories/monitors.hpp"
#include "util/text.hpp"

namespace urlmon::testing {

TempDir::TempDir() {
  std::string pattern =
      (std::filesystem::temp_directory_path() / "url-monitor-test-XXXXXX").string();
  if (mkdtemp(pattern.data()) == nullptr) {
    throw std::runtime_error("mkdtemp failed");
  }
  path_ = pattern;
}

TempDir::~TempDir() {
  std::error_code ignored;
  std::filesystem::remove_all(path_, ignored);
}

Settings make_test_settings(const TempDir& dir) {
  Settings settings;
  settings.database_path = (dir.path() / "test.db").string();
  settings.log_file = (dir.path() / "service.log").string();
  settings.seed_file = std::nullopt;
  return settings;
}

std::unique_ptr<MockHttpClient> mock_transport(int status_code) {
  return std::make_unique<MockHttpClient>([status_code](const std::string&) { return status_code; });
}

MonitorRow seed_monitor(Database& db, const Settings& settings, const SeedOptions& options) {
  Json body = {{"url", options.url}};
  if (options.check_interval_seconds) {
    body["check_interval_seconds"] = *options.check_interval_seconds;
  }
  if (options.failure_threshold) {
    body["failure_threshold"] = *options.failure_threshold;
  }
  if (options.enabled) {
    body["enabled"] = *options.enabled;
  }
  const MonitorRow row = repo::create_monitor(db, MonitorCreate::from_json(body, ""), settings);

  std::vector<std::string> updates;
  DbParams values;
  if (options.status) {
    updates.emplace_back("status = ?");
    values.emplace_back(std::string(to_string(*options.status)));
  }
  if (options.consecutive_failures) {
    updates.emplace_back("consecutive_failures = ?");
    values.emplace_back(*options.consecutive_failures);
  }
  if (options.last_checked_at) {
    updates.emplace_back("last_checked_at = ?");
    values.emplace_back(*options.last_checked_at);
  }
  if (updates.empty()) {
    return row;
  }
  values.emplace_back(row.id);
  db.execute("UPDATE monitors SET " + join(updates, ", ") + " WHERE id = ?", values);
  db.commit();
  auto updated = repo::get_monitor(db, row.id);
  if (!updated) {
    throw std::runtime_error("seed_monitor: monitor vanished");
  }
  return *updated;
}

std::int64_t count_transitions(Database& db, std::int64_t monitor_id) {
  return db.query_row("SELECT COUNT(*) FROM transitions WHERE monitor_id = ?", {monitor_id}).get_int(0);
}

std::vector<std::pair<std::string, std::string>> transition_pairs(Database& db,
                                                                  std::int64_t monitor_id) {
  std::vector<std::pair<std::string, std::string>> pairs;
  for (const auto& row : db.query(
           "SELECT from_status, to_status FROM transitions WHERE monitor_id = ? ORDER BY id",
           {monitor_id})) {
    pairs.emplace_back(row.get_text("from_status"), row.get_text("to_status"));
  }
  return pairs;
}

Json TestResponse::json() const { return Json::parse(body); }

TestResponse TestClient::request(const std::string& method, const std::string& target,
                                 const std::string& body,
                                 const std::map<std::string, std::string>& headers) {
  HttpRequest request;
  request.method = method;
  const auto q = target.find('?');
  request.path = target.substr(0, q);
  if (q != std::string::npos) {
    request.query = target.substr(q + 1);
  }
  for (const auto& [name, value] : headers) {
    request.headers[to_lower(name)] = value;
  }
  if (!body.empty()) {
    request.headers["content-type"] = "application/json";
  }
  request.body = body;

  const HttpResponse response = app_.handle(request);
  return TestResponse{response.status, response.headers, response.body};
}

TestResponse TestClient::get(const std::string& target,
                             const std::map<std::string, std::string>& headers) {
  return request("GET", target, "", headers);
}

TestResponse TestClient::post(const std::string& target, const Json& body) {
  return request("POST", target, body.dump());
}

TestResponse TestClient::patch(const std::string& target, const Json& body) {
  return request("PATCH", target, body.dump());
}

TestResponse TestClient::del(const std::string& target) { return request("DELETE", target, ""); }

void DbTest::SetUp() {
  settings_ = make_test_settings(tmp_);
  db_ = std::make_unique<Database>(settings_.database_path);
  init_schema(*db_);
}

void ApiTest::SetUp() {
  DbTest::SetUp();
  app_ = std::make_unique<App>(settings_);
  app_->start();
  client_ = std::make_unique<TestClient>(*app_);
}

void ApiTest::TearDown() {
  client_.reset();
  if (app_) {
    app_->stop();
    app_.reset();
  }
  shutdown_logging();
}

}  // namespace urlmon::testing
