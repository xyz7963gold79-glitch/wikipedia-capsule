// ミネルバ・ゲートタウンの自動プレイテスト（Node）。
// index.html から核のスクリプトを取り出して読み込み、
// 最初から最後まで一巡遊べる事と、ゲート判定の正しさを確認する。
// 画面（UI）スクリプトも、最小のDOMスタブで読み込み、例外が出ない事を見る。
"use strict";
const fs = require("fs");
const vm = require("vm");
const html = fs.readFileSync(__dirname + "/index.html", "utf8");

let failures = 0;
function ok(cond, label) {
  console.log((cond ? "ok   " : "FAIL ") + label);
  if (!cond) failures++;
}

/* ---- 核スクリプトの抽出と読み込み ---- */
const blocks = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]);
const core = blocks.find(b => b.includes("var GAME"));
const ui = blocks.find(b => b.includes("画面（UI）"));
ok(!!core, "核スクリプトが取り出せる");
ok(!!ui, "UIスクリプトが取り出せる");
const sandbox = { module: { exports: {} }, console };
vm.createContext(sandbox);
vm.runInContext(core, sandbox);
const GAME = sandbox.module.exports;
ok(GAME && typeof GAME.createState === "function", "GAME が読み込める");
ok(Object.keys(GAME.ENGINE_EVENTS).length === 3, "エンジンの問いイベントが3つある");
ok(GAME.gateById("minerva-fountain-noon") !== null, "噴水広場の正午の門がある");
ok(GAME.gateById("secret-mark-xmas") !== null, "聖夜の門がある");

/* ---- ゲート判定の単体確認 ---- */
function stateAt(dateStr, items) {
  const s = GAME.createState();
  s.elapsed = Math.round((new Date(dateStr) - GAME.BASE) / 60000);
  if (items) s.items = items.slice();
  return s;
}
let g = GAME.gateById("minerva-fountain-noon");
ok(!GAME.judgeGate(g, stateAt("2026-12-19T11:00:00")).open, "噴水の門：土曜11時は閉");
ok(GAME.judgeGate(g, stateAt("2026-12-19T12:00:00")).open, "噴水の門：土曜12時は開");
ok(!GAME.judgeGate(g, stateAt("2026-12-20T12:00:00")).open, "噴水の門：日曜12時は閉");
g = GAME.gateById("gate-school");
ok(GAME.judgeGate(g, stateAt("2026-12-19T11:00:00")).open, "学校の門：11時は開");
ok(!GAME.judgeGate(g, stateAt("2026-12-19T18:00:00")).open, "学校の門：18時は閉");
g = GAME.gateById("orienteering-cp3");
ok(!GAME.judgeGate(g, stateAt("2026-12-19T10:00:00")).open, "CP3：スタンプ帳なしでは閉");
ok(GAME.judgeGate(g, stateAt("2026-12-19T10:00:00", ["スタンプ帳"])).open, "CP3：スタンプ帳ありで開");
ok(!GAME.judgeGate(g, stateAt("2026-12-19T17:00:00", ["スタンプ帳"])).open, "CP3：17時は閉");
g = GAME.gateById("gate-observatory");
ok(GAME.judgeGate(g, stateAt("2026-12-19T19:00:00", ["星の切符"])).open, "展望台：19時＋星の切符で開");
ok(!GAME.judgeGate(g, stateAt("2026-12-19T19:00:00")).open, "展望台：切符なしでは閉");
g = GAME.gateById("secret-mark-xmas");
ok(GAME.judgeGate(g, stateAt("2026-12-24T19:00:00", ["星の切符"])).open, "聖夜の門：12/24 19時は開");
ok(!GAME.judgeGate(g, stateAt("2026-12-23T19:00:00", ["星の切符"])).open, "聖夜の門：12/23は閉");
const nx = GAME.nextOpening(GAME.gateById("minerva-fountain-noon"), GAME.createState());
ok(nx && nx.getDay() === 6 && nx.getHours() === 12, "次の開門：土曜12時が返る");

/* ---- 一巡プレイ（最良の選択で進める） ---- */
const s = GAME.createState();
let r = GAME.doChoice(s, "station", 0);
ok(r && s.friends.includes("ねじこロボ"), "駅前：ねじこロボが仲間になる");
GAME.doMove(s, "library");                       // 10:00
ok(s.items.includes("スタンプ帳"), "図書館：スタンプ帳をもらう");
r = GAME.doChoice(s, "library", 1);
ok(r && r.engine && r.engine.konpon.length > 30, "図書館：エンジンの根本の言葉が返る");
ok(s.emblems.includes("文化"), "図書館：文化の紋章");
GAME.doMove(s, "school");                         // 11:00
ok(GAME.judgeGate(GAME.gateById("gate-school"), s).open, "学校：門が開いている");
ok(s.items.includes("星の切符"), "学校：星の切符をもらう");
r = GAME.doChoice(s, "school", 1);
ok(s.emblems.includes("教育"), "学校：教育の紋章");
GAME.doMove(s, "fountain");                       // 12:00（土）
ok(GAME.judgeGate(GAME.gateById("minerva-fountain-noon"), s).open, "噴水広場：正午の門が開いている");
r = GAME.doChoice(s, "fountain", 1);
ok(s.emblems.includes("平和"), "噴水広場：平和の紋章");
ok(GAME.checkEnding(s), "紋章が3つそろった");
GAME.doMove(s, "park");                           // 13:00
r = GAME.doChoice(s, "park", 0);
ok(s.stamps.includes("公園"), "公園：スタンプ");
GAME.doMove(s, "shopping");                       // 14:00
r = GAME.doChoice(s, "shopping", 0);
ok(s.items.includes("お守り"), "商店街：お守りをもらう");
GAME.doWait(s, 3);                                // 17:00
GAME.doMove(s, "observatory");                    // 18:00
ok(GAME.judgeGate(GAME.gateById("gate-observatory"), s).open, "展望台：夕方の門が開いている");
r = GAME.doChoice(s, "observatory", 0);
ok(s.stamps.includes("展望台"), "展望台：スタンプ");
GAME.doMove(s, "tower");                          // 19:00
ok(GAME.checkEnding(s), "中央タワー：エンディング条件を満たす");
ok(s.points === 21, "善行ポイントは満点21（実際：" + s.points + "）");
ok(GAME.rankOf(s) === "街の守り手", "称号は「街の守り手」");
ok(s.stamps.length === 7, "スタンプは7個（実際：" + s.stamps.length + "）");
ok(GAME.doChoice(s, "library", 0).already === true, "済んだ出来事は二重に進まない");

/* ---- 聖夜の特別スタンプ ---- */
const sx = stateAt("2026-12-24T19:00:00", ["星の切符"]);
sx.spot = "observatory";
GAME.doChoice(sx, "observatory", 0);
ok(sx.stamps.includes("聖夜の星"), "聖夜：特別スタンプがもらえる");

/* ---- UIスクリプトの煙テスト（最小DOMスタブ） ---- */
function makeEl() {
  const el = { children: [], style: {}, className: "", textContent: "", _html: "",
               appendChild(c) { this.children.push(c); return c; } };
  Object.defineProperty(el, "innerHTML", { get() { return this._html; }, set(v) { this._html = String(v == null ? "" : v); this.children = []; } });
  return el;
}
const byId = {};
const documentStub = {
  getElementById(id) { return byId[id] || (byId[id] = makeEl()); },
  createElement() { return makeEl(); }
};
const uiSandbox = { document: documentStub, console, module: { exports: {} } };
vm.createContext(uiSandbox);
vm.runInContext(core, uiSandbox);
vm.runInContext(ui, uiSandbox);
ok(byId.panel && byId.panel.children.length >= 3, "UI：最初の画面に選択肢ボタンが並ぶ");
const firstChoice = byId.panel.children.find(c => c.className === "choice");
ok(!!firstChoice && typeof firstChoice.onclick === "function", "UI：選択肢が押せる");
firstChoice.onclick();
ok(byId.status._html.includes("善行ポイント"), "UI：選ぶと状態表示が更新される");
byId.waitBtn.onclick();
byId.restBtn.onclick();
byId.restartBtn.onclick();
ok(true, "UI：時間ボタンとやり直しが例外なく動く");

console.log(failures === 0 ? "ALL PASS" : failures + " FAILURES");
process.exit(failures === 0 ? 0 : 1);
