#define MINIAUDIO_IMPLEMENTATION
#define MA_NO_ENCODING
#define MA_NO_GENERATION
#include "../../third_party/miniaudio/miniaudio.h"

#include "lab/audio.hpp"
#include <algorithm>
#include <cmath>
#include <chrono>
#include <filesystem>
#include <fstream>
#include <future>
#include <map>
#include <memory>
#include <random>
#include <set>
#include <vector>
#include <unordered_map>
#include <nlohmann/json.hpp>
#include "game/chr.hpp"
#include "game/camera.hpp"
#include "platform/log.hpp"

namespace nbl::lab::audio {
namespace fs = std::filesystem;
namespace log = platform::log;
namespace {
// end / cutoff: ELDEN RING "Play Until Event Ends Then Cutoff" (TAE Playback Behavior Type 1). Those cues are engine
// loops (Beast Clergyman's saw, Elden Beast's ringing, fire) rendered as 13-28 s files; played to the end and re-fired
// by looping clips they stacked into a constant drone (2026-10-22 owner test). They now stop when their event ends.
struct Event { float t = 0, volume = 1, pitchMin = 1, pitchMax = 1, end = -1; bool cutoff = false; std::vector<std::string> files; std::vector<int> whenEffectsAny;
               float chance = 1; };  // chance: share of crossings that play (DS3 locomotion voices)
struct State {
    ma_engine engine{};
    bool ready = false;
    fs::path root;
    std::map<int, std::vector<Event>> clips;
    std::map<std::string, std::unique_ptr<ma_sound>> samples;  // decoded once per boss
    struct Live { std::unique_ptr<ma_sound> sound; game::Tracked actor; int clip = -1; float end = -1, seen = -1; bool cutoff = false, stopped = false; };
    std::vector<Live> live;
    struct Pack { std::map<int,std::vector<Event>> clips; std::map<std::string,std::unique_ptr<ma_sound>> samples; std::map<std::string,Event> named; };
    std::map<std::string,Event> named;  // audio.json "events": Wwise events the controller plays by name (RoR2 effect spawns, hits)
    std::map<std::string,Pack> packs;
    std::string packKey;
    fs::path packDir;
    uintptr_t actor=0;
    uintptr_t listener=0;
    bool muted=false;
    std::chrono::steady_clock::time_point listenerAt{},reapAt{};
    struct Cursor { int animation = -1; float time = 0; uint64_t handle=0; };
    std::unordered_map<uintptr_t, Cursor> cursors;
    struct LayerCursors { uint64_t handle=0; std::map<int,float> times; };
    std::unordered_map<uintptr_t,LayerCursors> layerCursors;
    bool layeredTae=false;
    std::map<std::string, float> modelGain;   // single creatures off their source's level (audio_model_gain.json)
    std::map<std::string, float> sourceGain;  // per source game (import_audio.json): their raw samples differ in level
    float bossGain = 1;
    // Inverse-distance attenuation starts here. RoR2 bodies attack from 15-40 m (Templar minigun, Elder Lemurian
    // fireballs, Magma Worm): at 6 m their cues fell ~22 dB by 20 m and read as silent (owner 2026-10-22); RoR2's own
    // falloff is far gentler.
    float minDistance = 6;
    std::unique_ptr<ma_sound> music;
    struct Music { std::wstring path; ma_uint64 loopStart=0,loopEnd=ma_uint64(-1); };
    std::map<std::string,Music> musicCatalog;
    std::map<std::string,std::vector<std::pair<float,std::string>>> musicVariants;
    struct EffectVariant { std::string key; std::vector<int> effects; float maxHp=1; };
    std::map<std::string,std::vector<EffectVariant>> musicEffectVariants;
    std::map<std::string,std::set<std::string>> musicPhaseLatches;
    std::set<std::string> musicMissing;
    std::wstring currentMusic,desiredMusic;
    std::string musicEncounter;
    float musicFade=0;
    std::mt19937 rng{std::random_device{}()};
    // Hollow Knight AudioSource voices.
    struct Voice { std::unique_ptr<ma_sound> sound; bool music = false; float volume = 1; };
    std::map<std::wstring, std::unique_ptr<ma_sound>> voiceSamples;
    std::map<int, Voice> voices;
    std::map<int, std::future<std::unique_ptr<ma_sound>>> streams;  // StreamVoice: opened on a worker, handles shared with voices
    int nextVoice = 1;
} s;

void Free(std::unique_ptr<ma_sound>& sound) { ma_sound_uninit(sound.get()); sound.reset(); }

void Play(const Event& e, float gain, int clip = -1) {
    if (s.muted || e.files.empty() || gain <= 0.01f) return;
    if(!e.whenEffectsAny.empty() && std::none_of(e.whenEffectsAny.begin(),e.whenEffectsAny.end(),
        [](int effect){return game::HasSpEffect(s.actor,effect).value_or(false);}))return;
    if(const auto a=game::Position(s.actor), p=game::Position(s.listener);a && p)
        if(std::hypot(a->x-p->x,a->y-p->y,a->z-p->z)>80)return;
    const auto& name = e.files[std::uniform_int_distribution<size_t>(0, e.files.size() - 1)(s.rng)];
    const auto it = s.samples.find(name);
    if (it == s.samples.end()) return;
    if(!it->second) {
        auto sample=std::make_unique<ma_sound>();
        if(ma_sound_init_from_file_w(&s.engine,(s.packDir/name).wstring().c_str(),MA_SOUND_FLAG_DECODE,
                                    nullptr,nullptr,sample.get())!=MA_SUCCESS) {
            log::Warn("audio: cannot decode {}",(s.packDir/name).string()); s.samples.erase(it); return;
        }
        it->second=std::move(sample);
    }
    if(s.live.size()>=96)return;
    auto sound = std::make_unique<ma_sound>();
    if (ma_sound_init_copy(&s.engine, it->second.get(), 0, nullptr, sound.get()) != MA_SUCCESS) return;
    if(const auto p=game::Position(s.actor)) ma_sound_set_position(sound.get(),p->x,p->y,p->z);
    ma_sound_set_attenuation_model(sound.get(),ma_attenuation_model_inverse);
    ma_sound_set_min_distance(sound.get(),s.minDistance);
    ma_sound_set_max_distance(sound.get(),80);
    ma_sound_set_rolloff(sound.get(),1);
    ma_sound_set_doppler_factor(sound.get(),0);
    ma_sound_set_volume(sound.get(), e.volume * gain);
    const float low=std::clamp(e.pitchMin,.25f,4.f),high=std::clamp(e.pitchMax,low,4.f);
    ma_sound_set_pitch(sound.get(),std::uniform_real_distribution<float>(low,high)(s.rng));
    ma_sound_start(sound.get());
    s.live.push_back({std::move(sound),game::Track(s.actor),clip,e.end,e.t,e.cutoff && e.end > e.t});
}

// Cut "until event ends" cues of `boss` whose clip left, passed the event end, or wrapped / restarted (time went back).
// `time(clip)` = the clip's current time on that actor, or a negative value when it is not playing.
template <class TimeOf> void CutoffEnded(uintptr_t boss, TimeOf time) {
    for (auto& voice : s.live) {
        if (!voice.cutoff || voice.stopped || !voice.actor.valid() || voice.actor.chr != boss) continue;
        const float t = time(voice.clip);
        if (t < 0 || t >= voice.end || t + .05f < voice.seen) {
            ma_sound_stop_with_fade_in_milliseconds(voice.sound.get(), 80);
            voice.stopped = true;
        } else voice.seen = t;
    }
}
}  // namespace

void Init(const std::wstring& root) {
    s.root = root;
    // One gain for the imported-source bus, preserving relative event levels,
    // distance attenuation and the untouched native Nightreign audio mix.
    float masterGain = .8f;
    try {
        std::ifstream input(s.root / "data" / "import_audio.json");
        if (input) {
            const auto j = nlohmann::json::parse(input);
            const float configured = j.at("master_gain");
            if (!std::isfinite(configured) || configured <= 0 || configured > 1)
                throw std::runtime_error("master_gain must be finite and in (0, 1]");
            masterGain = configured;
            const auto sourceGain = j.value("source_gain", nlohmann::json::object());  // items() of a temporary dangles
            for (const auto& [game, gain] : sourceGain.items()) {
                const float g = gain.get<float>();
                if (!std::isfinite(g) || g <= 0 || g > 1) throw std::runtime_error("source_gain values must be in (0, 1]");
                s.sourceGain[game] = g;
            }
        }
    } catch (const std::exception& e) {
        log::Warn("audio: invalid import_audio.json; using gain {}: {}", masterGain, e.what());
    }
    try {
        std::ifstream input(s.root / "data" / "audio_model_gain.json");
        if (input) {
            const auto j = nlohmann::json::parse(input);
            for (const auto& [model, gain] : j.items())
                if (gain.is_number()) s.modelGain[model] = std::clamp(gain.get<float>(), .1f, 4.f);
        }
    } catch (const std::exception& e) {
        log::Warn("audio: invalid audio_model_gain.json: {}", e.what());
    }
    if (ma_engine_init(nullptr, &s.engine) != MA_SUCCESS) { log::Warn("audio: no output device; source sounds disabled"); return; }
    ma_engine_set_volume(&s.engine, masterGain);
    s.ready = true;
    try {
        std::ifstream input(s.root/"data/poopreign/music_status.json");
        if(input) {
            const auto j=nlohmann::json::parse(input);
            for(const auto& [id,m]:j.at("tracks").items())if(m.value("installed",false) && m.value("status",std::string())=="DECODED") {
                const fs::path path=m.at("file").get<std::string>();
                if(!fs::exists(s.root/"mod"/path))continue;
                State::Music music;music.path=path.wstring();
                const auto identity=m.value("identity",nlohmann::json::object());
                music.loopStart=identity.value("loop_start",ma_uint64(0));
                music.loopEnd=identity.value("loop_end",ma_uint64(-1));
                s.musicCatalog.emplace(id,std::move(music));
                if(m.contains("registry") && m.contains("below_hp"))
                    s.musicVariants[m.at("registry").get<std::string>()].push_back({m.at("below_hp").get<float>(),id});
                if(m.contains("registry") && m.contains("when_sp_effects")) {
                    const auto effects=m.at("when_sp_effects").get<std::vector<int>>();
                    const float hp=m.value("max_hp",1.f);
                    if(effects.empty() || !std::isfinite(hp) || hp<=0 || hp>1 ||
                       std::any_of(effects.begin(),effects.end(),[](int effect){return effect<=0;}))
                        throw std::runtime_error("invalid original music phase predicate");
                    s.musicEffectVariants[m.at("registry").get<std::string>()].push_back({id,effects,hp});
                }
            }
            for(auto& [_,variants]:s.musicVariants)std::sort(variants.begin(),variants.end(),[](const auto& a,const auto& b){return a.first>b.first;});
        }
        log::Info("audio: {} installed source music bindings (files re-opened by the decoder on engagement)",s.musicCatalog.size());
    } catch(const std::exception& e) { log::Warn("audio: source music catalog rejected: {}",e.what()); }
    log::Info("audio: engine ready ({} Hz); imported master gain {} ({} dB)",
        ma_engine_get_sample_rate(&s.engine), ma_engine_get_volume(&s.engine), 20.f * std::log10(masterGain));
}

void Unload() {
    for (auto& sound : s.live) Free(sound.sound);
    s.live.clear();
    for (auto& [_, sound] : s.samples) if(sound) Free(sound);
    s.samples.clear();
    s.clips.clear();
    s.cursors.clear();
    s.layerCursors.clear();
    for(auto& [_,pack]:s.packs)for(auto& [__,sound]:pack.samples)if(sound)Free(sound);
    s.packs.clear();s.packKey.clear();s.actor=0;
}

void StopMusic() {
    if(s.music) { ma_sound_stop(s.music.get()); Free(s.music); }
    s.currentMusic.clear();
}
bool StartMusic(const std::wstring& relativeModPath) {
    StopMusic();
    if(!s.ready) return false;
    const fs::path path=s.root/L"mod"/relativeModPath;
    auto music=std::make_unique<ma_sound>();
    if(ma_sound_init_from_file_w(&s.engine,path.wstring().c_str(),MA_SOUND_FLAG_STREAM|MA_SOUND_FLAG_NO_SPATIALIZATION,
        nullptr,nullptr,music.get())!=MA_SUCCESS) { log::Warn("audio: cannot open encounter music"); return false; }
    ma_sound_set_looping(music.get(),MA_TRUE);
    ma_sound_set_volume(music.get(),.65f);
    ma_sound_start(music.get()); s.music=std::move(music);
    log::Info("audio: started source encounter music {}",path.filename().string());
    return true;
}

void UpdateEncounterMusic(float dt,const std::vector<MusicCandidate>& candidates) {
    if(!s.ready)return;
    const MusicCandidate* best=nullptr;
    for(const auto& c:candidates) {
        if(!c.engaged || (!c.alive && !c.pending) || c.distance>65)continue;
        if(!s.musicCatalog.contains(c.registry)) {
            if(!c.registry.starts_with("vanilla.") && s.musicMissing.insert(c.registry).second)   // the game's own bosses keep the game's music
                log::Warn("audio: {} engaged but has no installed verified source music; no substitution",c.registry);
            continue;
        }
        if(!best || c.priority>best->priority ||
           (c.priority==best->priority && c.alive && !best->alive) ||
           (c.priority==best->priority && c.alive==best->alive &&
            ((c.encounter==s.musicEncounter && best->encounter!=s.musicEncounter) ||
             ((c.encounter==s.musicEncounter)==(best->encounter==s.musicEncounter) && c.distance<best->distance))))best=&c;
    }
    auto track=best?best->registry:std::string();
    if(best)if(const auto variants=s.musicVariants.find(track);variants!=s.musicVariants.end())
        for(const auto& [below,key]:variants->second)if(best->hpFraction<below)track=key;
    if(best && best->actor)if(const auto variants=s.musicEffectVariants.find(best->registry);variants!=s.musicEffectVariants.end()) {
        const auto encounter=best->encounter+":"+best->registry+":"+std::to_string(game::Handle(best->actor));
        if(s.musicPhaseLatches.size()>128 && !s.musicPhaseLatches.contains(encounter))s.musicPhaseLatches.clear();
        auto& latches=s.musicPhaseLatches[encounter];
        for(const auto& variant:variants->second) {
            const bool sourceCondition=best->hpFraction<=variant.maxHp && std::all_of(variant.effects.begin(),variant.effects.end(),
                [&](int effect){return game::HasSpEffect(best->actor,effect).value_or(false);});
            if(sourceCondition && latches.insert(variant.key).second)
                log::Info("audio: original phase condition latched registry={} track={} actor={:#x}",best->registry,variant.key,best->actor);
            if(latches.contains(variant.key))track=variant.key;
        }
    }
    const auto desired=best?s.musicCatalog.at(track).path:std::wstring();
    if(desired!=s.desiredMusic) {
        s.desiredMusic=desired;
        s.musicFade=s.music?.5f:0;
        if(s.music)ma_sound_set_fade_in_milliseconds(s.music.get(),ma_sound_get_volume(s.music.get()),0,500);
    }
    if(best)s.musicEncounter=best->encounter;
    else s.musicEncounter.clear();
    if(s.musicFade>0) { s.musicFade-=std::max(0.f,dt);if(s.musicFade>0)return; }
    if(s.currentMusic==s.desiredMusic)return;
    StopMusic();s.currentMusic.clear();
    if(s.desiredMusic.empty())return;
    if(!StartMusic(s.desiredMusic)) { s.desiredMusic.clear();return; }
    s.currentMusic=s.desiredMusic;
    if(best) {
        const auto& m=s.musicCatalog.at(track);
        if(m.loopEnd>m.loopStart && m.loopEnd!=ma_uint64(-1))
            ma_data_source_set_loop_point_in_pcm_frames(ma_sound_get_data_source(s.music.get()),m.loopStart,m.loopEnd);
        log::Info("audio: source music engaged registry={} encounter={}",best->registry,best->encounter);
    }
    ma_sound_set_fade_in_milliseconds(s.music.get(),0,.65f,500);
}

void Load(const std::string& model, const std::vector<int>& states, const std::string& sourceGame) {
    if (!s.ready) return;
    s.layeredTae=sourceGame.starts_with("Elden Ring");
    std::string key=model+":"+sourceGame;
    for(int state:states)key+=":"+std::to_string(state);
    if(key==s.packKey)return;
    if(!s.packKey.empty()) {
        auto& old=s.packs[s.packKey];
        old.clips.swap(s.clips);old.samples.swap(s.samples);old.named.swap(s.named);
    }
    s.clips.clear();s.samples.clear();
    s.packKey=key;
    s.bossGain = s.sourceGain.contains(sourceGame) ? s.sourceGain.at(sourceGame) : 1.f;
    if (const auto it = s.modelGain.find(model); it != s.modelGain.end()) s.bossGain *= it->second;
    s.minDistance = sourceGame == "Risk of Rain 2" ? 15.f : 6.f;
    const fs::path dir = s.root / "mod" / "audio" / model;
    s.packDir=dir;
    if(const auto cached=s.packs.find(key);cached!=s.packs.end()) {
        cached->second.clips.swap(s.clips);cached->second.samples.swap(s.samples);cached->second.named.swap(s.named);return;
    }
    s.packs.emplace(key,State::Pack{});
    std::ifstream input(dir / "audio.json");
    if (!input) return;
    try {
        const auto j = nlohmann::json::parse(input);
        for (const auto& [anim, events] : j.at("clips").items())
            for (const auto& e : events) {
                // Sekiro "Play Sound By State Info": only the variant's own weapon/state sounds (e.g. mallet vs bell).
                const int state = e.value("state", 0);
                if (state != 0 && !states.empty() && std::find(states.begin(), states.end(), state) == states.end()) continue;
                Event ev{e.at("t"), e.value("volume", 1.f),e.value("pitch_min",1.f),e.value("pitch_max",1.f),e.value("end",-1.f),
                         e.value("cutoff",false),e.at("files").get<std::vector<std::string>>()};
                ev.whenEffectsAny=e.value("when_effect_any",std::vector<int>{});
                ev.chance=std::clamp(e.value("chance",1.f),0.f,1.f);
                for (const auto& f : ev.files) {
                    if (s.samples.contains(f)) continue;
                    s.samples.emplace(f,nullptr); // decode only when first heard
                }
                s.clips[std::stoi(anim)].push_back(std::move(ev));
            }
        const auto named = j.value("events", nlohmann::json::object());  // a named copy: items() of a temporary dangles
        for (const auto& [name, e] : named.items()) {
            Event ev{0.f, e.value("volume", 1.f), 1.f, 1.f, -1.f, false, e.at("files").get<std::vector<std::string>>()};
            for (const auto& f : ev.files) if (!s.samples.contains(f)) s.samples.emplace(f, nullptr);
            s.named[name] = std::move(ev);
        }
        // Controller-triggered sounds (Minecraft ambient / hurt / death): registered for PlaySample, not tied to a clip.
        for (const auto& f : j.value("samples", std::vector<std::string>{})) {
            if (s.samples.contains(f)) continue;
            s.samples.emplace(f,nullptr);
        }
        for (auto& [_, events] : s.clips) std::sort(events.begin(), events.end(), [](const auto& a, const auto& b) { return a.t < b.t; });
        log::Info("audio: {} loaded {} samples for {} clips (gain {})", model, s.samples.size(), s.clips.size(), s.bossGain);
    } catch (const std::exception& e) {
        log::Warn("audio: {} audio.json invalid: {}", model, e.what());
        s.clips.clear();s.samples.clear();s.named.clear();
    }
}

void SetActor(uintptr_t actor, uintptr_t player, const std::string& model,
              const std::vector<int>& states, const std::string& sourceGame) {
    s.actor=actor;s.listener=player;s.muted=false;
    const auto at=game::Position(actor), listener=game::Position(player);
    if(!at || !listener || std::hypot(at->x-listener->x,at->y-listener->y,at->z-listener->z)>90) {
        s.muted=true;return;
    }
    Load(model,states,sourceGame);
    if(!s.ready)return;
    const auto now=std::chrono::steady_clock::now();
    if(std::chrono::duration<float>(now-s.listenerAt).count()<1.f/60.f)return;
    s.listenerAt=now;
    if(const auto p=game::Position(player)) {
        ma_engine_listener_set_position(&s.engine,0,p->x,p->y,p->z);
        if(const auto camera=game::MainCamera(&*p))
            ma_engine_listener_set_direction(&s.engine,0,camera->forward.x,camera->forward.y,camera->forward.z);
    }
}

void Tick(uintptr_t boss, uintptr_t player) {
    if (!s.ready) return;
    const auto now=std::chrono::steady_clock::now();
    if(std::chrono::duration<float>(now-s.reapAt).count()>=.01f) {
    s.reapAt=now;
    std::erase_if(s.live, [](auto& voice) {
        if(voice.actor.valid() && !ma_sound_at_end(voice.sound.get()) && !(voice.stopped && !ma_sound_is_playing(voice.sound.get()))) {
            if(const auto p=game::Position(voice.actor.chr))ma_sound_set_position(voice.sound.get(),p->x,p->y,p->z);
            return false;
        }
        Free(voice.sound);
        return true;
    });
    }
    if(s.muted)return;
    if (s.clips.empty() || !boss) return;
    if(s.layeredTae) {
        auto& cursor=s.layerCursors[boss];
        const auto handle=game::Handle(boss);
        if(cursor.handle!=handle) {cursor={};cursor.handle=handle;}
        const auto samples=game::RecentAnimationSamples(boss);
        CutoffEnded(boss,[&](int clip){
            const auto it=std::find_if(samples.begin(),samples.end(),[&](const auto& sample){return sample.id==clip;});
            return it==samples.end()?-1.f:it->time;
        });
        for(const auto& sample:samples) {
            const auto clip=s.clips.find(sample.id);
            if(clip==s.clips.end())continue;
            const auto previous=cursor.times.find(sample.id);
            float from=previous==cursor.times.end()?-1.f:previous->second;
            const float to=sample.time;
            // A re-entered clip starts a new event timeline; a native loop
            // retains a previous engine time greater than the wrapped time.
            if(to<from && sample.previousTime>=0 && sample.previousTime<=to)from=-1;
            cursor.times[sample.id]=to;
            for(const auto& event:clip->second) {
                const bool crossed=to>=from?(event.t>from && event.t<=to):(event.t>from || event.t<=to);
                if(crossed)Play(event,s.bossGain,sample.id);
            }
        }
        std::erase_if(cursor.times,[&](const auto& entry){
            return std::none_of(samples.begin(),samples.end(),[&](const auto& sample){return sample.id==entry.first;});
        });
        return;
    }
    const auto cur = game::CurrentAnimation(boss);
    if (!cur) return;
    auto& cursor = s.cursors[boss];
    const auto handle=game::Handle(boss);
    if(cursor.handle!=handle) { cursor={};cursor.handle=handle; }
    const bool changed = cur->id != cursor.animation;
    const float from = changed ? -1.f : cursor.time, to = cur->time;
    cursor.animation = cur->id;
    cursor.time = to;
    CutoffEnded(boss, [&](int clip) { return clip == cur->id ? cur->time : -1.f; });
    const auto it = s.clips.find(cur->id);
    if (it == s.clips.end()) return;
    // Voices follow their source actor in miniaudio's 3D scene. Avoid emitting
    // inaudible distant clips; attenuation/panning are evaluated by the mixer.
    float gain = 1;
    if (const auto bp = game::Position(boss), pp = game::Position(player); bp && pp) {
        const float d = std::hypot(bp->x - pp->x, bp->y - pp->y, bp->z - pp->z);
        gain = d > 80 ? 0 : 1;
    }
    for (const auto& e : it->second) {
        // Fire events crossed this frame; a looping clip wraps back to the start.
        const bool crossed = to >= from ? (e.t > from && e.t <= to) : (e.t > from || e.t <= to);
        if (crossed && (e.chance >= 1 || std::uniform_real_distribution<float>(0, 1)(s.rng) < e.chance)) Play(e, gain * s.bossGain, cur->id);
    }
}

namespace {
constexpr float kVoiceMusicGain = .65f;  // same level as the encounter music stream
ma_sound* VoiceSample(const std::wstring& path) {
    if (const auto it = s.voiceSamples.find(path); it != s.voiceSamples.end()) return it->second.get();
    auto sound = std::make_unique<ma_sound>();
    if (ma_sound_init_from_file_w(&s.engine, path.c_str(), MA_SOUND_FLAG_DECODE | MA_SOUND_FLAG_NO_SPATIALIZATION, nullptr, nullptr, sound.get()) != MA_SUCCESS) {
        log::Warn("audio: cannot decode Hollow Knight clip {}", fs::path(path).filename().string());
        s.voiceSamples.emplace(path, nullptr);
        return nullptr;
    }
    return s.voiceSamples.emplace(path, std::move(sound)).first->second.get();
}
void ReapVoices() {
    for (auto it = s.voices.begin(); it != s.voices.end();) {
        if (!ma_sound_is_looping(it->second.sound.get()) && ma_sound_at_end(it->second.sound.get())) {
            Free(it->second.sound);
            it = s.voices.erase(it);
        } else ++it;
    }
}
}  // namespace

bool PreloadVoice(const std::wstring& path) { return s.ready && VoiceSample(path); }

int PlayVoice(const std::wstring& path, float volume, float pitch, bool loop, bool music) {
    if (!s.ready || !std::isfinite(volume) || !std::isfinite(pitch)) return 0;
    ReapVoices();
    ma_sound* sample = VoiceSample(path);
    if (!sample || s.voices.size() > 96) return 0;
    auto sound = std::make_unique<ma_sound>();
    if (ma_sound_init_copy(&s.engine, sample, MA_SOUND_FLAG_NO_SPATIALIZATION, nullptr, sound.get()) != MA_SUCCESS) return 0;
    const float gain = music ? kVoiceMusicGain : s.bossGain;
    ma_sound_set_volume(sound.get(), std::clamp(volume, 0.f, 4.f) * gain);
    ma_sound_set_pitch(sound.get(), std::clamp(pitch, .05f, 4.f));
    ma_sound_set_looping(sound.get(), loop ? MA_TRUE : MA_FALSE);
    ma_sound_start(sound.get());
    const int handle = s.nextVoice++;
    s.voices.emplace(handle, State::Voice{std::move(sound), music, volume});
    return handle;
}

namespace {
void StopStream(std::future<std::unique_ptr<ma_sound>>& stream) {
    if (auto sound = stream.get()) { ma_sound_stop(sound.get()); Free(sound); }
}
}  // namespace

void StopVoice(int handle) {
    if (const auto it = s.streams.find(handle); it != s.streams.end()) { StopStream(it->second); s.streams.erase(it); return; }
    if (const auto it = s.voices.find(handle); it != s.voices.end()) {
        ma_sound_stop(it->second.sound.get());
        Free(it->second.sound);
        s.voices.erase(it);
    }
}

int StreamVoice(const std::wstring& path, float volume) {
    if (!s.ready || !std::isfinite(volume)) return 0;
    // Opening waits for the first second of sound (0.1 s for ADPCM), so a worker does it and starts the sound.
    const float gain = std::clamp(volume, 0.f, 4.f) * kVoiceMusicGain;
    const int handle = s.nextVoice++;
    s.streams.emplace(handle, std::async(std::launch::async, [path, gain]() -> std::unique_ptr<ma_sound> {
        auto sound = std::make_unique<ma_sound>();
        if (ma_sound_init_from_file_w(&s.engine, path.c_str(), MA_SOUND_FLAG_STREAM | MA_SOUND_FLAG_NO_SPATIALIZATION,
                                      nullptr, nullptr, sound.get()) != MA_SUCCESS) {
            log::Warn("audio: cannot stream {}", fs::path(path).filename().string());
            return nullptr;
        }
        ma_sound_set_volume(sound.get(), gain);
        ma_sound_set_looping(sound.get(), MA_TRUE);
        ma_sound_start(sound.get());
        return sound;
    }));
    return handle;
}

bool VoicePlaying(int handle) {
    const auto it = s.voices.find(handle);
    return it != s.voices.end() && (ma_sound_is_looping(it->second.sound.get()) || !ma_sound_at_end(it->second.sound.get()));
}

void SetVoiceVolume(int handle, float volume) {
    if (const auto it = s.voices.find(handle); it != s.voices.end() && std::isfinite(volume)) {
        it->second.volume = volume;
        ma_sound_set_volume(it->second.sound.get(), std::clamp(volume, 0.f, 4.f) * (it->second.music ? kVoiceMusicGain : s.bossGain));
    }
}

void SetVoicePitch(int handle, float pitch) {
    if (const auto it = s.voices.find(handle); it != s.voices.end() && std::isfinite(pitch))
        ma_sound_set_pitch(it->second.sound.get(), std::clamp(pitch, .05f, 4.f));
}

void StopVoices(bool includeMusic) {
    if (includeMusic) {
        for (auto& [_, stream] : s.streams) StopStream(stream);
        s.streams.clear();
    }
    for (auto it = s.voices.begin(); it != s.voices.end();) {
        if (!includeMusic && it->second.music) { ++it; continue; }
        ma_sound_stop(it->second.sound.get());
        Free(it->second.sound);
        it = s.voices.erase(it);
    }
}

bool DecodeVoice(const std::wstring& path) {
    auto* manager = s.ready ? ma_engine_get_resource_manager(&s.engine) : nullptr;
    return manager && ma_resource_manager_register_file_w(manager, path.c_str(), MA_RESOURCE_MANAGER_DATA_SOURCE_FLAG_DECODE) == MA_SUCCESS;
}
void ForgetDecodedVoice(const std::wstring& path) {
    if (auto* manager = s.ready ? ma_engine_get_resource_manager(&s.engine) : nullptr) ma_resource_manager_unregister_file_w(manager, path.c_str());
}

void UnloadVoices() {
    StopVoices(true);
    for (auto& [_, sound] : s.voiceSamples)
        if (sound) Free(sound);
    s.voiceSamples.clear();
}

void PlayEvent(const std::string& name) {
    if(!s.ready || s.muted)return;
    const auto it=s.named.find(name);
    static int logged=0;
    if(logged<40){++logged;log::Info("audio: event {} {}",name,it!=s.named.end()?"plays":"not in this pack");}
    if(it!=s.named.end())Play(it->second,s.bossGain);
}

void PlaySample(const std::string& file, float volume,float pitchMin,float pitchMax) {
    if(!s.ready || !std::isfinite(volume) || volume<=0.f)return;
    if(!std::isfinite(pitchMin)||!std::isfinite(pitchMax)||pitchMin<=0||pitchMax<pitchMin)return;
    if(const auto it=s.samples.find(file);it!=s.samples.end())Play(Event{0.f,volume,pitchMin,pitchMax,-1.f,false,{file}},s.bossGain);
}
}  // namespace nbl::lab::audio
