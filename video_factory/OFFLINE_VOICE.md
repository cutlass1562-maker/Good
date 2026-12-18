# Offline Korean voice candidate (zero additional spend)
- Supertonic 3 archive: https://huggingface.co/supertone-oss-archive/supertonic-3
- Archive instructions: https://github.com/supertone-oss-archive/supertonic
- Model license: OpenRAIL-M, separate from the SDK code license; review actual license and comply with permitted uses and restrictions. The archived project is no longer supported. Do not represent a technical test as business-use approval.
- Install exact archived SDK revision and download exact model revision only in a permitted, provisioned environment. Pass a local model directory to offline_voice.py. It uses auto_download=False and does not call a cloud TTS API.
- CI tests only generic Korean sentences and does not upload audio or video artifacts. It is not a production content service.
- Common script formats supported: old {"scenes":[{"seconds":6,"text":"..."}],"publication_enabled":false}, short [{"sec":6,"cap":"..."}], long [{"sec":12,"caps":["...","..."]}].
- Example after the local model and license have been provisioned:
  python video_factory/offline_voice.py --model-dir /private/models/tts --script /private/jobs/scenes.json --output /private/jobs/voices
- The generated manifest records source strings, duration, RMS and hash of each WAV. These are technical gates only; the manifest explicitly leaves transcript_verified and publication_enabled false. Actual ASR comparison and listening review are required before mux/publish.
- Missing model, silence, out-of-slot duration, invalid script or overwrite are hard failures; no paid fallback or truncation.
- Never store user drafts, generated media, keys or model weights in this public repo.
