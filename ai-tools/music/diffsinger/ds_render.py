# DiffSinger (OpenVPI v2 ONNX) renderer for the Chiaki voicebank — v2 expressive.
# Rubato timing, breaths (AP), shaped expressiveness, pitch scoops.
# Usage: python3 ds_render.py [n_lines] [out.wav] [lead|harmony]
import sys, os, json
import numpy as np
import onnxruntime as ort

BASE = "/home/hatch/workspace/music-tool/diffsinger/chiaki/Chiaki"
FILES = os.path.join(BASE, "files")
SR = 44100
HOP = 512
FPS = SR / HOP

phonemes = json.load(open(os.path.join(FILES, "phonemes.json")))
languages = json.load(open(os.path.join(FILES, "languages.json")))
JA = languages["ja"]
SP_ID = phonemes["SP"]
AP_ID = phonemes["AP"]
emb = np.fromfile(os.path.join(BASE, "embeds", "chiaki.emb"), dtype=np.float32)
assert emb.shape == (384,), emb.shape

def pid(name):
    if name == "SP": return SP_ID
    if name == "AP": return AP_ID
    return phonemes["ja/" + name]

def lang_of(name):
    return 0 if name in ("SP", "AP") else JA

MORA = 43
LINES = [
    [("y o",62),("m e",64),("n a",66),("k a",66),("t",64),("t a",62),("h i",66),("k a",67),("r u",69),("m o",67),("j i",66)],
    [("k o",64),("k o",66),("r o",67),("n o",66),("n a",64),("k a",62),("d e",64),("z a",66),("w a",64),("m e",62),("k u",62)],
    [("i",69),("ch i",67),("m o",66),("j i",64),("z u",66),("ts u",67),("k o",69),("e",67),("n i",66),("d a",64),("sh i",66),("t a",67),("r a",69)],
    [("s e",67),("k a",66),("i",64),("g a",66),("h i",69),("r a",69),("i",67),("t e",66),("y u",64),("k u",62)],
    [("k o",62),("t o",64),("b a",66),("w a",69),("ts u",69),("b a",67),("s a",66),("ch i",66),("sh i",67),("k i",69),("w a",71),("h i",69),("k a",67),("r i",66)],
    [("d a",71),("r e",69),("n o",67),("m o",66),("n o",67),("d e",69),("m o",67),("n a",66),("i",64)],
    [("m i",64),("N",66),("n a",67),("n o",69),("m o",69),("n o",67),("d a",66),("k a",67),("r a",69),("t o",71),("d o",69),("k e",67),("r u",66)],
    [("h o",67),("sh i",66),("n o",64),("u",66),("m i",67),("w o",69),("k o",67),("e",66),("t e",62)],
]
# rubato: per-mora duration multipliers (the last entry includes the phrase-final stretch)
RUBATO = [
    [1.10,1.00,0.95,0.95,0.90,1.00,1.05,1.00,1.15,1.00,2.10],
    [1.00,1.05,1.10,1.00,0.95,0.90,1.00,1.05,1.00,0.95,2.00],
    [1.15,1.00,0.95,0.90,0.95,1.00,1.10,1.00,0.95,0.95,1.00,1.05,2.20],
    [1.05,1.00,0.95,1.05,1.10,1.05,0.95,1.00,1.05,2.30],
    [1.10,1.05,1.00,1.20,1.05,1.00,0.95,1.00,1.05,1.10,1.20,1.05,1.00,2.20],
    [1.15,1.05,1.00,0.95,1.00,1.05,1.00,1.05,2.10],
    [1.05,0.95,1.00,1.10,1.05,0.95,1.00,1.05,1.10,1.15,1.05,1.00,2.20],
    [1.10,1.00,0.95,1.05,1.10,1.15,1.05,1.00,3.10],
]
RESTS = [52, 40, 58, 44, 62, 42, 50]   # frames between lines
BREATH_BEFORE = {2, 4, 6}              # line indexes that start with an audible breath (AP)
EXPR_LINE = [1.00, 0.95, 1.05, 1.10, 1.28, 1.15, 1.25, 1.18]  # expressiveness per line
HARM = {62: 66, 64: 67, 66: 69, 67: 71, 69: 73, 71: 74}
SCOOP_LINES = {3, 4, 7}                # scoop into the line-final note

def note_frames(li, ni):
    return max(28, int(round(MORA * RUBATO[li][ni])))

def build_groups(n_lines, mode="lead"):
    groups = []
    groups.append((["SP"], LINES[0][0][1], 34))
    for li, line in enumerate(LINES[:n_lines]):
        if li in BREATH_BEFORE:
            groups.append((["AP"], line[0][1], 12))
        for ni, (ph, midi) in enumerate(line):
            frames = note_frames(li, ni)
            if mode == "harmony":
                if li >= 4:
                    groups.append((ph.split(), HARM[midi], frames))
                else:
                    groups.append((["SP"], midi, frames))
            else:
                groups.append((ph.split(), midi, frames))
        if li < n_lines - 1:
            rest = RESTS[li] - (12 if (li + 1) in BREATH_BEFORE else 0)
            groups.append((["SP"], line[-1][1], rest))
    groups.append((["SP"], LINES[n_lines-1][-1][1], 64))
    return groups

def sess(name):
    return ort.InferenceSession(os.path.join(FILES, name), providers=["CPUExecutionProvider"])

def main():
    n_lines = int(sys.argv[1]) if len(sys.argv) > 1 else len(LINES)
    out_path = sys.argv[2] if len(sys.argv) > 2 else "/home/hatch/workspace/music-tool/diffsinger/work/vocal.wav"
    mode = sys.argv[3] if len(sys.argv) > 3 else "lead"
    groups = build_groups(n_lines, mode)

    tokens, langs, word_div, word_dur, ph_midi = [], [], [], [], []
    for phs, midi, frames in groups:
        for p in phs:
            tokens.append(pid(p)); langs.append(lang_of(p)); ph_midi.append(midi)
        word_div.append(len(phs)); word_dur.append(frames)
    tokens = np.array([tokens], dtype=np.int64)
    langs = np.array([langs], dtype=np.int64)
    word_div = np.array([word_div], dtype=np.int64)
    word_dur = np.array([word_dur], dtype=np.int64)
    n_tokens = tokens.shape[1]

    enc, xmask = sess("linguistic-dur.onnx").run(None, {
        "tokens": tokens, "languages": langs, "word_div": word_div, "word_dur": word_dur})
    spk_tok = np.repeat(emb[None, None, :], n_tokens, axis=1).astype(np.float32)
    ph_dur_pred = sess("dur.onnx").run(None, {
        "encoder_out": enc, "x_masks": xmask,
        "ph_midi": np.array([ph_midi], dtype=np.int64), "spk_embed": spk_tok})[0][0]
    ph_dur = np.zeros(n_tokens, dtype=np.int64)
    idx = 0
    for phs, midi, frames in groups:
        k = len(phs)
        seg = np.maximum(ph_dur_pred[idx:idx+k], 0.05)
        scaled = seg / seg.sum() * frames
        ints = np.maximum(1, np.floor(scaled).astype(np.int64))
        ints[int(np.argmax(scaled - np.floor(scaled)))] += frames - ints.sum()
        ph_dur[idx:idx+k] = ints
        idx += k
    total_frames = int(ph_dur.sum())
    print("tokens:", n_tokens, "total_frames:", total_frames, f"({total_frames/FPS:.1f}s)")

    note_midi, note_dur, group_spans = [], [], []
    idx = 0; pos = 0
    for phs, midi, frames in groups:
        d = int(ph_dur[idx:idx+len(phs)].sum())
        note_midi.append(float(midi)); note_dur.append(d)
        group_spans.append((pos, pos + d, phs, midi))
        pos += d; idx += len(phs)

    # expressiveness curve shaped per line (group -> line mapping by order)
    expr = np.ones(total_frames, dtype=np.float32)
    line_of_group = []
    for li in range(n_lines):
        line_of_group.append(li)  # placeholder, real mapping below
    # rebuild mapping: walk groups in the same order they were created
    gidx = 1  # skip lead SP
    spans_iter = iter(group_spans)
    next(spans_iter)  # lead
    for li in range(n_lines):
        line_groups = []
        if li in BREATH_BEFORE: line_groups.append(next(spans_iter))
        for _ in LINES[li]:
            line_groups.append(next(spans_iter))
        for (s, e, phs, midi) in line_groups:
            expr[s:e] = EXPR_LINE[li]
        if li < n_lines - 1: next(spans_iter)  # rest

    enc_p, _ = sess("linguistic-pitch.onnx").run(None, {
        "tokens": tokens, "languages": langs, "ph_dur": ph_dur[None, :]})
    spk_frame = np.repeat(emb[None, None, :], total_frames, axis=1).astype(np.float32)
    pitch_pred = sess("pitch.onnx").run(None, {
        "encoder_out": enc_p, "ph_dur": ph_dur[None, :],
        "note_midi": np.array([note_midi], dtype=np.float32),
        "note_dur": np.array([note_dur], dtype=np.int64),
        "pitch": np.full((1, total_frames), 60.0, dtype=np.float32),
        "expr": expr[None, :],
        "retake": np.ones((1, total_frames), dtype=bool),
        "spk_embed": spk_frame, "steps": np.array(10, dtype=np.int64)})[0][0]
    med = float(np.median(pitch_pred))
    midi_curve = (pitch_pred / 100.0 if med > 1000 else pitch_pred).astype(np.float64)

    # pitch gestures: scoops into chosen line-final notes + a dying fall at the very end
    spans_iter = iter(group_spans); next(spans_iter)
    finals = []
    for li in range(n_lines):
        gs = []
        if li in BREATH_BEFORE: gs.append(next(spans_iter))
        for _ in LINES[li]: gs.append(next(spans_iter))
        finals.append(gs[-1])
        if li < n_lines - 1: next(spans_iter)
    for li, (s, e, phs, midi) in enumerate(finals):
        if li in SCOOP_LINES:
            k = min(13, e - s)
            midi_curve[s:s+k] -= 1.6 * (0.5 + 0.5 * np.cos(np.linspace(0, np.pi, k)))
    s, e, phs, midi = finals[-1]
    k = int((e - s) * 0.45)
    midi_curve[e-k:e] -= 1.3 * (0.5 - 0.5 * np.cos(np.linspace(0, np.pi, k)))
    kern = np.array([0.08, 0.16, 0.24, 0.28, 0.24], dtype=np.float64); kern = kern / kern.sum()
    midi_curve = np.convolve(np.pad(midi_curve, (2, 2), mode="edge"), kern, mode="valid")
    f0 = (440.0 * np.power(2.0, (midi_curve - 69.0) / 12.0)).astype(np.float32)

    enc_v, _ = sess("linguistic-variance.onnx").run(None, {
        "tokens": tokens, "languages": langs, "ph_dur": ph_dur[None, :]})
    zeros = np.zeros((1, total_frames), dtype=np.float32)
    breathiness, tension = sess("variance.onnx").run(None, {
        "encoder_out": enc_v, "ph_dur": ph_dur[None, :],
        "pitch": pitch_pred[None, :].astype(np.float32),
        "breathiness": zeros, "tension": zeros.copy(),
        "retake": np.ones((1, total_frames, 2), dtype=bool),
        "spk_embed": spk_frame, "steps": np.array(40, dtype=np.int64)})
    print("breathiness mean:", float(breathiness.mean()), "tension mean:", float(tension.mean()))

    mel = sess("acoustic.onnx").run(None, {
        "tokens": tokens, "languages": langs, "durations": ph_dur[None, :],
        "f0": f0[None, :],
        "tension": tension.astype(np.float32), "breathiness": breathiness.astype(np.float32),
        "gender": np.zeros((1, total_frames), dtype=np.float32),
        "velocity": np.ones((1, total_frames), dtype=np.float32),
        "spk_embed": spk_frame,
        "depth": np.array(0.3, dtype=np.float32),
        "steps": np.array(50 if mode == "lead" else 30, dtype=np.int64)})[0]
    print("mel:", mel.shape)

    voc = ort.InferenceSession(os.path.join(BASE, "dsvocoder", "chiaki_vocoder_2026.11.1.onnx"),
                               providers=["CPUExecutionProvider"])
    wav = voc.run(None, {"mel": mel.astype(np.float32), "f0": f0[None, :]})[0][0]
    import soundfile as sf
    sf.write(out_path, wav, SR)
    print("saved:", out_path, len(wav), "samples")

if __name__ == "__main__":
    main()
