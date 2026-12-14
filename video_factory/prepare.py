"""Prepare pilot subtitles and validate basic production constraints.
Timing is provisional until narration is measured; never authorizes publication.
"""
import json
from pathlib import Path
from decimal import Decimal
ROOT = Path(__file__).resolve().parent
def prepare():
    policy = json.loads((ROOT / "policy.json").read_text(encoding="utf-8"))
    pilot = json.loads((ROOT / "moon_pilot.json").read_text(encoding="utf-8"))
    if policy.get("publication_enabled") is not False or pilot.get("publication_enabled") is not False:
        raise ValueError("Publication must remain disabled")
    scenes = pilot["scenes"]
    duration = sum(s["seconds"] for s in scenes)
    if not 30 <= duration <= 60:
        raise ValueError("Invalid duration")
    expected = Decimal("0.3") * Decimal("9.8") / Decimal("1.62")
    if abs(expected - Decimal(str(pilot["calculation"]["moon_jump_m"]))) > Decimal("0.001"):
        raise ValueError("Calculation mismatch")
    def stamp(t):
        return f"{t//3600:02d}:{t//60%60:02d}:{t%60:02d},000"
    blocks = []
    t = 0
    for i,s in enumerate(scenes,1):
        if not isinstance(s["seconds"],int) or s["seconds"] <= 0 or not s["text"].strip():
            raise ValueError("Invalid scene")
        blocks.append(f'{i}\n{stamp(t)} --> {stamp(t+s["seconds"])}\n{s["text"]}')
        t += s["seconds"]
    out = ROOT / "draft_output"
    out.mkdir(exist_ok=True)
    (out / "moon.srt").write_text("\n\n".join(blocks)+"\n",encoding="utf-8")
    report = {"duration_seconds":duration,"scene_count":len(scenes),"calculation_check":"passed","subtitle_text_origin":"pilot script","timing":"provisional","source_verification":"not performed by this script","audio_alignment":"pending","visual_review":"pending","publication_enabled":False}
    (out / "report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False))
if __name__ == "__main__":
    prepare()
