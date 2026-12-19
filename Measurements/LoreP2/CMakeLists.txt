# Eigenstaendig, ohne JUCE:
#   cmake -S . -B build
#   cmake --build build --config Release
cmake_minimum_required(VERSION 3.22)
project(LoreP2Measurement LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT MSVC AND NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE Release)
endif()
find_package(Threads REQUIRED)
add_executable(render_model render_model.cpp)
target_link_libraries(render_model PRIVATE Threads::Threads)
