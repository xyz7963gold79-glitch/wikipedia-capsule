// AIS API (Cloudflare Worker) 側の試用キー照合 ― 置き換え手順の見本。
//
// 正直な線引き: この見本は本番Workerへ組み込み・デプロイしていません。
// 現行Workerの /key 配下は静的スナップショット方式です。本番化する時は、
// 台帳を KV 等の動的ストアへ置き、下記の照合を GET 経路の前段へ入れます。
// 照合ルールは trialkey.py の check_record と同じ意味にそろえてあります:
// unknown_key(401) / key_revoked・key_expired・key_rotated・
// out_of_scope・limit_exceeded(403) / rate_limited(429)。
// key_rotated（v0.2.0で追加）: 交代済みキーで、猶予（rotation.grace_until）
// を過ぎた物。猶予内は通常どおり通す。
//
// 台帳レコード（KVに置く形）: キーのSHA-256ハッシュをキー名にし、
// 値に {id, holder, endpoints, expires_at, max_calls, rate_per_minute,
//       calls, status} を持たせる。平文は保存しない。

async function sha256hex(text) {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(buf)].map(b => b.toString(16).padStart(2, "0")).join("");
}

// env.TRIALKEYS: KV namespace（想定）
// 戻り値: null=通過 / Response=拒否
export async function verifyTrialKey(request, env, pathname) {
  const key = request.headers.get("X-AIS-Trial-Key");
  if (!key) return new Response(JSON.stringify({ ok: false, code: "unknown_key" }), { status: 401 });
  const rec = await env.TRIALKEYS.get("hash:" + (await sha256hex(key)), "json");
  if (!rec) return new Response(JSON.stringify({ ok: false, code: "unknown_key" }), { status: 401 });
  if (rec.status !== "active") return new Response(JSON.stringify({ ok: false, code: "key_revoked" }), { status: 403 });
  if (rec.rotation && rec.rotation.next_id && rec.rotation.grace_until && new Date(rec.rotation.grace_until.replace(" ", "T")) < new Date()) return new Response(JSON.stringify({ ok: false, code: "key_rotated" }), { status: 403 });
  if (new Date(rec.expires_at.replace(" ", "T")) < new Date()) return new Response(JSON.stringify({ ok: false, code: "key_expired" }), { status: 403 });
  if (!rec.endpoints.includes(pathname)) return new Response(JSON.stringify({ ok: false, code: "out_of_scope" }), { status: 403 });
  if (rec.calls >= rec.max_calls) return new Response(JSON.stringify({ ok: false, code: "limit_exceeded" }), { status: 403 });
  // 頻度上限（1分窓）は本番では別カウンタで数える。ここでは省略し、
  // trialkey.py 側の滑走窓の実装を正とする。
  rec.calls += 1;
  await env.TRIALKEYS.put("hash:" + (await sha256hex(key)), JSON.stringify(rec));
  return null;
}
