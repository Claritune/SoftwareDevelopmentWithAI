#include "history.h"

#include <algorithm>

namespace nightly_report {

sqlite3* connect(const std::string& path) {
    sqlite3* conn = nullptr;
    sqlite3_open(path.c_str(), &conn);
    sqlite3_exec(conn,
                 "CREATE TABLE IF NOT EXISTS results ("
                 " bench TEXT, run_id TEXT, test_id TEXT, status TEXT, duration REAL)",
                 nullptr, nullptr, nullptr);
    return conn;
}

void record_run(sqlite3* conn, const std::string& bench, const std::string& run_id,
                const std::vector<TestResult>& results) {
    for (const auto& r : results) {
        std::string sql = "INSERT INTO results VALUES ('" + bench + "', '" + run_id + "', '" +
                          r.test_id() + "', '" + r.status + "', " + std::to_string(r.duration) + ")";
        sqlite3_exec(conn, sql.c_str(), nullptr, nullptr, nullptr);
    }
}

std::vector<std::string> get_history(const std::string& bench, const std::string& test_id, int limit,
                                     const std::string& path) {
    sqlite3* conn = nullptr;
    sqlite3_open(path.c_str(), &conn);
    std::string sql = "SELECT status FROM results WHERE bench = '" + bench + "' AND test_id = '" + test_id +
                      "' ORDER BY CAST(SUBSTR(run_id, 5) AS INTEGER) DESC LIMIT " + std::to_string(limit);
    std::vector<std::string> rows;
    sqlite3_exec(
        conn, sql.c_str(),
        [](void* out, int, char** values, char**) {
            static_cast<std::vector<std::string>*>(out)->push_back(values[0]);
            return 0;
        },
        &rows, nullptr);
    std::reverse(rows.begin(), rows.end());
    return rows;
}

}  // namespace nightly_report
