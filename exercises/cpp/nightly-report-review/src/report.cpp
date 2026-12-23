#include "report.h"

#include <cmath>
#include <cstdio>
#include <set>

namespace nightly_report {

namespace {
std::string one_decimal(double value) {
    char buf[32];
    std::snprintf(buf, sizeof buf, "%.1f", value);
    return buf;
}
}  // namespace

double pass_rate(const std::vector<TestResult>& results) {
    std::vector<TestResult> counted;
    for (const auto& r : results) {
        if (r.status != "skipped") {
            counted.push_back(r);
        }
    }
    if (counted.empty()) {
        return 0.0;
    }
    int passed = 0;
    for (const auto& r : counted) {
        if (r.status == "passed") {
            ++passed;
        }
    }
    return std::round(1000.0 * passed / counted.size()) / 10.0;
}

std::string night_status(const Collected& collected) {
    for (const auto& [bench, run] : collected) {
        for (const auto& r : run.second) {
            if (r.status == "failed") {
                return "RED";
            }
        }
    }
    return "GREEN";
}

std::string build_summary(const Collected& collected, const Classes& classes, const std::vector<std::string>& flaky) {
    std::vector<TestResult> all_results;
    for (const auto& [bench, run] : collected) {
        all_results.insert(all_results.end(), run.second.begin(), run.second.end());
    }
    std::string status = night_status(collected);

    std::string out = "Nightly regression: " + status + "\n\n";
    out += "Benches: " + std::to_string(collected.size()) + ", tests: " + std::to_string(all_results.size()) +
           ", pass rate: " + one_decimal(pass_rate(all_results)) + "%\n\n";

    for (const auto& [bench, run] : collected) {
        const auto& [run_id, results] = run;
        std::vector<TestResult> failed;
        for (const auto& r : results) {
            if (r.status == "failed" || r.status == "error") {
                failed.push_back(r);
            }
        }
        out += bench + " (" + run_id + "): " + std::to_string(results.size()) + " tests, " +
               std::to_string(failed.size()) + " failing\n";
        for (const auto& r : failed) {
            auto it = classes.find({bench, r.test_id()});
            std::string label = it != classes.end() ? it->second : "";
            out += "  " + label + ": " + r.test_id() + " - " + r.message + "\n";
        }
    }

    if (!flaky.empty()) {
        out += "\nFlaky:\n";
        for (const auto& test_id : std::set<std::string>(flaky.begin(), flaky.end())) {
            out += "  " + test_id + "\n";
        }
    }

    if (!out.empty() && out.back() == '\n') {
        out.pop_back();
    }
    return out;
}

}  // namespace nightly_report
