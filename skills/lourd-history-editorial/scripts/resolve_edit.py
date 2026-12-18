"""Native Resolve Studio assembly; fresh projects only."""
import argparse, os, sys, time
from pathlib import Path
from editorial import ROOT, validate, source_path
def connect():
    if os.environ.get("RESOLVE_SCRIPT_API") and os.environ.get("RESOLVE_SCRIPT_LIB"):
        api = Path(os.environ["RESOLVE_SCRIPT_API"])
        lib = Path(os.environ["RESOLVE_SCRIPT_LIB"])
    elif sys.platform == "win32":
        api = Path(os.environ["PROGRAMDATA"]) / "Blackmagic Design/DaVinci Resolve/Support/Developer/Scripting"
        lib = Path(os.environ["ProgramFiles"]) / "Blackmagic Design/DaVinci Resolve/fusionscript.dll"
    elif sys.platform == "darwin":
        api = Path("/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting")
        lib = Path("/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Libraries/Fusion/fusionscript.so")
    else:
        api = Path("/opt/resolve/Developer/Scripting")
        lib = Path("/opt/resolve/libs/Fusion/fusionscript.so")
    os.environ["RESOLVE_SCRIPT_API"] = str(api)
    os.environ["RESOLVE_SCRIPT_LIB"] = str(lib)
    sys.path.insert(0, str(api / "Modules"))
    import DaVinciResolveScript as d
    r = d.scriptapp("Resolve")
    if not r: raise RuntimeError("Resolve API unavailable. Open Resolve Studio, enable Local scripting, verify startup.")
    return r
def need(v,label):
    if not v: raise RuntimeError(label)
    return v
def build(r,a):
    d=validate(a.plan,True); pm=need(r.GetProjectManager(),"No project manager")
    export=Path(a.export).resolve()
    if not export.is_relative_to(ROOT) or export.exists(): raise ValueError("New DRP inside workspace required")
    export.parent.mkdir(parents=True,exist_ok=True)
    if a.project_name in (pm.GetProjectListInCurrentFolder() or []): raise ValueError("Existing project refused")
    prev=pm.GetCurrentProject(); prev_name=prev.GetName() if prev else None
    p=need(pm.CreateProject(a.project_name),"Cannot create isolated project")
    try:
        for k,v in {"timelineFrameRate":str(d["fps"]),"timelinePlaybackFrameRate":str(d["fps"]),"timelineResolutionWidth":str(d["width"]),"timelineResolutionHeight":str(d["height"])}.items():
            ok=p.SetSetting(k,v)
            actual=p.GetSetting(k)
            if actual is not None and str(actual).strip() and float(actual)==float(v): pass
            elif k=="timelinePlaybackFrameRate":
                print("PLAYBACK_RATE_READ_ONLY",actual,flush=True)
            else: raise RuntimeError(f"Setting {k}: requested {v}, got {actual}, setter={ok}")
        pool=need(p.GetMediaPool(),"No media pool"); items={}
        for key,s in d["sources"].items():
            imported=pool.ImportMedia([str(source_path(a.plan,s))])
            items[key]=need(imported,f"Import failed: {key}")[0]
        t=need(pool.CreateEmptyTimeline("Editorial Review"),"Timeline failed")
        need(p.SetCurrentTimeline(t),"SetCurrentTimeline failed")
        names={"video":["A-roll","B-roll","Animation","Fusion","Titles"],"audio":["Dialogue","Source audio","SFX","Music"]}
        for kind,labels in names.items():
            count=max([e["track"] for e in d["edits"] if e["kind"]==kind]+[1])
            while t.GetTrackCount(kind)<count:
                need(t.AddTrack(kind,"stereo") if kind=="audio" else t.AddTrack(kind),f"Add {kind} track failed")
            for i in range(1,count+1): need(t.SetTrackName(kind,i,labels[i-1]),"Track rename failed")
        rate=t.GetSetting("timelineFrameRate") or p.GetSetting("timelineFrameRate")
        if float(rate)!=d["fps"]: raise RuntimeError(f"Timeline rate mismatch: {rate}")
        print("TIMELINE_RATE",rate,flush=True)
        start=int(t.GetStartFrame())
        for e in sorted(d["edits"],key=lambda x:(x["at"],x["kind"],x["track"])):
            spec={"mediaPoolItem":items[e["source"]],"startFrame":e["in"],"endFrame":e["out"],"mediaType":1 if e["kind"]=="video" else 2,"trackIndex":e["track"],"recordFrame":start+e["at"]}
            clips=need(pool.AppendToTimeline([spec]),f"Append failed: {e}")
            clip=clips[0]; expected=e["out"]-e["in"]
            actual=(int(clip.GetStart()),int(clip.GetDuration()))
            if actual!=(start+e["at"],expected): raise RuntimeError(f"Unexpected placement {actual}; wanted {(start+e['at'],expected)}. Do not deliver.")
            print("PLACED",e["kind"],e["track"],actual,flush=True)
        for kind in names:
            for track in range(1,t.GetTrackCount(kind)+1):
                clips=t.GetItemListInTrack(kind,track) or []
                expected=sorted((start+e["at"],e["out"]-e["in"]) for e in d["edits"] if e["kind"]==kind and e["track"]==track)
                actual=sorted((int(c.GetStart()),int(c.GetDuration())) for c in clips)
                if expected!=actual: raise RuntimeError(f"Track audit failed: {kind}/{track}: {actual} != {expected}")
        need(pm.SaveProject(),"Save failed")
        need(pm.ExportProject(a.project_name,str(export)),"DRP export failed")
        if not export.is_file() or not export.stat().st_size: raise RuntimeError("Missing DRP")
        print("DRP",export,flush=True)
        if a.render_dir:
            dest=Path(a.render_dir).resolve()
            if not dest.is_relative_to(ROOT): raise ValueError("Render within studio")
            dest.mkdir(parents=True,exist_ok=True); output=dest/"editorial-review.mp4"
            if output.exists(): raise ValueError("Existing render refused")
            need(p.SetCurrentRenderFormatAndCodec("mp4","H264"),"H264 unavailable")
            need(p.SetRenderSettings({"TargetDir":str(dest),"CustomName":"editorial-review","ExportVideo":True,"ExportAudio":True,"SelectAllFrames":True}),"Render settings failed")
            job=need(p.AddRenderJob(),"Render job failed"); need(p.StartRendering(job),"Render start failed")
            deadline=time.monotonic()+180
            while p.IsRenderingInProgress() and time.monotonic()<deadline: time.sleep(2)
            if p.IsRenderingInProgress(): p.StopRendering(); raise RuntimeError("Render timeout")
            status=p.GetRenderJobStatus(job); print("RENDER_STATUS",status,flush=True)
            if str(status.get("JobStatus","")).lower() not in {"complete","completed"} or not output.is_file() or not output.stat().st_size: raise RuntimeError("Render not verified")
            print("RENDER",output,flush=True)
    finally:
        if prev_name and prev_name!=a.project_name: pm.LoadProject(prev_name)
def main():
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest="cmd",required=True); sub.add_parser("probe")
    b=sub.add_parser("build"); b.add_argument("--plan",required=True); b.add_argument("--project-name",required=True); b.add_argument("--export",required=True); b.add_argument("--render-dir")
    a=p.parse_args(); r=connect()
    if a.cmd=="probe": print("CONNECTED",r.GetProductName(),r.GetVersionString(),"FUSION",bool(r.Fusion()),"PROJECT_MANAGER",bool(r.GetProjectManager()))
    else: build(r,a)
if __name__=="__main__": main()