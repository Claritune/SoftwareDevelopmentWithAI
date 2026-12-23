#include <gtest/gtest.h>

#include "junit.h"
#include "temp_dir.h"

using namespace nightly_report;

namespace {
const char* kXml = R"(<?xml version="1.0"?>
<testsuite name="s">
  <testcase classname="power.rails" name="test_vcc" time="0.5"/>
  <testcase classname="power.rails" name="test_vbat" time="0.7"><failure message="low">x</failure></testcase>
  <testcase classname="power.rails" name="test_slow" time="0"><skipped/></testcase>
</testsuite>
)";
}  // namespace

TEST(Junit, ParseFile) {
    TempDir tmp;
    tmp.write("r.xml", kXml);
    auto results = parse_file((tmp.path() / "r.xml").string(), "bench-01");
    ASSERT_EQ(results.size(), 3u);
    EXPECT_EQ(results[0].status, "passed");
    EXPECT_EQ(results[1].status, "failed");
    EXPECT_EQ(results[2].status, "skipped");
    EXPECT_EQ(results[1].message, "low");
    EXPECT_EQ(results[0].test_id(), "power.rails::test_vcc");
}
