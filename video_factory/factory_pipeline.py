"""Private, restartable AI VIDEO FACTORY queue. No network or publisher.
Input is an already rendered private video plus approved SRT and evidence.
Only local production stages; never use on GitHub CI.
"""
import argparse
import contextlib
import datetime as dt
import fcntl
import hashlib
import importlib.util
import importlib.metadata
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo
from narration_candidate import parse_srt, norm, distance, sha, wav_check, probe

VERSION = 1
PIN = "aafc6e32416a594460b32413efc49d7fe4ce6d46"
LICENSE_SHA = "0d944a9110fed9a9602d60e0423a272903e7bd21ab060490774efc77c2275e9f"
HERE = Path(__file__).resolve().parent
KEY = re.compile(r"[a-z0-9][a-z0-9-]{1,79}")

def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()

def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))

def write(path, obj):
    path = Path(path)
    fd, tmp = tempfile.mkstemp(prefix=".write-", dir=path.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
            f.flush(); os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def canonical_hash(obj):
    return hashlib.sha256(json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()

def require_key(key):
    if not isinstance(key,str) or not KEY.fullmatch(key): raise ValueError("Invalid topic key")
    return key

def private_root(root):
    root=Path(root).expanduser().resolve()
    if any(os.environ.get(x,"").lower() in ("1","true","yes") for x in ("CI","GITHUB_ACTIONS","GITLAB_CI")):
        raise RuntimeError("CI is for software tests only, not private production")
    if any((p/".git").exists() for p in (root,*root.parents)):
        raise RuntimeError("Production files must be outside Git worktrees")
    return root

@contextlib.contextmanager
def locked(root):
    root=private_root(root)
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    if root.stat().st_mode & 0o077: raise PermissionError("Private workspace must be chmod 700")
    lock=root/".factory.lock"
    # Root directory is owner-only; reject symlink lock and ledger.
    if lock.is_symlink() or (root/"ledger.json").is_symlink(): raise ValueError("Unexpected symlink")
    with lock.open("a+") as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        try:
            ledger=root/"ledger.json"
            if ledger.exists():
                state=read(ledger)
                if state.get("schema")!=VERSION or state.get("publication_enabled") is not False:
                    raise ValueError("Invalid private ledger")
            else:
                state={"schema":VERSION,"publication_enabled":False,"published":{},"jobs":{}}
            (root/"jobs").mkdir(mode=0o700,exist_ok=True)
            yield root,state
        finally:
            fcntl.flock(f,fcntl.LOCK_UN)

def event(job, action, detail=None):
    job.setdefault("events",[]).append({"at":now(),"action":action,"detail":detail})

def reserve_published(root, topic, video_id):
    topic=require_key(topic)
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}",video_id): raise ValueError("Invalid YouTube video identifier")
    with locked(root) as (r,s):
        if topic in s["jobs"]: raise ValueError("Topic already in production")
        previous=s["published"].get(topic)
        if previous and previous!=video_id: raise ValueError("Conflicting publication history")
        if video_id in s["published"].values() and previous!=video_id: raise ValueError("Video identifier already reserved")
        s["published"][topic]=video_id
        write(r/"ledger.json",s)

def korea_day():
    return dt.datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat()

def source_summary(evidence):
    # Only checks evidence structure; domain diversity is not proof of independent verification.
    records=evidence.get("sources",[])
    if not isinstance(records,list): raise ValueError("sources must be a list")
    domains=set()
    for source in records:
        url=urlsplit(source.get("url",""))
        if url.scheme!="https" or not url.hostname or url.username or url.password:
            raise ValueError("Evidence URL must be HTTPS without credentials")
        if not isinstance(source.get("claim"),str) or not source["claim"].strip():
            raise ValueError("Each source needs a claim note")
        domains.add(url.hostname.lower().removeprefix("www."))
    assets=evidence.get("assets",[])
    if not isinstance(assets,list): raise ValueError("assets must be a list")
    for asset in assets:
        if not isinstance(asset,dict) or not all(isinstance(asset.get(k),str) and asset[k].strip() for k in ("name","license","origin")):
            raise ValueError("Asset needs name/license/origin")
    # Production intake requires explicit per-claim coverage and an asset review declaration.
    # This is a recorded human assertion, not automatic validation of scientific truth.
    claims=evidence.get("claims",[])
    claims_ready=bool(claims) and isinstance(claims,list)
    for c in claims if isinstance(claims,list) else []:
        if not isinstance(c,dict) or c.get("classification") not in ("fact","hypothesis","analogy") or not isinstance(c.get("text"),str) or not c["text"].strip():
            claims_ready=False; continue
        refs=c.get("source_indices",[])
        if not isinstance(refs,list) or any(type(i) is not int or i<0 or i>=len(records) for i in refs):
            claims_ready=False; continue
        orgs={records[i].get("organization","").strip().casefold() for i in refs if isinstance(records[i].get("organization"),str)}
        hosts={urlsplit(records[i]["url"]).hostname.lower().removeprefix("www.") for i in refs}
        if len(orgs-{""})<2 or len(hosts)<2: claims_ready=False
    review=evidence.get("review",{})
    declared=bool(isinstance(review,dict) and review.get("facts_checked") is True and review.get("assets_checked") is True and isinstance(review.get("reviewer"),str) and review["reviewer"].strip())
    asset_evidence=bool(assets) and all(isinstance(a.get("license_evidence"),str) and a["license_evidence"].strip() for a in assets)
    return {"production_intake_ready":bool(claims_ready and declared and asset_evidence and evidence.get("ai_disclosure_prepared") is True),"review_is_user_declaration":declared,"source_count":len(records),"distinct_hosts":len(domains),"asset_count":len(assets),
            "structurally_ready":len(domains)>=2 and len(assets)>0,
            "facts_verified":False,"assets_verified":False,"publication_enabled":False}

def video_info(path,kind,srt):
    rows=parse_srt(srt); meta=probe(path)
    video=[v for v in meta["streams"] if v["codec_type"]=="video"]
    if len(video)!=1: raise ValueError("Need precisely one video stream")
    w,h=video[0]["width"],video[0]["height"]
    duration=float(meta["format"]["duration"])
    if not math.isfinite(duration) or duration<=0: raise ValueError("Invalid video duration")
    if kind=="short":
        if not (30<=duration<=60.05 and h>w): raise ValueError("Short must be vertical and 30–60s")
    elif kind=="long":
        if not (0<duration<=600.05 and w>h): raise ValueError("Long must be horizontal and ≤10min")
    else: raise ValueError("Unknown video format")
    if abs(rows[-1]["end_ms"]/1000-duration)>.10: raise ValueError("SRT/video length mismatch")
    alerts=[]
    for row in rows:
        seconds=(row["end_ms"]-row["start_ms"])/1000
        cps=len("".join(row["text"].split()))/seconds
        if seconds<1.2 or cps>7: alerts.append({"index":row["index"],"seconds":round(seconds,2),"cps":round(cps,2)})
    return {"duration_seconds":duration,"width":w,"height":h,"cue_count":len(rows),"reading_alerts":alerts}

def stream_hash(path):
    result=subprocess.check_output(["ffmpeg","-v","error","-i",str(path),"-map","0:v:0","-c","copy","-f","hash","-hash","sha256","-"],text=True).strip()
    if not re.fullmatch("SHA256=[0-9a-f]{64}",result): raise ValueError("Unexpected stream hash")
    return result.split("=")[1]

def copy_file(src,dst):
    src=Path(src)
    if not src.is_file() or src.is_symlink(): raise ValueError("Not a regular input file")
    shutil.copyfile(src,dst)

def enqueue(root,topic,title,kind,video,srt,evidence):
    topic=require_key(topic)
    if not isinstance(title,str) or not title.strip(): raise ValueError("Empty title")
    ev=read(evidence); facts=source_summary(ev)
    info=video_info(video,kind,srt)
    script_key=canonical_hash([norm(row["text"]) for row in parse_srt(srt)])
    inputs={"video":sha(video),"srt":sha(srt),"evidence":sha(evidence)}
    with locked(root) as (r,s):
        if topic in s["published"]: raise ValueError("Already-published topic; duplicate rejected")
        if topic in s["jobs"]:
            prior=s["jobs"][topic]
            if prior["input_sha256"]==inputs and prior["format"]==kind and prior["title"]==title:
                return {"result":"already_registered","topic":topic}
            raise ValueError("Topic exists with changed inputs; explicit review required")
        if any(j["script_key"]==script_key or j["input_sha256"]["video"]==inputs["video"] for j in s["jobs"].values()):
            raise ValueError("Duplicate script or video detected")
        final=r/"jobs"/topic
        if final.exists(): raise ValueError("Unregistered job directory; inspect before reuse")
        with tempfile.TemporaryDirectory(dir=r/"jobs") as t:
            stage=Path(t)/"job"; stage.mkdir(mode=0o700)
            for source,name in [(video,"source.mp4"),(srt,"captions.srt"),(evidence,"evidence.json")]:
                copy_file(source,stage/name)
            if {k:sha(stage/n) for k,n in [("video","source.mp4"),("srt","captions.srt"),("evidence","evidence.json")]}!=inputs: raise ValueError("Input changed during registration")
            stage.rename(final)
        job={"topic":topic,"title":title,"format":kind,"created_at":now(),"script_key":script_key,"input_sha256":inputs,
             "video_info":info,"evidence":facts,"stage":"queued","artifact_sha256":{},"publication_enabled":False}
        event(job,"registered")
        s["jobs"][topic]=job;write(r/"ledger.json",s)
        return {"result":"registered","topic":topic,"video_info":info,"evidence":facts}

def resolve_job(r,s,topic):
    require_key(topic)
    job=s["jobs"][topic]; path=r/"jobs"/topic
    if job.get("publication_enabled") is not False or path.is_symlink(): raise ValueError("Invalid job")
    for key,filename in (("video","source.mp4"),("srt","captions.srt"),("evidence","evidence.json")):
        if (path/filename).is_symlink() or sha(path/filename)!=job["input_sha256"][key]:
            raise ValueError("Immutable input modified: "+filename)
    for filename,expected in job["artifact_sha256"].items():
        if (path/filename).is_symlink() or sha(path/filename)!=expected: raise ValueError("Artifact modified: "+filename)
    return job,path

def verify_voices(path,srt,legacy=False):
    path=Path(path)
    if path.is_symlink() or (path/"manifest.json").is_symlink(): raise ValueError("Symlink voice directory")
    manifest=read(path/"manifest.json"); rows=parse_srt(srt)
    if manifest.get("publication_enabled") is not False or manifest.get("provider")!="supertonic-3-offline" or manifest.get("sdk")!="1.3.1":
        raise ValueError("Invalid offline provenance")
    for key,expected in (("model_revision",PIN),("license_sha256",LICENSE_SHA),("srt_sha256",sha(srt))):
        if key not in manifest and legacy: continue
        if manifest.get(key)!=expected: raise ValueError("Voice provenance mismatch: "+key)
    if len(rows)!=len(manifest.get("cues",[])): raise ValueError("Cue count mismatch")
    hashes={"voices/manifest.json":sha(path/"manifest.json")}
    expected={"manifest.json"}
    for row,record in zip(rows,manifest["cues"]):
        i=row["index"]; wav=path/f"{i:02d}.wav";expected.add(wav.name)
        if wav.is_symlink() or any(row[k]!=record.get(k) for k in ("index","start_ms","end_ms","text")) or record.get("source_text")!=row["text"] or record.get("sha256")!=sha(wav):
            raise ValueError(f"Voice cue mismatch {i}")
        wav_check(wav,row["end_ms"]-row["start_ms"])
        hashes["voices/"+wav.name]=record["sha256"]
    if {p.name for p in path.iterdir()}!=expected: raise ValueError("Unexpected voice artifacts")
    return hashes

def audit_candidate(source,candidate,srt,kind,asr):
    info=video_info(candidate,kind,srt)
    if stream_hash(source)!=stream_hash(candidate): raise ValueError("Video stream differs from source")
    if not any(v["codec_type"]=="audio" for v in probe(candidate)["streams"]): raise ValueError("Candidate missing audio")
    subprocess.run(["ffmpeg","-v","error","-xerror","-i",str(candidate),"-f","null","-"],check=True)
    report=read(asr)
    if report.get("publication_enabled") is not False or report.get("candidate_sha256")!=sha(candidate):
        raise ValueError("ASR report not bound to candidate")
    rows=parse_srt(srt); recognized=report.get("cues",[])
    if len(rows)!=len(recognized) or report.get("cue_count")!=len(rows): raise ValueError("ASR cue count mismatch")
    mismatch=[]; chars=errors=exact=0
    for row,rec in zip(rows,recognized):
        if any(row[k]!=rec.get(k) for k in ("index","start_ms","end_ms","text")) or not isinstance(rec.get("asr"),str):
            raise ValueError("ASR cue identity mismatch")
        a,b=norm(row["text"]),norm(rec["asr"]); d=distance(a,b)
        chars+=len(a); errors+=d; exact+=int(a==b)
        if rec.get("exact_asr") is not (a==b): raise ValueError("Inconsistent ASR exact flag")
        if rec.get("cer")!=round(d/max(1,len(a)),4): raise ValueError("Inconsistent ASR CER")
        if a!=b:
            mismatch.append({"index":row["index"],"start_ms":row["start_ms"],"end_ms":row["end_ms"],
                             "expected":row["text"],"recognized":rec["asr"],"edits":d})
    if exact!=report.get("exact_asr_count"): raise ValueError("Inconsistent ASR summary")
    outside=report.get("outside_cue_words",[])
    if not isinstance(outside,list): raise ValueError("Invalid outside-cue words")
    return {"publication_enabled":False,"candidate_sha256":sha(candidate),"source_video_stream_sha256":stream_hash(source),
            "cue_count":len(rows),"exact_cues":exact,"normalized_characters":chars,"edit_distance":errors,
            "character_match_pct":round(100*(1-errors/max(1,chars)),2),"review_cues":mismatch,
            "outside_cue_words":outside,"reading_alerts":info["reading_alerts"],
            "human_listening_required":True,"facts_verified":False,"assets_verified":False,
            "status":"manual_review_required"}

def adopt(root,topic,voices,candidate,asr,legacy_license=None,legacy_provenance=None):
    # Restores prior private outputs only; it does not claim a fresh model or ASR run.
    legacy=legacy_license is not None
    if legacy:
        if sha(legacy_license)!=LICENSE_SHA or legacy_provenance is None: raise ValueError("Legacy license/provenance required")
        p=read(legacy_provenance)
        if p.get("revision")!=PIN or p.get("sdk")!="supertonic==1.3.1" or p.get("hashes",{}).get("LICENSE")!=LICENSE_SHA:
            raise ValueError("Legacy provenance mismatch")
    with locked(root) as (r,s):
        job,path=resolve_job(r,s,topic)
        if job["stage"]=="manual_review":
            if job["artifact_sha256"].get("candidate.mp4")!=sha(candidate) or job["artifact_sha256"].get("mixed-asr.json")!=sha(asr): raise ValueError("Different candidate already adopted")
            return {"result":"already_adopted","topic":topic,"audit":read(path/"audit.json")}
        if job["stage"]!="queued": raise ValueError("Cannot adopt over a production attempt")
        hashes=verify_voices(voices,path/"captions.srt",legacy)
        audit=audit_candidate(path/"source.mp4",candidate,path/"captions.srt",job["format"],asr)
        for name in ("voices","candidate.mp4","mixed-asr.json","audit.json"):
            if (path/name).exists(): raise ValueError("Unregistered artifact; inspect first")
        with tempfile.TemporaryDirectory(dir=path) as t:
            tmp=Path(t)
            shutil.copytree(voices,tmp/"voices")
            copy_file(candidate,tmp/"candidate.mp4");copy_file(asr,tmp/"mixed-asr.json")
            audit["evidence_origin"]="imported_prior_recognition_not_rerun"
            audit["legacy_voice_provenance"]=legacy
            write(tmp/"audit.json",audit)
            if verify_voices(tmp/"voices",path/"captions.srt",legacy)!=hashes or sha(tmp/"candidate.mp4")!=audit["candidate_sha256"] or sha(tmp/"mixed-asr.json")!=sha(asr):
                raise ValueError("Adopted artifact changed during transfer")
            for name in ("voices","candidate.mp4","mixed-asr.json","audit.json"): (tmp/name).rename(path/name)
        job["artifact_sha256"]={**hashes,**{n:sha(path/n) for n in ("candidate.mp4","mixed-asr.json","audit.json")}}
        job["stage"]="manual_review";event(job,"adopted_prior_outputs",{"review":len(audit["review_cues"])})
        write(r/"ledger.json",s)
        return {"result":"adopted","topic":topic,"audit":audit}

def asr_provenance(root):
    """Require a recorded local pinned ASR manifest; hashes verify bytes, not legal claims."""
    root=Path(root);m=read(root/"model-manifest.json")
    if m.get("repository")!="Systran/faster-whisper-small" or m.get("revision")!="536b0662742c02347bc0e980a01041f333bce120" or m.get("license")!="MIT" or not m.get("license_evidence"):
        raise ValueError("Pinned ASR identity/license evidence required")
    files=m.get("files",{})
    required={"model.bin","config.json","tokenizer.json","vocabulary.txt","README.md"}
    if not required.issubset(files):raise ValueError("Missing ASR model hashes")
    for name in required:
        p=root/name
        if p.is_symlink() or not p.is_file() or sha(p)!=files[name]:raise ValueError("ASR model file mismatch")
    return {"repository":m["repository"],"revision":m["revision"],"license_recorded":m["license"],"manifest_sha256":sha(root/"model-manifest.json")}

def preflight(model_dir=None,asr_dir=None):
    import ctypes.util
    result={"publication_enabled":False,"ffmpeg":bool(shutil.which("ffmpeg")),"ffprobe":bool(shutil.which("ffprobe")),"libseccomp":bool(ctypes.util.find_library("seccomp"))}
    for pkg in ("supertonic","onnxruntime","faster_whisper","numpy"):
        result[pkg+"_installed"]=bool(importlib.util.find_spec(pkg))
    if model_dir:
        try:
            from srt_voice import verify_model
            verify_model(Path(model_dir));result["tts_model_hashes_verified"]=True
        except (OSError,ValueError):result["tts_model_hashes_verified"]=False
    else:result["tts_model_hashes_verified"]=False
    if asr_dir:
        try:result["asr_provenance"]=asr_provenance(asr_dir)
        except (OSError,ValueError,KeyError):result["asr_provenance"]=None
    else:result["asr_provenance"]=None
    result["production_runtime_ready"]=bool(all(result[k] for k in ("ffmpeg","ffprobe","libseccomp","supertonic_installed","onnxruntime_installed","faster_whisper_installed","numpy_installed","tts_model_hashes_verified")) and result["asr_provenance"])
    return result

def execute_stage(root,topic,model_dir=None,asr_dir=None,timeout=1800):
    """One stage per call; locks queue. No automatic retry after ambiguous output."""
    with locked(root) as (r,s):
        job,path=resolve_job(r,s,topic)
        stage=job["stage"]
        if stage=="manual_review": return {"result":"already_review_pending","topic":topic}
        if stage=="blocked": return {"result":"blocked","topic":topic,"reason":job.get("reason")}
        if not job["evidence"].get("production_intake_ready",False) or job["video_info"]["reading_alerts"]:
            return {"result":"preflight_blocked","topic":topic,"reason":"Claim-level citations, asset evidence, review declaration, AI disclosure or caption pacing need review"}
        if stage not in ("queued","voice_running","voiced","muxed","recognized"):
            raise ValueError("Unknown stage")
        event(job,"stage_attempt",stage);write(r/"ledger.json",s)
        def command(script,args):
            subprocess.run([sys.executable,str(HERE/script),*map(str,args)],check=True,timeout=timeout)
        try:
            if stage in ("queued","voice_running"):
                if model_dir is None: return {"result":"needs_local_tts_model","topic":topic}
                if job.get("production_day") is None:
                    today=korea_day()
                    if any(j.get("production_day")==today and j["format"]==job["format"] for j in s["jobs"].values() if j["topic"]!=topic):
                        return {"result":"daily_quota_reached","topic":topic}
                    job["production_day"]=today;write(r/"ledger.json",s)
                vp=path/"voices"
                if (vp/"manifest.json").exists():
                    # Recovery from process crash after manifest finalized.
                    hashes=verify_voices(vp,path/"captions.srt")
                else:
                    cmd=["--model-dir",model_dir,"--srt",path/"captions.srt","--output",vp]
                    if vp.exists():
                        if not (vp/"checkpoint.json").is_file(): raise ValueError("Incomplete voice directory without verified checkpoint")
                        cmd.append("--resume")
                    job["stage"]="voice_running";write(r/"ledger.json",s)
                    command("srt_voice.py",cmd);hashes=verify_voices(vp,path/"captions.srt")
                job["artifact_sha256"].update(hashes);job["stage"]="voiced"
            elif stage=="voiced":
                # Never overwrite an existing candidate after an ambiguous interruption.
                out=path/"candidate.mp4";qa=out.with_suffix(".qa.json")
                if out.exists() or qa.exists(): raise ValueError("Unregistered mux output; inspect before retry")
                command("narration_candidate.py",["--video",path/"source.mp4","--srt",path/"captions.srt","--voices",path/"voices","--output",out])
                q=read(qa)
                if q.get("candidate_sha256")!=sha(out) or q.get("source_sha256")!=sha(path/"source.mp4") or q.get("publication_enabled") is not False or stream_hash(out)!=stream_hash(path/"source.mp4"):
                    raise ValueError("Mux evidence mismatch")
                job["artifact_sha256"].update({n:sha(path/n) for n in ("candidate.mp4","candidate.qa.json")});job["stage"]="muxed"
            elif stage=="muxed":
                if asr_dir is None: return {"result":"needs_local_asr_model","topic":topic}
                provenance=asr_provenance(asr_dir)
                report=path/"mixed-asr.json"
                if report.exists(): raise ValueError("Unregistered ASR output; inspect before retry")
                command("mixed_asr.py",["--video",path/"candidate.mp4","--srt",path/"captions.srt","--model",asr_dir,"--output",report])
                job["artifact_sha256"]["mixed-asr.json"]=sha(report);job["asr_provenance"]=provenance;job["stage"]="recognized"
            elif stage=="recognized":
                audit=audit_candidate(path/"source.mp4",path/"candidate.mp4",path/"captions.srt",job["format"],path/"mixed-asr.json")
                audit["evidence_origin"]="local_pipeline_recognition"
                write(path/"audit.json",audit)
                job["artifact_sha256"]["audit.json"]=sha(path/"audit.json");job["stage"]="manual_review"
        except (OSError,ValueError,subprocess.SubprocessError) as exc:
            # Preserve diagnostic type, not potentially private stderr or paths.
            job["reason"]=type(exc).__name__;job["failed_stage"]=stage
            job["stage"]="blocked";event(job,"stage_failed",job["reason"]);write(r/"ledger.json",s)
            raise
        event(job,"stage_completed",job["stage"]);write(r/"ledger.json",s)
        return {"result":"advanced","topic":topic,"stage":job["stage"]}

def run_ready(root,model_dir=None,asr_dir=None,max_steps=8):
    """Bounded batch; one fresh short and long per Korean day; no automatic publish."""
    if not 1<=max_steps<=8: raise ValueError("max_steps 1–8")
    results=[];excluded=set()
    for _ in range(max_steps):
        with locked(root) as (r,s):
            available=[j for j in s["jobs"].values() if j["topic"] not in excluded and j["stage"] not in ("manual_review","blocked")]
            available.sort(key=lambda j:(j["format"]!="short",j["stage"]=="queued",j["created_at"]))
            if not available:break
            topic=available[0]["topic"]
        result=execute_stage(root,topic,model_dir,asr_dir)
        results.append(result)
        if result["result"]!="advanced":excluded.add(topic)
    return {"publication_enabled":False,"steps":results}

def status(root):
    with locked(root) as (r,s):
        jobs=[]
        for key in s["jobs"]:
            job,path=resolve_job(r,s,key)
            record={k:job[k] for k in ("topic","title","format","stage","publication_enabled")}
            if job["stage"]=="manual_review":
                a=read(path/"audit.json"); record.update({k:a[k] for k in ("cue_count","exact_cues","character_match_pct","evidence_origin")})
                record["review_cues"]=len(a["review_cues"])
            if job.get("reason"):record["reason"]=job["reason"]
            jobs.append(record)
        return {"publication_enabled":False,"published_history_count":len(s["published"]),"jobs":jobs}

def repair_plan(root,topic):
    with locked(root) as (r,s):
        job,path=resolve_job(r,s,topic)
        if job["stage"]!="manual_review": raise ValueError("No completed audit")
        audit=read(path/"audit.json")
        return {"topic":topic,"publication_enabled":False,"candidate_sha256":audit["candidate_sha256"],
                "review_cues":audit["review_cues"],"outside_cue_words":audit["outside_cue_words"],
                "action":"Listen to flagged cues; regenerate only confirmed failures. Never approve from ASR alone."}

def cli():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--root",required=True,type=Path)
    sub=parser.add_subparsers(dest="cmd",required=True)
    p=sub.add_parser("reserve-published");p.add_argument("topic");p.add_argument("video_id")
    p=sub.add_parser("enqueue");p.add_argument("topic");p.add_argument("--title",required=True);p.add_argument("--kind",choices=["short","long"],required=True)
    for k in ("video","srt","evidence"):p.add_argument("--"+k,required=True,type=Path)
    p=sub.add_parser("adopt");p.add_argument("topic")
    for k in ("voices","candidate","asr"):p.add_argument("--"+k,required=True,type=Path)
    p.add_argument("--legacy-license",type=Path);p.add_argument("--legacy-provenance",type=Path)
    p=sub.add_parser("advance");p.add_argument("topic");p.add_argument("--model-dir",type=Path);p.add_argument("--asr-dir",type=Path)
    p=sub.add_parser("run-ready");p.add_argument("--model-dir",type=Path);p.add_argument("--asr-dir",type=Path);p.add_argument("--max-steps",type=int,default=8)
    p=sub.add_parser("preflight");p.add_argument("--model-dir",type=Path);p.add_argument("--asr-dir",type=Path)
    sub.add_parser("status")
    p=sub.add_parser("repair-plan");p.add_argument("topic")
    a=vars(parser.parse_args());cmd=a.pop("cmd")
    fn={"reserve-published":reserve_published,"enqueue":enqueue,"adopt":adopt,"advance":execute_stage,"run-ready":run_ready,"status":status,"repair-plan":repair_plan,"preflight":preflight}[cmd]
    print(json.dumps(preflight(a.get("model_dir"),a.get("asr_dir")) if cmd=="preflight" else fn(**a),ensure_ascii=False,indent=2))
if __name__=="__main__":cli()
