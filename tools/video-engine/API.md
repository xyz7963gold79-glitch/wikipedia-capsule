# エンジンの入口（API記録）

動画生成ボット（~/workspace/video-generation-bot/）から呼び出すための入口の記録。
相手側の完成に合わせて調整できるよう、入口は次の2つに固定する。

## 入口1：ライブラリ（Python）

    import sys
    sys.path.insert(0, "~/workspace/video-engine")
    from video_engine import Scene, Music, build_video

    scenes = [
        Scene(image="img/scene1.png",   # 絵のファイル
              duration=3.5,             # 秒
              motion="zoom_in",         # zoom_in/zoom_out/pan_right/pan_left/none
              subtitle="字幕の文",       # 空なら字幕なし
              audio="audio/voice1.wav", # 場面の音声（空なら無音）
              transition="fade",        # 次へのつなぎ fade/fadeblack/none
              transition_duration=0.5), # つなぎの秒数
    ]
    info = build_video(scenes, "out.mp4",
                       size="vertical",  # "vertical"=1080x1920 / "horizontal"=1920x1080 / (幅,高さ)
                       music=Music(file="music/bgm.mp3", volume=0.05))
    # info = {"width", "height", "fps", "duration",
    #         "loudness_lufs", "true_peak_db", "total_duration_planned"}

## 入口2：コマンドライン（場面表JSON）

    python3 ~/workspace/video-engine/engine.py 場面表.json 出力.mp4

場面表は動画生成ボットの scenes.json と同じ形式。
対応項目：size / music.file / music.volume / scenes[].image / duration /
telop（字幕。subtitle でも可）/ motion / audio / transition / transition_duration。
scenes[].line（セリフ文）は声の生成側の担当で、エンジンは出来た音声を
audio で受け取る。パスの基準は場面表ファイルのあるフォルダ。

## 補助関数

- measure_loudness(path) … 統合ラウドネス等の実測（loudnorm 解析パス）
- probe(path) … 寸法・フレームレート・長さの実測（ffprobe）
- transition_offsets(scenes) / scene_start_times(scenes) … 時間計算

## 合わせ込みのメモ（相手の完成後に確認する点）

- 動画生成ボットの config.json の loudnorm 設定（I=-14、TP=-1.0、LRA=11）は
  エンジンの目標値と一致している（2026-12-03 確認）。
- ボット側の字幕モード（焼き込み／字幕ファイル／両方）のうち、
  エンジンが担うのは焼き込み。字幕ファイルの出力はボット側の担当とする。
