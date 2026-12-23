#include <gtest/gtest.h>

#include "collect.h"
#include "temp_dir.h"

using namespace nightly_report;

namespace {
const char* kXml = R"(<testsuite name="s"><testcase classname="c" name="t" time="1"/></testsuite>)";
}  // namespace

TEST(Collect, Collect) {
    TempDir tmp;
    tmp.write("bench-01/run-1/r.xml", kXml);
    auto collected = collect(tmp.path().string());
    EXPECT_EQ(collected["bench-01"].first, "run-1");
    EXPECT_EQ(collected["bench-01"].second.size(), 1u);
}
