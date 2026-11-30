# Singing test on Kaggle GPU: ACE-Step (open source, free) generates a sung
# song from lyrics. Test piece: insert song "Moji ga Hikaru Yoru" (Hoshika's song).
# Install route: PyPI has no "acestep", so install from the official GitHub repo.
import os, sys, subprocess

os.environ["ACE_PIPELINE_DTYPE"] = "float16"  # T4 has no bfloat16; use float16

subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "--no-deps",
                       "git+https://github.com/ace-step/ACE-Step.git"])
for pkg in ["spacy", "diffusers", "loguru", "pypinyin", "hangul-romanize",
            "num2words", "cutlet", "fugashi[unidic-lite]", "peft", "accelerate", "py3langid==0.3.0",
            "soundfile"]:
    rc = subprocess.call([sys.executable, "-m", "pip", "install", "-q", pkg])
    print("install", pkg, "->", rc, flush=True)

import torch
print("cuda:", torch.cuda.is_available())
if torch.cuda.is_available():
    print("gpu:", torch.cuda.get_device_name(0))

from acestep.pipeline_ace_step import ACEStepPipeline

pipe = ACEStepPipeline(device_id=0)

style = "emotional anime insert song, young female vocal, piano and strings, hopeful crescendo, Japanese anime song"
lyrics = """[verse]
読めなかった、光る文字
心の中で、ざわめく
一文字ずつ、声に出したら
世界が、開いてゆく

[chorus]
言葉は翼、知識は光
誰のものでも、ない
みんなのもの、だから届ける
星の海を、越えて
"""

result = pipe(
    format="wav",
    audio_duration=45.0,
    prompt=style,
    lyrics=lyrics,
    infer_step=60,
    save_path="/kaggle/working/singing_test.wav",
)
print("RESULT TYPE:", type(result))
if os.path.exists("/kaggle/working/singing_test.wav"):
    print("saved: singing_test.wav", os.path.getsize("/kaggle/working/singing_test.wav"), "bytes")
else:
    print("NO FILE SAVED; result:", str(result)[:500])
print("ALL DONE")
