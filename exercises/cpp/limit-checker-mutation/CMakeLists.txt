cmake_minimum_required(VERSION 3.20)
project(limit_checker LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Debug CACHE STRING "Build type" FORCE)
endif()

option(LIMITS_COVERAGE "Instrument for code coverage" OFF)

set(LIMITS_WARNINGS -Wall -Wextra -Wpedantic)

add_library(limits STATIC src/limits.cpp)
target_include_directories(limits PUBLIC src)
target_compile_options(limits PRIVATE ${LIMITS_WARNINGS})

if(LIMITS_COVERAGE)
  target_compile_options(limits PRIVATE --coverage -O0)
  target_link_options(limits PUBLIC --coverage)
endif()

enable_testing()

include(FetchContent)
FetchContent_Declare(
  googletest
  URL https://github.com/google/googletest/releases/download/v1.15.2/googletest-1.15.2.tar.gz
  DOWNLOAD_EXTRACT_TIMESTAMP TRUE
)
set(INSTALL_GTEST OFF CACHE BOOL "" FORCE)
set(BUILD_GMOCK OFF CACHE BOOL "" FORCE)
FetchContent_MakeAvailable(googletest)

# Every tests/*_test.cpp is part of the suite; rerun cmake after adding a file.
file(GLOB LIMITS_TEST_SOURCES CONFIGURE_DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/tests/*_test.cpp)
add_executable(limits_tests ${LIMITS_TEST_SOURCES})
target_link_libraries(limits_tests PRIVATE limits GTest::gtest_main)
target_compile_options(limits_tests PRIVATE ${LIMITS_WARNINGS})

include(GoogleTest)
gtest_discover_tests(limits_tests DISCOVERY_TIMEOUT 30)
