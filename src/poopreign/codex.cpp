#include "poopreign/codex.hpp"

#include <atomic>
#include <chrono>
#include <format>
#include <fstream>
#include <thread>
#include <windows.h>
#include <winhttp.h>
#include <nlohmann/json.hpp>
#include "platform/log.hpp"

#pragma comment(lib, "winhttp.lib")

namespace nbl::poopreign::codex {
namespace {
namespace fs = std::filesystem;
std::mutex g_mutex;
Store g_store;
Sent g_sent;
fs::path g_file, g_out;
std::string g_version;
std::wstring g_url;
std::atomic<uint64_t> g_off{0};

void Write() { if (!g_store.Save(g_file)) platform::log::Warn("codex: could not save {}", g_file.string()); }
bool ToClipboard(const std::string& text) {
    std::wstring w(size_t(MultiByteToWideChar(CP_UTF8, 0, text.data(), int(text.size()), nullptr, 0)), 0);
    MultiByteToWideChar(CP_UTF8, 0, text.data(), int(text.size()), w.data(), int(w.size()));
    if (!OpenClipboard(nullptr)) return false;
    EmptyClipboard();
    const HGLOBAL mem = GlobalAlloc(GMEM_MOVEABLE, (w.size() + 1) * 2);
    if (mem) {
        std::memcpy(GlobalLock(mem), w.c_str(), (w.size() + 1) * 2);
        GlobalUnlock(mem);
        if (!SetClipboardData(CF_UNICODETEXT, mem)) GlobalFree(mem);
    }
    CloseClipboard();
    return mem != nullptr;
}
// The report as {"content": text}; such services take about 2000 characters at a time
bool Post(const std::wstring& url, const std::string& text, std::string& why) {
    URL_COMPONENTS c{sizeof(c)};
    wchar_t host[256]{}, path[2048]{};
    c.lpszHostName = host, c.dwHostNameLength = 255, c.lpszUrlPath = path, c.dwUrlPathLength = 2047;
    if (!WinHttpCrackUrl(url.c_str(), 0, 0, &c)) { why = "the address is not valid"; return false; }
    const HINTERNET session = WinHttpOpen(L"POOPREIGN", WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY, nullptr, nullptr, 0);
    if (session) WinHttpSetTimeouts(session, 5000, 5000, 8000, 8000);
    const HINTERNET server = session ? WinHttpConnect(session, host, c.nPort, 0) : nullptr;
    bool ok = server != nullptr;
    for (size_t at = 0; ok && at < text.size();) {
        size_t n = std::min<size_t>(1800, text.size() - at);
        while (at + n < text.size() && (uint8_t(text[at + n]) & 0xC0) == 0x80) --n;  // not through the middle of a character
        const auto body = nlohmann::json{{"content", text.substr(at, n)}}.dump(-1, ' ', false, nlohmann::json::error_handler_t::replace);
        at += n;
        const HINTERNET request = WinHttpOpenRequest(server, L"POST", path, nullptr, nullptr, nullptr, c.nScheme == INTERNET_SCHEME_HTTPS ? WINHTTP_FLAG_SECURE : 0);
        DWORD code = 0, size = sizeof(code);
        ok = request && WinHttpSendRequest(request, L"Content-Type: application/json", DWORD(-1), const_cast<char*>(body.data()), DWORD(body.size()), DWORD(body.size()), 0) &&
             WinHttpReceiveResponse(request, nullptr) &&
             WinHttpQueryHeaders(request, WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER, nullptr, &code, &size, nullptr) && code >= 200 && code < 300;
        if (!ok) why = code ? std::format("the server answered {}", code) : "no connection";
        if (request) WinHttpCloseHandle(request);
    }
    if (server) WinHttpCloseHandle(server);
    if (session) WinHttpCloseHandle(session);
    return ok;
}
}  // namespace

void Init(const std::wstring& root, std::string version) {
    std::lock_guard lock(g_mutex);
    g_file = fs::path(root) / "state/codex.json", g_out = fs::path(root) / "feedback", g_version = std::move(version);
    g_store.Load(g_file);
    g_off = g_store.off;
    try {
        std::ifstream in(fs::path(root) / "data/codex/feedback.json", std::ios::binary);
        if (in) { const auto url = nlohmann::json::parse(in).value("url", std::string()); g_url.assign(url.begin(), url.end()); }
    } catch (const std::exception& e) { platform::log::Warn("codex: feedback.json: {}", e.what()); }
    platform::log::Info("codex: off mask {:x}, {} notes, sending {}", g_store.off, g_store.notes.size(), g_url.empty() ? "to a file" : "to an address");
}
Store Get() { std::lock_guard lock(g_mutex); return g_store; }
void SetOff(bool weapons, int bit, bool off) {
    if (bit < 0 || (weapons && bit == 0)) return;
    std::lock_guard lock(g_mutex);
    if (off) g_store.off |= Mask(weapons, bit); else g_store.off &= ~Mask(weapons, bit);
    Write();
}
void SetAll(uint64_t off) { std::lock_guard lock(g_mutex); g_store.off = off & ~Mask(true, 0); Write(); }
void Flag(Note n) { std::lock_guard lock(g_mutex); g_store.Put(std::move(n)); Write(); }
void Unflag(std::string_view key) { std::lock_guard lock(g_mutex); g_store.Remove(key); Write(); }
void Use(uint64_t mask) { if (g_off.exchange(mask) != mask) platform::log::Info("codex: this run plays with off mask {:x}", mask); }
uint64_t Off() { return g_off.load(); }
bool Allowed(std::string_view id) { const int b = Group(id); return b < 0 || !(Off() & Mask(false, b)); }
bool Online() { std::lock_guard lock(g_mutex); return !g_url.empty(); }
Sent Status() { std::lock_guard lock(g_mutex); return g_sent; }

void Send() {
    std::string text;
    std::wstring url;
    fs::path file;
    {
        std::lock_guard lock(g_mutex);
        if (g_sent.busy || g_store.notes.empty()) return;
        g_sent = {true, false, "Sending..."};
        text = g_store.Report(g_version), url = g_url;
        const auto now = std::chrono::floor<std::chrono::seconds>(std::chrono::current_zone()->to_local(std::chrono::system_clock::now()));
        file = g_out / std::format("POOPREIGN feedback {:%Y-%m-%d %H-%M-%S}.txt", now);
    }
    std::thread([text, url, file] {
        std::error_code ec;
        fs::create_directories(file.parent_path(), ec);
        bool saved = false;
        if (std::ofstream out(file, std::ios::binary); out) out << text, saved = bool(out.flush());
        const bool copied = ToClipboard(text);
        std::string why;
        const bool posted = !url.empty() && Post(url, text, why);
        std::lock_guard lock(g_mutex);
        g_sent.busy = false, g_sent.ok = url.empty() ? saved || copied : posted;
        const std::string kept = saved ? "Saved in the feedback folder of the mod" + std::string(copied ? " and copied: paste it into a message to the developer." : ".")
                                       : copied ? "Copied: paste it into a message to the developer." : "The notes could not be saved.";
        g_sent.text = posted ? "Sent to the developer. Thank you!" : url.empty() ? kept : "Not sent (" + why + "). " + kept;
        if (posted) { for (auto& n : g_store.notes) n.sent = true; Write(); }
        platform::log::Info("codex: feedback: {}", g_sent.text);
    }).detach();
}
}  // namespace nbl::poopreign::codex
