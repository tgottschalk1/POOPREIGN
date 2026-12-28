#pragma once
// Finds FROMSOFTWARE engine singletons (WorldChrMan, CSTask, SoloParamRepository, ...) by scanning the exe's
// .text for the code pattern every singleton accessor uses. C++ port of `from-singleton` v3.0.1 src/find.rs
// by Dasaav (MIT OR Apache-2.0, https://github.com/Dasaav-dsv/from-singleton), as used by fromsoftware-rs.
//
// Pure: works on an image laid out by RVA (the live module, or a test copy built from the file on disk).
// "Derived" singletons carry a name-string RVA. "FD4" singletons carry a reflection-object RVA whose name is
// produced at runtime by calling `getNameRva(reflection)` — only possible inside the game (see singleton.cpp).
#include <cstdint>
#include <span>
#include <vector>

namespace nbl::game::scan {

struct DerivedSingleton {
    uint32_t staticRva;  // address of the `T*` static in .data
    uint32_t nameRva;    // NUL-terminated ASCII name
};
struct Fd4Singleton {
    uint32_t staticRva;
    uint32_t reflectionRva;
};
struct Result {
    std::vector<DerivedSingleton> derived;
    std::vector<Fd4Singleton> fd4;
    uint32_t getNameRva = 0;  // `const char* (*)(const void* reflection)`
};

// `text` = bytes of .text, which starts at `textRva`; `.data` spans [dataRva, dataRva + dataSize).
Result ScanSingletons(std::span<const uint8_t> text, uint32_t textRva, uint32_t dataRva, uint32_t dataSize);

}  // namespace nbl::game::scan
