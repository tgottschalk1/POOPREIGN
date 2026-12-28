#pragma once
// Dear ImGui overlay drawn into the game's D3D12 swap chain (Present hook). Display-only in Phase 3:
// ImGui receives no mouse/keyboard input, so the game keeps full control. Rendering runs on the game's
// render thread and must never touch game objects — the draw callback reads a snapshot.

#include <optional>
#include <string>
#include <vector>

namespace nbl::platform::overlay {

using DrawFn = void (*)();

// Hooks IDXGISwapChain::Present/Present1/ResizeBuffers and ID3D12CommandQueue::ExecuteCommandLists.
bool Install(DrawFn draw);

bool IsRendering();     // true once ImGui has been initialised on the game's swap chain
void SetVisible(bool visible);
bool Visible();

// TD mode: ImGui receives the mouse (cursor drawn by ImGui) so overlay buttons can be clicked.
void SetMouseInput(bool enabled);
bool MouseOverUi();     // ImGui wanted the mouse last frame (don't treat the click as a world click)
void* GameWindow();     // HWND of the game's swap chain window (nullptr until initialised)

// Textures for the HUD (render thread only, i.e. inside the draw callback). Loads an .etdi file
// (b"ETDI" + u32 w + u32 h + RGBA8) lazily; returns an ImTextureID, or 0 while loading / if missing.
struct Texture {
    unsigned long long id = 0;
    int width = 0, height = 0;
};
Texture GetTexture(const std::wstring& path);
// Frame times since the last call (between presents) and what this overlay cost in them; `tick` ms are added by the game thread.
void AddTickTime(float ms);
std::string TakePerformance();
float Linear(unsigned srgb);  // 0-255 -> linear light, from a table
// Any thread. Preload: read these files in the background before they are first drawn. Release: free every texture whose
// path starts with the prefix (a finished fight); stop drawing them first.
void PreloadTextures(std::vector<std::wstring> paths);
void ReleaseTextures(std::wstring prefix);
Texture WhiteTexture();  // 2x2 white (untextured draws)
Texture GreyTexture();   // 2x2 Unity default grey (unset slots of the Hopoo FX shaders)

// World-space effects pass (RoR2 particles with Hopoo's Cloud Remap shader, docs/ROR2_SOURCE_RUNTIME_PLAN.md).
// Render thread only: submit from the draw callback; drawn under the ImGui layers, no depth test.
// camera: right.xyz, up.xyz, forward.xyz, position.xyz, tan(fov/2), aspect, time (s), unused.
// material: tint rgba | externalAlpha, flags, fade, boost | alphaBoost, alphaBias, cutoff, - | cloud scroll |
//           main ST | cloud1 ST | cloud2 ST.  flags: 1 clouds, 2 remap disabled, 4 vertex colour, 8 vertex alpha.
// Colours are linear light (HDR); the pass tonemaps (ACES) and blends through an sRGB view. Opaque Cloud Remap draws carry
// _EmissionColor packed RGB8 in fade (x boost). greyDefaults: unset main / cloud / ramp slots sample Unity grey.
// blend: 0 alpha (SrcAlpha, 1-SrcAlpha), 1 additive (SrcAlpha, One), 2 premultiplied (One, 1-SrcAlpha), 3 One/One.
// textures: main, cloud1, cloud2, remap, normal (Texture::id; 0 = white).
struct WorldVertex { float x, y, z, u, v, r, g, b, a; float s = 1; };  // s: Cloud Remap FRESNEL factor
struct WorldDraw { unsigned long long textures[5] = {}; float material[32] = {}; float light[4] = {}; int blend = 0; unsigned first = 0, count = 0; bool greyDefaults = false; };
struct WorldFrame {
    float camera[16] = {};
    float nearZ = 0;  // > 0: occlude against the game's scene depth (reversed Z, camera near plane)
    std::vector<WorldVertex> vertices;
    std::vector<unsigned> indices;
    std::vector<WorldDraw> draws;
};
void SubmitWorld(WorldFrame frame);
void SubmitWorldBehind(WorldFrame frame);  // scenery: what was already submitted for this frame is drawn over it
void AppendWorld(WorldFrame frame);  // on top of what was already submitted for this frame
// A ground probe asked for the scene depth in the last ~10 s. The depth is only read back with a world frame, so somebody has
// to submit one even when there is nothing to draw (ror2_fx does).
bool GroundWanted();
// Scene-depth occlusion of the world pass (on by default when the game's depth buffer was found).
void SetSceneDepth(bool on);
// Which of the frame's scene-depth write passes is copied (>= 0: that pass, -1: every pass, the last executed wins).
void SetSceneDepthPass(int pass);
// Debug: draw the copied scene depth full screen (grey: near white).
void SetSceneDepthView(bool on);
// The visible scene surface under (x, z) between yTop and yTop - drop (world metres), from the last CPU copy of the scene
// depth (a few frames old, its own camera): nullopt when that spot is off screen / hidden / nothing is there. `why`:
// 0 hit, 1 no depth yet, 2 behind the camera, 3 off screen, 4 hidden by something nearer, 5 no surface. The readback
// starts with the first call and runs while effects draw. Any thread.
std::optional<float> GroundProbe(float x, float yTop, float z, float drop, int* why = nullptr);
// Effects fade under the game's HUD (the alpha of the game's HUD layer).
void SetHudMask(bool on);
void SetPreUiView(bool on);  // debug: show the HUD layer
// Hooks that find the game's scene depth buffer; must run before the game creates it (DLL start).
bool InstallDepthHooks();
// Render thread (inside the draw callback): a small picture of the game's own frame, read back before the overlay is drawn on it.
// x, y, w, h in a centred 1920x1080 picture; answer: the mean RED (0-1) of cols x rows cells, row by row. Call it every frame while
// the answer is needed; nothing is copied otherwise. nullptr until the first answer; `serial` grows with every new one (~12 per s).
struct ScreenProbe { float x = 0, y = 0, w = 0, h = 0; int cols = 0, rows = 0; };
const std::vector<float>* ReadScreen(const ScreenProbe& probe, unsigned* serial);
void ReportGpu();  // after a crash: logs a lost graphics device and what it was doing
bool WorldPassReady();  // shaders compiled and pipelines created

// Chunky display font for the BTD-style HUD (a heavy Windows system font, read-only), or nullptr -> default font.
void* HudFont();

// Configure the owner's extracted native face before Install; fallback uses a read-only Windows serif font.
void SetBossFontPath(const std::string& path);
void* BossFont();

}  // namespace nbl::platform::overlay
