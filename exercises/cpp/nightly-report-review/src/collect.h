// Find the latest run of every bench and parse it.
#pragma once

#include <map>
#include <optional>
#include <string>
#include <utility>
#include <vector>

#include "junit.h"

namespace nightly_report {

// bench -> (run_id, results of that run)
using Collected = std::map<std::string, std::pair<std::string, std::vector<TestResult>>>;

std::optional<std::string> latest_run(const std::string& bench_dir);

// Returns {bench: (run_id, [TestResult, ...])} for the latest run of each bench.
Collected collect(const std::string& results_dir);

}  // namespace nightly_report
