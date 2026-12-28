// spline-probe <dll-type-filter>: reflection listing of SoulsFormats spline animation helpers (diagnostic).
using System.Reflection;

static class SplineProbe
{
    public static int Run(string filter)
    {
        var asm = typeof(SoulsFormats.FLVER2).Assembly;
        Type[] types; try { types = asm.GetTypes(); } catch (ReflectionTypeLoadException e) { types = e.Types.Where(t => t != null).ToArray()!; }
        foreach (var t in types.Where(t => t.FullName!.Contains(filter, StringComparison.OrdinalIgnoreCase)))
        {
            Console.WriteLine(t.FullName);
            foreach (var m in t.GetMembers(BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static | BindingFlags.Instance | BindingFlags.DeclaredOnly))
                Console.WriteLine("   " + m.MemberType + " " + m);
        }
        return 0;
    }
}
