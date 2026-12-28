using System.Text.Json;
using SoulsFormats;

// Append original reviewed Sekiro event96 timings/attachment flags to an existing native TAE.
static class NrFxEvents
{
    static bool SamePayload(byte[] left, byte[] right)
    {
        int common=Math.Min(left.Length,right.Length);
        return Math.Abs(left.Length-right.Length)<16 && left.AsSpan(0,common).SequenceEqual(right.AsSpan(0,common))
            && left.AsSpan(common).IndexOfAnyExcept((byte)0)<0 && right.AsSpan(common).IndexOfAnyExcept((byte)0)<0;
    }
    public static int Run(string source, string nativeTemplate, string config, string destination, string report)
    {
        var src=TaeDump.Load(source);var sample=TaeDump.Load(nativeTemplate).Animations.SelectMany(a=>a.Events).First(e=>e.Type==96);
        var shape=sample.GetParameterBytes(false);
        if(shape.Length<24)throw new InvalidDataException("Native event96 payload is too short");
        using var doc=JsonDocument.Parse(File.ReadAllText(config));
        var map=doc.RootElement.GetProperty("effects");
        // Writer aligns event payloads; normalize the baseline through the same
        // serializer so alignment padding is not mistaken for changed parameters.
        var dst=TAE.Read(TaeDump.Load(destination).Write());
        int removed=0;
        if(doc.RootElement.TryGetProperty("replace_effect_ranges",out var ranges))
        foreach(var range in ranges.EnumerateArray()) {
            int lo=range[0].GetInt32(),hi=range[1].GetInt32();
            if(!((lo>=860000000 && hi<=860400000) || (lo>=865000000 && hi<=865400000)) || hi-lo!=20000)
                throw new InvalidDataException("Replacement must name one Sekiro roster effect block");
            foreach(var a in dst.Animations)
                removed+=a.Events.RemoveAll(e=>e.Type==96 && e.GetParameterBytes(false).Length>=4 &&
                    BitConverter.ToInt32(e.GetParameterBytes(false),0)>=lo && BitConverter.ToInt32(e.GetParameterBytes(false),0)<hi);
        }
        int count=0,unmapped=0;var originals=dst.Animations.ToDictionary(a=>a.ID,a=>a.Events.ToArray());
        foreach(var animation in src.Animations)
        {
            var target=dst.Animations.FirstOrDefault(a=>a.ID==animation.ID);
            if(target==null)continue;
            TAE.EventGroup? group=null;
            foreach(var e in animation.Events.Where(e=>e.Type==96))
            {
                var raw=e.GetParameterBytes(false);
                // Sekiro / NR: 24 payload bytes (FFX, dummy, slot, 4 flags, state info...). DARK SOULS III has the first 16
                // only (no state info): the rest keeps the native template event's values.
                if(raw.Length<16)throw new InvalidDataException("Malformed source event96");
                int id=BitConverter.ToInt32(raw,0);
                if(!map.TryGetProperty(id.ToString(),out var mapped)){unmapped++;continue;}
                byte[] payload=shape.ToArray();Array.Copy(raw,payload,Math.Min(24,raw.Length));BitConverter.GetBytes(mapped.GetInt32()).CopyTo(payload,0);
                // One effect can spawn simultaneously on different attachment dummies.
                // Only identical timings AND the complete adapted payload are duplicates.
                // Re-running must not stack events: compare against the events that existed before this run only, so
                // a source TAE's own identical duplicates (DS3 Pontiff 3026, Midir 3012) are kept.
                if(originals[animation.ID].Any(old=>old.Type==96 && old.StartTime==e.StartTime && old.EndTime==e.EndTime && old.GetParameterBytes(false).AsSpan().SequenceEqual(payload)))
                    throw new InvalidDataException($"Refusing duplicate imported FXR event in animation {animation.ID}");
                group??=new TAE.EventGroup(sample.Group?.GroupType??96);
                target.Events.Add(new TAE.Event(e.StartTime,e.EndTime,96,sample.Unk04,payload,false){Group=group});count++;
            }
            if(group!=null)target.EventGroups.Add(group);
        }
        byte[] taeBytes=dst.Write();var check=TAE.Read(taeBytes);
        foreach(var animation in check.Animations)
        {
            var old=originals[animation.ID];
            if(animation.Events.Count<old.Length)throw new InvalidDataException("Existing TAE events removed");
            // TAE serialization sorts by start time. Preserve multiplicity as well
            // as exact event bytes without assuming append order survives writing.
            var remaining=animation.Events.ToList();
            foreach(var original in old)
            {
                int index=remaining.FindIndex(e=>e.Type==original.Type && e.Unk04==original.Unk04 && e.StartTime==original.StartTime && e.EndTime==original.EndTime && SamePayload(e.GetParameterBytes(false),original.GetParameterBytes(false)));
                if(index<0)throw new InvalidDataException($"Existing attack/reaction event changed in animation {animation.ID}: type {original.Type} {original.StartTime:R}..{original.EndTime:R} unk {original.Unk04}, bytes {Convert.ToHexString(original.GetParameterBytes(false))}; candidates {string.Join("; ", remaining.Where(e=>e.Type==original.Type).Select(e=>$"{e.StartTime:R}..{e.EndTime:R} unk {e.Unk04} {Convert.ToHexString(e.GetParameterBytes(false))}"))}");
                remaining.RemoveAt(index);
            }
        }
        var binder=BND4.Read(DCX.Decompress(File.ReadAllBytes(destination),out DCX.Type compression).ToArray());
        binder.Files.First(f=>f.ID==5000000).Bytes=taeBytes;
        File.WriteAllBytes(destination,DCX.Compress(binder.Write(),compression).ToArray());
        File.WriteAllText(report,JsonSerializer.Serialize(new {added=count,removed,unmapped,existing_events_preserved=true,
            limitations="Source/NR event96 fields match local schemas; actual attachment and rendering require gameplay."},new JsonSerializerOptions{WriteIndented=true}));
        Console.WriteLine($"Original FXR events added: {count}, existing attack/reaction events preserved");return 0;
    }
}
