#include "collect.h"

#include <algorithm>
#include <filesystem>

namespace fs = std::filesystem;

namespace nightly_report {

std::optional<std::string> latest_run(const std::string& bench_dir) {
    std::vector<std::string> runs;
    for (const auto& entry : fs::directory_iterator(bench_dir)) {
        std::string name = entry.path().filename().string();
        if (name.rfind("run-", 0) == 0) {
            runs.push_back(name);
        }
    }
    if (runs.empty()) {
        return std::nullopt;
    }
    std::sort(runs.begin(), runs.end());
    return runs.back();
}

Collected collect(const std::string& results_dir) {
    Collected collected;
    for (const auto& entry : fs::directory_iterator(results_dir)) {
        if (!entry.is_directory()) {
            continue;
        }
        std::string bench = entry.path().filename().string();
        auto run_id = latest_run(entry.path().string());
        if (!run_id) {
            continue;
        }
        fs::path run_dir = entry.path() / *run_id;
        std::vector<TestResult> results;
        for (const auto& file : fs::directory_iterator(run_dir)) {
            if (file.path().extension() == ".xml") {
                auto parsed = parse_file(file.path().string(), bench);
                results.insert(results.end(), parsed.begin(), parsed.end());
            }
        }
        collected[bench] = {*run_id, results};
    }
    return collected;
}

}  // namespace nightly_report
