"""Private narration QA and mux. Requires existing licensed audio; no API calls or publishing."""
import argparse, hashlib, json, math, re, subprocess, tempfile, unicodedata, wave
from pathlib import Path
from array import array

def sha(path):
    with Path(path).open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def stamp(s):
    m=re.fullmatch(r'(\d{2}):(\d{2}):(\d{2}),(\d{3})',s)
    if not m: raise ValueError('Invalid SRT time')
    h,m,s,ms=map(int,m.groups())
    if m>=60 or s>=60: raise ValueError('Invalid SRT minutes/seconds')
    return ((h*60+m)*60+s)*1000+ms

def parse_srt(path):
    rows=[]; previous=0
    for block in re.split(r'\n\s*\n',Path(path).read_text(encoding='utf-8-sig').strip()):
        lines=block.splitlines()
        if len(lines) not in (3,4) or lines[0]!=str(len(rows)+1):
            raise ValueError('SRT index or 2-line limit')
        start,end=map(stamp,lines[1].split(' --> '))
        if start<previous or end<=start or not all(t.strip() for t in lines[2:]):
            raise ValueError('Invalid/overlapping cue')
        rows.append({'index':len(rows)+1,'start_ms':start,'end_ms':end,'text':' '.join(' '.join(lines[2:]).split())})
        previous=end
    if not rows: raise ValueError('No cues')
    return rows

def norm(s):
    # Orthographic equivalences only; never discard arbitrary spoken words.
    s=unicodedata.normalize('NFKC',s).casefold().replace('nasa','나사')
    return ''.join(c for c in s if c.isalnum())

def distance(a,b):
    p=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        q=[i]
        for j,y in enumerate(b,1): q.append(min(p[j]+1,q[-1]+1,p[j-1]+(x!=y)))
        p=q
    return p[-1]

def wav_check(path,slot_ms):
    with wave.open(str(path),'rb') as w:
        if (w.getnchannels(),w.getsampwidth(),w.getframerate())!=(1,2,24000):
            raise ValueError('Expected mono PCM16 24kHz')
        samples=array('h',w.readframes(w.getnframes()))
    if not samples: raise ValueError('Empty WAV')
    rms=math.sqrt(sum(x*x for x in samples)/len(samples))
    if rms<25: raise ValueError('Silent WAV')
    if len(samples)*1000>24000*slot_ms: raise ValueError('Voice exceeds cue')
    return samples,round(rms,2)

def probe(path):
    return json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)]))

def build(video,srt,voices,output,asr_model=None):
    video,srt,voices,output=map(Path,(video,srt,voices,output))
    if output.exists(): raise FileExistsError(output)
    rows=parse_srt(srt); manifest=json.loads((voices/'manifest.json').read_text())
    if manifest.get('publication_enabled') is not False or len(manifest['cues'])!=len(rows): raise ValueError('Invalid voice manifest')
    meta=probe(video);duration=float(meta['format']['duration'])
    if rows[-1]['end_ms']/1000>duration+.05: raise ValueError('SRT beyond video')
    if abs(rows[-1]['end_ms']/1000-duration)>.10: raise ValueError('SRT/video mismatch')
    if asr_model is not None:
        from faster_whisper import WhisperModel
        if not Path(asr_model).is_dir(): raise FileNotFoundError(asr_model)
        asr=WhisperModel(str(asr_model),device='cpu',compute_type='int8',cpu_threads=4,local_files_only=True)
    else: asr=None
    pcm=array('h',[0])*round(duration*24000)
    for row,m in zip(rows,manifest['cues']):
        index=row['index']; path=voices/f'{index:02d}.wav'
        if m['index']!=index or m['source_text']!=row['text'] or sha(path)!=m['sha256']:
            raise ValueError(f'CUE {index} manifest mismatch')
        samples,rms=wav_check(path,row['end_ms']-row['start_ms'])
        pos=row['start_ms']*24
        pcm[pos:pos+len(samples)]=samples
        row.update(audio_ms=round(len(samples)/24,2),rms=rms,sha256=m['sha256'],asr=None,exact_asr=None)
        if asr is not None:
            import numpy as np
            pcm16=subprocess.check_output(['ffmpeg','-v','error','-i',str(path),'-ac','1','-ar','16000','-f','f32le','-'])
            samples16=np.frombuffer(pcm16,dtype='<f4').copy()
            segments,_=asr.transcribe(samples16,language='ko',beam_size=5,condition_on_previous_text=False)
            spoken=' '.join(s.text.strip() for s in segments)
            a,b=norm(row['text']),norm(spoken)
            row.update(asr=spoken,exact_asr=(a==b),cer=round(distance(a,b)/max(1,len(a)),4))
        print(f'cue {index}: audio {row["audio_ms"]}ms ASR exact={row["exact_asr"]}',flush=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        tmp=Path(tmp);narration=tmp/'narration.wav';target=tmp/'candidate.mp4'
        with wave.open(str(narration),'wb') as w:
            w.setparams((1,2,24000,0,'NONE','not compressed'));w.writeframes(pcm.tobytes())
        if any(s['codec_type']=='audio' for s in meta['streams']):
            args=['-filter_complex','[0:a]volume=0.18[bg];[1:a]volume=0.95[vo];[bg][vo]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.93[a]','-map','[a]']
        else: args=['-map','1:a']
        subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(video),'-i',str(narration),*args,'-map','0:v:0','-c:v','copy','-c:a','aac','-b:a','160k','-movflags','+faststart',str(target)],check=True)
        if abs(float(probe(target)['format']['duration'])-duration)>.10: raise ValueError('Candidate duration mismatch')
        subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(target),'-f','null','-'],check=True)
        report={'publication_enabled':False,'status':'private_candidate_needs_human_listening_and_fact_asset_review','source_sha256':sha(video),'candidate_sha256':sha(target),'duration_seconds':duration,'asr_model':Path(asr_model).name if asr else None,'exact_asr_count':sum(r['exact_asr'] is True for r in rows),'cue_count':len(rows),'cues':rows}
        target.rename(output)
    output.with_suffix('.qa.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for name in ('video','srt','voices','output'):p.add_argument('--'+name,required=True)
    p.add_argument('--asr-model')
    a=p.parse_args()
    from factory_pipeline import private_root
    parent=private_root(Path(a.output).parent)
    if not parent.is_dir() or parent.stat().st_mode & 0o077:raise PermissionError("Owner-only output parent required")
    if a.asr_model:
        from offline_guard import lock_network
        lock_network()
        import onnxruntime
        onnxruntime.disable_telemetry_events()
    r=build(**vars(a));print(json.dumps({k:v for k,v in r.items() if k!='cues'},ensure_ascii=False))

