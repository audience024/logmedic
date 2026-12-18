"""Minimal web UI on the standard library only (no extra dependencies)."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .core import diagnose

_PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>LogMedic — incident copilot</title>
<style>
body{font-family:system-ui,sans-serif;max-width:860px;margin:2rem auto;padding:0 1rem}
textarea{width:100%;height:220px;font-family:monospace}
button{padding:.5rem 1.2rem;font-size:1rem;cursor:pointer}
section{border:1px solid #ccc;border-radius:8px;padding:1rem;margin-top:1rem}
h3{margin:.2rem 0 .5rem}.mode{color:#666;font-size:.9rem}
</style></head><body>
<h1>LogMedic</h1>
<p>Paste a backend log excerpt; get a structured diagnosis:
root cause, evidence, immediate mitigation, verification.</p>
<textarea id="log" placeholder="Paste log lines here..."></textarea>
<p><button onclick="run()">Diagnose</button> <span class="mode" id="mode"></span></p>
<div id="out"></div>
<script>
async function run(){
  const log=document.getElementById('log').value;
  const res=await fetch('/api/diagnose',{method:'POST',
    headers:{'Content-Type':'application/json'},body:JSON.stringify({log})});
  const d=await res.json();
  document.getElementById('mode').textContent=
    d.mode==='demo'?'demo mode: rule-based match, not model output':'backend: '+d.mode;
  const list=a=>'<ul>'+a.map(x=>'<li>'+x.replace(/</g,'&lt;')+'</li>').join('')+'</ul>';
  document.getElementById('out').innerHTML=
    '<section><h3>Root cause</h3><p>'+d.root_cause.replace(/</g,'&lt;')+'</p></section>'+
    '<section><h3>Evidence</h3>'+list(d.evidence)+'</section>'+
    '<section><h3>Immediate mitigation</h3>'+list(d.mitigation)+'</section>'+
    '<section><h3>Verification</h3>'+list(d.verification)+'</section>';
}
</script></body></html>"""


def make_handler(backend: str):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path in ("/", "/index.html"):
                body = _PAGE.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_error(404)

        def do_POST(self):
            if self.path != "/api/diagnose":
                self.send_error(404)
                return
            length = int(self.headers.get("Content-Length", 0))
            try:
                payload = json.loads(self.rfile.read(length) or b"{}")
                result = diagnose(str(payload.get("log", "")), backend=backend)
                body = json.dumps(result.to_dict()).encode()
                status = 200
            except Exception as exc:  # surface backend errors as JSON
                body = json.dumps({"error": str(exc)}).encode()
                status = 500
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):  # keep console quiet
            pass

    return Handler


def serve(host: str = "127.0.0.1", port: int = 8000, backend: str = "auto"):
    server = ThreadingHTTPServer((host, port), make_handler(backend))
    print(f"LogMedic web UI at http://{host}:{port} (backend={backend})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()
