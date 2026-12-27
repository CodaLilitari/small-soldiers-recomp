cmake_minimum_required(VERSION 3.20)

set(PCRECOMP "" CACHE PATH "PCRecomp checkout")
set(GEN_DIR "" CACHE PATH "External lift directory containing profile.h and the dispatch table")
set(GAME_ID "" CACHE STRING "Game profile")
file(READ "${CMAKE_SOURCE_DIR}/profile.json" profile)
string(JSON project_id GET "${profile}" id)
if(NOT GAME_ID STREQUAL project_id)
  message(FATAL_ERROR "Expected GAME_ID=${project_id} for this checkout")
endif()
foreach(dir IN ITEMS PCRECOMP GEN_DIR CMAKE_BINARY_DIR)
  if(NOT IS_ABSOLUTE "${${dir}}")
    message(FATAL_ERROR "${dir} must be an absolute path")
  endif()
  cmake_path(IS_PREFIX CMAKE_SOURCE_DIR "${${dir}}" NORMALIZE in_source)
  if(in_source)
    message(FATAL_ERROR "Keep ${dir} outside this source tree")
  endif()
endforeach()
cmake_path(IS_PREFIX GEN_DIR "${CMAKE_BINARY_DIR}" NORMALIZE build_in_gen)
if(build_in_gen)
  message(FATAL_ERROR "Use a build directory outside GEN_DIR")
endif()
foreach(input IN ITEMS profile.h recomp_funcs.h recomp_dispatch.c)
  if(NOT EXISTS "${GEN_DIR}/${input}")
    message(FATAL_ERROR "Missing ${input} for ${GAME_ID}. Run the lift first.")
  endif()
endforeach()

file(STRINGS "${GEN_DIR}/profile.h" header_id REGEX "^#define GAME_ID ")
if(NOT header_id STREQUAL "#define GAME_ID \"${project_id}\"")
  message(FATAL_ERROR "Generated code is for another game")
endif()

set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
project(baseline C)
if(NOT MSVC OR NOT CMAKE_SIZEOF_VOID_P EQUAL 4)
  message(FATAL_ERROR "native32 requires an x86 MSVC target. Use build.cmd.")
endif()
message(STATUS "Building ${GAME_ID} from ${GEN_DIR}")

include("${PCRECOMP}/cmake/pcrecomp_gen.cmake")
set(rt "${PCRECOMP}/runtime")
add_executable(baseline
  src/main.c
  src/draw.c
  src/video.c
  src/sound.c
  "${rt}/native32/native32.c"
  "${rt}/native32/modules32.c"
  "${rt}/native32/mcicd32.c"
  "${rt}/cdda/cdda.c"
  "${rt}/recomp32/image_loader.c"
  "${rt}/recomp32/recomp_trace.c"
)
pcrecomp_gen_sources(baseline DIR "${GEN_DIR}" OPTIONS /bigobj)
# Bind the read-only comparison probes to this exact disc profile.
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${CMAKE_SOURCE_DIR}/profile.json")
set(watch_header "/* Generated from profile.json */\n")
foreach(key WORLD_SLOT RANDOM_SLOT LEVEL_VT WORLD_VT MISSION_VT UNIT_METHOD)
  string(JSON addr GET "${profile}" state "${key}")
  if(NOT addr MATCHES "^0x[0-9a-fA-F]+$")
    message(FATAL_ERROR "Invalid observation address for ${key}")
  endif()
  string(APPEND watch_header "#define ${key} ${addr}u\n")
endforeach()
file(GENERATE OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/watch_profile.h" CONTENT "${watch_header}")
set_property(SOURCE src/main.c APPEND PROPERTY INCLUDE_DIRECTORIES "${CMAKE_CURRENT_BINARY_DIR}")
target_include_directories(baseline PRIVATE
  "${GEN_DIR}" "${rt}" "${rt}/native32" "${rt}/recomp32")
target_compile_definitions(baseline PRIVATE
  RECOMP_FLAT_MEMORY RECOMP_LOCAL_REGS RECOMP_RETADDR=0u _CRT_SECURE_NO_WARNINGS)
target_compile_definitions(baseline PRIVATE RECOMP_TRACE=1)
# Leave the game's preferred address available. native32 relies on DEP for callbacks.
target_link_options(baseline PRIVATE
  /STACK:262144 /BASE:0x60000000 /FIXED:NO /DYNAMICBASE:NO /NXCOMPAT /LARGEADDRESSAWARE)
target_link_libraries(baseline PRIVATE user32 comctl32 gdi32 kernel32 advapi32 winmm ole32 ws2_32 bcrypt)
