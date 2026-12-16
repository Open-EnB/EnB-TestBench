# The test server (docs/test-server.md): C++20, MSVC, single-threaded, built on EnB-Next's libraries (the
# submodule external/EnB-Next, pinned; never edited here: fixes go under upstream/ as patches).
#   cmake -S tools/testserver -B tools/testserver/build -A x64
#   cmake --build tools/testserver/build --config Release
cmake_minimum_required(VERSION 3.21)
project(EnBTestServer LANGUAGES CXX)

add_subdirectory(external/EnB-Next EXCLUDE_FROM_ALL)

add_executable(testserver src/main.cpp src/msglog.cpp src/scenario.cpp src/cord_service.cpp)
target_compile_features(testserver PRIVATE cxx_std_20)
target_link_libraries(testserver PRIVATE enb_net enb_packets enb_ini ws2_32)
if(MSVC)
  target_compile_options(testserver PRIVATE /W4 /permissive- /utf-8)
  target_compile_definitions(testserver PRIVATE _CRT_SECURE_NO_WARNINGS NOMINMAX)
endif()
