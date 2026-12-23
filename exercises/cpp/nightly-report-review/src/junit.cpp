#include "junit.h"

#include <tinyxml2.h>

namespace nightly_report {

std::vector<TestResult> parse_file(const std::string& path, const std::string& bench) {
    tinyxml2::XMLDocument doc;
    if (doc.LoadFile(path.c_str()) != tinyxml2::XML_SUCCESS) {
        return {};
    }

    tinyxml2::XMLElement* root = doc.RootElement();
    std::vector<tinyxml2::XMLElement*> suites;
    if (std::string(root->Name()) == "testsuite") {
        suites.push_back(root);
    } else {
        for (auto* s = root->FirstChildElement("testsuite"); s; s = s->NextSiblingElement("testsuite")) {
            suites.push_back(s);
        }
    }

    std::vector<TestResult> results;
    for (auto* suite : suites) {
        std::string suite_name = suite->Attribute("name") ? suite->Attribute("name") : "";
        for (auto* tc = suite->FirstChildElement("testcase"); tc; tc = tc->NextSiblingElement("testcase")) {
            std::string status = "passed";
            std::string message;
            if (auto* failure = tc->FirstChildElement("failure")) {
                status = "failed";
                message = failure->Attribute("message") ? failure->Attribute("message") : "";
            } else if (tc->FirstChildElement("skipped")) {
                status = "skipped";
            }
            const char* classname = tc->Attribute("classname");
            results.push_back(TestResult{
                bench,
                classname ? classname : suite_name,
                tc->Attribute("name"),
                status,
                tc->DoubleAttribute("time", 0.0),
                message,
            });
        }
    }
    return results;
}

}  // namespace nightly_report
