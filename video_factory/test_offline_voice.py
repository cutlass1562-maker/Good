import math, tempfile, unittest, wave
from array import array
from pathlib import Path
from offline_voice import cues, generate, model_backend, RATE

def synth_wave(path,seconds,vol):
    values=array('h',(round(vol*math.sin(2*math.pi*440*i/RATE)) for i in range(round(seconds*RATE))))
    with wave.open(str(path),'wb') as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(RATE);w.writeframes(values.tobytes())

class OfflineVoiceTests(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(cues([{'sec':6,'cap':'안녕!\n친구야'}]),[('안녕! 친구야',6)])
        self.assertEqual(cues([{'sec':10,'caps':['가','나']}]),[('가',5),('나',5)])
        self.assertEqual(cues({'publication_enabled':False,'scenes':[{'seconds':3,'text':'테스트'}]}),[('테스트',3)])
    def test_publication_flag(self):
        with self.assertRaises(ValueError):cues({'publication_enabled':True,'scenes':[{'sec':3,'cap':'테스트'}]})
    def test_silence_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/'voices'
            with self.assertRaisesRegex(ValueError,'Silent'):generate([('테스트',3)],out,lambda t,p,s:synth_wave(p,1,0))
            self.assertFalse(out.exists())
    def test_too_long_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/'voices'
            with self.assertRaisesRegex(ValueError,'too long'):generate([('테스트',1)],out,lambda t,p,s:synth_wave(p,3,600))
            self.assertFalse(out.exists())
    def test_valid_mock_never_approved(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/'voices'
            r=generate([('테스트',3)],out,lambda t,p,s:synth_wave(p,1,600))
            self.assertTrue((out/'01.wav').exists())
            self.assertEqual(r['provider'],'unverified_test_backend')
            self.assertFalse(r['transcript_verified'])
            self.assertFalse(r['publication_enabled'])
            self.assertEqual(len(r['cues'][0]['sha256']),64)
    def test_model_missing(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(FileNotFoundError):model_backend(d,'F1')
if __name__=='__main__':unittest.main()
