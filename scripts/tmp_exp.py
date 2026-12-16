import sys,glob,re,os,time
sys.path.insert(0,'scripts')
import check_audio as ca, numpy as np, subprocess
from faster_whisper import WhisperModel
ca._model=WhisperModel('large-v3-turbo',device='cpu',compute_type='int8')
def go(lab,p,text):
    t0=time.time();heard=ca.spoken(ca.transcribe_full(p));S=[q for q in re.split(r'(?<=[.?!])\s+',text.strip()) if ca.hangul(q)]
    print('##',lab,round(time.time()-t0),'s')
    for s in S:
        sc,w,d=ca.best_match(s,heard)
        if sc<1: print('  T',round(sc,2),s,'|',', '.join(d))
    for w,m,lo,a,b,h in ca.sound_words(p,text):
        hh=ca.hangul(h)
        if len(hh)>len(w): print('  C+',f'{a:.1f}',w,'→',h,round(m,1))
T=dict((t['anchor'],t['text']) for t,_ in ca.stories('2026-12-17'))['clinic-ai']
go('OLD',glob.glob('assets/audio/*2a639038*')[0],T); go('NEW',glob.glob('assets/audio/*f7c657a3*')[0],T)
for d in ['2026-12-17','2026-12-16','2026-12-15','2026-12-14','2026-12-13','2026-12-12','2026-12-11']:
    for t,src in ca.stories(d):
        if src and '2a639038' not in src: go(d+' '+t['anchor'],src,t['text'])
