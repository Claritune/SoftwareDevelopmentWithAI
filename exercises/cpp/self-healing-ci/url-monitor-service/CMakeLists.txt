cmake_minimum_required(VERSION 3.21)
project(url_monitor_service LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
# clang-tidy (the lint stage) reads build/compile_commands.json.
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Debug CACHE STRING "Build type" FORCE)
endif()

set(URL_MONITOR_WARNINGS -Wall -Wextra -Wpedantic)

# ---------------------------------------------------------------------------
# Dependencies
#
# System: SQLite3 and libcurl (both ship with macOS; on Debian/Ubuntu install
# libsqlite3-dev and libcurl4-openssl-dev).
# Fetched and pinned by hash (the equivalent of a lock file): nlohmann/json,
# cpp-httplib (HTTP server) and GoogleTest.
# ---------------------------------------------------------------------------
find_package(SQLite3 REQUIRED)
find_package(CURL REQUIRED)
find_package(Threads REQUIRED)
# CMake 4.1 renamed the imported target; accept both.
if(TARGET SQLite3::SQLite3)
  set(URL_MONITOR_SQLITE SQLite3::SQLite3)
else()
  set(URL_MONITOR_SQLITE SQLite::SQLite3)
endif()

include(FetchContent)

set(JSON_BuildTests OFF CACHE INTERNAL "")
set(JSON_Install OFF CACHE INTERNAL "")
FetchContent_Declare(json
  URL https://github.com/nlohmann/json/releases/download/v3.12.0/json.tar.xz
  URL_HASH SHA256=42f6e95cad6ec532fd372391373363b62a14af6d771056dbfc86160e6dfff7aa
  DOWNLOAD_EXTRACT_TIMESTAMP TRUE)

# Single header; no CMake project, so MakeAvailable only downloads it.
FetchContent_Declare(httplib
  URL https://raw.githubusercontent.com/yhirose/cpp-httplib/v0.20.1/httplib.h
  URL_HASH SHA256=7d3f813d05dad23b9c66eb6d9c1ff3d66f6acfaf6e5900ce960f7990e78079ea
  DOWNLOAD_NO_EXTRACT TRUE)

set(INSTALL_GTEST OFF CACHE BOOL "" FORCE)
set(BUILD_GMOCK OFF CACHE BOOL "" FORCE)
set(gtest_force_shared_crt ON CACHE BOOL "" FORCE)
FetchContent_Declare(googletest
  URL https://github.com/google/googletest/releases/download/v1.15.2/googletest-1.15.2.tar.gz
  URL_HASH SHA256=7b42b4d6ed48810c5362c265a17faebe90dc2373c885e5216439d37927f02926
  DOWNLOAD_EXTRACT_TIMESTAMP TRUE)

FetchContent_MakeAvailable(json httplib googletest)

add_library(cpp_httplib INTERFACE)
# SYSTEM: warnings inside the third-party header are not ours to fix.
target_include_directories(cpp_httplib SYSTEM INTERFACE ${httplib_SOURCE_DIR})
target_link_libraries(cpp_httplib INTERFACE Threads::Threads)

# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------
add_library(url_monitor_core STATIC
  src/app.cpp
  src/logging.cpp
  src/seed.cpp
  src/settings.cpp
  src/db/database.cpp
  src/db/schema.cpp
  src/http/http_client.cpp
  src/http/router.cpp
  src/http/server.cpp
  src/models/checks.cpp
  src/models/common.cpp
  src/models/monitors.cpp
  src/repositories/checks.cpp
  src/repositories/monitors.cpp
  src/repositories/transitions.cpp
  src/routes/health.cpp
  src/routes/monitors.cpp
  src/routes/status.cpp
  src/services/checker.cpp
  src/services/scheduler.cpp
  src/util/text.cpp
  src/util/time.cpp
  src/util/url.cpp
)
target_include_directories(url_monitor_core PUBLIC src)
target_link_libraries(url_monitor_core
  PUBLIC nlohmann_json::nlohmann_json ${URL_MONITOR_SQLITE} Threads::Threads
  PRIVATE CURL::libcurl cpp_httplib)
target_compile_options(url_monitor_core PRIVATE ${URL_MONITOR_WARNINGS})

add_executable(url-monitor src/main.cpp)
target_link_libraries(url-monitor PRIVATE url_monitor_core)
target_compile_options(url-monitor PRIVATE ${URL_MONITOR_WARNINGS})

# ---------------------------------------------------------------------------
# Tests: not part of the default build. Build them with
#   cmake --build build --target url_monitor_tests
# and run them with ctest (see README.md).
# ---------------------------------------------------------------------------
enable_testing()

add_executable(url_monitor_tests EXCLUDE_FROM_ALL
  tests/support.cpp
  tests/test_api_history.cpp
  tests/test_api_monitors.cpp
  tests/test_checker.cpp
  tests/test_fleet_smoke.cpp
  tests/test_health.cpp
  tests/test_integration.cpp
  tests/test_logging.cpp
  tests/test_pagination.cpp
  tests/test_probe.cpp
  tests/test_scheduler.cpp
  tests/test_seed.cpp
  tests/test_state_machine.cpp
)
target_link_libraries(url_monitor_tests PRIVATE url_monitor_core GTest::gtest_main)
target_compile_options(url_monitor_tests PRIVATE ${URL_MONITOR_WARNINGS})

include(GoogleTest)
gtest_discover_tests(url_monitor_tests DISCOVERY_TIMEOUT 30)
