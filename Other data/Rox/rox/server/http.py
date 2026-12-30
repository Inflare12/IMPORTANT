from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse
from rox.server.account import AccountService
from rox.server.billing import BillingWebhookService
from rox.server.entitlements import EntitlementService
from rox.server.store import AccountStore
from rox.server.usage import UsageLedger

class ROXAPI:
    def __init__(self, db_path, billing_secret: bytes | None = None):
        self.store=AccountStore(db_path)
        self.accounts=AccountService(self.store)
        self.usage=UsageLedger(self.store)
        self.entitlements=EntitlementService(self.store)
        self.billing=BillingWebhookService(self.store,billing_secret or os.urandom(32))

    def handler(self):
        api=self
        class Handler(BaseHTTPRequestHandler):
            def _send(self,status,payload):
                raw=json.dumps(payload,sort_keys=True).encode()
                self.send_response(status)
                self.send_header("Content-Type","application/json")
                self.send_header("Access-Control-Allow-Origin","*")
                self.send_header("Access-Control-Allow-Headers","Content-Type,Authorization,X-ROX-Signature")
                self.end_headers()
                self.wfile.write(raw)
            def do_OPTIONS(self):
                self.send_response(204)
                self.send_header("Access-Control-Allow-Origin","*")
                self.send_header("Access-Control-Allow-Headers","Content-Type,Authorization,X-ROX-Signature")
                self.send_header("Access-Control-Allow-Methods","GET,POST,OPTIONS")
                self.end_headers()
            def _body(self):
                n=int(self.headers.get("Content-Length","0"))
                return json.loads(self.rfile.read(n) or b"{}")
            def _user(self):
                value=self.headers.get("Authorization","")
                token=value.removeprefix("Bearer ").strip()
                return api.accounts.user_for_token(token) if token else None
            def do_POST(self):
                try:
                    path=urlparse(self.path).path
                    body=self._body()
                    if path=="/v1/auth/register":
                        return self._send(201,{"token":api.accounts.register(body.get("email",""),body.get("password",""))})
                    if path=="/v1/auth/login":
                        return self._send(200,{"token":api.accounts.login(body.get("email",""),body.get("password",""))})
                    if path=="/v1/auth/logout":
                        token=self.headers.get("Authorization","").removeprefix("Bearer ").strip()
                        api.accounts.logout(token); return self._send(204,{})
                    if path=="/v1/auth/delete":
                        user=self._user()
                        if not user: return self._send(401,{"error":"unauthorized"})
                        api.accounts.delete_account(user); return self._send(204,{})
                    if path=="/v1/billing/webhook":
                        raw=json.dumps(body,sort_keys=True,separators=(",",":")).encode()
                        api.billing.apply(raw,self.headers.get("X-ROX-Signature",""))
                        return self._send(200,{"ok":True})
                    return self._send(404,{"error":"not_found"})
                except (ValueError,PermissionError) as exc:
                    return self._send(400,{"error":str(exc)})
                except Exception:
                    return self._send(500,{"error":"internal_error"})
            def do_GET(self):
                user=self._user()
                if not user: return self._send(401,{"error":"unauthorized"})
                path=urlparse(self.path).path
                if path=="/v1/account":
                    return self._send(200,{"user_id":user,"credits":api.usage.balance(user),"entitlements":api.entitlements.get(user)})
                if path=="/v1/usage":
                    with api.store.connect() as db:
                        rows=db.execute("SELECT request_id,model,input_tokens,output_tokens,tool_calls,estimated_cost,created_at FROM usage_events WHERE user_id=? ORDER BY created_at DESC LIMIT 200",(user,)).fetchall()
                    return self._send(200,{"events":[dict(x) for x in rows]})
                if path=="/v1/entitlements":
                    return self._send(200,api.entitlements.get(user))
                return self._send(404,{"error":"not_found"})
            def log_message(self,*args): pass
        return Handler

def serve(api: ROXAPI, host="127.0.0.1", port=8765) -> None:
    ThreadingHTTPServer((host,port),api.handler()).serve_forever()
