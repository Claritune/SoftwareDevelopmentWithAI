// Build the morning summary.
#pragma once

#include <string>
#include <vector>

#include "collect.h"
#include "flaky.h"

namespace nightly_report {

double pass_rate(const std::vector<TestResult>& results);

std::string night_status(const Collected& collected);

std::string build_summary(const Collected& collected, const Classes& classes, const std::vector<std::string>& flaky);

}  // namespace nightly_report
