# Private narration QA

Never use CI to create commercial videos. Run in provisioned private Linux workspace only. Do not commit media, captions, credentials, model weights or private reports. Public publishing is not implemented by these tools.

- Pinned TTS model: supertone-oss-archive/supertonic-3 at aafc6e32416a594460b32413efc49d7fe4ce6d46. Download separately in an authorized preparation step. Model OpenRAIL-M license requires compliance with Attachment A, including intelligible machine-generated content disclosure. SDK: pinned PyPI supertonic==1.3.1 (the archived Git SDK URL returned 404). Model hash verification is in srt_voice.py. Do not silently substitute a model or SDK.
- Requires Linux libseccomp, FFmpeg/FFprobe, local SDK, and local ASR model with applicable license. Runtime model access is local only; sockets are denied before importing third-party ML libraries. Do not run if the isolation check fails.
- `python video_factory/srt_voice.py --model-dir /private/models/tts --srt /private/jobs/captions.srt --output /private/jobs/voices`
- `python video_factory/narration_candidate.py --video /private/jobs/preview.mp4 --srt /private/jobs/captions.srt --voices /private/jobs/voices --output /private/jobs/candidate.mp4 --asr-model /private/models/asr`
- `python video_factory/mixed_asr.py --video /private/jobs/candidate.mp4 --srt /private/jobs/captions.srt --model /private/models/asr --output /private/jobs/mixed-asr.json`
- QA compares normalized spelling (NASA/나사 equivalence, punctuation and whitespace), not a human listening review. Greedy mixed-audio recognition may differ from beam-5 isolated-stem recognition, and word timestamps can cross boundaries. Investigate all differences. Never label either result as publishing approval.
- Candidate keeps source video stream unchanged, tests duration, rejects silence and invalid cue timing, binds WAV hashes to expected captions, and leaves publication disabled. The prior output audio is attenuated rather than replaced.
- Run generic local tests via `PYTHONPATH=video_factory python -m unittest discover -s video_factory -p 'test_*.py'`.
