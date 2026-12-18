"""Rank reviewed footage candidates against narration. Local, deterministic; no visual model."""
import argparse,json,re,math
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parents[2]
STOP=set("a an the of in on for to with and or is are was were be by at from as it its this that ng mga ang sa ay na si ni noong at isang ito para".split())
def load(p):return json.loads(p.read_text(encoding="utf-8-sig"))
def local(p):
    q=(ROOT/p).resolve();q.relative_to(ROOT);return q
def tokens(s):return set(re.findall(r"[^\W_]+",str(s).casefold()))-STOP
def rank(index, reviews, query, limit=5):
    asset=index["asset"];meta=index["metadata"]
    terms=tokens(query);out=[]
    # No automated claim of visual understanding: candidate descriptions are observed by reviewer.
    for c in index["candidates"]:
        r=reviews.get(str(c["candidate"]),{})
        if r.get("status")!="approved" or not r.get("description") or not r.get("rights_checked"):continue
        if r.get("reject") or c.get("black_overlap",0)>.3:continue
        local_terms=tokens(r["description"])|tokens(" ".join(r.get("tags",[])))
        overlap=terms&local_terms
        if not overlap:continue
        contextual=tokens(" ".join(asset.get("subjects",[])))&terms
        score=3*len(overlap)/max(1,len(terms))+0.25*len(contextual)/max(1,len(terms))
        out.append({"asset_id":asset["id"],"candidate":c["candidate"],"start":c["start"],"end":c["end"],"score":round(score,4),"matched_terms":sorted(overlap),"description":r["description"],"editorial_context":r.get("context",""),"status":"candidate_for_editor_selection"})
    return sorted(out,key=lambda x:(-x["score"],x["candidate"]))[:limit]
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--index",required=True);p.add_argument("--reviews",required=True);p.add_argument("--query",required=True);p.add_argument("--limit",type=int,default=5);a=p.parse_args()
    if not 1<=a.limit<=20:raise ValueError("limit 1–20")
    print(json.dumps(rank(load(local(a.index)),load(local(a.reviews)),a.query,a.limit),ensure_ascii=True,indent=2))
if __name__=="__main__":main()
