import sys,json,time,wave
import numpy as np
from faster_whisper import WhisperModel
size=sys.argv[1]; files=sys.argv[2:]
m=WhisperModel(size,device='cpu',compute_type='int8',cpu_threads=4)
for f in files:
    out='/workspace/kumgang/work/transcripts/'+f.split('/')[-1].rsplit('.',1)[0]
    t=time.time()
    w=wave.open(f);a=np.frombuffer(w.readframes(w.getnframes()),dtype=np.int16).astype(np.float32)/32768.0
    segs,info=m.transcribe(a,language='ko',vad_filter=True,beam_size=5,condition_on_previous_text=False,no_speech_threshold=0.5,compression_ratio_threshold=2.0,initial_prompt='금강장사 사찰 신도관리 축원 가족 영가 일정관리 모듬관리 생일관리 신수보기 행사설정 행사접수 수입지출 기부금영수증 인등 연등 위패')
    rows=[]
    with open(out+'.txt','w') as fo:
        for s in segs:
            mm=int(s.start//60); ss=s.start%60
            line=f"[{mm:02d}:{ss:05.2f}] {s.text.strip()}"
            fo.write(line+'\n'); fo.flush(); rows.append((s.start,s.end,s.text))
    json.dump(rows,open(out+'.json','w'),ensure_ascii=False)
    print(f,'done',time.time()-t,flush=True)
