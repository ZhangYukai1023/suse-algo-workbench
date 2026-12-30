cmake_minimum_required(VERSION 3.13)
project(suse_algo_demo LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 11)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
option(BUILD_SHARED_LIBS "Build the example as a shared library" ON)
add_library(signal_demo signal_demo.cpp)
add_executable(runner runner.cpp)
target_link_libraries(runner PRIVATE signal_demo)
# For an existing library, replace the example target with your headers and
# target_link_libraries(runner PRIVATE /opt/vendor/lib/libcalc.so ...).
