"""Offline synthesis with exact SRT slots and per-cue checkpoints. No fallback API."""
import argparse, json, math, subprocess, tempfile, time
from pathlib import Path
from narration_candidate import parse_srt,sha,wav_check
from offline_guard import lock_network

def main():
    p=argparse.ArgumentParser()
    for k in ('model-dir','srt','output'):p.add_argument('--'+k,required=True,type=Path)
    p.add_argument('--voice',default='F1')
    a=p.parse_args()
    if a.output.exists():raise FileExistsError(a.output)
    if not (a.model_dir/'LICENSE').is_file():raise FileNotFoundError('Model license')
    license_hash=sha(a.model_dir/'LICENSE')
    if license_hash!='0d944a9110fed9a9602d60e0423a272903e7bd21ab060490774efc77c2275e9f':raise ValueError('Unverified license revision')
    lock_network()
    import onnxruntime
    onnxruntime.disable_telemetry_events()
    from supertonic import TTS
    tts=TTS(model='supertonic-3',model_dir=a.model_dir.resolve(),auto_download=False,intra_op_num_threads=4,inter_op_num_threads=1)
    style=tts.get_voice_style(voice_name=a.voice)
    a.output.mkdir(parents=True)
    report={'provider':'supertonic-3-offline','sdk':'1.3.1','model_revision':'aafc6e32416a594460b32413efc49d7fe4ce6d46','license_sha256':license_hash,'publication_enabled':False,'transcript_verified':False,'cues':[]}
    for row in parse_srt(a.srt):
        i=row['index']; slot=(row['end_ms']-row['start_ms'])/1000
        with tempfile.TemporaryDirectory(dir=a.output) as t:
            raw=Path(t)/'raw.wav'
            target=a.output/f'{i:02d}.wav'
            for speed in (1.10,1.15):
                wav,_=tts.synthesize(row['text'],lang='ko',voice_style=style,speed=speed)
                tts.save_audio(wav,str(raw))
                dur=float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','default=nw=1:nk=1',str(raw)]))
                tempo=max(1,dur/(slot-.15))
                if tempo>1.12:continue
                subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(raw),'-af',f'atempo={tempo:.8f}','-ac','1','-ar','24000','-c:a','pcm_s16le',str(target)],check=True)
                samples,rms=wav_check(target,round(slot*1000))
                row.update(source_text=row['text'],sha256=sha(target),audio_seconds=len(samples)/24000,rms=rms,synthesis_speed=speed,post_tempo=tempo)
                report['cues'].append(row)
                print(i,round(len(samples)/24000,2),round(tempo,3),flush=True)
                break
            else:raise ValueError(f'Cue {i} cannot fit naturally; no truncation')
        (a.output/'checkpoint.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    (a.output/'checkpoint.json').rename(a.output/'manifest.json')
if __name__=='__main__':main()
