#include <gtest/gtest.h>

#include <string>
#include <vector>

#include "flaky.h"
#include "history.h"
#include "temp_dir.h"

using namespace nightly_report;

namespace {
TestResult r(const std::string& status) { return TestResult{"bench-01", "suite", "test_x", status, 1.0}; }

// Records one run per status, run-1 first, so the last status is the current run.
std::string seed_history(const TempDir& tmp, const std::vector<std::string>& statuses) {
    std::string db = (tmp.path() / "history.db").string();
    sqlite3* conn = connect(db);
    for (size_t i = 0; i < statuses.size(); ++i) {
        record_run(conn, "bench-01", "run-" + std::to_string(i + 1), {r(statuses[i])});
    }
    sqlite3_close(conn);
    return db;
}
}  // namespace

TEST(Flaky, NewFailure) {
    TempDir tmp;
    auto db = seed_history(tmp, {"passed", "passed", "failed"});
    EXPECT_EQ(classify(r("failed"), db), "new failure");
}

TEST(Flaky, Fixed) {
    TempDir tmp;
    auto db = seed_history(tmp, {"failed", "passed"});
    EXPECT_EQ(classify(r("passed"), db), "fixed");
}

TEST(Flaky, Flaky) {
    TempDir tmp;
    auto db = seed_history(tmp, {"passed", "failed", "passed", "failed"});
    EXPECT_EQ(classify(r("failed"), db), "flaky");
}
