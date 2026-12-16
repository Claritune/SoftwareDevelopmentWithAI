#include <format>

#include "support.hpp"

namespace urlmon::testing {
namespace {

constexpr int kTotal = 7;

struct PageCase {
  int limit;
  int offset;
};

const PageCase kCases[] = {
    {1, 0}, {2, 0}, {3, 1}, {5, 5}, {7, 0}, {10, 3}, {2, 6}, {3, 3}, {4, 2}, {1, 6}, {50, 0}, {6, 1},
};

std::string case_name(const ::testing::TestParamInfo<PageCase>& info) {
  return std::format("limit{}_offset{}", info.param.limit, info.param.offset);
}

class ListMonitorsPageTest : public ApiTest, public ::testing::WithParamInterface<PageCase> {
 protected:
  void SetUp() override {
    ApiTest::SetUp();
    for (int i = 0; i < kTotal; ++i) {
      const auto resp = client_->post("/api/v1/monitors",
                                      {{"url", std::format("https://svc-{}.example.com", i)}});
      ASSERT_EQ(resp.status, 201);
      seeded_ids_.push_back(resp.json()["id"].get<std::int64_t>());
    }
  }

  std::vector<std::int64_t> seeded_ids_;
};

TEST_P(ListMonitorsPageTest, ReturnsTheRequestedSlice) {
  const auto [limit, offset] = GetParam();
  const auto resp = client_->get(std::format("/api/v1/monitors?limit={}&offset={}", limit, offset));
  ASSERT_EQ(resp.status, 200);
  const Json data = resp.json();
  EXPECT_EQ(data["total"], kTotal);
  EXPECT_EQ(data["limit"], limit);
  EXPECT_EQ(data["offset"], offset);

  std::vector<std::int64_t> ids;
  for (const auto& item : data["items"]) {
    ids.push_back(item["id"].get<std::int64_t>());
  }
  const auto begin = seeded_ids_.begin() + std::min(offset, kTotal);
  const auto end = seeded_ids_.begin() + std::min(offset + limit, kTotal);
  EXPECT_EQ(ids, std::vector<std::int64_t>(begin, end));
}

INSTANTIATE_TEST_SUITE_P(Pagination, ListMonitorsPageTest, ::testing::ValuesIn(kCases), case_name);

class BadPaginationTest : public ApiTest, public ::testing::WithParamInterface<PageCase> {};

TEST_P(BadPaginationTest, IsRejected) {
  const auto [limit, offset] = GetParam();
  const auto resp = client_->get(std::format("/api/v1/monitors?limit={}&offset={}", limit, offset));
  ASSERT_EQ(resp.status, 422);
  EXPECT_EQ(resp.json()["error"], "VALIDATION_ERROR");
}

INSTANTIATE_TEST_SUITE_P(Pagination, BadPaginationTest,
                         ::testing::Values(PageCase{0, 0}, PageCase{201, 0}, PageCase{10, -1}),
                         [](const ::testing::TestParamInfo<PageCase>& info) {
                           return std::format("limit{}_offset{}", info.param.limit,
                                              info.param.offset < 0 ? "Minus1"
                                                                    : std::to_string(info.param.offset));
                         });

}  // namespace
}  // namespace urlmon::testing
