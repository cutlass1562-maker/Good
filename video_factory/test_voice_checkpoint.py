import tempfile,unittest,wave
from array import array
from pathlib import Path
from narration_candidate import sha
from voice_checkpoint import atomic_json,load_checkpoint,commit_cue,finish

class CheckpointTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.base=Path(self.t.name);self.root=self.base/"voices";self.root.mkdir()
        self.rows=[{"index":1,"start_ms":0,"end_ms":2000,"text":"검사"},{"index":2,"start_ms":2000,"end_ms":4000,"text":"테스트"}]
        self.initial={"publication_enabled":False,"srt_sha256":"fixture","cues":[]}
    def tearDown(self):self.t.cleanup()
    def init(self):return load_checkpoint(self.root,self.initial,self.rows,False)
    def fixture(self,row):
        p=self.base/f'test-{row["index"]}.wav'
        with wave.open(str(p),"wb") as w:
            w.setparams((1,2,24000,0,"NONE","not compressed"));w.writeframes(array('h',[100,-100]*12000).tobytes())
        return p,dict(row,source_text=row["text"],sha256=sha(p))
    def test_initial_checkpoint(self):
        self.init();self.assertEqual(load_checkpoint(self.root,self.initial,self.rows,True)["cues"],[])
    def test_commit_and_resume(self):
        r=self.init();p,rec=self.fixture(self.rows[0]);commit_cue(self.root,r,self.rows[0],rec,p)
        resumed=load_checkpoint(self.root,self.initial,self.rows,True)
        self.assertEqual(resumed["cues"],[rec])
        p,rec=self.fixture(self.rows[1]);commit_cue(self.root,resumed,self.rows[1],rec,p)
        finish(self.root,resumed,self.rows);self.assertTrue((self.root/"manifest.json").is_file())
    def test_crash_after_wav_install_before_commit(self):
        self.init();p,rec=self.fixture(self.rows[0]);atomic_json(self.root/"pending-cue.json",rec);p.rename(self.root/"01.wav")
        r=load_checkpoint(self.root,self.initial,self.rows,True)
        self.assertEqual(r["cues"],[rec]);self.assertFalse((self.root/"pending-cue.json").exists())
    def test_crash_before_install(self):
        self.init();p,rec=self.fixture(self.rows[0]);atomic_json(self.root/"pending-cue.json",rec)
        r=load_checkpoint(self.root,self.initial,self.rows,True);self.assertEqual(r["cues"],[])
    def test_crash_after_commit_before_pending_cleanup(self):
        r=self.init();p,rec=self.fixture(self.rows[0]);commit_cue(self.root,r,self.rows[0],rec,p)
        atomic_json(self.root/"pending-cue.json",rec)
        self.assertEqual(load_checkpoint(self.root,self.initial,self.rows,True)["cues"],[rec])
    def test_corrupt_recovery_refused(self):
        self.init();p,rec=self.fixture(self.rows[0]);atomic_json(self.root/"pending-cue.json",rec);p.rename(self.root/"01.wav")
        (self.root/"01.wav").write_bytes(b"corrupt")
        with self.assertRaises(ValueError):load_checkpoint(self.root,self.initial,self.rows,True)
    def test_unknown_file_preserved(self):
        self.init();f=self.root/"unknown";f.write_bytes(b"keep")
        with self.assertRaises(ValueError):load_checkpoint(self.root,self.initial,self.rows,True)
        self.assertEqual(f.read_bytes(),b"keep")
    def test_provenance_mismatch(self):
        self.init()
        with self.assertRaises(ValueError):load_checkpoint(self.root,dict(self.initial,srt_sha256="other"),self.rows,True)
if __name__=="__main__":unittest.main()
