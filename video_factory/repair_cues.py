"""Prepare and merge a narrowly scoped, human-confirmed pronunciation repair.
Synthesis itself is delegated to srt_voice.py; no content or publishing API.
"""
import argparse,json,shutil,tempfile
from pathlib import Path
from narration_candidate import parse_srt, norm, sha, wav_check
from factory_pipeline import verify_voices, PIN, LICENSE_SHA, read, write, private_root

def stamp(ms):
    s,ms=divmod(ms,1000);m,s=divmod(s,60);h,m=divmod(m,60)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"

def check_legacy(license_path,provenance):
    if license_path is None and provenance is None:return False
    if license_path is None or provenance is None or sha(license_path)!=LICENSE_SHA:raise ValueError("Legacy license proof required")
    p=read(provenance)
    if p.get("revision")!=PIN or p.get("sdk")!="supertonic==1.3.1" or p.get("hashes",{}).get("LICENSE")!=LICENSE_SHA:
        raise ValueError("Legacy provenance mismatch")
    return True

def prepare(srt,voices,audit,candidate,indices,reviewer,output,overrides=None,legacy_license=None,legacy_provenance=None):
    srt,voices,audit,candidate,output=map(Path,(srt,voices,audit,candidate,output))
    parent=private_root(output.parent)
    if not parent.is_dir() or parent.stat().st_mode & 0o077:raise PermissionError("Owner-only output parent required")
    if output.exists():raise FileExistsError(output)
    if not isinstance(reviewer,str) or not reviewer.strip():raise ValueError("Human listening confirmation required")
    legacy=check_legacy(legacy_license,legacy_provenance)
    verify_voices(voices,srt,legacy)
    rows=parse_srt(srt);a=read(audit)
    if a.get("publication_enabled") is not False or a.get("candidate_sha256")!=sha(candidate):raise ValueError("Audit not bound to candidate")
    flagged={i["index"]:i for i in a.get("review_cues",[])}
    if not indices or any(type(i) is not int for i in indices) or len(set(indices))!=len(indices):raise ValueError("Confirm distinct cue indices")
    indices=sorted(indices);overrides=overrides or {}
    if any(i not in flagged or not 1<=i<=len(rows) for i in indices):raise ValueError("Only flagged cues may be repaired")
    if any(k not in {str(i) for i in indices} for k in overrides):raise ValueError("Override outside selected cues")
    elapsed=0;lines=[];mapping=[]
    for j,i in enumerate(indices,1):
        row=rows[i-1];f=flagged[i]
        if any(row[k]!=f.get(k if k!="text" else "expected") for k in ("index","start_ms","end_ms","text")):raise ValueError("Audit cue mismatch")
        spoken=overrides.get(str(i),row["text"])
        if not isinstance(spoken,str) or norm(spoken)!=norm(row["text"]) or not spoken.strip() or "\n" in spoken or "\r" in spoken:
            raise ValueError("Pronunciation override must preserve text normalization")
        slot=row["end_ms"]-row["start_ms"]
        mapping.append({"original_index":i,"repair_index":j,"expected":row["text"],"spoken_text":spoken,"slot_ms":slot})
        lines.append(f"{j}\n{stamp(elapsed)} --> {stamp(elapsed+slot)}\n{spoken}");elapsed+=slot
    output.mkdir(mode=0o700,parents=True)
    (output/"repair.srt").write_text("\n\n".join(lines)+"\n",encoding="utf-8")
    plan={"publication_enabled":False,"human_listening_declared_by":reviewer,"candidate_sha256":sha(candidate),
          "original_srt_sha256":sha(srt),"original_manifest_sha256":sha(voices/"manifest.json"),"audit_sha256":sha(audit),
          "repair_srt_sha256":sha(output/"repair.srt"),"legacy_source":legacy,"mapping":mapping}
    write(output/"repair-plan.json",plan)
    return plan

def merge(srt,voices,repair_folder,repair_voices,output,legacy_license=None,legacy_provenance=None):
    srt,voices,repair_folder,repair_voices,output=map(Path,(srt,voices,repair_folder,repair_voices,output))
    parent=private_root(output.parent)
    if not parent.is_dir() or parent.stat().st_mode & 0o077:raise PermissionError("Owner-only output parent required")
    if output.exists():raise FileExistsError(output)
    plan=read(repair_folder/"repair-plan.json");rsrt=repair_folder/"repair.srt"
    if plan.get("publication_enabled") is not False or not plan.get("human_listening_declared_by") or plan.get("original_srt_sha256")!=sha(srt) or plan.get("original_manifest_sha256")!=sha(voices/"manifest.json") or plan.get("repair_srt_sha256")!=sha(rsrt):
        raise ValueError("Repair plan provenance mismatch")
    legacy=check_legacy(legacy_license,legacy_provenance)
    if plan.get("legacy_source") is not legacy:raise ValueError("Legacy proof changed")
    base_hashes=verify_voices(voices,srt,legacy);verify_voices(repair_voices,rsrt)
    base=read(voices/"manifest.json");replacement=read(repair_voices/"manifest.json")
    rows=parse_srt(srt);rrows=parse_srt(rsrt);mapping=plan.get("mapping",[])
    if len(mapping)!=len(rrows) or not mapping:raise ValueError("Empty/wrong repair map")
    selected={}
    for m,rr in zip(mapping,rrows):
        i=m.get("original_index")
        if type(i) is not int or not 1<=i<=len(rows) or i in selected or m.get("repair_index")!=rr["index"]:raise ValueError("Invalid repair map")
        row=rows[i-1]
        if m.get("expected")!=row["text"] or m.get("spoken_text")!=rr["text"] or norm(rr["text"])!=norm(row["text"]) or rr["end_ms"]-rr["start_ms"]!=row["end_ms"]-row["start_ms"] or m.get("slot_ms")!=row["end_ms"]-row["start_ms"]:raise ValueError("Repair cue changed meaning/timing")
        selected[i]=m
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as t:
        tmp=Path(t)/"voices";tmp.mkdir(mode=0o700)
        new=dict(base,publication_enabled=False,transcript_verified=False,model_revision=PIN,license_sha256=LICENSE_SHA,srt_sha256=sha(srt),legacy_source=legacy,repair_plan_sha256=sha(repair_folder/"repair-plan.json"),cues=[])
        for row,old in zip(rows,base["cues"]):
            i=row["index"];dst=tmp/f"{i:02d}.wav"
            if i not in selected:
                shutil.copyfile(voices/dst.name,dst);rec=old
                if sha(dst)!=base_hashes["voices/"+dst.name]:raise ValueError("Unselected cue changed")
            else:
                m=selected[i];j=m["repair_index"];src=repair_voices/f"{j:02d}.wav"
                shutil.copyfile(src,dst);wav_check(dst,row["end_ms"]-row["start_ms"])
                rec=dict(replacement["cues"][j-1],**row,source_text=row["text"],spoken_text=m["spoken_text"],sha256=sha(dst))
            new["cues"].append(rec)
        write(tmp/"manifest.json",new);verify_voices(tmp,srt);tmp.rename(output)
    return {"publication_enabled":False,"changed_cues":sorted(selected),"retained_cues":len(rows)-len(selected),"status":"remix_and_repeat_ASR_required"}

def cli():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest="cmd",required=True)
    for cmd in ("prepare","merge"):
        a=sub.add_parser(cmd)
        for key in ("srt","voices","output"):a.add_argument("--"+key,required=True,type=Path)
        a.add_argument("--legacy-license",type=Path);a.add_argument("--legacy-provenance",type=Path)
        if cmd=="prepare":
            for key in ("audit","candidate"):a.add_argument("--"+key,required=True,type=Path)
            a.add_argument("--indices",type=int,nargs="+",required=True);a.add_argument("--reviewer",required=True);a.add_argument("--overrides",type=Path)
        else:
            a.add_argument("--repair-folder",required=True,type=Path);a.add_argument("--repair-voices",required=True,type=Path)
    a=vars(p.parse_args());cmd=a.pop("cmd")
    if a.get("overrides"):a["overrides"]=read(a["overrides"])
    print(json.dumps((prepare if cmd=="prepare" else merge)(**a),ensure_ascii=False,indent=2))
if __name__=="__main__":cli()
