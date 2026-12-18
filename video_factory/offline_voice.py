"""Offline Korean narration for short and long video candidates. No publishing.
Requires local licensed model assets. Never downloads models or calls paid APIs.
"""
import argparse, hashlib, json, math, os, subprocess, tempfile, wave
from array import array
from pathlib import Path

MODEL_ID = 'supertone-oss-archive/supertonic-3'
MODEL_REVISION = 'aafc6e32416a594460b32413efc49d7fe4ce6d46'
SDK_REVISION = 'df0f9686dac7fbbde391b759e2ee5286a3737622'
RATE = 24000
MAX_SPEED = 1.15

def cues(data):
    rows = data.get('scenes') if isinstance(data, dict) else data
    if not isinstance(rows, list) or not rows: raise ValueError('Missing scenes')
    if isinstance(data, dict) and data.get('publication_enabled', False) is not False:
        raise ValueError('Publication disabled only')
    result = []
    for s in rows:
        sec = float(s.get('seconds',s.get('sec',0)))
        parts = s.get('caps',[s.get('cap',s.get('text'))])
        if not isinstance(parts,list) or not parts or not math.isfinite(sec) or sec <= 0:
            raise ValueError('Bad scene')
        for t in parts:
            if not isinstance(t,str) or not t.strip(): raise ValueError('Empty cue')
            result.append((' '.join(t.split()),sec/len(parts)))
    if not 0 < sum(t for _,t in result) <= 600: raise ValueError('Duration exceeds limit')
    return result

def normalize(src,dst):
    subprocess.run(['ffmpeg','-v','error','-xerror','-y','-i',str(src),'-ac','1','-ar',str(RATE),'-c:a','pcm_s16le',str(dst)],check=True,capture_output=True)
    with wave.open(str(dst),'rb') as w:
        samples=array('h',w.readframes(w.getnframes()))
        duration=w.getnframes()/w.getframerate()
    if not samples: raise ValueError('Empty voice output')
    rms=(sum(x*x for x in samples)/len(samples))**.5
    if rms < 25: raise ValueError('Silent/inaudible voice output')
    return duration,round(rms,1)

def generate(cue_list,output,synth,provider='unverified_test_backend'):
    out=Path(output).resolve()
    if out.exists(): raise FileExistsError('Use a new output directory')
    out.parent.mkdir(parents=True,exist_ok=True)
    report={'provider':provider,'model_id':MODEL_ID,'model_revision':MODEL_REVISION,
            'budget_krw':0,'publication_enabled':False,'transcript_verified':False,
            'candidate_status':'needs_actual_transcription_and_listening_qc','cues':[]}
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        work=Path(tmp);ready=work/'ready';ready.mkdir()
        raw=work/'raw.wav'
        for i,(text,slot) in enumerate(cue_list,1):
            if slot<=.20: raise ValueError('Cue too short')
            final=ready/f'{i:02d}.wav'
            speed=1.0
            for attempt in range(2):
                raw.unlink(missing_ok=True)
                synth(text, raw, speed)
                dur,rms=normalize(raw,final)
                if dur <= slot-.1:break
                speed=min(MAX_SPEED,max(speed+.02,speed*dur/(slot-.1)))
            else:raise ValueError(f'Cue {i} too long; rewrite/re-time, not truncate')
            report['cues'].append({'index':i,'source_text':text,'slot_seconds':slot,
                'audio_seconds':round(dur,4),'rms':rms,'speed':speed,
                'sha256':hashlib.sha256(final.read_bytes()).hexdigest()})
        (ready/'manifest.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        ready.rename(out)
    return report

def model_backend(model_dir,voice):
    root=Path(model_dir).resolve()
    if not (root/'onnx').is_dir() or not (root/'voice_styles').is_dir() or not (root/'LICENSE').is_file():
        raise FileNotFoundError('Pinned offline model assets and license required; no network fallback.')
    os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1'
    from supertonic import TTS
    tts=TTS(model='supertonic-3',model_dir=root,auto_download=False)
    style=tts.get_voice_style(voice_name=voice)
    def synth(text,path,speed):
        wav,_=tts.synthesize(text,lang='ko',voice_style=style,speed=speed)
        tts.save_audio(wav,str(path))
    return synth

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--model-dir',type=Path,required=True)
    p.add_argument('--voice',choices=['F1','F2','F3','F4','F5','M1','M2','M3','M4','M5'],default='F1')
    p.add_argument('--script',type=Path)
    p.add_argument('--smoke',action='store_true')
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    if bool(a.script)==bool(a.smoke):p.error('Choose exactly one of --script or --smoke')
    rows=[('안녕하세요! 한국어 음성 합성 테스트입니다.',8),('오늘은 별을 관찰해 볼까요?',7)] if a.smoke else cues(json.loads(a.script.read_text(encoding='utf-8')))
    synth=model_backend(a.model_dir,a.voice)
    report=generate(rows,a.output,synth,provider='supertonic-3-offline')
    print(json.dumps({'cues':len(report['cues']),'durations':[i['audio_seconds'] for i in report['cues']],
       'publication_enabled':False,'transcript_verified':False,'smoke_test':a.smoke},ensure_ascii=False))
if __name__=='__main__':main()
