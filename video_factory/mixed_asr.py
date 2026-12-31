"""Independent timestamped ASR of final private video mix. No publish or ASR prompt."""
import argparse,json,subprocess
from pathlib import Path
from narration_candidate import parse_srt, norm, distance, sha
from offline_guard import lock_network

def main():
    p=argparse.ArgumentParser()
    for key in ('video','srt','model','output'):p.add_argument('--'+key,required=True,type=Path)
    a=p.parse_args()
    from factory_pipeline import private_root
    parent=private_root(Path(a.output).parent)
    if not parent.is_dir() or parent.stat().st_mode & 0o077:raise PermissionError("Owner-only output parent required")
    if a.output.exists():raise FileExistsError(a.output)
    lock_network()
    import numpy as np, onnxruntime
    onnxruntime.disable_telemetry_events()
    from faster_whisper import WhisperModel
    model=WhisperModel(str(a.model),device='cpu',compute_type='int8',cpu_threads=6,local_files_only=True)
    buf=subprocess.check_output(['ffmpeg','-v','error','-i',str(a.video),'-vn','-ac','1','-ar','16000','-f','f32le','-'])
    segments,_=model.transcribe(np.frombuffer(buf,dtype='<f4').copy(),language='ko',beam_size=1,word_timestamps=True,condition_on_previous_text=False,vad_filter=False)
    rows=parse_srt(a.srt)
    for row in rows:row['asr_words']=[]
    outside=[]
    for segment in segments:
        print(round(segment.start,2),round(segment.end,2),segment.text,flush=True)
        for word in segment.words or []:
            ms=(word.start+word.end)*500
            match=next((r for r in rows if r['start_ms']<=ms<r['end_ms']),None)
            if match is None:outside.append(word.word)
            else:match['asr_words'].append(word.word)
    for row in rows:
        row['asr']=''.join(row.pop('asr_words')).strip()
        x,y=norm(row['text']),norm(row['asr'])
        row.update(exact_asr=x==y,cer=round(distance(x,y)/max(1,len(x)),4))
    result={'publication_enabled':False,'candidate_sha256':sha(a.video),'method':'final mixed audio, greedy beam 1, word midpoint allocation to cue','exact_asr_count':sum(r['exact_asr'] for r in rows),'cue_count':len(rows),'outside_cue_words':outside,'cues':rows,'human_listening_required':True}
    a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print('Exact',result['exact_asr_count'],'/',result['cue_count'],flush=True)
if __name__=='__main__':main()

