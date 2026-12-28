// The codex menu without the game: CodexView <mod root> <out folder> [width height]. Runs the real drawing code, plays a few clicks
// and writes what it shows as .bmp (own small rasteriser, no window, no graphics card).
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <map>
#include <string>
#include <thread>
#include <vector>
#include <windows.h>
#include <imgui.h>
#include "game/chars.hpp"
#include "lab/arena2d.hpp"
#include "lab/codex_menu.hpp"
#include "platform/d3d12_overlay.hpp"
#include "game/chr.hpp"
#include "platform/input_block.hpp"
#include "poopreign/loop_run.hpp"
#include "platform/model_picture.hpp"
#include "poopreign/codex.hpp"

namespace fs = std::filesystem;
struct Image { int w = 0, h = 0; std::vector<uint8_t> px; };
static std::map<std::wstring, Image> g_files;
static std::map<unsigned long long, const Image*> g_ids;
static ImFont* g_font = nullptr;
namespace nbl::platform::overlay {
void* BossFont() { return g_font; }
Texture GetTexture(const std::wstring& path) {
    auto [it, fresh] = g_files.try_emplace(path);
    if (fresh) {
        std::ifstream in(path, std::ios::binary);
        char m[4]{};
        in.read(m, 4);
        uint32_t w = 0, h = 0, head[5]{};
        if (in && !std::memcmp(m, "PMDL", 4)) { in.read(reinterpret_cast<char*>(head), 20); w = head[3], h = head[4]; in.seekg(std::streamoff(48 + size_t(head[1]) * 32 + size_t(head[2]) * 2)); }
        else if (in) in.read(reinterpret_cast<char*>(&w), 4), in.read(reinterpret_cast<char*>(&h), 4);
        if (in && w && h && w <= 8192 && h <= 8192) { it->second = {int(w), int(h), std::vector<uint8_t>(size_t(w) * h * 4)}; in.read(reinterpret_cast<char*>(it->second.px.data()), std::streamsize(it->second.px.size())); if (head[0]) nbl::platform::BrightenModel(it->second.px); }
        g_ids[g_files.size() + 1000] = &it->second;
    }
    for (const auto& [id, i] : g_ids) if (i == &it->second && i->w) return {id, i->w, i->h};
    return {};
}
void ReleaseTextures(std::wstring) {}
}
namespace nbl::platform::input_block { void Set(bool) {} bool On() { return false; } void HoldInteract(bool, unsigned) {} bool HoldingInteract() { return false; } }
namespace nbl::game { uintptr_t MainPlayer() { return 0; } std::optional<Vec3> Position(uintptr_t) { return {}; } std::optional<float> Yaw(uintptr_t) { return {}; } bool NativeMenuOpen() { return false; } }
namespace nbl::game::chars { std::vector<Info> All() { return {}; } }
namespace nbl::poopreign::loop { void RequestEnd() {} }
namespace nbl::lab::arena2d { bool ReadPad(Pad&) { return false; } bool InjectPad(uint16_t, int, bool) { return true; } }

static void Render(ImDrawData* data, Image& out) {
    std::fill(out.px.begin(), out.px.end(), uint8_t(70));
    for (auto* t : *data->Textures)
        if (t->Status == ImTextureStatus_WantCreate || t->Status == ImTextureStatus_WantUpdates) {
            auto* i = t->BackendUserData ? static_cast<Image*>(t->BackendUserData) : new Image;
            i->w = t->Width, i->h = t->Height; { const auto* from = static_cast<const uint8_t*>(static_cast<const void*>(t->GetPixels())); i->px.assign(from, from + size_t(t->Width) * t->Height * 4); }
            t->BackendUserData = i;
            const ImTextureID id = ImTextureID(500 + t->UniqueID);
            g_ids[id] = i, t->SetTexID(id), t->SetStatus(ImTextureStatus_OK);
        }
    for (auto* list : data->CmdLists)
        for (const auto& c : list->CmdBuffer) {
            const auto it = g_ids.find(c.GetTexID());
            const Image* tex = it == g_ids.end() ? nullptr : it->second;
            const int X0 = std::max(0, int(c.ClipRect.x)), Y0 = std::max(0, int(c.ClipRect.y)), X1 = std::min(out.w, int(c.ClipRect.z)), Y1 = std::min(out.h, int(c.ClipRect.w));
            for (unsigned n = 0; n + 2 < c.ElemCount; n += 3) {
                const ImDrawVert* v[3];
                for (unsigned k = 0; k < 3; ++k) v[k] = &list->VtxBuffer[int(list->IdxBuffer[int(c.IdxOffset + n + k)] + c.VtxOffset)];
                const float area = (v[1]->pos.x - v[0]->pos.x) * (v[2]->pos.y - v[0]->pos.y) - (v[2]->pos.x - v[0]->pos.x) * (v[1]->pos.y - v[0]->pos.y);
                if (std::abs(area) < 1e-6f) continue;
                const int x0 = std::max(X0, int(std::min({v[0]->pos.x, v[1]->pos.x, v[2]->pos.x}))), x1 = std::min(X1, int(std::max({v[0]->pos.x, v[1]->pos.x, v[2]->pos.x})) + 1);
                const int y0 = std::max(Y0, int(std::min({v[0]->pos.y, v[1]->pos.y, v[2]->pos.y}))), y1 = std::min(Y1, int(std::max({v[0]->pos.y, v[1]->pos.y, v[2]->pos.y})) + 1);
                for (int y = y0; y < y1; ++y) for (int x = x0; x < x1; ++x) {
                    const float px = float(x) + .5f, py = float(y) + .5f;
                    const float a = ((v[1]->pos.x - px) * (v[2]->pos.y - py) - (v[2]->pos.x - px) * (v[1]->pos.y - py)) / area;
                    const float b = ((v[2]->pos.x - px) * (v[0]->pos.y - py) - (v[0]->pos.x - px) * (v[2]->pos.y - py)) / area, d = 1 - a - b;
                    if (a < 0 || b < 0 || d < 0) continue;
                    float col[4];
                    for (int k = 0; k < 4; ++k) col[k] = (a * float(v[0]->col >> (8 * k) & 255) + b * float(v[1]->col >> (8 * k) & 255) + d * float(v[2]->col >> (8 * k) & 255)) / 255;
                    if (tex && tex->w) {
                        const float s = (a * v[0]->uv.x + b * v[1]->uv.x + d * v[2]->uv.x) * float(tex->w) - .5f, t = (a * v[0]->uv.y + b * v[1]->uv.y + d * v[2]->uv.y) * float(tex->h) - .5f;
                        const int si = int(std::floor(s)), ti = int(std::floor(t));
                        const float fs_ = s - float(si), ft = t - float(ti);
                        const auto at = [&](int i, int j, int k) { return float(tex->px[(size_t(std::clamp(j, 0, tex->h - 1)) * tex->w + size_t(std::clamp(i, 0, tex->w - 1))) * 4 + size_t(k)]); };
                        for (int k = 0; k < 4; ++k) col[k] *= ((at(si, ti, k) * (1 - fs_) + at(si + 1, ti, k) * fs_) * (1 - ft) + (at(si, ti + 1, k) * (1 - fs_) + at(si + 1, ti + 1, k) * fs_) * ft) / 255;
                    }
                    auto* o = &out.px[(size_t(y) * out.w + size_t(x)) * 4];
                    for (int k = 0; k < 3; ++k) o[k] = uint8_t(std::clamp(col[k] * col[3] * 255 + float(o[k]) * (1 - col[3]), 0.f, 255.f));
                }
            }
        }
}
static void Write(const Image& i, const fs::path& file) {
    BITMAPFILEHEADER f{0x4D42, DWORD(54 + i.px.size()), 0, 0, 54};
    BITMAPINFOHEADER h{40, i.w, -i.h, 1, 32, 0, 0, 0, 0, 0, 0};
    auto px = i.px;
    for (size_t k = 0; k < px.size(); k += 4) std::swap(px[k], px[k + 2]);
    std::ofstream out(file, std::ios::binary);
    out.write(reinterpret_cast<const char*>(&f), 14), out.write(reinterpret_cast<const char*>(&h), 40), out.write(reinterpret_cast<const char*>(px.data()), std::streamsize(px.size()));
}
int main(int argc, char** argv) {
    if (argc < 3) return 2;
    const fs::path root = argv[1], dir = argv[2];
    fs::create_directories(dir);
    Image screen{argc > 4 ? std::atoi(argv[3]) : 1920, argc > 4 ? std::atoi(argv[4]) : 1080, {}};
    screen.px.resize(size_t(screen.w) * screen.h * 4);
    ImGui::CreateContext();
    auto& io = ImGui::GetIO();
    io.IniFilename = nullptr, io.DisplaySize = {float(screen.w), float(screen.h)};
    io.BackendFlags |= ImGuiBackendFlags_RendererHasTextures | ImGuiBackendFlags_RendererHasVtxOffset;
    io.Fonts->AddFontDefault();
    g_font = io.Fonts->AddFontFromFileTTF("C:/Windows/Fonts/georgia.ttf", 28);
    ImGui::GetStyle().Alpha = .95f;
    using namespace nbl;
    fs::remove_all(dir / "root");
    poopreign::codex::Init((dir / "root").wstring(), "view");   // choices and notes of this run only
    lab::codex_menu::Init(root.wstring());
    lab::codex_menu::Tick(true, 3);
    lab::codex_menu::SetOpen(true);
    const auto frame = [&](int n, bool picture = false, const char* name = "") {
        for (int i = 0; i < n; ++i) {
            io.DeltaTime = 1 / 60.f;
            ImGui::NewFrame();
            lab::codex_menu::Draw();
            ImGui::Render();
            std::this_thread::sleep_for(std::chrono::milliseconds(6));
            if (i == n - 1 && picture) Render(ImGui::GetDrawData(), screen), Write(screen, dir / (std::string(name) + ".bmp")), std::printf("%s: %d vertices\n", name, ImGui::GetDrawData()->TotalVtxCount);
        }
    };
    const float k = float(screen.h) / 1080, left = (float(screen.w) - std::min(float(screen.w), float(screen.h) * 16 / 9)) / 2;
    const auto click = [&](float x, float y) { io.AddMousePosEvent(left + x * k, y * k); frame(2); io.AddMouseButtonEvent(0, true); frame(2); io.AddMouseButtonEvent(0, false); frame(2); };
    frame(60, true, "1_open");
    click(180, 319); frame(50); click(620, 610); frame(60, true, "2_game");
    click(420, 319); frame(5);
    click(1775, 751); frame(5); io.AddInputCharactersUTF8("Hits too hard in loop 1, and the second swing cannot be dodged."); frame(6, true, "3_flag");
    click(690, 705); frame(5, true, "4_flagged");
    click(754, 64); frame(20); click(180, 319 - 88); frame(30, true, "5_weapons");
    click(577, 64); click(180, 122 + 44 * 13 + 20); frame(40, true, "5b_flat"); click(620, 122 + 48 + 17 + 40 * 7 + 60); frame(40, true, "5d_rotated"); click(180, 122 + 44 * 15 + 20); frame(40, true, "5e_terraria"); click(180, 122 + 44 * 8 + 20); frame(60, true, "5c_mhw");
    click(890, 64); frame(10, true, "6_feedback");
    const auto s = poopreign::codex::Get();
    std::printf("off %llx, notes %zu\n", static_cast<unsigned long long>(s.off), s.notes.size());
    return 0;
}
