// Limit checker for the end-of-line test station. See SPEC.md.
#include "limits.hpp"

#include <algorithm>
#include <cmath>
#include <utility>

namespace limits {

namespace {

// Worst first. Used to pick the board verdict.
const Verdict kSeverity[] = {Verdict::Fail, Verdict::Error, Verdict::Marginal, Verdict::Pass};

struct Scale {
    std::string base;
    double factor;
};

const std::map<std::string, Scale> kScale = {
    {"V", {"V", 1.0}}, {"mV", {"V", 0.001}}, {"A", {"A", 1.0}}, {"mA", {"A", 0.001}}, {"C", {"C", 1.0}},
};

bool is_good(Verdict v) { return v == Verdict::Pass || v == Verdict::Marginal; }

double percent(int part, int whole) {
    if (whole == 0) {
        return 0.0;
    }
    return std::round(1000.0 * part / whole) / 10.0;
}

}  // namespace

std::string to_string(Verdict v) {
    switch (v) {
        case Verdict::Pass: return "PASS";
        case Verdict::Marginal: return "MARGINAL";
        case Verdict::Fail: return "FAIL";
        case Verdict::Error: return "ERROR";
        case Verdict::NoLimit: return "NO_LIMIT";
    }
    return "?";
}

std::optional<double> convert(double value, const std::string& from_unit, const std::string& to_unit) {
    if (from_unit == to_unit) {
        return value;
    }
    auto from = kScale.find(from_unit);
    auto to = kScale.find(to_unit);
    if (from == kScale.end() || to == kScale.end()) {
        return std::nullopt;
    }
    if (from->second.base != to->second.base) {
        return std::nullopt;
    }
    return value * from->second.factor / to->second.factor;
}

Verdict check(const Measurement& measurement, const Limit& limit) {
    if (!measurement.value || std::isnan(*measurement.value)) {
        return Verdict::Error;
    }

    auto converted = convert(*measurement.value, measurement.unit, limit.unit);
    if (!converted) {
        return Verdict::Error;
    }
    double value = *converted;

    if (limit.low && value < *limit.low) {
        return Verdict::Fail;
    }
    if (limit.high && value > *limit.high) {
        return Verdict::Fail;
    }

    if (limit.low && limit.high) {
        double band = (*limit.high - *limit.low) * limit.guard_band_pct / 100;
        if (value < *limit.low + band || value > *limit.high - band) {
            return Verdict::Marginal;
        }
    }

    return Verdict::Pass;
}

BoardResult check_board(const std::vector<Measurement>& measurements, const std::vector<Limit>& limits) {
    if (measurements.empty()) {
        return BoardResult{Verdict::Error, {}};
    }

    std::map<std::string, Limit> by_name;
    for (const auto& limit : limits) {
        by_name.insert_or_assign(limit.name, limit);
    }

    std::map<std::string, Verdict> results;
    for (const auto& m : measurements) {
        auto it = by_name.find(m.name);
        results[m.name] = it != by_name.end() ? check(m, it->second) : Verdict::NoLimit;
    }

    std::vector<Verdict> verdicts;
    for (const auto& [name, result] : results) {
        if (result != Verdict::NoLimit) {
            verdicts.push_back(result);
        }
    }
    for (const auto& [name, limit] : by_name) {
        if (results.count(name) == 0) {
            verdicts.push_back(Verdict::Error);
            break;
        }
    }

    for (Verdict level : kSeverity) {
        if (std::find(verdicts.begin(), verdicts.end(), level) != verdicts.end()) {
            return BoardResult{level, results};
        }
    }
    return BoardResult{Verdict::Pass, results};
}

bool should_retest(Verdict verdict, int attempt, int max_attempts) {
    return (verdict == Verdict::Fail || verdict == Verdict::Error) && attempt < max_attempts;
}

YieldReport yield_report(const std::vector<Run>& runs) {
    std::map<std::string, Verdict> first;
    std::map<std::string, std::pair<int, Verdict>> last;
    for (const auto& [serial, attempt, verdict] : runs) {
        if (attempt == 1) {
            first[serial] = verdict;
        }
        auto it = last.find(serial);
        if (it == last.end() || attempt > it->second.first) {
            last[serial] = {attempt, verdict};
        }
    }

    YieldReport report;
    report.boards = static_cast<int>(last.size());

    int first_pass = 0;
    for (const auto& [serial, verdict] : first) {
        if (is_good(verdict)) {
            ++first_pass;
        }
    }
    int final_good = 0;
    for (const auto& [serial, entry] : last) {
        if (is_good(entry.second)) {
            ++final_good;
        } else {
            report.rejected.push_back(serial);  // std::map iterates in sorted order
        }
    }

    report.first_pass_yield = percent(first_pass, report.boards);
    report.final_yield = percent(final_good, report.boards);
    return report;
}

}  // namespace limits
