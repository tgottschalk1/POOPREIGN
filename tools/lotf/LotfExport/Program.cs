using CUE4Parse.FileProvider; using CUE4Parse.UE4.Versions; using CUE4Parse.MappingsProvider.Usmap; using Newtonsoft.Json;
var root=@"C:\GameMashups\NightreignBossMashup\extracted\lotf";
var p=new DefaultFileProvider(@"C:\Program Files (x86)\Steam\steamapps\common\Lords of the Fallen\LOTF2\Content\Paks",SearchOption.TopDirectoryOnly,new VersionContainer(EGame.GAME_UE5_1));
p.MappingsContainer=new FileUsmapTypeMappingsProvider(Path.Combine(root,"lotf.usmap"));
p.Initialize(); p.Mount(); p.PostMount();
if(args[0]=="err"){ CUE4Parse.Globals.FatalObjectSerializationErrors=true; try{ var e0=p.LoadPackageObject(args[1]); Console.WriteLine(e0.GetType().Name+" ok"); }catch(Exception e){ Console.WriteLine(e.ToString()); } return; }
if(args[0]=="ls"){ foreach(var k in p.Files.Keys.Where(k=>System.Text.RegularExpressions.Regex.IsMatch(k,args[1],System.Text.RegularExpressions.RegexOptions.IgnoreCase)).OrderBy(k=>k)) Console.WriteLine(k); return; }
if(args[0]=="json"){ var rx=new System.Text.RegularExpressions.Regex(args[1],System.Text.RegularExpressions.RegexOptions.IgnoreCase); int ok=0,bad=0;
 foreach(var k in p.Files.Keys.Where(k=>k.EndsWith(".uasset")&&rx.IsMatch(k)).ToList()){ try{ var j=JsonConvert.SerializeObject(p.LoadPackage(k).GetExports(),Formatting.Indented); var o=Path.Combine(root,"json",k.Substring(k.IndexOf("Content/")+8).Replace(".uasset",".json")); Directory.CreateDirectory(Path.GetDirectoryName(o)!); File.WriteAllText(o,j); ok++; }catch(Exception e){ bad++; if(bad<6)Console.WriteLine(k+" ERR "+e.GetType().Name+" "+e.Message);} } Console.WriteLine($"ok {ok} bad {bad}"); }
if(args[0]=="char"){ // char <key> <mesh path;mesh path...> <animation regex>
 var dir=Path.Combine(root,"raw",args[1]); int n=0; foreach(var m in args[2].Split(';')) CharExport.Mesh(p,m,dir,n++==0?"mesh":"mesh"+n);
 if(args[3]!="-"){ var rx=new System.Text.RegularExpressions.Regex(args[3]); CharExport.Anims(p,p.Files.Keys.Where(k=>k.EndsWith(".uasset")&&rx.IsMatch(k)&&!k.Contains("Montage")).OrderBy(k=>k).ToList(),dir); } }

if(args[0]=="wem"){ // wem <file with media ids> <folder>: the media assets' own Wwise files
 int ok=0,bad=0; Directory.CreateDirectory(args[2]); foreach(var id in File.ReadAllLines(args[1]).Select(x=>x.Trim()).Where(x=>x.Length>0)){ try{
  var d=p.LoadPackage($"LOTF2/Content/Audio/Wwise/Media/{id}.uasset").GetExports().OfType<CUE4Parse.UE4.Assets.Exports.Wwise.UAkMediaAssetData>().First();
  byte[]? best=null; foreach(var c in d.DataChunks){ var b=c.Data.Data; if(b!=null&&(best==null||b.Length>best.Length)) best=b; }
  if(best==null) throw new Exception("no data"); File.WriteAllBytes(Path.Combine(args[2],id+".wem"),best); ok++; }catch(Exception e){ bad++; Console.WriteLine("bad "+id+" "+e.Message); } } Console.WriteLine($"wem ok {ok} bad {bad}"); }

if(args[0]=="names"){ // names <file regex> <text regex>: files (maps too) whose name table or raw bytes mention the text
 var rx=new System.Text.RegularExpressions.Regex(args[1],System.Text.RegularExpressions.RegexOptions.IgnoreCase); var tx=new System.Text.RegularExpressions.Regex(args[2]);
 foreach(var k in p.Files.Keys.Where(k=>rx.IsMatch(k)).OrderBy(k=>k).ToList()){ try{ var t=System.Text.Encoding.Latin1.GetString(p.SaveAsset(k)); var m=tx.Matches(t).Select(x=>x.Value).Distinct().OrderBy(x=>x).ToList(); if(m.Count>0) Console.WriteLine(k.Substring(k.LastIndexOf("Content/")+8)+": "+string.Join(" ",m)); }catch(Exception e){ Console.WriteLine("ERR "+k+" "+e.Message);} } }

if(args[0]=="refs"){ // refs <file regex> <text regex>: packages those files import
 var rx=new System.Text.RegularExpressions.Regex(args[1],System.Text.RegularExpressions.RegexOptions.IgnoreCase); var tx=new System.Text.RegularExpressions.Regex(args[2],System.Text.RegularExpressions.RegexOptions.IgnoreCase);
 foreach(var k in p.Files.Keys.Where(k=>rx.IsMatch(k)).OrderBy(k=>k).ToList()){ try{ if(p.LoadPackage(k) is CUE4Parse.UE4.Assets.IoPackage q) foreach(var i in q.ImportedPackages.Value) if(i!=null&&tx.IsMatch(i.Name)) Console.WriteLine(k.Substring(k.LastIndexOf("Content/")+8)+": "+i.Name); }catch(Exception e){ Console.WriteLine("ERR "+k+" "+e.Message);} } }
