import requests,os,re,time
B="/workspace/kumgang/sources/archive"
for l in open(f"{B}/img_targets.txt"):
    ts,u=l.split()[:2]
    fn=f"{B}/img/{ts}_"+re.sub(r'[^\w.\-]+','_',re.sub(r'^https?://(www\.)?twotwocom\.co\.kr(:80)?/','',u))[:150]
    if os.path.exists(fn): continue
    for a in range(3):
        try:
            x=requests.get(f"https://web.archive.org/web/{ts}id_/{u}",timeout=90)
            if x.status_code==200: open(fn,"wb").write(x.content); print("OK",len(x.content),u,flush=True); break
            print("HTTP",x.status_code,u,flush=True); time.sleep(15)
        except Exception as e: print("ERR",e,flush=True); time.sleep(10)
    time.sleep(1)
print("IMG_DONE")
