#include "platform/d3d12_overlay.hpp"
#include "platform/model_picture.hpp"

#include <windows.h>
#include <d3d12.h>
#include <Xinput.h>
#include <dxgi1_4.h>
#include <MinHook.h>
#include <imgui.h>
#include <imgui_impl_dx12.h>
#include <imgui_impl_win32.h>

#include <algorithm>
#include <array>
#include <optional>
#include <atomic>
#include <cmath>
#include <cstring>
#include <deque>
#include <string>
#include <format>
#include <chrono>
#include <condition_variable>
#include <thread>
#include <fstream>
#include <future>
#include <mutex>
#include <unordered_map>
#include <vector>

#include "platform/log.hpp"

namespace nbl::platform::overlay {

namespace {

using PresentFn = HRESULT(STDMETHODCALLTYPE*)(IDXGISwapChain*, UINT, UINT);
using Present1Fn = HRESULT(STDMETHODCALLTYPE*)(IDXGISwapChain1*, UINT, UINT, const DXGI_PRESENT_PARAMETERS*);
using ResizeBuffersFn = HRESULT(STDMETHODCALLTYPE*)(IDXGISwapChain*, UINT, UINT, UINT, DXGI_FORMAT, UINT);
using ExecuteCommandListsFn = void(STDMETHODCALLTYPE*)(ID3D12CommandQueue*, UINT, ID3D12CommandList* const*);

PresentFn g_origPresent = nullptr;
Present1Fn g_origPresent1 = nullptr;
ResizeBuffersFn g_origResize = nullptr;
ExecuteCommandListsFn g_origExecute = nullptr;

DrawFn g_draw = nullptr;
std::atomic<bool> g_visible{true};
std::atomic<bool> g_mouseInput{false};
std::atomic<bool> g_mouseOverUi{false};
decltype(&SetCursorPos) g_origSetCursorPos = nullptr;
decltype(&ClipCursor) g_origClipCursor = nullptr;
BOOL WINAPI HkSetCursorPos(int x, int y) {
    return g_mouseInput.load() ? TRUE : g_origSetCursorPos(x, y);
}
BOOL WINAPI HkClipCursor(const RECT* rect) {
    return g_origClipCursor(g_mouseInput.load() ? nullptr : rect);
}
std::atomic<HWND> g_hwnd{nullptr};
std::atomic<bool> g_rendering{false};
std::atomic<bool> g_failed{false};
std::atomic<ID3D12CommandQueue*> g_queue{nullptr};
std::mutex g_renderMutex;

struct FrameContext {
    ID3D12CommandAllocator* allocator = nullptr;
    ID3D12Resource* backBuffer = nullptr;
    D3D12_CPU_DESCRIPTOR_HANDLE rtv{};
    D3D12_CPU_DESCRIPTOR_HANDLE worldRtv{};  // sRGB view
    UINT64 fenceValue = 0;
    // World effects pass: per-frame upload ring for vertices + indices.
    ID3D12Resource* worldUpload = nullptr;
    void* worldMapped = nullptr;
    size_t worldCapacity = 0;
};

ID3D12Device* g_device = nullptr;
IDXGISwapChain3* g_swap3 = nullptr;
ID3D12DescriptorHeap* g_rtvHeap = nullptr;
ID3D12DescriptorHeap* g_srvHeap = nullptr;
ID3D12GraphicsCommandList* g_cmdList = nullptr;
ID3D12Fence* g_fence = nullptr;
HANDLE g_fenceEvent = nullptr;
UINT64 g_fenceCounter = 0;
std::vector<FrameContext> g_frames;
DXGI_FORMAT g_format = DXGI_FORMAT_R8G8B8A8_UNORM;
bool g_imguiReady = false;
ImFont* g_hudFont = nullptr;
ImFont* g_bossFont = nullptr;
std::string g_bossFontPath;

// --- SRV descriptor allocator for ImGui (fixed heap, simple free list) ------------------------------------
constexpr UINT kSrvCount = 4096;  // ImGui font + HUD textures
UINT g_srvIncrement = 0;
std::vector<UINT> g_srvFree;

void SrvAlloc(ImGui_ImplDX12_InitInfo*, D3D12_CPU_DESCRIPTOR_HANDLE* cpu, D3D12_GPU_DESCRIPTOR_HANDLE* gpu) {
    const UINT idx = g_srvFree.back();
    g_srvFree.pop_back();
    cpu->ptr = g_srvHeap->GetCPUDescriptorHandleForHeapStart().ptr + static_cast<SIZE_T>(idx) * g_srvIncrement;
    gpu->ptr = g_srvHeap->GetGPUDescriptorHandleForHeapStart().ptr + static_cast<UINT64>(idx) * g_srvIncrement;
}
void SrvFree(ImGui_ImplDX12_InitInfo*, D3D12_CPU_DESCRIPTOR_HANDLE cpu, D3D12_GPU_DESCRIPTOR_HANDLE) {
    const UINT idx = static_cast<UINT>((cpu.ptr - g_srvHeap->GetCPUDescriptorHandleForHeapStart().ptr) / g_srvIncrement);
    g_srvFree.push_back(idx);
}

void WaitForGpu() {
    if (!g_fence || !g_queue.load()) return;
    const UINT64 v = ++g_fenceCounter;
    if (SUCCEEDED(g_queue.load()->Signal(g_fence, v)) && g_fence->GetCompletedValue() < v) {
        g_fence->SetEventOnCompletion(v, g_fenceEvent);
        WaitForSingleObject(g_fenceEvent, 2000);
    }
}

void ReleaseBackBuffers() {
    for (auto& f : g_frames) {
        if (f.backBuffer) f.backBuffer->Release();
        f.backBuffer = nullptr;
    }
}

std::array<std::atomic<ID3D12Resource*>, 8> g_swapBuffers{};  // the swap chain's buffers (UI capture hooks compare)
bool IsSwapBuffer(const ID3D12Resource* r) {
    if (!r) return false;
    for (const auto& b : g_swapBuffers) if (b.load() == r) return true;
    return false;
}
DXGI_FORMAT WorldFormat() {
    return g_format == DXGI_FORMAT_R8G8B8A8_UNORM ? DXGI_FORMAT_R8G8B8A8_UNORM_SRGB
         : g_format == DXGI_FORMAT_B8G8R8A8_UNORM ? DXGI_FORMAT_B8G8R8A8_UNORM_SRGB : g_format;
}
bool CreateBackBuffers() {
    const UINT rtvSize = g_device->GetDescriptorHandleIncrementSize(D3D12_DESCRIPTOR_HEAP_TYPE_RTV);
    D3D12_CPU_DESCRIPTOR_HANDLE h = g_rtvHeap->GetCPUDescriptorHandleForHeapStart();
    for (UINT i = 0; i < g_frames.size(); ++i) {
        if (FAILED(g_swap3->GetBuffer(i, IID_PPV_ARGS(&g_frames[i].backBuffer)))) return false;
        if (i < g_swapBuffers.size()) g_swapBuffers[i] = g_frames[i].backBuffer;
        g_frames[i].rtv = h;
        g_device->CreateRenderTargetView(g_frames[i].backBuffer, nullptr, h);
        h.ptr += rtvSize;
        // the world pass blends in linear light through an sRGB view of the same buffer
        D3D12_RENDER_TARGET_VIEW_DESC rd{};
        rd.Format = WorldFormat();
        rd.ViewDimension = D3D12_RTV_DIMENSION_TEXTURE2D;
        g_frames[i].worldRtv = h;
        g_device->CreateRenderTargetView(g_frames[i].backBuffer, &rd, h);
        h.ptr += rtvSize;
    }
    return true;
}

bool InitOnSwapChain(IDXGISwapChain* swap) {
    if (FAILED(swap->QueryInterface(IID_PPV_ARGS(&g_swap3)))) return false;
    if (FAILED(swap->GetDevice(IID_PPV_ARGS(&g_device)))) return false;
    DXGI_SWAP_CHAIN_DESC desc{};
    swap->GetDesc(&desc);
    g_format = desc.BufferDesc.Format;
    const UINT buffers = desc.BufferCount;
    g_frames.assign(buffers, {});

    D3D12_DESCRIPTOR_HEAP_DESC rtvDesc{D3D12_DESCRIPTOR_HEAP_TYPE_RTV, buffers * 2, D3D12_DESCRIPTOR_HEAP_FLAG_NONE, 0};
    if (FAILED(g_device->CreateDescriptorHeap(&rtvDesc, IID_PPV_ARGS(&g_rtvHeap)))) return false;
    D3D12_DESCRIPTOR_HEAP_DESC srvDesc{D3D12_DESCRIPTOR_HEAP_TYPE_CBV_SRV_UAV, kSrvCount,
                                       D3D12_DESCRIPTOR_HEAP_FLAG_SHADER_VISIBLE, 0};
    if (FAILED(g_device->CreateDescriptorHeap(&srvDesc, IID_PPV_ARGS(&g_srvHeap)))) return false;
    g_srvIncrement = g_device->GetDescriptorHandleIncrementSize(D3D12_DESCRIPTOR_HEAP_TYPE_CBV_SRV_UAV);
    for (UINT i = kSrvCount; i > 0; --i) g_srvFree.push_back(i - 1);

    for (auto& f : g_frames)
        if (FAILED(g_device->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&f.allocator))))
            return false;
    if (FAILED(g_device->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, g_frames[0].allocator, nullptr,
                                           IID_PPV_ARGS(&g_cmdList))))
        return false;
    g_cmdList->Close();
    if (FAILED(g_device->CreateFence(0, D3D12_FENCE_FLAG_NONE, IID_PPV_ARGS(&g_fence)))) return false;
    g_fenceEvent = CreateEventW(nullptr, FALSE, FALSE, nullptr);
    if (!CreateBackBuffers()) return false;

    IMGUI_CHECKVERSION();
    ImGui::CreateContext();
    ImGuiIO& io = ImGui::GetIO();
    io.IniFilename = nullptr;
    io.LogFilename = nullptr;
    // Display-only: never take the mouse or change the game's cursor.
    io.ConfigFlags |= ImGuiConfigFlags_NoMouse | ImGuiConfigFlags_NoMouseCursorChange | ImGuiConfigFlags_NoKeyboard;
    ImGui::StyleColorsDark();
    ImGui::GetStyle().Alpha = 0.95f;
    io.Fonts->AddFontDefault();
    if (!g_bossFontPath.empty() && GetFileAttributesA(g_bossFontPath.c_str()) != INVALID_FILE_ATTRIBUTES) {
        ImFontConfig cfg;
        // Scaleform's 24 px is an em size. ImGui/STB instead normalizes to
        // ascent + descent: the original Agmena metrics are 1040 + 427 / 1024.
        cfg.ExtraSizeScale = 1467.f / 1024.f;
        g_bossFont = io.Fonts->AddFontFromFileTTF(g_bossFontPath.c_str(), 28.0f, &cfg);
    }
    // Keep the developer menu's font separate from the game's serif boss labels.
    for (const char* f : {"C:/Windows/Fonts/GARA.TTF", "C:/Windows/Fonts/georgia.ttf", "C:/Windows/Fonts/times.ttf"}) {
        if (g_bossFont) break;
        if (GetFileAttributesA(f) == INVALID_FILE_ATTRIBUTES) continue;
        g_bossFont = io.Fonts->AddFontFromFileTTF(f, 28.0f);
        if (g_bossFont) break;
    }
    // BTD's HUD uses a fat cartoon face; the closest stock Windows fonts are Arial Black / Segoe UI Black.
    for (const char* f : {"C:/Windows/Fonts/ariblk.ttf", "C:/Windows/Fonts/seguibl.ttf", "C:/Windows/Fonts/impact.ttf"}) {
        if (GetFileAttributesA(f) == INVALID_FILE_ATTRIBUTES) continue;
        g_hudFont = io.Fonts->AddFontFromFileTTF(f, 22.0f);
        if (g_hudFont) {
            log::Info("overlay: HUD font {}", f);
            break;
        }
    }
    if (!ImGui_ImplWin32_Init(desc.OutputWindow)) return false;
    g_hwnd = desc.OutputWindow;

    ImGui_ImplDX12_InitInfo info;
    info.Device = g_device;
    info.CommandQueue = g_queue.load();
    info.NumFramesInFlight = static_cast<int>(buffers);
    info.RTVFormat = g_format;
    info.DSVFormat = DXGI_FORMAT_UNKNOWN;
    info.SrvDescriptorHeap = g_srvHeap;
    info.SrvDescriptorAllocFn = &SrvAlloc;
    info.SrvDescriptorFreeFn = &SrvFree;
    if (!ImGui_ImplDX12_Init(&info)) return false;
    g_imguiReady = true;
    log::Info("overlay: ImGui initialised on swap chain ({} buffers, format {}, hwnd 0x{:X})", buffers,
              static_cast<int>(g_format), reinterpret_cast<uintptr_t>(desc.OutputWindow));
    return true;
}

// --- HUD textures ------------------------------------------------------------------------------------------
struct TexEntry {
    enum class State : uint8_t { Queued, Ready, Failed } state = State::Queued;
    ID3D12Resource* resource = nullptr;
    D3D12_CPU_DESCRIPTOR_HANDLE cpu{};
    D3D12_GPU_DESCRIPTOR_HANDLE gpu{};
    int w = 0, h = 0;
};
struct PendingUpload {
    std::wstring path;
};
struct RetiredUpload {
    ID3D12Resource* buffer;
    UINT64 fence;
};
std::unordered_map<std::wstring, TexEntry> g_textures;
std::unordered_map<std::wstring, std::vector<uint8_t>> g_memoryPixels;  // in-memory textures (key -> w,h + RGBA)
std::deque<std::wstring> g_textureQueue;
std::vector<RetiredUpload> g_retired;
struct RetiredSrv { D3D12_CPU_DESCRIPTOR_HANDLE cpu; UINT64 fence; };
std::vector<RetiredSrv> g_retiredSrv;

// Files are read and copied into upload memory by a loader thread; the render thread only records the GPU copies, in
// slices. Reading a 64 MB atlas inside Present used to stall the game for a tenth of a second (2026-12-24).
struct LoadedTexture {
    std::wstring path;
    ID3D12Resource *texture = nullptr, *upload = nullptr;  // both null: the file was refused
    DXGI_FORMAT format = DXGI_FORMAT_R8G8B8A8_UNORM;
    UINT w = 0, h = 0, pitch = 0, row = 0;                 // row: copied so far
};
struct TextureAsk { bool release; std::vector<std::wstring> paths; };
constexpr UINT64 kCopyPerFrame = 16u << 20, kWaitingMost = 256u << 20;
std::mutex g_loadMutex;                    // guards the four below
std::condition_variable g_loadWake;
std::deque<std::wstring> g_loadQueue;
std::vector<LoadedTexture> g_loaded;
UINT64 g_loadedBytes = 0;                  // upload memory not handed to the GPU yet
std::mutex g_askMutex;
std::vector<TextureAsk> g_asks;
std::deque<LoadedTexture> g_copying;       // render thread

bool CreateTextureResources(LoadedTexture& t, const uint8_t* pixels, UINT texel) {
    D3D12_HEAP_PROPERTIES def{D3D12_HEAP_TYPE_DEFAULT}, up{D3D12_HEAP_TYPE_UPLOAD};
    D3D12_RESOURCE_DESC td{};
    td.Dimension = D3D12_RESOURCE_DIMENSION_TEXTURE2D;
    td.Width = t.w;
    td.Height = t.h;
    td.DepthOrArraySize = 1;
    td.MipLevels = 1;
    td.Format = t.format;
    td.SampleDesc.Count = 1;
    if (FAILED(g_device->CreateCommittedResource(&def, D3D12_HEAP_FLAG_NONE, &td, D3D12_RESOURCE_STATE_COPY_DEST, nullptr, IID_PPV_ARGS(&t.texture)))) return false;
    t.pitch = (t.w * texel + D3D12_TEXTURE_DATA_PITCH_ALIGNMENT - 1) & ~(D3D12_TEXTURE_DATA_PITCH_ALIGNMENT - 1);
    D3D12_RESOURCE_DESC bd{};
    bd.Dimension = D3D12_RESOURCE_DIMENSION_BUFFER;
    bd.Width = UINT64(t.pitch) * t.h;
    bd.Height = 1;
    bd.DepthOrArraySize = 1;
    bd.MipLevels = 1;
    bd.SampleDesc.Count = 1;
    bd.Layout = D3D12_TEXTURE_LAYOUT_ROW_MAJOR;
    uint8_t* mapped = nullptr;
    if (FAILED(g_device->CreateCommittedResource(&up, D3D12_HEAP_FLAG_NONE, &bd, D3D12_RESOURCE_STATE_GENERIC_READ, nullptr, IID_PPV_ARGS(&t.upload))) ||
        FAILED(t.upload->Map(0, nullptr, reinterpret_cast<void**>(&mapped)))) {
        t.texture->Release();
        if (t.upload) t.upload->Release();
        t.texture = t.upload = nullptr;
        return false;
    }
    for (UINT y = 0; y < t.h; ++y) std::memcpy(mapped + size_t(y) * t.pitch, pixels + size_t(y) * t.w * texel, size_t(t.w) * texel);
    t.upload->Unmap(0, nullptr);
    return true;
}

LoadedTexture LoadTextureFile(const std::wstring& path) {
    LoadedTexture t;
    t.path = path;
    uint32_t w = 0, h = 0;
    std::ifstream in(path, std::ios::binary);
    char magic[4]{};
    in.read(magic, 4);
    if (in && std::memcmp(magic, "PMDL", 4) == 0) {  // a model of the codex (tools/codex/models.py): its picture follows the mesh
        uint32_t head[5]{};
        in.read(reinterpret_cast<char*>(head), sizeof(head));
        if (!in || head[0] != 1 || head[1] > 65535 || head[2] > 200000 || !head[3] || !head[4] || head[3] > 4096 || head[4] > 4096) return t;
        in.seekg(std::streamoff(24 + 24 + size_t(head[1]) * 32 + size_t(head[2]) * 2));
        std::vector<uint8_t> pixels(size_t(head[3]) * head[4] * 4);
        in.read(reinterpret_cast<char*>(pixels.data()), static_cast<std::streamsize>(pixels.size()));
        if (!in) return t;
        BrightenModel(pixels);
        t.w = head[3], t.h = head[4];
        CreateTextureResources(t, pixels.data(), 4);
        return t;
    }
    in.read(reinterpret_cast<char*>(&w), 4);
    in.read(reinterpret_cast<char*>(&h), 4);
    if (!in || std::memcmp(magic, "ETDI", 4) != 0 || w == 0 || h == 0 || w > 4096 || h > 4096) return t;
    std::vector<uint8_t> pixels(size_t(w) * h * 4);
    in.read(reinterpret_cast<char*>(pixels.data()), static_cast<std::streamsize>(pixels.size()));
    if (!in) return t;
    t.w = w;
    t.h = h;
    UINT texel = 4;
    if (path.ends_with(L"_mask.etdi")) {  // a white silhouette: keep its alpha alone, a quarter of the memory
        bool white = true;
        for (size_t i = 0; i < pixels.size() && white; i += 4) white = pixels[i] == 255 && pixels[i + 1] == 255 && pixels[i + 2] == 255;
        if (white) {
            for (size_t i = 0, n = pixels.size() / 4; i < n; i++) pixels[i] = pixels[i * 4 + 3];
            texel = 1;
            t.format = DXGI_FORMAT_R8_UNORM;
        }
    }
    CreateTextureResources(t, pixels.data(), texel);
    return t;
}

void LoaderThread() {
    SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_BELOW_NORMAL);
    for (;;) {
        std::wstring path;
        {
            std::unique_lock lock(g_loadMutex);
            g_loadWake.wait(lock, [] { return !g_loadQueue.empty() && g_loadedBytes < kWaitingMost; });
            path = std::move(g_loadQueue.front());
            g_loadQueue.pop_front();
        }
        LoadedTexture t;
        try { t = LoadTextureFile(path); } catch (const std::exception&) { t = {}; t.path = path; }
        std::lock_guard lock(g_loadMutex);
        g_loadedBytes += UINT64(t.pitch) * t.h;
        g_loaded.push_back(std::move(t));
    }
}

// Render thread. `first`: something on screen waits for it.
void QueueTexture(const std::wstring& path, bool first) {
    g_textures.emplace(path, TexEntry{});
    if (g_memoryPixels.contains(path)) { g_textureQueue.push_back(path); return; }
    static bool started = false;
    if (!started) { started = true; std::thread(LoaderThread).detach(); }
    { std::lock_guard lock(g_loadMutex); if (first) g_loadQueue.push_front(path); else g_loadQueue.push_back(path); }
    g_loadWake.notify_one();
}

void ServiceTextureAsks() {
    std::vector<TextureAsk> asks;
    { std::lock_guard lock(g_askMutex); asks.swap(g_asks); }
    for (const auto& ask : asks) {
        if (!ask.release) {
            for (const auto& path : ask.paths) if (!g_textures.contains(path)) QueueTexture(path, false);
            continue;
        }
        const std::wstring& prefix = ask.paths.front();
        size_t freed = 0;
        {
            std::lock_guard lock(g_loadMutex);
            std::erase_if(g_loadQueue, [&](const auto& path) { return path.starts_with(prefix); });
        }
        std::erase_if(g_textures, [&](auto& item) {
            if (!item.first.starts_with(prefix)) return false;
            TexEntry& e = item.second;
            if (e.resource) {  // the last submitted frame may still draw it
                g_retired.push_back({e.resource, g_fenceCounter});
                g_retiredSrv.push_back({e.cpu, g_fenceCounter});
                freed++;
            }
            return true;       // still loading: AdoptLoaded drops the result
        });
        log::Info("overlay: {} textures of a finished fight released, {} slots free", freed, g_srvFree.size());
    }
}

void DropLoaded(LoadedTexture& t, UINT64 fence) {
    { std::lock_guard lock(g_loadMutex); g_loadedBytes -= UINT64(t.pitch) * t.h; }
    g_loadWake.notify_one();
    if (t.upload) g_retired.push_back({t.upload, fence});
}

// Records this frame's share of the copies into the (reset, open) command list.
void RecordTextureUploads(int budget) {
    while (budget-- > 0 && !g_textureQueue.empty()) {  // small in-memory textures
        const std::wstring path = g_textureQueue.front();
        g_textureQueue.pop_front();
        const auto mem = g_memoryPixels.find(path);
        LoadedTexture t;
        t.path = path;
        if (mem != g_memoryPixels.end() && mem->second.size() > 8) {
            std::memcpy(&t.w, mem->second.data(), 4);
            std::memcpy(&t.h, mem->second.data() + 4, 4);
            if (t.w && t.h && mem->second.size() == 8 + size_t(t.w) * t.h * 4) CreateTextureResources(t, mem->second.data() + 8, 4);
        }
        { std::lock_guard lock(g_loadMutex); g_loadedBytes += UINT64(t.pitch) * t.h; }
        g_copying.push_front(std::move(t));
    }
    {
        std::lock_guard lock(g_loadMutex);
        for (auto& t : g_loaded) g_copying.push_back(std::move(t));
        g_loaded.clear();
    }
    UINT64 left = kCopyPerFrame;
    while (!g_copying.empty() && left > 0) {
        LoadedTexture& t = g_copying.front();
        const auto it = g_textures.find(t.path);
        if (it == g_textures.end() || it->second.resource || !t.texture || g_srvFree.size() < 16) {  // released meanwhile, twice, refused or no slot
            if (it != g_textures.end() && !it->second.resource) it->second.state = TexEntry::State::Failed;
            if (t.texture && g_srvFree.size() < 16) log::Warn("overlay: no texture slot left, a texture is not drawn");
            if (t.texture) g_retired.push_back({t.texture, g_fenceCounter + 1});
            DropLoaded(t, g_fenceCounter + 1);
            g_copying.pop_front();
            continue;
        }
        const UINT rows = UINT(std::min<UINT64>(t.h - t.row, std::max<UINT64>(1, left / t.pitch)));
        D3D12_TEXTURE_COPY_LOCATION dst{t.texture, D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX, {}};
        D3D12_TEXTURE_COPY_LOCATION src{t.upload, D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT, {}};
        src.PlacedFootprint.Footprint = {t.format, t.w, t.h, 1, t.pitch};
        const D3D12_BOX box{0, t.row, 0, t.w, t.row + rows, 1};
        g_cmdList->CopyTextureRegion(&dst, 0, t.row, 0, &src, &box);
        t.row += rows;
        left -= std::min<UINT64>(left, UINT64(rows) * t.pitch);
        if (t.row < t.h) break;
        D3D12_RESOURCE_BARRIER b{};
        b.Type = D3D12_RESOURCE_BARRIER_TYPE_TRANSITION;
        b.Transition.pResource = t.texture;
        b.Transition.Subresource = D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES;
        b.Transition.StateBefore = D3D12_RESOURCE_STATE_COPY_DEST;
        b.Transition.StateAfter = D3D12_RESOURCE_STATE_PIXEL_SHADER_RESOURCE;
        g_cmdList->ResourceBarrier(1, &b);
        TexEntry& e = it->second;
        SrvAlloc(nullptr, &e.cpu, &e.gpu);
        D3D12_SHADER_RESOURCE_VIEW_DESC sd{};
        sd.Format = t.format;
        sd.ViewDimension = D3D12_SRV_DIMENSION_TEXTURE2D;
        sd.Shader4ComponentMapping = t.format == DXGI_FORMAT_R8_UNORM
            ? D3D12_ENCODE_SHADER_4_COMPONENT_MAPPING(D3D12_SHADER_COMPONENT_MAPPING_FORCE_VALUE_1, D3D12_SHADER_COMPONENT_MAPPING_FORCE_VALUE_1,
                                                      D3D12_SHADER_COMPONENT_MAPPING_FORCE_VALUE_1, D3D12_SHADER_COMPONENT_MAPPING_FROM_MEMORY_COMPONENT_0)
            : D3D12_DEFAULT_SHADER_4_COMPONENT_MAPPING;
        sd.Texture2D.MipLevels = 1;
        g_device->CreateShaderResourceView(t.texture, &sd, e.cpu);
        e.resource = t.texture;
        e.w = int(t.w);
        e.h = int(t.h);
        e.state = TexEntry::State::Ready;  // usable from the next frame (after this list executes)
        DropLoaded(t, g_fenceCounter + 1);
        g_copying.pop_front();
    }
}

void ReleaseRetiredUploads() {
    const UINT64 done = g_fence ? g_fence->GetCompletedValue() : 0;
    std::erase_if(g_retired, [&](const RetiredUpload& r) {
        if (r.fence > done) return false;
        r.buffer->Release();
        return true;
    });
    std::erase_if(g_retiredSrv, [&](const RetiredSrv& r) {
        if (r.fence > done) return false;
        SrvFree(nullptr, r.cpu, {});
        return true;
    });
}

// We do not hook the game's WndProc; in TD mode the mouse is fed to ImGui from the OS cursor each frame.
// The wheel only exists as a message: a low-level hook on its own thread while a menu is open
std::atomic<int> g_wheel{0};
LRESULT CALLBACK WheelHook(int code, WPARAM wp, LPARAM lp) {
    if (code == HC_ACTION && wp == WM_MOUSEWHEEL) g_wheel += short(HIWORD(reinterpret_cast<const MSLLHOOKSTRUCT*>(lp)->mouseData));
    return CallNextHookEx(nullptr, code, wp, lp);
}
void WatchWheel(bool on) {
    static DWORD thread = 0;
    if (on && !thread) {
        const HANDLE h = CreateThread(nullptr, 0, [](void*) -> DWORD {
            const HHOOK hook = SetWindowsHookExW(WH_MOUSE_LL, WheelHook, GetModuleHandleW(nullptr), 0);
            MSG m;
            while (GetMessageW(&m, nullptr, 0, 0) > 0) {}
            if (hook) UnhookWindowsHookEx(hook);
            return 0;
        }, nullptr, 0, &thread);
        if (h) CloseHandle(h);
    } else if (!on && thread && PostThreadMessageW(thread, WM_QUIT, 0, 0)) thread = 0;
}
void FeedMouse() {
    WatchWheel(g_mouseInput.load());
    ImGuiIO& io = ImGui::GetIO();
    if (!g_mouseInput.load()) {
        io.ConfigFlags |= ImGuiConfigFlags_NoMouse | ImGuiConfigFlags_NoKeyboard;
        io.MouseDrawCursor = false;
        return;
    }
    io.ConfigFlags &= ~(ImGuiConfigFlags_NoMouse | ImGuiConfigFlags_NoKeyboard);
    io.MouseDrawCursor = true;  // software cursor, visible whatever the game does with the OS cursor
    POINT p{};
    RECT client{};
    const HWND hwnd = g_hwnd.load();
    if (GetCursorPos(&p) && ScreenToClient(hwnd, &p) && GetClientRect(hwnd, &client) &&
        client.right > client.left && client.bottom > client.top) {
        // A resized window can present a larger, unchanged swap-chain surface.
        // Draw coordinates use that surface, so clicks must use it as well.
        io.AddMousePosEvent(static_cast<float>(p.x) * io.DisplaySize.x / static_cast<float>(client.right - client.left),
                            static_cast<float>(p.y) * io.DisplaySize.y / static_cast<float>(client.bottom - client.top));
    }
    HWND fg = GetForegroundWindow();
    DWORD pid = 0;
    if (fg) GetWindowThreadProcessId(fg, &pid);
    const bool focused = pid == GetCurrentProcessId();
    io.AddMouseButtonEvent(0, focused && (GetAsyncKeyState(VK_LBUTTON) & 0x8000) != 0);
    io.AddMouseButtonEvent(1, focused && (GetAsyncKeyState(VK_RBUTTON) & 0x8000) != 0);
    if (const int wheel = g_wheel.exchange(0); wheel && focused) io.AddMouseWheelEvent(0, float(wheel) / WHEEL_DELTA);
    // No WndProc hook means the Win32 backend cannot receive text messages.
    // Feed physical keys as well as the mouse so catalog search is usable.
    static bool previous[256]{};
    const bool shift = focused && (GetAsyncKeyState(VK_SHIFT) & 0x8000);
    const bool ctrl = focused && (GetAsyncKeyState(VK_CONTROL) & 0x8000);
    io.AddKeyEvent(ImGuiMod_Shift, shift);
    io.AddKeyEvent(ImGuiMod_Ctrl, ctrl);
    for (int vk = 0; vk < 256; ++vk) {
        const bool down = focused && (GetAsyncKeyState(vk) & 0x8000);
        ImGuiKey key = ImGuiKey_None;
        if (vk >= 'A' && vk <= 'Z') key = static_cast<ImGuiKey>(ImGuiKey_A + vk - 'A');
        if (vk >= '0' && vk <= '9') key = static_cast<ImGuiKey>(ImGuiKey_0 + vk - '0');
        if (vk == VK_BACK) key = ImGuiKey_Backspace;
        if (vk == VK_DELETE) key = ImGuiKey_Delete;
        if (vk == VK_LEFT) key = ImGuiKey_LeftArrow;
        if (vk == VK_RIGHT) key = ImGuiKey_RightArrow;
        if (vk == VK_HOME) key = ImGuiKey_Home;
        if (vk == VK_END) key = ImGuiKey_End;
        if (vk == VK_RETURN) key = ImGuiKey_Enter;
        if (vk == VK_ESCAPE) key = ImGuiKey_Escape;
        if (vk == VK_UP) key = ImGuiKey_UpArrow;
        if (vk == VK_DOWN) key = ImGuiKey_DownArrow;
        if (vk == VK_TAB) key = ImGuiKey_Tab;
        if (key != ImGuiKey_None) io.AddKeyEvent(key, down);
        if (down && !previous[vk] && io.WantTextInput && !ctrl) {
            BYTE keys[256]{};
            for (const int held : {VK_SHIFT, VK_MENU, VK_CONTROL}) if (GetAsyncKeyState(held) & 0x8000) keys[held] = 0x80;
            if (GetKeyState(VK_CAPITAL) & 1) keys[VK_CAPITAL] = 1;
            wchar_t typed[4]{};
            const HKL layout = GetKeyboardLayout(GetWindowThreadProcessId(hwnd, nullptr));
            const int n = ToUnicodeEx(UINT(vk), MapVirtualKeyExW(UINT(vk), MAPVK_VK_TO_VSC, layout), keys, typed, 4, 4, layout);  // 4: leaves the game's dead keys alone
            for (int c = 0; c < n; ++c) if (typed[c] >= 32) io.AddInputCharacterUTF16(typed[c]);
        }
        previous[vk] = down;
    }
}


// --- Scene depth capture: the RoR2 world pass is occluded by the game's geometry --------------------------------------
// The effects draw at Present, after the game's frame, so they need the scene depth. The game's depth-stencil views are
// recorded at creation (ID3D12Device::CreateDepthStencilView); the view bound with the largest screen-shaped depth
// buffer (OMSetRenderTargets) is the scene depth. When a game command list transitions it out of DEPTH_WRITE
// (ResourceBarrier), a copy into our own texture is recorded on that same list (the state is known there); the world
// pass samples the copy and fades effects behind geometry (soft particles).
using CreateDsvFn = void(STDMETHODCALLTYPE*)(ID3D12Device*, ID3D12Resource*, const D3D12_DEPTH_STENCIL_VIEW_DESC*, D3D12_CPU_DESCRIPTOR_HANDLE);
using BarrierFn = void(STDMETHODCALLTYPE*)(ID3D12GraphicsCommandList*, UINT, const D3D12_RESOURCE_BARRIER*);
using OmSetFn = void(STDMETHODCALLTYPE*)(ID3D12GraphicsCommandList*, UINT, const D3D12_CPU_DESCRIPTOR_HANDLE*, BOOL, const D3D12_CPU_DESCRIPTOR_HANDLE*);
CreateDsvFn g_origCreateDsv = nullptr;
BarrierFn g_origBarrier = nullptr;
OmSetFn g_origOmSet = nullptr;
std::mutex g_depthMutex;
std::unordered_map<SIZE_T, ID3D12Resource*> g_dsvRes;  // DSV CPU handle -> candidate resource (AddRef'd)
std::atomic<ID3D12Resource*> g_sceneDepth{nullptr};  // holds its own reference (written under g_depthMutex only)
std::atomic<bool> g_depthEnabled{true};
std::atomic<UINT64> g_presentFrame{1}, g_depthCopyFrame{0};  // one copy per presented frame
// Which DEPTH_WRITE -> read transition of a frame is copied: the game writes the scene depth in several passes per
// frame (log "scene depth passes"); the first one may hold only part of the scene (terrain without characters).
// >= 0: that pass index; -1: every pass (the last one executed wins).
std::atomic<int> g_depthPass{0};  // pass 0 holds terrain + characters (2026-11-20 check); -1 = every pass (~70 copies/frame: debug only)
std::atomic<int> g_framePasses{0};   // transitions seen since the last Present
std::atomic<UINT64> g_groundAsked{0};    // present frame of the last ground probe
std::atomic<bool> g_groundWanted{false};  // a ground probe was asked for recently (the CPU readback runs only then)
std::atomic<bool> g_depthView{false};  // debug: draw the copied scene depth full screen (lab ror2depth view)
std::atomic<UINT> g_backW{0}, g_backH{0};
ID3D12Resource* g_depthCopy = nullptr;                  // our copy (COPY_DEST between frames)
ID3D12Resource* g_depthCopySrc = nullptr;               // the scene depth the copy was made for
DXGI_FORMAT g_depthSrvFormat = DXGI_FORMAT_UNKNOWN;
std::atomic<bool> g_depthCopied{false};
std::atomic<int> g_depthLogs{0};
UINT g_depthSlot = UINT_MAX;
ID3D12Resource* g_depthSlotFor = nullptr;
// --- Ground probe: every few frames the scene depth copy is read back to the CPU (half resolution) with the camera of
// that frame; GroundProbe marches a vertical ray through it (procedural feet: Clay Dunestrider legs, lab::ground).
ID3D12Resource* g_depthReadback = nullptr;
size_t g_readbackSize = 0;
D3D12_PLACED_SUBRESOURCE_FOOTPRINT g_readbackFoot{};
UINT64 g_readbackFence = 0;   // > 0: a copy is in flight until the fence reaches it
float g_readbackCam[17] = {}; // camera (16) + near of the in-flight copy
int g_readbackFrames = 0;
std::mutex g_groundMutex;
std::vector<float> g_groundDepth;  // half-resolution reversed-Z depth
int g_groundW = 0, g_groundH = 0;
float g_groundCam[17] = {};
UINT64 g_groundStamp = 0;
using CreateRtvFn = void(STDMETHODCALLTYPE*)(ID3D12Device*, ID3D12Resource*, const D3D12_RENDER_TARGET_VIEW_DESC*, D3D12_CPU_DESCRIPTOR_HANDLE);
using DrawIdxFn = void(STDMETHODCALLTYPE*)(ID3D12GraphicsCommandList*, UINT, UINT, UINT, INT, UINT);
CreateRtvFn g_origCreateRtv = nullptr;
DrawIdxFn g_origDrawIdx = nullptr;
std::mutex g_uiMutex;
struct RtvInfo { ID3D12Resource* res; UINT64 w; UINT h; };
std::unordered_map<SIZE_T, RtvInfo> g_rtvRes;                              // 8-bit RTV handle -> resource
// The HUD layer candidate bound as render target 0 by the list this thread records (a list records on one thread at a
// time; no lock on the draw path until an indexed draw really goes into it)
thread_local ID3D12GraphicsCommandList* t_uiList = nullptr;
thread_local ID3D12Resource* t_ui = nullptr;
std::atomic<bool> g_preUiView{false};  // debug: show the HUD layer (lab ror2depth preui)
// The game swaps between a few HUD layers (two seen): each keeps one reference and one SRV slot
struct UiLayer { ID3D12Resource* res = nullptr; UINT slot = UINT_MAX; };
UiLayer g_uiLayers[8];
UiLayer* g_uiLayer = nullptr;          // the one drawn last
std::atomic<bool> g_uiMask{true};

DXGI_FORMAT DepthTypeless(DXGI_FORMAT f, DXGI_FORMAT* srv) {
    switch (f) {
    case DXGI_FORMAT_D32_FLOAT: case DXGI_FORMAT_R32_TYPELESS: case DXGI_FORMAT_R32_FLOAT:
        *srv = DXGI_FORMAT_R32_FLOAT; return DXGI_FORMAT_R32_TYPELESS;
    case DXGI_FORMAT_D16_UNORM: case DXGI_FORMAT_R16_TYPELESS:
        *srv = DXGI_FORMAT_R16_UNORM; return DXGI_FORMAT_R16_TYPELESS;
    case DXGI_FORMAT_D32_FLOAT_S8X24_UINT: case DXGI_FORMAT_R32G8X24_TYPELESS:  // planar: the depth plane only
        *srv = DXGI_FORMAT_R32_FLOAT; return DXGI_FORMAT_R32_TYPELESS;
    default: return DXGI_FORMAT_UNKNOWN;  // planar depth-stencil formats: not copied (single-plane only)
    }
}
bool SceneShaped(const D3D12_RESOURCE_DESC& d) {
    DXGI_FORMAT srv;
    if (d.Dimension != D3D12_RESOURCE_DIMENSION_TEXTURE2D || d.DepthOrArraySize != 1 || d.SampleDesc.Count != 1 || d.Width < 640) return false;
    if (DepthTypeless(d.Format, &srv) == DXGI_FORMAT_UNKNOWN) return false;
    const UINT bw = g_backW.load(), bh = g_backH.load();
    const double aspect = double(d.Width) / double(d.Height);
    const double want = bw && bh ? double(bw) / double(bh) : 16.0 / 9.0;
    return std::abs(aspect - want) < want * .04;
}

void STDMETHODCALLTYPE HkCreateDsv(ID3D12Device* dev, ID3D12Resource* res, const D3D12_DEPTH_STENCIL_VIEW_DESC* desc, D3D12_CPU_DESCRIPTOR_HANDLE h) {
    g_origCreateDsv(dev, res, desc, h);
    if (!res) return;
    const D3D12_RESOURCE_DESC d = res->GetDesc();
    if (g_depthLogs.fetch_add(1) < 24)
        log::Info("overlay: depth view {}x{} format {} array {} samples {}", d.Width, d.Height, int(d.Format), d.DepthOrArraySize, d.SampleDesc.Count);
    std::lock_guard lock(g_depthMutex);
    auto it = g_dsvRes.find(h.ptr);
    if (!SceneShaped(d)) {
        if (it != g_dsvRes.end()) { it->second->Release(); g_dsvRes.erase(it); }
        return;
    }
    res->AddRef();
    if (it != g_dsvRes.end()) { it->second->Release(); it->second = res; }
    else g_dsvRes[h.ptr] = res;
}

ID3D12GraphicsCommandList* OwnList();
void STDMETHODCALLTYPE HkOmSet(ID3D12GraphicsCommandList* list, UINT n, const D3D12_CPU_DESCRIPTOR_HANDLE* rtvs, BOOL single,
                               const D3D12_CPU_DESCRIPTOR_HANDLE* dsv) {
    g_origOmSet(list, n, rtvs, single, dsv);
    if (g_origDrawIdx) {
        ID3D12Resource* ui = nullptr;
        if (n >= 1 && rtvs && list != OwnList()) {
            std::lock_guard lock(g_uiMutex);
            const auto it = g_rtvRes.find(rtvs[0].ptr);
            if (it != g_rtvRes.end() && it->second.w == g_backW.load() && it->second.h == g_backH.load() && !IsSwapBuffer(it->second.res)) ui = it->second.res;
        }
        t_uiList = list;
        t_ui = ui;
    }
    if (!dsv) return;
    std::lock_guard lock(g_depthMutex);
    const auto it = g_dsvRes.find(dsv->ptr);
    if (it == g_dsvRes.end()) return;
    ID3D12Resource* cur = g_sceneDepth.load();
    if (cur == it->second) return;
    const D3D12_RESOURCE_DESC nd = it->second->GetDesc();
    const bool bigger = !cur || nd.Width * nd.Height >= cur->GetDesc().Width * cur->GetDesc().Height;
    if (bigger) {
        // own reference: a reused view handle releases the map's one, and the pointer is read again on every later switch
        it->second->AddRef();
        g_sceneDepth = it->second;
        if (cur) cur->Release();
        log::Info("overlay: scene depth {}x{} format {}", nd.Width, nd.Height, int(nd.Format));
    }
}

void CopySceneDepth(ID3D12GraphicsCommandList* list, ID3D12Resource* res, D3D12_RESOURCE_STATES state) {
    std::lock_guard lock(g_depthMutex);
    const D3D12_RESOURCE_DESC d = res->GetDesc();
    const D3D12_RESOURCE_DESC have = g_depthCopy ? g_depthCopy->GetDesc() : D3D12_RESOURCE_DESC{};
    DXGI_FORMAT srvFmt = DXGI_FORMAT_UNKNOWN;
    const DXGI_FORMAT want = DepthTypeless(d.Format, &srvFmt);
    // keyed by shape, not by resource: the game alternates equal depth buffers (no re-creation per switch)
    if (!g_depthCopy || have.Width != d.Width || have.Height != d.Height || have.Format != want) {
        ID3D12Device* dev = nullptr;
        if (FAILED(res->GetDevice(IID_PPV_ARGS(&dev)))) return;
        D3D12_RESOURCE_DESC cd = d;
        cd.Format = DepthTypeless(d.Format, &g_depthSrvFormat);
        cd.Flags = D3D12_RESOURCE_FLAG_NONE;
        cd.Alignment = 0;
        D3D12_HEAP_PROPERTIES heap{D3D12_HEAP_TYPE_DEFAULT};
        ID3D12Resource* copy = nullptr;
        const HRESULT hr = dev->CreateCommittedResource(&heap, D3D12_HEAP_FLAG_NONE, &cd, D3D12_RESOURCE_STATE_COPY_DEST, nullptr, IID_PPV_ARGS(&copy));
        dev->Release();
        if (FAILED(hr)) { log::Warn("overlay: depth copy texture failed (0x{:X})", unsigned(hr)); return; }
        // the previous copy may still be referenced by an in-flight frame: keep it (one leak per resolution change)
        g_depthCopy = copy;
        g_depthCopySrc = res;
        g_depthCopied = false;
        log::Info("overlay: depth copy {}x{} srv format {}", d.Width, d.Height, int(g_depthSrvFormat));
    }
    // Only the depth plane (subresource 0), whose state the game's own barrier just set: the stencil plane is
    // transitioned separately by the game and may be in another state.
    D3D12_RESOURCE_BARRIER b[2]{};
    b[0].Type = D3D12_RESOURCE_BARRIER_TYPE_TRANSITION;
    b[0].Transition = {res, 0, state, D3D12_RESOURCE_STATE_COPY_SOURCE};
    g_origBarrier(list, 1, b);
    if (d.Format == DXGI_FORMAT_D32_FLOAT_S8X24_UINT || d.Format == DXGI_FORMAT_R32G8X24_TYPELESS) {
        // planar depth-stencil: copy plane 0 (depth, R32) into the single-plane copy
        D3D12_TEXTURE_COPY_LOCATION dst{g_depthCopy, D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX, {}};
        D3D12_TEXTURE_COPY_LOCATION src{res, D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX, {}};
        dst.SubresourceIndex = 0;
        src.SubresourceIndex = 0;
        list->CopyTextureRegion(&dst, 0, 0, 0, &src, nullptr);
    } else list->CopyResource(g_depthCopy, res);
    b[0].Transition = {res, 0, D3D12_RESOURCE_STATE_COPY_SOURCE, state};
    g_origBarrier(list, 1, b);
    g_depthCopied = true;
}

// --- HUD layer: the world pass draws at Present, after the game's HUD. The game draws HUD and menus (indexed) into a
// screen-sized R8G8B8A8 layer of their own and merges it into the back buffer with its last quad (probe 2026-12-24).
// The world pass reads that layer's alpha (1 = no HUD there) and fades under it. The layer stays a shader resource until the next frame.

void STDMETHODCALLTYPE HkCreateRtv(ID3D12Device* dev, ID3D12Resource* res, const D3D12_RENDER_TARGET_VIEW_DESC* desc, D3D12_CPU_DESCRIPTOR_HANDLE h) {
    g_origCreateRtv(dev, res, desc, h);
    std::lock_guard lock(g_uiMutex);
    if (res) {
        const D3D12_RESOURCE_DESC d = res->GetDesc();
        const DXGI_FORMAT view = desc && desc->Format != DXGI_FORMAT_UNKNOWN ? desc->Format : d.Format;
        if (d.Dimension == D3D12_RESOURCE_DIMENSION_TEXTURE2D && d.SampleDesc.Count == 1 && view == DXGI_FORMAT_R8G8B8A8_UNORM) {
            g_rtvRes[h.ptr] = {res, d.Width, d.Height};
            return;
        }
    }
    g_rtvRes.erase(h.ptr);
}

void AfterIndexedDraw(ID3D12GraphicsCommandList* list) {
    if (t_uiList != list || !t_ui) return;
    std::lock_guard lock(g_uiMutex);
    if (!g_uiLayer || g_uiLayer->res != t_ui) {
        UiLayer* layer = nullptr;
        for (auto& l : g_uiLayers) if (l.res == t_ui || !l.res) { layer = &l; break; }
        if (layer && !layer->res) {
            t_ui->AddRef();
            layer->res = t_ui;
            const D3D12_RESOURCE_DESC d = t_ui->GetDesc();
            log::Info("overlay: HUD layer {} {}x{} format {} flags {}", layer - g_uiLayers, d.Width, d.Height, int(d.Format), int(d.Flags));
        }
        if (layer) g_uiLayer = layer;  // table full (many resolution changes): the last known layer stays
    }
    t_ui = nullptr;  // once per bind
}

void STDMETHODCALLTYPE HkDrawIdx(ID3D12GraphicsCommandList* list, UINT i, UINT inst, UINT si, INT bv, UINT sinst) {
    g_origDrawIdx(list, i, inst, si, bv, sinst);
    AfterIndexedDraw(list);
}

void STDMETHODCALLTYPE HkBarrier(ID3D12GraphicsCommandList* list, UINT n, const D3D12_RESOURCE_BARRIER* b) {
    g_origBarrier(list, n, b);
    ID3D12Resource* scene = g_sceneDepth.load();
    if (!scene || !b || list->GetType() != D3D12_COMMAND_LIST_TYPE_DIRECT) return;
    for (UINT i = 0; i < n; i++) {
        if (b[i].Type != D3D12_RESOURCE_BARRIER_TYPE_TRANSITION || b[i].Transition.pResource != scene) continue;
        const auto before = b[i].Transition.StateBefore, after = b[i].Transition.StateAfter;
        static std::atomic<int> logged{0};
        if (logged.fetch_add(1) < 16)
            log::Info("overlay: scene depth barrier 0x{:X} -> 0x{:X} flags {} sub {}", unsigned(before), unsigned(after), int(b[i].Flags),
                      b[i].Transition.Subresource);
        // complete transitions only (a split barrier's BEGIN / END halves leave the resource in transit between them)
        // depth plane leaving DEPTH_WRITE for a read-only state (depth read / shader resource): the opaque scene is done
        constexpr auto kRead = D3D12_RESOURCE_STATE_DEPTH_READ | D3D12_RESOURCE_STATE_NON_PIXEL_SHADER_RESOURCE | D3D12_RESOURCE_STATE_PIXEL_SHADER_RESOURCE;
        const UINT sub = b[i].Transition.Subresource;
        if (b[i].Flags == D3D12_RESOURCE_BARRIER_FLAG_NONE && before == D3D12_RESOURCE_STATE_DEPTH_WRITE && after != 0 &&
            (after & ~kRead) == 0 && (sub == 0 || sub == D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES)) {
            const int pass = g_framePasses.fetch_add(1), want = g_depthPass.load();
            if (want < 0 || pass == want) CopySceneDepth(list, scene, after);
        }
    }
}

// ---------------------------------------------------------------------------
// World effects pass (RoR2 Cloud Remap). Pixel math follows Hopoo's shader as
// decompiled from the owner's RoR2 install (docs/ROR2_SOURCE_RUNTIME_PLAN.md).
const char* kWorldHlsl = R"(
cbuffer Frame : register(b0) { float4 camRight; float4 camUp; float4 camForward; float4 camPos; };
cbuffer Mat : register(b1) { float4 tint; float4 p1; float4 p2; float4 scroll; float4 mainST; float4 c1ST; float4 c2ST; float4 fxLight; };
Texture2D tMain : register(t0); Texture2D tCloud1 : register(t1); Texture2D tCloud2 : register(t2); Texture2D tRemap : register(t3); Texture2D tNormal : register(t4);
Texture2D tDepth : register(t5);
Texture2D tHud : register(t6);
cbuffer Depth : register(b2) { float4 depthInfo; float4 lightPos; };  // lightPos.w > 0: HUD mask on (frame-wide; xyz per draw)  // (depth px per screen px x, y, near, on); per draw: the light
SamplerState sWrap : register(s0); SamplerState sClamp : register(s1);
struct VSIn { float3 pos : POSITION; float2 uv : TEXCOORD0; float4 col : COLOR0; float s : TEXCOORD3; };
struct PSIn { float4 pos : SV_Position; float2 uv : TEXCOORD0; float4 col : COLOR0; float depth : TEXCOORD1; float3 wpos : TEXCOORD2; float s : TEXCOORD3; };
PSIn VS(VSIn i) {
    // camRight.w = tan(fov/2), camUp.w = aspect, camForward.w = time (as game::Project)
    float3 d = i.pos - camPos.xyz;
    float x = dot(d, camRight.xyz), y = dot(d, camUp.xyz), z = dot(d, camForward.xyz);
    PSIn o;
    o.pos = float4(x / (camRight.w * camUp.w), y / camRight.w, z * 0.5, z);
    o.uv = i.uv; o.col = i.col; o.depth = z; o.wpos = i.pos; o.s = i.s;
    return o;
}
// RoR2 renders in linear light (PlayerSettings m_ActiveColorSpace 1): its colour textures are sRGB, HDR tints are linear
// already. Shade() returns linear display light; the sRGB render target view encodes it and blends in linear.
float3 Lin(float3 c) { return c <= 0.04045 ? c / 12.92 : pow(max((c + 0.055) / 1.055, 0), 2.4); }
// RoR2's base grading profile: ACES (RRT + ODT fit), +0.74 EV. Bright saturated colours roll off toward white.
float3 Tone(float3 c) {
    c = max(c, 0) * 1.67;
    c = float3(dot(c, float3(0.59719, 0.35458, 0.04823)), dot(c, float3(0.07600, 0.90834, 0.01566)), dot(c, float3(0.02840, 0.13383, 0.83777)));
    c = (c * (c + 0.0245786) - 0.000090537) / (c * (0.983729 * c + 0.4329510) + 0.238081);
    c = float3(dot(c, float3(1.60475, -0.53108, -0.07367)), dot(c, float3(-0.10208, 1.10813, -0.00605)), dot(c, float3(-0.00327, -0.07276, 1.07602)));
    return saturate(c);
}
float4 Remap(float x) { float4 r = tRemap.Sample(sClamp, float2(saturate(x), 0.5)); return float4(Lin(r.rgb), r.a); }
// Unity counts texture v from the bottom, our images from the top: tiling, offset, scroll and the cloud warp all run
// in Unity's space and flip only at the sample.
float4 Tex(Texture2D tex, float2 uv) { return tex.Sample(sWrap, float2(uv.x, 1.0 - uv.y)); }
// RoR2's distance fog over dark opaque effects, fitted to lab shots (golemplains 2026-12-22: Titan fist 7,13,32 up
// close, Beetle Guard spikes 35,33,44 at 8 m). Without it the deferred browns come out pure black.
float3 Haze(float3 c, float z) { return lerp(c, float3(0.10, 0.10, 0.16), 0.13 * saturate(z / 8.0)); }
float4 Shade(PSIn i) {
    float2 uv = float2(i.uv.x, 1.0 - i.uv.y);
    uint flags = (uint)p1.y;
    if (flags & 1024) {  // debug: the copied scene depth (lab ror2depth view)
        if (depthInfo.w <= 0) return float4(1, 0, 1, 1);
        float d = tDepth.Load(int3(i.pos.xy * depthInfo.xy, 0)).r;
        float sceneZ = d > 1e-7 ? depthInfo.z / d : 1e9;
        float g = 1.0 - saturate(sceneZ / 60.0);
        return float4(Lin(g.xxx), 1);
    }
    float4 vc = i.col;
    // Comfort deviation: particles dissolve inside ~2 m of the camera (Nightreign's camera sits close to the
    // player; RoR2 effects landing on the player otherwise fill the screen).
    float nearFade = saturate((i.depth - 0.4) / 1.6);
    vc.a *= nearFade;
    if (flags & 8192) {  // laid out on the screen (flat_world.hpp): as the 2D layer shows it, no grading
        float4 t = tMain.Sample(sClamp, i.uv) * vc;
        return float4(Lin(t.rgb), saturate(t.a));
    }
    if (flags & 16) {  // Legacy Shaders/Particles/Additive: 2 * tint * vertex colour * texture
        float4 t = Tex(tMain, uv * mainST.xy + mainST.zw);
        t.rgb = Lin(t.rgb);
        float4 o = 2.0 * tint * vc * t;
        o.rgb = Tone(o.rgb * nearFade);
        o.a = saturate(o.a);
        return o;
    }
    if (flags & 32) {
        // Opaque Cloud Remap (decompiled matOpaqueDust): alpha = main x cloud1 x cloud2 x vertex alpha^2 x tint.a,
        // cutout at _Cutoff after _AlphaBoost, albedo = ramp(alpha) x tint x vertex colour, deferred-lit with
        // _NormalTex. Vertex alpha (colour over lifetime) is what dissolves the dust as it ages.
        float t = camForward.w / 20.0;  // Unity _Time.x
        float va = i.col.a;
        float ao = Tex(tMain, uv * mainST.xy + mainST.zw).a * va;
        ao *= Tex(tCloud1, uv * c1ST.xy + c1ST.zw + t * scroll.xy).a;
        ao *= Tex(tCloud2, uv * c2ST.xy + c2ST.zw + t * scroll.zw).a;
        ao *= p1.x * va * tint.a;
        float xo = ao * 4.0 * p2.x * saturate((i.depth - 1.0) / 3.0);  // comfort: dissolve over 1-4 m from the camera
        clip(xo - p2.z);
        float4 r = Remap(xo);  // no ramp: Unity's default grey (0.212 linear), which is what greys RoR2's 1.5-tinted dust
        float3 albedo = saturate(tint.rgb * r.rgb * i.col.rgb);  // GBuffer albedo is 8-bit (RoR2 tints of 1.5 clip)
        // _NormalTex (Unity UnpackNormal: x = r * a, y = g), strength p2.w; billboard tangent frame from the camera
        float3 n = float3(0, 0, 1);
        if (p2.w > 0) {
            float4 nt = Tex(tNormal, uv * mainST.xy + mainST.zw);
            float2 xy = float2(nt.r * nt.a, nt.g) * 2.0 - 1.0;
            float3 tn = float3(xy, sqrt(1.0 - saturate(dot(xy, xy))));
            n = normalize(lerp(float3(0, 0, 1), tn, p2.w));
        }
        float3 nw = normalize(camRight.xyz * n.x + camUp.xyz * n.y - camForward.xyz * n.z);
        float3 sun = normalize(float3(0.35, 0.85, 0.4));
        // the effect's own point light, deferred-style: Unity attenuation x N.L of this pixel's (normal-mapped,
        // camera-facing) normal. Smoke in front of its explosion faces away from the light and stays dark (the Clay
        // pot's black goo), smoke beyond it lights up (the Greater Wisp's mint-green cloud).
        float3 lit = fxLight.rgb;
        if (fxLight.w > 0) {
            float3 dv = lightPos.xyz - i.wpos;
            float r2 = dot(dv, dv) / (fxLight.w * fxLight.w);
            lit = r2 < 1 ? fxLight.rgb * (1.0 / (1.0 + 25.0 * r2)) * saturate(5.0 * (1.0 - r2)) * saturate(dot(nw, normalize(dv))) : 0;
        }
        // _EmissionColor (its own GBuffer target: the worm's orange magma), packed RGB8 in p1.z x p1.w
        uint e = (uint)p1.z;
        float3 emis = float3(e & 255, (e >> 8) & 255, e >> 16) / 255.0 * p1.w;
        float3 o = albedo * (0.35 + 0.60 * saturate(dot(nw, sun)) + lit) + emis;  // scene light stand-in + the effect's own light
        return float4(Haze(Tone(o), i.depth), 1);
    }
    if (flags & 64) {
        // RoR2 lit surface (Hopoo deferred Standard: projectile models, shards, the Titan's fist): albedo x tint x the
        // vertex colour, which carries a fixed sun's Lambert term; opaque. Flag 128: no albedo texture.
        float3 alb = (flags & 128) ? float3(1, 1, 1) : Lin(Tex(tMain, uv * mainST.xy + mainST.zw).rgb);
        if (flags & 256) {
            // FRESNEL_EMISSION (decompiled Hopoo Deferred Standard): GBuffer albedo = albedo x _Color x
            // (1 + _FresnelBoost x Ramp(pow(N.V x mask, _FresnelPower))); vertex g = N.V, r = the sun term
            float fx = pow(saturate(vc.g), p2.z);
            float3 ramp = Remap(fx).rgb;
            float3 gb = saturate(alb * tint.rgb * (1.0 + p2.y * ramp));
            return float4(Haze(Tone(gb * (vc.r + fxLight.rgb)), i.depth), 1);
        }
        float3 la = saturate(alb * tint.rgb);
        return float4(Haze(Tone(la * (vc.rgb + fxLight.rgb)), i.depth), 1);
    }
    if (flags & 512) {
        // Cloud Intersection Remap (decompiled matJellyfishLightningSphere / matNullifierExplosionAreaIndicatorSoft):
        // a = main.a x tint.a x vertex a x cloud1.a x cloud2.a x 4 x _AlphaBoost x _ExternalAlpha;
        // soft = pow(saturate((sceneZ - z) x _InvFade), _SoftPower); rim (vertex r) = pow(1 - |N.V|, _RimPower) x _RimStrength;
        // x = saturate((rim - soft + 1) x a x _IntersectionStrength); out = Remap(x) x tint, rgb x _Boost
        float t = camForward.w / 20.0;
        float ia = Tex(tMain, uv * mainST.xy + mainST.zw).a * tint.a * vc.a * nearFade;
        ia *= Tex(tCloud1, uv * c1ST.xy + c1ST.zw + t * scroll.xy).a;
        ia *= Tex(tCloud2, uv * c2ST.xy + c2ST.zw + t * scroll.zw).a;
        ia *= 4.0 * p2.x * p1.x;
        float soft = 1;
        if (p2.z > 0 && depthInfo.w > 0) {
            float d = tDepth.Load(int3(i.pos.xy * depthInfo.xy, 0)).r;
            float sceneZ = d > 1e-7 ? depthInfo.z / d : 1e9;
            soft = pow(saturate((sceneZ - i.depth) * p2.z), p2.w);
        }
        float ix = saturate((vc.r - soft + 1.0) * ia * p2.y);
        float4 ic = Remap(ix) * tint;
        return float4(Tone(ic.rgb * p1.w), saturate(ic.a));
    }
    // Cloud Remap, as decompiled per variant (2026-12-22: 13 programs). Vertex alpha always counts; the x4 belongs to
    // USE_CLOUDS without CLOUDOFFSET; materials without a vertex colour / alpha switch shift the clouds' clock by the
    // particle colour's r + g + b; CLOUDOFFSET warps v by the clouds and multiplies the warped and the plain sample.
    float2 muv = uv * mainST.xy + mainST.zw;
    float4 mt = Tex(tMain, muv);
    float a = mt.a * tint.a * vc.a;
    if (flags & 1) {
        float t = camForward.w / 20.0;  // Unity _Time.x
        if (!(flags & 12)) t += i.col.r + i.col.g + i.col.b;
        float cl = Tex(tCloud1, uv * c1ST.xy + c1ST.zw + t * scroll.xy).a * Tex(tCloud2, uv * c2ST.xy + c2ST.zw + t * scroll.zw).a;
        if (flags & 4096) a *= Tex(tMain, muv + float2(0, (2.0 * cl - 1.0) * p2.z)).a * tint.a * i.col.a;  // p2.z: _DistortionStrength
        else a *= cl * 4.0;
    }
    float x = (a * p2.x + p2.y) * p1.x * p1.z * i.s;  // i.s: FRESNEL
    if (flags & 8) x *= i.col.r;
    float4 c;
    if (flags & 2) c = float4(tint.rgb * Lin(mt.rgb), a * p2.x + p2.y);  // DISABLEREMAP: the texture's own colour
    else c = Remap(x) * tint;
    if (flags & 6) c.rgb *= vc.rgb;  // DISABLEREMAP programs always take the vertex colour
    c.rgb *= p1.w;
    c.rgb = Tone(c.rgb);
    c.a = saturate(c.a);
    return c;
}
// Soft particles against the game's scene depth (reversed Z: depth = near / view z for an infinite far plane).
float4 PS(PSIn i) : SV_Target {
    float occ = 1;
    if (depthInfo.w > 0 && !((uint)p1.y & 3072)) {
        float d = tDepth.Load(int3(i.pos.xy * depthInfo.xy, 0)).r;
        float sceneZ = d > 1e-7 ? depthInfo.z / d : 1e9;
        occ = saturate((sceneZ - i.depth) / 0.4);
        if (occ <= 0) discard;
    }
    if ((uint)p1.y & 2048) {  // debug: the HUD layer, colour left, alpha right
        float4 h = tHud.Load(int3(i.pos.xy, 0));
        return i.pos.x < 960 ? float4(h.rgb, 1) : float4(h.aaa, 1);
    }
    float4 c = Shade(i);
    if ((uint)p1.y & 8192) {
        c.a *= occ * (lightPos.w > 0 ? saturate(tHud.Load(int3(i.pos.xy, 0)).a) : 1);
        return c;
    }
    c *= occ;
    if (lightPos.w > 0 && !((uint)p1.y & 1024)) {
        // HUD / menus: the effect goes under them
        c *= saturate(tHud.Load(int3(i.pos.xy, 0)).a);  // its alpha is what the scene keeps: 1 = no HUD
    }
    return c;
}
)";

ID3D12RootSignature* g_worldRoot = nullptr;
ID3D12PipelineState* g_worldPso[4] = {};
bool g_worldTried = false;
WorldFrame g_worldPending;
bool g_worldHasPending = false;

struct WorldShaders { ID3DBlob *vs = nullptr, *ps = nullptr; };
std::shared_future<WorldShaders> g_worldShaders;

// Runs on its own thread from the start of the game: compiled at the first effect of a fight it cost a 90-100 ms frame.
WorldShaders CompileWorldShaders() {
    using CompileFn = HRESULT(WINAPI*)(LPCVOID, SIZE_T, LPCSTR, const void*, void*, LPCSTR, LPCSTR, UINT, UINT, ID3DBlob**, ID3DBlob**);
    HMODULE compiler = LoadLibraryW(L"d3dcompiler_47.dll");
    auto compile = compiler ? reinterpret_cast<CompileFn>(GetProcAddress(compiler, "D3DCompile")) : nullptr;
    if (!compile) { log::Warn("overlay: world pass disabled (d3dcompiler_47 unavailable)"); return {}; }
    ID3DBlob *vs = nullptr, *ps = nullptr, *errors = nullptr;
    auto build = [&](const char* entry, const char* target, ID3DBlob** out) {
        if (FAILED(compile(kWorldHlsl, strlen(kWorldHlsl), "ror2_world", nullptr, nullptr, entry, target, 0, 0, out, &errors))) {
            log::Warn("overlay: world shader {} failed: {}", entry, errors ? static_cast<const char*>(errors->GetBufferPointer()) : "?");
            if (errors) errors->Release();
            return false;
        }
        return true;
    };
    if (!build("VS", "vs_5_0", &vs) || !build("PS", "ps_5_0", &ps)) { if (vs) vs->Release(); return {}; }
    return {vs, ps};
}

bool CreateWorldPass() {
    if (g_worldTried) return g_worldRoot != nullptr;
    g_worldTried = true;
    const auto [vs, ps] = g_worldShaders.valid() ? g_worldShaders.get() : CompileWorldShaders();
    if (!vs || !ps) return false;

    D3D12_DESCRIPTOR_RANGE ranges[8]{};
    D3D12_ROOT_PARAMETER params[11]{};
    params[0].ParameterType = D3D12_ROOT_PARAMETER_TYPE_32BIT_CONSTANTS;
    params[0].Constants = {0, 0, 16};
    params[0].ShaderVisibility = D3D12_SHADER_VISIBILITY_ALL;
    params[1].ParameterType = D3D12_ROOT_PARAMETER_TYPE_32BIT_CONSTANTS;
    params[1].Constants = {1, 0, 32};
    params[1].ShaderVisibility = D3D12_SHADER_VISIBILITY_PIXEL;
    for (int i = 0; i < 5; i++) {
        ranges[i] = {D3D12_DESCRIPTOR_RANGE_TYPE_SRV, 1, UINT(i), 0, D3D12_DESCRIPTOR_RANGE_OFFSET_APPEND};
        params[2 + i].ParameterType = D3D12_ROOT_PARAMETER_TYPE_DESCRIPTOR_TABLE;
        params[2 + i].DescriptorTable = {1, &ranges[i]};
        params[2 + i].ShaderVisibility = D3D12_SHADER_VISIBILITY_PIXEL;
    }
    params[7].ParameterType = D3D12_ROOT_PARAMETER_TYPE_32BIT_CONSTANTS;  // b2: scene depth info
    params[7].Constants = {2, 0, 8};  // root signature limit: 16 + 32 + 8 constants + 8 tables = 64 DWORDs exactly
    params[7].ShaderVisibility = D3D12_SHADER_VISIBILITY_PIXEL;
    ranges[5] = {D3D12_DESCRIPTOR_RANGE_TYPE_SRV, 1, 5, 0, D3D12_DESCRIPTOR_RANGE_OFFSET_APPEND};  // t5: scene depth
    params[8].ParameterType = D3D12_ROOT_PARAMETER_TYPE_DESCRIPTOR_TABLE;
    params[8].DescriptorTable = {1, &ranges[5]};
    params[8].ShaderVisibility = D3D12_SHADER_VISIBILITY_PIXEL;
    for (int i = 0; i < 2; i++) {  // t6 HUD layer, t7 unused
        ranges[6 + i] = {D3D12_DESCRIPTOR_RANGE_TYPE_SRV, 1, UINT(6 + i), 0, D3D12_DESCRIPTOR_RANGE_OFFSET_APPEND};
        params[9 + i].ParameterType = D3D12_ROOT_PARAMETER_TYPE_DESCRIPTOR_TABLE;
        params[9 + i].DescriptorTable = {1, &ranges[6 + i]};
        params[9 + i].ShaderVisibility = D3D12_SHADER_VISIBILITY_PIXEL;
    }
    D3D12_STATIC_SAMPLER_DESC samplers[2]{};
    for (int i = 0; i < 2; i++) {
        samplers[i].Filter = D3D12_FILTER_MIN_MAG_MIP_LINEAR;
        const auto mode = i == 0 ? D3D12_TEXTURE_ADDRESS_MODE_WRAP : D3D12_TEXTURE_ADDRESS_MODE_CLAMP;
        samplers[i].AddressU = samplers[i].AddressV = samplers[i].AddressW = mode;
        samplers[i].MaxLOD = D3D12_FLOAT32_MAX;
        samplers[i].ShaderRegister = UINT(i);
        samplers[i].ShaderVisibility = D3D12_SHADER_VISIBILITY_PIXEL;
    }
    D3D12_ROOT_SIGNATURE_DESC rs{};
    rs.NumParameters = 11;
    rs.pParameters = params;
    rs.NumStaticSamplers = 2;
    rs.pStaticSamplers = samplers;
    rs.Flags = D3D12_ROOT_SIGNATURE_FLAG_ALLOW_INPUT_ASSEMBLER_INPUT_LAYOUT;
    using SerializeFn = HRESULT(WINAPI*)(const D3D12_ROOT_SIGNATURE_DESC*, D3D_ROOT_SIGNATURE_VERSION, ID3DBlob**, ID3DBlob**);
    auto serialize = reinterpret_cast<SerializeFn>(GetProcAddress(GetModuleHandleW(L"d3d12.dll"), "D3D12SerializeRootSignature"));
    ID3DBlob *sig = nullptr, *errors = nullptr;
    if (!serialize || FAILED(serialize(&rs, D3D_ROOT_SIGNATURE_VERSION_1, &sig, &errors)) ||
        FAILED(g_device->CreateRootSignature(0, sig->GetBufferPointer(), sig->GetBufferSize(), IID_PPV_ARGS(&g_worldRoot)))) {
        log::Warn("overlay: world root signature failed: {}", errors ? static_cast<const char*>(errors->GetBufferPointer()) : "CreateRootSignature");
        if (errors) errors->Release();
        return false;
    }
    sig->Release();

    const D3D12_INPUT_ELEMENT_DESC layout[] = {
        {"POSITION", 0, DXGI_FORMAT_R32G32B32_FLOAT, 0, 0, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
        {"TEXCOORD", 0, DXGI_FORMAT_R32G32_FLOAT, 0, 12, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
        {"COLOR", 0, DXGI_FORMAT_R32G32B32A32_FLOAT, 0, 20, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
        {"TEXCOORD", 3, DXGI_FORMAT_R32_FLOAT, 0, 36, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
    };
    for (int mode = 0; mode < 4; mode++) {
        D3D12_GRAPHICS_PIPELINE_STATE_DESC pd{};
        pd.pRootSignature = g_worldRoot;
        pd.VS = {vs->GetBufferPointer(), vs->GetBufferSize()};
        pd.PS = {ps->GetBufferPointer(), ps->GetBufferSize()};
        pd.InputLayout = {layout, 4};
        pd.PrimitiveTopologyType = D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE;
        pd.NumRenderTargets = 1;
        pd.RTVFormats[0] = WorldFormat();
        pd.SampleDesc.Count = 1;
        pd.SampleMask = UINT_MAX;
        pd.RasterizerState.FillMode = D3D12_FILL_MODE_SOLID;
        pd.RasterizerState.CullMode = D3D12_CULL_MODE_NONE;
        pd.RasterizerState.DepthClipEnable = TRUE;
        pd.DepthStencilState.DepthEnable = FALSE;
        auto& b = pd.BlendState.RenderTarget[0];
        b.BlendEnable = TRUE;
        b.SrcBlend = (mode == 2 || mode == 3) ? D3D12_BLEND_ONE : D3D12_BLEND_SRC_ALPHA;
        b.DestBlend = (mode == 1 || mode == 3) ? D3D12_BLEND_ONE : D3D12_BLEND_INV_SRC_ALPHA;
        b.BlendOp = D3D12_BLEND_OP_ADD;
        b.SrcBlendAlpha = D3D12_BLEND_ZERO;
        b.DestBlendAlpha = D3D12_BLEND_ONE;
        b.BlendOpAlpha = D3D12_BLEND_OP_ADD;
        b.RenderTargetWriteMask = D3D12_COLOR_WRITE_ENABLE_RED | D3D12_COLOR_WRITE_ENABLE_GREEN | D3D12_COLOR_WRITE_ENABLE_BLUE;
        if (FAILED(g_device->CreateGraphicsPipelineState(&pd, IID_PPV_ARGS(&g_worldPso[mode])))) {
            log::Warn("overlay: world pipeline {} failed (format {})", mode, int(g_format));
            return false;
        }
    }
    vs->Release();
    ps->Release();
    log::Info("overlay: world effects pass ready (Cloud Remap, linear light, format {})", int(WorldFormat()));
    return true;
}

void FinishGroundReadback() {
    if (!g_readbackFence || !g_depthReadback || g_fence->GetCompletedValue() < g_readbackFence) return;
    g_readbackFence = 0;
    void* mapped = nullptr;
    D3D12_RANGE range{0, g_readbackSize};
    if (FAILED(g_depthReadback->Map(0, &range, &mapped))) return;
    const auto& fp = g_readbackFoot.Footprint;
    const int w = int(fp.Width / 2), h = int(fp.Height / 2);
    const bool half16 = fp.Format == DXGI_FORMAT_R16_TYPELESS || fp.Format == DXGI_FORMAT_R16_UNORM;
    std::vector<float> img(size_t(w) * size_t(h));
    const auto* base = static_cast<const uint8_t*>(mapped) + g_readbackFoot.Offset;
    for (int y = 0; y < h; y++) {
        const uint8_t* row = base + size_t(y * 2) * fp.RowPitch;
        for (int x = 0; x < w; x++) {
            float d;
            if (half16) d = float(reinterpret_cast<const uint16_t*>(row)[x * 2]) / 65535.f;
            else std::memcpy(&d, row + size_t(x * 2) * 4, 4);
            img[size_t(y) * size_t(w) + size_t(x)] = d;
        }
    }
    D3D12_RANGE none{0, 0};
    g_depthReadback->Unmap(0, &none);
    std::lock_guard lock(g_groundMutex);
    g_groundDepth = std::move(img);
    g_groundW = w;
    g_groundH = h;
    std::memcpy(g_groundCam, g_readbackCam, sizeof(g_groundCam));
    ++g_groundStamp;
}

void RecordWorld(FrameContext& f, UINT width, UINT height) {
    FinishGroundReadback();
    if (!g_worldHasPending) return;
    g_worldHasPending = false;
    WorldFrame& w = g_worldPending;
    if (w.vertices.empty() || w.indices.empty() || w.draws.empty() || !CreateWorldPass()) return;
    if (g_depthView.load() || g_preUiView.load()) {  // lab "ror2depth view": the copied depth as grey (near white, 60 m+ black)
        const float* cam = w.camera;
        const float t = cam[3], asp = cam[7], k = 5.f;
        const unsigned base = unsigned(w.vertices.size());
        for (int c = 0; c < 4; c++) {
            const float ox = ((c & 1) ? 1.f : -1.f) * t * asp * k * 1.05f, oy = ((c & 2) ? 1.f : -1.f) * t * k * 1.05f;
            w.vertices.push_back({cam[12] + cam[8] * k + cam[0] * ox + cam[4] * oy, cam[13] + cam[9] * k + cam[1] * ox + cam[5] * oy,
                                  cam[14] + cam[10] * k + cam[2] * ox + cam[6] * oy, 0, 0, 1, 1, 1, 1});
        }
        WorldDraw dv{};
        dv.material[5] = g_preUiView.load() ? 2048.f : 1024.f;
        dv.first = unsigned(w.indices.size());
        for (unsigned q : {0u, 1u, 3u, 0u, 3u, 2u}) w.indices.push_back(base + q);
        dv.count = 6;
        w.draws.push_back(dv);
    }
    const size_t vbytes = w.vertices.size() * sizeof(WorldVertex), ibytes = w.indices.size() * sizeof(unsigned);
    const size_t need = vbytes + ibytes + 256;
    if (need > f.worldCapacity) {
        if (f.worldUpload) { f.worldUpload->Release(); f.worldUpload = nullptr; }
        f.worldCapacity = 0; f.worldMapped = nullptr;  // stays so when the new one cannot be made
        const size_t cap = std::max<size_t>(need * 2, size_t(4) << 20);
        D3D12_HEAP_PROPERTIES heap{D3D12_HEAP_TYPE_UPLOAD};
        D3D12_RESOURCE_DESC bd{};
        bd.Dimension = D3D12_RESOURCE_DIMENSION_BUFFER;
        bd.Width = cap;
        bd.Height = bd.DepthOrArraySize = bd.MipLevels = 1;
        bd.SampleDesc.Count = 1;
        bd.Layout = D3D12_TEXTURE_LAYOUT_ROW_MAJOR;
        if (FAILED(g_device->CreateCommittedResource(&heap, D3D12_HEAP_FLAG_NONE, &bd, D3D12_RESOURCE_STATE_GENERIC_READ, nullptr,
                                                     IID_PPV_ARGS(&f.worldUpload)))) return;
        D3D12_RANGE none{0, 0};
        if (FAILED(f.worldUpload->Map(0, &none, &f.worldMapped)) || !f.worldMapped) return;
        f.worldCapacity = cap;
    }
    auto* bytes = static_cast<uint8_t*>(f.worldMapped);
    std::memcpy(bytes, w.vertices.data(), vbytes);
    const size_t ioff = (vbytes + 255) & ~size_t(255);
    std::memcpy(bytes + ioff, w.indices.data(), ibytes);
    D3D12_VERTEX_BUFFER_VIEW vbv{f.worldUpload->GetGPUVirtualAddress(), UINT(vbytes), UINT(sizeof(WorldVertex))};
    D3D12_INDEX_BUFFER_VIEW ibv{f.worldUpload->GetGPUVirtualAddress() + ioff, UINT(ibytes), DXGI_FORMAT_R32_UINT};
    D3D12_VIEWPORT vp{0, 0, float(width), float(height), 0, 1};
    D3D12_RECT sc{0, 0, LONG(width), LONG(height)};
    g_cmdList->RSSetViewports(1, &vp);
    g_cmdList->RSSetScissorRects(1, &sc);
    g_cmdList->SetGraphicsRootSignature(g_worldRoot);
    g_cmdList->IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    g_cmdList->IASetVertexBuffers(0, 1, &vbv);
    g_cmdList->IASetIndexBuffer(&ibv);
    g_cmdList->SetGraphicsRoot32BitConstants(0, 16, w.camera, 0);
    const unsigned long long white = WhiteTexture().id, grey = GreyTexture().id;
    // scene depth: the copy recorded on the game's own command list this frame (COPY_DEST between frames)
    float depthInfo[8] = {1, 1, .1f, 0, 50000, 0, 0, 0};
    bool depthBound = false;
    {
        std::lock_guard lock(g_depthMutex);
        if (g_depthEnabled.load() && g_depthCopied.load() && g_depthCopy && w.nearZ > 0) {
            if (g_depthSlotFor != g_depthCopy && !g_srvFree.empty()) {
                if (g_depthSlot == UINT_MAX) { g_depthSlot = g_srvFree.back(); g_srvFree.pop_back(); }
                D3D12_SHADER_RESOURCE_VIEW_DESC sd{};
                sd.Format = g_depthSrvFormat;
                sd.ViewDimension = D3D12_SRV_DIMENSION_TEXTURE2D;
                sd.Shader4ComponentMapping = D3D12_DEFAULT_SHADER_4_COMPONENT_MAPPING;
                sd.Texture2D.MipLevels = 1;
                D3D12_CPU_DESCRIPTOR_HANDLE cpu{g_srvHeap->GetCPUDescriptorHandleForHeapStart().ptr + SIZE_T(g_depthSlot) * g_srvIncrement};
                g_device->CreateShaderResourceView(g_depthCopy, &sd, cpu);
                g_depthSlotFor = g_depthCopy;
            }
            if (g_depthSlotFor == g_depthCopy) {
                const D3D12_RESOURCE_DESC dd = g_depthCopy->GetDesc();
                depthInfo[0] = float(dd.Width) / float(width);
                depthInfo[1] = float(dd.Height) / float(height);
                depthInfo[2] = w.nearZ;
                depthInfo[3] = 1;
                D3D12_RESOURCE_BARRIER db{};
                db.Type = D3D12_RESOURCE_BARRIER_TYPE_TRANSITION;
                db.Transition = {g_depthCopy, D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES, D3D12_RESOURCE_STATE_COPY_DEST, D3D12_RESOURCE_STATE_PIXEL_SHADER_RESOURCE};
                g_cmdList->ResourceBarrier(1, &db);
                depthBound = true;
            }
        }
    }
    g_cmdList->SetGraphicsRoot32BitConstants(7, 8, depthInfo, 0);
    // HUD mask: the alpha of the game's HUD layer
    float uiInfo[4] = {0, 0, 0, 0};
    bool uiBound = false;
    UINT uiSlot = 0;
    {
        std::lock_guard lock(g_uiMutex);
        if ((g_uiMask.load() || g_preUiView.load()) && g_uiLayer) {
            const D3D12_RESOURCE_DESC ud = g_uiLayer->res->GetDesc(), bd = f.backBuffer->GetDesc();
            if (ud.Width == bd.Width && ud.Height == bd.Height) {
                if (g_uiLayer->slot == UINT_MAX && !g_srvFree.empty()) {
                    g_uiLayer->slot = g_srvFree.back();
                    g_srvFree.pop_back();
                    D3D12_SHADER_RESOURCE_VIEW_DESC sd{};
                    sd.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
                    sd.ViewDimension = D3D12_SRV_DIMENSION_TEXTURE2D;
                    sd.Shader4ComponentMapping = D3D12_DEFAULT_SHADER_4_COMPONENT_MAPPING;
                    sd.Texture2D.MipLevels = 1;
                    g_device->CreateShaderResourceView(g_uiLayer->res, &sd, {g_srvHeap->GetCPUDescriptorHandleForHeapStart().ptr + SIZE_T(g_uiLayer->slot) * g_srvIncrement});
                }
                uiBound = g_uiLayer->slot != UINT_MAX;
                uiSlot = g_uiLayer->slot;
                uiInfo[0] = uiBound && g_uiMask.load() ? 1.f : 0.f;
            }
        }
    }
    g_cmdList->SetGraphicsRoot32BitConstants(7, 1, uiInfo, 7);  // b2.lightPos.w
    for (int k = 0; k < 2; k++)
        g_cmdList->SetGraphicsRootDescriptorTable(9 + k, D3D12_GPU_DESCRIPTOR_HANDLE{uiBound
            ? g_srvHeap->GetGPUDescriptorHandleForHeapStart().ptr + UINT64(uiSlot) * g_srvIncrement : white});
    g_cmdList->SetGraphicsRootDescriptorTable(8, D3D12_GPU_DESCRIPTOR_HANDLE{depthBound
        ? g_srvHeap->GetGPUDescriptorHandleForHeapStart().ptr + UINT64(g_depthSlot) * g_srvIncrement : white});
    int bound = -1;
    bool texturesMissing = false;
    for (const WorldDraw& d : w.draws) {
        if (!d.count) continue;
        const int mode = std::clamp(d.blend, 0, 3);
        if (mode != bound) { g_cmdList->SetPipelineState(g_worldPso[mode]); bound = mode; }
        g_cmdList->SetGraphicsRoot32BitConstants(1, 32, d.material, 0);
        g_cmdList->SetGraphicsRoot32BitConstants(7, 3, d.light, 4);  // b2.lightPos.xyz: this draw's point light (w = HUD flag)
        for (int i = 0; i < 5; i++) {
            // unset slots sample Unity's shader defaults: grey for the FX shaders' main / clouds / ramp
            const unsigned long long id = d.textures[i] ? d.textures[i] : (d.greyDefaults && i < 4) ? grey : white;
            if (!id) { texturesMissing = true; break; }
            g_cmdList->SetGraphicsRootDescriptorTable(2 + i, D3D12_GPU_DESCRIPTOR_HANDLE{id});
        }
        if (texturesMissing) break;  // white texture not uploaded yet (the depth copy still returns to COPY_DEST below)
        g_cmdList->DrawIndexedInstanced(d.count, 1, d.first, 0, 0);
    }
    if (depthBound) {
        D3D12_RESOURCE_BARRIER db{};
        db.Type = D3D12_RESOURCE_BARRIER_TYPE_TRANSITION;
        // every 4th frame (none in flight): the depth copy also goes to the CPU for ground probes
        const bool readback = g_groundWanted.load() && !g_readbackFence && ++g_readbackFrames >= 4;
        if (readback) {
            g_readbackFrames = 0;
            const D3D12_RESOURCE_DESC dd = g_depthCopy->GetDesc();
            UINT64 total = 0;
            g_device->GetCopyableFootprints(&dd, 0, 1, 0, &g_readbackFoot, nullptr, nullptr, &total);
            if (!g_depthReadback || g_readbackSize < total) {
                if (g_depthReadback) g_depthReadback->Release();
                g_depthReadback = nullptr;
                D3D12_HEAP_PROPERTIES heap{D3D12_HEAP_TYPE_READBACK};
                D3D12_RESOURCE_DESC bd{};
                bd.Dimension = D3D12_RESOURCE_DIMENSION_BUFFER;
                bd.Width = total;
                bd.Height = bd.DepthOrArraySize = bd.MipLevels = 1;
                bd.SampleDesc.Count = 1;
                bd.Layout = D3D12_TEXTURE_LAYOUT_ROW_MAJOR;
                if (SUCCEEDED(g_device->CreateCommittedResource(&heap, D3D12_HEAP_FLAG_NONE, &bd, D3D12_RESOURCE_STATE_COPY_DEST, nullptr,
                                                                IID_PPV_ARGS(&g_depthReadback)))) g_readbackSize = size_t(total);
            }
            if (g_depthReadback) {
                db.Transition = {g_depthCopy, D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES, D3D12_RESOURCE_STATE_PIXEL_SHADER_RESOURCE, D3D12_RESOURCE_STATE_COPY_SOURCE};
                g_cmdList->ResourceBarrier(1, &db);
                D3D12_TEXTURE_COPY_LOCATION dst{g_depthReadback, D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT, {}};
                dst.PlacedFootprint = g_readbackFoot;
                D3D12_TEXTURE_COPY_LOCATION src{g_depthCopy, D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX, {}};
                src.SubresourceIndex = 0;
                g_cmdList->CopyTextureRegion(&dst, 0, 0, 0, &src, nullptr);
                db.Transition = {g_depthCopy, D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES, D3D12_RESOURCE_STATE_COPY_SOURCE, D3D12_RESOURCE_STATE_COPY_DEST};
                g_cmdList->ResourceBarrier(1, &db);
                std::memcpy(g_readbackCam, w.camera, sizeof(float) * 16);
                g_readbackCam[16] = w.nearZ;
                g_readbackFence = g_fenceCounter + 1;  // RenderFrame signals ++g_fenceCounter after this list
                return;
            }
        }
        db.Transition = {g_depthCopy, D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES, D3D12_RESOURCE_STATE_PIXEL_SHADER_RESOURCE, D3D12_RESOURCE_STATE_COPY_DEST};
        g_cmdList->ResourceBarrier(1, &db);
    }
}

// Private test desktop only. Supply a neutral pad, with a brief A press
// for Continue. Physical controllers and rumble stay out of this session.
std::atomic<ULONGLONG> g_confirmUntil{};
std::atomic<DWORD> g_padSequence{};
DWORD WINAPI TestPad(DWORD index, XINPUT_STATE* state) {
    if (index || !state) return ERROR_DEVICE_NOT_CONNECTED;
    *state = {};
    static std::atomic<bool> seen{};
    if (!seen.exchange(true)) log::Info("background: game polling test pad");
    bool confirm = GetTickCount64() < g_confirmUntil.load();
    state->dwPacketNumber = g_padSequence.load() * 2 + (confirm ? 0 : 1);
    state->Gamepad.wButtons = confirm ? XINPUT_GAMEPAD_A : 0;
    return ERROR_SUCCESS;
}
DWORD WINAPI TestRumble(DWORD index, XINPUT_VIBRATION*) {
    return index ? ERROR_DEVICE_NOT_CONNECTED : ERROR_SUCCESS;
}

// Only the isolated offline runner sets this directory. Copy the game surface,
// never the desktop. One request at a time, completed after the submission fence.
void BackgroundFrame(ID3D12Resource* buffer, D3D12_RESOURCE_BARRIER& barrier) {
    static const std::wstring dir = [] {
        wchar_t path[MAX_PATH]{};
        DWORD n = GetEnvironmentVariableW(L"NBL_CAPTURE_DIR", path, MAX_PATH);
        return n && n < MAX_PATH ? std::wstring(path) : std::wstring{};
    }();
    if (dir.empty()) return;
    static ID3D12Resource* readback = nullptr;
    static D3D12_PLACED_SUBRESOURCE_FOOTPRINT footprint{};
    static UINT64 fence = 0, bytes = 0;
    if (readback) {
        if (g_fence->GetCompletedValue() < fence) return;
        void* data = nullptr;
        D3D12_RANGE range{0, SIZE_T(bytes)};
        if (SUCCEEDED(readback->Map(0, &range, &data))) {
            const auto tmp = dir + L"\\frame.tmp";
            std::ofstream out(tmp.c_str(), std::ios::binary);
            const auto& fp = footprint.Footprint;
            out << fp.Width << ' ' << fp.Height << '\n';
            for (UINT y = 0; y < fp.Height; ++y)
                out.write(static_cast<const char*>(data) + SIZE_T(y)*fp.RowPitch, fp.Width*4);
            out.close();
            D3D12_RANGE written{0, 0};
            readback->Unmap(0, &written);
            if (out) MoveFileExW(tmp.c_str(), (dir + L"\\frame.rgba").c_str(), MOVEFILE_REPLACE_EXISTING);
        }
        readback->Release();
        readback = nullptr;
        return;
    }
    static ULONGLONG next = 0;
    if (GetTickCount64() < next) return;
    next = GetTickCount64() + 100;
    if (DeleteFileW((dir + L"\\confirm").c_str())) {
        ++g_padSequence;
        g_confirmUntil = GetTickCount64() + 250;
    }
    if (!DeleteFileW((dir + L"\\capture").c_str())) return;
    auto desc = buffer->GetDesc();
    if (desc.Format != DXGI_FORMAT_R8G8B8A8_UNORM || desc.SampleDesc.Count != 1) {
        log::Warn("background capture: unsupported format {}", int(desc.Format));
        return;
    }
    g_device->GetCopyableFootprints(&desc, 0, 1, 0, &footprint, nullptr, nullptr, &bytes);
    D3D12_HEAP_PROPERTIES heap{D3D12_HEAP_TYPE_READBACK};
    D3D12_RESOURCE_DESC rd{};
    rd.Dimension = D3D12_RESOURCE_DIMENSION_BUFFER;
    rd.Width = bytes;
    rd.Height = rd.SampleDesc.Count = 1;
    rd.DepthOrArraySize = rd.MipLevels = 1;
    rd.Layout = D3D12_TEXTURE_LAYOUT_ROW_MAJOR;
    if (FAILED(g_device->CreateCommittedResource(&heap, D3D12_HEAP_FLAG_NONE, &rd,
            D3D12_RESOURCE_STATE_COPY_DEST, nullptr, IID_PPV_ARGS(&readback)))) return;
    barrier.Transition.StateAfter = D3D12_RESOURCE_STATE_COPY_SOURCE;
    g_cmdList->ResourceBarrier(1, &barrier);
    D3D12_TEXTURE_COPY_LOCATION dst{}, src{};
    dst.pResource = readback;
    dst.Type = D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT;
    dst.PlacedFootprint = footprint;
    src.pResource = buffer;
    src.Type = D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX;
    g_cmdList->CopyTextureRegion(&dst, 0, 0, 0, &src, nullptr);
    barrier.Transition.StateBefore = D3D12_RESOURCE_STATE_COPY_SOURCE;
    barrier.Transition.StateAfter = D3D12_RESOURCE_STATE_PRESENT;
    fence = g_fenceCounter + 1;
}

// ReadScreen: one region of the back buffer, copied before the overlay draws. Render thread only, one copy in flight.
struct ScreenRead {
    ScreenProbe probe, inFlight;
    bool wanted = false, unsupported = false;
    ID3D12Resource* buffer = nullptr;
    UINT64 capacity = 0, fence = 0;
    D3D12_PLACED_SUBRESOURCE_FOOTPRINT foot{};
    ULONGLONG next = 0;
    std::vector<float> cells;
    unsigned serial = 0;
} g_screen;

void FinishScreenRead() {
    auto& r = g_screen;
    if (!r.fence || g_fence->GetCompletedValue() < r.fence) return;
    r.fence = 0;
    const auto& fp = r.foot.Footprint;
    void* mapped = nullptr;
    D3D12_RANGE range{0, SIZE_T(fp.RowPitch) * fp.Height}, none{0, 0};
    if (FAILED(r.buffer->Map(0, &range, &mapped))) return;
    const int cols = r.inFlight.cols, rows = r.inFlight.rows;
    constexpr int kTaps = 5;  // per cell and axis
    r.cells.assign(size_t(cols) * rows, 0.f);
    for (int y = 0; y < rows * kTaps; ++y) {
        const auto line = static_cast<const uint8_t*>(mapped) + SIZE_T((y + .5f) / (rows * kTaps) * fp.Height) * fp.RowPitch;
        for (int x = 0; x < cols * kTaps; ++x) {
            uint32_t pixel;
            std::memcpy(&pixel, line + SIZE_T((x + .5f) / (cols * kTaps) * fp.Width) * 4, 4);
            const float red = fp.Format == DXGI_FORMAT_R10G10B10A2_UNORM ? (pixel & 1023) / 1023.f
                            : fp.Format == DXGI_FORMAT_B8G8R8A8_UNORM || fp.Format == DXGI_FORMAT_B8G8R8A8_UNORM_SRGB ? (pixel >> 16 & 255) / 255.f
                            : (pixel & 255) / 255.f;
            r.cells[size_t(y / kTaps) * cols + x / kTaps] += red / (kTaps * kTaps);
        }
    }
    r.buffer->Unmap(0, &none);
    ++r.serial;
}

void RecordScreenRead(ID3D12Resource* back, const D3D12_RESOURCE_DESC& surface) {  // the back buffer is in PRESENT before and after
    auto& r = g_screen;
    if (!std::exchange(r.wanted, false) || r.fence || r.unsupported || GetTickCount64() < r.next) return;
    r.next = GetTickCount64() + 80;
    switch (surface.Format) {
    case DXGI_FORMAT_R8G8B8A8_UNORM: case DXGI_FORMAT_R8G8B8A8_UNORM_SRGB: case DXGI_FORMAT_B8G8R8A8_UNORM:
    case DXGI_FORMAT_B8G8R8A8_UNORM_SRGB: case DXGI_FORMAT_R10G10B10A2_UNORM: break;
    default:
        r.unsupported = true;
        log::Warn("overlay: screen probe: unsupported format {}", int(surface.Format));
        return;
    }
    if (surface.SampleDesc.Count != 1) return;
    const float width = float(surface.Width), height = float(surface.Height), s = std::min(width / 1920, height / 1080);
    const float left = (width - 1920 * s) / 2 + r.probe.x * s, top = (height - 1080 * s) / 2 + r.probe.y * s;
    if (left < 0 || top < 0 || left + r.probe.w * s > width || top + r.probe.h * s > height) return;
    const D3D12_BOX box{UINT(left), UINT(top), 0, UINT(left + r.probe.w * s), UINT(top + r.probe.h * s), 1};
    if (box.right <= box.left || box.bottom <= box.top) return;
    r.foot = {};
    r.foot.Footprint = {surface.Format, box.right - box.left, box.bottom - box.top, 1, ((box.right - box.left) * 4 + 255) & ~255u};
    const UINT64 bytes = UINT64(r.foot.Footprint.RowPitch) * r.foot.Footprint.Height;
    if (!r.buffer || r.capacity < bytes) {
        if (r.buffer) r.buffer->Release();
        r.buffer = nullptr;
        D3D12_HEAP_PROPERTIES heap{D3D12_HEAP_TYPE_READBACK};
        D3D12_RESOURCE_DESC rd{};
        rd.Dimension = D3D12_RESOURCE_DIMENSION_BUFFER;
        rd.Width = r.capacity = bytes;
        rd.Height = rd.SampleDesc.Count = 1;
        rd.DepthOrArraySize = rd.MipLevels = 1;
        rd.Layout = D3D12_TEXTURE_LAYOUT_ROW_MAJOR;
        if (FAILED(g_device->CreateCommittedResource(&heap, D3D12_HEAP_FLAG_NONE, &rd, D3D12_RESOURCE_STATE_COPY_DEST, nullptr,
                                                     IID_PPV_ARGS(&r.buffer)))) return;
    }
    D3D12_RESOURCE_BARRIER b{};
    b.Type = D3D12_RESOURCE_BARRIER_TYPE_TRANSITION;
    b.Transition = {back, D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES, D3D12_RESOURCE_STATE_PRESENT, D3D12_RESOURCE_STATE_COPY_SOURCE};
    g_cmdList->ResourceBarrier(1, &b);
    D3D12_TEXTURE_COPY_LOCATION dst{r.buffer, D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT, {}}, src{back, D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX, {}};
    dst.PlacedFootprint = r.foot;
    g_cmdList->CopyTextureRegion(&dst, 0, 0, 0, &src, &box);
    std::swap(b.Transition.StateBefore, b.Transition.StateAfter);
    g_cmdList->ResourceBarrier(1, &b);
    r.inFlight = r.probe;
    r.fence = g_fenceCounter + 1;  // RenderFrame signals ++g_fenceCounter after this list
}

void RenderFrame() {
    if (!g_visible.load() || !g_draw) return;
    const UINT idx = g_swap3->GetCurrentBackBufferIndex();
    if (idx >= g_frames.size()) return;
    FrameContext& f = g_frames[idx];
    if (!f.backBuffer || IsIconic(g_hwnd.load())) return;
    const D3D12_RESOURCE_DESC surface = f.backBuffer->GetDesc();
    if (surface.Width == 0 || surface.Height == 0) return;
    g_backW = UINT(surface.Width);
    g_backH = surface.Height;
    if (static bool reported = false; !reported && FAILED(g_device->GetDeviceRemovedReason())) {
        reported = true;
        log::Error("overlay: D3D12 device removed (0x{:X})", unsigned(g_device->GetDeviceRemovedReason()));
    }
    if (f.fenceValue && g_fence->GetCompletedValue() < f.fenceValue) {
        g_fence->SetEventOnCompletion(f.fenceValue, g_fenceEvent);
        WaitForSingleObject(g_fenceEvent, 1000);
    }

    ImGui_ImplDX12_NewFrame();
    ImGui_ImplWin32_NewFrame();
    // Win32 reports the client size, which need not match the render target
    // when the test harness resizes the game window without ResizeBuffers.
    // Fill the actual back buffer instead of drawing into its top-left corner.
    ImGuiIO& io = ImGui::GetIO();
    io.DisplaySize = ImVec2(static_cast<float>(surface.Width), static_cast<float>(surface.Height));
    io.DisplayFramebufferScale = ImVec2(1.0f, 1.0f);
    FeedMouse();
    ImGui::NewFrame();
    FinishScreenRead();
    g_draw();
    g_mouseOverUi = g_mouseInput.load() && ImGui::GetIO().WantCaptureMouse;
    ImGui::Render();

    f.allocator->Reset();
    g_cmdList->Reset(f.allocator, nullptr);
    ReleaseRetiredUploads();
    ServiceTextureAsks();
    RecordTextureUploads(6);
    RecordScreenRead(f.backBuffer, surface);
    D3D12_RESOURCE_BARRIER b{};
    b.Type = D3D12_RESOURCE_BARRIER_TYPE_TRANSITION;
    b.Transition.pResource = f.backBuffer;
    b.Transition.Subresource = D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES;
    b.Transition.StateBefore = D3D12_RESOURCE_STATE_PRESENT;
    b.Transition.StateAfter = D3D12_RESOURCE_STATE_RENDER_TARGET;
    g_cmdList->ResourceBarrier(1, &b);
    g_cmdList->OMSetRenderTargets(1, &f.rtv, FALSE, nullptr);
    ID3D12DescriptorHeap* heaps[] = {g_srvHeap};
    g_cmdList->SetDescriptorHeaps(1, heaps);
    g_cmdList->OMSetRenderTargets(1, &f.worldRtv, FALSE, nullptr);
    RecordWorld(f, UINT(surface.Width), surface.Height);
    g_cmdList->OMSetRenderTargets(1, &f.rtv, FALSE, nullptr);
    ImGui_ImplDX12_RenderDrawData(ImGui::GetDrawData(), g_cmdList);
    b.Transition.StateBefore = D3D12_RESOURCE_STATE_RENDER_TARGET;
    b.Transition.StateAfter = D3D12_RESOURCE_STATE_PRESENT;
    BackgroundFrame(f.backBuffer, b);
    g_cmdList->ResourceBarrier(1, &b);
    g_cmdList->Close();
    ID3D12CommandList* lists[] = {g_cmdList};
    g_origExecute(g_queue.load(), 1, lists);
    f.fenceValue = ++g_fenceCounter;
    g_queue.load()->Signal(g_fence, f.fenceValue);
}

ID3D12GraphicsCommandList* OwnList() { return g_cmdList; }

struct PerfSamples { std::vector<float> frame, overlay, tick; };
std::mutex g_perfMutex;
PerfSamples g_perf;

void OnPresent(IDXGISwapChain* swap) {
    ++g_presentFrame;
    {
        static int lastPasses = -1, logs = 0;
        const int passes = g_framePasses.exchange(0);
        if (passes != lastPasses && logs < 40) {
            ++logs;
            log::Info("overlay: scene depth passes this frame: {} (copying {})", passes, g_depthPass.load());
        }
        lastPasses = passes;
    }
    if (g_failed.load()) return;
    std::lock_guard lock(g_renderMutex);
    if (!g_imguiReady) {
        if (!g_queue.load()) return;  // wait until the game's direct queue has been seen
        if (!InitOnSwapChain(swap)) {
            log::Error("overlay: initialisation failed; overlay disabled (game unaffected)");
            g_failed = true;
            return;
        }
        g_rendering = true;
    }
    const auto start = std::chrono::steady_clock::now();
    RenderFrame();
    const auto ms = [](auto d) { return std::chrono::duration<float, std::milli>(d).count(); };
    static std::chrono::steady_clock::time_point last{};
    std::lock_guard perf(g_perfMutex);
    if (g_perf.frame.size() < 20000) {
        if (last.time_since_epoch().count()) g_perf.frame.push_back(ms(start - last));
        g_perf.overlay.push_back(ms(std::chrono::steady_clock::now() - start));
    }
    last = start;
}

HRESULT STDMETHODCALLTYPE HkPresent(IDXGISwapChain* swap, UINT sync, UINT flags) {
    if (!(flags & DXGI_PRESENT_TEST)) OnPresent(swap);
    return g_origPresent(swap, sync, flags);
}

HRESULT STDMETHODCALLTYPE HkPresent1(IDXGISwapChain1* swap, UINT sync, UINT flags, const DXGI_PRESENT_PARAMETERS* p) {
    if (!(flags & DXGI_PRESENT_TEST)) OnPresent(swap);
    return g_origPresent1(swap, sync, flags, p);
}

HRESULT STDMETHODCALLTYPE HkResizeBuffers(IDXGISwapChain* swap, UINT count, UINT w, UINT h, DXGI_FORMAT fmt, UINT flags) {
    std::lock_guard lock(g_renderMutex);
    if (g_imguiReady) {
        WaitForGpu();
        ReleaseBackBuffers();
    }
    const HRESULT hr = g_origResize(swap, count, w, h, fmt, flags);
    if (g_imguiReady && SUCCEEDED(hr)) {
        DXGI_SWAP_CHAIN_DESC desc{};
        swap->GetDesc(&desc);
        if (desc.BufferCount != g_frames.size() || desc.BufferDesc.Format != g_format) {
            log::Warn("overlay: swap chain buffer count/format changed on resize; overlay disabled");
            g_failed = true;
        } else if (!CreateBackBuffers()) {
            log::Warn("overlay: failed to recreate back buffers; overlay disabled");
            g_failed = true;
        }
    }
    return hr;
}

void STDMETHODCALLTYPE HkExecuteCommandLists(ID3D12CommandQueue* queue, UINT n, ID3D12CommandList* const* lists) {
    if (!g_queue.load() && queue->GetDesc().Type == D3D12_COMMAND_LIST_TYPE_DIRECT) {
        g_queue = queue;
        log::Info("overlay: captured direct command queue 0x{:X}", reinterpret_cast<uintptr_t>(queue));
    }
    g_origExecute(queue, n, lists);
}

// Builds a throwaway device/swap chain to read the vtable slots shared by every instance.
bool FindVtableSlots(void*& present, void*& present1, void*& resize, void*& execute, void*& createDsv, void*& barrier, void*& omSet) {
    WNDCLASSEXW wc{sizeof(wc), CS_CLASSDC, DefWindowProcW, 0, 0, GetModuleHandleW(nullptr), nullptr, nullptr, nullptr,
                   nullptr, L"NightreignBossLab_Dummy", nullptr};
    RegisterClassExW(&wc);
    HWND hwnd = CreateWindowW(wc.lpszClassName, L"NightreignBossLab", WS_OVERLAPPEDWINDOW, 0, 0, 64, 64, nullptr, nullptr,
                              wc.hInstance, nullptr);
    bool ok = false;
    ID3D12Device* dev = nullptr;
    ID3D12CommandQueue* q = nullptr;
    IDXGIFactory4* factory = nullptr;
    IDXGISwapChain1* sc = nullptr;
    do {
        if (!hwnd) break;
        if (FAILED(D3D12CreateDevice(nullptr, D3D_FEATURE_LEVEL_11_0, IID_PPV_ARGS(&dev)))) break;
        D3D12_COMMAND_QUEUE_DESC qd{D3D12_COMMAND_LIST_TYPE_DIRECT, 0, D3D12_COMMAND_QUEUE_FLAG_NONE, 0};
        if (FAILED(dev->CreateCommandQueue(&qd, IID_PPV_ARGS(&q)))) break;
        if (FAILED(CreateDXGIFactory1(IID_PPV_ARGS(&factory)))) break;
        DXGI_SWAP_CHAIN_DESC1 sd{};
        sd.Width = 64;
        sd.Height = 64;
        sd.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
        sd.SampleDesc.Count = 1;
        sd.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT;
        sd.BufferCount = 2;
        sd.SwapEffect = DXGI_SWAP_EFFECT_FLIP_DISCARD;
        if (FAILED(factory->CreateSwapChainForHwnd(q, hwnd, &sd, nullptr, nullptr, &sc))) break;
        void** scVtbl = *reinterpret_cast<void***>(sc);
        void** qVtbl = *reinterpret_cast<void***>(q);
        present = scVtbl[8];
        resize = scVtbl[13];
        present1 = scVtbl[22];
        execute = qVtbl[10];
        createDsv = (*reinterpret_cast<void***>(dev))[21];  // ID3D12Device::CreateDepthStencilView
        ID3D12CommandAllocator* alloc = nullptr;
        ID3D12GraphicsCommandList* list = nullptr;
        if (SUCCEEDED(dev->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&alloc))) &&
            SUCCEEDED(dev->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, alloc, nullptr, IID_PPV_ARGS(&list)))) {
            void** lVtbl = *reinterpret_cast<void***>(list);
            barrier = lVtbl[26];  // ResourceBarrier
            omSet = lVtbl[46];    // OMSetRenderTargets
            list->Close();
        }
        if (list) list->Release();
        if (alloc) alloc->Release();
        ok = true;
    } while (false);
    if (sc) sc->Release();
    if (factory) factory->Release();
    if (q) q->Release();
    if (dev) dev->Release();
    if (hwnd) DestroyWindow(hwnd);
    UnregisterClassW(wc.lpszClassName, wc.hInstance);
    return ok;
}

}  // namespace

void SubmitWorld(WorldFrame frame) {
    g_worldPending = std::move(frame);
    g_worldHasPending = true;
}
void AppendWorld(WorldFrame frame) {
    if (!g_worldHasPending) { SubmitWorld(std::move(frame)); return; }
    const auto vertex = unsigned(g_worldPending.vertices.size()), index = unsigned(g_worldPending.indices.size());
    if (g_worldPending.nearZ <= 0) g_worldPending.nearZ = frame.nearZ;
    g_worldPending.vertices.insert(g_worldPending.vertices.end(), frame.vertices.begin(), frame.vertices.end());
    for (const auto i : frame.indices) g_worldPending.indices.push_back(vertex + i);
    for (auto d : frame.draws) { d.first += index; g_worldPending.draws.push_back(d); }
}
void SubmitWorldBehind(WorldFrame frame) {
    if (!g_worldHasPending) { SubmitWorld(std::move(frame)); return; }
    WorldFrame over = std::move(g_worldPending);
    SubmitWorld(std::move(frame));
    AppendWorld(std::move(over));
}
bool WorldPassReady() { return g_worldRoot != nullptr; }
bool GroundWanted() {
    const UINT64 asked = g_groundAsked.load();
    return asked && g_presentFrame.load() - asked < 600;
}


bool Install(DrawFn draw) {
    g_draw = draw;
    void *present = nullptr, *present1 = nullptr, *resize = nullptr, *execute = nullptr;
    void *createDsv = nullptr, *barrier = nullptr, *omSet = nullptr;
    if (!FindVtableSlots(present, present1, resize, execute, createDsv, barrier, omSet)) {
        log::Error("overlay: could not create the probe swap chain; overlay disabled");
        return false;
    }
    if (MH_Initialize() != MH_OK && MH_Initialize() != MH_ERROR_ALREADY_INITIALIZED) {
        log::Error("overlay: MinHook init failed");
        return false;
    }
    if (GetEnvironmentVariableW(L"NBL_CAPTURE_DIR", nullptr, 0)) {
        auto pad = GetModuleHandleW(L"xinput1_4.dll");
        auto get = reinterpret_cast<void*>(GetProcAddress(pad, "XInputGetState"));
        auto set = reinterpret_cast<void*>(GetProcAddress(pad, "XInputSetState"));
        if (!get || !set || MH_CreateHook(get, reinterpret_cast<void*>(&TestPad), nullptr) != MH_OK ||
            MH_CreateHook(set, reinterpret_cast<void*>(&TestRumble), nullptr) != MH_OK ||
            MH_EnableHook(get) != MH_OK || MH_EnableHook(set) != MH_OK) {
            log::Error("background: test pad unavailable");
            return false;
        }
    }
    struct Hook { void* target; void* detour; void** original; const char* name; };
    const Hook hooks[] = {
        {execute, reinterpret_cast<void*>(&HkExecuteCommandLists), reinterpret_cast<void**>(&g_origExecute), "ExecuteCommandLists"},
        {resize, reinterpret_cast<void*>(&HkResizeBuffers), reinterpret_cast<void**>(&g_origResize), "ResizeBuffers"},
        {present, reinterpret_cast<void*>(&HkPresent), reinterpret_cast<void**>(&g_origPresent), "Present"},
        {present1, reinterpret_cast<void*>(&HkPresent1), reinterpret_cast<void**>(&g_origPresent1), "Present1"},
        {reinterpret_cast<void*>(&SetCursorPos), reinterpret_cast<void*>(&HkSetCursorPos), reinterpret_cast<void**>(&g_origSetCursorPos), "SetCursorPos"},
        {reinterpret_cast<void*>(&ClipCursor), reinterpret_cast<void*>(&HkClipCursor), reinterpret_cast<void**>(&g_origClipCursor), "ClipCursor"},
    };
    for (const Hook& h : hooks) {
        const MH_STATUS s = MH_CreateHook(h.target, h.detour, h.original);
        if (s != MH_OK) {
            log::Error("overlay: MH_CreateHook({}) failed: {}", h.name, MH_StatusToString(s));
            return false;
        }
    }
    for (const Hook& h : hooks) {
        const MH_STATUS s = MH_EnableHook(h.target);
        if (s != MH_OK) {
            log::Error("overlay: MH_EnableHook({}) failed: {}", h.name, MH_StatusToString(s));
            return false;
        }
    }
    log::Info("overlay: hooks installed (Present, Present1, ResizeBuffers, ExecuteCommandLists)");
    InstallDepthHooks();  // normally already installed at DLL start (app.cpp)
    std::packaged_task<WorldShaders()> shaders(CompileWorldShaders);
    g_worldShaders = shaders.get_future().share();
    std::thread(std::move(shaders)).detach();
    return true;
}
void SetSceneDepth(bool on) { g_depthEnabled = on; }
void SetSceneDepthPass(int pass) { g_depthPass = pass; }
void SetSceneDepthView(bool on) { g_depthView = on; }

std::optional<float> GroundProbe(float x, float yTop, float z, float drop, int* why) {
    g_groundWanted = true;
    g_groundAsked = g_presentFrame.load();
    std::lock_guard lock(g_groundMutex);
    if (g_groundDepth.empty() || g_groundW <= 0 || g_groundCam[16] <= 0) { if (why) *why = 1; return std::nullopt; }
    const float* c = g_groundCam;  // right.xyz tan | up.xyz aspect | fwd.xyz time | pos.xyz - | near
    const float tanH = c[3], aspect = c[7], nearZ = c[16];
    const int steps = std::clamp(int(drop / .08f), 4, 200);
    bool behind = false;
    float prevY = yTop;
    for (int i = 0; i <= steps; i++) {
        const float y = yTop - drop * float(i) / float(steps);
        const float dx = x - c[12], dy = y - c[13], dz = z - c[14];
        const float vx = dx * c[0] + dy * c[1] + dz * c[2], vy = dx * c[4] + dy * c[5] + dz * c[6], vz = dx * c[8] + dy * c[9] + dz * c[10];
        if (vz < nearZ * 2) { if (why) *why = 2; return std::nullopt; }  // behind / at the camera
        const float nx = vx / (vz * tanH * aspect), ny = vy / (vz * tanH);
        if (std::abs(nx) > .995f || ny < -.995f) { if (why) *why = 3; return std::nullopt; }  // off screen
        if (ny > .995f) { prevY = y; continue; }  // still above the picture: the ray comes into view further down
        const int px = std::clamp(int((nx * .5f + .5f) * float(g_groundW)), 0, g_groundW - 1);
        const int py = std::clamp(int((.5f - ny * .5f) * float(g_groundH)), 0, g_groundH - 1);
        const float d = g_groundDepth[size_t(py) * size_t(g_groundW) + size_t(px)];
        const float sceneZ = d > 1e-7f ? nearZ / d : 1e9f;
        // the ray point passes behind the visible surface: a hit when within a surface's thickness, else something
        // nearer (a body, a pillar) hides the ground there - keep marching, it may reappear below
        // Seen at a flat angle (20 m away, 1.5 m below the camera) one step down moves the visible ground by a metre or
        // more, so a fixed thickness jumps past open ground: add that distance, within reason.
        const float below = c[13] - y, slide = below > .05f ? vz * (drop / float(steps)) / below : 0.f;
        const float tol = .5f + vz * .01f + std::min(1.5f * slide, 2.5f);
        if (vz >= sceneZ) {
            if (vz - sceneZ <= tol) {
                if (why) *why = 0;
                // linear refine between the previous (in front) and this (behind) sample
                return i == 0 ? y : y + (prevY - y) * .5f;
            }
            behind = true;
        }
        prevY = y;
    }
    if (why) *why = behind ? 4 : 5;  // 4: hidden by something nearer, 5: no surface within the drop
    return std::nullopt;
}
void SetHudMask(bool on) { g_uiMask = on; }
void SetPreUiView(bool on) { g_preUiView = on; }

// Graphics recorder (file logs/gpu_trace.on): after a driver reset the log names the last finished and the first unfinished GPU work.
bool g_gpuTrace = false;
void StartGpuTrace() {
    ID3D12DeviceRemovedExtendedDataSettings* s = nullptr;
    if (FAILED(D3D12GetDebugInterface(IID_PPV_ARGS(&s)))) { log::Warn("gpu trace: not available"); return; }
    s->SetAutoBreadcrumbsEnablement(D3D12_DRED_ENABLEMENT_FORCED_ON);
    s->SetPageFaultEnablement(D3D12_DRED_ENABLEMENT_FORCED_ON);
    s->Release();
    g_gpuTrace = true;
    log::Info("gpu trace: on");
}
void ReportGpu() {
    static std::atomic<bool> told{false};
    if (!g_device || SUCCEEDED(g_device->GetDeviceRemovedReason()) || told.exchange(true)) return;
    log::Error("gpu: device removed 0x{:X}", unsigned(g_device->GetDeviceRemovedReason()));
    ID3D12DeviceRemovedExtendedData* d = nullptr;
    if (!g_gpuTrace || FAILED(g_device->QueryInterface(IID_PPV_ARGS(&d)))) return;
    D3D12_DRED_AUTO_BREADCRUMBS_OUTPUT crumbs{};
    if (SUCCEEDED(d->GetAutoBreadcrumbsOutput(&crumbs))) {
        int lists = 0;
        for (auto* n = crumbs.pHeadAutoBreadcrumbNode; n && lists < 24; n = n->pNext) {
            const UINT at = n->pLastBreadcrumbValue ? *n->pLastBreadcrumbValue : 0;
            if (!n->BreadcrumbCount || at == 0 || at >= n->BreadcrumbCount) continue;  // not started, or finished
            ++lists;
            std::string ops;
            for (UINT i = at > 6 ? at - 6 : 0; i < std::min(n->BreadcrumbCount, at + 5); ++i) ops += std::format("{}{}", i == at ? " >>" : " ", int(n->pCommandHistory[i]));
            log::Error("gpu: list 0x{:X}{} stopped at {} of {}, operations{}", reinterpret_cast<uintptr_t>(n->pCommandList), n->pCommandList == g_cmdList ? " (OURS)" : "", at, n->BreadcrumbCount, ops);
        }
        if (!lists) log::Error("gpu: no unfinished list recorded");
    }
    D3D12_DRED_PAGE_FAULT_OUTPUT fault{};
    if (SUCCEEDED(d->GetPageFaultAllocationOutput(&fault)) && fault.PageFaultVA) {
        log::Error("gpu: page fault at 0x{:X}", fault.PageFaultVA);
        int k = 0;
        for (auto* n = fault.pHeadRecentFreedAllocationNode; n && k < 8; n = n->pNext, ++k) log::Error("gpu:   freed there: {} type {}", n->ObjectNameA ? n->ObjectNameA : "?", int(n->AllocationType));
    }
    d->Release();
}

bool InstallDepthHooks() {
    static bool done = false;
    if (done) return true;
    if (GetFileAttributesW(L"C:\\GameMashups\\PoopreignSoloTest\\logs\\gpu_trace.on") != INVALID_FILE_ATTRIBUTES) StartGpuTrace();
    ID3D12Device* dev = nullptr;
    ID3D12CommandAllocator* alloc = nullptr;
    ID3D12GraphicsCommandList* list = nullptr;
    void *createDsv = nullptr, *barrier = nullptr, *omSet = nullptr, *createRtv = nullptr, *drawIdx = nullptr;
    if (SUCCEEDED(D3D12CreateDevice(nullptr, D3D_FEATURE_LEVEL_11_0, IID_PPV_ARGS(&dev)))) {
        createDsv = (*reinterpret_cast<void***>(dev))[21];
        createRtv = (*reinterpret_cast<void***>(dev))[20];  // ID3D12Device::CreateRenderTargetView
        if (SUCCEEDED(dev->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&alloc))) &&
            SUCCEEDED(dev->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, alloc, nullptr, IID_PPV_ARGS(&list)))) {
            void** lVtbl = *reinterpret_cast<void***>(list);
            barrier = lVtbl[26];
            omSet = lVtbl[46];
            drawIdx = lVtbl[13];  // DrawIndexedInstanced
            list->Close();
        }
    }
    if (list) list->Release();
    if (alloc) alloc->Release();
    if (dev) dev->Release();
    const MH_STATUS init = MH_Initialize();
    if (!createDsv || !barrier || !omSet || (init != MH_OK && init != MH_ERROR_ALREADY_INITIALIZED)) {
        log::Warn("overlay: scene depth hooks unavailable");
        return false;
    }
    bool ok = MH_CreateHook(createDsv, reinterpret_cast<void*>(&HkCreateDsv), reinterpret_cast<void**>(&g_origCreateDsv)) == MH_OK &&
              MH_CreateHook(barrier, reinterpret_cast<void*>(&HkBarrier), reinterpret_cast<void**>(&g_origBarrier)) == MH_OK &&
              MH_CreateHook(omSet, reinterpret_cast<void*>(&HkOmSet), reinterpret_cast<void**>(&g_origOmSet)) == MH_OK;
    ok = ok && MH_EnableHook(createDsv) == MH_OK && MH_EnableHook(barrier) == MH_OK && MH_EnableHook(omSet) == MH_OK;
    done = ok;
    log::Info("overlay: scene depth hooks {} (before the game's renderer starts)", ok ? "installed" : "failed");
    if (ok && createRtv && drawIdx) {  // HUD mask; optional
        DrawIdxFn origDrawIdx = nullptr;
        const bool ui = MH_CreateHook(createRtv, reinterpret_cast<void*>(&HkCreateRtv), reinterpret_cast<void**>(&g_origCreateRtv)) == MH_OK &&
                        MH_CreateHook(drawIdx, reinterpret_cast<void*>(&HkDrawIdx), reinterpret_cast<void**>(&origDrawIdx)) == MH_OK;
        g_origDrawIdx = origDrawIdx;  // HkOmSet starts tracking bound layers once this is non-null
        const bool on = ui && MH_EnableHook(createRtv) == MH_OK && MH_EnableHook(drawIdx) == MH_OK;
        log::Info("overlay: HUD mask hooks {}", on ? "installed" : "failed");
    }
    return ok;
}

const std::vector<float>* ReadScreen(const ScreenProbe& probe, unsigned* serial) {
    g_screen.probe = probe;
    g_screen.wanted = true;
    if (serial) *serial = g_screen.serial;
    return g_screen.serial ? &g_screen.cells : nullptr;
}

bool IsRendering() { return g_rendering.load(); }
void SetVisible(bool v) { g_visible = v; }
bool Visible() { return g_visible.load(); }
void SetMouseInput(bool enabled) {
    g_mouseInput = enabled;
    if (enabled && g_origClipCursor) g_origClipCursor(nullptr);
}
bool MouseOverUi() { return g_mouseOverUi.load(); }
void* GameWindow() { return g_hwnd.load(); }

void* HudFont() { return g_hudFont; }
void SetBossFontPath(const std::string& path) { g_bossFontPath = path; }
void* BossFont() { return g_bossFont; }

Texture WhiteTexture() {
    static const std::wstring key = L"<nbl:white>";
    if (!g_memoryPixels.contains(key)) {
        std::vector<uint8_t> px(8 + 4 * 4, 255);
        const uint32_t two = 2;
        std::memcpy(px.data(), &two, 4);
        std::memcpy(px.data() + 4, &two, 4);
        g_memoryPixels[key] = std::move(px);
    }
    return GetTexture(key);
}

Texture GreyTexture() {  // Unity's default "grey" as RoR2 samples it (RefLab greytex: rgb 0.212 linear, a 0.498)
    static const std::wstring key = L"<nbl:grey>";
    if (!g_memoryPixels.contains(key)) {
        std::vector<uint8_t> px(8 + 4 * 4, 127);
        const uint32_t two = 2;
        std::memcpy(px.data(), &two, 4);
        std::memcpy(px.data() + 4, &two, 4);
        g_memoryPixels[key] = std::move(px);
    }
    return GetTexture(key);
}

Texture GetTexture(const std::wstring& path) {
    // Render thread only (inside the draw callback, which runs under g_renderMutex).
    auto it = g_textures.find(path);
    if (it == g_textures.end()) {
        QueueTexture(path, true);
        return {};
    }
    const TexEntry& e = it->second;
    if (e.state != TexEntry::State::Ready) return {};
    return {e.gpu.ptr, e.w, e.h};
}

void AddTickTime(float ms) {
    std::lock_guard lock(g_perfMutex);
    if (g_perf.tick.size() < 20000) g_perf.tick.push_back(ms);
}
std::string TakePerformance() {
    PerfSamples p;
    { std::lock_guard lock(g_perfMutex); std::swap(p, g_perf); }
    const auto text = [](std::vector<float>& v) {
        if (v.empty()) return std::string("-");
        std::sort(v.begin(), v.end());
        float sum = 0; for (float x : v) sum += x;
        return std::format("{:.2f}/{:.2f}/{:.1f}", sum / float(v.size()), v[v.size() * 99 / 100], v.back());
    };
    const auto slow = std::count_if(p.frame.begin(), p.frame.end(), [](float x) { return x > 25; });
    return std::format("{} frames, ms avg/p99/max: frame {} ({} over 25), overlay {}, tick {}", p.frame.size(), text(p.frame), slow, text(p.overlay), text(p.tick));
}
float Linear(unsigned srgb) {
    static const auto table = [] {
        std::array<float, 256> t;
        for (int i = 0; i < 256; i++) { const float s = float(i) / 255.f; t[size_t(i)] = s <= .04045f ? s / 12.92f : std::pow((s + .055f) / 1.055f, 2.4f); }
        return t;
    }();
    return table[srgb & 255];
}
void PreloadTextures(std::vector<std::wstring> paths) {
    std::lock_guard lock(g_askMutex);
    g_asks.push_back({false, std::move(paths)});
}
void ReleaseTextures(std::wstring prefix) {
    if (prefix.empty()) return;
    std::lock_guard lock(g_askMutex);
    g_asks.push_back({true, {std::move(prefix)}});
}

}  // namespace nbl::platform::overlay
