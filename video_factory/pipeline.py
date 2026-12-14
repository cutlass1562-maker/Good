"""Single-command offline moon pilot. A candidate is never publication-approved."""
import argparse, json, os, subprocess, sys, time
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent

def run(output, root=ROOT):
    output, root = Path(output).resolve(), Path(root).resolve()
    if output.exists():
        raise FileExistsError('Use a new output directory')
    # The public source repository must not receive generated media by default.
    if output == root or root in output.parents:
        raise ValueError('Choose an output outside the source directory')
    policy = json.loads((root/'policy.json').read_text(encoding='utf-8'))
    pilot = json.loads((root/'moon_pilot.json').read_text(encoding='utf-8'))
    if policy.get('publication_enabled') is not False or policy.get('budget_krw') != 0 or policy.get('fail_closed') is not True or pilot.get('publication_enabled') is not False:
        raise ValueError('Offline zero-cost policy required')
    duration = sum(s['seconds'] for s in pilot['scenes'])
    if not 30 <= duration <= 60:
        raise ValueError('Invalid duration')
    output.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    report = {'status':'blocked','publication_enabled':False,'transcript_verified':False,'stages':{},'manual_checks_pending':policy['required_checks']}
    env = dict(os.environ, HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
    def stage(name, *args):
        result = subprocess.run([sys.executable, *map(str,args)], cwd=root, env=env, capture_output=True, text=True, timeout=600)
        report['stages'][name] = {'returncode':result.returncode,'stdout':result.stdout[-4000:],'stderr':result.stderr[-4000:]}
        if result.returncode:
            raise RuntimeError(name+' failed')
        return result.stdout
    try:
        with TemporaryDirectory(dir=output.parent) as tmp:
            work = Path(tmp)
            stage('prepare', root/'prepare.py')
            # Fail early if the offline voice model is unavailable.
            stage('narrate', root/'narrate.py', work/'voices')
            stage('assemble', root/'audio.py', work/'voices', work/'narration.wav')
            stage('render', root/'render.py', work/'silent.mp4')
            stage('mux', '-c', 'import sys; from mux import mux; mux(*sys.argv[1:4], expected=float(sys.argv[4]))', work/'silent.mp4', work/'narration.wav', work/'candidate.mp4', duration)
            result = json.loads(stage('verify', root/'verify.py', work/'candidate.mp4','--expected',duration))
            if result.get('technical_pass') is not True:
                raise RuntimeError('Technical verification failed')
            output.mkdir()
            (work/'candidate.mp4').replace(output/'candidate.mp4')
            report['status']='technical_candidate_pending_manual_review'
    except Exception as exc:
        report['error']=str(exc)
    report['elapsed_seconds']=round(time.monotonic()-started,2)
    report['target_seconds']=policy.get('target_production_seconds',600)
    output.mkdir(exist_ok=True)
    (output/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('output',type=Path);args=p.parse_args()
    result=run(args.output);print(json.dumps(result,ensure_ascii=False,indent=2))
    raise SystemExit(0 if result['status']=='technical_candidate_pending_manual_review' else 1)
