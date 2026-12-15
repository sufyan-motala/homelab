"""Tiny Prometheus exporter: current Plex streams, read from Tautulli's get_activity (stdlib only)."""
import json
import os
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

URL = "%s/api/v2?apikey=%s&cmd=get_activity" % (os.environ["TAUTULLI_URL"], os.environ["TAUTULLI_API_KEY"])
FIELDS = {
    "plex_streams": "stream_count",
    "plex_streams_direct": "stream_count_direct_play",
    "plex_streams_transcode": "stream_count_transcode",
}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            with urllib.request.urlopen(URL, timeout=3) as r:
                data = json.load(r)["response"]["data"]
            lines = ["# TYPE %s gauge\n%s %d" % (m, m, int(data[k])) for m, k in FIELDS.items()]
            body, code = "\n".join(lines) + "\n", 200
        except Exception as e:  # Tautulli down: 503 marks the target down instead of exporting a fake 0
            body, code = "error: %s\n" % e, 503
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; version=0.0.4")
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *args):
        pass


HTTPServer(("0.0.0.0", 9199), Handler).serve_forever()
