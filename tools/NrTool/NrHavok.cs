// Nightreign's Havok 2018.1 types vs HKLib's (ELDEN RING) registry: only CustomManualSelectorGenerator differs - NR
// added `hkBool isBasePoseAnim` at +198 (former padding, same 280-byte size), so its type hash changed
// (ER 3571293576 -> NR 624531992; found with tools/convert/hk_type_diff.py). Without this, HKLib refuses the hash and,
// once the hash is accepted, its zero-padding check fails on graphs that set the flag.
// Fix (in memory only, Smithbox's files untouched): give the registry type NR's hash + the extra member, and register
// a reflector for CustomManualSelectorGenerator that delegates to HKLib's generated one and stores isBasePoseAnim in
// a side table (HKLib's C# class has no field for it). Read and write then match NR's layout and type section.
using System.Runtime.CompilerServices;
using HKLib.hk2018;
using HKLib.Reflection.hk2018;
using HKLib.Serialization.hk2018.Binary;

static class NrHavok
{
    public const uint NrCmsgHash = 624531992;
    static bool _patched;
    static readonly ConditionalWeakTable<CustomManualSelectorGenerator, StrongBox<bool>> BasePose = new();

    public static bool IsBasePoseAnim(CustomManualSelectorGenerator g) => BasePose.TryGetValue(g, out var b) && b.Value;
    public static void SetBasePoseAnim(CustomManualSelectorGenerator g, bool v) => BasePose.AddOrUpdate(g, new StrongBox<bool>(v));

    public static HavokBinarySerializer Serializer()
    {
        if (!_patched)
        {
            var t = HavokTypeRegistry.Instance.GetType("CustomManualSelectorGenerator")!;
            typeof(HavokType).GetProperty("Hash")!.SetValue(t, (uint?)NrCmsgHash);
            var fields = t.Fields.ToList();
            if (!fields.Any(f => f.Name == "isBasePoseAnim"))
            {
                var m = fields.First(f => f.Name == "enableTae") with { Name = "isBasePoseAnim", Offset = 198 };  // hkBool like enableTae
                fields.Insert(fields.FindIndex(f => f.Name == "rideSync") + 1, m);
                typeof(HavokType).GetProperty("Fields")!.SetValue(t, (IReadOnlyList<HavokType.Member>)fields);
            }
            HavokData.ReflectorCache[typeof(CustomManualSelectorGenerator)] = typeof(NrCmsgData);
            _patched = true;
        }
        return new HavokBinarySerializer();
    }

    internal class NrCmsgData : HavokData<CustomManualSelectorGenerator>
    {
        readonly CustomManualSelectorGeneratorData _inner;

        public NrCmsgData(HavokType type, CustomManualSelectorGenerator instance) : base(type, instance)
            => _inner = new CustomManualSelectorGeneratorData(type, instance);

        public override bool TryGetField<TGet>(string fieldName, [System.Diagnostics.CodeAnalysis.MaybeNull] out TGet value)
        {
            if (fieldName is "isBasePoseAnim" or "m_isBasePoseAnim")
            {
                if (IsBasePoseAnim(instance) is TGet v) { value = v; return true; }
                value = default!;
                return false;
            }
            return _inner.TryGetField(fieldName, out value);
        }

        public override bool TrySetField<TSet>(string fieldName, TSet value)
        {
            if (fieldName is "isBasePoseAnim" or "m_isBasePoseAnim")
            {
                if (value is not bool b) return false;
                SetBasePoseAnim(instance, b);
                return true;
            }
            return _inner.TrySetField(fieldName, value);
        }
    }
}
