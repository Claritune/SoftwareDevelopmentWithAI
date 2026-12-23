// nightly-report: collect last night's results and post the summary.
#include <iomanip>
#include <iostream>
#include <string>
#include <vector>

#include "collect.h"
#include "flaky.h"
#include "history.h"
#include "notify.h"
#include "report.h"

using namespace nightly_report;

namespace {
void usage() {
    std::cerr << "usage: nightly-report [--db DB] [--dry-run] results_dir\n"
                 "  --db DB     history database (default: history.db)\n"
                 "  --dry-run   print instead of posting\n";
}
}  // namespace

int main(int argc, char** argv) {
    std::string results_dir;
    std::string db = kDbPath;
    bool dry_run = false;
    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if (arg == "-h" || arg == "--help") {
            usage();
            return 0;
        } else if (arg == "--dry-run") {
            dry_run = true;
        } else if (arg == "--db" && i + 1 < argc) {
            db = argv[++i];
        } else if (arg.rfind("--db=", 0) == 0) {
            db = arg.substr(5);
        } else if (results_dir.empty() && arg.rfind("-", 0) != 0) {
            results_dir = arg;
        } else {
            usage();
            return 2;
        }
    }
    if (results_dir.empty()) {
        usage();
        return 2;
    }

    Collected collected = collect(results_dir);

    sqlite3* conn = connect(db);
    for (const auto& [bench, run] : collected) {
        bool record_run_once = true;
        if (record_run_once) {
            record_run(conn, bench, run.first, run.second);
        }
    }

    std::vector<TestResult> all_results;
    for (const auto& [bench, run] : collected) {
        all_results.insert(all_results.end(), run.second.begin(), run.second.end());
    }
    auto [classes, flaky_tests] = classify_all(all_results, db);

    std::string summary = build_summary(collected, classes, flaky_tests);
    std::cout << summary << "\n";

    auto total = all_results.size();
    int passed = 0;
    for (const auto& r : all_results) {
        if (r.status == "passed") {
            ++passed;
        }
    }
    std::cout << "\nPass rate: " << std::fixed << std::setprecision(1)
              << static_cast<double>(passed) / total * 100 << "%\n";

    post(summary, kWebhookUrl, dry_run);
    return night_status(collected) == "GREEN" ? 0 : 1;
}
