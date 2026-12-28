// Valheim reference lab (BepInEx 5 plugin, lab copy only - tools/reflab/valheim/setup_vhlab.py).
// At the main menu it runs <lab>/jobs/job.txt and quits:
//   bundle <file>            AssetBundle.LoadFromFile (the SoftRef bundles a prefab needs; already loaded ones are reused)
//   sample <asset path> <out.json> [fps]
//       the prefab's hierarchy instanced with every script removed, each clip of its Animator's controller evaluated
//       by a PlayableGraph (Unity's own humanoid retargeting) frame by frame: every transform's local position /
//       rotation / scale under the Animator, the rest pose, clip length / loop / events (OnAttackTrigger ...).
// Safety: profile / world saves are blocked (Harmony), no world or character is loaded, nothing goes online.
using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using BepInEx;
using HarmonyLib;
using UnityEngine;
using UnityEngine.Animations;
using UnityEngine.Playables;

namespace VhRefLab
{
    [BepInPlugin("nbl.vhreflab", "VhRefLab", "1.0.0")]
    public class Plugin : BaseUnityPlugin
    {
        static readonly CultureInfo Inv = CultureInfo.InvariantCulture;
        string lab;

        void Awake()
        {
            lab = Path.GetFullPath(Path.Combine(Paths.GameRootPath, ".."));
            var h = new Harmony("nbl.vhreflab.guard");
            foreach (var (type, method) in new[] { ("PlayerProfile", "Save"), ("World", "SaveWorldMetaData"), ("ZNet", "SaveWorld"),
                                                   ("ZNet", "Save") })
            {
                var t = AccessTools.TypeByName(type);
                var m = t == null ? null : AccessTools.Method(t, method);
                if (m != null) h.Patch(m, prefix: new HarmonyMethod(typeof(Plugin), nameof(Block)));
            }
            Logger.LogInfo($"VhRefLab active: saves blocked, lab {lab}");
            StartCoroutine(Run());
        }

        static bool Block() => false;

        IEnumerator Run()
        {
            for (int i = 0; i < 30; ++i) yield return null;  // let the game finish its startup
            var job = Path.Combine(lab, "jobs", "job.txt");
            var log = new StringBuilder();
            if (!File.Exists(job)) { Logger.LogInfo("no job"); yield break; }
            var bundles = new List<AssetBundle>(AssetBundle.GetAllLoadedAssetBundles());
            foreach (var raw in File.ReadAllLines(job))
            {
                var line = raw.Trim();
                if (line.Length == 0 || line.StartsWith("#")) continue;
                var parts = line.Split(new[] { ' ' }, 2);
                try
                {
                    if (parts[0] == "bundle")
                    {
                        var b = AssetBundle.LoadFromFile(parts[1]);
                        if (b != null) bundles.Add(b);
                        log.AppendLine($"bundle {Path.GetFileName(parts[1])} {(b != null ? "ok" : "already loaded / failed")}");
                    }
                    else if (parts[0] == "sample")
                    {
                        var args = parts[1].Split(' ');
                        int fps = args.Length > 2 ? int.Parse(args[2]) : 30;
                        GameObject prefab = null;
                        foreach (var b in AssetBundle.GetAllLoadedAssetBundles())
                        {
                            if (!b.Contains(args[0])) continue;
                            prefab = b.LoadAsset<GameObject>(args[0]);
                            if (prefab != null) break;
                        }
                        if (prefab == null) { log.AppendLine($"sample {args[0]}: prefab not found"); continue; }
                        File.WriteAllText(args[1], Sample(prefab, fps));
                        log.AppendLine($"sample {args[0]} -> {args[1]}");
                    }
                }
                catch (Exception e) { log.AppendLine($"{line}: {e}"); }
                yield return null;
            }
            File.WriteAllText(Path.Combine(lab, "recordings", "job.log"), log.ToString());
            Logger.LogInfo(log.ToString());
            Application.Quit();
        }

        static string F(float v) => float.IsNaN(v) || float.IsInfinity(v) ? "0" : v.ToString("R", Inv);
        static string Esc(string s) => (s ?? "").Replace("\\", "\\\\").Replace("\"", "\\\"");

        static string PathOf(Transform t, Transform root)
        {
            var names = new List<string>();
            for (var c = t; c != null && c != root; c = c.parent) names.Add(c.name);
            names.Reverse();
            return string.Join("/", names);
        }

        static void Pose(StringBuilder sb, List<Transform> bones)
        {
            sb.Append('[');
            for (int i = 0; i < bones.Count; ++i)
            {
                var t = bones[i];
                var p = t.localPosition; var q = t.localRotation; var s = t.localScale;
                if (i > 0) sb.Append(',');
                sb.Append($"[{F(p.x)},{F(p.y)},{F(p.z)},{F(q.x)},{F(q.y)},{F(q.z)},{F(q.w)},{F(s.x)},{F(s.y)},{F(s.z)}]");
            }
            sb.Append(']');
        }

        string Sample(GameObject prefab, int fps)
        {
            var holder = new GameObject("VhRefLab");
            holder.SetActive(false);
            var inst = Instantiate(prefab, holder.transform);
            foreach (var mb in inst.GetComponentsInChildren<MonoBehaviour>(true)) DestroyImmediate(mb);
            foreach (var rb in inst.GetComponentsInChildren<Rigidbody>(true)) DestroyImmediate(rb);
            var animator = inst.GetComponentInChildren<Animator>(true);
            var sb = new StringBuilder();
            sb.Append($"{{\"prefab\":\"{Esc(prefab.name)}\",\"fps\":{fps},");
            if (animator == null) { DestroyImmediate(holder); return sb.Append("\"error\":\"no animator\"}").ToString(); }
            holder.SetActive(true);
            animator.cullingMode = AnimatorCullingMode.AlwaysAnimate;
            var root = animator.transform;
            var bones = root.GetComponentsInChildren<Transform>(true).Where(t => t != root).ToList();
            sb.Append($"\"animator\":\"{Esc(PathOf(root, inst.transform))}\",\"human\":{(animator.isHuman ? "true" : "false")},");
            sb.Append($"\"apply_root_motion\":{(animator.applyRootMotion ? "true" : "false")},");
            sb.Append("\"bones\":[");
            for (int i = 0; i < bones.Count; ++i)
                sb.Append($"{(i > 0 ? "," : "")}{{\"path\":\"{Esc(PathOf(bones[i], root))}\",\"parent\":\"{Esc(bones[i].parent == root ? "" : PathOf(bones[i].parent, root))}\"}}");
            sb.Append("],\"rest\":");
            Pose(sb, bones);
            var controller = animator.runtimeAnimatorController;
            var clips = controller == null ? new AnimationClip[0] : controller.animationClips.Distinct().ToArray();
            sb.Append($",\"controller\":\"{Esc(controller != null ? controller.name : "")}\",\"clips\":[");
            for (int c = 0; c < clips.Length; ++c)
            {
                var clip = clips[c];
                var graph = PlayableGraph.Create("VhRefLab");
                graph.SetTimeUpdateMode(DirectorUpdateMode.Manual);
                var output = AnimationPlayableOutput.Create(graph, "pose", animator);
                var playable = AnimationClipPlayable.Create(graph, clip);
                playable.SetApplyFootIK(false);
                output.SetSourcePlayable(playable);
                int n = Math.Max(2, (int)Math.Round(clip.length * fps) + 1);
                if (c > 0) sb.Append(',');
                sb.Append($"{{\"name\":\"{Esc(clip.name)}\",\"length\":{F(clip.length)},\"loop\":{(clip.isLooping ? "true" : "false")},");
                sb.Append($"\"human\":{(clip.humanMotion ? "true" : "false")},\"events\":[");
                var events = clip.events;
                for (int e = 0; e < events.Length; ++e)
                    sb.Append($"{(e > 0 ? "," : "")}{{\"time\":{F(events[e].time)},\"function\":\"{Esc(events[e].functionName)}\",\"string\":\"{Esc(events[e].stringParameter)}\",\"int\":{events[e].intParameter},\"float\":{F(events[e].floatParameter)}}}");
                sb.Append("],\"frames\":[");
                // root motion (generic rigs with applyRootMotion): Unity moves the Animator's own transform by the clip's
                // root curves, which only a stepped evaluation (Evaluate(dt)) applies - recorded per frame, from zero
                bool rootMotion = animator.applyRootMotion;
                var rootTrack = new StringBuilder();
                var home = rootMotion ? animator.transform.localPosition : Vector3.zero;
                var homeRot = rootMotion ? animator.transform.localRotation : Quaternion.identity;
                float prev = 0f;
                playable.SetTime(0);
                graph.Evaluate();
                for (int f = 0; f < n; ++f)
                {
                    float t = Math.Min(clip.length, f / (float)fps);
                    if (rootMotion) { if (f > 0) graph.Evaluate(t - prev); }
                    else { playable.SetTime(t); graph.Evaluate(); }
                    prev = t;
                    if (f > 0) { sb.Append(','); rootTrack.Append(','); }
                    Pose(sb, bones);
                    if (rootMotion)
                    {
                        var d = Quaternion.Inverse(homeRot) * (animator.transform.localPosition - home);
                        var r = Quaternion.Inverse(homeRot) * animator.transform.localRotation;
                        rootTrack.Append($"[{F(d.x)},{F(d.y)},{F(d.z)},{F(r.x)},{F(r.y)},{F(r.z)},{F(r.w)}]");
                    }
                }
                if (rootMotion) { animator.transform.localPosition = home; animator.transform.localRotation = homeRot; }
                sb.Append(rootMotion ? $"],\"root\":[{rootTrack}]}}" : "]}");
                graph.Destroy();
            }
            sb.Append("]}");
            DestroyImmediate(holder);
            return sb.ToString();
        }
    }
}
