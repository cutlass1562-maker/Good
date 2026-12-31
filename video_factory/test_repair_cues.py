import json,tempfile,unittest,wave,os
from pathlib import Path
from array import array
from unittest.mock import patch
from narration_candidate import parse_srt,sha
from factory_pipeline import PIN,LICENSE_SHA
from repair_cues import prepare,merge

class RepairTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.env=patch.dict(os.environ,{"CI":"false","GITHUB_ACTIONS":"false","GITLAB_CI":"false"});self.env.start()
        self.srt=self.root/"captions.srt";self.srt.write_text("1\n00:00:00,000 --> 00:00:03,000\n별이에요.\n\n2\n00:00:03,000 --> 00:00:06,000\nNASA의 소식\n",encoding="utf-8")
        self.voices=self.root/"voices";self.make_voices(self.srt,self.voices,100)
        self.candidate=self.root/"candidate.bin";self.candidate.write_bytes(b"test-fixture-only")
        self.audit=self.root/"audit.json";self.audit.write_text(json.dumps({"publication_enabled":False,"candidate_sha256":sha(self.candidate),"review_cues":[{"index":2,"start_ms":3000,"end_ms":6000,"expected":"NASA의 소식","recognized":"나스의 소식"}]}))
        self.plan=self.root/"repair"
    def tearDown(self):self.env.stop();self.tmp.cleanup()
    def make_voices(self,srt,directory,signal):
        directory.mkdir();items=[]
        for row in parse_srt(srt):
            p=directory/f'{row["index"]:02d}.wav'
            with wave.open(str(p),"wb") as w:
                w.setparams((1,2,24000,0,"NONE","not compressed"));w.writeframes(array('h',[signal,-signal]*12000).tobytes())
            items.append(dict(row,source_text=row["text"],sha256=sha(p)))
        (directory/"manifest.json").write_text(json.dumps({"provider":"supertonic-3-offline","sdk":"1.3.1","model_revision":PIN,"license_sha256":LICENSE_SHA,"srt_sha256":sha(srt),"publication_enabled":False,"cues":items}))
    def prepare(self,indices=[2],reviewer="test-only",overrides=None):
        return prepare(self.srt,self.voices,self.audit,self.candidate,indices,reviewer,self.plan,overrides)
    def test_only_confirmed_cue(self):
        p=self.prepare(overrides={"2":"나사의 소식"});self.assertEqual(len(p["mapping"]),1)
        self.assertEqual(parse_srt(self.plan/"repair.srt")[0]["text"],"나사의 소식")
    def test_unflagged_rejected(self):
        with self.assertRaises(ValueError):self.prepare(indices=[1])
    def test_meaning_change_rejected(self):
        with self.assertRaises(ValueError):self.prepare(overrides={"2":"다른 사실"})
    def test_no_review_rejected(self):
        with self.assertRaises(ValueError):self.prepare(reviewer="")
    def test_merge_preserves_other_hashes(self):
        self.prepare(overrides={"2":"나사의 소식"})
        rv=self.root/"replacement";self.make_voices(self.plan/"repair.srt",rv,200)
        out=self.root/"merged";r=merge(self.srt,self.voices,self.plan,rv,out)
        self.assertEqual(r["changed_cues"],[2]);self.assertEqual(r["retained_cues"],1)
        self.assertEqual(sha(out/"01.wav"),sha(self.voices/"01.wav"))
        self.assertEqual(sha(out/"02.wav"),sha(rv/"01.wav"))
        self.assertNotEqual(sha(out/"02.wav"),sha(self.voices/"02.wav"))
        self.assertFalse(json.loads((out/"manifest.json").read_text())["transcript_verified"])
    def test_modified_repair_srt_rejected(self):
        self.prepare();rv=self.root/"replacement";self.make_voices(self.plan/"repair.srt",rv,200)
        (self.plan/"repair.srt").write_text("changed")
        with self.assertRaises(ValueError):merge(self.srt,self.voices,self.plan,rv,self.root/"merged")
if __name__=="__main__":unittest.main()
