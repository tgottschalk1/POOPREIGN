using System;
using System.IO;
using System.Linq;
using System.Reflection;
using HarmonyLib;
using RoR2;
using Zio;
using Zio.FileSystems;

namespace RefLab
{
    // Keeps the lab away from the user's real game state:
    //  - the save system reads and writes <lab>/profile instead of Steam Cloud (RoR2Application.cloudStorage), and the
    //    Steam Cloud file system refuses every write as a second guard;
    //  - achievement triggers are dropped (cheats are also enabled, which disables unlocks and stat tracking);
    //  - lobbies, connects and listen servers are refused: the lab only ever runs "host 0" (offline, no listening).
    static class Safety
    {
        static IFileSystem labStorage;

        internal static void Apply(Harmony harmony)
        {
            Directory.CreateDirectory(Plugin.ProfileDir);
            var physical = new PhysicalFileSystem();
            labStorage = new SubFileSystem(physical, physical.ConvertPathFromInternal(Plugin.ProfileDir));
            Patch(harmony, AccessTools.Constructor(typeof(SteamworksClientManager), Type.EmptyTypes), postfix: nameof(Redirect));
            Patch(harmony, AccessTools.Method(typeof(SaveSystem), nameof(SaveSystem.LoadUserProfiles)), prefix: nameof(RedirectPrefix));
            Redirect();
            // The lab copy is started directly (SteamAppId in the environment); never let Steam "restart" it into
            // the Steam install.
            Patch(harmony, AccessTools.Method(typeof(Facepunch.Steamworks.Client), "RestartIfNecessary"), prefix: nameof(NoRestart));

            foreach (var name in new[] { "CreateDirectoryImpl", "MoveDirectoryImpl", "DeleteDirectoryImpl", "CopyFileImpl",
                                         "ReplaceFileImpl", "MoveFileImpl", "DeleteFileImpl", "SetAttributesImpl",
                                         "SetCreationTimeImpl", "SetLastAccessTimeImpl", "SetLastWriteTimeImpl" })
                Patch(harmony, AccessTools.Method(typeof(SteamworksRemoteStorageFileSystem), name), prefix: nameof(RefuseCloudWrite));
            Patch(harmony, AccessTools.Method(typeof(SteamworksRemoteStorageFileSystem), "OpenFileImpl"), prefix: nameof(RefuseCloudOpen));

            foreach (var type in typeof(AchievementSystem).Assembly.GetTypes().Where(t => typeof(AchievementSystem).IsAssignableFrom(t)))
            {
                var add = type.GetMethod("AddAchievement", BindingFlags.Instance | BindingFlags.Public | BindingFlags.DeclaredOnly);
                if (add != null && !add.IsAbstract) Patch(harmony, add, prefix: nameof(Skip));
            }

            var asm = typeof(RoR2Application).Assembly;
            foreach (var type in asm.GetTypes())
            {
                bool lobby = type.Name.EndsWith("LobbyManager") && !type.IsAbstract;
                bool net = type.Name.StartsWith("NetworkManagerSystem") && !type.IsAbstract;
                if (!lobby && !net) continue;
                foreach (var m in type.GetMethods(BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.DeclaredOnly))
                {
                    if (m.IsAbstract || m.ContainsGenericParameters) continue;
                    if (lobby && (m.Name == "CreateLobby" || m.Name == "JoinLobby" || m.Name == "LobbyCreate" || m.Name == "LobbyCreateIfNone"
                                  || m.Name == "JoinOrStartMigrate" || m.Name == "OnLobbyJoinRequested" || m.Name == "EnterLobby"
                                  || m.Name == "AttemptToJoinPendingSteamworksLobby" || m.Name == "SetLobbyType"))
                        Patch(harmony, m, prefix: nameof(Skip));
                    if (net && (m.Name == "PlatformConnect" || m.Name == "PlatformConnectP2P"))
                        Patch(harmony, m, prefix: nameof(Skip));
                    if (net && m.Name == "PlatformHost")
                        Patch(harmony, m, prefix: nameof(HostOfflineOnly));
                }
            }
        }

        static void Patch(Harmony harmony, MethodBase target, string prefix = null, string postfix = null)
        {
            if (target == null) throw new InvalidOperationException("RefLab safety patch target missing (" + (prefix ?? postfix) + ")");
            harmony.Patch(target,
                prefix: prefix == null ? null : new HarmonyMethod(typeof(Safety), prefix),
                postfix: postfix == null ? null : new HarmonyMethod(typeof(Safety), postfix));
            Plugin.Log.LogInfo($"safety: {target.DeclaringType.Name}.{target.Name}");
        }

        static void Redirect()
        {
            if (RoR2Application.cloudStorage != labStorage)
            {
                RoR2Application.cloudStorage = (FileSystem)labStorage;
                Plugin.Log.LogInfo("safety: save storage -> " + Plugin.ProfileDir);
            }
        }

        static void RedirectPrefix() => Redirect();

        static bool NoRestart(ref bool __result)
        {
            __result = false;
            return false;
        }

        static bool RefuseCloudWrite(MethodBase __originalMethod)
        {
            throw new IOException("RefLab: Steam Cloud is read-only in the reference lab (" + __originalMethod.Name + ")");
        }

        static bool RefuseCloudOpen(FileMode mode, FileAccess access)
        {
            if (mode != FileMode.Open || access != FileAccess.Read)
                throw new IOException("RefLab: Steam Cloud is read-only in the reference lab");
            return true;
        }

        static bool Skip(MethodBase __originalMethod)
        {
            Plugin.Log.LogWarning($"safety: refused {__originalMethod.DeclaringType.Name}.{__originalMethod.Name}");
            return false;
        }

        static bool HostOfflineOnly(ConCommandArgs args)
        {
            bool listen = args.Count > 0 && args.GetArgBool(0);
            if (listen) Plugin.Log.LogWarning("safety: refused a listen server (host 1); the lab only hosts offline");
            return !listen;
        }
    }
}
