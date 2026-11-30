# Piano-centred accompaniment for "Moji ga Hikaru Yoru", frame-synced to the vocal.
# The piano supports the vocal harmony and answers in the gaps (fills).
import sys
sys.path.insert(0, "/home/hatch/workspace/music-tool/diffsinger")
import ds_render as R

SR = 44100; HOP = 512
groups = R.build_groups(8, "lead")
total_frames = sum(g[2] for g in groups)

CH = {"D": ([50,54,57], 50), "Em": ([52,55,59], 52), "Bm": ([47,50,54], 47),
      "G": ([43,47,50], 43), "A": ([45,49,52], 45)}
PLAN = [
    [("D",2),("Em",2),("Bm",2),("G",2),("A",2),("D",1)],
    [("Bm",2),("G",2),("D",2),("Em",2),("A",2),("Bm",1)],
    [("G",2),("D",2),("A",2),("Bm",2),("G",2),("A",2),("D",1)],
    [("G",2),("D",2),("Bm",2),("A",2),("D",2)],
    [("D",2),("Bm",2),("G",2),("A",2),("D",2),("Bm",2),("G",2)],
    [("Bm",2),("G",2),("A",2),("D",2),("D",1)],
    [("G",2),("D",2),("Bm",2),("G",2),("A",2),("D",2),("D",1)],
    [("G",2),("D",2),("A",2),("D",3)],
]
# timeline: notes per line + rest spans
notes = []; rests = []
frame = 0; cur = 0; in_line = 0
counts = [len(l) for l in R.LINES]
for phs, midi, frames in groups:
    if phs in (["SP"], ["AP"]):
        if notes and in_line == 0:
            rests.append((frame, frames))
        frame += frames; continue
    notes.append((cur, frame, frames, midi))
    frame += frames; in_line += 1
    if in_line == counts[cur]:
        cur += 1; in_line = 0

def f2s(f): return f * HOP / SR
events = []  # (time_s, kind, ch, a, b) kind: 'prog' or 'on'/'off'
def prog(t, ch, p): events.append((t, "prog", ch, p, 0))
def cc(t, ch, num, val): events.append((t, "cc", ch, num, val))
def note(t, dur, ch, pitch, vel):
    events.append((t, "on", ch, pitch, vel))
    events.append((t + dur, "off", ch, pitch, 0))
prog(0, 0, 0)    # piano
prog(0, 1, 48)   # strings
prog(0, 2, 10)   # music box

arp = [0, 1, 2, 1]
for li, plan in enumerate(PLAN):
    line_notes = [n for n in notes if n[0] == li]
    idx = 0; step = 0
    expr = R.EXPR_LINE[li]
    for chord, cnt in plan:
        seg = line_notes[idx:idx+cnt]
        if not seg: break
        s_s = f2s(seg[0][1]); e_s = f2s(seg[-1][1] + seg[-1][2])
        tones, bass = CH[chord]
        cc(s_s, 0, 64, 127); cc(e_s - 0.02, 0, 64, 0)
        # strings bed
        for tn in tones:
            note(s_s, (e_s - s_s) + 0.25, 1, tn, 30)
        # left hand: root, then fifth mid-segment
        note(s_s, (e_s - s_s) * 0.95, 0, bass, 60)
        mid = (s_s + e_s) / 2
        note(mid, (e_s - mid) * 0.9, 0, bass + 7, 44)
        # right hand broken chords per mora
        for j, (_, sf_, df_, _) in enumerate(seg):
            tn = tones[arp[step % 4]] + 12
            vel = int(58 + 16 * (expr - 0.95) + (6 if j == len(seg) - 1 else 0))
            note(f2s(sf_), f2s(df_) * 1.35, 0, tn, max(36, min(82, vel - 6)))
            step += 1
        idx += cnt
    # soft chord block under the sustained final note
    last = line_notes[-1]
    tones, _ = CH[plan[-1][0]]
    for tn in tones:
        note(f2s(last[1]) + 0.03, f2s(last[2]) * 0.92, 0, tn + 12, 46)
    # answering fill in the rest after the line (descending next-chord tones)
    if li < 7:
        rest_start = last[1] + last[2]
        nxt = PLAN[li + 1][0][0]
        ntones, _ = CH[nxt]
        for k, tn in enumerate([ntones[2] + 12, ntones[1] + 12, ntones[0] + 12]):
            note(f2s(rest_start) + 0.05 + k * 0.17, 0.34, 0, tn, 54 - k * 5)
# music box: chorus melody doubling + line-start sparkles
for (li, sf_, df_, midi) in notes:
    if li >= 4:
        note(f2s(sf_), f2s(df_) * 0.9, 2, midi + 12, 40)
for li in range(8):
    for (_, sf_, df_, midi) in [n for n in notes if n[0] == li][:2]:
        note(f2s(sf_), 0.8, 2, midi + 12, 46)
# outro: final D chord, held
end_s = f2s(total_frames)
for tn in [50, 54, 57, 62]:
    note(end_s - 0.75, 0.75, 0, tn, 42)

# ---- minimal SMF writer (format 0, 120 BPM grid) ----
TPQ = 480; SPS = 2.0  # ticks per second = TPQ * 2
def vlq(n):
    b = [n & 0x7F]; n >>= 7
    while n: b.append(0x80 | (n & 0x7F)); n >>= 7
    return bytes(reversed(b))
events.sort(key=lambda e: (e[0], 0 if e[1] == "off" else 1))
track = bytearray()
track += b"\x00\xFF\x51\x03\x07\xA1\x20"  # tempo 500000
last = 0
for (t, kind, ch, a, b_) in events:
    tick = int(round(t * TPQ * SPS))
    track += vlq(max(0, tick - last)); last = tick
    if kind == "cc": track += bytes([0xB0 | ch, a, b_])
    elif kind == "prog": track += bytes([0xC0 | ch, a])
    elif kind == "on": track += bytes([0x90 | ch, a, b_])
    else: track += bytes([0x80 | ch, a, 0])
track += b"\x00\xFF\x2F\x00"
midi = b"MThd" + (6).to_bytes(4, "big") + (0).to_bytes(2, "big") + (1).to_bytes(2, "big") + TPQ.to_bytes(2, "big")
midi += b"MTrk" + len(track).to_bytes(4, "big") + bytes(track)
open("/home/hatch/workspace/music-tool/diffsinger/work/song.mid", "wb").write(midi)
print("midi written, total", f"{f2s(total_frames):.1f}s, events:", len(events))
