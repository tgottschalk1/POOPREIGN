using System;
using System.Linq;
using System.Reflection;
using EntityStates;
using HarmonyLib;
using RoR2;
using RoR2.Projectile;
using UnityEngine;

namespace RefLab
{
    // Event capture: entity-state transitions (with the state's runtime field values), animation requests, effects,
    // projectiles, bullets, blasts, melee overlaps, damage and sounds. Everything is a cheap no-op unless recording.
    static class Hooks
    {
        internal static void Apply(Harmony harmony)
        {
            P(harmony, AccessTools.Method(typeof(EntityStateMachine), nameof(EntityStateMachine.SetState)), nameof(SetStatePre), nameof(SetStatePost));
            foreach (var m in typeof(EntityState).GetMethods(BindingFlags.Static | BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.DeclaredOnly)
                         .Where(m => m.Name == "PlayAnimationOnAnimator" || m.Name == "PlayCrossfade"))
                P(harmony, m, nameof(AnimPre), null);
            P(harmony, AccessTools.Method(typeof(EffectManager), nameof(EffectManager.SpawnEffect), new[] { typeof(EffectIndex), typeof(EffectData), typeof(bool) }), nameof(EffectPre), null);
            P(harmony, AccessTools.Method(typeof(ProjectileManager), "FireProjectileServer"), nameof(FireProjectilePre), null);
            P(harmony, AccessTools.Method(typeof(ProjectileController), "Start"), null, nameof(ProjectileStartPost));
            P(harmony, AccessTools.Method(typeof(BulletAttack), nameof(BulletAttack.Fire), new[] { typeof(BulletAttack.FireArgs) }), nameof(BulletPre), null);
            P(harmony, AccessTools.Method(typeof(BlastAttack), nameof(BlastAttack.Fire)), null, nameof(BlastPost));
            P(harmony, AccessTools.Method(typeof(OverlapAttack), nameof(OverlapAttack.Fire)), null, nameof(OverlapPost));
            P(harmony, AccessTools.Method(typeof(HealthComponent), nameof(HealthComponent.TakeDamage)), nameof(DamagePre), null);
            P(harmony, AccessTools.Method(typeof(DirectorCore), nameof(DirectorCore.TrySpawnObject)), null, nameof(DirectorSpawnPost));
            P(harmony, AccessTools.Method(typeof(MasterSummon), nameof(MasterSummon.Perform)), null, nameof(MasterSummonPost));
            foreach (var m in typeof(Util).GetMethods(BindingFlags.Static | BindingFlags.Public)
                         .Where(m => (m.Name == "PlaySound" || m.Name == "PlayAttackSpeedSound") && m.GetParameters().Length >= 2
                                     && m.GetParameters()[0].ParameterType == typeof(string) && m.GetParameters()[1].ParameterType == typeof(GameObject)))
                P(harmony, m, nameof(SoundPre), null);
        }

        static void P(Harmony harmony, MethodBase target, string prefix, string postfix)
        {
            if (target == null) { Plugin.Log.LogWarning("hook target missing: " + (prefix ?? postfix)); return; }
            harmony.Patch(target, prefix: prefix == null ? null : new HarmonyMethod(typeof(Hooks), prefix),
                postfix: postfix == null ? null : new HarmonyMethod(typeof(Hooks), postfix));
        }

        static bool Relevant(int id) => id != 0;

        static readonly Func<EntityState, float> FixedAge =
            AccessTools.MethodDelegate<Func<EntityState, float>>(AccessTools.PropertyGetter(typeof(EntityState), "fixedAge"));

        // "state" is written before the new state's OnEnter (so bullets / effects fired in OnEnter follow it in the
        // recording); its runtime fields (durations scaled by attack speed etc.) follow as "state_fields".
        static void SetStatePre(EntityStateMachine __instance, EntityState newState)
        {
            if (!Recorder.active) return;
            int id = Recorder.IdOf(__instance.gameObject);
            if (!Relevant(id)) return;
            if (__instance.state != null)
                Recorder.Write(Recorder.Ev("state_exit").I("id", id).S("machine", __instance.customName).S("state", __instance.state.GetType().FullName)
                    .N("age", FixedAge(__instance.state)));
            if (newState != null)
                Recorder.Write(Recorder.Ev("state").I("id", id).S("machine", __instance.customName).S("state", newState.GetType().FullName)
                    .B("onMaster", __instance.GetComponent<CharacterMaster>() != null));
        }

        static readonly System.Collections.Generic.HashSet<Type> staticsWritten = new System.Collections.Generic.HashSet<Type>();

        static void SetStatePost(EntityStateMachine __instance)
        {
            if (!Recorder.active || __instance.state == null) return;
            int id = Recorder.IdOf(__instance.gameObject);
            if (!Relevant(id)) return;
            var type = __instance.state.GetType();
            if (staticsWritten.Add(type))
                Recorder.Write(Recorder.Ev("state_statics").S("state", type.FullName).Raw("fields", Refl.Dump(null, typeof(EntityState), true, type)));
            Recorder.Write(Recorder.Ev("state_fields").I("id", id).S("machine", __instance.customName).S("state", type.FullName)
                .Raw("fields", Refl.Dump(__instance.state, typeof(EntityState))));
        }

        static void AnimPre(MethodBase __originalMethod, object[] __args, object __instance)
        {
            if (!Recorder.active) return;
            GameObject owner = null;
            if (__instance is EntityState es && es.outer) owner = es.outer.gameObject;
            else if (__args.Length > 0 && __args[0] is Animator a && a)
            {
                var cm = a.GetComponent<CharacterModel>();
                owner = cm && cm.body ? cm.body.gameObject : null;
            }
            int id = Recorder.IdOf(owner);
            if (!Relevant(id)) return;
            var args = new JA();
            foreach (var arg in __args)
            {
                if (arg is Animator) continue;
                if (arg is string s) args.Add(s);
                else if (arg is int i) args.Add(i);
                else if (arg is float f) args.Add(f);
            }
            Recorder.Write(Recorder.Ev("anim").I("id", id).S("call", __originalMethod.Name).Raw("args", args.ToString())
                .S("state", __instance?.GetType().FullName));
        }

        static void EffectPre(EffectIndex effectIndex, EffectData effectData, bool transmit)
        {
            // A transmitted effect on the host reaches this method again through the local client (transmit=false);
            // record that local spawn only.
            if (!Recorder.active || transmit || effectData == null) return;
            var def = EffectCatalog.GetEffectDef(effectIndex);
            var root = effectData.rootObject;
            var j = Recorder.Ev("fx").S("name", def?.prefabName).V("pos", effectData.origin).Q("rot", effectData.rotation)
                .N("scale", effectData.scale).V("start", effectData.start).I("owner", Recorder.IdOf(root))
                .S("root", root ? root.name : null).I("child", effectData.modelChildIndex).N("genericFloat", effectData.genericFloat)
                .Raw("color", Refl.Value((Color)effectData.color));
            if (def != null && def.prefab)
            {
                var ec = def.prefab.GetComponent<EffectComponent>();
                if (ec) j.B("applyScale", ec.applyScale).B("parentToReferencedTransform", ec.parentToReferencedTransform)
                    .B("positionAtReferencedTransform", ec.positionAtReferencedTransform);
                var timer = def.prefab.GetComponent<DestroyOnTimer>();
                if (timer) j.N("lifetime", timer.duration);
            }
            if (root && effectData.modelChildIndex >= 0)
            {
                var t = effectData.ResolveChildLocatorTransformReference();
                if (t) j.S("childName", t.name).V("childPos", t.position);
            }
            Recorder.Write(j);
        }

        static void FireProjectilePre(FireProjectileInfo fireProjectileInfo)
        {
            if (!Recorder.active) return;
            var info = fireProjectileInfo;
            Recorder.Write(Recorder.Ev("proj").S("name", info.projectilePrefab ? info.projectilePrefab.name : null).I("owner", Recorder.IdOf(info.owner))
                .V("pos", info.position).Q("rot", info.rotation).V("fwd", info.rotation * Vector3.forward).N("damage", info.damage).N("force", info.force)
                .B("useSpeedOverride", info.useSpeedOverride).N("speedOverride", info.speedOverride).B("useFuseOverride", info.useFuseOverride)
                .N("fuseOverride", info.fuseOverride).S("target", info.target ? info.target.name : null)
                .V("targetPos", info.target ? info.target.transform.position : Vector3.zero));
        }

        static void ProjectileStartPost(ProjectileController __instance) => Recorder.TrackProjectile(__instance);

        static void BulletPre(BulletAttack __instance)
        {
            if (!Recorder.active) return;
            var b = __instance;
            Recorder.Write(Recorder.Ev("bullet").I("owner", Recorder.IdOf(b.owner)).V("origin", b.origin).V("aim", b.aimVector)
                .N("maxDistance", b.maxDistance).N("radius", b.radius).I("count", b.bulletCount).N("damage", b.damage).N("force", b.force)
                .N("minSpread", b.minSpread).N("maxSpread", b.maxSpread).S("tracer", b.tracerEffectPrefab ? b.tracerEffectPrefab.name : null)
                .S("hitEffect", b.hitEffectPrefab ? b.hitEffectPrefab.name : null).S("muzzle", b.muzzleName).B("stopperMask", b.stopperMask != 0));
        }

        static void BlastPost(BlastAttack __instance, BlastAttack.Result __result)
        {
            if (!Recorder.active) return;
            var b = __instance;
            Recorder.Write(Recorder.Ev("blast").I("owner", Recorder.IdOf(b.attacker)).V("pos", b.position).N("radius", b.radius)
                .N("damage", b.baseDamage).N("force", b.baseForce).V("bonusForce", b.bonusForce).S("falloff", b.falloffModel.ToString())
                .I("hits", __result.hitCount));
        }

        static void OverlapPost(OverlapAttack __instance, bool __result)
        {
            if (!Recorder.active) return;
            var o = __instance;
            int id = Recorder.IdOf(o.attacker);
            if (!Relevant(id)) return;
            var boxes = new JA();
            if (o.hitBoxGroup)
                foreach (var h in o.hitBoxGroup.hitBoxes)
                    if (h && h.gameObject.activeInHierarchy) boxes.Add(new J().S("name", h.name).V("pos", h.transform.position).V("scale", h.transform.lossyScale).Q("rot", h.transform.rotation));
            Recorder.Write(Recorder.Ev("overlap").I("owner", id).S("group", o.hitBoxGroup ? o.hitBoxGroup.groupName : null).N("damage", o.damage)
                .V("force", o.forceVector).N("pushAway", o.pushAwayForce).B("hit", __result).Raw("boxes", boxes.ToString()));
        }

        static void DamagePre(HealthComponent __instance, DamageInfo damageInfo)
        {
            if (!Recorder.active || damageInfo == null) return;
            int victim = Recorder.IdOf(__instance.gameObject);
            int attacker = Recorder.IdOf(damageInfo.attacker);
            if (!Relevant(victim) && !Relevant(attacker)) return;
            Recorder.Write(Recorder.Ev("dmg").I("victim", victim).I("attacker", attacker).N("damage", damageInfo.damage).V("pos", damageInfo.position)
                .V("force", damageInfo.force).S("inflictor", damageInfo.inflictor ? damageInfo.inflictor.name : null)
                .S("type", damageInfo.damageType.damageType.ToString()).B("rejected", damageInfo.rejected));
        }

        // Summons (Beetle Queen eggs, Grandparent / Parent spawns, ...): what spawned, by whom, where. A summon by a
        // tracked body is tracked too (so the clean-arena sweep keeps it and its behaviour is recorded).
        static void DirectorSpawnPost(DirectorSpawnRequest directorSpawnRequest, GameObject __result)
        {
            if (!Recorder.active || directorSpawnRequest == null) return;
            Summoned(directorSpawnRequest.summonerBodyObject, __result, directorSpawnRequest.spawnCard ? directorSpawnRequest.spawnCard.name : null);
        }

        static void MasterSummonPost(MasterSummon __instance, CharacterMaster __result)
        {
            if (!Recorder.active || __instance == null || !__instance.summonerBodyObject) return;
            Summoned(__instance.summonerBodyObject, __result ? __result.gameObject : null, __instance.masterPrefab ? __instance.masterPrefab.name : null);
        }

        static void Summoned(GameObject summoner, GameObject spawned, string card)
        {
            int owner = Recorder.IdOf(summoner);
            if (owner == 0 || owner == -1) return;
            var master = spawned ? spawned.GetComponent<CharacterMaster>() : null;
            var body = master ? master.GetBody() : null;
            Recorder.Write(Recorder.Ev("summon").I("owner", owner).S("card", card).S("master", master ? master.name.Replace("(Clone)", "") : spawned ? spawned.name : null)
                .S("body", body ? body.name.Replace("(Clone)", "") : null).V("pos", spawned ? spawned.transform.position : Vector3.zero));
            if (body) Recorder.Track(body, "summon:" + body.name.Replace("(Clone)", ""));
        }

        static void SoundPre(string soundString, GameObject gameObject)
        {
            if (!Recorder.active || string.IsNullOrEmpty(soundString)) return;
            int id = Recorder.IdOf(gameObject);
            if (!Relevant(id) || id == -1) return;
            Recorder.Write(Recorder.Ev("snd").I("id", id).S("sound", soundString));
        }
    }
}
