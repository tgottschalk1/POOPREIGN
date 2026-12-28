using SoulsFormats;
using System.Numerics;

// Bind scenery only to a real animation bone; a Mesh-only node has no valid skin palette entry.
static class ArenaScenery
{
    public static int Report(string path)
    {
        var f=Program.LoadFlver(path);
        foreach(var mat in f.Materials) {
            Console.WriteLine($"Material {mat.Name}: {mat.MTD}, GX={mat.GXIndex}");
            if(mat.GXIndex<0)continue;
            foreach(var item in f.GXLists[mat.GXIndex])
                Console.WriteLine($"GX {item.ID}/{item.Unk04} bytes={item.Data.Length}: "+string.Join(",",Enumerable.Range(0,item.Data.Length/4).Take(24).Select(i=>BitConverter.ToSingle(item.Data,i*4))));
        }
        return 0;
    }
    public static int Run(string path)
    {
        var f=FLVER2.Read(path);
        int index=f.Meshes.Select(m=>m.NodeIndex).Distinct().Single();
        var materialName=ArenaMaterial.Name(f.Nodes[index].Name)+".mtd";
        foreach(var mat in f.Materials)mat.MTD=materialName;
        // GX03/100 does not affect NR's modern glow shader in the live check.
        // Use the dedicated MATBIN's actual g_GlowScale instead.
        foreach(int gxIndex in f.Materials.Select(m=>m.GXIndex).Where(i=>i>=0).Distinct()) {
            var gx=f.GXLists[gxIndex];
            gx.RemoveAll(item=>item.ID=="GX03");
        }
        if(index>255) throw new InvalidDataException("Scenery root exceeds vertex bone index range");
        var node=f.Nodes[index];
        if(node.ParentIndex>=0 && f.Nodes[node.ParentIndex].FirstChildIndex==index) f.Nodes[node.ParentIndex].FirstChildIndex=node.NextSiblingIndex;
        if(node.PreviousSiblingIndex>=0)f.Nodes[node.PreviousSiblingIndex].NextSiblingIndex=node.NextSiblingIndex;
        if(node.NextSiblingIndex>=0)f.Nodes[node.NextSiblingIndex].PreviousSiblingIndex=node.PreviousSiblingIndex;
        node.ParentIndex=node.NextSiblingIndex=node.PreviousSiblingIndex=-1;
        node.Translation=node.Rotation=Vector3.Zero; node.Scale=Vector3.One;
        foreach(var list in new[]{f.Skeletons.BaseSkeleton,f.Skeletons.AllSkeletons})
            for(int i=0;i<list.Count;i++) { var n=f.Nodes[i]; list[i].ParentIndex=n.ParentIndex; list[i].FirstChildIndex=n.FirstChildIndex; list[i].NextSiblingIndex=n.NextSiblingIndex; list[i].PreviousSiblingIndex=n.PreviousSiblingIndex; }
        var master=f.Nodes[0];
        // The converter already supplies model-space vertices for NR's skin
        // palette. Applying the donor bind inverse again rotated the backdrop
        // by 90 degrees in the owner's live test. Keep the authored axes intact.
        foreach(var mesh in f.Meshes)
        {
            mesh.Dynamic=0;
            mesh.UseBoneWeights=false;
            var lo=new Vector3(float.MaxValue); var hi=new Vector3(float.MinValue);
            foreach(var v in mesh.Vertices)
            {
                v.NormalW=index;
                for(int k=0;k<4;k++) { v.BoneIndices[k]=index; v.BoneWeights[k]=0; }
                lo=Vector3.Min(lo,v.Position); hi=Vector3.Max(hi,v.Position);
            }
            mesh.BoundingBox=new FLVER2.Mesh.BoundingBoxes { Min=(hi-lo)*.5f,Max=Vector3.Zero,Unk=(hi+lo)*.5f };
        }
        // Donor body bounds cannot describe an arena-sized backdrop. Include the
        // entire geometry in bone culling bounds, including its depth behind the host.
        master.BoundingBoxMin=new Vector3(-90); master.BoundingBoxMax=new Vector3(90);
        node.BoundingBoxMin=new Vector3(-90); node.BoundingBoxMax=new Vector3(90);
        f.Header.BoundingBoxMin=new Vector3(-90); f.Header.BoundingBoxMax=new Vector3(90);
        f.Write(path);
        var check=FLVER2.Read(path);
        if(check.Materials.Any(m=>m.MTD!=materialName))throw new InvalidDataException("Arena material binding readback failed");
        if(check.Nodes[index].ParentIndex!=-1)throw new InvalidDataException("Scenery root readback failed");
        if(check.Meshes.Any(m=>m.Dynamic!=0 || m.UseBoneWeights) ||
           check.Meshes.SelectMany(m=>m.Vertices).Any(v=>v.NormalW!=index))throw new InvalidDataException("Rigid scenery readback failed");
        Console.WriteLine($"Rigid unskinned scenery on identity mesh node {index}; donor animation cannot deform it");
        Console.WriteLine($"Arena-only material: {materialName}");
        return 0;
    }
}
