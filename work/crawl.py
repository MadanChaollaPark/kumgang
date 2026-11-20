# Fetches public twotwocom.co.kr pages via the r.jina.ai public reader (box egress cannot reach the site directly: TLS EOF / HTTP 500)
import requests, re, os, time, json
B="https://www.twotwocom.co.kr"; OUT="/workspace/kumgang/sources"
S=requests.Session()
idx=[]; seen=set()
def get(url,path):
    url=url.replace("&ckattempt=1","").replace("?ckattempt=1","")
    if url in seen: return None
    seen.add(url)
    for a in range(3):
        try:
            r=S.get("https://r.jina.ai/"+url,timeout=120)
            if r.status_code==429: time.sleep(30); continue
            break
        except Exception as e:
            r=None; err=str(e); time.sleep(10)
    if r is None: idx.append(dict(url=url,status="ERR "+err)); return None
    os.makedirs(os.path.dirname(path),exist_ok=True)
    open(path,"w").write(r.text)
    idx.append(dict(url=url,file=os.path.relpath(path,OUT),status=r.status_code,len=len(r.text),fetched=time.strftime("%Y-%m-%d %H:%M KST"),via="r.jina.ai"))
    json.dump(idx,open(f"{OUT}/crawl_index.json","w"),ensure_ascii=False,indent=1)
    print(r.status_code,len(r.text),url,flush=True)
    time.sleep(3); return r.text
pages=["","document/sub1_1","document/sub1_2","document/sub1_3","document/sub2_1","document/sub2_2","document/sub2_3","document/sub2_4","document/sub3_4","document/provision","document/privacy","bbs/register.php","bbs/login.php","bbs/write.php?bo_table=consult"]
for p in pages: get(f"{B}/{p}",f"{OUT}/site/{(p or 'index').replace('/','_').replace('?','_')}.md")
get("https://737.co.kr/",f"{OUT}/site/737.md")
boards=["kumgang","product","data1","data2","notice","qna","homepage1","homepage2","consult"]
for bo in boards:
    for page in range(1,40):
        u=f"{B}/bbs/board.php?bo_table={bo}&page={page}"
        t=get(u,f"{OUT}/boards/{bo}/list_p{page}.md")
        if t is None: break
        wrs=sorted(set(re.findall(rf"bo_table={bo}&(?:amp;)?wr_id=(\d+)",t)),key=int)
        new=[w for w in wrs if f"{B}/bbs/board.php?bo_table={bo}&wr_id={w}" not in seen]
        for w in new:
            pu=f"{B}/bbs/board.php?bo_table={bo}&wr_id={w}"
            pt=get(pu,f"{OUT}/boards/{bo}/post_{w}.md")
            if pt:
                for d in set(re.findall(r"\((https?://[^)\s]*download\.php[^)\s]*)\)",pt)):
                    idx.append(dict(url=d,status="DOWNLOAD_LINK",post=pu))
        if not new: break
json.dump(idx,open(f"{OUT}/crawl_index.json","w"),ensure_ascii=False,indent=1)
print("done",len(idx))
