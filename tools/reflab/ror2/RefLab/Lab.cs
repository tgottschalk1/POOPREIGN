using System;
using System.Linq;
using RoR2;
using RoR2.CharacterAI;
using UnityEngine;
using UnityEngine.Networking;

namespace RefLab
{
    // Run control for the reference lab: dedicated profile sign-in, offline single-player run, clean arena (no
    // director spawns), god-mode player, scripted player movement (target paths) and enemy spawning.
    static class Lab
    {
        internal static string phase = "boot";
        static string wantSurvivor = "CommandoBody";
        static string wantScene;
        static float phaseTime;
        internal static bool cleanArena = true;
        internal static bool godMode = true;

        // Scripted target movement: the player body is moved by CharacterMotor.rootMotion (collision-aware).
        internal static string pathMode = "hold";
        internal static Vector3 pathCenter;
        internal static float pathRadius = 10f, pathSpeed = 4f, pathAngle;
        internal static Vector3 pathA, pathB;
        static float pathT;

        internal static CharacterBody PlayerBody()
        {
            foreach (var pc in PlayerCharacterMasterController.instances)
                if (pc && pc.master && pc.master.GetBody()) return pc.master.GetBody();
            return null;
        }

        internal static void Boot(string survivor, string scene)
        {
            wantSurvivor = survivor ?? wantSurvivor;
            wantScene = scene;
            if (Run.instance) { phase = "run"; ChangeScene(); return; }
            phase = "signin";
            phaseTime = Time.unscaledTime;
        }

        internal static void ChangeScene()
        {
            if (string.IsNullOrEmpty(wantScene) || !Run.instance) return;
            if (UnityEngine.SceneManagement.SceneManager.GetActiveScene().name == wantScene) return;
            Cheats();
            RoR2.Console.instance.SubmitCmd((NetworkUser)null, "set_scene " + wantScene);
        }

        static void Cheats()
        {
            RoR2.Console.CheatsConVar.instance.SetString("1");
            RoR2.Console.instance.FindConVar("stage1_pod")?.SetString("0");
        }

        internal static void Update()
        {
            switch (phase)
            {
                case "signin":
                    if (!LocalUserManager.isAnyUserSignedIn)
                    {
                        if (PlatformSystems.saveSystem == null || !PlatformSystems.saveSystem.isInitialLoadFinished) return;
                        string scene = UnityEngine.SceneManagement.SceneManager.GetActiveScene().name;
                        if (scene == "intro" || scene == "splash")
                        {
                            // Sign-in is only allowed on the title scene; skip the opening cutscene (lab config only).
                            RoR2.Console.instance.FindConVar("intro_skip")?.SetString("1");
                            if (scene == "intro" && Time.unscaledTime - phaseTime > 2f)
                            {
                                RoR2.Console.instance.SubmitCmd((NetworkUser)null, "set_scene title");
                                phaseTime = Time.unscaledTime;
                            }
                            return;
                        }
                        if (!LocalUserManager.IsUserChangeSafe()) return;
                        if (Time.unscaledTime - phaseTime < 2f) return;
                        UserProfile profile = null;
                        foreach (var name in PlatformSystems.saveSystem.GetAvailableProfileNames())
                        {
                            var p = PlatformSystems.saveSystem.GetProfile(name);
                            if (p != null && p.name == "RefLab") profile = p;
                        }
                        if (profile == null) profile = PlatformSystems.saveSystem.CreateProfile(RoR2Application.cloudStorage, "RefLab");
                        LocalUserManager.SetLocalUsers(new[] { new LocalUserManager.LocalUserInitializationInfo { profile = profile } });
                        Plugin.Log.LogInfo("signed in lab profile " + profile.fileName);
                        phaseTime = Time.unscaledTime;
                        return;
                    }
                    if (Time.unscaledTime - phaseTime < 2f) return;
                    Cheats();
                    RoR2.Console.instance.SubmitCmd((NetworkUser)null, "transition_command \"gamemode ClassicRun; host 0;\"");
                    phase = "lobby";
                    phaseTime = Time.unscaledTime;
                    return;
                case "lobby":
                    if (!PreGameController.instance) return;
                    var user = LocalUserManager.GetFirstLocalUser()?.currentNetworkUser;
                    if (!user) return;
                    if (Time.unscaledTime - phaseTime < 1f) return;
                    var bodyIndex = BodyCatalog.FindBodyIndex(wantSurvivor);
                    user.CallCmdSetBodyPreference(bodyIndex);
                    Cheats();
                    RoR2.Console.instance.SubmitCmd((NetworkUser)null, "pregame_start_run");
                    phase = "starting";
                    phaseTime = Time.unscaledTime;
                    return;
                case "starting":
                    if (!Run.instance || !Stage.instance || !PlayerBody()) return;
                    phase = "run";
                    ChangeScene();
                    return;
                case "run":
                    if (!Run.instance) { phase = "menu"; return; }
                    Arena();
                    return;
            }
        }

        static void Arena()
        {
            if (!NetworkServer.active) return;
            if (cleanArena)
            {
                foreach (var d in CombatDirector.instancesList) if (d && d.enabled) d.enabled = false;
                if (Time.frameCount % 15 == 0)
                    foreach (var tc in TeamComponent.GetTeamMembers(TeamIndex.Monster).ToList())
                    {
                        if (!tc) continue;
                        var body = tc.GetComponent<CharacterBody>();
                        if (body && !Recorder.tracked.ContainsKey(body.gameObject.GetInstanceID()) && body.healthComponent && body.healthComponent.alive)
                            Remove(body);
                    }
            }
            var player = PlayerBody();
            if (player && player.healthComponent) player.healthComponent.godMode = godMode;
            if (player) MovePlayer(player);
            Run.instance.NetworkisRunStopwatchForcePaused = true;
        }

        static void MovePlayer(CharacterBody player)
        {
            var motor = player.characterMotor;
            if (!motor || pathMode == "hold") return;
            float dt = Time.deltaTime;
            Vector3 pos = player.transform.position;
            Vector3 goal = pos;
            if (pathMode == "circle")
            {
                pathAngle += pathSpeed / Mathf.Max(0.5f, pathRadius) * dt;
                goal = pathCenter + new Vector3(Mathf.Cos(pathAngle), 0f, Mathf.Sin(pathAngle)) * pathRadius;
            }
            else if (pathMode == "line")
            {
                pathT += dt * pathSpeed / Mathf.Max(0.5f, Vector3.Distance(pathA, pathB));
                float u = Mathf.PingPong(pathT, 1f);
                goal = Vector3.Lerp(pathA, pathB, u);
            }
            Vector3 delta = goal - pos;
            delta.y = 0f;
            motor.rootMotion += delta;
        }

        // The flattest open patch of ground on the stage: ground nodes for large hulls, scored by the height spread
        // of rings of downward rays (r = 8 .. 32 m) and by horizontal clearance. Used as the arena centre.
        internal static Vector3 FindArena()
        {
            var graph = SceneInfo.instance ? SceneInfo.instance.groundNodes : null;
            if (!graph) throw new InvalidOperationException("no ground node graph in this scene");
            var nodes = graph.GetActiveNodesForHullMask(HullMask.BeetleQueen);
            var rng = new System.Random(1);
            Vector3 best = Vector3.zero;
            float bestScore = float.MaxValue;
            int tries = Math.Min(400, nodes.Count);
            for (int n = 0; n < tries; n++)
            {
                var index = nodes[nodes.Count <= 400 ? n : rng.Next(nodes.Count)];
                if (!graph.GetNodePosition(index, out var c)) continue;
                float score = 0f;
                int misses = 0;
                foreach (float r in new[] { 8f, 16f, 24f, 32f })
                    for (int k = 0; k < 12; k++)
                    {
                        float a = k * Mathf.PI / 6f;
                        var p = c + new Vector3(Mathf.Cos(a), 0f, Mathf.Sin(a)) * r;
                        if (Physics.Raycast(p + Vector3.up * 20f, Vector3.down, out var hit, 60f, LayerIndex.world.mask, QueryTriggerInteraction.Ignore))
                            score += Mathf.Abs(hit.point.y - c.y);
                        else misses++;
                        if (Physics.Raycast(c + Vector3.up * 1.5f, (p - c).normalized, r, LayerIndex.world.mask, QueryTriggerInteraction.Ignore))
                            score += 5f;
                    }
                score += misses * 20f;
                if (score < bestScore) { bestScore = score; best = c; }
            }
            Plugin.Log.LogInfo($"arena centre {best} score {bestScore:0.0}");
            return best;
        }

        // Kill (death animation) and, if the game's death path throws, remove the objects outright.
        internal static void Remove(CharacterBody body)
        {
            if (!body) return;
            var master = body.master;
            bool failed = false;
            try { if (body.healthComponent && body.healthComponent.alive) body.healthComponent.Suicide(); }
            catch (Exception e) { failed = true; Plugin.Log.LogWarning("death path failed (" + e.GetType().Name + "); destroying " + body.name); }
            if (failed || (body && body.healthComponent && body.healthComponent.alive))
            {
                if (master) NetworkServer.Destroy(master.gameObject);
                if (body) NetworkServer.Destroy(body.gameObject);
            }
        }

        internal static Vector3 Ground(Vector3 p)
        {
            if (Physics.Raycast(p + Vector3.up * 30f, Vector3.down, out var hit, 200f, LayerIndex.world.mask, QueryTriggerInteraction.Ignore))
                return hit.point;
            return p;
        }

        internal static CharacterBody Spawn(string masterName, Vector3 position, float yaw, bool aiEnabled)
        {
            var prefab = MasterCatalog.FindMasterPrefab(masterName);
            if (!prefab) throw new ArgumentException("unknown master " + masterName + " (see: list masters)");
            var master = new MasterSummon
            {
                masterPrefab = prefab,
                position = position,
                rotation = Quaternion.Euler(0f, yaw, 0f),
                teamIndexOverride = TeamIndex.Monster,
                ignoreTeamMemberLimit = true,
                useAmbientLevel = true,
            }.Perform();
            if (!master) throw new InvalidOperationException("spawn failed for " + masterName);
            var spawned = master.GetBody();
            if (!aiEnabled)
            {
                // BaseAI off is not enough: the master's "AI" EntityStateMachine (Wander / Combat states) keeps ticking
                // and steering the body's input bank (an ai=0 Lemurian walked up and bit the player, 2026-10-22)
                foreach (var ai in master.GetComponents<BaseAI>()) ai.enabled = false;
                foreach (var esm in master.GetComponents<EntityStateMachine>()) esm.enabled = false;
                if (spawned && spawned.inputBank)
                {
                    spawned.inputBank.moveVector = Vector3.zero;
                    spawned.inputBank.skill1.PushState(false); spawned.inputBank.skill2.PushState(false);
                    spawned.inputBank.skill3.PushState(false); spawned.inputBank.skill4.PushState(false);
                }
            }
            return spawned;
        }
    }
}
