"""Synthesize demo/narration.json into one WAV per scene with Kokoro (local, offline after first run).

    uv run --python 3.12 --with kokoro --with soundfile --with "misaki[en]" python demo/make_voiceover.py demo/narration.json <outdir>
"""
import json
import re, sys
from pathlib import Path
import numpy as np, soundfile as sf
from kokoro import KPipeline

cfg = json.load(open(sys.argv[1])); out = Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
pipe = KPipeline(lang_code="a")
durations = {}
def speakable(text: str) -> str:
    """Service numbers are read digit by digit ("three one one"), never as a quantity."""
    text = re.sub(r"(?<![\d,])(311|911)(?![\d,])",
                  lambda m: {"311": " three one one", "911": " nine one one"}[m.group(1)], text)
    return re.sub(r"  +", " ", text).strip()


for scene, lines in cfg["scenes"].items():
    for i, line in enumerate(lines):
        spoken = speakable(line.get("say", line["text"]))
        audio = np.concatenate([a for _, _, a in pipe(spoken, voice=cfg["voice"], speed=cfg["speed"])])
        sf.write(out / f"{scene}_{i}.wav", audio, 24000)
        durations[f"{scene}_{i}"] = round(len(audio) / 24000, 2)
json.dump(durations, open(out / "durations.json", "w"), indent=1)
print(durations)
