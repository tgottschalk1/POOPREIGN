#pragma once
// Thread-safe line logger. Every line is flushed immediately so the log survives a game crash.
#include <format>
#include <string>
#include <string_view>

namespace nbl::platform::log {

void Init(const std::wstring& path);
void Write(std::string_view level, std::string_view message);

template <typename... Args>
void Info(std::format_string<Args...> fmt, Args&&... args) {
    Write("INFO ", std::format(fmt, std::forward<Args>(args)...));
}
template <typename... Args>
void Warn(std::format_string<Args...> fmt, Args&&... args) {
    Write("WARN ", std::format(fmt, std::forward<Args>(args)...));
}
template <typename... Args>
void Error(std::format_string<Args...> fmt, Args&&... args) {
    Write("ERROR", std::format(fmt, std::forward<Args>(args)...));
}

}  // namespace nbl::platform::log
