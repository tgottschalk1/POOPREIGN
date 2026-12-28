using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using EntityStates;
using RoR2;
using RoR2.CharacterAI;
using RoR2.Projectile;
using UnityEngine;
using UnityEngine.Networking;

namespace RefLab
{
    // Structured behaviour recording (JSON lines, one object per line, "k" = kind):
    //   header  - lab / game info
    //   body    - static data of a tracked body (capsule, speeds, hurt/hit boxes, child locator, skills, AI drivers,
    //             animator layers and parameters, state machines); written when tracking starts
    //   s       - per-frame sample of a tracked body (gameplay position / velocity / facing, model transform, aim,
    //             move input, AI driver + target, state machines, animator layers + params, skills, line renderers,
    //             worm segment positions)
    //   p       - per-frame player (target) sample
    //   pj      - per-frame live projectile sample; projectile spawn / end events are "proj" / "proj_end"
    //   state, anim, fx, proj, bullet, blast, overlap, dmg, snd, attach, detach - events from Hooks
    static class Recorder
    {
        internal sealed class Tracked
        {
            public int id;
            public string label;
            public CharacterBody body;
            public readonly Dictionary<int, string> children = new Dictionary<int, string>();
            public bool baseline;
            public WormBodyPositions2 worm;
        }

        internal static readonly Dictionary<int, Tracked> tracked = new Dictionary<int, Tracked>();
        static readonly Dictionary<int, GameObject> projectiles = new Dictionary<int, GameObject>();
        static StreamWriter writer;
        static string currentName;
        static float stopAt = -1f;
        static int frame;
        internal static bool active => writer != null;
        internal static string Current => currentName;

        internal static float Now => Run.instance ? Run.instance.time : Time.time;

        internal static void Write(J line)
        {
            if (writer == null) return;
            writer.WriteLine(line.ToString());
        }

        internal static J Ev(string kind) => new J().S("k", kind).N("t", Now).I("f", frame);

        internal static string Start(string name, float seconds)
        {
            Stop();
            Directory.CreateDirectory(Plugin.RecordDir);
            string path = System.IO.Path.Combine(Plugin.RecordDir, name + ".jsonl");
            writer = new StreamWriter(path, false, new System.Text.UTF8Encoding(false)) { AutoFlush = false };
            currentName = name;
            frame = 0;
            stopAt = seconds > 0 ? Time.unscaledTime + seconds : -1f;
            Write(new J().S("k", "header").S("lab", "RoR2 RefLab 1").S("build", RoR2Application.GetBuildId())
                .S("scene", UnityEngine.SceneManagement.SceneManager.GetActiveScene().name).N("fixedDelta", Time.fixedDeltaTime)
                .N("timeScale", Time.timeScale).S("utc", DateTime.UtcNow.ToString("o")));
            foreach (var t in tracked.Values) WriteBody(t);
            projectiles.Clear();
            return path;
        }

        internal static void Stop()
        {
            if (writer == null) return;
            Write(Ev("end"));
            writer.Flush();
            writer.Dispose();
            writer = null;
            Plugin.Log.LogInfo("recording stopped: " + currentName);
        }

        internal static Tracked Track(CharacterBody body, string label)
        {
            int id = body.gameObject.GetInstanceID();
            if (tracked.TryGetValue(id, out var existing)) return existing;
            var t = new Tracked { id = id, label = label ?? body.name.Replace("(Clone)", ""), body = body, worm = body.GetComponent<WormBodyPositions2>() };
            tracked[id] = t;
            if (active) WriteBody(t);
            return t;
        }

        internal static int IdOf(GameObject go)
        {
            if (!go) return 0;
            var body = go.GetComponent<CharacterBody>();
            if (!body)
            {
                var master = go.GetComponent<CharacterMaster>();
                if (master) body = master.GetBody();
            }
            if (!body) return 0;
            int id = body.gameObject.GetInstanceID();
            if (tracked.ContainsKey(id)) return id;
            return body.isPlayerControlled ? -1 : 0;
        }

        static void WriteBody(Tracked t)
        {
            var body = t.body;
            if (!body) return;
            var j = Ev("body").I("id", t.id).S("label", t.label).S("name", body.name.Replace("(Clone)", ""))
                .N("baseMoveSpeed", body.baseMoveSpeed).N("baseAcceleration", body.baseAcceleration).N("baseAttackSpeed", body.baseAttackSpeed)
                .N("radius", body.radius).N("moveSpeed", body.moveSpeed).N("attackSpeed", body.attackSpeed).N("maxHealth", body.maxHealth)
                .B("isFlying", body.isFlying).V("pos", body.transform.position).Q("rot", body.transform.rotation);
            j.Raw("bodyFields", Refl.Dump(body, typeof(NetworkBehaviour)));
            if (body.characterMotor)
            {
                var motor = body.characterMotor;
                var capsule = motor.Motor ? motor.Motor.Capsule : null;
                var m = new J().S("type", "CharacterMotor").N("mass", motor.mass).N("airControl", motor.airControl)
                    .B("isFlying", motor.isFlying).Raw("fields", Refl.Dump(motor, typeof(NetworkBehaviour)));
                if (capsule) m.V("capsuleCenter", capsule.center).N("capsuleRadius", capsule.radius).N("capsuleHeight", capsule.height);
                j.O("motor", m);
            }
            else if (body.rigidbody)
            {
                var rb = body.rigidbody;
                var m = new J().S("type", "Rigidbody").N("mass", rb.mass).N("drag", rb.drag).N("angularDrag", rb.angularDrag).B("useGravity", rb.useGravity);
                var rm = body.GetComponent<RigidbodyMotor>();
                if (rm) m.Raw("rigidbodyMotor", Refl.Dump(rm, typeof(NetworkBehaviour)));
                var rd = body.GetComponent<RigidbodyDirection>();
                if (rd) m.Raw("rigidbodyDirection", Refl.Dump(rd, typeof(MonoBehaviour)));
                var col = body.GetComponent<Collider>();
                if (col is SphereCollider sc) m.N("sphereRadius", sc.radius).V("sphereCenter", sc.center);
                if (col is CapsuleCollider cc) m.N("capsuleRadius", cc.radius).N("capsuleHeight", cc.height).V("capsuleCenter", cc.center);
                j.O("motor", m);
            }
            if (body.characterDirection) j.Raw("direction", Refl.Dump(body.characterDirection, typeof(NetworkBehaviour)));
            var ml = body.modelLocator;
            if (ml)
            {
                j.Raw("modelLocator", Refl.Dump(ml, typeof(MonoBehaviour)));
                var model = ml.modelTransform;
                if (model)
                {
                    j.V("modelLocalPos", body.transform.InverseTransformPoint(model.position)).V("modelScale", model.lossyScale);
                    var animator = model.GetComponent<Animator>();
                    if (animator)
                    {
                        var layers = new JA();
                        for (int i = 0; i < animator.layerCount; i++) layers.Add(animator.GetLayerName(i));
                        var pars = new JA();
                        foreach (var p in animator.parameters) pars.Add(new J().S("name", p.name).S("type", p.type.ToString()).I("hash", p.nameHash));
                        j.O("animator", new J().S("controller", animator.runtimeAnimatorController ? animator.runtimeAnimatorController.name : null)
                            .Raw("layers", layers.ToString()).Raw("params", pars.ToString()).B("applyRootMotion", animator.applyRootMotion)
                            .S("cullingMode", animator.cullingMode.ToString()).S("updateMode", animator.updateMode.ToString()).N("speed", animator.speed));
                    }
                    var hurt = new JA();
                    foreach (var hb in model.GetComponentsInChildren<HurtBox>(true))
                    {
                        var hj = new J().S("name", hb.name).S("path", Refl.Path(hb.transform, model)).B("bullseye", hb.isBullseye)
                            .V("local", body.transform.InverseTransformPoint(hb.transform.position)).V("scale", hb.transform.lossyScale);
                        if (hb.collider is SphereCollider s) hj.S("shape", "sphere").N("r", s.radius).V("c", s.center);
                        else if (hb.collider is CapsuleCollider c) hj.S("shape", "capsule").N("r", c.radius).N("h", c.height).I("dir", c.direction).V("c", c.center);
                        else if (hb.collider is BoxCollider b) hj.S("shape", "box").V("size", b.size).V("c", b.center);
                        hurt.Add(hj);
                    }
                    j.Raw("hurtBoxes", hurt.ToString());
                    var hg = model.GetComponent<HurtBoxGroup>();
                    if (hg && hg.mainHurtBox) j.S("mainHurtBox", hg.mainHurtBox.name);
                    var hits = new JA();
                    foreach (var g in model.GetComponents<HitBoxGroup>())
                    {
                        var boxes = new JA();
                        foreach (var h in g.hitBoxes)
                            if (h) boxes.Add(new J().S("name", h.name).S("path", Refl.Path(h.transform, model))
                                .V("local", body.transform.InverseTransformPoint(h.transform.position)).V("scale", h.transform.lossyScale));
                        hits.Add(new J().S("group", g.groupName).Raw("boxes", boxes.ToString()));
                    }
                    j.Raw("hitBoxGroups", hits.ToString());
                    var cl = model.GetComponent<ChildLocator>();
                    if (cl)
                    {
                        var kids = new JA();
                        for (int i = 0; i < cl.Count; i++)
                        {
                            var tr = cl.FindChild(i);
                            if (tr) kids.Add(new J().I("i", i).S("name", cl.FindChildName(i)).S("path", Refl.Path(tr, model)));
                        }
                        j.Raw("childLocator", kids.ToString());
                    }
                }
            }
            var esms = new JA();
            foreach (var esm in body.GetComponents<EntityStateMachine>())
                esms.Add(new J().S("name", esm.customName).S("main", esm.mainStateType.stateType?.FullName).S("initial", esm.initialStateType.stateType?.FullName));
            j.Raw("stateMachines", esms.ToString());
            if (body.skillLocator)
            {
                var skills = new JA();
                foreach (var gs in body.skillLocator.AllSkills)
                {
                    if (!gs || !gs.skillDef) continue;
                    skills.Add(new J().S("slot", body.skillLocator.FindSkillSlot(gs).ToString()).S("skill", gs.skillDef.skillName)
                        .S("state", gs.activationState.stateType?.FullName).S("machine", gs.skillDef.activationStateMachineName)
                        .N("recharge", gs.baseRechargeInterval).I("maxStock", gs.maxStock)
                        .Raw("def", Refl.Dump(gs.skillDef, typeof(ScriptableObject))));
                }
                j.Raw("skills", skills.ToString());
            }
            var master = body.master;
            if (master)
            {
                var ai = master.GetComponent<BaseAI>();
                if (ai)
                {
                    j.Raw("ai", Refl.Dump(ai, typeof(MonoBehaviour)));
                    var drivers = new JA();
                    foreach (var d in master.GetComponents<AISkillDriver>()) drivers.Add(new J().S("name", d.customName).Raw("fields", Refl.Dump(d, typeof(MonoBehaviour))));
                    j.Raw("drivers", drivers.ToString());
                }
                var aiEsm = master.GetComponents<EntityStateMachine>();
                var aiMachines = new JA();
                foreach (var esm in aiEsm) aiMachines.Add(esm.customName);
                j.Raw("masterStateMachines", aiMachines.ToString());
                j.S("master", master.name.Replace("(Clone)", ""));
            }
            if (t.worm) j.Raw("worm", Refl.Dump(t.worm, typeof(NetworkBehaviour)));
            Write(j);
        }

        internal static void TrackProjectile(ProjectileController pc)
        {
            if (!active || !pc) return;
            int id = pc.gameObject.GetInstanceID();
            projectiles[id] = pc.gameObject;
            var rb = pc.GetComponent<Rigidbody>();
            var simple = pc.GetComponent<ProjectileSimple>();
            var j = Ev("proj_start").I("pid", id).S("name", pc.name.Replace("(Clone)", "")).I("owner", IdOf(pc.owner))
                .V("pos", pc.transform.position).Q("rot", pc.transform.rotation).V("fwd", pc.transform.forward)
                .S("ghost", pc.ghostPrefab ? pc.ghostPrefab.name : null).V("scale", pc.transform.lossyScale);
            if (rb) j.V("vel", rb.velocity).B("gravity", rb.useGravity);
            if (simple) j.Raw("simple", Refl.Dump(simple, typeof(MonoBehaviour)));
            var comps = new JA();
            foreach (var c in pc.GetComponents<MonoBehaviour>()) if (c) comps.Add(c.GetType().Name);
            j.Raw("components", comps.ToString());
            var target = pc.GetComponent<ProjectileTargetComponent>();
            if (target && target.target) j.V("targetPos", target.target.position);
            var col = pc.GetComponent<Collider>();
            if (col is SphereCollider sc) j.N("colliderRadius", sc.radius * pc.transform.lossyScale.x);
            Write(j);
        }

        internal static void Tick()
        {
            if (stopAt > 0 && Time.unscaledTime >= stopAt) { Stop(); stopAt = -1f; }
            foreach (var key in tracked.Where(kv => !kv.Value.body).Select(kv => kv.Key).ToList())
            {
                if (active) Write(Ev("gone").I("id", key));
                tracked.Remove(key);
            }
            if (!active) return;
            frame++;
            foreach (var t in tracked.Values) Sample(t);
            var player = Lab.PlayerBody();
            if (player)
            {
                var pj = Ev("p").V("pos", player.transform.position).V("core", player.corePosition);
                if (player.characterMotor) pj.V("vel", player.characterMotor.velocity);
                Write(pj);
            }
            foreach (var kv in projectiles.ToList())
            {
                if (!kv.Value)
                {
                    Write(Ev("proj_end").I("pid", kv.Key));
                    projectiles.Remove(kv.Key);
                    continue;
                }
                var rb = kv.Value.GetComponent<Rigidbody>();
                var pj = Ev("pj").I("pid", kv.Key).V("pos", kv.Value.transform.position).V("fwd", kv.Value.transform.forward);
                if (rb) pj.V("vel", rb.velocity);
                Write(pj);
            }
            if (frame % 60 == 0) writer.Flush();
        }

        static void Sample(Tracked t)
        {
            var body = t.body;
            var tr = body.transform;
            var j = Ev("s").I("id", t.id).V("pos", tr.position).V("foot", body.footPosition).V("core", body.corePosition);
            if (body.characterMotor)
            {
                var m = body.characterMotor;
                j.V("vel", m.velocity).B("grounded", m.isGrounded).V("rootMotion", m.rootMotion);
            }
            else if (body.rigidbody) j.V("vel", body.rigidbody.velocity).V("angVel", body.rigidbody.angularVelocity);
            j.Q("rot", tr.rotation);
            if (body.characterDirection) j.N("yaw", body.characterDirection.yaw).V("dirFwd", body.characterDirection.forward)
                .V("dirMove", body.characterDirection.moveVector);
            var model = body.modelLocator ? body.modelLocator.modelTransform : null;
            if (model)
            {
                j.V("modelPos", model.position).Q("modelRot", model.rotation).V("modelFwd", model.forward);
                var hg = model.GetComponent<HurtBoxGroup>();
                if (hg && hg.mainHurtBox) j.V("lockPos", hg.mainHurtBox.transform.position);
                var animator = model.GetComponent<Animator>();
                if (animator && animator.isActiveAndEnabled) j.Raw("anim", AnimatorSample(animator));
            }
            var bank = body.inputBank;
            if (bank) j.V("aim", bank.aimDirection).V("aimOrigin", bank.aimOrigin).V("move", bank.moveVector).B("sprint", bank.sprint.down)
                .B("jump", bank.jump.down);
            var esms = new J();
            foreach (var esm in body.GetComponents<EntityStateMachine>())
                if (esm.state != null) esms.S(esm.customName, esm.state.GetType().FullName);
            j.O("es", esms);
            var master = body.master;
            if (master)
            {
                var ai = master.GetComponent<BaseAI>();
                if (ai)
                {
                    var a = new J();
                    var ev = ai.skillDriverEvaluation;
                    a.S("driver", ev.dominantSkillDriver ? ev.dominantSkillDriver.customName : null);
                    var target = ev.target?.gameObject ?? ai.currentEnemy?.gameObject;
                    if (target)
                    {
                        a.V("target", target.transform.position).N("dist", Vector3.Distance(target.transform.position, tr.position));
                        var tb = target.GetComponent<CharacterBody>();
                        if (tb) a.V("targetCore", tb.corePosition);
                    }
                    if (ai.currentEnemy != null) a.B("los", ai.currentEnemy.hasLoS);
                    foreach (var esm in master.GetComponents<EntityStateMachine>())
                        if (esm.state != null) a.S("state", esm.state.GetType().FullName);
                    j.O("ai", a);
                }
            }
            if (body.skillLocator)
            {
                var sk = new JA();
                foreach (var gs in body.skillLocator.AllSkills)
                    if (gs) sk.Add(new J().I("stock", gs.stock).N("cd", gs.cooldownRemaining));
                j.Raw("skills", sk.ToString());
            }
            j.N("moveSpeed", body.moveSpeed).N("attackSpeed", body.attackSpeed);
            if (body.healthComponent) j.N("hp", body.healthComponent.combinedHealthFraction);
            ScanChildren(t, j);
            if (t.worm && t.worm.bones != null)
            {
                var bones = new JA();
                foreach (var b in t.worm.bones) if (b) bones.Add(b.position);
                j.Raw("bones", bones.ToString());
            }
            Write(j);
        }

        static string AnimatorSample(Animator animator)
        {
            var layers = new JA();
            for (int i = 0; i < animator.layerCount; i++)
            {
                var info = animator.GetCurrentAnimatorStateInfo(i);
                var l = new J().I("l", i).I("hash", info.shortNameHash).N("nt", info.normalizedTime).N("len", info.length).N("speed", info.speed * info.speedMultiplier)
                    .N("w", animator.GetLayerWeight(i));
                var clips = new JA();
                foreach (var ci in animator.GetCurrentAnimatorClipInfo(i)) if (ci.clip) clips.Add(new J().S("c", ci.clip.name).N("w", ci.weight));
                l.Raw("clips", clips.ToString());
                if (animator.IsInTransition(i))
                {
                    var next = animator.GetNextAnimatorStateInfo(i);
                    l.I("next", next.shortNameHash).N("nextNt", next.normalizedTime);
                }
                layers.Add(l);
            }
            var pars = new J();
            foreach (var p in animator.parameters)
            {
                if (p.type == AnimatorControllerParameterType.Float) pars.N(p.name, animator.GetFloat(p.nameHash));
                else if (p.type == AnimatorControllerParameterType.Bool) pars.B(p.name, animator.GetBool(p.nameHash));
                else if (p.type == AnimatorControllerParameterType.Int) pars.I(p.name, animator.GetInteger(p.nameHash));
            }
            return new J().Raw("layers", layers.ToString()).O("params", pars).V("deltaPos", animator.deltaPosition).ToString();
        }

        // Attached effect objects (charge effects, laser LineRenderers, persistent particle systems parented to bones)
        // show up as new children of the body hierarchy; line renderers are sampled every frame.
        static void ScanChildren(Tracked t, J sample)
        {
            // RoR2's ModelLocator usually detaches the model from the body object, so both hierarchies are scanned.
            var root = t.body.transform;
            Transform model = t.body.modelLocator ? t.body.modelLocator.modelTransform : null;
            IEnumerable<Transform> all = root.GetComponentsInChildren<Transform>(true);
            if (model && !model.IsChildOf(root)) all = all.Concat(model.GetComponentsInChildren<Transform>(true));
            var seen = new HashSet<int>();
            var lines = new JA();
            int lineCount = 0;
            foreach (var tr in all)
            {
                int id = tr.GetInstanceID();
                seen.Add(id);
                if (!t.children.ContainsKey(id))
                {
                    string path = tr.IsChildOf(root) ? Refl.Path(tr, root) : "model:" + Refl.Path(tr, model);
                    t.children[id] = path;
                    if (t.baseline && (tr.GetComponent<ParticleSystem>() || tr.GetComponent<LineRenderer>() || tr.GetComponent<Light>()
                                       || tr.GetComponent<EffectComponent>() || tr.name.Contains("(Clone)")))
                    {
                        var comps = new JA();
                        foreach (var c in tr.GetComponents<Component>()) if (c) comps.Add(c.GetType().Name);
                        Write(Ev("attach").I("id", t.id).S("path", path).S("name", tr.name.Replace("(Clone)", ""))
                            .V("pos", tr.position).Q("rot", tr.rotation).V("scale", tr.lossyScale).Raw("components", comps.ToString())
                            .B("active", tr.gameObject.activeInHierarchy));
                    }
                }
                var lr = tr.GetComponent<LineRenderer>();
                if (lr && lr.enabled && lr.gameObject.activeInHierarchy && lr.positionCount > 0)
                {
                    var pts = new JA();
                    int n = Math.Min(lr.positionCount, 8);
                    for (int i = 0; i < n; i++)
                    {
                        var p = lr.GetPosition(i);
                        pts.Add(lr.useWorldSpace ? p : lr.transform.TransformPoint(p));
                    }
                    lines.Add(new J().S("path", t.children[id]).Raw("pts", pts.ToString()).N("w0", lr.startWidth * lr.widthMultiplier)
                        .N("w1", lr.endWidth * lr.widthMultiplier).Raw("c0", Refl.Value(lr.startColor)).S("mat", lr.sharedMaterial ? lr.sharedMaterial.name : null));
                    lineCount++;
                }
            }
            if (t.baseline)
                foreach (var gone in t.children.Keys.Where(k => !seen.Contains(k)).ToList())
                {
                    Write(Ev("detach").I("id", t.id).S("path", t.children[gone]));
                    t.children.Remove(gone);
                }
            t.baseline = true;
            if (lineCount > 0) sample.Raw("lines", lines.ToString());
        }
    }
}
