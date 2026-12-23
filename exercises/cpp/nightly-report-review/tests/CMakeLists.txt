FetchContent_Declare(
  googletest
  URL https://github.com/google/googletest/releases/download/v1.15.2/googletest-1.15.2.tar.gz
  DOWNLOAD_EXTRACT_TIMESTAMP TRUE
)
set(INSTALL_GTEST OFF CACHE BOOL "" FORCE)
set(BUILD_GMOCK OFF CACHE BOOL "" FORCE)
FetchContent_MakeAvailable(googletest)

add_executable(nightly_report_tests
  test_junit.cpp
  test_collect.cpp
  test_flaky.cpp
  test_report.cpp
)
target_link_libraries(nightly_report_tests PRIVATE nightly_report_core GTest::gtest_main)

include(GoogleTest)
gtest_discover_tests(nightly_report_tests DISCOVERY_TIMEOUT 30)
