"""Shared footage discovery, shot indexing and frame-accurate local extraction.
Register verified downloads via `python studio.py assets add`.
"""
import argparse, hashlib, html, json, math, re, subprocess
from pathlib import Path
from urllib.parse import urlencode, quote
from urllib.request import Request, urlopen
from fractions import Fraction

ROOT=Path(__file__).resolve().parents[2]
CFG=json.loads((ROOT/'config/dependencies.json').read_text(encoding='utf-8-sig'))
FF=CFG['FFmpeg']; PROBE=CFG['FFprobe']
UA='AnimationStudio-Footage/1.0 (documentary asset research)'
def clean(s):
    if isinstance(s,list): return '; '.join(clean(x) for x in s)
    return html.unescape(re.sub(r'<[^>]+>','',str(s or ''))).strip()
def get(url,params):
    req=Request(url+'?'+urlencode(params,doseq=True),headers={'User-Agent':UA,'Accept':'application/json'})
    with urlopen(req,timeout=15) as f:
        b=f.read(12*1024*1024+1)
        if len(b)>12*1024*1024:raise ValueError('Metadata response too large')
        return json.loads(b)
def commons(q,n):
    j=get('https://commons.wikimedia.org/w/api.php',dict(action='query',generator='search',gsrnamespace=6,gsrsearch='filetype:video '+q,gsrlimit=n,prop='imageinfo',iiprop='url|mime|size|extmetadata',format='json',formatversion=2))
    rows=[]
    for p in j.get('query',{}).get('pages',[]):
        for v in p.get('imageinfo',[])[:1]:
            if not v.get('mime','').startswith('video/'):continue
            m=v.get('extmetadata',{}); val=lambda k:clean(m.get(k,{}).get('value'))
            rows.append(dict(provider='commons',id=p.get('pageid'),title=p.get('title'),page=v.get('descriptionurl'),file_url=v.get('url'),mime=v.get('mime'),bytes=v.get('size'),width=v.get('width'),height=v.get('height'),duration=v.get('duration'),license=val('LicenseShortName'),license_url=val('LicenseUrl'),credit=val('Artist'),date=val('DateTimeOriginal'),description=val('ImageDescription'),rights_review='required'))
    return rows
def loc(q,n):
    j=get('https://www.loc.gov/film-and-videos/',{'q':q,'fo':'json','c':n})
    return [dict(provider='loc',id=x.get('id'),page=x.get('url') or x.get('id'),title=clean(x.get('title')),date=clean(x.get('date')),description=clean(x.get('description')),credit=clean(x.get('contributor')),rights_notice=clean(x.get('rights_advisory')),rights_review='required; inspect item and resource records',file_url=None) for x in j.get('results',[]) if not x.get('partof')==['web archive']]
def archive(q,n):
    j=get('https://archive.org/advancedsearch.php',{'q':'mediatype:movies AND ('+q+')','fl[]':['identifier','title','creator','date','description','licenseurl','rights'],'rows':n,'output':'json'})
    return [dict(provider='archive',id=x.get('identifier'),page='https://archive.org/details/'+quote(x['identifier'],safe=''),title=clean(x.get('title')),date=clean(x.get('date')),description=clean(x.get('description')),credit=clean(x.get('creator')),license_url=clean(x.get('licenseurl')),rights_notice=clean(x.get('rights')),file_url=None,rights_review='required; inspect item rights and available original files') for x in j.get('response',{}).get('docs',[]) if x.get('identifier')]
def nasa(q,n):
    j=get('https://images-api.nasa.gov/search',{'q':q,'media_type':'video','page_size':n})
    rows=[]
    for x in j.get('collection',{}).get('items',[])[:n]:
        for d in x.get('data',[])[:1]:
            ident=d.get('nasa_id')
            if not ident:continue
            rows.append(dict(provider='nasa',id=ident,title=clean(d.get('title')),page='https://images.nasa.gov/details/'+quote(ident,safe=''),date=clean(d.get('date_created')),description=clean(d.get('description')),credit=clean(d.get('photographer') or d.get('center')),asset_manifest=x.get('href'),file_url=None,rights_review='required; verify NASA media usage and third-party rights on item'))
    return rows
def under(path):
    p=(ROOT/path).resolve();p.relative_to(ROOT);return p
def dump(path,data):
    p=under(path);p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('x',encoding='utf-8') as f:json.dump(data,f,ensure_ascii=False,indent=2)
def emit(data):print(json.dumps(data,ensure_ascii=True,indent=2))
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def source(id):
    rows=json.loads((ROOT/'assets/registry.json').read_text(encoding='utf-8-sig'))['assets']
    a=next((x for x in rows if x['id']==id and x.get('type')=='video'),None)
    if not a:raise ValueError('Registered video ID required')
    p=under(a['path'])
    if sha(p)!=a['sha256']:raise ValueError('Source hash mismatch')
    return a,p
def probe(p):
    d=json.loads(subprocess.check_output([PROBE,'-v','error','-show_streams','-show_format','-of','json',str(p)],text=True,timeout=30))
    v=next(s for s in d['streams'] if s['codec_type']=='video')
    dur=float(v.get('duration') or d['format']['duration'])
    if not math.isfinite(dur) or dur<=0:raise ValueError('Invalid video duration')
    return dict(duration=dur,width=v['width'],height=v['height'],fps=v.get('avg_frame_rate'),codec=v['codec_name'],audio=any(s['codec_type']=='audio' for s in d['streams']),frames=v.get('nb_frames'),sample_aspect_ratio=v.get('sample_aspect_ratio'))
def scan(args):
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    a,p=source(args.id);meta=probe(p);dur=meta['duration']
    if dur>1800:raise ValueError('Scan up to 30 minutes per registered source')
    out=under(args.output);out.mkdir(parents=True,exist_ok=False)
    # FFmpeg scene-score and black-frame detectors; candidate boundaries, not semantic understanding.
    r=subprocess.run([FF,'-hide_banner','-nostdin','-i',str(p),'-an','-vf',f"scale=480:-2,select='gt(scene,{args.threshold})',showinfo",'-f','null','NUL'],capture_output=True,text=True,timeout=180,check=True)
    cuts=[0.0]+[float(t) for t in re.findall(r'pts_time:([0-9.]+)',r.stderr) if .3<float(t)<dur-.3]+[dur]
    cuts=sorted(set(cuts)); merged=[0.]
    for t in cuts[1:-1]:
        if t-merged[-1]>=.5:merged.append(t)
    merged.append(dur)
    r=subprocess.run([FF,'-hide_banner','-nostdin','-i',str(p),'-an','-vf','scale=480:-2,blackdetect=d=0.2:pix_th=0.10','-f','null','NUL'],capture_output=True,text=True,timeout=180,check=True)
    black=[dict(start=float(x),end=float(y)) for x,y in re.findall(r'black_start:([0-9.]+) black_end:([0-9.]+)',r.stderr)]
    # Subdivide longer continuous shots for review; never claim these subdivisions are cuts.
    candidates=[]
    for i,(x,y) in enumerate(zip(merged,merged[1:])):
        count=max(1,math.ceil((y-x)/8))
        for j in range(count):
            lo=x+(y-x)*j/count;hi=x+(y-x)*(j+1)/count
            candidates.append(dict(shot=i+1,start=round(lo,3),end=round(hi,3),sample=round((lo+hi)/2,3),black_overlap=round(sum(max(0,min(hi,b['end'])-max(lo,b['start'])) for b in black),3),status='review_required'))
    if len(candidates)>240:raise ValueError('Too many candidate windows; increase scene threshold')
    font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',19)
    for page in range(0,len(candidates),24):
        subset=candidates[page:page+24];sheet=Image.new('RGB',(1280,math.ceil(len(subset)/4)*210),(22,25,27));d=ImageDraw.Draw(sheet)
        for j,c in enumerate(subset):
            k=page+j+1;c['candidate']=k;frame=out/f'frame-{k:03d}.jpg'
            subprocess.run([FF,'-v','error','-nostdin','-n','-ss',str(c['sample']),'-i',str(p),'-frames:v','1','-vf','scale=304:-2','-q:v','3',str(frame)],check=True,timeout=20)
            with Image.open(frame) as im:
                thumb=ImageOps.contain(im.convert('RGB'),(304,175));x=j%4*320;y=j//4*210;sheet.paste(thumb,(x+(320-thumb.width)//2,y))
            d.text((x+8,y+178),f"{k:03d}  {c['start']:.2f}–{c['end']:.2f}s",font=font,fill='white')
        sheet.save(out/f'contact-{page//24+1:02d}.jpg',quality=91)
    data=dict(asset=a,metadata=meta,detected_boundaries=merged,black_intervals=black,candidates=candidates,notes='Visual reviewer must identify logos, titles, actual subjects, dates and editorial relevance. Black detection is only a heuristic.')
    dump((out/'index.json').relative_to(ROOT),data);emit(dict(asset=a['id'],metadata=meta,shots=len(merged)-1,candidates=len(candidates),output=out.relative_to(ROOT).as_posix()))
def clip(args):
    a,p=source(args.id);meta=probe(p)
    if not 0<=args.start<args.end<=meta['duration']+.001:raise ValueError('Clip outside source')
    if args.end-args.start>120:raise ValueError('Clip limit 120 seconds')
    if not args.reason.strip():raise ValueError('Editorial purpose required')
    out=under(args.output)
    if out.suffix.lower()!='.mp4':raise ValueError('Output must be MP4')
    out.parent.mkdir(parents=True,exist_ok=True); side=out.with_suffix('.json')
    if out.exists() or side.exists():raise FileExistsError(out)
    # Preserve original cadence by default; optional timeline conform repeats/drops samples, never synthesizes motion.
    vf='scale=trunc(iw/2)*2:trunc(ih/2)*2'
    if args.fps:vf+=f',fps={args.fps},scale=1920:1080:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1'
    cmd=[FF,'-v','error','-nostdin','-n','-ss',str(args.start),'-i',str(p),'-t',str(args.end-args.start),'-map','0:v:0','-vf',vf,'-c:v','libx264','-preset','fast','-crf','17','-pix_fmt','yuv420p']
    if args.keep_audio:cmd+=['-map','0:a:0?','-c:a','aac','-ar','48000','-b:a','192k']
    else:cmd+=['-an']
    subprocess.run(cmd+[str(out)],check=True,timeout=180)
    info=probe(out); data=dict(source_asset=a,source_start=args.start,source_end=args.end,source_metadata=meta,output_metadata=info,output_path=out.relative_to(ROOT).as_posix(),sha256=sha(out),reason=args.reason,conform_fps=args.fps,rights_review='inherit source rights and verify publication jurisdiction',audio_retained=args.keep_audio)
    dump(side.relative_to(ROOT),data);emit(data)
def main():
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest='cmd',required=True)
    d=s.add_parser('discover');d.add_argument('query');d.add_argument('--provider',choices=['commons','loc','archive','nasa','all'],default='all');d.add_argument('--limit',type=int,default=8);d.add_argument('--output')
    a=s.add_parser('scan');a.add_argument('--id',required=True);a.add_argument('--output',required=True);a.add_argument('--threshold',type=float,default=.30)
    c=s.add_parser('clip');c.add_argument('--id',required=True);c.add_argument('--start',type=float,required=True);c.add_argument('--end',type=float,required=True);c.add_argument('--output',required=True);c.add_argument('--reason',required=True);c.add_argument('--fps',type=int,choices=[24,25,30,50,60]);c.add_argument('--keep-audio',action='store_true')
    a=p.parse_args()
    if a.cmd=='discover':
        if not 1<=a.limit<=20:raise ValueError('Limit 1–20 per provider')
        out=dict(query=a.query,results=[],errors={})
        for name,fn in [('commons',commons),('loc',loc),('archive',archive),('nasa',nasa)]:
            if a.provider not in ('all',name):continue
            try:out['results'].extend(fn(a.query,a.limit))
            except Exception as e:out['errors'][name]=str(e)
        if a.output:dump(a.output,out)
        emit(out)
        if not out['results'] and out['errors']:raise SystemExit(1)
    elif a.cmd=='scan':
        if not .05<=a.threshold<=.95:raise ValueError('Threshold .05–.95')
        scan(a)
    else:clip(a)
if __name__=='__main__':main()
