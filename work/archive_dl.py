import requests,os,re,time
B="/workspace/kumgang/sources/archive"
for l in open(f"{B}/dl_targets.txt"):
    ts,u,mt,st,ln=l.split()[:5]
    sub="dlphp" if "download.php" in u else "bin"
    fn=f"{B}/{sub}/{ts}_"+re.sub(r'[^\w.\-]+','_',re.sub(r'^https?://(www\.)?twotwocom\.co\.kr(:80)?/','',u))[:150]
    if os.path.exists(fn): continue
    for a in range(4):
        try:
            x=requests.get(f"https://web.archive.org/web/{ts}id_/{u}",timeout=120)
            if x.status_code==200:
                open(fn,"wb").write(x.content); print("OK",len(x.content),x.headers.get("content-type"),x.headers.get("content-disposition"),u,flush=True); break
            print("HTTP",x.status_code,u,flush=True); time.sleep(15*(a+1))
        except Exception as e: print("ERR",e,u,flush=True); time.sleep(10)
    time.sleep(1)
print("DL_DONE")
