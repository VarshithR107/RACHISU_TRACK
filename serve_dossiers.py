"""Static server for cpwd_output/ (the dossier browser on :8000).

python -m http.server is single-threaded: one slow request blocks every other,
and a dossier page asks for 24 thumbnails at once. ThreadingHTTPServer keeps
those in parallel, which also stops the keepalive probe from timing out behind
a page load and restarting a server that was merely busy.
"""
import argparse
import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

p = argparse.ArgumentParser()
p.add_argument("--port", type=int, default=8000)
p.add_argument("--bind", default="127.0.0.1")
p.add_argument("--directory", default="cpwd_output")
a = p.parse_args()

handler = functools.partial(SimpleHTTPRequestHandler, directory=a.directory)
srv = ThreadingHTTPServer((a.bind, a.port), handler)
srv.daemon_threads = True
print(f"dossiers on http://{a.bind}:{a.port}/dossiers/", flush=True)
srv.serve_forever()
