cmake_minimum_required(VERSION 3.25)
project(NightreignBossLab VERSION 0.1.0 LANGUAGES CXX)
enable_language(ASM_MASM)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
# Static CRT so the DLL is self-contained inside the game process (matches x64-windows-static).
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")

find_package(minhook CONFIG REQUIRED)
find_package(imgui CONFIG REQUIRED)
find_package(nlohmann_json CONFIG REQUIRED)

set(NBL_WARNINGS /W4 /permissive- /utf-8 /EHsc /Zc:__cplusplus)
set(NBL_DEFINES WIN32_LEAN_AND_MEAN NOMINMAX UNICODE _UNICODE)

add_executable(ArenaPadReader tools/arena_pad_reader.cpp)
target_include_directories(ArenaPadReader PRIVATE src)
target_compile_definitions(ArenaPadReader PRIVATE ${NBL_DEFINES})
target_compile_options(ArenaPadReader PRIVATE ${NBL_WARNINGS})
target_link_libraries(ArenaPadReader PRIVATE xinput)
add_custom_command(TARGET ArenaPadReader POST_BUILD
    COMMAND ${CMAKE_COMMAND} -E make_directory "${CMAKE_SOURCE_DIR}/bin"
    COMMAND ${CMAKE_COMMAND} -E copy_if_different "$<TARGET_FILE:ArenaPadReader>" "${CMAKE_SOURCE_DIR}/bin/")

# Hollow Knight runtime (PlayMaker interpreter + Unity subset). An OBJECT
# library keeps every self-registering action/behaviour translation unit.
add_library(HkRuntime OBJECT
    src/hk/hk_world.cpp
    src/hk/hk_fsm.cpp
    src/hk/hk_physics.cpp
    src/hk/hk_particles.cpp
    src/hk/hk_render.cpp
    src/hk/hk_behaviours.cpp
    src/hk/hk_actions_basic.cpp
    src/hk/hk_actions_object.cpp
    src/hk/hk_actions_physics.cpp
    src/hk/hk_actions_render.cpp
    src/hk/hk_actions_game.cpp
    src/hk/hk_actions_extra.cpp
    src/hk/hk_actions_silksong.cpp
    src/hk/hk_actions_silksong_ai.cpp
    src/hk/hk_actions_silksong_motion.cpp
    src/hk/hk_actions_silksong_misc.cpp
    src/hk/hk_actions_silksong_scene.cpp
    src/hk/hk_actions_silksong_overrides.cpp
    src/hk/hk_behaviours_silksong.cpp
    src/hk/hk_behaviours_extra.cpp
)
target_include_directories(HkRuntime PRIVATE src)
target_link_libraries(HkRuntime PRIVATE nlohmann_json::nlohmann_json)
target_compile_definitions(HkRuntime PRIVATE ${NBL_DEFINES})
target_compile_options(HkRuntime PRIVATE ${NBL_WARNINGS} /bigobj)

add_executable(HkSim tools/hk_sim.cpp $<TARGET_OBJECTS:HkRuntime>)
target_include_directories(HkSim PRIVATE src)
target_link_libraries(HkSim PRIVATE nlohmann_json::nlohmann_json)
target_compile_definitions(HkSim PRIVATE ${NBL_DEFINES})
target_compile_options(HkSim PRIVATE ${NBL_WARNINGS})

# NightreignBossLab.dll: loaded by me3 as a native; inert on any nightreign.exe but 1.3.3 (src/game/rva.hpp).
# POOPREIGN gamemode engine (content registry, curves, selection, loop planner, run state): game-independent, so the
# DLL and the offline tests share it (tests/poopreign_test.cpp, docs/POOPREIGN.md)
add_library(Poopreign STATIC
    src/poopreign/content.cpp
    src/poopreign/curves.cpp
    src/poopreign/selector.cpp
    src/poopreign/planner.cpp
    src/poopreign/run_state.cpp
    src/poopreign/run_progress.cpp
    src/poopreign/run_loop.cpp
    src/poopreign/loop_tables.cpp
    src/poopreign/codex_rules.cpp
    src/poopreign/director.cpp
    src/poopreign/nightlord_preview.cpp
    src/poopreign/finale.cpp
    src/poopreign/coop_rules.cpp
    src/poopreign/event_director.cpp
    src/poopreign/raid_director.cpp
)
target_include_directories(Poopreign PUBLIC src)
target_link_libraries(Poopreign PUBLIC nlohmann_json::nlohmann_json)
target_compile_definitions(Poopreign PRIVATE ${NBL_DEFINES})
target_compile_options(Poopreign PRIVATE ${NBL_WARNINGS})

add_library(NightreignBossLab SHARED
    src/dllmain.cpp
    src/app.cpp
    src/game/memory.cpp
    src/game/singleton_scan.cpp
    src/game/singleton.cpp
    src/game/task.cpp
    src/game/rtti.cpp
    src/game/layout.cpp
    src/game/chr.cpp
    src/game/discovery.cpp
    src/game/spawner.cpp
    src/game/camera.cpp
    src/game/params.cpp
    src/game/chars.cpp
    src/game/ray.cpp
    src/poopreign/game.cpp
    src/poopreign/loop_run.cpp
    src/poopreign/codex.cpp
    src/poopreign/coop.cpp
    src/poopreign/items.cpp
    src/poopreign/loop_carry.cpp
    src/poopreign/expedition_clock.cpp
    src/poopreign/invasion_runtime.cpp
    src/poopreign/raid_runtime.cpp
    src/poopreign/native_bridge.cpp
    src/lab/registry.cpp
    src/lab/boss_ai.cpp
    src/lab/mhw_think.cpp
    src/lab/mhw_weapon.cpp
    src/lab/callins.cpp
    src/lab/gunner.cpp
    src/lab/nw_fx.cpp
    src/lab/title_logo.cpp
    src/lab/codex_menu.cpp
    src/lab/lab.cpp
    src/lab/boss_hud.cpp
    src/lab/arena2d.cpp
    src/lab/hollow_knight.cpp
    src/lab/terraria.cpp
    src/lab/terraria_scene.cpp
    src/lab/terraria_fx.cpp
    src/lab/terraria_core.cpp
    src/lab/hk_run.cpp
    src/lab/arena2d_commit.asm
    src/lab/audio.cpp
    src/lab/ror2_ai.cpp
    src/lab/mc_ai.cpp
    src/lab/mc_fx.cpp
    src/lab/mc_host.cpp
    src/lab/mc_path.cpp
    src/lab/ground.cpp
    src/lab/vh_ai.cpp
    src/lab/hd2_ai.cpp
    src/lab/hd2_config.cpp
    src/lab/tung_ai.cpp
    src/lab/tung_config.cpp
    src/lab/granny_ai.cpp
    src/lab/granny_config.cpp
    src/lab/scaling_survey.cpp
    src/lab/leveling.cpp
    src/lab/scaling.cpp
    src/lab/source_events.cpp
    src/lab/vfx.cpp
    src/lab/ror2_fx.cpp
    src/platform/log.cpp
    src/platform/hotkeys.cpp
    src/platform/input_block.cpp
    src/platform/d3d12_overlay.cpp
)
target_sources(NightreignBossLab PRIVATE $<TARGET_OBJECTS:HkRuntime>)
target_include_directories(NightreignBossLab PRIVATE src)
add_dependencies(NightreignBossLab ArenaPadReader)
target_link_libraries(NightreignBossLab PRIVATE Poopreign minhook::minhook imgui::imgui nlohmann_json::nlohmann_json d3d12 dxgi version xinput winhttp dinput8 dxguid)
target_compile_definitions(NightreignBossLab PRIVATE ${NBL_DEFINES} NBL_VERSION="${PROJECT_VERSION}")
target_compile_options(NightreignBossLab PRIVATE $<$<COMPILE_LANGUAGE:CXX>:${NBL_WARNINGS}>)
# Vendored third-party single header (miniaudio): compile without the project's warning policy.
set_source_files_properties(src/lab/audio.cpp PROPERTIES COMPILE_OPTIONS "/W0;/WX-")
target_link_options(NightreignBossLab PRIVATE /DEBUG)

add_custom_command(TARGET NightreignBossLab POST_BUILD
    COMMAND ${CMAKE_COMMAND} -E make_directory "${CMAKE_SOURCE_DIR}/bin"
    COMMAND ${CMAKE_COMMAND} -E copy_if_different "$<TARGET_FILE:NightreignBossLab>" "${CMAKE_SOURCE_DIR}/bin/"
    COMMAND ${CMAKE_COMMAND} -E copy_if_different "$<TARGET_PDB_FILE:NightreignBossLab>" "${CMAKE_SOURCE_DIR}/bin/")

include(CTest)
if(BUILD_TESTING)
    add_test(NAME hollow_knight_contact_lifecycle COMMAND HkSim --verify-contact-lifecycle)
    add_executable(Arena2DTests tests/arena2d_test.cpp)
    target_include_directories(Arena2DTests PRIVATE src)
    target_compile_options(Arena2DTests PRIVATE ${NBL_WARNINGS})
    add_test(NAME arena2d_plane COMMAND Arena2DTests)
    add_executable(TerrariaTests tests/terraria_test.cpp src/lab/terraria_core.cpp src/lab/terraria_scene.cpp)
    target_link_libraries(TerrariaTests PRIVATE nlohmann_json::nlohmann_json)
    target_include_directories(TerrariaTests PRIVATE src)
    target_compile_definitions(TerrariaTests PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)
    target_compile_options(TerrariaTests PRIVATE ${NBL_WARNINGS})
    add_test(NAME terraria_core COMMAND TerrariaTests)
    add_executable(TerrariaFxTests tests/terraria_fx_test.cpp src/lab/terraria_fx.cpp src/lab/terraria_core.cpp)
    target_include_directories(TerrariaFxTests PRIVATE src)
    target_compile_definitions(TerrariaFxTests PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)
    target_compile_options(TerrariaFxTests PRIVATE ${NBL_WARNINGS})
    add_test(NAME terraria_fx COMMAND TerrariaFxTests)
    add_executable(BossControllerTests tests/boss_controller_test.cpp src/lab/boss_ai.cpp src/lab/mhw_think.cpp src/lab/registry.cpp src/lab/source_events.cpp src/lab/ror2_ai.cpp src/lab/mc_ai.cpp src/lab/vh_ai.cpp src/lab/hd2_config.cpp src/lab/tung_config.cpp src/lab/granny_config.cpp)
    target_include_directories(BossControllerTests PRIVATE src)
    target_link_libraries(BossControllerTests PRIVATE nlohmann_json::nlohmann_json)
    target_compile_options(BossControllerTests PRIVATE ${NBL_WARNINGS})
    target_compile_definitions(BossControllerTests PRIVATE ${NBL_DEFINES})
    add_test(NAME boss_controller_recovery COMMAND BossControllerTests)
    add_test(NAME boss_registry_load COMMAND BossControllerTests --registry "${CMAKE_SOURCE_DIR}/bosses")
    # HELLDIVERS 2 controller simulation (tests/hd2_sim.cpp): the real controller on stubbed engine calls; fails when a
    # unit flickers between clips
    add_executable(Hd2Sim tests/hd2_sim.cpp src/lab/hd2_ai.cpp src/lab/boss_ai.cpp src/lab/mhw_think.cpp src/lab/registry.cpp src/lab/source_events.cpp src/lab/ror2_ai.cpp src/lab/mc_ai.cpp src/lab/vh_ai.cpp src/lab/hd2_config.cpp src/lab/tung_config.cpp src/lab/granny_config.cpp)
    target_include_directories(Hd2Sim PRIVATE src)
    target_link_libraries(Hd2Sim PRIVATE nlohmann_json::nlohmann_json)
    target_compile_options(Hd2Sim PRIVATE ${NBL_WARNINGS})
    target_compile_definitions(Hd2Sim PRIVATE ${NBL_DEFINES})
    add_test(NAME hd2_controller_sim COMMAND Hd2Sim "${CMAKE_SOURCE_DIR}/bosses" --seconds 120)
    # RoR2 controller simulation (tests/ror2_sim.cpp): fails when a body never attacks or attacks through cover
    add_executable(Ror2Sim tests/ror2_sim.cpp src/lab/boss_ai.cpp src/lab/mhw_think.cpp src/lab/registry.cpp src/lab/source_events.cpp src/lab/ror2_ai.cpp src/lab/mc_ai.cpp src/lab/vh_ai.cpp src/lab/hd2_config.cpp src/lab/tung_config.cpp src/lab/granny_config.cpp)
    target_include_directories(Ror2Sim PRIVATE src)
    target_link_libraries(Ror2Sim PRIVATE nlohmann_json::nlohmann_json)
    target_compile_options(Ror2Sim PRIVATE ${NBL_WARNINGS})
    target_compile_definitions(Ror2Sim PRIVATE ${NBL_DEFINES})
    add_test(NAME ror2_controller_sim COMMAND Ror2Sim "${CMAKE_SOURCE_DIR}/bosses" --seconds 300)
    # MHW think interpreter parity with tools/mhw/mhw_think.py (needs the owner's extracted MHW tables)
    add_executable(MhwThinkTests tests/mhw_think_test.cpp src/lab/mhw_think.cpp)
    target_include_directories(MhwThinkTests PRIVATE src)
    target_link_libraries(MhwThinkTests PRIVATE nlohmann_json::nlohmann_json)
    target_compile_options(MhwThinkTests PRIVATE ${NBL_WARNINGS})
    target_compile_definitions(MhwThinkTests PRIVATE ${NBL_DEFINES})
    if(EXISTS "${CMAKE_SOURCE_DIR}/extracted/mhw/thk_dump/em002/think_parity.json")
        add_test(NAME mhw_think_parity COMMAND MhwThinkTests "${CMAKE_SOURCE_DIR}/extracted/mhw/thk_dump/em002/think.json"
                 "${CMAKE_SOURCE_DIR}/extracted/mhw/thk_dump/em002/think_parity.json")
    endif()
    add_executable(MhwBowgunTests tests/mhw_bowgun_test.cpp)
    target_include_directories(MhwBowgunTests PRIVATE src)
    target_compile_options(MhwBowgunTests PRIVATE ${NBL_WARNINGS})
    add_test(NAME mhw_bowgun_rules COMMAND MhwBowgunTests)
    add_executable(MhwSignatureTests tests/mhw_signature_test.cpp)
    target_include_directories(MhwSignatureTests PRIVATE src)
    target_compile_options(MhwSignatureTests PRIVATE ${NBL_WARNINGS})
    add_test(NAME mhw_signature_rules COMMAND MhwSignatureTests)
    add_executable(CallinsTests tests/callins_test.cpp)
    target_include_directories(CallinsTests PRIVATE src)
    target_compile_options(CallinsTests PRIVATE ${NBL_WARNINGS})
    add_test(NAME nightwatch_callins_rules COMMAND CallinsTests)
    add_executable(GunnerTests tests/gunner_test.cpp src/lab/gunner.cpp src/lab/nw_fx.cpp)
    target_include_directories(GunnerTests PRIVATE src)
    target_link_libraries(GunnerTests PRIVATE imgui::imgui nlohmann_json::nlohmann_json)
    target_compile_options(GunnerTests PRIVATE ${NBL_WARNINGS})
    target_compile_definitions(GunnerTests PRIVATE ${NBL_DEFINES})
    add_test(NAME gunner_rules COMMAND GunnerTests)
    add_test(NAME gunner_data COMMAND GunnerTests "${CMAKE_SOURCE_DIR}")
    add_executable(PoopreignTests tests/poopreign_test.cpp)
    target_link_libraries(PoopreignTests PRIVATE Poopreign)
    target_compile_options(PoopreignTests PRIVATE ${NBL_WARNINGS})
    target_compile_definitions(PoopreignTests PRIVATE ${NBL_DEFINES})
    add_test(NAME poopreign_engine COMMAND PoopreignTests "${CMAKE_SOURCE_DIR}")
    add_executable(RunLoopTests tests/run_loop_test.cpp)
    target_link_libraries(RunLoopTests PRIVATE Poopreign)
    target_compile_options(RunLoopTests PRIVATE ${NBL_WARNINGS})
    target_compile_definitions(RunLoopTests PRIVATE ${NBL_DEFINES})
    add_test(NAME run_loop COMMAND RunLoopTests "${CMAKE_SOURCE_DIR}")
    add_executable(LoopTablesTests tests/loop_tables_test.cpp)
    target_link_libraries(LoopTablesTests PRIVATE Poopreign)
    target_compile_options(LoopTablesTests PRIVATE ${NBL_WARNINGS})
    target_compile_definitions(LoopTablesTests PRIVATE ${NBL_DEFINES})
    add_test(NAME loop_tables COMMAND LoopTablesTests "${CMAKE_SOURCE_DIR}/extracted/daybreak/loop/root/data/poopreign/loop_tables.json")
    add_executable(CodexView tests/codex_view.cpp src/lab/codex_menu.cpp src/poopreign/codex.cpp src/platform/log.cpp)
    target_include_directories(CodexView PRIVATE src)
    target_link_libraries(CodexView PRIVATE Poopreign imgui::imgui nlohmann_json::nlohmann_json winhttp)
    target_compile_options(CodexView PRIVATE ${NBL_WARNINGS})
    target_compile_definitions(CodexView PRIVATE ${NBL_DEFINES})
    add_executable(CodexTests tests/codex_test.cpp)
    target_link_libraries(CodexTests PRIVATE Poopreign)
    target_compile_options(CodexTests PRIVATE ${NBL_WARNINGS})
    target_compile_definitions(CodexTests PRIVATE ${NBL_DEFINES})
    add_test(NAME codex COMMAND CodexTests "${CMAKE_SOURCE_DIR}/extracted/daybreak/loop/root/data/poopreign/loop_tables.json")
    add_executable(CoopTests tests/coop_test.cpp)
    target_link_libraries(CoopTests PRIVATE Poopreign)
    target_compile_options(CoopTests PRIVATE ${NBL_WARNINGS})
    target_compile_definitions(CoopTests PRIVATE ${NBL_DEFINES})
    add_test(NAME coop_rules COMMAND CoopTests)
    add_executable(FinaleTests tests/finale_test.cpp)
    target_link_libraries(FinaleTests PRIVATE Poopreign)
    target_compile_options(FinaleTests PRIVATE ${NBL_WARNINGS})
    target_compile_definitions(FinaleTests PRIVATE ${NBL_DEFINES})
    add_test(NAME finales COMMAND FinaleTests "${CMAKE_SOURCE_DIR}/extracted/daybreak/finales/root/data/poopreign/finales.json")
    add_executable(ItemsTests src/poopreign/items.test.cpp)
    target_link_libraries(ItemsTests PRIVATE Poopreign imgui::imgui)
    target_compile_options(ItemsTests PRIVATE ${NBL_WARNINGS})
    target_compile_definitions(ItemsTests PRIVATE ${NBL_DEFINES})
    add_test(NAME items COMMAND ItemsTests "${CMAKE_SOURCE_DIR}")
    add_executable(NightlordPreviewTests tests/nightlord_preview_test.cpp)
    target_link_libraries(NightlordPreviewTests PRIVATE Poopreign)
    target_compile_options(NightlordPreviewTests PRIVATE ${NBL_WARNINGS})
    add_test(NAME nightlord_preview COMMAND NightlordPreviewTests)
    add_executable(EventDirectorTests tests/event_director_test.cpp)
    target_link_libraries(EventDirectorTests PRIVATE Poopreign)
    target_compile_options(EventDirectorTests PRIVATE ${NBL_WARNINGS})
    target_compile_definitions(EventDirectorTests PRIVATE ${NBL_DEFINES})
    add_test(NAME runtime_invasion_director COMMAND EventDirectorTests "${CMAKE_SOURCE_DIR}")
    add_executable(RaidDirectorTests tests/raid_director_test.cpp)
    target_link_libraries(RaidDirectorTests PRIVATE Poopreign)
    target_compile_options(RaidDirectorTests PRIVATE ${NBL_WARNINGS})
    target_compile_definitions(RaidDirectorTests PRIVATE ${NBL_DEFINES})
    add_test(NAME endless_run_invasions COMMAND RaidDirectorTests "${CMAKE_SOURCE_DIR}")
    add_executable(ScalingTests tests/scaling_test.cpp src/lab/scaling.cpp src/lab/mc_host.cpp)
    target_include_directories(ScalingTests PRIVATE src)
    target_link_libraries(ScalingTests PRIVATE nlohmann_json::nlohmann_json)
    target_compile_options(ScalingTests PRIVATE ${NBL_WARNINGS})
    target_compile_definitions(ScalingTests PRIVATE ${NBL_DEFINES})
    add_test(NAME scaling_impact_sources COMMAND ScalingTests)
endif()
