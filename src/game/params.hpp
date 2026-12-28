#pragma once
// Live regulation params: read / write rows of the game's loaded param tables (POOPREIGN rewrites the expedition's own
// tables before the game reads them). Nothing here is a guessed address:
//   - the tables are found from the SoloParamRepository singleton through objects whose vtable is CS::ParamResCap
//     (RTTI) and recognised by their row-id fingerprint (data/poopreign/params.json, tools/poopreign/gen_params.py:
//     the exact row count and first / last row ids of the game's own regulation);
//   - in-memory rows follow the PARAM file layout (row table of {id, data offset, name offset}); field offsets come
//     from the paramdefs and are confirmed by sample values read back from the game before any write is allowed;
//   - every first write of a field remembers the original, so RestoreAll() puts the vanilla game back.
#include <cstdint>
#include <optional>
#include <string>
#include <vector>

namespace nbl::game::params {

bool Init(const std::wstring& root);  // reads data/poopreign/params.json
// Finds the tables (call once the game has loaded its regulation; cheap to retry). Returns how many verified.
int Locate(std::string* report = nullptr);
bool Ready(const std::string& param);  // located and every sample check matched
std::vector<int> RowIds(const std::string& param);
std::optional<int64_t> Get(const std::string& param, int row, const std::string& field);
std::optional<float> GetFloat(const std::string& param, int row, const std::string& field);
bool Set(const std::string& param, int row, const std::string& field, int64_t value);
int RestoreAll();  // writes back every original value; returns the number of fields restored
size_t Changed();  // fields currently differing from the vanilla value

}  // namespace nbl::game::params
