# MusicGen test job for Kaggle GPU (free tier).
# Generates short instrumental clips from text prompts and saves WAV files
# to the working directory so they can be downloaded as the job output.
import os
import torch
from transformers import AutoProcessor, MusicgenForConditionalGeneration
import scipy.io.wavfile

MODEL = "facebook/musicgen-small"
PROMPTS = [
    ("bgm_gentle_station", "gentle emotional piano and strings, anime background music, a starry train station at night, warm and hopeful"),
    ("bgm_cheerful_travel", "cheerful orchestral anime background music, train journey through the stars, playful and bright"),
    ("bgm_hero_light", "heroic but kind orchestral theme, giant of light protecting a crying monster, brass and strings, emotional"),
]

def main():
    print("cuda:", torch.cuda.is_available())
    if torch.cuda.is_available():
        print("gpu:", torch.cuda.get_device_name(0))
    processor = AutoProcessor.from_pretrained(MODEL)
    model = MusicgenForConditionalGeneration.from_pretrained(MODEL)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = model.to(device)
    sr = model.config.audio_encoder.sampling_rate
    print("sampling_rate:", sr)
    for name, prompt in PROMPTS:
        inputs = processor(text=[prompt], padding=True, return_tensors="pt").to(device)
        with torch.no_grad():
            audio = model.generate(**inputs, max_new_tokens=1000)
        data = audio[0, 0].cpu().numpy()
        out = name + ".wav"
        scipy.io.wavfile.write(out, rate=sr, data=data)
        print("saved:", out, os.path.getsize(out), "bytes")
    print("ALL DONE")

if __name__ == "__main__":
    main()
