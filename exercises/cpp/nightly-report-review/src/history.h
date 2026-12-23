// SQLite history of test results, one row per test per run.
#pragma once

#include <sqlite3.h>

#include <string>
#include <vector>

#include "junit.h"

namespace nightly_report {

inline const std::string kDbPath = "history.db";

sqlite3* connect(const std::string& path = kDbPath);

void record_run(sqlite3* conn, const std::string& bench, const std::string& run_id,
                const std::vector<TestResult>& results);

// Statuses of one test on one bench, oldest first, at most `limit` runs.
std::vector<std::string> get_history(const std::string& bench, const std::string& test_id,
                                     int limit = 10, const std::string& path = kDbPath);

}  // namespace nightly_report
