#include <gtest/gtest.h>

#include <string>

#include "report.h"

using namespace nightly_report;

namespace {
TestResult r(const std::string& status, const std::string& name = "t") {
    return TestResult{"bench-01", "suite", name, status, 1.0};
}
}  // namespace

TEST(Report, PassRateIgnoresSkipped) {
    EXPECT_DOUBLE_EQ(pass_rate({r("passed"), r("failed"), r("skipped")}), 50.0);
}

TEST(Report, StatusRedOnFailure) {
    Collected collected{{"bench-01", {"run-1", {r("failed")}}}};
    EXPECT_EQ(night_status(collected), "RED");
}

TEST(Report, StatusGreen) {
    Collected collected{{"bench-01", {"run-1", {r("passed")}}}};
    EXPECT_EQ(night_status(collected), "GREEN");
}

TEST(Report, BuildSummary) {
    std::string summary = build_summary({}, {}, {});
    EXPECT_FALSE(summary.empty());
}
