cmake_minimum_required(VERSION 3.16)
project(urlmon CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

find_package(CURL REQUIRED)

include(FetchContent)
# yaml-cpp 0.8.0 declares an old cmake_minimum_required; CMake 4 needs this floor.
set(CMAKE_POLICY_VERSION_MINIMUM 3.5)

set(YAML_CPP_BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(YAML_CPP_BUILD_TOOLS OFF CACHE BOOL "" FORCE)
FetchContent_Declare(yaml-cpp
  GIT_REPOSITORY https://github.com/jbeder/yaml-cpp.git
  GIT_TAG 0.8.0)

set(JSON_BuildTests OFF CACHE INTERNAL "")
FetchContent_Declare(json
  GIT_REPOSITORY https://github.com/nlohmann/json.git
  GIT_TAG v3.12.0)

FetchContent_Declare(googletest
  URL https://github.com/google/googletest/releases/download/v1.15.2/googletest-1.15.2.tar.gz
  DOWNLOAD_EXTRACT_TIMESTAMP TRUE)
set(INSTALL_GTEST OFF CACHE BOOL "" FORCE)
set(BUILD_GMOCK ON CACHE BOOL "" FORCE)

FetchContent_MakeAvailable(yaml-cpp json googletest)

add_library(urlmon_core STATIC
  src/config.cpp
  src/checker.cpp
  src/notifier.cpp
  src/monitor.cpp
  src/state.cpp
  src/stats.cpp)
target_include_directories(urlmon_core PUBLIC src)
target_link_libraries(urlmon_core PUBLIC
  CURL::libcurl yaml-cpp::yaml-cpp nlohmann_json::nlohmann_json)

add_executable(urlmon src/main.cpp)
target_link_libraries(urlmon PRIVATE urlmon_core)

enable_testing()

# One GoogleTest binary for the whole suite. Add new test files here.
add_executable(urlmon_tests
  tests/test_classify.cpp
  tests/test_stats.cpp
  tests/test_monitor.cpp)
target_include_directories(urlmon_tests PRIVATE tests)
target_link_libraries(urlmon_tests PRIVATE urlmon_core GTest::gmock_main)

include(GoogleTest)
gtest_discover_tests(urlmon_tests DISCOVERY_TIMEOUT 30)
