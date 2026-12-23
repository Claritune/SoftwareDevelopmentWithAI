// Unit tests for stats accumulation and state-file round-trip. Pure logic:
// CheckResult values are constructed directly, serialization uses a temp file.

#include <gtest/gtest.h>

#include <cstdio>
#include <string>

#include "state.hpp"
#include "stats.hpp"

namespace {

CheckResult http(long status) {
  CheckResult r;
  r.http_status = status;
  return r;
}

CheckResult curl_fail(int code) {
  CheckResult r;
  r.curl_code = code;
  r.curl_error_name = curl_error_key(code);
  return r;
}

void apply(UrlStats& s, const CheckResult& r) { record(s, r, classify(r)); }

// 200, 200, 503, timeout.
UrlStats sample_stats() {
  UrlStats s;
  apply(s, http(200));
  apply(s, http(200));
  apply(s, http(503));
  apply(s, curl_fail(28));  // CURLE_OPERATION_TIMEDOUT
  return s;
}

const char* kPath = "test_stats_roundtrip.state.json";

}  // namespace

TEST(Stats, AccumulatesCountsByStatusAndCurlError) {
  const UrlStats s = sample_stats();

  EXPECT_EQ(s.total_checks, 4);
  EXPECT_EQ(s.up_checks, 2);
  EXPECT_EQ(s.down_checks, 2);
  EXPECT_EQ(s.http_status.at(200), 2);
  EXPECT_EQ(s.http_status.at(503), 1);
  EXPECT_EQ(s.http_status.size(), 2u);
  EXPECT_EQ(s.curl_error.at("operation_timedout"), 1);
  EXPECT_EQ(s.curl_error.size(), 1u);
}

TEST(Stats, FormatShowsCountsAndUptime) {
  const std::string block = format_stats("https://example.com", sample_stats());

  EXPECT_NE(block.find("checks=4"), std::string::npos);
  EXPECT_NE(block.find("uptime=50.0%"), std::string::npos);
  EXPECT_NE(block.find("200: 2"), std::string::npos);
  EXPECT_NE(block.find("503: 1"), std::string::npos);
  EXPECT_NE(block.find("operation_timedout: 1"), std::string::npos);
}

TEST(State, SaveThenLoadRoundTrips) {
  StateStore store;
  UrlState st;
  st.status = Status::Down;
  st.last_checked = "2026-07-14T10:00:00Z";
  st.stats = sample_stats();
  store.urls["https://example.com"] = st;

  ASSERT_TRUE(save_state(kPath, store));
  const StateStore loaded = load_state(kPath);
  std::remove(kPath);

  EXPECT_EQ(loaded.version, store.version);
  ASSERT_EQ(loaded.urls.size(), 1u);
  const UrlState& lst = loaded.urls.at("https://example.com");
  EXPECT_EQ(lst.status, Status::Down);
  EXPECT_EQ(lst.last_checked, "2026-07-14T10:00:00Z");
  EXPECT_EQ(lst.stats, st.stats);
}

TEST(State, EntryWithoutStatsLoadsZeroed) {
  StateStore empty_stats;
  empty_stats.urls["https://old.example.com"] = UrlState{};

  ASSERT_TRUE(save_state(kPath, empty_stats));
  const StateStore reloaded = load_state(kPath);
  std::remove(kPath);

  EXPECT_EQ(reloaded.urls.at("https://old.example.com").stats.total_checks, 0);
}
