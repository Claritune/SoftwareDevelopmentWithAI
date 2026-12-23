cmake_minimum_required(VERSION 3.20)
project(nightly_report VERSION 0.3.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Debug CACHE STRING "Build type" FORCE)
endif()

option(NIGHTLY_BUILD_TESTS "Build the GoogleTest suite" ON)

include(FetchContent)
FetchContent_Declare(
  tinyxml2
  URL https://github.com/leethomason/tinyxml2/archive/refs/tags/10.0.0.tar.gz
  DOWNLOAD_EXTRACT_TIMESTAMP TRUE
)
set(tinyxml2_BUILD_TESTING OFF CACHE BOOL "" FORCE)
FetchContent_MakeAvailable(tinyxml2)

find_package(SQLite3 REQUIRED)

add_library(nightly_report_core STATIC
  src/junit.cpp
  src/collect.cpp
  src/history.cpp
  src/flaky.cpp
  src/report.cpp
  src/notify.cpp
)
target_include_directories(nightly_report_core PUBLIC src)
target_link_libraries(nightly_report_core PUBLIC tinyxml2::tinyxml2 SQLite::SQLite3)

add_executable(nightly-report src/main.cpp)
target_link_libraries(nightly-report PRIVATE nightly_report_core)

if(NIGHTLY_BUILD_TESTS)
  enable_testing()
  add_subdirectory(tests)
endif()
