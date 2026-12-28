// tk2d animation, renderer/material, particle, text and audio actions.
#include "hk/hk_action_util.hpp"
#include "hk/hk_particles.hpp"

namespace nbl::hk {

// Text component (TextMeshPro stand-in) used by the boss title cards.
class TextMeshC : public Component {
public:
    std::string_view TypeName() const override { return "TextMeshPro"; }
    std::string text;
    Color color{};
    float fontSize = 1;
    int alignment = 0;
};

namespace {

// ---------------------------------------------------------------- tk2d
void FillAnimEventData(const Clip* clip, int frame) {
    if (!clip || frame < 0 || frame >= int(clip->frames.size())) return;
    auto& d = CurrentEventData();
    d.intData = clip->frames[frame].eventInt;
    d.stringData = clip->frames[frame].info;
    d.floatData = clip->frames[frame].eventFloat;
}

class Tk2dPlayAnimation : public Action {
    POwner target; PString clip;
public:
    explicit Tk2dPlayAnimation(const ParamReader& p) : target(p.Owner("gameObject")), clip(p.String("clipName")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) if (auto* a = g->Get<Tk2dAnimator>()) a->Play(clip.Value());
        Finish();
    }
};
HK_ACTION(Tk2dPlayAnimation);

class Tk2dPlayAnimationWithEvents : public Action {
    POwner target; PString clip; std::string triggerEvent, completeEvent;
public:
    explicit Tk2dPlayAnimationWithEvents(const ParamReader& p) : target(p.Owner("gameObject")), clip(p.String("clipName")), triggerEvent(p.Event("animationTriggerEvent")), completeEvent(p.Event("animationCompleteEvent")) {}
    void OnEnter() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        Tk2dAnimator* a = g ? g->Get<Tk2dAnimator>() : nullptr;
        if (!a) return;
        a->Play(clip.Value());
        Fsm* f = fsm;
        // Delegates persist on the animator (as in tk2d) until replaced.
        if (!triggerEvent.empty()) {
            const std::string e = triggerEvent;
            a->eventTriggered = [f, e](Tk2dAnimator*, const Clip* c, int frame) { FillAnimEventData(c, frame); f->Event(e); };
        }
        if (!completeEvent.empty()) {
            const std::string e = completeEvent;
            a->completed = [f, e](Tk2dAnimator* anim, const Clip* c) {
                CurrentEventData().intData = anim->library ? anim->library->IndexOf(c) : -1;
                f->Event(e);
            };
        }
    }
};
HK_ACTION(Tk2dPlayAnimationWithEvents);

class Tk2dWatchAnimationEvents : public Action {
    POwner target; std::string triggerEvent, completeEvent; Tk2dAnimator* anim = nullptr;
public:
    explicit Tk2dWatchAnimationEvents(const ParamReader& p) : target(p.Owner("gameObject")), triggerEvent(p.Event("animationTriggerEvent")), completeEvent(p.Event("animationCompleteEvent")) {}
    void OnEnter() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        anim = g ? g->Get<Tk2dAnimator>() : nullptr;
        if (!anim) return;
        Fsm* f = fsm;
        if (!triggerEvent.empty()) {
            const std::string e = triggerEvent;
            anim->eventTriggered = [f, e](Tk2dAnimator*, const Clip* c, int frame) { FillAnimEventData(c, frame); f->Event(e); };
        }
        if (!completeEvent.empty()) {
            const std::string e = completeEvent;
            anim->completed = [f, e](Tk2dAnimator* a, const Clip* c) { CurrentEventData().intData = a->library ? a->library->IndexOf(c) : -1; f->Event(e); };
        }
    }
    void OnUpdate() override {
        if (anim && !anim->playing) { fsm->Event(completeEvent); Finish(); }
    }
};
HK_ACTION(Tk2dWatchAnimationEvents);

class Tk2dPlayFrame : public Action {
    POwner target; PInt frame;
public:
    explicit Tk2dPlayFrame(const ParamReader& p) : target(p.Owner("gameObject")), frame(p.Int("frame")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) if (auto* a = g->Get<Tk2dAnimator>()) a->PlayFromFrame(frame.Value());
        Finish();
    }
};
HK_ACTION(Tk2dPlayFrame);

class Tk2dPauseAnimation : public Action {
    POwner target; PBool pause; bool everyFrame; Tk2dAnimator* anim = nullptr;
    void Do() { if (anim && anim->paused != pause.Value()) { if (pause.Value()) anim->Pause(); else anim->Resume(); } }
public:
    explicit Tk2dPauseAnimation(const ParamReader& p) : target(p.Owner("gameObject")), pause(p.Bool("pause")), everyFrame(p.PlainBool("everyframe")) {}
    void OnEnter() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        anim = g ? g->Get<Tk2dAnimator>() : nullptr;
        Do();
        if (!everyFrame) Finish();
    }
    void OnUpdate() override { Do(); }
};
HK_ACTION(Tk2dPauseAnimation);

class Tk2dSpriteSetColor : public Action {
    POwner target; PColor color; bool everyFrame; Tk2dSprite* sprite = nullptr;
    void Do() { if (sprite) sprite->color = color.Value(); }
public:
    explicit Tk2dSpriteSetColor(const ParamReader& p) : target(p.Owner("gameObject")), color(p.ColorP("color")), everyFrame(p.PlainBool("everyframe")) {}
    void OnEnter() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        sprite = g ? g->Get<Tk2dSprite>() : nullptr;
        Do();
        if (!everyFrame) Finish();
    }
    void OnUpdate() override { Do(); }
};
HK_ACTION(Tk2dSpriteSetColor);

// ---------------------------------------------------------------- renderers / materials
class SetMeshRenderer : public Action {
    POwner target; PBool active;
public:
    explicit SetMeshRenderer(const ParamReader& p) : target(p.Owner("gameObject")), active(p.Bool("active")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) if (auto* r = g->Get<MeshRendererC>()) r->enabled = active.Value();
        Finish();
    }
};
HK_ACTION(SetMeshRenderer);

class SetSpriteRenderer : public Action {
    POwner target; PBool active;
public:
    explicit SetSpriteRenderer(const ParamReader& p) : target(p.Owner("gameObject")), active(p.Bool("active")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) if (auto* r = g->Get<SpriteRendererC>()) r->enabled = active.Value();
        Finish();
    }
};
HK_ACTION(SetSpriteRenderer);

std::vector<MaterialInst>* Materials(GameObject* g) {
    if (!g) return nullptr;
    if (auto* r = g->Get<MeshRendererC>()) return &r->materials;
    if (auto* r = g->Get<SpriteRendererC>()) return &r->materials;
    if (auto* r = g->Get<ParticleSystemC>()) return &r->materials;
    return nullptr;
}

class SetMaterialColor : public Action {
    POwner target; PInt index; PObj material; PString namedColor; PColor color; bool everyFrame;
    void Do() {
        if (color.IsNone()) return;
        const std::string name = namedColor.Value().empty() ? "_Color" : namedColor.Value();
        if (!material.Value().empty()) { W().sharedMaterialColors[material.Value()][name] = color.Value(); return; }
        auto* mats = Materials(fsm->GetOwnerDefaultTarget(target));
        if (!mats || mats->empty()) return;
        const int i = index.Value();
        if (i < 0 || i >= int(mats->size())) return;
        (*mats)[i].instanced = true;
        (*mats)[i].colors[name] = color.Value();
    }
public:
    explicit SetMaterialColor(const ParamReader& p) : target(p.Owner("gameObject")), index(p.Int("materialIndex")), material(p.Obj("material")), namedColor(p.String("namedColor")), color(p.ColorP("color")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(SetMaterialColor);

class GetMaterialColor : public Action {
    POwner target; PInt index; PObj material; PString namedColor; PColor color; std::string fail;
public:
    explicit GetMaterialColor(const ParamReader& p) : target(p.Owner("gameObject")), index(p.Int("materialIndex")), material(p.Obj("material")), namedColor(p.String("namedColor")), color(p.ColorP("color")), fail(p.Event("fail")) {}
    void OnEnter() override {
        if (!color.IsNone()) {
            const std::string name = namedColor.Value().empty() ? "_Color" : namedColor.Value();
            if (!material.Value().empty()) {
                auto& shared = W().sharedMaterialColors[material.Value()];
                if (auto it = shared.find(name); it != shared.end()) color.Set(it->second);
                else if (auto m = W().materials.find(material.Value()); m != W().materials.end() && m->second.colors.contains(name)) color.Set(m->second.colors.at(name));
                else fsm->Event(fail);
            } else if (auto* mats = Materials(fsm->GetOwnerDefaultTarget(target)); mats && index.Value() >= 0 && index.Value() < int(mats->size())) {
                const MaterialInst& m = (*mats)[index.Value()];
                if (auto it = m.colors.find(name); it != m.colors.end()) color.Set(it->second);
                else fsm->Event(fail);
            }
        }
        Finish();
    }
};
HK_ACTION(GetMaterialColor);

class SetTrailRenderer : public Action {
public:
    explicit SetTrailRenderer(const ParamReader&) {}
    void OnEnter() override { Finish(); }
};
HK_ACTION(SetTrailRenderer);

class AnimatorPlay : public Action {
    POwner target; PString state; bool everyFrame;
public:
    explicit AnimatorPlay(const ParamReader& p) : target(p.Owner("gameObject")), state(p.String("stateName")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) if (auto* a = g->Get<AnimatorC>()) a->Play(state.Value());
        if (!everyFrame) Finish();
    }
};
HK_ACTION(AnimatorPlay);

// ---------------------------------------------------------------- particles
ParticleSystemC* Particles(Fsm* fsm, const POwner& o) {
    GameObject* g = fsm->GetOwnerDefaultTarget(o);
    return g ? g->Get<ParticleSystemC>() : nullptr;
}

class PlayParticleEmitter : public Action {
    POwner target; PInt emit;
public:
    explicit PlayParticleEmitter(const ParamReader& p) : target(p.Owner("gameObject")), emit(p.Int("emit")) {}
    void OnEnter() override {
        if (ParticleSystemC* ps = Particles(fsm, target)) {
            if (!ps->isPlaying() && emit.Value() <= 0) ps->Play();
            else if (emit.Value() > 0) ps->Emit(emit.Value());
        }
        Finish();
    }
};
HK_ACTION(PlayParticleEmitter);

class StopParticleEmitter : public Action {
    POwner target;
public:
    explicit StopParticleEmitter(const ParamReader& p) : target(p.Owner("gameObject")) {}
    void OnEnter() override { if (ParticleSystemC* ps = Particles(fsm, target); ps && ps->isPlaying()) ps->Stop(); Finish(); }
};
HK_ACTION(StopParticleEmitter);

class PlayParticleEmitterInState : public Action {
    POwner target;
public:
    explicit PlayParticleEmitterInState(const ParamReader& p) : target(p.Owner("gameObject")) {}
    void OnEnter() override { if (ParticleSystemC* ps = Particles(fsm, target); ps && !ps->isPlaying()) ps->Play(); }
    void OnExit() override { if (ParticleSystemC* ps = Particles(fsm, target); ps && ps->isPlaying()) ps->Stop(); }
};
HK_ACTION(PlayParticleEmitterInState);

class SetParticleEmission : public Action {
    POwner target; PBool emission;
public:
    explicit SetParticleEmission(const ParamReader& p) : target(p.Owner("gameObject")), emission(p.Bool("emission")) {}
    void OnEnter() override { if (ParticleSystemC* ps = Particles(fsm, target)) ps->emissionEnabled = emission.Value(); Finish(); }
};
HK_ACTION(SetParticleEmission);

class SetParticleEmissionRate : public Action {
    POwner target; PFloat rate; bool everyFrame; ParticleSystemC* ps = nullptr;
public:
    explicit SetParticleEmissionRate(const ParamReader& p) : target(p.Owner("gameObject")), rate(p.Float("emissionRate")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { ps = Particles(fsm, target); if (ps) ps->rateOverride = rate.Value(); if (!everyFrame) Finish(); }
    void OnUpdate() override { if (ps) ps->rateOverride = rate.Value(); }
};
HK_ACTION(SetParticleEmissionRate);

class SetParticleEmissionSpeed : public Action {
    POwner target; PFloat speed; bool everyFrame; ParticleSystemC* ps = nullptr;
    void Do() { if (ps) { ps->startSpeed.mode = 0; ps->startSpeed.scalar = speed.Value(); } }
public:
    explicit SetParticleEmissionSpeed(const ParamReader& p) : target(p.Owner("gameObject")), speed(p.Float("emissionSpeed")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { ps = Particles(fsm, target); Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(SetParticleEmissionSpeed);

// ---------------------------------------------------------------- text
TextMeshC* Text(GameObject* g) { return g ? g->Get<TextMeshC>() : nullptr; }

class SetTextMeshProColor : public Action {
    POwner target; PColor color; bool everyFrame;
    void Do() { if (TextMeshC* t = Text(fsm->GetOwnerDefaultTarget(target))) t->color = color.Value(); }
public:
    explicit SetTextMeshProColor(const ParamReader& p) : target(p.Owner("gameObject")), color(p.ColorP("color")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); if (!everyFrame) Finish(); }
};
HK_ACTION(SetTextMeshProColor);

class SetTextMeshProText : public Action {
    POwner target; PString text;
public:
    explicit SetTextMeshProText(const ParamReader& p) : target(p.Owner("gameObject")), text(p.String("textString")) {}
    void OnEnter() override { if (TextMeshC* t = Text(fsm->GetOwnerDefaultTarget(target))) t->text = text.Value(); Finish(); }
};
HK_ACTION(SetTextMeshProText);

class SetTextMeshProAlignment : public Action {
public:
    explicit SetTextMeshProAlignment(const ParamReader&) {}
    void OnEnter() override { Finish(); }
};
HK_ACTION(SetTextMeshProAlignment);

class GetLanguageString : public Action {
    PString sheet, key, store;
public:
    explicit GetLanguageString(const ParamReader& p) : sheet(p.String("sheetName")), key(p.String("convName")), store(p.String("storeValue")) {}
    void OnEnter() override {
        auto it = W().playerData.find("lang:" + sheet.Value() + "/" + key.Value());
        std::string text = it != W().playerData.end() && it->second.is_string() ? it->second.get<std::string>() : key.Value();
        for (size_t p = text.find("<br>"); p != std::string::npos; p = text.find("<br>")) text.replace(p, 4, "\n");
        store.Set(text);
        Finish();
    }
};
HK_ACTION(GetLanguageString);

// ---------------------------------------------------------------- audio
AudioSourceC* Source(GameObject* g) { return g ? g->Get<AudioSourceC>() : nullptr; }

GameObject* SpawnAudioPlayer(World& w, GameObject* prefab, Vec3 at) {
    if (!prefab) return nullptr;
    return w.Spawn(prefab, at, Quat::Euler({0, 1, 0}));
}

class AudioPlayerOneShotSingle : public Action {
    PGo player, spawnPoint; PObj clip; PFloat pitchMin, pitchMax, volume, delay; PGo store; float timer = 0;
    void Play() {
        if (player.IsNone() || spawnPoint.IsNone() || !spawnPoint.Value()) return;
        GameObject* g = SpawnAudioPlayer(W(), player.Value(), spawnPoint.Value()->Position());
        AudioSourceC* a = Source(g);
        store.Set(g);
        if (!a) return;
        a->pitch = W().RandomRange(pitchMin.Value(), pitchMax.Value());
        a->volume = volume.Value();
        a->PlayOneShot(clip.Value());
    }
public:
    explicit AudioPlayerOneShotSingle(const ParamReader& p) : player(p.Go("audioPlayer")), spawnPoint(p.Go("spawnPoint")), clip(p.Obj("audioClip")), pitchMin(p.Float("pitchMin", 1)), pitchMax(p.Float("pitchMax", 1)),
        volume(p.Float("volume", 1)), delay(p.Float("delay")), store(p.Go("storePlayer")) {}
    void OnEnter() override { timer = 0; if (delay.Value() == 0) { Play(); Finish(); } }
    void OnUpdate() override {
        if (delay.Value() > 0) {
            if (timer < delay.Value()) { timer += W().deltaTime; return; }
            Play();
            Finish();
        }
    }
};
HK_ACTION(AudioPlayerOneShotSingle);
static RegisterAction regAudioPlayerV2("AudioPlayerOneShotSingleV2", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<AudioPlayerOneShotSingle>(p); });

class AudioPlayerOneShot : public Action {
    PGo player, spawnPoint; std::vector<PObj> clips; std::vector<PFloat> weights; PFloat pitchMin, pitchMax, volume, delay; PGo store; float timer = 0;
    void Play() {
        if (clips.empty() || !spawnPoint.Value()) return;
        GameObject* g = SpawnAudioPlayer(W(), player.Value(), spawnPoint.Value()->Position());
        AudioSourceC* a = Source(g);
        store.Set(g);
        if (!a) return;
        const int i = RandomWeightedIndex(W(), weights);
        if (i != -1 && i < int(clips.size()) && !clips[i].Value().empty()) {
            a->pitch = W().RandomRange(pitchMin.Value(), pitchMax.Value());
            a->volume = volume.Value();
            a->PlayOneShot(clips[i].Value());
        }
        a->volume = volume.Value();
    }
public:
    explicit AudioPlayerOneShot(const ParamReader& p) : player(p.Go("audioPlayer")), spawnPoint(p.Go("spawnPoint")), clips(Objs(p, "audioClips")), weights(Floats(p, "weights")),
        pitchMin(p.Float("pitchMin", 1)), pitchMax(p.Float("pitchMax", 2)), volume(p.Float("volume", 1)), delay(p.Float("delay")), store(p.Go("storePlayer")) {}
    void OnEnter() override { timer = 0; if (delay.Value() == 0) { Play(); Finish(); } }
    void OnUpdate() override {
        if (delay.Value() > 0) {
            if (timer < delay.Value()) { timer += W().deltaTime; return; }
            Play();
            Finish();
        }
    }
};
HK_ACTION(AudioPlayerOneShot);

class PlayAudioEvent : public Action {
    PObj clip; PFloat pitchMin, pitchMax, volume; PObj playerPrefab; POwner spawnPoint; PVec3 spawnPosition;
public:
    explicit PlayAudioEvent(const ParamReader& p) : clip(p.Obj("audioClip")), pitchMin(p.Float("pitchMin", 1)), pitchMax(p.Float("pitchMax", 1)), volume(p.Float("volume", 1)),
        playerPrefab(p.Obj("audioPlayerPrefab")), spawnPoint(p.Owner("spawnPoint")), spawnPosition(p.Vector3("spawnPosition")) {}
    void OnEnter() override {
        Vec3 at = spawnPosition.Value();
        if (GameObject* g = fsm->GetOwnerDefaultTarget(spawnPoint)) at = at + g->Position();
        if (!clip.Value().empty()) W().host->PlayOneShot(clip.Value(), volume.Value(), W().RandomRange(pitchMin.Value(), pitchMax.Value()), at);
    }
};
HK_ACTION(PlayAudioEvent);

class AudioPlaySimple : public Action {
    POwner target; PFloat volume; PObj oneShot;
public:
    explicit AudioPlaySimple(const ParamReader& p) : target(p.Owner("gameObject")), volume(p.Float("volume")), oneShot(p.Obj("oneShotClip")) {}
    void OnEnter() override {
        if (AudioSourceC* a = Source(fsm->GetOwnerDefaultTarget(target))) {
            if (oneShot.Value().empty()) {
                if (!a->IsPlaying()) a->Play();
                if (!volume.IsNone()) { a->volume = volume.Value(); if (a->handle) W().host->SetSourceVolume(a->handle, a->volume); }
            } else if (!volume.IsNone()) a->PlayOneShot(oneShot.Value(), volume.Value());
            else a->PlayOneShot(oneShot.Value());
        }
        Finish();
    }
};
HK_ACTION(AudioPlaySimple);

class AudioPlay : public Action {
    POwner target; PFloat volume; PObj oneShot; std::string finishedEvent; AudioSourceC* a = nullptr;
public:
    explicit AudioPlay(const ParamReader& p) : target(p.Owner("gameObject")), volume(p.Float("volume")), oneShot(p.Obj("oneShotClip")), finishedEvent(p.Event("finishedEvent")) {}
    void OnEnter() override {
        a = Source(fsm->GetOwnerDefaultTarget(target));
        if (a && a->enabled) {
            if (oneShot.Value().empty()) { a->Play(); if (!volume.IsNone()) a->volume = volume.Value(); }
            else if (!volume.IsNone()) a->PlayOneShot(oneShot.Value(), volume.Value());
            else a->PlayOneShot(oneShot.Value());
            return;
        }
        Finish();
    }
    void OnUpdate() override {
        if (!a) { Finish(); return; }
        if (!a->IsPlaying()) { fsm->Event(finishedEvent); Finish(); }
        else if (!volume.IsNone() && volume.Value() != a->volume) { a->volume = volume.Value(); if (a->handle) W().host->SetSourceVolume(a->handle, a->volume); }
    }
};
HK_ACTION(AudioPlay);

class AudioPlayInState : public Action {
    POwner target; PFloat volume; AudioSourceC* a = nullptr;
public:
    explicit AudioPlayInState(const ParamReader& p) : target(p.Owner("gameObject")), volume(p.Float("volume")) {}
    void OnEnter() override {
        a = Source(fsm->GetOwnerDefaultTarget(target));
        if (!a) return;
        if (!a->IsPlaying()) a->Play();
        if (!volume.IsNone()) { a->volume = volume.Value(); if (a->handle) W().host->SetSourceVolume(a->handle, a->volume); }
    }
    void OnExit() override { if (a) a->Stop(); }
};
HK_ACTION(AudioPlayInState);

class AudioPlayRandom : public Action {
    PGo target; std::vector<PObj> clips; std::vector<PFloat> weights; PFloat pitchMin, pitchMax;
public:
    explicit AudioPlayRandom(const ParamReader& p) : target(p.Go("gameObject")), clips(Objs(p, "audioClips")), weights(Floats(p, "weights")), pitchMin(p.Float("pitchMin", 1)), pitchMax(p.Float("pitchMax", 2)) {}
    void OnEnter() override {
        if (!clips.empty()) if (AudioSourceC* a = Source(target.Value())) {
            const int i = RandomWeightedIndex(W(), weights);
            if (i != -1 && i < int(clips.size()) && !clips[i].Value().empty()) {
                a->pitch = W().RandomRange(pitchMin.Value(), pitchMax.Value());
                a->PlayOneShot(clips[i].Value());
            }
        }
        Finish();
    }
};
HK_ACTION(AudioPlayRandom);

class AudioStop : public Action {
    POwner target;
public:
    explicit AudioStop(const ParamReader& p) : target(p.Owner("gameObject")) {}
    void OnEnter() override { if (AudioSourceC* a = Source(fsm->GetOwnerDefaultTarget(target))) a->Stop(); Finish(); }
};
HK_ACTION(AudioStop);

class FadeAudio : public Action {
    POwner target; PFloat startVolume, endVolume, time; bool fadingDown = false; float elapsed = 0;
    AudioSourceC* Src() { return Source(fsm->GetOwnerDefaultTarget(target)); }
    void Apply(AudioSourceC* a) { if (a->handle) W().host->SetSourceVolume(a->handle, a->volume); }
public:
    explicit FadeAudio(const ParamReader& p) : target(p.Owner("gameObject")), startVolume(p.Float("startVolume")), endVolume(p.Float("endVolume")), time(p.Float("time")) {}
    void OnEnter() override {
        fadingDown = startVolume.Value() > endVolume.Value();
        if (AudioSourceC* a = Src()) { a->volume = startVolume.Value(); Apply(a); }
    }
    void OnExit() override { if (AudioSourceC* a = Src()) { a->volume = endVolume.Value(); Apply(a); } }
    void OnUpdate() override {
        AudioSourceC* a = Src();
        if (!a) return;
        elapsed += W().deltaTime;
        const float pct = elapsed / time.Value() * 100.f;
        a->volume += (endVolume.Value() - startVolume.Value()) * (pct / 100.f);
        if ((fadingDown && a->volume <= endVolume.Value()) || (!fadingDown && a->volume >= endVolume.Value())) { a->volume = endVolume.Value(); Finish(); }
        Apply(a);
        elapsed = 0;
    }
};
HK_ACTION(FadeAudio);

class SetAudioClip : public Action {
    POwner target; PObj clip;
public:
    explicit SetAudioClip(const ParamReader& p) : target(p.Owner("gameObject")), clip(p.Obj("audioClip")) {}
    void OnEnter() override { if (AudioSourceC* a = Source(fsm->GetOwnerDefaultTarget(target))) a->clip = clip.Value(); Finish(); }
};
HK_ACTION(SetAudioClip);

class SetAudioPitch : public Action {
    POwner target; PFloat pitch; bool everyFrame;
    void Do() {
        if (AudioSourceC* a = Source(fsm->GetOwnerDefaultTarget(target)); a && !pitch.IsNone()) {
            a->pitch = pitch.Value();
            if (a->handle) W().host->SetSourcePitch(a->handle, a->pitch);
        }
    }
public:
    explicit SetAudioPitch(const ParamReader& p) : target(p.Owner("gameObject")), pitch(p.Float("pitch")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(SetAudioPitch);

class TransitionToAudioSnapshot : public Action {
public:
    explicit TransitionToAudioSnapshot(const ParamReader&) {}
    void OnEnter() override { Finish(); }
};
HK_ACTION(TransitionToAudioSnapshot);

class ApplyMusicCue : public Action {
    PObj cue; PFloat delay, transition;
public:
    explicit ApplyMusicCue(const ParamReader& p) : cue(p.Obj("musicCue")), delay(p.Float("delayTime")), transition(p.Float("transitionTime")) {}
    void OnEnter() override {
        if (!cue.Value().empty()) {
            W().host->ApplyMusicCue(cue.Value(), delay.Value(), false);
            W().playerData["musicCue"] = cue.Value();
        }
        Finish();
    }
};
HK_ACTION(ApplyMusicCue);

class GetCurrentMusicCueName : public Action {
    PString store;
public:
    explicit GetCurrentMusicCueName(const ParamReader& p) : store(p.String("musicCueName")) {}
    void OnEnter() override {
        auto it = W().playerData.find("musicCue");
        store.Set(it != W().playerData.end() && it->second.is_string() ? it->second.get<std::string>() : std::string());
        Finish();
    }
};
HK_ACTION(GetCurrentMusicCueName);

}  // namespace

// Factory used by World::BuildComponents for TextMeshPro components.
std::unique_ptr<Component> MakeTextMesh(GameObject*, const json& data) {
    auto t = std::make_unique<TextMeshC>();
    if (data.is_object()) {
        t->text = data.value("m_text", std::string());
        if (data.contains("m_fontColor")) {
            const auto& c = data["m_fontColor"];
            t->color = {c.value("r", 1.f), c.value("g", 1.f), c.value("b", 1.f), c.value("a", 1.f)};
        }
        t->fontSize = data.value("m_fontSize", 1.f);
    }
    return t;
}
static const bool textRegistered = [] {
    BehaviourRegistry()["TextMeshPro"] = &MakeTextMesh;
    return true;
}();

}  // namespace nbl::hk
