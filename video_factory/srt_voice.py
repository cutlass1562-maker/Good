"""Offline synthesis with exact SRT slots and per-cue checkpoints. No fallback API."""
import argparse, json, math, subprocess, tempfile, time
from pathlib import Path
from narration_candidate import parse_srt,sha,wav_check
from offline_guard import lock_network

MODEL_HASHES={'config.json': '4099082b107a9d4029849ac76b89eca65e03732660969c2babe5bf308c7357f2', 'LICENSE': '0d944a9110fed9a9602d60e0423a272903e7bd21ab060490774efc77c2275e9f', 'onnx/duration_predictor.onnx': 'c3eb91414d5ff8a7a239b7fe9e34e7e2bf8a8140d8375ffb14718b1c639325db', 'onnx/text_encoder.onnx': 'c7befd5ea8c3119769e8a6c1486c4edc6a3bc8365c67621c881bbb774b9902ff', 'onnx/tts.json': '42078d3aef1cd43ab43021f3c54f47d2d75ceb4e75f627f118890128b06a0d09', 'onnx/unicode_indexer.json': '9bf7346e43883a81f8645c81224f786d43c5b57f3641f6e7671a7d6c493cb24f', 'onnx/vector_estimator.onnx': '883ac868ea0275ef0e991524dc64f16b3c0376efd7c320af6b53f5b780d7c61c', 'onnx/vocoder.onnx': '085de76dd8e8d5836d6ca66826601f615939218f90e519f70ee8a36ed2a4c4ba', 'voice_styles/F1.json': 'bbdec6ee00231c2c742ad05483df5334cab3b52fda3ba38e6a07059c4563dbc2', 'voice_styles/F2.json': '7c722c6a72707b1a77f035d67f0d1351ba187738e06f7683e8c72b1df3477fc6', 'voice_styles/F3.json': '12f6ef2573baa2defa1128069cb59f203e3ab67c92af77b42df8a0e3a2f7c6ab', 'voice_styles/F4.json': 'c2fa764c1225a76dfc3e2c73e8aa4f70d9ee48793860eb34c295fff01c2e032b', 'voice_styles/F5.json': '45966e73316415626cf41a7d1c6f3b4c70dbc1ba2bee5c1978ef0ce33244fc8d', 'voice_styles/M1.json': 'e35604687f5d23694b8e91593a93eec0e4eca6c0b02bb8ed69139ab2ea6b0a5b', 'voice_styles/M2.json': 'b76cbf62bac707c710cf0ae5aba5e31eea1a6339a9734bfae33ab98499534a50', 'voice_styles/M3.json': 'ea1ac35ccb91b0d7ecad533a2fbd0eec10c91513d8951e3b25fbba99954e159b', 'voice_styles/M4.json': 'ca8eefad4fcd989c9379032ff3e50738adc547eeb5e221b82593a6d7b3bac303', 'voice_styles/M5.json': 'dd22b92740314321f8ae11c5e87f8dd60d060f15dd3a632b5adf77f471f77af2'}

def verify_model(root):
    for name,expected in MODEL_HASHES.items():
        p=root/name
        if not p.is_file() or sha(p)!=expected:
            raise ValueError("Pinned model file mismatch: "+name)

def main():
    p=argparse.ArgumentParser()
    for k in ('model-dir','srt','output'):p.add_argument('--'+k,required=True,type=Path)
    p.add_argument('--voice',default='F1')
    p.add_argument('--resume',action='store_true')
    a=p.parse_args()
    if a.output.exists() and not a.resume:raise FileExistsError(a.output)
    if (a.output/'manifest.json').exists():raise FileExistsError('Already complete; do not regenerate')
    if not (a.model_dir/'LICENSE').is_file():raise FileNotFoundError('Model license')
    verify_model(a.model_dir)
    license_hash=sha(a.model_dir/'LICENSE')
    if license_hash!='0d944a9110fed9a9602d60e0423a272903e7bd21ab060490774efc77c2275e9f':raise ValueError('Unverified license revision')
    lock_network()
    import onnxruntime
    onnxruntime.disable_telemetry_events()
    from importlib.metadata import version
    if version('supertonic')!='1.3.1':raise ValueError('Unexpected SDK version')
    from supertonic import TTS
    tts=TTS(model='supertonic-3',model_dir=a.model_dir.resolve(),auto_download=False,intra_op_num_threads=4,inter_op_num_threads=1)
    style=tts.get_voice_style(voice_name=a.voice)
    a.output.mkdir(parents=True,exist_ok=a.resume)
    report={'provider':'supertonic-3-offline','sdk':'1.3.1','model_revision':'aafc6e32416a594460b32413efc49d7fe4ce6d46','license_sha256':license_hash,'publication_enabled':False,'transcript_verified':False,'srt_sha256':sha(a.srt),'voice':a.voice,'cues':[]}
    rows=parse_srt(a.srt)
    checkpoint=a.output/'checkpoint.json'
    if a.resume:
        saved=json.loads(checkpoint.read_text())
        if any(saved.get(k)!=v for k,v in report.items() if k!='cues'):raise ValueError('Checkpoint provenance mismatch')
        if len(saved['cues'])>len(rows):raise ValueError('Invalid checkpoint')
        for row,old in zip(rows,saved['cues']):
            path=a.output/f'{row["index"]:02d}.wav'
            if any(old.get(k)!=v for k,v in row.items()) or old['sha256']!=sha(path):raise ValueError('Checkpoint cue mismatch')
            wav_check(path,row['end_ms']-row['start_ms'])
        report=saved
    for row in rows[len(report['cues']):]:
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
