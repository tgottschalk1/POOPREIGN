// Silksong scene/hero stand-ins. These actions drive Hornet's own controller,
// input, interaction prompts and HUD, which do not exist when the hero is the
// Nightreign player. Each keeps the source action's completion contract
// (finishes when the source would, sends the source's answer for a player who
// is not performing, not interacting and not using Hornet-only tools).
#include "hk/hk_action_util.hpp"
#include "hk/hk_behaviours.hpp"

namespace nbl::hk {
namespace {

// Finishes on entry with no effect in this runtime.
class InertAction : public Action {
public:
    explicit InertAction(const ParamReader&) {}
    void OnEnter() override { Finish(); }
};
#define HK_INERT(Name) static RegisterAction inert_##Name(#Name, [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<InertAction>(p); })

// Interaction prompts (InteractableBase): the native player cannot interact.
HK_INERT(ActivateInteractible);
// Area/boss title card (AreaTitle HUD): the native boss bar names the fight.
HK_INERT(DisplayBossTitle);
// Hornet input blockers, gravity and cutscene positioning of Hornet herself.
HK_INERT(AddHeroInputBlocker);
HK_INERT(RemoveHeroInputBlocker);
HK_INERT(SetHeroAffectedByGravity);
HK_INERT(HeroTurnToFace);
HK_INERT(MoveHeroToPosX);
HK_INERT(HeroClampFallVelocityV2);
HK_INERT(ClearHeroEffects);
HK_INERT(PlayVibrationV2);
HK_INERT(PlayVibrationV3);
HK_INERT(SaveGame);
HK_INERT(CreateNoise);
// Needolin: reached only from the source's SING events, which require Hornet's
// instrument; the native player never performs, so these never react.
HK_INERT(EnemySingControl);

// FSMUtility.CheckFsmStateAction subclasses: store/send a fixed answer.
template <bool Answer>
class FixedCheck : public Action {
    std::string yes, no; PBool store;
public:
    explicit FixedCheck(const ParamReader& p) : yes(p.Event("trueEvent")), no(p.Event("falseEvent")), store(p.Bool("storeValue")) {}
    void OnEnter() override { store.Set(Answer); fsm->Event(Answer ? yes : no); Finish(); }
};
// GameSettings.backerCredits defaults to 0.
static RegisterAction regBacker("CheckBackerCreditsSetting", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<FixedCheck<false>>(p); });

}  // namespace
}  // namespace nbl::hk
