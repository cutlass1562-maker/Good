import tempfile, unittest, wave
from pathlib import Path
from narration_candidate import parse_srt,norm,distance,wav_check

class CandidateTests(unittest.TestCase):
    def test_valid(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'a.srt'
            p.write_text('1\n00:00:00,000 --> 00:00:03,500\n안녕!\n별이에요.\n',encoding='utf-8')
            self.assertEqual(parse_srt(p)[0]['end_ms'],3500)
    def test_overlap(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'a.srt'
            p.write_text('1\n00:00:00,000 --> 00:00:04,000\n안녕\n\n2\n00:00:03,000 --> 00:00:05,000\n별',encoding='utf-8')
            with self.assertRaises(ValueError):parse_srt(p)
    def test_three_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'a.srt'
            p.write_text('1\n00:00:00,000 --> 00:00:04,000\n안녕\n별\n달',encoding='utf-8')
            with self.assertRaises(ValueError):parse_srt(p)
    def test_normalized_comparison(self):
        self.assertEqual(norm('NASA, 안녕!'),norm('나사 안녕'))
        self.assertNotEqual(norm('소리는 전달되지 않아요'),norm('소리는 전달돼요'))
    def test_distance(self):
        self.assertEqual(distance('달은','달이'),1)
    def test_silent_voice_reject(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'test.wav'
            with wave.open(str(p),'wb') as w:
                w.setparams((1,2,24000,0,'NONE','not compressed'))
                w.writeframes(b'\0\0'*24000)
            with self.assertRaises(ValueError):wav_check(p,2000)
if __name__=='__main__':unittest.main()
