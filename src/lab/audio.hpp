#pragma once
#include <vector>
#include <cstdint>
#include <string>

namespace nbl::lab::audio {
// Source-game sounds for imported bosses. tools/audio/build_boss_audio.py extracts the DS1 samples
// and TAE sound timings to mod/audio/<model>/audio.json; they play at the boss in sync with its
// current animation, independent of Nightreign's per-model Wwise banks.
void Init(const std::wstring& root);
// On spawn; replaces the previous boss's sounds. sourceGame picks the import_audio.json source_gain.
void Load(const std::string& model, const std::vector<int>& states = {}, const std::string& sourceGame = {});
// Select this actor's cached sound bank before controller-triggered sounds.
// Does not unload another actor's bank or interrupt its voices.
void SetActor(uintptr_t actor, uintptr_t player, const std::string& model,
              const std::vector<int>& states, const std::string& sourceGame);
void Unload();
void Tick(uintptr_t boss, uintptr_t player);
// Play a source WAV already registered by the currently loaded encounter pack.
void PlaySample(const std::string& file, float volume = 1.f, float pitchMin = 1.f, float pitchMax = 1.f);
// Play a Wwise event of the current actor's pack by name (audio.json "events": RoR2 effect / hit sounds).
void PlayEvent(const std::string& name);
// Independent encounter music; does not unload an imported boss's sound effects.
bool StartMusic(const std::wstring& relativeModPath);
void StopMusic();
struct MusicCandidate {
    std::string registry, encounter;
    float distance=0;
    bool engaged=false, alive=false, pending=false;
    int priority=0;
    float hpFraction=1;
    uintptr_t actor=0;  // original native effects select source phase music
};
// One imported track at a time. Only installed, decodable catalog assets may
// play; transitions fade out before the next stream is started.
void UpdateEncounterMusic(float dt, const std::vector<MusicCandidate>& candidates);

// Hollow Knight runtime voices with Unity AudioSource semantics. Files are
// decoded once (absolute paths); handles stay valid until stopped or finished.
// Music voices (MusicCue channels) use their own gain and survive StopVoices(false).
bool PreloadVoice(const std::wstring& path);
int PlayVoice(const std::wstring& path, float volume, float pitch, bool loop, bool music = false);
void StopVoice(int handle);
bool VoicePlaying(int handle);
void SetVoiceVolume(int handle, float volume);
void SetVoicePitch(int handle, float pitch);
// Looping music read from disk while it plays: a whole Terraria track (ADPCM) takes about 1 s per MB to decode at once.
int StreamVoice(const std::wstring& path, float volume);
void StopVoices(bool includeMusic);
void UnloadVoices();
// Any thread: decodes a clip into the shared cache, so that the first use on the game thread finds it ready.
// Every true needs one ForgetDecodedVoice.
bool DecodeVoice(const std::wstring& path);
void ForgetDecodedVoice(const std::wstring& path);
}  // namespace nbl::lab::audio
