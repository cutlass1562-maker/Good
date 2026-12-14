"""Offline technical gate; never grants publication permission."""
import argparse, json, subprocess, math
from pathlib import Path

def verify(video, expected=42):
    info=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(video)]))
    v=[s for s in info['streams'] if s['codec_type']=='video']
    a=[s for s in info['streams'] if s['codec_type']=='audio']
    duration=float(info['format']['duration'])
    checks={'video_geometry':len(v)==1 and (v[0]['width'],v[0]['height'])==(1080,1920),'frame_rate':len(v)==1 and v[0]['avg_frame_rate']=='30/1','duration':math.isfinite(duration) and abs(duration-expected)<0.1,'frame_count':len(v)==1 and v[0].get('nb_frames')==str(round(expected*30)), 'decode':subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(video),'-f','null','-'],capture_output=True).returncode==0,'audio_present':bool(a)}
    return {'checks':checks,'duration_seconds':duration,'technical_pass':all(checks.values()),'manual_checks_pending':['independent source review','claim accuracy','Korean pronunciation and transcript','subtitle timing and clipping','visual quality','asset license'],'publication_enabled':False}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('video',type=Path);p.add_argument('--expected',type=float,default=42);args=p.parse_args();r=verify(args.video,args.expected);print(json.dumps(r,indent=2));raise SystemExit(0 if r['technical_pass'] else 1)
