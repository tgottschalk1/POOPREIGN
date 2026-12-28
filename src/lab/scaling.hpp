#pragma once
#include <cstdint>
#include <optional>
#include <string>
#include <vector>

namespace nbl::lab::scaling {
void Init(const std::wstring& root);
std::optional<std::vector<int32_t>> Capture(uintptr_t actor);
bool Apply(uintptr_t actor, const std::vector<int32_t>& effects);
}
