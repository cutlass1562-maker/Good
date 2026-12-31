import sys
"""Software tests with synthetic non-content fixtures; never create commercial media in CI."""
import json, os, shutil, subprocess, tempfile, unittest, wave
from pathlib import Path
from unittest.mock import patch
from array import array
import factory_pipeline as fp
from narration_candidate import parse_srt,sha,norm,distance

class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.base=Path(cls.tmp.name)
        cls.video=cls.base/"source.mp4";cls.candidate=cls.base/"candidate.mp4"
        # Diagnostic color and silence, no speech or music. Actual FFmpeg exercises probe and mux.
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=c=black:s=64x96:r=1:d=30","-c:v","libx264","-pix_fmt","yuv420p",str(cls.video)],check=True)
        subprocess.run(["ffmpeg","-v","error","-i",str(cls.video),"-f","lavfi","-i","anullsrc=r=24000:cl=mono","-map","0:v:0","-map","1:a:0","-c:v","copy","-c:a","aac","-t","30",str(cls.candidate)],check=True)
        cls.srt=cls.base/"captions.srt";cls.srt.write_text("1\n00:00:00,000 --> 00:00:15,000\n테스트 문장\n\n2\n00:00:15,000 --> 00:00:30,000\n두 번째 검사\n",encoding="utf-8")
        cls.ev=cls.base/"evidence.json"
        cls.evidence={"sources":[{"url":"https://example.com/a","claim":"fixture","organization":"Fixture A"},{"url":"https://example.org/b","claim":"fixture","organization":"Fixture B"}],
            "claims":[{"text":"fixture","classification":"fact","source_indices":[0,1]}],"assets":[{"name":"fixture","license":"test-only","origin":"software test","license_evidence":"fixture"}],"review":{"facts_checked":True,"assets_checked":True,"reviewer":"test"},"ai_disclosure_prepared":True}
        cls.ev.write_text(json.dumps(cls.evidence))
        cls.voices=cls.base/"voices";cls.voices.mkdir()
        rows=parse_srt(cls.srt); records=[]
        for row in rows:
            path=cls.voices/f'{row["index"]:02d}.wav'
            # Non-audio diagnostic arithmetic fixture only, not a narration claim.
            with wave.open(str(path),"wb") as w:
                w.setparams((1,2,24000,0,"NONE","not compressed"));w.writeframes(array('h',[100,-100]*12000).tobytes())
            records.append(dict(row,source_text=row["text"],sha256=sha(path)))
        (cls.voices/"manifest.json").write_text(json.dumps({"provider":"supertonic-3-offline","sdk":"1.3.1","model_revision":fp.PIN,"license_sha256":fp.LICENSE_SHA,"srt_sha256":sha(cls.srt),"publication_enabled":False,"cues":records}))
        cls.asr=cls.base/"asr.json";results=[]
        for i,row in enumerate(rows):
            recognized=row["text"] if i==0 else "틀린 검사"
            a,b=norm(row["text"]),norm(recognized)
            results.append(dict(row,asr=recognized,exact_asr=a==b,cer=round(distance(a,b)/max(1,len(a)),4)))
        cls.asr.write_text(json.dumps({"publication_enabled":False,"candidate_sha256":sha(cls.candidate),"cue_count":2,"exact_asr_count":1,"cues":results,"outside_cue_words":[]}))
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def setUp(self):
        self.work=tempfile.TemporaryDirectory();self.root=Path(self.work.name)/"factory"
        self.env=patch.dict(os.environ,{"CI":"false","GITHUB_ACTIONS":"false","GITLAB_CI":"false"});self.env.start()
    def tearDown(self):self.env.stop();self.work.cleanup()
    def enqueue(self,topic="test-topic",**kw):
        return fp.enqueue(self.root,topic,kw.get("title","Fixture"),kw.get("kind","short"),kw.get("video",self.video),kw.get("srt",self.srt),kw.get("evidence",self.ev))
    def adopt(self,topic="test-topic",**kw):
        self.enqueue(topic);return fp.adopt(self.root,topic,kw.get("voices",self.voices),kw.get("candidate",self.candidate),kw.get("asr",self.asr))
    def test_01_register_idempotent(self):
        self.assertEqual(self.enqueue()["result"],"registered")
        self.assertEqual(self.enqueue()["result"],"already_registered")
    def test_02_published_topic_blocked(self):
        fp.reserve_published(self.root,"test-topic","abcdefghijk")
        with self.assertRaisesRegex(ValueError,"Already-published"):self.enqueue()
    def test_03_duplicate_source(self):
        self.enqueue()
        with self.assertRaisesRegex(ValueError,"Duplicate"):self.enqueue("another-topic")
    def test_04_changed_title(self):
        self.enqueue()
        with self.assertRaises(ValueError):self.enqueue(title="Other")
    def test_05_invalid_topic(self):
        with self.assertRaises(ValueError):self.enqueue("../escape")
    def test_06_format_rejected(self):
        with self.assertRaises(ValueError):self.enqueue(kind="long")
    def test_07_git_root_rejected(self):
        self.root.mkdir();(self.root/".git").mkdir()
        with self.assertRaises(RuntimeError):fp.status(self.root)
    def test_08_ci_rejected(self):
        with patch.dict(os.environ,{"CI":"true"}):
            with self.assertRaises(RuntimeError):fp.status(self.root)
    def test_09_insecure_root_rejected(self):
        self.root.mkdir(mode=0o755);self.root.chmod(0o755)
        with self.assertRaises(PermissionError):fp.status(self.root)
    def test_10_bad_evidence_url(self):
        with self.assertRaises(ValueError):fp.source_summary({"sources":[{"url":"file:///tmp/secret","claim":"x"}]})
    def test_11_evidence_intake(self):
        a=fp.source_summary(self.evidence)
        self.assertTrue(a["production_intake_ready"]);self.assertFalse(a["facts_verified"])
        b=dict(self.evidence,claims=[{"text":"x","classification":"fact","source_indices":[0]}])
        self.assertFalse(fp.source_summary(b)["production_intake_ready"])
    def test_12_input_mutation(self):
        self.enqueue();(self.root/"jobs/test-topic/captions.srt").write_text("changed")
        with self.assertRaisesRegex(ValueError,"Immutable"):fp.status(self.root)
    def test_13_adopt_real_ffmpeg(self):
        r=self.adopt(); self.assertEqual(r["audit"]["exact_cues"],1)
        self.assertEqual(len(r["audit"]["review_cues"]),1)
        self.assertEqual(r["audit"]["evidence_origin"],"imported_prior_recognition_not_rerun")
        self.assertEqual(fp.adopt(self.root,"test-topic",self.voices,self.candidate,self.asr)["result"],"already_adopted")
        self.assertEqual(fp.status(self.root)["jobs"][0]["stage"],"manual_review")
    def test_14_artifact_mutation(self):
        self.adopt();(self.root/"jobs/test-topic/voices/01.wav").write_bytes(b"bad")
        with self.assertRaisesRegex(ValueError,"Artifact modified"):fp.status(self.root)
    def test_15_wrong_asr_binding(self):
        bad=Path(self.work.name)/"asr.json";r=fp.read(self.asr);r["candidate_sha256"]="0"*64;bad.write_text(json.dumps(r))
        with self.assertRaisesRegex(ValueError,"not bound"):self.adopt(asr=bad)
    def test_16_fake_report_score(self):
        bad=Path(self.work.name)/"asr.json";r=fp.read(self.asr);r["exact_asr_count"]=2;bad.write_text(json.dumps(r))
        with self.assertRaisesRegex(ValueError,"summary"):self.adopt(asr=bad)
    def test_17_repair_only_failed(self):
        self.adopt()
        plan=fp.repair_plan(self.root,"test-topic")
        self.assertEqual([r["index"] for r in plan["review_cues"]],[2])
        self.assertFalse(plan["publication_enabled"])
    def test_18_missing_model_does_not_run(self):
        self.enqueue()
        self.assertEqual(fp.execute_stage(self.root,"test-topic")["result"],"needs_local_tts_model")
        self.assertEqual(fp.status(self.root)["jobs"][0]["stage"],"queued")
    def test_19_batch_bounded(self):
        self.enqueue()
        self.assertEqual(len(fp.run_ready(self.root,max_steps=8)["steps"]),1)
        with self.assertRaises(ValueError):fp.run_ready(self.root,max_steps=9)
    def test_20_review_pending_never_publishes(self):
        self.adopt()
        self.assertEqual(fp.execute_stage(self.root,"test-topic")["result"],"already_review_pending")
        self.assertFalse(fp.status(self.root)["publication_enabled"])
    def test_21_legacy_voice_manifest_requires_proof(self):
        d=Path(self.work.name)/"voices";shutil.copytree(self.voices,d)
        m=fp.read(d/"manifest.json");m.pop("model_revision");(d/"manifest.json").write_text(json.dumps(m))
        with self.assertRaisesRegex(ValueError,"provenance"):fp.verify_voices(d,self.srt)
    def test_22_inconsistent_voice_timing(self):
        d=Path(self.work.name)/"voices";shutil.copytree(self.voices,d)
        m=fp.read(d/"manifest.json");m["cues"][0]["end_ms"]+=1;(d/"manifest.json").write_text(json.dumps(m))
        with self.assertRaisesRegex(ValueError,"cue mismatch"):fp.verify_voices(d,self.srt)
    def test_23_intake_source_review_pending(self):
        ev=Path(self.work.name)/"ev.json";ev.write_text(json.dumps(dict(self.evidence,review={})))
        self.enqueue(evidence=ev)
        self.assertEqual(fp.execute_stage(self.root,"test-topic")["result"],"preflight_blocked")
    def test_24_daily_quota(self):
        self.enqueue()
        # Simulate a prior production day entry without executing a model.
        with fp.locked(self.root) as (r,s):
            s["jobs"]["prior-topic"]={"topic":"prior-topic","format":"short","production_day":fp.korea_day()}
            fp.write(r/"ledger.json",s)
        self.assertEqual(fp.execute_stage(self.root,"test-topic",model_dir="/no-model")["result"],"daily_quota_reached")
    def test_25_asr_manifest_hashes(self):
        d=Path(self.work.name)/"asr-model";d.mkdir()
        names=("model.bin","config.json","tokenizer.json","vocabulary.txt","README.md")
        for n in names:(d/n).write_text("diagnostic fixture")
        m={"repository":"Systran/faster-whisper-small","revision":"536b0662742c02347bc0e980a01041f333bce120","license":"MIT","license_evidence":"fixture only","files":{n:sha(d/n) for n in names}}
        (d/"model-manifest.json").write_text(json.dumps(m))
        self.assertEqual(fp.asr_provenance(d)["license_recorded"],"MIT")
        (d/"model.bin").write_text("changed")
        with self.assertRaises(ValueError):fp.asr_provenance(d)
    def test_26_preflight_no_models(self):
        result=fp.preflight()
        self.assertFalse(result["production_runtime_ready"])
        self.assertFalse(result["publication_enabled"])
    def test_27_direct_cli_ci_guard(self):
        args=[sys.executable,str(fp.HERE/"srt_voice.py"),"--model-dir","unused","--srt","unused","--output",str(self.root/"voices")]
        proc=subprocess.run(args,env=dict(os.environ,CI="true"),capture_output=True,text=True)
        self.assertNotEqual(proc.returncode,0)
        self.assertIn("CI is for software tests only",proc.stderr)
if __name__=="__main__":unittest.main()
