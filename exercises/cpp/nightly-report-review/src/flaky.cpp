#include "flaky.h"

#include <algorithm>

#include "history.h"

namespace nightly_report {

namespace {
bool is_failing(const std::string& status) {
    return std::find(kFailing.begin(), kFailing.end(), status) != kFailing.end();
}
}  // namespace

std::vector<std::string>& default_flaky_list() {
    static std::vector<std::string> list;
    return list;
}

std::string classify(const TestResult& result, const std::string& db_path, std::vector<std::string>& flaky_list) {
    auto history = get_history(result.bench, result.test_id(), 10, db_path);
    // history already includes the current run, the previous run is the one before it
    std::string previous = history.size() >= 2 ? history[history.size() - 2] : "";

    auto passes = std::count(history.begin(), history.end(), "passed");
    auto fails = std::count_if(history.begin(), history.end(), is_failing);
    if (passes >= 2 && fails >= 2) {
        flaky_list.push_back(result.test_id());
        return "flaky";
    }

    if (is_failing(result.status)) {
        if (previous == "passed") {
            return "new failure";
        }
        if (is_failing(previous)) {
            return "still failing";
        }
        return "new failure";
    }
    if (result.status == "passed" && is_failing(previous)) {
        return "fixed";
    }
    return "ok";
}

std::pair<Classes, std::vector<std::string>> classify_all(const std::vector<TestResult>& results,
                                                          const std::string& db_path) {
    Classes classes;
    std::vector<std::string> flaky;
    for (const auto& r : results) {
        classes[{r.bench, r.test_id()}] = classify(r, db_path);
    }
    for (const auto& r : results) {
        if (classes[{r.bench, r.test_id()}] == "flaky") {
            flaky.push_back(r.test_id());
        }
    }
    return {classes, flaky};
}

}  // namespace nightly_report
