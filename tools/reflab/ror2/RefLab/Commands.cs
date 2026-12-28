using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using RoR2;
using UnityEngine;
using UnityEngine.Networking;

namespace RefLab
{
    // Command line format: verb key=value key="quoted value" ...   (see tools/reflab/ror2/reflab.py for the client)
    //   status                                   lab phase, scene, player, tracked bodies, recording
    //   boot [survivor=CommandoBody] [scene=golemplains]   sign in the lab profile, start an offline run, go to scene
    //   scene name=<scene>                       change scene inside the run (cheats on)
    //   spawn master=<MasterName> [dist=20] [angle=0] [x= y= z=] [ai=1] [label=]  spawn + track; returns id
    //   track all=1                              track every living monster
    //   clear                                    kill every monster, untrack
    //   player [x= y= z=] [path=hold|circle|line] [radius=] [speed=] [ax= az= bx= bz=]  place / script the target
    //   face id=<id>                             turn the player camera toward a tracked body
    //   record name=<file> [seconds=0]           start a recording (recordings/<file>.jsonl); 0 = until stop
    //   stop                                     stop recording
    //   arena clean=0|1 god=0|1                  director suppression / player god mode
    //   timescale v=<float>
    //   shot name=<file> [scale=1]               screenshot to recordings/<file>.png
    //   list what=masters|bodies|effects|projectiles|scenes [filter=]
    //   cmd text="<console command>"             raw RoR2 console command
    //   state id=<id> state=<EntityStates type> [machine=Weapon]   force an entity state (effect comparison captures)
    //   greytex                                  what a shader samples (linear RGBA) from Unity's default "grey" texture
    //   aim id=<id>                              point the body's aim at the player (AI-less captures)
    static class Commands
    {
        static Dictionary<string, string> Parse(string line, out string verb)
        {
            var args = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            var tokens = new List<string>();
            var cur = new System.Text.StringBuilder();
            bool quoted = false;
            foreach (char c in line)
            {
                if (c == '"') { quoted = !quoted; continue; }
                if (c == ' ' && !quoted) { if (cur.Length > 0) tokens.Add(cur.ToString()); cur.Clear(); continue; }
                cur.Append(c);
            }
            if (cur.Length > 0) tokens.Add(cur.ToString());
            verb = tokens.Count > 0 ? tokens[0].ToLowerInvariant() : "";
            foreach (var t in tokens.Skip(1))
            {
                int eq = t.IndexOf('=');
                if (eq > 0) args[t.Substring(0, eq)] = t.Substring(eq + 1); else args[t] = "1";
            }
            return args;
        }

        static float F(Dictionary<string, string> a, string k, float d) =>
            a.TryGetValue(k, out var s) ? float.Parse(s, CultureInfo.InvariantCulture) : d;

        static string S(Dictionary<string, string> a, string k, string d = null) => a.TryGetValue(k, out var s) ? s : d;

        static J Ok() => new J().B("ok", true);

        internal static string Run(string line)
        {
            var a = Parse(line, out var verb);
            switch (verb)
            {
                case "ping": return Ok().S("pong", "RefLab").ToString();
                case "status": return Status().ToString();
                case "boot":
                    Lab.Boot(S(a, "survivor"), S(a, "scene"));
                    return Ok().S("phase", Lab.phase).ToString();
                case "scene":
                    Lab.Boot(null, S(a, "name"));
                    return Ok().ToString();
                case "spawn": return Spawn(a).ToString();
                case "track":
                    foreach (var tc in TeamComponent.GetTeamMembers(TeamIndex.Monster).ToList())
                    {
                        var b = tc ? tc.GetComponent<CharacterBody>() : null;
                        if (b) Recorder.Track(b, null);
                    }
                    return Status().ToString();
                case "clear":
                    Recorder.tracked.Clear();
                    foreach (var tc in TeamComponent.GetTeamMembers(TeamIndex.Monster).ToList())
                        Lab.Remove(tc ? tc.GetComponent<CharacterBody>() : null);
                    return Ok().ToString();
                case "player": return Player(a).ToString();
                case "home":
                {
                    var player = Lab.PlayerBody();
                    if (!player) throw new InvalidOperationException("no player body");
                    var c = Lab.FindArena();
                    TeleportHelper.TeleportBody(player, c + Vector3.up * 1f, false);
                    if (player.characterMotor) player.characterMotor.velocity = Vector3.zero;
                    return Ok().V("pos", c).ToString();
                }
                case "face":
                {
                    int id = int.Parse(S(a, "id"), CultureInfo.InvariantCulture);
                    var target = Recorder.tracked[id].body;
                    var player = Lab.PlayerBody();
                    var dir = target.corePosition - player.corePosition;
                    // camera mode instance data (newer builds) or the rig itself (older builds); report which one turned,
                    // the old null-conditional chain did nothing silently and the capture missed the character
                    string how = "none";
                    foreach (var rig in CameraRigController.readOnlyInstancesList)
                    {
                        var data = rig.cameraMode?.DebugGetInstanceData(rig);
                        var m = data?.GetType().GetMethod("SetPitchYawFromLookVector");
                        if (m != null) { m.Invoke(data, new object[] { dir }); how = "instanceData"; continue; }
                        var rm = rig.GetType().GetMethod("SetPitchYawFromLookVector");
                        if (rm != null) { rm.Invoke(rig, new object[] { dir }); how = "rig"; }
                    }
                    if (how == "none") throw new InvalidOperationException("no SetPitchYawFromLookVector on the camera mode or rig");
                    return Ok().S("via", how).ToString();
                }
                case "inspect":
                {
                    int id = int.Parse(S(a, "id"), CultureInfo.InvariantCulture);
                    var body = Recorder.tracked[id].body;
                    var ml = body.modelLocator;
                    var j = Ok().S("body", body.name).I("bodyTransforms", body.GetComponentsInChildren<Transform>(true).Length);
                    if (ml && ml.modelTransform)
                    {
                        j.S("modelParent", ml.modelTransform.parent ? ml.modelTransform.parent.name : null)
                            .S("modelBase", ml.modelBaseTransform ? ml.modelBaseTransform.name : null)
                            .B("modelUnderBody", ml.modelTransform.IsChildOf(body.transform))
                            .I("modelTransforms", ml.modelTransform.GetComponentsInChildren<Transform>(true).Length);
                        var lines = new JA();
                        foreach (var lr in ml.modelTransform.GetComponentsInChildren<LineRenderer>(true))
                            lines.Add(new J().S("path", Refl.Path(lr.transform, ml.modelTransform)).B("enabled", lr.enabled).B("active", lr.gameObject.activeInHierarchy).I("n", lr.positionCount));
                        j.Raw("lines", lines.ToString());
                    }
                    var es = new J();
                    foreach (var esm in body.GetComponents<EntityStateMachine>()) es.S(esm.customName, esm.state?.GetType().Name);
                    return j.O("es", es).ToString();
                }
                case "record":
                {
                    string path = Recorder.Start(S(a, "name", "rec_" + DateTime.Now.ToString("HHmmss")), F(a, "seconds", 0f));
                    return Ok().S("path", path).ToString();
                }
                case "stop":
                    Recorder.Stop();
                    return Ok().ToString();
                case "arena":
                    if (a.ContainsKey("clean")) Lab.cleanArena = S(a, "clean") != "0";
                    if (a.ContainsKey("god")) Lab.godMode = S(a, "god") != "0";
                    return Ok().B("clean", Lab.cleanArena).B("god", Lab.godMode).ToString();
                case "window":
                    Screen.SetResolution((int)F(a, "w", 1280), (int)F(a, "h", 720), FullScreenMode.Windowed);
                    return Ok().ToString();
                case "timescale":
                    Time.timeScale = F(a, "v", 1f);
                    return Ok().N("timeScale", Time.timeScale).ToString();
                case "shot":
                {
                    Directory.CreateDirectory(Plugin.RecordDir);
                    string path = System.IO.Path.Combine(Plugin.RecordDir, S(a, "name", "shot") + ".png");
                    ScreenCapture.CaptureScreenshot(path, (int)F(a, "scale", 1f));
                    return Ok().S("path", path).ToString();
                }
                case "list": return List(S(a, "what", "masters"), S(a, "filter", "")).ToString();
                case "cmd":
                    RoR2.Console.instance.SubmitCmd((NetworkUser)null, S(a, "text", ""));
                    return Ok().ToString();
                case "state":
                {
                    int id = int.Parse(S(a, "id"), CultureInfo.InvariantCulture);
                    var body = Recorder.tracked[id].body;
                    var machine = EntityStateMachine.FindByCustomName(body.gameObject, S(a, "machine", "Weapon"));
                    if (!machine) throw new InvalidOperationException("no state machine " + S(a, "machine", "Weapon"));
                    var type = typeof(EntityStates.EntityState).Assembly.GetType(S(a, "state"), true);
                    var serializable = new EntityStates.SerializableEntityStateType(type);
                    var state = EntityStateCatalog.InstantiateState(ref serializable);
                    machine.SetNextState(state);
                    return Ok().S("state", type.FullName).S("machine", machine.customName).ToString();
                }
                case "greytex":
                {
                    var rt = RenderTexture.GetTemporary(4, 4, 0, RenderTextureFormat.ARGBFloat, RenderTextureReadWrite.Linear);
                    Graphics.Blit(Texture2D.grayTexture, rt);
                    var prev = RenderTexture.active;
                    RenderTexture.active = rt;
                    var tex = new Texture2D(4, 4, TextureFormat.RGBAFloat, false, true);
                    tex.ReadPixels(new Rect(0, 0, 4, 4), 0, 0);
                    RenderTexture.active = prev;
                    RenderTexture.ReleaseTemporary(rt);
                    var g = tex.GetPixel(1, 1);
                    return Ok().N("r", g.r).N("g", g.g).N("b", g.b).N("a", g.a).S("space", QualitySettings.activeColorSpace.ToString()).ToString();
                }
                // exact stretched / plain billboard corners: one particle at the origin, velocity up, camera looking along +Z
                case "bakebillboard":
                {
                    var go = new GameObject("BakeProbe"); go.transform.position = Vector3.zero;
                    var cgo = new GameObject("BakeCam"); cgo.transform.position = new Vector3(0, 0, -10);
                    var cam = cgo.AddComponent<Camera>(); cam.enabled = false;
                    try
                    {
                        var ps = go.AddComponent<ParticleSystem>(); ps.Stop();
                        var main = ps.main; main.simulationSpace = ParticleSystemSimulationSpace.World; main.playOnAwake = false;
                        var emission = ps.emission; emission.enabled = false;
                        var r = go.GetComponent<ParticleSystemRenderer>();
                        r.renderMode = (ParticleSystemRenderMode)int.Parse(S(a, "mode", "1"), CultureInfo.InvariantCulture);
                        float V(string n, string d) => float.Parse(S(a, n, d), CultureInfo.InvariantCulture);
                        r.lengthScale = V("len", "2"); r.velocityScale = V("vel", "0"); r.maxParticleSize = 100;
                        r.pivot = new Vector3(V("px", "0"), V("py", "0"), V("pz", "0"));
                        var p = new ParticleSystem.Particle { position = Vector3.zero, velocity = new Vector3(0, V("speed", "1"), 0),
                            startSize = V("size", "1"), startLifetime = 10, remainingLifetime = 9, startColor = Color.white, rotation = V("rot", "0") };
                        ps.SetParticles(new[] { p }, 1);
                        var mesh = new Mesh();
                        r.BakeMesh(mesh, cam);
                        var vs = mesh.vertices; var us = mesh.uv; var sb = new System.Text.StringBuilder();
                        for (int i = 0; i < vs.Length; i++)
                            sb.Append(string.Format(CultureInfo.InvariantCulture, "({0:F3},{1:F3},{2:F3}|{3:F2},{4:F2}) ", vs[i].x, vs[i].y, vs[i].z, us[i].x, us[i].y));
                        return Ok().S("verts", sb.ToString()).ToString();
                    }
                    finally { UnityEngine.Object.Destroy(go); UnityEngine.Object.Destroy(cgo); }
                }
                case "aim":
                {
                    int id = int.Parse(S(a, "id"), CultureInfo.InvariantCulture);
                    var body = Recorder.tracked[id].body;
                    var player = Lab.PlayerBody();
                    if (!player || !body.inputBank) throw new InvalidOperationException("no player / input bank");
                    body.inputBank.aimDirection = (player.corePosition - body.inputBank.aimOrigin).normalized;
                    return Ok().V("aim", body.inputBank.aimDirection).ToString();
                }
            }
            return new J().B("ok", false).S("error", "unknown command " + verb).ToString();
        }

        static J Status()
        {
            var j = Ok().S("phase", Lab.phase).S("scene", UnityEngine.SceneManagement.SceneManager.GetActiveScene().name)
                .B("run", RoR2.Run.instance).B("server", NetworkServer.active).S("recording", Recorder.Current).B("recordingActive", Recorder.active)
                .B("signedIn", LocalUserManager.isAnyUserSignedIn).N("timeScale", Time.timeScale).N("fps", 1f / Mathf.Max(1e-4f, Time.smoothDeltaTime));
            var player = Lab.PlayerBody();
            if (player) j.V("player", player.transform.position).V("playerFwd", player.inputBank ? player.inputBank.aimDirection : Vector3.forward);
            var list = new JA();
            foreach (var t in Recorder.tracked.Values)
                if (t.body) list.Add(new J().I("id", t.id).S("label", t.label).V("pos", t.body.transform.position)
                    .N("hp", t.body.healthComponent ? t.body.healthComponent.combinedHealthFraction : 0f));
            j.Raw("tracked", list.ToString());
            return j;
        }

        static J Spawn(Dictionary<string, string> a)
        {
            var player = Lab.PlayerBody();
            if (!player) throw new InvalidOperationException("no player body (boot first)");
            Vector3 pos;
            if (a.ContainsKey("x")) pos = new Vector3(F(a, "x", 0), F(a, "y", 0), F(a, "z", 0));
            else
            {
                var fwd = player.inputBank ? player.inputBank.aimDirection : player.transform.forward;
                fwd.y = 0;
                fwd = Quaternion.Euler(0, F(a, "angle", 0f), 0) * fwd.normalized;
                pos = Lab.Ground(player.transform.position + fwd * F(a, "dist", 20f));
            }
            var toPlayer = player.transform.position - pos;
            float yaw = a.ContainsKey("yaw") ? F(a, "yaw", 0f) : Mathf.Atan2(toPlayer.x, toPlayer.z) * Mathf.Rad2Deg;
            var body = Lab.Spawn(S(a, "master"), pos + Vector3.up * F(a, "lift", 0.5f), yaw, S(a, "ai", "1") != "0");
            if (!body) throw new InvalidOperationException("spawned master has no body yet");
            var t = Recorder.Track(body, S(a, "label"));
            return Ok().I("id", t.id).S("body", body.name).V("pos", body.transform.position);
        }

        static J Player(Dictionary<string, string> a)
        {
            var player = Lab.PlayerBody();
            if (!player) throw new InvalidOperationException("no player body");
            if (a.ContainsKey("x"))
            {
                var p = new Vector3(F(a, "x", 0), F(a, "y", player.transform.position.y), F(a, "z", 0));
                if (!a.ContainsKey("y")) p = Lab.Ground(p) + Vector3.up * 0.5f;
                TeleportHelper.TeleportBody(player, p, false);
            }
            if (a.ContainsKey("path"))
            {
                Lab.pathMode = S(a, "path");
                Lab.pathCenter = new Vector3(F(a, "cx", player.transform.position.x), 0, F(a, "cz", player.transform.position.z));
                Lab.pathRadius = F(a, "radius", 10f);
                Lab.pathSpeed = F(a, "speed", 4f);
                Lab.pathA = new Vector3(F(a, "ax", player.transform.position.x), 0, F(a, "az", player.transform.position.z));
                Lab.pathB = new Vector3(F(a, "bx", player.transform.position.x + 10), 0, F(a, "bz", player.transform.position.z));
                if (Lab.pathMode == "circle")
                {
                    var off = player.transform.position - Lab.pathCenter;
                    Lab.pathAngle = Mathf.Atan2(off.z, off.x);
                    Lab.pathCenter -= new Vector3(Mathf.Cos(Lab.pathAngle), 0, Mathf.Sin(Lab.pathAngle)) * Lab.pathRadius;
                }
            }
            return Ok().V("pos", player.transform.position).S("path", Lab.pathMode);
        }

        static J List(string what, string filter)
        {
            var names = new List<string>();
            switch (what)
            {
                case "masters": names.AddRange(MasterCatalog.allMasters.Select(m => m.name)); break;
                case "bodies": names.AddRange(BodyCatalog.allBodyPrefabs.Select(b => b.name)); break;
                case "effects":
                    for (int i = 0; i < EffectCatalog.effectCount; i++) names.Add(EffectCatalog.GetEffectDef((EffectIndex)i)?.prefabName);
                    break;
                case "projectiles":
                    for (int i = 0; i < RoR2.ProjectileCatalog.projectilePrefabCount; i++)
                        names.Add(RoR2.ProjectileCatalog.GetProjectilePrefab(i)?.name);
                    break;
                case "scenes": names.AddRange(SceneCatalog.allSceneDefs.Select(s => s.cachedName)); break;
            }
            var arr = new JA();
            foreach (var n in names.Where(n => n != null && n.IndexOf(filter, StringComparison.OrdinalIgnoreCase) >= 0).OrderBy(n => n)) arr.Add(n);
            return Ok().Raw("items", arr.ToString());
        }
    }
}
