# アニメ制作エンジン — フルアニメ方式（統合版）

2027-01-02、代表の指示により、自社アニメ制作エンジン関連のソフトウェアを
すべて収集（収攬）し、制作方式を「フルアニメ方式」へ一本化した統合版です。

完成度の基準は『光の巨人ルクス』第4話フルアニメ版
（lux_ep4_fullanim.mp4）と同等です。妥協はありません。

## 方式：フルアニメ方式

場面絵を動画生成で全画面アニメーション化し、その生成動画をそのまま
場面として組み立てる方式です。『光の巨人ルクス』第1〜3話と第4話
フルアニメ版で実証された方式そのものです。

中核の流れ:
1. 脚本・場面設計 → 場面表（spec／manifest）
2. 場面絵（＋基準絵）を用意する
3. 場面ごとに media-generation で生成動画化する（約10秒／場面）
4. make_full.py v2.3 で組み立てる（短い生成動画はループで場面尺に充填）
5. 音声（VOICEVOX）と字幕（日英SRT）を付ける
6. 画面全体の動きを実測して検証する（静止画的な場面は作り直し）

## リグ方式は使いません

静止画を部品に切って揺らす「リグ方式」は、2027-01-02の代表指示で
二度と使わない事になりました。旧リグ方式のソフトウェアは
legacy-rig-使用禁止/ に「使用禁止・旧方式の記録」として隔離してあり、
本エンジンの制作経路からは完全に外してあります（既定の経路では
絶対に呼ばれません）。

## 構成

- engine/make_full.py — 組み立て中核 v2.3（正本の複写）。
  場面表JSONから完成動画を作り、検証リポート（秒数・解像度・音声・
  デコード）を出す。
- engine/gen_scenes.py — 場面動画の生成ドライバ。
  生成計画JSON（場面絵・基準絵・指示文・保存先）を受けて
  media-generation で生成する。
- engine/longform_fullanim.py — 長尺対応の管理層。
  章→場面の2階層で、生成（gen）→章組み立て（build）→結合（assemble）
  →検証（verify）を状態ファイルつきで回す。2時間級の作品用。
- engine/gen_audio_voicevox.py — VOICEVOX音声生成（一般化版）。
  VOICEVOXに繋がらない時は「声待ち」として記録し、無音をごまかさない。
- engine/verify_motion_full.py — 動きの検証。画面全体のフレーム間差分・
  変化画素率・動きのあるマス数を測り、場面ごとに合否を出す。
- engine/measure_motion.py — 2クリップ比較の実測（補助）。
- engine/script_to_spec.py / make_subtitles.py / fit_durations.py /
  verify_episode.py / mix_music.py / make_upload_copy.py — 支援ツール。
- reference/lux_ep4_fullanim_spec.json — 第4話フルアニメ版の場面表（見本）。
- legacy-rig-使用禁止/ — 旧リグ方式の記録（実行禁止）。
- 棚卸し一覧.md — 収集した全ソフトウェアの一覧と版の差異。
- 制作・点検記録.md — 統合と検証の記録。
- test/ — 統合エンジンの試験作品と検証結果。

## 生成の上限への配慮（仕組み）

media-generation の生成には1時間あたりの上限（実測で約11件）があります。
本エンジンには次の配慮を仕組みとして入れてあります。

- 生成済みの場面は自動で飛ばす（尺5秒以上で生成済みと判定）。
  中断しても再実行で続きから進む。
- 1回の実行で行う生成は既定で最大8件（--max で変更可）。
  定時作業など他の制作と枠を分け合う前提。
- 上限到達（429）を受けたら、その回の生成は即座に打ち切る
  （gen_scenes.py の終了コード3）。再試行の繰り返しはしない。
- 章・ユニット単位で、済んだ所からファイルに保存する。

## 使い方

短編（1本物）:
    # 1) 生成計画を書いて生成する
    python3 engine/gen_scenes.py gen_plan.json
    # 2) 場面表を書いて組み立てる
    python3 engine/make_full.py scene_spec.json
    # 3) 動きを検証する
    python3 engine/verify_motion_full.py output.mp4 --spec scene_spec.json

長尺（章立て）:
    python3 engine/longform_fullanim.py plan     manifest.json --project 作品フォルダ
    python3 engine/longform_fullanim.py gen      manifest.json --project 作品フォルダ [--max 8]
    python3 engine/longform_fullanim.py build    manifest.json --project 作品フォルダ
    python3 engine/longform_fullanim.py assemble manifest.json --project 作品フォルダ
    python3 engine/longform_fullanim.py verify   manifest.json --project 作品フォルダ
    python3 engine/longform_fullanim.py status   --project 作品フォルダ

音声:
    # VOICEVOX（127.0.0.1:50021）を起動してから
    python3 engine/gen_audio_voicevox.py lines.json

## 検証の基準（妥協なし）

- 動きの実測（verify_motion_full.py、画面全体・0.5秒間隔）:
  場面ごとに 全画面差分（中央値）>= 10 かつ 変化画素率 >= 25% を満たす事。
  基準の実測: ルクス第1話 25.03／54.6%、第2話 27.71／57.9%、
  第3話 22.66／53.5%（いずれも完成品全体）。
  リグ方式の第4話当初版は 6.26／14.7% で、この基準では不合格になる。
- 人物の姿が場面絵・基準絵どおりで、化けが無い事を目視で確認する。
- 静止画的な場面が1つでもあれば、その場面を生成し直して再検証する。
  合格するまで「完成」とは言わない。

## 注意

- 進行中の特番2本（夏特番・正月特番）の本番スクリプトは、この統合では
  一切変更していません（複写で取り込んだだけです）。
- 生成は media-generation の枠を使うため、他の制作と同時に行う場合は
  --max で件数を分け合ってください。
