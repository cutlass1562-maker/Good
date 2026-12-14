"""Local Korean TTS adapter. No paid API, no publication, no transcript approval."""
import argparse, json, os, subprocess, tempfile, wave
from pathlib import Path

def generate(scenes, output, synth):
    output = Path(output)
    if output.exists():
        raise FileExistsError('Use a new output directory')
    with tempfile.TemporaryDirectory(dir=output.parent) as scratch:
        root = Path(scratch)
        ready = root / 'ready'; ready.mkdir()
        for i, scene in enumerate(scenes, 1):
            raw = root / 'raw.wav'; raw.unlink(missing_ok=True)
            dest = ready / f'{i:02d}.wav'
            text = scene['text']
            if not isinstance(text, str) or not text.strip():
                raise ValueError(f'Empty scene {i}')
            synth(text, raw)
            subprocess.run(['ffmpeg','-v','error','-xerror','-y','-i',str(raw),'-ac','1','-ar','24000','-c:a','pcm_s16le',str(dest)],check=True)
            with wave.open(str(dest), 'rb') as w:
                n = w.getnframes()
                if not 0 < n <= scene['seconds'] * 24000 or not any(w.readframes(n)):
                    raise ValueError(f'Scene {i}: silent or exceeds subtitle window')
        (ready / 'manifest.json').write_text(json.dumps({'texts':[s['text'] for s in scenes], 'transcript_verified':False,'publication_enabled':False},ensure_ascii=False,indent=2),encoding='utf-8')
        ready.rename(output)

def main():
    p=argparse.ArgumentParser();p.add_argument('output',type=Path);p.add_argument('--script',type=Path,default=Path(__file__).with_name('moon_pilot.json'));a=p.parse_args()
    os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1'
    from melo.api import TTS
    model=TTS(language='KR',device='cpu');speaker=model.hps.data.spk2id['KR']
    pilot=json.loads(a.script.read_text(encoding='utf-8'))
    if pilot.get('publication_enabled') is not False: raise ValueError('Publication disabled only')
    generate(pilot['scenes'],a.output,lambda text,path:model.tts_to_file(text,speaker,str(path),speed=1.0))
if __name__=='__main__':main()
