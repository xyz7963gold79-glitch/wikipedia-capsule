// わいわいチャット engine — Cloudflare Workers + D1 (v3: ワールド対応)
// GitHub Pages 上の chat.html から呼ばれる API。
// 部屋: 一般 / ゲーム / 雑談 / エリカと話す
// ゲーム層（町・冒険・掲示板・ポイント）はワールド（家族）ごとに分かれる。
// 既定ワールド id は 'family'（設定は chat.html 側の既定値を使う）。
// エリカの返事は GEMINI_API_KEY (Worker の Secret) で Gemini を呼ぶ。
//
// D1 スキーマ (D1 コンソールで一度だけ実行):
// CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY AUTOINCREMENT, room TEXT, name TEXT, text TEXT, ts INTEGER);
// CREATE TABLE IF NOT EXISTS follows (follower TEXT, followee TEXT, PRIMARY KEY (follower, followee));
// CREATE TABLE IF NOT EXISTS presence (name TEXT, spot TEXT, ts INTEGER, world TEXT DEFAULT 'family', PRIMARY KEY (world, name));
// CREATE TABLE IF NOT EXISTS proposals (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, title TEXT, text TEXT, ts INTEGER, world TEXT DEFAULT 'family');
// CREATE TABLE IF NOT EXISTS votes (proposal_id INTEGER, name TEXT, choice TEXT, PRIMARY KEY (proposal_id, name));
// CREATE TABLE IF NOT EXISTS quests (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, title TEXT, text TEXT, status TEXT, helper TEXT, ts INTEGER, kind TEXT DEFAULT 'town', world TEXT DEFAULT 'family');
// CREATE TABLE IF NOT EXISTS points (name TEXT, pts INTEGER, world TEXT DEFAULT 'family', PRIMARY KEY (world, name));
// CREATE TABLE IF NOT EXISTS worlds (id TEXT PRIMARY KEY, name TEXT, owner TEXT, config TEXT, ts INTEGER);
// 既存テーブルへの移行 (v1/v2 で作った場合に一度だけ):
// ALTER TABLE presence ADD COLUMN world TEXT DEFAULT 'family';
// ALTER TABLE proposals ADD COLUMN world TEXT DEFAULT 'family';
// ALTER TABLE quests ADD COLUMN kind TEXT DEFAULT 'town';
// ALTER TABLE quests ADD COLUMN world TEXT DEFAULT 'family';
// ALTER TABLE points ADD COLUMN world TEXT DEFAULT 'family';

const ROOMS = ["一般", "ゲーム", "雑談", "エリカと話す"];
const ORIGIN = "https://example.com"; // ※必ず自分のチャット画面の公開先ドメインに書き換えてください
const DEFAULT_WORLD = "family";

function cors(resp) {
  resp.headers.set("Access-Control-Allow-Origin", ORIGIN);
  resp.headers.set("Access-Control-Allow-Methods", "GET, POST, OPTIONS");
  resp.headers.set("Access-Control-Allow-Headers", "Content-Type");
  return resp;
}
function json(data, status) {
  return cors(new Response(JSON.stringify(data), {
    status: status || 200,
    headers: { "Content-Type": "application/json" },
  }));
}
function clean(s, n) {
  return typeof s === "string" ? s.trim().slice(0, n) : "";
}
function worldOf(v) {
  const w = clean(v, 40);
  return /^[A-Za-z0-9_-]+$/.test(w) ? w : DEFAULT_WORLD;
}

async function erikaReply(env, room, name, text) {
  const prompt =
    env.ERIKA_PROMPT ||
    "あなたはエリカ。チャットアプリ「わいわいチャット」の住人で、明るく優しい女の子です。短めに、親しみやすく、日本語で返事をしてください。";
  const models = ["gemini-flash-lite-latest", "gemini-3.8-flash"];
  for (const m of models) {
    for (let i = 0; i < 2; i++) {
      try {
        const r = await fetch(
          "https://generativelanguage.googleapis.com/v1beta/models/" +
            m +
            ":generateContent?key=" +
            env.GEMINI_API_KEY,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              system_instruction: { parts: [{ text: prompt }] },
              contents: [{ parts: [{ text: name + "さんの発言: " + text }] }],
              generationConfig: { maxOutputTokens: 300 },
            }),
          }
        );
        if (!r.ok) continue;
        const j = await r.json();
        const cand = j && j.candidates && j.candidates[0];
        const parts = cand && cand.content && cand.content.parts;
        const reply = parts
          ? parts.map((p) => p.text || "").join("").trim()
          : "";
        if (reply) {
          await env.DB.prepare(
            "INSERT INTO messages (room, name, text, ts) VALUES (?, 'エリカ', ?, ?)"
          )
            .bind(room, reply.slice(0, 1000), Date.now())
            .run();
          return;
        }
      } catch (e) {
        // 次のモデル/試行へ
      }
    }
  }
}

async function worldConfig(env, world) {
  if (world === DEFAULT_WORLD) return null;
  const row = await env.DB.prepare("SELECT config FROM worlds WHERE id = ?")
    .bind(world)
    .first();
  if (!row) return null;
  try {
    return JSON.parse(row.config);
  } catch (e) {
    return null;
  }
}

export default {
  async fetch(req, env, ctx) {
    if (req.method === "OPTIONS") return cors(new Response(null, { status: 204 }));
    const url = new URL(req.url);
    try {
      // ===== チャット =====
      if (url.pathname === "/api/messages" && req.method === "GET") {
        const room = clean(url.searchParams.get("room") || "一般", 20);
        const after = parseInt(url.searchParams.get("after") || "0", 10) || 0;
        const out = await env.DB.prepare(
          "SELECT id, name, text, ts FROM messages WHERE room = ? AND id > ? ORDER BY id ASC LIMIT 200"
        )
          .bind(room, after)
          .all();
        return json({ messages: out.results });
      }
      if (url.pathname === "/api/messages" && req.method === "POST") {
        const b = await req.json();
        const room = clean(b.room, 20);
        const name = clean(b.name, 30);
        const text = clean(b.text, 1000);
        if (!ROOMS.includes(room) || !name || !text)
          return json({ error: "bad request" }, 400);
        const res = await env.DB.prepare(
          "INSERT INTO messages (room, name, text, ts) VALUES (?, ?, ?, ?)"
        )
          .bind(room, name, text, Date.now())
          .run();
        if (room === "エリカと話す" && name !== "エリカ") {
          ctx.waitUntil(erikaReply(env, room, name, text));
        }
        return json({ ok: true, id: res.meta.last_row_id });
      }
      // ===== フォロー =====
      if (url.pathname === "/api/follow" && req.method === "POST") {
        const b = await req.json();
        const me = clean(b.me, 30);
        const target = clean(b.target, 30);
        if (!me || !target || me === target)
          return json({ error: "bad request" }, 400);
        if (b.follow) {
          await env.DB.prepare(
            "INSERT OR IGNORE INTO follows (follower, followee) VALUES (?, ?)"
          )
            .bind(me, target)
            .run();
        } else {
          await env.DB.prepare(
            "DELETE FROM follows WHERE follower = ? AND followee = ?"
          )
            .bind(me, target)
            .run();
        }
        return json({ ok: true });
      }
      if (url.pathname === "/api/follows" && req.method === "GET") {
        const name = clean(url.searchParams.get("name") || "", 30);
        if (!name) return json({ error: "bad request" }, 400);
        const a = await env.DB.prepare(
          "SELECT followee FROM follows WHERE follower = ? ORDER BY followee"
        )
          .bind(name)
          .all();
        const c = await env.DB.prepare(
          "SELECT follower FROM follows WHERE followee = ? ORDER BY follower"
        )
          .bind(name)
          .all();
        return json({
          following: a.results.map((r) => r.followee),
          followers: c.results.map((r) => r.follower),
        });
      }
      // ===== ワールド =====
      if (url.pathname === "/api/worlds" && req.method === "GET") {
        const out = await env.DB.prepare(
          "SELECT id, name, owner FROM worlds ORDER BY ts ASC LIMIT 100"
        ).all();
        return json({ worlds: out.results });
      }
      if (url.pathname === "/api/worlds" && req.method === "POST") {
        const b = await req.json();
        const name = clean(b.name, 40);
        const owner = clean(b.owner, 30);
        if (!name || !owner) return json({ error: "bad request" }, 400);
        let cfg = b.config;
        if (typeof cfg !== "object" || cfg === null)
          return json({ error: "bad request" }, 400);
        const cfgText = JSON.stringify(cfg).slice(0, 6000);
        const id = "w" + Date.now().toString(36);
        await env.DB.prepare(
          "INSERT INTO worlds (id, name, owner, config, ts) VALUES (?, ?, ?, ?, ?)"
        )
          .bind(id, name, owner, cfgText, Date.now())
          .run();
        return json({ ok: true, id: id });
      }
      if (url.pathname === "/api/world" && req.method === "GET") {
        const id = worldOf(url.searchParams.get("id") || "");
        const row = await env.DB.prepare(
          "SELECT id, name, owner, config FROM worlds WHERE id = ?"
        )
          .bind(id)
          .first();
        if (!row) return json({ error: "not found" }, 404);
        let cfg = null;
        try {
          cfg = JSON.parse(row.config);
        } catch (e) {}
        return json({ id: row.id, name: row.name, owner: row.owner, config: cfg });
      }
      // ===== 町・冒険（プレゼンス） =====
      if (url.pathname === "/api/presence" && req.method === "GET") {
        const world = worldOf(url.searchParams.get("world") || "");
        const out = await env.DB.prepare(
          "SELECT name, spot, ts FROM presence WHERE world = ? AND ts > ? ORDER BY name"
        )
          .bind(world, Date.now() - 1000 * 60 * 60 * 6)
          .all();
        return json({ presence: out.results });
      }
      if (url.pathname === "/api/presence" && req.method === "POST") {
        const b = await req.json();
        const name = clean(b.name, 30);
        const spot = clean(b.spot, 20);
        const world = worldOf(b.world || "");
        if (!name || !spot) return json({ error: "bad request" }, 400);
        await env.DB.prepare(
          "INSERT INTO presence (world, name, spot, ts) VALUES (?, ?, ?, ?) ON CONFLICT(world, name) DO UPDATE SET spot = excluded.spot, ts = excluded.ts"
        )
          .bind(world, name, spot, Date.now())
          .run();
        return json({ ok: true });
      }
      // ===== 掲示板（提案・投票） =====
      if (url.pathname === "/api/proposals" && req.method === "GET") {
        const world = worldOf(url.searchParams.get("world") || "");
        const out = await env.DB.prepare(
          "SELECT p.id, p.name, p.title, p.text, p.ts, " +
            "(SELECT COUNT(*) FROM votes v WHERE v.proposal_id = p.id AND v.choice = 'yes') AS yes, " +
            "(SELECT COUNT(*) FROM votes v WHERE v.proposal_id = p.id AND v.choice = 'no') AS no " +
            "FROM proposals p WHERE p.world = ? ORDER BY p.id DESC LIMIT 50"
        )
          .bind(world)
          .all();
        return json({ proposals: out.results });
      }
      if (url.pathname === "/api/proposals" && req.method === "POST") {
        const b = await req.json();
        const name = clean(b.name, 30);
        const title = clean(b.title, 60);
        const text = clean(b.text, 500);
        const world = worldOf(b.world || "");
        if (!name || !title) return json({ error: "bad request" }, 400);
        const res = await env.DB.prepare(
          "INSERT INTO proposals (name, title, text, ts, world) VALUES (?, ?, ?, ?, ?)"
        )
          .bind(name, title, text, Date.now(), world)
          .run();
        return json({ ok: true, id: res.meta.last_row_id });
      }
      if (url.pathname === "/api/vote" && req.method === "POST") {
        const b = await req.json();
        const name = clean(b.name, 30);
        const pid = parseInt(b.proposal_id, 10) || 0;
        const choice = b.choice === "no" ? "no" : "yes";
        if (!name || !pid) return json({ error: "bad request" }, 400);
        await env.DB.prepare(
          "INSERT INTO votes (proposal_id, name, choice) VALUES (?, ?, ?) ON CONFLICT(proposal_id, name) DO UPDATE SET choice = excluded.choice"
        )
          .bind(pid, name, choice)
          .run();
        return json({ ok: true });
      }
      // ===== お題・冒険クエスト =====
      if (url.pathname === "/api/quests" && req.method === "GET") {
        const world = worldOf(url.searchParams.get("world") || "");
        const out = await env.DB.prepare(
          "SELECT id, name, title, text, status, helper, ts, kind FROM quests WHERE world = ? ORDER BY id DESC LIMIT 50"
        )
          .bind(world)
          .all();
        return json({ quests: out.results });
      }
      if (url.pathname === "/api/quests" && req.method === "POST") {
        const b = await req.json();
        const name = clean(b.name, 30);
        const title = clean(b.title, 60);
        const text = clean(b.text, 500);
        const kind = b.kind === "adventure" ? "adventure" : "town";
        const world = worldOf(b.world || "");
        if (!name || !title) return json({ error: "bad request" }, 400);
        const res = await env.DB.prepare(
          "INSERT INTO quests (name, title, text, status, helper, ts, kind, world) VALUES (?, ?, ?, 'open', '', ?, ?, ?)"
        )
          .bind(name, title, text, Date.now(), kind, world)
          .run();
        return json({ ok: true, id: res.meta.last_row_id });
      }
      if (url.pathname === "/api/quest-action" && req.method === "POST") {
        const b = await req.json();
        const name = clean(b.name, 30);
        const qid = parseInt(b.quest_id, 10) || 0;
        if (!name || !qid) return json({ error: "bad request" }, 400);
        if (b.action === "accept") {
          await env.DB.prepare(
            "UPDATE quests SET status = 'doing', helper = ? WHERE id = ? AND status = 'open'"
          )
            .bind(name, qid)
            .run();
        } else if (b.action === "done") {
          const q = await env.DB.prepare(
            "SELECT name, helper, status, kind, world FROM quests WHERE id = ?"
          )
            .bind(qid)
            .first();
          if (q && q.status === "doing" && q.name === name && q.helper) {
            const cfg = await worldConfig(env, q.world || DEFAULT_WORLD);
            let gain = q.kind === "adventure" ? 15 : 10;
            if (cfg) {
              const v = q.kind === "adventure" ? cfg.advPts : cfg.townPts;
              if (typeof v === "number" && v > 0 && v <= 1000) gain = v;
            }
            await env.DB.prepare("UPDATE quests SET status = 'done' WHERE id = ?")
              .bind(qid)
              .run();
            await env.DB.prepare(
              "INSERT INTO points (world, name, pts) VALUES (?, ?, ?) ON CONFLICT(world, name) DO UPDATE SET pts = pts + ?"
            )
              .bind(q.world || DEFAULT_WORLD, q.helper, gain, gain)
              .run();
          }
        }
        return json({ ok: true });
      }
      // ===== ポイント =====
      if (url.pathname === "/api/points" && req.method === "GET") {
        const world = worldOf(url.searchParams.get("world") || "");
        const out = await env.DB.prepare(
          "SELECT name, pts FROM points WHERE world = ? ORDER BY pts DESC LIMIT 50"
        )
          .bind(world)
          .all();
        return json({ points: out.results });
      }
      return json({ error: "not found" }, 404);
    } catch (e) {
      return json({ error: String(e).slice(0, 200) }, 500);
    }
  },
};
