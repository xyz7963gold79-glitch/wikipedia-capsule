# -*- coding: utf-8 -*-
"""AIS API側の照合組み込み（参照実装）。

試用キーの照合を、APIの受け口側でどう使うかの参照実装です。
handle_request(headers, path) が、ヘッダ X-AIS-Trial-Key の値を
trialkey の台帳で照合し、HTTPの状態コードと応答の辞書を返します。

正直な線引き:
- これは参照実装（この機械のローカル台帳に対する照合）です。
- 本番の AIS API（Cloudflare Worker）への組み込みとデプロイは
  まだ行っていません。Worker側の置き換え手順の見本として
  worker_trial_verify.js を同梱します（未デプロイ）。
- 照合の実体は trialkey.verify_and_record で、無効化は台帳を
  読み直すため次の照合から効きます。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trialkey  # noqa: E402

STATUS_BY_CODE = {
    "ok": 200,
    "unknown_key": 401,
    "key_revoked": 403,
    "key_rotated": 403,
    "key_expired": 403,
    "out_of_scope": 403,
    "limit_exceeded": 403,
    "rate_limited": 429,
}


def handle_request(headers, path, ledger_path=None, usage_path=None):
    """(状態コード, 応答辞書) を返す。headers は辞書（キーは大小無視）。"""
    lowered = {str(k).lower(): v for k, v in (headers or {}).items()}
    key = lowered.get("x-ais-trial-key")
    if not key:
        return 401, {"ok": False, "code": "unknown_key",
                     "message": "試用キーが指定されていません"}
    ok, code, key_id = trialkey.verify_and_record(
        ledger_path or trialkey.DEFAULT_LEDGER,
        usage_path or trialkey.DEFAULT_USAGE,
        key, path)
    status = STATUS_BY_CODE.get(code, 403)
    if ok:
        return status, {"ok": True, "code": "ok", "key_id": key_id,
                        "endpoint": trialkey.normalize_endpoint(path)}
    return status, {"ok": False, "code": code, "key_id": key_id,
                    "endpoint": trialkey.normalize_endpoint(path)}
