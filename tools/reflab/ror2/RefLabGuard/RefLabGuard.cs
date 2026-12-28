using System.Collections.Generic;
using System.IO;
using System.Linq;
using Mono.Cecil;
using Mono.Cecil.Cil;

// BepInEx preloader patcher for the RoR2 reference lab. It rewrites RoR2.dll *in memory* (the file on disk is not
// changed) before any game code runs, so the lab fails closed even when a plugin (RefLab.dll) does not load:
//  - every SteamworksRemoteStorageFileSystem operation throws: the user's Steam Cloud profile can be neither read nor
//    written by the lab copy (RefLab redirects the save system to <lab>/profile);
//  - Steam achievements are never triggered.
// Logs "RefLabGuard active" - tools/reflab/ror2/reflab.py kills the lab if that line does not appear.
public static class RefLabGuard
{
    public static IEnumerable<string> TargetDLLs { get; } = new[] { "RoR2.dll" };

    public static void Patch(AssemblyDefinition assembly)
    {
        var module = assembly.MainModule;
        var ioException = module.ImportReference(typeof(IOException).GetConstructor(new[] { typeof(string) }));
        int patched = 0;
        var cloud = module.GetType("RoR2.SteamworksRemoteStorageFileSystem");
        if (cloud == null) throw new InvalidDataException("RefLabGuard: RoR2.SteamworksRemoteStorageFileSystem not found - refusing to run unguarded");
        foreach (var method in cloud.Methods.Where(m => m.HasBody && !m.IsConstructor && m.Name.EndsWith("Impl")))
        {
            var body = method.Body;
            body.Instructions.Clear();
            body.ExceptionHandlers.Clear();
            body.Variables.Clear();
            var il = body.GetILProcessor();
            il.Emit(OpCodes.Ldstr, "RefLabGuard: Steam Cloud is disabled in the RoR2 reference lab");
            il.Emit(OpCodes.Newobj, ioException);
            il.Emit(OpCodes.Throw);
            patched++;
        }
        foreach (var type in module.Types.Where(t => t.Name.StartsWith("AchievementSystem") && t.Name != "AchievementSystem"))
            foreach (var method in type.Methods.Where(m => m.Name == "AddAchievement" && m.HasBody))
            {
                method.Body.Instructions.Clear();
                method.Body.ExceptionHandlers.Clear();
                method.Body.Variables.Clear();
                method.Body.GetILProcessor().Emit(OpCodes.Ret);
                patched++;
            }
        BepInEx.Logging.Logger.CreateLogSource("RefLabGuard").LogMessage($"RefLabGuard active: {patched} Steam Cloud / achievement methods disabled");
    }
}
