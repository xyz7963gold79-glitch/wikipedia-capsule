// 振り子エンジン試作1号 主要部品 (OpenSCAD参考コード)
// 土台: 完成設計-2026-12-09 の主要寸法。単位 mm。
// 注: 本ファイルは参考コードです。寸法の実行確認は Python 生成の STL 側で行いました。

// --- ガンギ車: 30歯 外径60 厚さ3 (歯形は簡略) ---
module escape_wheel() {
    difference() {
        cylinder(h=3, r=30, $fn=120);
        cylinder(h=5, r=26.5, $fn=120); // 簡略: 歯は別途加工想定
        cylinder(h=5, r=2, $fn=24);
    }
}
// --- ウォームホイール: モジュール1.5 40歯 ピッチ径60 ---
module worm_wheel() {
    difference() {
        cylinder(h=12, r=31.5, $fn=160);
        cylinder(h=14, r=4, $fn=24);
    }
}
// --- はずみ車リム: 外径180 内径150 幅10 ---
module flywheel_rim() {
    difference() {
        cylinder(h=10, r=90, $fn=180);
        cylinder(h=12, r=75, $fn=180);
    }
}
// --- 振り子おもり: φ90 x 20 鋼 (約1.0kg) ---
module bob() { cylinder(h=20, r=45, $fn=96); }

escape_wheel();
