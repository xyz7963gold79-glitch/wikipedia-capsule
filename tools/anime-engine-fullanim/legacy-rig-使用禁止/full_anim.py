#!/usr/bin/env python3
"""フルアニメーション部品（full_anim）― 動画生成エンジン v0.3.0 の追加部品

1枚の場面絵から、人物が動く場面動画を作る自社完結の仕組み。
外部の動画生成サービス・有料APIは使わない。使う道具は Python と
OpenCV（GrabCut／インペイント／アフィン変換）と numpy、ffmpeg だけ。

方式（部品レイヤー方式＝カットアウト・アニメーション）:
    1. 人物（被写体）を GrabCut で背景から切り抜き、背景の跡は
       インペイントで埋めて「背景プレート」を作る。
    2. 頭・腕などの部品をポリゴンで指定して切り分け、人物ベース側の
       部品の跡は人物内部の色でインペイントして埋める。
    3. 部品ごとに、関節点（ピボット）を支点とする回転と平行移動を
       キーフレーム列で指定し、滑らかに補間して毎フレーム合成する。
    4. 呼吸（人物全体の微振動）、光の脈動・粒子・雨・光の束などの
       手続き的エフェクトを重ねる。
    5. カメラワーク（寄る・引く・流す）は合成後の切り出しで付ける。

正直な線引き:
    出来る動きは、うなずき・傾げ、腕の上げ下げ・差し出し、体の揺れ、
    歩み寄り（平行移動＋上下動）、効果の重ね合わせまで。
    歩行の脚の交互運動、口パクの細かな同期、振り向きで顔の向きが
    変わる動き、髪や服の物理的なたなびきは出来ない（生成モデルの領域）。
    動きを大きくすると部品の継ぎ目や埋めた跡が見えやすいので、
    小さく確実な動きを付ける前提の道具である。

リグ（rig）JSON の形式:
    {
      "image": "scene8.webp",            // 場面絵（rigファイルからの相対可）
      "duration": 10.0,                  // 秒
      "camera": {"motion": "zoom_out", "amount": 0.08},
      "subjects": [                      // 人物（複数可）
        {"rect": [x, y, w, h],           // GrabCut の外接矩形（正規化座標）
         "feather": 3,                   // 輪郭のぼかし幅 px（描画寸法）
         "group": {"breath": {"amp": 1.8, "period": 3.8},
                   "tracks": {"dx": [[時刻, 値], ...], "dy": [...]}},
         "parts": [
           {"name": "head",
            "polygon": [[x, y], ...],    // 正規化座標
            "pivot": [x, y],             // 関節点（正規化座標）
            "tracks": {"angle": [[0, 0], [5.5, 4.5], [10, 2]],
                       "dx": [...], "dy": [...]}}]
        }
      ],
      "parts": [ ... ],                  // 被写体に属さない自由部品（同形式）
      "effects": [
        {"type": "glow", "center": [x, y], "color": [255, 200, 120],
         "radius": 60, "alpha": 0.55,
         "pulse": {"amp": 0.3, "period": 1.6},
         "alpha_keys": [[0, 0], [2, 0.55], [10, 0.55]]},
        {"type": "particles", "box": [x, y, w, h], "count": 50,
         "color": [255, 210, 130], "drift": [0.01, -0.03],
         "life": 2.4, "seed": 7, "size": 2.2},
        {"type": "rain", "intensity": 0.5, "angle": 6, "speed": 0.85},
        {"type": "beam", "origin": [x, y],
         "angle": [[0, -10], [10, 10]], "length": 0.95, "spread": 5,
         "color": [255, 240, 200], "alpha": 0.45}
      ]
    }
    座標はすべて画像に対する 0..1 の正規化座標（x=右、y=下）。
    angle は度（正＝時計回り）。dx／dy は描画寸法での px。
    tracks の値は [時刻（秒）, 値] の列で、間は滑らかに補間する。

入口（API）:
    from full_anim import load_rig, render_rig_segment
    rig = load_rig("rig8.json")          # パスまたは dict
    render_rig_segment(rig, "scene8.mp4", 1280, 720, motion="zoom_out")
"""
import json
import math
import os
import subprocess

import numpy as np

try:
    import cv2
except ImportError as e:  # pragma: no cover
    raise ImportError(
        "full_anim には OpenCV が必要です。"
        "python3 -m pip install --break-system-packages "
        "\"opencv-python-headless==4.10.0.84\" で導入してください。"
    ) from e

FPS = 30


# ---------------------------------------------------------------- 補間
def _smooth(u):
    u = min(max(u, 0.0), 1.0)
    return u * u * (3.0 - 2.0 * u)


def track_value(keys, t, default=0.0):
    """[時刻, 値] の列から時刻 t の値を滑らかに補間して返す。"""
    if not keys:
        return float(default)
    ks = sorted((float(a), float(b)) for a, b in keys)
    if t <= ks[0][0]:
        return ks[0][1]
    if t >= ks[-1][0]:
        return ks[-1][1]
    for (t0, v0), (t1, v1) in zip(ks, ks[1:]):
        if t0 <= t <= t1:
            u = 0.0 if t1 == t0 else (t - t0) / (t1 - t0)
            return v0 + (v1 - v0) * _smooth(u)
    return ks[-1][1]


# ---------------------------------------------------------------- マスク
def _poly_mask(shape, points):
    h, w = shape
    pts = np.array([[int(round(x * w)), int(round(y * h))]
                    for x, y in points], dtype=np.int32)
    m = np.zeros((h, w), dtype=np.uint8)
    cv2.fillPoly(m, [pts], 1)
    return m


def _feather_alpha(mask, feather_px):
    a = (mask.astype(np.float32) * 255.0)
    if feather_px and feather_px > 0:
        a = cv2.GaussianBlur(a, (0, 0), sigmaX=max(feather_px / 2.0, 0.4))
    return np.clip(a / 255.0, 0.0, 1.0)


def _grabcut_mask(bgr, rect_norm):
    h, w = bgr.shape[:2]
    x = int(rect_norm[0] * w)
    y = int(rect_norm[1] * h)
    rw = max(int(rect_norm[2] * w), 8)
    rh = max(int(rect_norm[3] * h), 8)
    x = min(max(x, 0), w - rw)
    y = min(max(y, 0), h - rh)
    mask = np.zeros((h, w), np.uint8)
    bgd = np.zeros((1, 65), np.float64)
    fgd = np.zeros((1, 65), np.float64)
    cv2.grabCut(bgr, mask, (x, y, rw, rh), bgd, fgd, 5,
                cv2.GC_INIT_WITH_RECT)
    m = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 1, 0)
    m = m.astype(np.uint8)
    # 最大の連結成分だけを残す
    n, lab, stats, _ = cv2.connectedComponentsWithStats(m, 8)
    if n > 1:
        keep = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        m = (lab == keep).astype(np.uint8)
    # 穴埋めと輪郭の平滑化
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE,
                         np.ones((7, 7), np.uint8))
    cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL,
                               cv2.CHAIN_APPROX_SIMPLE)
    filled = np.zeros_like(m)
    if cnts:
        cv2.drawContours(filled, cnts, -1, 1, thickness=cv2.FILLED)
    return filled


def _inpaint(rgb, mask):
    if mask is None or not mask.any():
        return rgb.copy()
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    out = cv2.inpaint(bgr, (mask * 255).astype(np.uint8), 6,
                      cv2.INPAINT_TELEA)
    return cv2.cvtColor(out, cv2.COLOR_BGR2RGB)


# ---------------------------------------------------------------- 合成
def _alpha_over(dst_rgb, src_rgb, alpha):
    a = alpha[..., None].astype(np.float32)
    return (dst_rgb.astype(np.float32) * (1.0 - a)
            + src_rgb.astype(np.float32) * a).astype(np.uint8)


def _warp_rgba(rgb, alpha, matrix):
    h, w = alpha.shape
    rgb_w = cv2.warpAffine(rgb, matrix, (w, h), flags=cv2.INTER_LINEAR,
                           borderMode=cv2.BORDER_CONSTANT,
                           borderValue=(0, 0, 0))
    a_w = cv2.warpAffine((alpha * 255).astype(np.uint8), matrix, (w, h),
                         flags=cv2.INTER_LINEAR,
                         borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    return rgb_w, a_w.astype(np.float32) / 255.0


def _affine(angle_deg, pivot_px, dx, dy):
    """ピボット中心の回転＋平行移動のアフィン行列（画像座標、y下向き）。"""
    th = math.radians(angle_deg)
    c, s = math.cos(th), math.sin(th)
    px, py = pivot_px
    m = np.array([[c, -s, px - c * px + s * py + dx],
                  [s, c, py - s * px - c * py + dy]], dtype=np.float64)
    return m


def _translate(dx, dy):
    return np.array([[1, 0, dx], [0, 1, dy]], dtype=np.float64)


def _compose_matrix(*mats):
    out = np.array([[1, 0, 0], [0, 1, 0], [0, 0, 1]], dtype=np.float64)
    for m in mats:  # 先に書いた物から先に適用する
        mm = np.vstack([m, [0, 0, 1]])
        out = mm @ out
    return out[:2]


# ---------------------------------------------------------------- 被写体
class _Part:
    def __init__(self, spec, rgb, shape):
        h, w = shape
        self.name = spec.get("name", "part")
        pm = _poly_mask(shape, spec["polygon"])
        self.mask = pm
        pv = spec.get("pivot", [0.5, 0.5])
        self.pivot_px = (pv[0] * w, pv[1] * h)
        self.tracks = spec.get("tracks", {})
        self.feather = float(spec.get("feather", 2))

    def values(self, t):
        tr = self.tracks
        return (track_value(tr.get("angle"), t),
                track_value(tr.get("dx"), t),
                track_value(tr.get("dy"), t))


class _Subject:
    def __init__(self, spec, rgb):
        h, w = rgb.shape[:2]
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        if spec.get("rect"):
            self.mask = _grabcut_mask(bgr, spec["rect"])
        elif spec.get("polygon"):
            self.mask = _poly_mask((h, w), spec["polygon"])
        else:
            raise ValueError("subject には rect か polygon が必要です")
        self.alpha = _feather_alpha(self.mask, float(spec.get("feather", 3)))
        self.group = spec.get("group", {})
        self.parts = []
        part_union = np.zeros((h, w), np.uint8)
        for ps in spec.get("parts", []):
            p = _Part(ps, rgb, (h, w))
            p.mask = (p.mask & self.mask)
            p.alpha = _feather_alpha(p.mask, p.feather)
            self.parts.append(p)
            part_union |= p.mask
        self.part_union = part_union
        # 人物ベース：部品の跡を人物内部の色で埋めた姿
        healed = _inpaint(rgb, cv2.dilate(part_union,
                                          np.ones((5, 5), np.uint8)))
        self.base_rgb = rgb.copy()
        m = part_union.astype(bool)
        self.base_rgb[m] = healed[m]
        self.rgb = rgb

    def group_offset(self, t):
        g = self.group
        dx = track_value(g.get("tracks", {}).get("dx"), t)
        dy = track_value(g.get("tracks", {}).get("dy"), t)
        br = g.get("breath")
        if br:
            dy += float(br.get("amp", 1.5)) * math.sin(
                2 * math.pi * t / float(br.get("period", 3.8)))
        return dx, dy


# ---------------------------------------------------------------- 効果
def _effect_glow(frame, eff, t):
    h, w = frame.shape[:2]
    cx, cy = eff["center"][0] * w, eff["center"][1] * h
    radius = float(eff.get("radius", 60))
    alpha = float(eff.get("alpha", 0.5))
    if eff.get("alpha_keys"):
        alpha = track_value(eff["alpha_keys"], t, alpha)
    pulse = eff.get("pulse")
    scale = 1.0
    if pulse:
        s = math.sin(2 * math.pi * t / float(pulse.get("period", 1.6)))
        alpha *= 1.0 + float(pulse.get("amp", 0.3)) * s
        scale = 1.0 + 0.12 * s
    r = max(int(radius * scale), 4)
    x0, x1 = max(int(cx - r), 0), min(int(cx + r), w)
    y0, y1 = max(int(cy - r), 0), min(int(cy + r), h)
    if x1 <= x0 or y1 <= y0:
        return frame
    yy, xx = np.mgrid[y0:y1, x0:x1]
    d2 = ((xx - cx) ** 2 + (yy - cy) ** 2) / float(r * r)
    fall = np.clip(1.0 - d2, 0.0, 1.0) ** 2
    color = np.array(eff.get("color", [255, 200, 120]), np.float32)
    add = fall[..., None] * color[None, None, :] * max(alpha, 0.0)
    roi = frame[y0:y1, x0:x1].astype(np.float32) + add
    frame[y0:y1, x0:x1] = np.clip(roi, 0, 255).astype(np.uint8)
    return frame


def _effect_beam(frame, eff, t):
    h, w = frame.shape[:2]
    ox, oy = eff["origin"][0] * w, eff["origin"][1] * h
    ang = track_value(eff.get("angle"), t, eff.get("angle0", 0.0))
    length = float(eff.get("length", 0.95)) * w
    spread = math.radians(float(eff.get("spread", 5)))
    a = math.radians(ang)
    p1 = (ox + length * math.cos(a - spread), oy + length * math.sin(a - spread))
    p2 = (ox + length * math.cos(a + spread), oy + length * math.sin(a + spread))
    overlay = np.zeros((h, w, 3), np.float32)
    pts = np.array([[ox, oy], p1, p2], np.int32)
    color = eff.get("color", [255, 240, 200])
    cv2.fillPoly(overlay, [pts], [float(c) for c in color])
    overlay = cv2.GaussianBlur(overlay, (0, 0), sigmaX=12)
    alpha = float(eff.get("alpha", 0.45))
    if eff.get("alpha_keys"):
        alpha = track_value(eff["alpha_keys"], t, alpha)
    out = frame.astype(np.float32) + overlay * max(alpha, 0.0)
    return np.clip(out, 0, 255).astype(np.uint8)


class _Particles:
    def __init__(self, eff, shape, duration):
        h, w = shape
        self.eff = eff
        self.w, self.h = w, h
        rng = np.random.default_rng(int(eff.get("seed", 7)))
        n = int(eff.get("count", 40))
        bx, by, bw, bh = eff["box"]
        self.life = float(eff.get("life", 2.4))
        self.starts = np.stack([bx + rng.random(n) * bw,
                                by + rng.random(n) * bh], axis=1)
        self.phase = rng.random(n) * self.life
        self.size = float(eff.get("size", 2.2))
        self.color = np.array(eff.get("color", [255, 210, 130]), np.float32)
        drift = eff.get("drift", [0.01, -0.03])
        self.drift = np.array(drift, np.float32)
        self.duration = duration

    def draw(self, frame, t):
        age = (t + self.phase) % self.life
        u = age / self.life
        pos = self.starts + self.drift[None, :] * age[:, None]
        alpha = np.sin(np.pi * u) * 0.85
        add = np.zeros_like(frame, dtype=np.float32)
        H, W = frame.shape[:2]
        for (x, y), a in zip(pos, alpha):
            px, py = int(x * W), int(y * H)
            r = max(int(self.size * (0.6 + 0.4 * a)), 1)
            if 0 <= px < W and 0 <= py < H:
                cv2.circle(add, (px, py), r,
                           (self.color * float(a)).tolist(), -1)
        add = cv2.GaussianBlur(add, (0, 0), sigmaX=1.2)
        out = frame.astype(np.float32) + add
        return np.clip(out, 0, 255).astype(np.uint8)


class _Rain:
    def __init__(self, eff, shape):
        h, w = shape
        self.h, self.w = h, w
        rng = np.random.default_rng(int(eff.get("seed", 3)))
        tile = np.zeros((h, w), np.float32)
        ang = math.radians(float(eff.get("angle", 6)))
        n = int(260 * float(eff.get("intensity", 0.5)) * 2)
        for _ in range(n):
            x, y = rng.random() * w, rng.random() * h
            ln = 10 + rng.random() * 16
            x2, y2 = x + ln * math.sin(ang), y + ln * math.cos(ang)
            cv2.line(tile, (int(x), int(y)), (int(x2), int(y2)),
                     float(0.35 + rng.random() * 0.4), 1)
        self.tile = tile
        self.speed = float(eff.get("speed", 0.85))
        self.strength = 46.0 * float(eff.get("intensity", 0.5))

    def draw(self, frame, t):
        shift = int((t * self.speed * self.h)) % self.h
        layer = np.roll(self.tile, shift, axis=0)
        add = layer[..., None] * self.strength
        out = frame.astype(np.float32) + add
        return np.clip(out, 0, 255).astype(np.uint8)


# ---------------------------------------------------------------- カメラ
def _apply_camera(frame, camera, t, duration):
    if not camera:
        return frame
    motion = camera.get("motion", "none")
    if motion == "none":
        return frame
    h, w = frame.shape[:2]
    amount = float(camera.get("amount", 0.10))
    u = _smooth(t / duration) if duration > 0 else 0.0
    cx, cy = camera.get("center", [0.5, 0.5])
    if motion == "zoom_in":
        scale = 1.0 / (1.0 + amount) + (1.0 - 1.0 / (1.0 + amount)) * u
    elif motion == "zoom_out":
        scale = 1.0 - (1.0 - 1.0 / (1.0 + amount)) * u
    elif motion in ("pan_right", "pan_left"):
        scale = 1.0 / 1.15
    else:
        return frame
    cw, ch = int(w * scale), int(h * scale)
    if motion == "pan_right":
        x0 = int((w - cw) * u)
        y0 = int(cy * h - ch / 2)
    elif motion == "pan_left":
        x0 = int((w - cw) * (1.0 - u))
        y0 = int(cy * h - ch / 2)
    else:
        x0 = int(cx * w - cw / 2)
        y0 = int(cy * h - ch / 2)
    x0 = min(max(x0, 0), w - cw)
    y0 = min(max(y0, 0), h - ch)
    crop = frame[y0:y0 + ch, x0:x0 + cw]
    return cv2.resize(crop, (w, h), interpolation=cv2.INTER_LINEAR)


# ---------------------------------------------------------------- 本体
def load_rig(rig, base_dir="."):
    """rig（パスまたは dict）を読み、正規化した dict を返す。"""
    rig_dir = base_dir
    if isinstance(rig, (str, os.PathLike)):
        path = os.path.expanduser(str(rig))
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        rig_dir = os.path.dirname(os.path.abspath(path))
    else:
        data = dict(rig)
    img = data.get("image", "")
    if img and not os.path.isabs(img):
        cand = os.path.join(rig_dir, img)
        if os.path.exists(cand):
            data["image"] = cand
        else:
            data["image"] = os.path.join(base_dir, img)
    data["_dir"] = rig_dir
    return data


def render_rig_segment(rig, out_path, width, height, motion=None, fps=FPS):
    """リグに従って1場面分の動画セグメント（映像のみ）を描く。

    rig: load_rig 済み dict。motion は rig に camera が無い時の
    従来カメラワーク（zoom_in 等）。戻り値は実測に近い計画値 dict。
    """
    img = cv2.imread(rig["image"], cv2.IMREAD_COLOR)
    if img is None:
        raise FileNotFoundError("場面絵が読めません: %s" % rig["image"])
    img = cv2.resize(img, (width, height), interpolation=cv2.INTER_AREA)
    rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    duration = float(rig.get("duration", 10.0))
    frames = max(int(round(duration * fps)), 1)
    shape = (height, width)

    subjects = [_Subject(s, rgb) for s in rig.get("subjects", [])]
    free_parts = []
    free_union = np.zeros(shape, np.uint8)
    for ps in rig.get("parts", []):
        p = _Part(ps, rgb, shape)
        p.alpha = _feather_alpha(p.mask, p.feather)
        free_parts.append(p)
        free_union |= p.mask

    # 背景プレート：被写体と全部品の跡を埋める
    union = free_union.copy()
    for s in subjects:
        union |= s.mask
        union |= s.part_union
    plate = _inpaint(rgb, cv2.dilate(union, np.ones((5, 5), np.uint8)))

    effects = []
    for eff in rig.get("effects", []):
        if eff["type"] == "particles":
            effects.append(("particles", _Particles(eff, shape, duration)))
        elif eff["type"] == "rain":
            effects.append(("rain", _Rain(eff, shape)))
        else:
            effects.append((eff["type"], eff))

    camera = rig.get("camera")
    if camera is None and motion:
        camera = {"motion": motion}

    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo",
           "-pix_fmt", "rgb24", "-s", "%dx%d" % (width, height),
           "-r", str(fps), "-i", "-", "-an", "-c:v", "libx264",
           "-pix_fmt", "yuv420p", "-crf", "18", out_path]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for fi in range(frames):
            t = fi / fps
            frame = plate.copy()
            for s in subjects:
                gdx, gdy = s.group_offset(t)
                gm = _translate(gdx, gdy)
                base_w, base_a = _warp_rgba(s.base_rgb, s.alpha, gm)
                frame = _alpha_over(frame, base_w, base_a)
                for p in s.parts:
                    ang, dx, dy = p.values(t)
                    m = _compose_matrix(
                        _affine(ang, p.pivot_px, dx, dy), gm)
                    pw, pa = _warp_rgba(s.rgb, p.alpha, m)
                    frame = _alpha_over(frame, pw, pa)
            if free_parts:
                # 自由部品の跡は plate 側で埋めてあるため、そのまま重ねる
                for p in free_parts:
                    ang, dx, dy = p.values(t)
                    m = _affine(ang, p.pivot_px, dx, dy)
                    pw, pa = _warp_rgba(rgb, p.alpha, m)
                    frame = _alpha_over(frame, pw, pa)
            for kind, eff in effects:
                if kind == "glow":
                    frame = _effect_glow(frame, eff, t)
                elif kind == "beam":
                    frame = _effect_beam(frame, eff, t)
                elif kind == "particles":
                    frame = eff.draw(frame, t)
                elif kind == "rain":
                    frame = eff.draw(frame, t)
            frame = _apply_camera(frame, camera, t, duration)
            proc.stdin.write(frame.astype(np.uint8).tobytes())
    finally:
        proc.stdin.close()
        proc.wait()
    if proc.returncode != 0:
        raise RuntimeError("ffmpeg への書き込みに失敗しました")
    return {"duration": frames / fps, "width": width, "height": height,
            "fps": float(fps), "frames": frames}


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="フルアニメーション部品")
    ap.add_argument("rig")
    ap.add_argument("out")
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--motion", default=None)
    a = ap.parse_args(argv)
    rig = load_rig(a.rig)
    info = render_rig_segment(rig, a.out, a.width, a.height,
                              motion=a.motion)
    print(json.dumps(info, ensure_ascii=False))


if __name__ == "__main__":
    main()
