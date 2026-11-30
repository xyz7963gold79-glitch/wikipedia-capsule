# Dedicated accompaniment for "Moji ga Hikaru Yoru" (D major), frame-synced to the vocal.
import sys
sys.path.insert(0, "/home/hatch/workspace/music-tool/diffsinger")
import ds_render as R
import numpy as np
import soundfile as sf

SR = 44100
HOP = 512
groups = R.build_groups(8)
total_frames = sum(g[2] for g in groups)
N = total_frames * HOP
out = np.zeros((N, 2), dtype=np.float64)

CH = {  # chord: (pad tones, bass root)
    "D":  ([50, 54, 57], 38),
    "Em": ([52, 55, 59], 40),
    "Bm": ([47, 50, 54], 35),
    "G":  ([43, 47, 50], 31),
    "A":  ([45, 49, 52], 33),
}
PLAN = [  # per line: [(chord, morae), ...]
    [("D",2),("Em",2),("Bm",2),("G",2),("A",2),("D",1)],
    [("Bm",2),("G",2),("D",2),("Em",2),("A",2),("Bm",1)],
    [("G",2),("D",2),("A",2),("Bm",2),("G",2),("A",2),("D",1)],
    [("G",2),("D",2),("Bm",2),("A",2),("D",2)],
    [("D",2),("Bm",2),("G",2),("A",2),("D",2),("Bm",2),("G",2)],
    [("Bm",2),("G",2),("A",2),("D",2),("D",1)],
    [("G",2),("D",2),("Bm",2),("G",2),("A",2),("D",2),("D",1)],
    [("G",2),("D",2),("A",2),("D",3)],
]

def freq(m):
    return 440.0 * 2 ** ((m - 69) / 12.0)

def add_tone(start_s, dur_s, midi, gain, pan=0.0, harmonics=(1.0,), decay=None, attack=0.01):
    i0 = int(start_s * SR); i1 = min(N, int((start_s + dur_s) * SR))
    if i1 <= i0: return
    t = np.arange(i1 - i0) / SR
    sig = np.zeros_like(t)
    for h, a in enumerate(harmonics, start=1):
        sig += a * np.sin(2 * np.pi * freq(midi) * h * t)
    env = np.ones_like(t)
    if decay:
        env = np.exp(-t / decay)
    else:
        a_n = max(1, int(attack * SR)); r_n = max(1, int(0.4 * SR))
        env[:a_n] = np.linspace(0, 1, a_n)
        if r_n < len(env): env[-r_n:] *= np.linspace(1, 0, r_n)
    sig = sig * env * gain
    out[i0:i1, 0] += sig * np.sqrt((1 - pan) / 2) * np.sqrt(2)
    out[i0:i1, 1] += sig * np.sqrt((1 + pan) / 2) * np.sqrt(2)

# walk the timeline: notes with their line index
notes = []  # (line_idx, start_frame, dur_frames, midi)
frame = 0
li = -1
for phs, midi, frames in groups:
    if phs in (["SP"], ["AP"]):
        if li < 0: li = 0
        frame += frames
        continue
    notes.append((li, frame, frames, midi))
    frame += frames
    # detect line end: next group handling is implicit; count notes per line below
# rebuild line assignment by counting notes per line
notes = []
frame = 0
note_counts = [len(line) for line in R.LINES]
cur_line = 0; in_line = 0
for phs, midi, frames in groups:
    if phs in (["SP"], ["AP"]):
        frame += frames
        continue
    notes.append((cur_line, frame, frames, midi))
    frame += frames
    in_line += 1
    if in_line == note_counts[cur_line]:
        cur_line += 1; in_line = 0

# chord segments per line
for line_idx, plan in enumerate(PLAN):
    line_notes = [n for n in notes if n[0] == line_idx]
    idx = 0
    for chord, cnt in plan:
        seg_notes = line_notes[idx:idx + cnt]
        if not seg_notes: break
        start_f = seg_notes[0][1]
        end_f = seg_notes[-1][1] + seg_notes[-1][2]
        start_s, dur_s = start_f * HOP / SR, (end_f - start_f) * HOP / SR
        tones, bass = CH[chord]
        for k, tn in enumerate(tones):
            add_tone(start_s, dur_s + 0.3, tn, 0.055, pan=(-0.25 if k % 2 == 0 else 0.25),
                     harmonics=(1.0, 0.45, 0.2, 0.08), attack=0.35)
        add_tone(start_s, dur_s + 0.3, tones[0] + 12, 0.02, pan=0.0, harmonics=(1.0, 0.3), attack=0.35)
        add_tone(start_s, dur_s, bass, 0.16, pan=0.0, harmonics=(1.0, 0.55, 0.2), attack=0.03)
        idx += cnt

# arpeggio per mora + music box decoration
arp_pat = [0, 2, 1, 2]
for line_idx, plan in enumerate(PLAN):
    line_notes = [n for n in notes if n[0] == line_idx]
    idx = 0; step = 0
    for chord, cnt in plan:
        tones, _ = CH[chord]
        for j in range(cnt):
            if idx + j >= len(line_notes): break
            _, sf_, df_, _ = line_notes[idx + j]
            tn = tones[arp_pat[step % 4]] + 24
            add_tone(sf_ * HOP / SR, 0.5, tn, 0.075, pan=(-0.22 if step % 2 == 0 else 0.22),
                     harmonics=(1.0, 0.4), decay=0.16)
            step += 1
        idx += cnt
for (line_idx, sf_, df_, midi) in notes:
    start_s = sf_ * HOP / SR
    if line_idx >= 4:  # chorus: music box doubles the melody an octave up, quietly
        add_tone(start_s, df_ * HOP / SR, midi + 12, 0.045, pan=0.12, harmonics=(1.0, 0.25), decay=0.45)
    # line-start sparkle for every line
for line_idx in range(8):
    first = [n for n in notes if n[0] == line_idx][:3]
    for (_, sf_, df_, midi) in first:
        add_tone(sf_ * HOP / SR, 1.0, midi + 12, 0.05, pan=-0.1, harmonics=(1.0, 0.25), decay=0.5)

out = np.tanh(out * 1.1)
peak = np.abs(out).max()
out = out / peak * 0.7
sf.write("/home/hatch/workspace/music-tool/diffsinger/work/backing.wav", out.astype(np.float32), SR)
print("backing saved:", out.shape, f"{N/SR:.1f}s")
