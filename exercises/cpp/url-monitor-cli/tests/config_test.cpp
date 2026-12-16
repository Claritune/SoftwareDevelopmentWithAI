#include "config.hpp"

#include <gtest/gtest.h>

#include <string>
#include <variant>
#include <vector>

namespace {

std::variant<Config, ParseError> parse_argv(
    const std::vector<std::string>& args) {
  std::vector<char*> argv;
  argv.reserve(args.size() + 1);
  static std::string program = "url-monitor";
  argv.push_back(program.data());
  for (const std::string& arg : args) {
    argv.push_back(const_cast<char*>(arg.c_str()));
  }
  return parse_args(static_cast<int>(argv.size()), argv.data());
}

const Config* as_config(const std::variant<Config, ParseError>& result) {
  return std::get_if<Config>(&result);
}

const ParseError* as_error(const std::variant<Config, ParseError>& result) {
  return std::get_if<ParseError>(&result);
}

void expect_error(const std::variant<Config, ParseError>& result) {
  ASSERT_NE(as_error(result), nullptr);
  EXPECT_EQ(as_error(result)->message.find('\n'), std::string::npos);
}

}  // namespace

TEST(config, DefaultsWithSingleUrl) {
  const auto result = parse_argv({"https://example.com"});
  const Config* config = as_config(result);
  ASSERT_NE(config, nullptr);
  EXPECT_EQ(config->interval_seconds, 30);
  EXPECT_EQ(config->timeout_seconds, 10);
  EXPECT_EQ(config->failure_threshold, 3);
  EXPECT_FALSE(config->log_file.has_value());
  ASSERT_EQ(config->urls.size(), 1u);
  EXPECT_EQ(config->urls[0], "https://example.com");
}

TEST(config, FlagsBeforePositionals) {
  const auto result = parse_argv({
      "--interval",
      "45",
      "--timeout",
      "8",
      "--failure-threshold",
      "5",
      "--log-file",
      "/tmp/monitor.log",
      "http://a.example",
      "https://b.example",
  });
  const Config* config = as_config(result);
  ASSERT_NE(config, nullptr);
  EXPECT_EQ(config->interval_seconds, 45);
  EXPECT_EQ(config->timeout_seconds, 8);
  EXPECT_EQ(config->failure_threshold, 5);
  ASSERT_TRUE(config->log_file.has_value());
  EXPECT_EQ(*config->log_file, "/tmp/monitor.log");
  ASSERT_EQ(config->urls.size(), 2u);
  EXPECT_EQ(config->urls[0], "http://a.example");
  EXPECT_EQ(config->urls[1], "https://b.example");
}

TEST(config, RejectsFlagEqualsValueForm) {
  expect_error(parse_argv({"--interval=30", "https://example.com"}));
}

TEST(config, RejectsMissingFlagValue) {
  expect_error(parse_argv({"--interval", "https://example.com"}));
  expect_error(parse_argv({"https://example.com", "--timeout"}));
}

TEST(config, RejectsZeroIntegerFlags) {
  expect_error(parse_argv({"--interval", "0", "https://example.com"}));
  expect_error(parse_argv({"--timeout", "0", "https://example.com"}));
  expect_error(
      parse_argv({"--failure-threshold", "0", "https://example.com"}));
}

TEST(config, RejectsNegativeIntegerFlags) {
  expect_error(parse_argv({"--interval", "-1", "https://example.com"}));
  expect_error(parse_argv({"--timeout", "-3", "https://example.com"}));
  expect_error(
      parse_argv({"--failure-threshold", "-2", "https://example.com"}));
}

TEST(config, RejectsNonIntegerNumericFlags) {
  expect_error(parse_argv({"--interval", "30s", "https://example.com"}));
  expect_error(parse_argv({"--timeout", "fast", "https://example.com"}));
}

TEST(config, RejectsUnknownFlag) {
  expect_error(parse_argv({"--unknown", "x", "https://example.com"}));
}

TEST(config, RejectsNoUrls) {
  expect_error(parse_argv({}));
  expect_error(parse_argv({"--interval", "30"}));
}

TEST(config, RejectsNonHttpScheme) {
  expect_error(parse_argv({"ftp://example.com"}));
}

TEST(config, KeepsDuplicateUrlsInOrder) {
  const auto result =
      parse_argv({"https://dup.test", "https://dup.test", "http://other.test"});
  const Config* config = as_config(result);
  ASSERT_NE(config, nullptr);
  ASSERT_EQ(config->urls.size(), 3u);
  EXPECT_EQ(config->urls[0], "https://dup.test");
  EXPECT_EQ(config->urls[1], "https://dup.test");
  EXPECT_EQ(config->urls[2], "http://other.test");
}