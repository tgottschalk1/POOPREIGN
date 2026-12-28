using System;
using System.IO;
using BepInEx;
using BepInEx.Logging;
using HarmonyLib;
using UnityEngine;

namespace RefLab
{
    // Risk of Rain 2 reference lab: records original enemy behaviour (movement, facing, AI decisions, entity states,
    // animation, effects, projectiles, hit timing) as structured data for comparison with the Nightreign imports.
    // Runs only in the isolated lab copy made by tools/reflab/ror2/setup_reflab.py; see docs/REFERENCE_LAB.md.
    [BepInPlugin("com.nightreignmashup.reflab", "RefLab", "1.0.0")]
    public class Plugin : BaseUnityPlugin
    {
        internal static ManualLogSource Log;
        internal static string LabRoot, ProfileDir, RecordDir;

        void Awake()
        {
            Log = Logger;
            LabRoot = Environment.GetEnvironmentVariable("REFLAB_ROOT");
            if (string.IsNullOrEmpty(LabRoot)) LabRoot = Path.GetFullPath(Path.Combine(Paths.GameRootPath, ".."));
            ProfileDir = Path.Combine(LabRoot, "profile");
            RecordDir = Path.Combine(LabRoot, "recordings");
            // Refuse to run from the Steam install: the lab must only ever be the isolated copy.
            if (Paths.GameRootPath.IndexOf("steamapps", StringComparison.OrdinalIgnoreCase) >= 0)
            {
                Log.LogError("RefLab is installed in the Steam game folder; it only runs in the lab copy. Disabled.");
                enabled = false;
                return;
            }
            var harmony = new Harmony("com.nightreignmashup.reflab");
            Safety.Apply(harmony);
            Hooks.Apply(harmony);
            int port = 47420;
            int.TryParse(Environment.GetEnvironmentVariable("REFLAB_PORT") ?? "", out port);
            if (port == 0) port = 47420;
            Server.Start(port);
            Application.runInBackground = true;
            Log.LogInfo($"RefLab ready: lab {LabRoot}");
        }

        void Update()
        {
            Server.Pump();
            try { Lab.Update(); }
            catch (Exception e) { Log.LogError(e); }
        }

        void LateUpdate()
        {
            try { Recorder.Tick(); }
            catch (Exception e) { Log.LogError(e); }
        }

        void OnDestroy() => Recorder.Stop();
    }
}
