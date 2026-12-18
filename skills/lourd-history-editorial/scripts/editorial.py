import argparse, difflib, hashlib, json, math, re, subprocess
from pathlib import Path
from fractions import Fraction
SKILL=Path(__file__).resolve().parents[1]
ROOT=SKILL.parents[1]
def load(p): return json.loads(Path(p).read_text(encoding="utf-8-sig"))
def save(p,data):
    p=Path(p); p.parent.mkdir(parents=True,exist_ok=True)
    with p.open("x",encoding="utf-8") as f: json.dump(data,f,ensure_ascii=False,indent=2)
def sha(p):
    with open(p,"rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()
def dep(name): return load(ROOT/"config/dependencies.json")[name]
def source_path(plan,info):
    p=(Path(plan).resolve().parent/info["path"]).resolve()
    if not p.is_relative_to(ROOT): raise ValueError(f"Media outside studio: {p}")
    return p
def probe(p):
    r=subprocess.run([dep("FFprobe"),"-v","error","-show_streams","-show_format","-of","json",str(p)],check=True,capture_output=True,text=True)
    return json.loads(r.stdout)
def validate(plan,check_media=False):
    d=load(plan)
    if d.get("version")!=1 or type(d.get("fps")) is not int or d["fps"] not in (24,25,30,50,60): raise ValueError("Unsupported timebase")
    if (d.get("width"),d.get("height")) not in ((1920,1080),(3840,2160)): raise ValueError("Landscape output only")
    if d.get("review_blockers"): raise ValueError("Unresolved review blockers")
    if not d.get("edits"): raise ValueError("No edits")
    spans={}; probes={}
    for key,s in d["sources"].items():
        if not s.get("credit") or not s.get("rights"): raise ValueError(f"Missing rights/credit: {key}")
        p=source_path(plan,s)
        if check_media:
            if not p.is_file(): raise ValueError(f"Missing media: {p}")
            if s.get("sha256") and s["sha256"]!=sha(p): raise ValueError(f"Hash mismatch: {key}")
            probes[key]=probe(p)
    for e in d["edits"]:
        if e["source"] not in d["sources"] or e["kind"] not in ("video","audio"): raise ValueError("Bad source/kind")
        if any(type(e[k]) is not int for k in ("track","in","out","at")): raise ValueError("Integer frames required")
        if not 1<=e["track"]<=(5 if e["kind"]=="video" else 4) or min(e["in"],e["at"])<0 or e["out"]<=e["in"] or not e.get("reason"): raise ValueError(f"Invalid edit: {e}")
        a,b=e["at"],e["at"]+e["out"]-e["in"]; key=(e["kind"],e["track"])
        if any(a<y and b>x for x,y in spans.get(key,[])): raise ValueError(f"Track overlap {key}")
        spans.setdefault(key,[]).append((a,b))
        if check_media:
            streams=probes[e["source"]]["streams"]
            st=next((s for s in streams if s["codec_type"]==e["kind"]),None)
            if st is None: raise ValueError(f"Missing stream: {e}")
            vs=next((s for s in streams if s["codec_type"]=="video"),None)
            if vs and (Fraction(vs["avg_frame_rate"])!=d["fps"] or Fraction(vs["r_frame_rate"])!=d["fps"]): raise ValueError("Conform media to timeline fps")
            frames=int(vs["nb_frames"]) if vs and str(vs.get("nb_frames","")).isdigit() else math.floor(float(st.get("duration",probes[e["source"]]["format"]["duration"]))*d["fps"]+1e-5)
            if e["out"]>frames: raise ValueError(f"Source range outside media: {e}")
    if d.get("purpose")=="animation_only":
        if ("audio",1) in spans: raise ValueError("Animation-only plans must not contain synthetic dialogue")
        if ("video",3) not in spans or ("audio",4) not in spans: raise ValueError("Animation-only requires animation on V3 and score on A4")
        v=sorted(spans[("video",3)])
        if v[0][0]!=0 or any(a[1]!=b[0] for a,b in zip(v,v[1:])) or sorted(spans[("audio",4)])!=[(0,v[-1][1])]: raise ValueError("Animation and score must cover the complete timeline")
    elif ("audio",1) not in spans: raise ValueError("No owner dialogue on A1")
    return d
def conform(a):
    src=Path(a.media).resolve(); out=Path(a.output).resolve()
    if not src.is_relative_to(ROOT) or not out.is_relative_to(ROOT) or out.exists(): raise ValueError("New output within studio required")
    out.parent.mkdir(parents=True,exist_ok=True)
    subprocess.run([dep("FFmpeg"),"-n","-i",str(src),"-map","0:v:0","-map","0:a:0?","-vf",f"fps={a.fps}","-c:v","libx264","-preset","fast","-crf","17","-c:a","aac","-b:a","256k","-ar","48000",str(out)],check=True)
def transcribe(a):
    from faster_whisper import WhisperModel
    model=Path(a.model)
    if not model.is_dir(): raise ValueError("Supply cached local multilingual model")
    media=Path(a.media).resolve()
    if not media.is_relative_to(ROOT): raise ValueError("Use local studio media")
    m=WhisperModel(str(model),device=a.device,compute_type="int8" if a.device=="cpu" else "int8_float16",local_files_only=True)
    import numpy as np
    pcm=subprocess.run([dep("FFmpeg"),"-v","error","-i",str(media),"-vn","-ac","1","-ar","16000","-f","f32le","pipe:1"],check=True,capture_output=True).stdout
    audio=np.frombuffer(pcm,dtype="<f4").copy()
    if not audio.size: raise ValueError("No audio samples")
    segments,info=m.transcribe(audio,word_timestamps=True,vad_filter=False,beam_size=5,condition_on_previous_text=False)
    rows=[{"start":s.start,"end":s.end,"text":s.text.strip(),"words":[{"start":w.start,"end":w.end,"text":w.word,"probability":w.probability} for w in (s.words or [])]} for s in segments]
    save(a.output,{"media":str(media),"sha256":sha(media),"language":info.language,"segments":rows})
def words(s): return re.findall(r"\w+",s.casefold(),flags=re.UNICODE)
def alignment(script,transcript):
    lines=[s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+",script) if s.strip()]
    segs=transcript["segments"]; out=[]
    for i,line in enumerate(lines):
        candidates=[]
        for j,s in enumerate(segs):
            for n in range(1,min(4,len(segs)-j)+1):
                block=segs[j:j+n]; phrase=" ".join(x["text"] for x in block)
                score=difflib.SequenceMatcher(None,words(line),words(phrase),autojunk=False).ratio()
                if score>=.25: candidates.append({"start":s["start"],"end":block[-1]["end"],"text":phrase,"lexical_score":round(score,3)})
        candidates.sort(key=lambda x:-x["lexical_score"])
        out.append({"line":i+1,"intent":line,"candidates":candidates[:5],"status":"editor_review_required"})
    return {"media":transcript.get("media"),"script_lines":out,"unmatched_recording_retained_for_review":True}
def scene(a):
    cfg=load(a.config)
    if cfg["mode"] not in {"puppet","comic","document","parallax","diagram","typography","screen","chart"}: raise ValueError("Unknown mode")
    if not 0<float(cfg["duration"])<=120 or not cfg.get("title"): raise ValueError("Invalid scene")
    if cfg["mode"] in {"puppet","comic","document","parallax","screen"} and not cfg.get("image"): raise ValueError("Real image required")
    if cfg["mode"] in {"document","screen"} and not cfg.get("credit"): raise ValueError("Source required")
    p=Path(a.output).resolve()
    if not p.is_relative_to(ROOT) or p.exists(): raise ValueError("New studio output required")
    for key in ("image","image2","background"):
        if cfg.get(key):
            q=(p.parent/cfg[key]).resolve()
            if Path(cfg[key]).is_absolute() or not q.is_relative_to(p.parent) or not q.is_file(): raise ValueError(f"Missing local asset: {key}")
    if cfg["mode"]=="chart" and (not cfg.get("values") or any(not isinstance(v.get("value"),(int,float)) or not math.isfinite(v["value"]) or v["value"]<0 for v in cfg["values"])): raise ValueError("Invalid chart values")
    payload=json.dumps(cfg,ensure_ascii=False).replace("<",r"\u003c")
    p.parent.mkdir(parents=True,exist_ok=True)
    with p.open("x",encoding="utf-8") as f: f.write((SKILL/"templates/scene.html").read_text(encoding="utf-8").replace("__SCENE_CONFIG__",payload))
def main():
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest="cmd",required=True)
    for cmd,opts in {"conform":["media","output","fps"],"transcribe":["media","model","output"],"align":["script","transcript","output"],"scene":["config","output"],"validate":["plan"]}.items():
        sp=sub.add_parser(cmd)
        for opt in opts: sp.add_argument("--"+opt,required=True,type=int if opt=="fps" else str)
        if cmd=="transcribe": sp.add_argument("--device",choices=["cpu","cuda"],default="cpu")
        if cmd=="validate": sp.add_argument("--probe",action="store_true")
    a=p.parse_args()
    if a.cmd=="align": save(a.output,alignment(Path(a.script).read_text(encoding="utf-8-sig"),load(a.transcript)))
    elif a.cmd=="validate": print("VALID",len(validate(a.plan,a.probe)["edits"]))
    else: globals()[a.cmd](a)
if __name__=="__main__": main()