# The test server (docs/test-server.md): C++20, MSVC, single-threaded, built on EnB-Next's libraries (the
# submodule external/EnB-Next, pinned; never edited here: fixes go under upstream/ as patches).
#   cmake -S tools/testserver -B tools/testserver/build -A x64
#   cmake --build tools/testserver/build --config Release
cmake_minimum_required(VERSION 3.21)
project(EnBTestServer LANGUAGES CXX)

add_subdirectory(external/EnB-Next EXCLUDE_FROM_ALL)

add_executable(testserver src/main.cpp src/msglog.cpp src/scenario.cpp src/cord_service.cpp src/home_entry.cpp
               src/home_aux.cpp src/playback.cpp src/conversation.cpp src/conv_controller.cpp src/conv_secrets.cpp src/galaxy_patch.cpp
               src/client_guard.cpp)
target_compile_features(testserver PRIVATE cxx_std_20)
target_link_libraries(testserver PRIVATE enb_net enb_packets enb_auxdata enb_ini ws2_32 iphlpapi)
# the client's path without the game, in lock-step with a server under --pace manual (run.py selftest)
add_executable(testserver_selftest src/selftest.cpp)
target_compile_features(testserver_selftest PRIVATE cxx_std_20)
target_link_libraries(testserver_selftest PRIVATE enb_net enb_packets ws2_32)
add_executable(testserver_home_test src/home_entry_test.cpp src/home_entry.cpp src/home_aux.cpp src/scenario.cpp)
target_compile_features(testserver_home_test PRIVATE cxx_std_20)
target_link_libraries(testserver_home_test PRIVATE enb_net enb_packets enb_auxdata enb_ini ws2_32)
# the recorded conversation's script (conversation.cpp) without sockets
add_executable(testserver_conv_test src/conversation_test.cpp src/conversation.cpp src/conv_secrets.cpp src/galaxy_patch.cpp)
target_compile_features(testserver_conv_test PRIVATE cxx_std_20)
target_link_libraries(testserver_conv_test PRIVATE enb_packets)
# the d3d8shot proxy's Creator path mapping (tools/harness/creator_path.h)
add_executable(testserver_creator_test src/creator_test.cpp)
target_compile_features(testserver_creator_test PRIVATE cxx_std_20)
if(MSVC)
  foreach(t testserver testserver_selftest testserver_home_test testserver_conv_test testserver_creator_test)
    target_compile_options(${t} PRIVATE /W4 /permissive- /utf-8)
    target_compile_definitions(${t} PRIVATE _CRT_SECURE_NO_WARNINGS NOMINMAX)
  endforeach()
endif()
