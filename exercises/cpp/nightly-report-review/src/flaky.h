// Classify each test by comparing with its history.
#pragma once

#include <map>
#include <string>
#include <utility>
#include <vector>

#include "junit.h"

namespace nightly_report {

inline const std::vector<std::string> kFailing = {"failed", "error"};

// (bench, test_id) -> classification
using Classes = std::map<std::pair<std::string, std::string>, std::string>;

std::vector<std::string>& default_flaky_list();

// Returns the classification of one result: new failure, still failing, fixed, flaky or ok.
// Flaky tests are also appended to flaky_list so the report can list them.
std::string classify(const TestResult& result, const std::string& db_path,
                     std::vector<std::string>& flaky_list = default_flaky_list());

std::pair<Classes, std::vector<std::string>> classify_all(const std::vector<TestResult>& results,
                                                          const std::string& db_path);

}  // namespace nightly_report
