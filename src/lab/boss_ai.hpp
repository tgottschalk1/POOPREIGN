#pragma once
#include <map>
#include <set>
#include <string>
#include <memory>
#include <array>
#include <random>
#include <optional>
#include <vector>
#include <deque>
#include "lab/registry.hpp"
#include "game/chr.hpp"
#include "lab/mhw_think.hpp"
#include "lab/mhw_flight.hpp"
#include "lab/mhw_signature.hpp"

namespace nbl::lab {
struct AiComboBranch { int chance = 0; std::vector<int> clips; bool full = false; };  // full: play every clip (no Sekiro random cut)
struct AiAttack {
    float min = 0, max = 0;
    int combo = -1, comboChance = 0;
    bool comboRequireRange = true;
    std::vector<AiComboBranch> comboBranches;
    int animation = -1;  // Defaults to the action key; permits independent actions sharing a clip.
    float aimTolerance = 180;  // Optional ranged alignment gate; existing attacks are unchanged.
    // Source turn-speed windows (DS3 TAE 224: start, end, deg/s): while one is open the attacker keeps turning toward
    // the target at that rate during the attack (DS3 bosses track at 180-360 deg/s up to the hit). Empty = trackUntil.
    std::vector<std::array<float, 3>> turnSchedule;
    float trackUntil = 0;      // Ranged: keep facing the target until the projectile release time (seconds).
    float cancelAt = 0;        // Source "AI attack cancel" time: the next action may start here (no idle gap).
    // DS2 / DS3: the swing also connects with the attacker stopped against the target (tools/ds3/attack_reach.py 'close'),
    // so a target nearer than 'min' gets the attack instead of a back-step first.
    bool closeOk = false;
    // A projectile attack (DS2 'ranged'): being in its reach does not make the melee attacks that need an approach
    // ineligible (DS2 imports have no source weights; they only ever shot from mid range).
    bool ranged = false;
    float dashTo = 0;          // Lunge clip (DS2 attack dash): ends as soon as the target is this close (centre distance
                               // minus distance_offset_m), so its combo starts in reach instead of overshooting.
    // MHW target-angle variant family (clip turning): the member whose root turn is nearest the target's bearing plays
    // (its legs step around); its aim window turns the rest. Empty = `animation` only.
    struct Variant { int animation = -1; float turn = 0;  // turn in radians, Nightreign sign
                     std::optional<std::vector<int>> clips; };  // the side's own follow-ups instead of the combo branches
    std::vector<Variant> variants;
    // MHW charge: the run continues through the target and ends once it is behind and this far away (0 = off)
    float passBy = 0;
    std::vector<int> wallClips;  // follow-ups when a charge is stopped by a wall (Radobaan's roll: wobble, topple)
    // Copies of a fireball clip aimed at set distances (shots fly along the muzzle axis; DLL NPC bullets never home):
    // the one whose [min, max) holds the target's distance plays.
    struct RangeVariant { int animation = -1; float min = 0, max = 0; };
    std::vector<RangeVariant> rangeVariants;
    // Source mechanics the graph cannot express (RoR2): teleport next to/behind the target (Imp Overlord blink),
    // summon registry companions (Beetle Queen), pull the target toward the attacker (Void Jailer tether).
    // Teleport options (DS3 Lorian's WarpAttack1 table): one is rolled by weight; it says where he reappears (behind,
    // random direction or `front` = in front of the target's facing, at `distance`) and which attack follows (one of
    // `follow`, attack ids), overriding the attack's combo branches.
    struct Option { int weight = 1; float distance = 3; bool random = false, front = false; std::vector<int> follow; };
    struct Effect { std::string kind, id; float at = 0, until = 0, distance = 3, strength = 6; int count = 1, max = 4;
                   bool random = false;  // teleport: random direction around the target (Crystal Sage) instead of behind it
                   bool front = false; std::vector<Option> options; std::vector<std::string> ids; };
    std::vector<Effect> effects;
};
// Source self-heal (item use clip): restores amount x max HP at `at` seconds into the clip.
struct AiHeal { int clip = -1, chance = 100; float belowHp = .4f, amount = .5f, cooldown = 30, at = .5f; };
struct AiBand { float min = 0; std::map<int, int> weights; };
// Controller-side poise: Nightreign's native damage path does not start imported reaction clips.
// threshold is source damage; hpFraction (< 0 = by kind: boss .2, miniboss .15, else 0) keeps the break
// proportional when central scaling raises max HP (owner 2026-12-08: bosses stunned too easily).
struct AiStagger { float threshold = 0, resetTime = 3; std::vector<int> clips; float hpFraction = -1; };  // clips: 1, or front/back/left/right
struct AiConfig;
// MONSTER HUNTER: WORLD monster runtime (ai.json "mhw", docs/MHW_MONSTER_AI.md): MHW's own think tables choose every
// action (src/lab/mhw_think.cpp); the controller plays them (chains = recorded motion sequences, moves until the action's
// own distance / time conditions, turns) and runs the engine-side monster systems MHW has outside the think tables:
// part flinches and breaks, topple (Nightreign's poise break), rage and stamina / exhaustion.
struct MhwConfig {
    struct Action { std::string name, kind; int attack = -1; bool air = false; };  // kind chain|walk|run|turn|skip
    struct Part { std::string name, zone, reaction; float flinch = 0, breakAt = 0; int thkPart = -1; int breakSpEffect = -1;
                  std::map<int, int> breakAttacks;  // stance value (-1: any) -> the clip that swaps in the broken mesh
                  int toppleEvery = 0; };  // every Nth flinch of this part is a topple (legs; 0: never)
    std::shared_ptr<const mhw::Tables> tables;
    std::shared_ptr<const AiConfig> air;  // flight locomotion table (same actions)
    // ground locomotion tables by a mode's value (Fatalis on two / four legs, ai.json "stances": {"fn", "tables"});
    // the attack ids are the root table's, so the swap never interrupts an action
    int stanceFn = 0;
    std::map<int, std::shared_ptr<const AiConfig>> stances;
    // actions MHW's engine issues once at HP fractions, by stance value (Fatalis' stage breath; ai.json "gates")
    struct Gate { float below = 0; std::map<int, int> actions; };
    std::vector<Gate> gates;
    std::map<int, Action> actions;
    std::map<std::string, int> reactions;  // flinch / flinch_air / topple / topple_air / head_break / tail_break -> action
    std::vector<Part> parts;
    std::set<int> transient;
    int rank = 1, startContext = 3, thenContext = 1, toppleClip = -1;  // Discover (roar), then Combat_Enter
    int landAction = -1;   // MHW action the controller issues after maxFlight s in the air (0: never)
    float maxFlight = 0;
    float flyHeight = 4, hpBase = 3250, partHpMult = 1, moveCap = 12, arriveGround = 6, arriveAir = 10;
    float arenaWall = 0;  // m from the player beyond which it cannot back away: MHW fights it in a walled room, Limveld has none
    float rageTrigger = 650, rageDuration = 100;
    std::vector<float> rageHpMult;
    // Playback rates (body speed, root motion included): enraged (.dtt_agr first multiplier), tired (last value of .dtt_sta)
    // and clips whose action has its own rate in the recordings (ai.json "rates": {"<clip>": rate}). Reactions run at 1.
    float rageSpeed = 1, tiredSpeed = 1;
    std::map<int, float> rates;
    // Rage as a second phase (owner 2026-11-16: "make it being enraged be like a second phase so it activates at 70%
    // health"): with ragePhaseHp > 0 anger never builds; at or below that HP fraction the monster enrages once and stays
    // enraged (MHW's Rage_Enter context runs, rageSpEffect - MHW's attack multiplier - is applied for good).
    float ragePhaseHp = 0; int rageSpEffect = -1;
    // condition functions answered at random (ai.json "chances": {"258": 65}): MHW engine checks the world cannot
    // evaluate whose answer varies (Radobaan 0x102 / 0xB9: roll again after a stop)
    std::map<int, int> conditionChance;
    float staminaMin = 750, staminaMax = 850, tiredDuration = 50, staminaRefill = 750, staminaDrain = 1, exhaustPerTopple = 0;
    bool rages = false, tires = false;  // ai.json has the block (elder dragons never tire; Leshen has no anger table)
    // fixed answers for condition functions the world cannot evaluate (ai.json "conditions": {"260": true}):
    // Jyuratodus 0x104 = out of the mud (Nightreign has no mud, so it always fights on land)
    std::map<int, bool> fixedConditions;
    // state checks the world cannot track (ai.json "states": {"257": 1}): the condition is p1 == the state value
    // (Dodogama 0x101 = its jaw's blast ore level 0 / 1 / 2: no state at all halted its tables)
    std::map<int, int> fixedStates;
    // Behemoth: "it is in area N" (fn, p1 fixed) decides his phase, and Limveld has no areas: one per equal share of his health,
    // full health first. "p2 seconds have passed" (timerTest) since the last timerSet(p1 seconds already gone).
    int areaFn = 0, timerTest = 0, timerSet = 0;
    std::vector<int> areas;
    // Fatalis: "it is in phase p1" (fn 0x103), the number of these health shares he has fallen below.
    int phaseFn = 0, earlyFn = 0;  // earlyFn(0): not in the last phase yet (0x106; its "1" branches stay with the HP gates)
    std::vector<float> phaseBelow;
    // Engine-side monster modes MHW keeps outside the tables (ai.json "modes"): condition `fn` answers p1 == the mode's
    // value, which the listed actions set when issued (Jyuratodus 0x101: STAND_TO_SWIM 1, SWIM_TO_STAND 0; Paolumu
    // 0x101: AIR_SUCTION_TRANSITION 1 = inflated). `timeout` s returns it to `timeoutValue` (Paolumu deflates);
    // `enter` is an action the DLL issues itself every enterEvery[0..1] s while the mode is at `initial` (MHW's engine
    // dives Jyuratodus into mud; its tables never call STAND_TO_SWIM).
    // MHW engine-side monster state (think condition 0x101 ...): set by actions (on_action), timed out, entered by an
    // action the DLL issues (enter / enter_every_s), built up passively (set_every_s / set_value: Nergigante's spikes
    // harden, Vaal Hazak's effluvium state) or set once below an HP fraction (hp_below / hp_value)
    struct Mode { int fn = 0, initial = 0, timeoutValue = 0, enter = -1; float timeout = 0; std::array<float, 2> enterEvery{30, 50};
                  std::map<int, int> onAction;
                  int setValue = -1; std::array<float, 2> setEvery{40, 60}; int setAttack = -1, enterAt = -1;  // setAttack: attack played when it sets itself; enterAt: `enter` is issued after enterEvery[0] s at this value
                 
                  float hpBelow = -1; int hpValue = 0;
                  bool pair = false; };  // pair: the condition tests (p1, p2) == (value / 100, value % 100) (Teostra's nova charge)
    std::set<int> pairModes;
    std::vector<Mode> modes;
    // melee chains -> reach (m, centre distance at which their hit volumes connect, from MHW's collision): a chain
    // picked twice in a row with the target beyond reach + reachSlack runs in first (owner 2026-11-06: Barioth / Rajang
    // / Vaal Hazak "attack nothing")
    std::map<int, float> reach;
    float reachSlack = 4;
    // attack clip -> its first damaging window (s), the root travel up to it (m) and the reach there (m): the
    // controller scales that travel to the target (MHW's leaps home in; owner 2026-11-06: Radobaan's chin slam landed
    // behind the player, Rathalos's kicks stopped short). ai.json "lunges": {"<clip>": [t, travel, reach]}
    struct Lunge { float hitAt = 0, travel = 0, reach = 0; };
    std::map<int, Lunge> lunges;
    // MHW angle-corrects every attack at its start; ~60 % of the imported attack clips carry no turn data (the lab
    // recorded them with the hunter in front), so they hit straight ahead (owner 2026-12-13: "attacks nothing in a
    // different direction"). Directional chains (MhwDirectional) whose first clip has no turn: a turn clip first when the
    // target is more than preTurnDeg off, then aimRate deg/s toward the target over each such clip's first aimWindow s.
    // ai.json "pre_turn_deg" / "aim_window_s" / "aim_rate_deg" (0 = off).
    float preTurnDeg = 70, aimWindow = .5f, aimRate = 200;
    // Dropped explosives the controller owns (ai.json "mines", tools/mhw/mhw_mines.py), positions in the character frame
    struct Drop { float t = 0; game::Vec3 at; float speed = 0, spread = 0, fuse = 3; int count = 1; };
    struct Volume { float from = 0, to = 0; mhw_signature::Body body; };
    struct MineClip { std::vector<Drop> drops; std::vector<Volume> bodies; std::vector<mhw_signature::Burst> bursts;
                      std::vector<std::pair<float, float>> under; };  // under: clip spans with the whole body below ground, no hits
    std::map<int, MineClip> mineClips;
    mhw_signature::Rules mineRules;
    std::string mineStrike;
};
// Multi-phase bosses (Guardian Ape headless revival, Isshin spear/gun and lightning): one HP pool; below the
// threshold the transition clips play as owned reactions, then the phase's own controller table takes over.
// summons: registry actors that join when the phase starts (DS3 Abyss Watchers' adds, Crystal Sage's clones), queued
// like attack-effect summons (around the boss, lab caps apply).
struct AiPhase { float belowHp = 0; std::vector<int> transition; std::shared_ptr<const AiConfig> ai;
                 std::vector<std::pair<std::string, int>> summons; };
struct AiConfig {
    int idle = 0;
    int death = -1;
    int walk = 0, run = 0, stepBack = 0, left = 0, right = 0, leave = 0;
    int turnLeft = 0, turnRight = 0, turnLeft180 = 0, turnRight180 = 0;
    int stepWeight = 30, strafeWeight = 55, leaveWeight = 15, leap = -1, leapChance = 0;
    float runDistance = 9, turnSpeed = 90, strafeTime = 2.5f, leaveTime = 2, trackTime = .5f;
    float recoverMin = .3f, recoverMax = 1.2f;
    float distanceOffset = 0;  // Explicit source range calibration; facing uses world positions.
    std::map<int, AiAttack> attacks;
    std::map<int, int> repositionOdds;
    std::vector<AiBand> bands;
    std::vector<int> reactions;
    std::vector<int> criticalReactions;
    bool repositionFromRoot = false;
    std::optional<AiStagger> stagger;
    std::optional<AiHeal> heal;
    // ai.json "hit_escape": a source INTERUPT_Damaged rule - when hurt, `chance` % to break off into `clip` (an attack
    // entry, so its effects run), at most once per `cooldown` s (DS1 Pinwheel 332000 Interupt: 50 %, timer 5 s, 3008)
    // within_m: only when the player is that close (DS1 Gwyndolin: damaged inside 3 m); enter_m: also when the player
    // steps inside that radius (Gwyndolin's 360-degree 15 m AddObserveArea -> INTERUPT_Inside_ObserveArea)
    struct HitEscape { int clip = -1, chance = 100; float cooldown = 5, withinM = 0, enterM = 0; };
    std::optional<HitEscape> hitEscape;
    // Low-HP variant (e.g. Sif's limp): clips id+offset replace id when present and requestable.
    float variantBelowHp = 0;
    int variantOffset = 0;
    // Source rear attacks: chosen instead of turning when the target is behind and close.
    std::map<int, int> rearWeights;
    float rearMaxDist = 0, rearAngleDeg = 120;
    bool rearHoldFacing = false;
    int rearChance = 0;
    std::vector<AiPhase> phases;  // root table only, ordered by descending threshold
    std::map<int, float> cooldowns;  // source SetCoolTime: animation -> seconds it stays off the menu after use
    std::map<int, float> cooldownWeights;  // DS3: weight multiplier while cooling (0 = unavailable)
    // Source weapon styles (Soul of Cinder): when a style-change clip plays, its table becomes the active one (nullptr =
    // the root table). Root table only; phases and styles are not combined.
    std::vector<std::pair<int, std::shared_ptr<const AiConfig>>> styles;
    // Mounted (Gyoubu): never turn in place; gallop (run clip) and steer at turnSpeed, attack only when roughly
    // facing the target, and after attacks often charge straight past before wheeling around.
    bool mounted = false;
    int passChance = 60;
    float passTime = 2.0f;
    // Controller locomotion (RoR2: a character motor moves the body, the run clips are in place): while approaching,
    // the controller translates the boss along its heading at this speed (m/s). 0 = clip root motion moves it.
    float moveSpeed = 0;
    // No source turn clips (every turn id is the idle pose): rotate at turnSpeed without requesting a clip.
    bool rotateInPlace = false;
    // MHW ("turning": "clip"): every turn comes from the playing clip (AnimDef::Turn): turn clips past turnThreshold
    // (the 180 deg ones past turnBig), attacks with their own aim window; no turning in idle, before or during attacks
    // otherwise; idle is requested after each action (no frozen last frame). Walk / run loops steer at turnSpeed.
    bool clipTurns = false;
    // A table that is left after a while (MHW flight: Rathalos lands after ~25-45 s in the air): once that long has
    // passed since the table took over, the next decision is this attack (-1 = none).
    int exitAttack = -1;
    float exitAfterMin = 0, exitAfterMax = 0;
    float turnAccel = 0;  // deg/s^2 of steering while walking / gliding (0 = the full turnSpeed at once)
    float turnThreshold = 0.52359878f, turnBig = 2.0943951f;  // rad (30 / 120 deg)
    // "track_outside_turn_windows" (default false, DARK SOULS II only): when an attack carries a turn_schedule,
    // also apply the table's own tracking (track_time / track_until) in the gaps BETWEEN the source windows and
    // after the last one. Inside a window the source rate still rules, and a rate-0 window still means committed.
    // DS2 needs it because ds2_ai sets track_until deliberately (the whole attack dash) while the clip's own TAE 224
    // windows end much earlier; DS3 tables were tuned against the old exclusive behaviour, so they stay on it until
    // a pass of their own validates the change.
    bool trackOutsideTurnWindows = false;
    std::shared_ptr<const MhwConfig> mhw;  // MHW think mode (root table only)
};
std::shared_ptr<const AiConfig> LoadAi(const std::string& path, const std::vector<AnimDef>& animations);

// One instance per live boss; all animation/attack identifiers and decisions come from boss data.
// The MHW body motor's access to the game (arena2d's proxy velocity hook, lab::ground), set by the Lab; unset offline.
struct MhwFlightHooks {
    bool (*install)(std::string& why) = nullptr;
    void (*attach)(uintptr_t chr, const std::shared_ptr<mhw::FlightMotor>& motor) = nullptr;  // every frame; it expires by itself
    std::optional<float> (*ground)(float x, float top, float z, float drop) = nullptr;
};
void SetMhwFlightHooks(const MhwFlightHooks& hooks);
// Off: the bodies move by root motion and per-frame position writes as before 2026-12-24 (lab command "mhwflight off").
void SetMhwFlightMotor(bool on);
// CSV of every frame of the MHW monsters while on (lab command "mhwflight trace"); an empty path stops it.
void SetMhwFlightTrace(const std::string& path);
// Dropped explosives: floor, look and native hit, set by the Lab; unset offline.
struct MhwMineHooks {
    std::optional<float> (*ground)(float x, float top, float z, float drop) = nullptr;
    void (*glow)(const game::Vec3& at, bool hot) = nullptr;
    void (*blast)(const game::Vec3& at, float radius) = nullptr;
    void (*strike)(const std::string& clip, const game::Vec3& at, const game::Vec3& velocity, uintptr_t source) = nullptr;
    void (*shards)(const game::Vec3& at, float radius) = nullptr;  // look only: spikes bursting
};
void SetMhwMineHooks(const MhwMineHooks& hooks);
class BossController {
public:
    void Reset();
    void ResetAll() { Reset(); mines_.Clear(); bursts_.Clear(); under_ = -1; mineClip_ = -1; mhw_ = MhwState{}; flying_ = false; phaseIndex_ = 0; phaseDef_.reset(); styleClip_ = -1; cooldownLeft_.clear(); recent_.clear(); dormantDone_ = false; dormantHp_.reset(); weakHp_.reset(); escapeHp_.reset(); escapeCooldown_ = 0; escapeInside_ = false; transition_.clear(); introPending_ = false; attackLeader_ = false; commandedClip_ = -1; }  // new spawn / despawn
    void Intro(const std::vector<int>& clips) { transition_.assign(clips.begin(), clips.end()); introPending_ = !clips.empty(); }
    void Tick(float dt, uintptr_t boss, uintptr_t player, const BossDef& def, bool paused);
    void SetAttackLeader(bool active) { attackLeader_ = active; }
    void QueueAttackClip(int clip) { commandedClip_ = clip; }
    // Lab: play MHW actions by name one after the other (flight state included). An empty list = the monster's own flight
    // tour: take-off, glide, its dive / air attack, landing. Returns what was queued.
    std::string QueueMhwActions(const BossDef& def, std::vector<std::string> names);
    // HP fraction just below the next controller phase of this boss (lab "next phase"), or < 0 when none is left.
    float NextPhaseBelow(const BossDef& def) const {
        return def.ai && phaseIndex_ < def.ai->phases.size() ? def.ai->phases[phaseIndex_].belowHp : -1.f;
    }
    // Companion summons requested by attack effects since the last call (registry ids, spawned by the lab).
    std::vector<std::pair<std::string, int>> TakeSummons() { auto out = std::move(summons_); summons_.clear(); return out; }
    // MHW monster state for the lab HUD / logs (think mode only)
    std::string MhwStatus() const;
private:
    std::vector<std::pair<std::string, int>> summons_;
    // --- MHW think mode (AiConfig::mhw) ---
    struct MhwState {
        mhw::Think think;
        bool started = false, reacting = false;
        double now = 0;
        int action = -1, wantAir = -1, airAfter = -1, lastLogged = -1, afterStart = -1;
        float statusIn = 0;
        double flightSince = -1;  // mhw_.now when the current flight began (-1: on the ground)
        std::deque<int> contexts;  // context switches waiting for the current action to end (rage / exhaust)
        struct Move { bool active = false, away = false, run = false; float t = 0, nearest = 1e9f, nearestAt = 0; int stage = 0, turns = 0; std::array<std::array<int, 2>, 2> conds{}; } move;
        std::vector<float> partDamage, partTotal;
        std::vector<bool> broken;
        std::optional<float> lastHp;
        double timerFrom = 0;  // timerSet
        float anger = 0, rageLeft = 0, stamina = -1, tiredLeft = 0, toppleGuard = 0;
        float rate = 1, lastClipTime = -1;    // playback rate in the game now; clip clock at the last frame
        int rateState = 0, rateClip = -1;     // 0 unproven, 1 the clip clock follows it, -1 off (field refused or without effect)
        float rateReal = 0, rateClock = 0;    // proof: real seconds / clip seconds at a rate other than 1
        std::vector<int> flinches;            // per part
        int airFlinches = 0;                  // since the take-off
        float legTopple = 0;                  // s until the legs can trip it again
        float flinchGuard = 0;                // s until a part can flinch it again (runs only outside reactions)
        bool ragePhase = false;               // the permanent second-phase rage started (MhwConfig::ragePhaseHp)
        std::map<int, int> mode;              // condition fn -> current mode value (MhwConfig::modes)
        std::map<int, double> modeSince, modeEnterAt, modeSetDelay;
        std::map<int, bool> modeHpDone;
        int outOfReach = 0;                   // consecutive melee picks with the target beyond reach
        std::shared_ptr<mhw::FlightMotor> motor;
        float lungeNow = 0, moveLeft = -1;    // this frame's leap correction (m/s); metres to the end of the move (-1: none)
        float yawRate = 0;                    // rad/s, flight: turns build up
        std::array<std::optional<float>, 2> ground, groundUse; float groundIn = 0;  // probed ground under / ahead
        int lungeClip = -1; float lungeRate = 0, lungeUntil = 0;  // travel scaling of the playing attack clip (m/s, s)
        int stance = -1; size_t gatesDone = 0;  // stance table in use (-1: the root table); HP gates already issued
        std::shared_ptr<mhw::StuckWatch> stuck;  // ground move watch
        int stuckNow = 0;                     // a move just ended blocked: decide something else (count in a row)
        std::vector<int> script;              // lab: action ids still to play (-1: glide / walk to the target)
        int pending = -1;                     // chain picked while facing away: plays once the pre-turn clip ended
    } mhw_;
    std::shared_ptr<const MhwConfig> mhwCfg_;
    void MhwMines(uintptr_t boss, uintptr_t player, const BossDef& def, const std::optional<game::AnimState>& cur, float dt, bool paused);
    mhw_signature::Field mines_;
    mhw_signature::Bursts bursts_;
    int under_ = -1;  // buried (no hits): -1 = not set yet
    int mineClip_ = -1; float mineTime_ = -1, mineGlow_ = 0;
    bool flying_ = false;
    bool MhwDecide(uintptr_t boss, const BossDef& def, float distance, float angle, float dt);
    bool MhwDamage(uintptr_t boss, uintptr_t player, const BossDef& def, const std::optional<game::AnimState>& cur, float dt, bool paused);
    bool MhwMotor(uintptr_t boss, uintptr_t player, const BossDef& def, float dt, bool paused);
    bool MhwTurnFirst(uintptr_t boss, const BossDef& def, float angle);
    bool MhwCondition(int fn, int p1, int p2, uintptr_t boss, uintptr_t player, float distance, float angle) const;
    bool MhwMoveDone(float distance);
    bool MhwStuck(const BossDef& def, const game::Vec3& at, float dt);
    bool MhwIssue(uintptr_t boss, const BossDef& def, int action, const char* why);
    bool MhwUnstick(uintptr_t boss, const BossDef& def, float distance, float angle);
    float MhwRate(uintptr_t boss, const BossDef& def, const std::optional<game::AnimState>& cur, float dt, bool paused);
    bool MhwReact(uintptr_t boss, const BossDef& def, const std::string& reaction, const char* why);
    bool MhwAimless(const BossDef& def, int action, bool firstClip) const;  // a directional chain (whose first clip has no turn data)
    uintptr_t mhwPlayer_ = 0;
    const AiConfig* rootAi_ = nullptr;
    std::vector<bool> effectDone_;
    void TickEffects(float dt, float time, uintptr_t boss, uintptr_t player, const AiAttack& attack);
    enum class Phase { Decide, Approach, Turn, Attack, Reposition, Recover, Reaction };
    bool Play(uintptr_t boss, const BossDef& def, int id, Phase phase, float limit = -1);
    bool PlayAttack(uintptr_t boss, const BossDef& def, int action);
    void Face(uintptr_t boss, float desired, float dt, float speed);
    // Clip-driven turning (AiConfig::clipTurns): heading from the playing clip's turn curve. Returns true while a
    // turning clip owns the heading.
    bool ClipTurn(uintptr_t boss, const BossDef& def, const std::optional<game::AnimState>& cur, float dt);
    struct { int clip = -1; float start = 0, angle = 0, time = 0; bool locked = false; } clipTurn_;
    std::optional<float> bearing_;  // world yaw from the boss toward the target, this frame
    std::optional<float> targetDistance_;  // centre distance to the target, this frame
    float tableTime_ = 0, tableExitAt_ = -1;  // seconds on the current style table / when its exit attack is due
    int PickVariant(const BossDef& def, const AiAttack& attack) const;
    mutable std::mt19937 random_{std::random_device{}()};  // mutable: MhwCondition (const) rolls ai.json "chances"
    int Roll(int max);
    Phase phase_ = Phase::Decide;
    int clip_ = -1, attack_ = -1, actionRoot_ = -1;
    float elapsed_ = 0, duration_ = 0, remaining_ = 0;
    bool seen_ = false, wasPaused_ = false;
    float restartTime_ = -1;  // same-slot request: wait for its animation clock to rewind before accepting the new cycle
    float heldEnd_ = 0;   // seconds the last frame of a finished clip has been standing
    std::optional<float> facing_;
    bool deathRequested_ = false;
    std::deque<int> queuedCombo_;
    std::optional<float> lastHp_;
    float poiseDamage_ = 0, sinceHit_ = 0, healCooldown_ = 0;
    bool healApplied_ = false, variant_ = false;
    // A completed non-looping reaction can remain the graph's current pose until
    // the idle request is consumed. Do not adopt that same pose again.
    int releasedReaction_ = -1;
    float reactionTime_ = 0;
    float turnRate_ = 90;  // deg/s for the active turn clip
    game::Vec3 wallAt_{}; float wallTime_ = 0;  // charge progress check (AiAttack::wallClips)
    float steer_ = 0;      // deg/s, current steering rate (AiConfig::turnAccel)
    std::optional<std::vector<int>> sideClips_;  // follow-ups of the picked angle variant
    std::optional<int32_t> weakHp_;  // BossDef::WeakRear: HP after the last refund
    std::optional<int32_t> escapeHp_; float escapeCooldown_ = 0; bool escapeInside_ = false;  // AiConfig::HitEscape
    bool dormantDone_ = false; std::optional<int32_t> dormantHp_;  // BossDef::Dormant (DS3 Mimic chest)
    std::deque<int> recent_;  // last chosen actions: variety, as the source AI's cooldowns provide
    std::map<int, float> cooldownLeft_;  // animation -> seconds until its source cooldown ends
    int Variant(const BossDef& def, int id) const;
    void TickActive(float dt, uintptr_t boss, uintptr_t player, const BossDef& def, bool paused);
    size_t phaseIndex_ = 0;
    std::optional<BossDef> phaseDef_;
    int styleClip_ = -1;  // style-change clip playing; its table is applied when it ends
    std::deque<int> transition_;
    bool introPending_ = false;
    bool attackLeader_ = false;
    int commandedClip_ = -1;
};
}
