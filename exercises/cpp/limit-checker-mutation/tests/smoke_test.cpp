#include <gtest/gtest.h>

#include "limits.hpp"

using namespace limits;

TEST(Smoke, ValueInRangePasses) {
    EXPECT_EQ(check({"vcc", 3.3, "V"}, {"vcc", 3.0, 3.6, "V"}), Verdict::Pass);
}

TEST(Smoke, ValueOutOfRangeFails) {
    EXPECT_EQ(check({"vcc", 4.0, "V"}, {"vcc", 3.0, 3.6, "V"}), Verdict::Fail);
}

TEST(Smoke, BoardPasses) {
    std::vector<Limit> limits = {{"vcc", 3.0, 3.6, "V"}};
    EXPECT_EQ(check_board({{"vcc", 3.3, "V"}}, limits).verdict, Verdict::Pass);
}
