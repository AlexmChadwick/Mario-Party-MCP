# Build a local no-window client against an unmodified Dolphin checkout.
function(party_frontend)
  set(path "${CMAKE_SOURCE_DIR}/Source/Core/DolphinNoGUI")
  file(READ "${path}/MainNoGUI.cpp" main)
  string(REPLACE "static std::unique_ptr<Platform> s_platform;" "#include \"PartyLink.h\"\nstatic std::unique_ptr<Platform> s_platform;" main "${main}")
  string(REPLACE "UICommon::InitControllers(wsi);" "UICommon::InitControllers(wsi);\n  PartyLink link;" main "${main}")
  file(WRITE "${CMAKE_BINARY_DIR}/WatchMain.cpp" "${main}")
  set_source_files_properties("${path}/MainNoGUI.cpp" TARGET_DIRECTORY dolphin-nogui PROPERTIES HEADER_FILE_ONLY ON)
  target_sources(dolphin-nogui PRIVATE "${CMAKE_BINARY_DIR}/WatchMain.cpp")
  target_include_directories(dolphin-nogui PRIVATE "${CMAKE_CURRENT_FUNCTION_LIST_DIR}")
  # Read the presented texture from the pinned frontend without modifying Dolphin.
  set_source_files_properties("${CMAKE_BINARY_DIR}/WatchMain.cpp" TARGET_DIRECTORY dolphin-nogui PROPERTIES COMPILE_OPTIONS "-fno-access-control")
endfunction()
cmake_language(DEFER CALL party_frontend)
