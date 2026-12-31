"""Atomic per-cue checkpoint and write-ahead recovery. Private local files only."""
import json, os, tempfile
from pathlib import Path
from narration_candidate import sha,wav_check

def atomic_json(path,obj):
    path=Path(path);fd,name=tempfile.mkstemp(prefix=".checkpoint-",dir=path.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            json.dump(obj,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)

def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))

def check_record(root,row,record):
    path=Path(root)/f'{row["index"]:02d}.wav'
    if path.is_symlink() or any(record.get(k)!=v for k,v in row.items()) or record.get("source_text")!=row["text"] or sha(path)!=record.get("sha256"):
        raise ValueError("Checkpoint cue mismatch")
    wav_check(path,row["end_ms"]-row["start_ms"])

def load_checkpoint(root,initial,rows,resume):
    root=Path(root);check=root/"checkpoint.json";pending=root/"pending-cue.json"
    if (root/"manifest.json").exists():raise FileExistsError("Voice manifest already complete")
    if not resume:
        if any(root.iterdir()):raise ValueError("Expected empty new voice directory")
        atomic_json(check,initial)
    saved=read(check)
    if any(saved.get(k)!=v for k,v in initial.items() if k!="cues"):raise ValueError("Checkpoint provenance mismatch")
    records=saved.get("cues")
    if not isinstance(records,list) or len(records)>len(rows):raise ValueError("Invalid checkpoint")
    for row,rec in zip(rows,records):check_record(root,row,rec)
    if pending.exists():
        rec=read(pending);i=rec.get("index")
        if type(i) is not int or not 1<=i<=len(rows):raise ValueError("Invalid pending cue")
        path=root/f"{i:02d}.wav"
        if i==len(records):
            # Checkpoint was committed, but journal cleanup was interrupted.
            if records[-1]!=rec:raise ValueError("Pending journal conflicts with checkpoint")
            check_record(root,rows[i-1],rec);pending.unlink()
        elif i==len(records)+1:
            if path.exists():
                check_record(root,rows[i-1],rec)
                records.append(rec);atomic_json(check,saved)
            # If WAV was not installed, a rerender is necessary only for this cue.
            pending.unlink()
        else:raise ValueError("Unexpected pending cue position")
    expected={"checkpoint.json",*(f"{r['index']:02d}.wav" for r in records)}
    # Never destroy unknown or unregistered data. Retain for explicit inspection.
    if {p.name for p in root.iterdir()}!=expected:raise ValueError("Unregistered checkpoint output; inspect before resume")
    return saved

def commit_cue(root,report,row,record,staged_wav):
    root=Path(root);check=root/"checkpoint.json";pending=root/"pending-cue.json"
    if row["index"]!=len(report["cues"])+1 or any(record.get(k)!=v for k,v in row.items()):
        raise ValueError("Cue order or identity mismatch")
    staged=Path(staged_wav);target=root/f'{row["index"]:02d}.wav'
    if target.exists() or pending.exists():raise FileExistsError("Unexpected pending output")
    if record.get("source_text")!=row["text"] or sha(staged)!=record.get("sha256"):raise ValueError("Staged WAV mismatch")
    wav_check(staged,row["end_ms"]-row["start_ms"])
    # Journal precedes WAV installation. A crash can recover a complete WAV by hash.
    atomic_json(pending,record)
    os.rename(staged,target)
    report["cues"].append(record);atomic_json(check,report)
    pending.unlink()

def finish(root,report,rows):
    root=Path(root)
    if len(report["cues"])!=len(rows) or (root/"pending-cue.json").exists():raise ValueError("Incomplete cues")
    for row,rec in zip(rows,report["cues"]):check_record(root,row,rec)
    (root/"checkpoint.json").rename(root/"manifest.json")
