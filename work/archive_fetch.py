# Fetch Wayback Machine snapshots (raw id_ mode) of every 200 capture of twotwocom.co.kr (html/text/binaries; skip images/css/js/swf)
import requests, os, re, time, json, concurrent.futures as cf, hashlib
OUT="/workspace/kumgang/sources/archive/snap"; os.makedirs(OUT,exist_ok=True)
rows=[l.split() for l in open("/workspace/kumgang/sources/archive/cdx.txt") if l.strip()]
rows=[r for r in rows if len(r)>=4 and r[3]=="200" and r[2] in ("text/html","text/plain","application/octet-stream","application/pdf","application/zip","application/x-hwp")]
def prio(r):
    u=r[1]
    if r[2]!="text/html": return 0
    if "wr_id" not in u and "bbs" not in u: return 1
    if re.search(r"bo_table=(down|data|qna|notice|kumgang|faq)",u): return 2
    return 3
rows.sort(key=prio)
def name(ts,u):
    s=re.sub(r'^https?://(www\.)?twotwocom\.co\.kr(:80)?/','',u); s=re.sub(r'[^\w.\-]+','_',s)[:150] or "index"
    return f"{ts}_{s}"
def fetch(r):
    ts,u,mt=r[0],r[1],r[2]; fn=os.path.join(OUT,name(ts,u))
    if os.path.exists(fn): return (u,"exists")
    for a in range(4):
        try:
            x=requests.get(f"https://web.archive.org/web/{ts}id_/{u}",timeout=90)
            if x.status_code==200: open(fn,"wb").write(x.content); return (u,len(x.content))
            if x.status_code in (429,503): time.sleep(20*(a+1)); continue
            return (u,x.status_code)
        except Exception as e: time.sleep(10)
    return (u,"fail")
res={}
with cf.ThreadPoolExecutor(6) as ex:
    for i,(u,s) in enumerate(ex.map(fetch,rows)):
        res[u]=s
        if i%50==0: print(i,len(rows),u,s,flush=True)
json.dump(res,open("/workspace/kumgang/sources/archive/fetch_result.json","w"),ensure_ascii=False,indent=0)
print("ARCHIVE_DONE",len(res))
