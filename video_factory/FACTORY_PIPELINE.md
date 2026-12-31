# Private offline production queue

The queue starts with an **already rendered** MP4 and reviewed SRT. It does not discover topics, generate visual assets, upload videos, or verify scientific truth by itself. Never run commercial production on CI. CI may exercise synthetic fixtures only. Keep the existing product engine unchanged.

## Local setup
Use Linux, FFmpeg/ffprobe, libseccomp, Python and locally installed Supertonic 1.3.1, ONNX Runtime, NumPy and faster-whisper. Keep pinned model files and license records locally. The TTS file hashes are in srt_voice.py. ASR requires model-manifest.json with repository Systran/faster-whisper-small, revision 536b0662742c02347bc0e980a01041f333bce120, license MIT, license_evidence, and a files mapping of SHA-256 hashes for model.bin, config.json, tokenizer.json, vocabulary.txt, README.md. Record real acquisition and license evidence; hashes are integrity checks, not independent license certification.

Use a private owner-only directory outside all Git worktrees, including ancestors. Never upload inputs, voices, reports, ledgers, model files or credentials to the repository.
```sh
umask 077
ROOT="$HOME/private-video-factory"
mkdir -p "$ROOT"; chmod 700 "$ROOT"
python factory_pipeline.py --root "$ROOT" preflight --model-dir /private/tts --asr-dir /private/asr
python factory_pipeline.py --root "$ROOT" reserve-published existing-topic abcdefghijk
python factory_pipeline.py --root "$ROOT" enqueue new-topic --title "Reviewed title" --kind short --video /private/source.mp4 --srt /private/captions.srt --evidence /private/evidence.json
python factory_pipeline.py --root "$ROOT" run-ready --model-dir /private/tts --asr-dir /private/asr
python factory_pipeline.py --root "$ROOT" status
python factory_pipeline.py --root "$ROOT" repair-plan new-topic
```
The example ID and paths are placeholders, not real publication evidence. Use the real publication history before enqueueing. Exact topic, script and source-video duplicate matching is not semantic deduplication. One fresh short and long per Korea calendar day; batch max 8 stage advances. Missing evidence, models or unsafe timing blocks work. No paid fallback. Voice checkpoints recover verified completed cues after interruption; ambiguous mux/ASR state and explicit failures stop for inspection. A reviewed intake includes sources with HTTPS URL, claim note and organization, claims with text/classification and two distinct organization/host source_indices (zero-based), assets with name/license/origin/license_evidence, review with facts_checked/assets_checked/reviewer, and ai_disclosure_prepared. These are human declarations, not independent factual or rights clearance.

## Existing work
Use enqueue and then adopt with --voices, --candidate, --asr, and if needed --legacy-license and --legacy-provenance. It validates the existing stems, source/candidate stream identity, decode and previous recognition report without resynthesis; provenance explicitly records that ASR was not rerun.
For selected corrections use repair_cues.py prepare only after real human listening, with --indices and --reviewer; optional overrides may only change normalized-equivalent pronunciation. Synthesize repair.srt into a new private folder, then repair_cues.py merge with original SRT/voices, repair folder and replacement voices. Use --help for exact flags. Remux to a new file and independently repeat mixed ASR. Nothing is approved or published by this tool. Human review of all audio, captions, assets and claims remains necessary.

Run software tests locally: python -m unittest discover -v from video_factory. Tests use synthetic diagnostic fixtures and do not demonstrate full production inference.
