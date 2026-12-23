// Parse JUnit XML result files.
#pragma once

#include <string>
#include <vector>

namespace nightly_report {

struct TestResult {
    std::string bench;
    std::string suite;
    std::string name;
    std::string status;
    double duration = 0.0;
    std::string message;

    std::string test_id() const { return suite + "::" + name; }
};

std::vector<TestResult> parse_file(const std::string& path, const std::string& bench);

}  // namespace nightly_report
