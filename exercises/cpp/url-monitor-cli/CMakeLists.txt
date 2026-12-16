# System libcurl development package:
#   Debian/Ubuntu: libcurl4-openssl-dev
#   macOS: SDK curl, or `brew install curl`
cmake_minimum_required(VERSION 3.20)
project(url-monitor LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

find_package(CURL REQUIRED)

add_library(urlmonitor_lib
  src/config.cpp
  src/curl_checker.cpp
  src/url_tracker.cpp
  src/notifier.cpp
  src/monitor.cpp
)
target_include_directories(urlmonitor_lib PUBLIC include)
target_link_libraries(urlmonitor_lib PUBLIC CURL::libcurl)
target_compile_options(urlmonitor_lib PRIVATE -Wall -Wextra -Wpedantic)

add_executable(url-monitor src/main.cpp)
target_link_libraries(url-monitor PRIVATE urlmonitor_lib CURL::libcurl)
target_compile_options(url-monitor PRIVATE -Wall -Wextra -Wpedantic)

include(FetchContent)
FetchContent_Declare(
  googletest
  URL https://github.com/google/googletest/archive/refs/tags/v1.15.2.zip
  DOWNLOAD_EXTRACT_TIMESTAMP TRUE
)
FetchContent_MakeAvailable(googletest)

enable_testing()

add_executable(url-monitor-tests
  tests/config_test.cpp
  tests/curl_checker_test.cpp
  tests/url_tracker_test.cpp
  tests/notifier_test.cpp
  tests/monitor_test.cpp
)
target_link_libraries(url-monitor-tests PRIVATE urlmonitor_lib GTest::gtest_main)
target_compile_options(url-monitor-tests PRIVATE -Wall -Wextra -Wpedantic)

include(GoogleTest)
gtest_discover_tests(url-monitor-tests)
