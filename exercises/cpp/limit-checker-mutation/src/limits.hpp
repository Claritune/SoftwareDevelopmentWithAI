// Limit checker for the end-of-line test station. See SPEC.md.
#pragma once

#include <map>
#include <optional>
#include <string>
#include <tuple>
#include <vector>

namespace limits {

enum class Verdict { Pass, Marginal, Fail, Error, NoLimit };

std::string to_string(Verdict v);

struct Limit {
    std::string name;
    std::optional<double> low;   // std::nullopt: unbounded below
    std::optional<double> high;  // std::nullopt: unbounded above
    std::string unit;
    double guard_band_pct = 5.0;
};

struct Measurement {
    std::string name;
    std::optional<double> value;  // std::nullopt: no reading
    std::string unit;
};

struct BoardResult {
    Verdict verdict;
    std::map<std::string, Verdict> results;
};

// One test run: serial, attempt (from 1), board verdict.
using Run = std::tuple<std::string, int, Verdict>;

struct YieldReport {
    int boards = 0;
    double first_pass_yield = 0.0;
    double final_yield = 0.0;
    std::vector<std::string> rejected;
};

// Convert value between units of the same quantity. std::nullopt if incompatible.
std::optional<double> convert(double value, const std::string& from_unit, const std::string& to_unit);

Verdict check(const Measurement& measurement, const Limit& limit);

BoardResult check_board(const std::vector<Measurement>& measurements, const std::vector<Limit>& limits);

bool should_retest(Verdict verdict, int attempt, int max_attempts = 3);

YieldReport yield_report(const std::vector<Run>& runs);

}  // namespace limits
