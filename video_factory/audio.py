"""Offline narration assembly; no synthesis or transcript approval implied."""
import argparse, json, wave
from pathlib import Path

RATE=24000

def assemble(scenes, directory, output):
    chunks=[]
    for i, scene in enumerate(scenes, 1):
        with wave.open(str(Path(directory)/f'{i:02d}.wav'), 'rb') as w:
            if (w.getnchannels(),w.getsampwidth(),w.getframerate(),w.getcomptype()) != (1,2,RATE,'NONE'):
                raise ValueError(f'Scene {i}: expected mono PCM16 24 kHz')
            frames=w.getnframes(); limit=scene['seconds']*RATE
            if not 0<frames<=limit:
                raise ValueError(f'Scene {i}: empty or exceeds subtitle window')
            data=w.readframes(frames)
            if len(data)!=frames*2 or not any(data):
                raise ValueError(f'Scene {i}: truncated or silent')
            chunks.append(data+b'\0'*(2*(limit-frames)))
    with wave.open(str(output),'wb') as w:
        w.setparams((1,2,RATE,0,'NONE','not compressed'))
        for chunk in chunks: w.writeframes(chunk)
    return {'duration_seconds':sum(s['seconds'] for s in scenes),'scene_count':len(chunks),'transcript_verified':False,'publication_enabled':False}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('directory',type=Path);p.add_argument('output',type=Path);p.add_argument('--script',type=Path,default=Path(__file__).with_name('moon_pilot.json'));a=p.parse_args();print(json.dumps(assemble(json.loads(a.script.read_text(encoding='utf-8'))['scenes'],a.directory,a.output)))
