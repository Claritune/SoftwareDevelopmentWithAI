#include "notify.h"

#include <cstdlib>
#include <iostream>

namespace nightly_report {

namespace {
std::string json_escape(const std::string& s) {
    std::string out;
    for (char c : s) {
        switch (c) {
            case '"': out += "\\\""; break;
            case '\\': out += "\\\\"; break;
            case '\n': out += "\\n"; break;
            default: out += c;
        }
    }
    return out;
}
}  // namespace

int post(const std::string& summary, const std::string& url, bool dry_run) {
    std::string payload = "{\"text\": \"" + json_escape(summary) + "\"}";
    std::string cmd = "curl -s -X POST -H 'Content-Type: application/json' -d '" + payload + "' " + url;
    if (dry_run) {
        std::cout << cmd << "\n";
        return 0;
    }
    return std::system(cmd.c_str());
}

}  // namespace nightly_report
