# 動画生成エンジン（video-engine）

動画生成ボットとアニメ制作の下で動く、中核の処理部品（ライブラリ）。
場面（絵・時間・動き・字幕・音声）を受け取り、映像の流れに変換する土台です。
promo-short で実績のある作り方（ffmpeg + zoompan + loudnorm）を部品化しました。

## できる事

1. 静止画への動き付け：zoom_in（寄る）／zoom_out（引く）／pan_right・pan_left（横へ流す）／none
2. 場面の切り替え：fade（クロスフェード）／fadeblack（黒経由）／none（連結）、つなぎ時間を指定可能
3. 字幕の描き込み：Noto Sans CJK JP、下部中央に半透明の帯つきで焼き込み
4. 音声の合成と音量の統一：場面ごとの音声を開始時刻に配置し、音楽を下に敷いて、
   loudnorm 2パスで -14 LUFS / トゥルーピーク -1 dB へ統一。仕上がりを実測して返す
5. 寸法：縦型 1080x1920 と 横型 1920x1080 の両対応（任意の寸法も指定可能）

## 構成

- video_engine.py … エンジン本体（ライブラリ）。入口は API.md を参照
- engine.py … コマンドライン入口（場面表JSON → MP4、実測をJSONで表示）
- run_tests.py … 単体テスト＋実生成テスト（全17項目）
- sample/ … 見本材料（make_sample.py が画像と音声を生成、scenes.json が場面表の見本）
- output/ … テストと見本の出力（demo_vertical.mp4 が実寸の見本）
- tests_work/ … テストの作業ファイルと確認用フレーム

## 使い方（最短）

    python3 sample/make_sample.py          # 見本材料を作る（初回のみ）
    python3 engine.py sample/scenes.json output/demo_vertical.mp4
    python3 run_tests.py                   # テスト一式

## 前提

- ffmpeg / ffprobe（loudnorm、zoompan、xfade、drawtext が使える事）
- フォント：Noto Sans CJK JP（/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc）
- Python 3（標準ライブラリのみ）

## 線引き

- 声の生成（VOICEVOX等）と場面表づくりは、呼び出し側（動画生成ボット）の担当。
  エンジンは音声ファイルを受け取って合成する。
- 音楽は、呼び出し側が用意した許諾済みのファイルだけを扱う。商用楽曲は扱わない。
- 未公開（GitHub・Zenodo・BOOTH への公開は、点検と決定の後）。
