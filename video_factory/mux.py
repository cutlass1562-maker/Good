"""Offline muxing of narration and preview; never approves publication."""
import json, subprocess, tempfile, os
from pathlib import Path

def mux(video, audio, output, expected=42):
    video,audio,output=map(Path,(video,audio,output))
    if output.resolve() in (video.resolve(),audio.resolve()):
        raise ValueError('Output must not overwrite input')
    for path,kind in ((video,'video'),(audio,'audio')):
        info=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)]))
        if not any(s['codec_type']==kind for s in info['streams']) or abs(float(info['format']['duration'])-expected)>0.05:
            raise ValueError(f'Invalid {kind} or duration')
    with tempfile.TemporaryDirectory(dir=output.parent) as d:
        tmp=Path(d)/'candidate.mp4'
        subprocess.run(['ffmpeg','-v','error','-xerror','-y','-i',str(video),'-i',str(audio),'-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-b:a','128k','-movflags','+faststart',str(tmp)],check=True)
        subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(tmp),'-f','null','-'],check=True)
        os.replace(tmp,output)
    return {'muxed':True,'transcript_verified':False,'publication_enabled':False}
