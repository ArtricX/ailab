import sys,subprocess,glob,json,re
sys.path.insert(0,'scripts')
import check_audio as ca, numpy as np, torch, torchaudio
txt=[t for t,_ in ca.stories('2026-12-17')][2]['text']
files={'old':glob.glob('assets/audio/*2a639038*')[0],'new':glob.glob('assets/audio/*f7c657a3*')[0]}
def load(p,a,b):
    raw=subprocess.run(['ffmpeg','-v','error','-ss',str(a),'-t',str(b-a),'-i',p,'-ac','1','-ar','16000','-f','s16le','-'],capture_output=True,check=True).stdout
    return np.frombuffer(raw,np.int16).astype(np.float32)/32768
from transformers import AutoProcessor,Wav2Vec2ForCTC,Wav2Vec2FeatureExtractor
from huggingface_hub import hf_hub_download
vp=json.load(open(hf_hub_download('facebook/wav2vec2-lv-60-espeak-cv-ft','vocab.json')));inv={v:k for k,v in vp.items()}
fe=Wav2Vec2FeatureExtractor.from_pretrained('facebook/wav2vec2-lv-60-espeak-cv-ft');pm=Wav2Vec2ForCTC.from_pretrained('facebook/wav2vec2-lv-60-espeak-cv-ft').eval()
from faster_whisper import WhisperModel
wm={n:WhisperModel(n,device='cpu',compute_type='int8') for n in ('small','large-v3-turbo')}
for n,p in files.items():
    ws=ca.sound_words(p,txt)
    print('=====',n)
    i=[k for k,w in enumerate(ws) if w[0]=='서비스도'][0]
    for w in ws[i-5:i+3]: print(w)
    a=ws[i-1][3]; b=ws[i+2][4]
    for x0,x1,l in((ws[i][3]-.15,ws[i][4]+.15,'word'),(a,b,'ctx')):
        x=load(p,x0,x1)
        with torch.no_grad(): ids=pm(fe(x,sampling_rate=16000,return_tensors='pt').input_values).logits[0].argmax(-1).tolist()
        print(l,'IPA',''.join('' if inv[t]=='<pad>' else inv[t]+' ' for k,t in enumerate(ids) if k==0 or ids[k-1]!=t))
        for mn,m in wm.items():
            s,_=m.transcribe(np.pad(x,8000),language='ko',beam_size=5,condition_on_previous_text=False,word_timestamps=True)
            print(l,mn,[(w.word,round(w.probability,2)) for q in s for w in q.words])
    proc,model=ca._sound; V=proc.tokenizer.get_vocab(); x=load(p,ws[i][3]-.1,ws[i][4]+.1)
    with torch.no_grad(): lp=torch.log_softmax(model(proc(x,sampling_rate=16000,return_tensors='pt').input_values).logits,-1)
    for c in('서비스도','서빌소스도','서비소스도','서비스'):
        t=torch.tensor([[V[q] for q in c]]); print(c,-float(torch.nn.functional.ctc_loss(lp.transpose(0,1),t,[lp.shape[1]],[t.shape[1]],blank=proc.tokenizer.pad_token_id,reduction='sum')))
    for mn,m in wm.items():
        s,_=m.transcribe(load(p,0,999),language='ko',beam_size=5,condition_on_previous_text=False,word_timestamps=True)
        W=[(w.word.strip(),round(w.probability,2),round(w.start,1),round(w.end-w.start,2)) for q in s for w in q.words]
        print(mn,'낮은 낱말',[w for w in W if w[1]<.6]); print([w for w in W if '서' in w[0]])
