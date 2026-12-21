"""Realtime live demo: simulated threat events through the DP pipeline.

Synthetic events stream into disjoint fixed windows (``LiveWindows``); each
window is released once with differential privacy and shown on a small
dashboard that updates every tick. Standard library only, so the demo runs
with the core install: ``dpti-demo`` then open http://127.0.0.1:8765
"""

import argparse
import json
import random
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .pipeline import LiveWindows, WindowPlan

CATEGORIES = ("phishing", "malware", "brute-force", "c2-beacon", "ransomware", "scan")
EDGES = (0.0, 2.5, 5.0, 7.5, 10.0)
WINDOW_SECONDS = 5
WINDOWS_PER_PLAN = 720  # one hour of 5-second windows per plan


class DemoState:
    """Thread-safe simulated stream + DP window releases."""

    def __init__(self, epsilon: float = 0.5, seed: int | None = None) -> None:
        self.epsilon = epsilon
        self._rng = random.Random(seed)
        self._lock = threading.Lock()
        self._plan_start = 0
        self._live = self._new_plan()
        self._window = 0
        self.events_ingested = 0
        self.releases: list[dict] = []
        self.recent_events: list[dict] = []

    def _new_plan(self) -> LiveWindows:
        plan = WindowPlan(
            start=self._plan_start,
            width=WINDOW_SECONDS,
            windows=WINDOWS_PER_PLAN,
            edges=EDGES,
        )
        return LiveWindows(plan, epsilon=self.epsilon)

    def tick(self) -> dict:
        """Generate one window of synthetic events and release it privately."""
        with self._lock:
            spike = self._rng.random() < 0.12
            count = self._rng.randint(18, 42) if spike else self._rng.randint(3, 14)
            base = self._plan_start + self._window * WINDOW_SECONDS
            for _ in range(count):
                severity = min(10.0, max(0.0, self._rng.gauss(7.5 if spike else 4.5, 2.0)))
                event = {
                    "timestamp": base + self._rng.randrange(WINDOW_SECONDS),
                    "severity": round(severity, 1),
                    "category": self._rng.choice(CATEGORIES),
                }
                self._live.ingest(event)
                self.recent_events.append(event)
            self.events_ingested += count
            self.recent_events = self.recent_events[-8:]
            release = self._live.close(self._window)
            record = {
                "window": self._window,
                "start": release.start,
                "end": release.end,
                "noisy_counts": [round(c, 2) for c in release.noisy_counts],
                "noisy_total": round(release.noisy_total, 2),
                "spike": spike,
            }
            self.releases.append(record)
            self.releases = self.releases[-30:]
            self._window += 1
            if self._window >= WINDOWS_PER_PLAN:
                self._plan_start += WINDOWS_PER_PLAN * WINDOW_SECONDS
                self._window = 0
                self._live = self._new_plan()
            return record

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "epsilon_per_window": self.epsilon,
                "edges": list(EDGES),
                "events_ingested": self.events_ingested,
                "releases": list(self.releases),
                "recent_events": list(reversed(self.recent_events)),
            }


_PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>DPTI — Realtime Live Demo</title>
<style>
body{font-family:system-ui,sans-serif;background:#f7f7f5;color:#1a1a1a;margin:0;padding:24px}
h1{margin:0 0 4px}.sub{color:#6b6b6b;margin-bottom:20px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));
gap:14px;margin-bottom:20px}
.card{background:#ffffff;border:1px solid #e2e2e0;border-radius:8px;padding:16px}
.card b{font-size:28px;display:block}.card span{color:#6b6b6b;font-size:13px}
.panel{background:#ffffff;border:1px solid #e2e2e0;border-radius:8px;
padding:16px;margin-bottom:16px}
.bar{display:flex;align-items:center;gap:10px;margin:6px 0}
.bar label{width:90px;color:#6b6b6b;font-size:13px}
.bar .track{flex:1;background:#eeeeec;border-radius:6px;height:20px}
.bar .fill{height:20px;border-radius:6px;background:#2f6f5e}
.bar output{width:60px;text-align:right}
li{color:#333333}.spike{color:#b45309;font-weight:700}
canvas{width:100%;height:140px}
</style>
<h1>🛡️ DPTI Realtime Live Demo</h1>
<p class="sub">Simulated threat events → differential-privacy window releases, updating live.
Synthetic data only; each disjoint 5-second window is released once.</p>
<div class="cards">
<div class="card"><b id="events">–</b><span>synthetic events ingested</span></div>
<div class="card"><b id="total">–</b><span>latest window noisy total (DP)</span></div>
<div class="card"><b id="eps">–</b><span>epsilon per window</span></div>
<div class="card"><b id="windows">–</b><span>windows released</span></div>
</div>
<div class="panel"><h3>Latest window — noisy severity histogram</h3><div id="bars"></div></div>
<div class="panel"><h3>Noisy total per window</h3>
<canvas id="chart" width="900" height="140"></canvas></div>
<div class="panel"><h3>Recent synthetic events</h3><ul id="feed"></ul></div>
<script>
async function refresh(){
 const s=await (await fetch('/api/state')).json();
 const last=s.releases[s.releases.length-1];
 document.getElementById('events').textContent=s.events_ingested;
 document.getElementById('total').textContent=last?last.noisy_total:'–';
 document.getElementById('eps').textContent=s.epsilon_per_window;
 document.getElementById('windows').textContent=s.releases.length;
 const max=Math.max(1,...(last?last.noisy_counts:[1]));
 document.getElementById('bars').innerHTML=(last?last.noisy_counts:[]).map((c,i)=>
  `<div class="bar"><label>${s.edges[i]}–${s.edges[i+1]??'∞'}</label>`+
  `<div class="track"><div class="fill" style="width:${100*c/max}%"></div></div>`+
  `<output>${c}</output></div>`).join('');
 document.getElementById('feed').innerHTML=s.recent_events.map(e=>
  `<li>t=${e.timestamp}s · ${e.category} · severity ${e.severity}</li>`).join('')+
  (last&&last.spike?'<li class="spike">⚠ simulated spike window</li>':'');
 const cv=document.getElementById('chart'),ctx=cv.getContext('2d');
 ctx.clearRect(0,0,cv.width,cv.height);ctx.strokeStyle='#2f6f5e';ctx.lineWidth=2;ctx.beginPath();
 const vals=s.releases.map(r=>r.noisy_total),m=Math.max(1,...vals);
 vals.forEach((v,i)=>{const x=i/(Math.max(1,vals.length-1))*cv.width;
  const y=cv.height-8-(v/m)*(cv.height-16);
  i?ctx.lineTo(x,y):ctx.moveTo(x,y)});ctx.stroke();
}
refresh();setInterval(refresh,700);
</script></html>"""


def make_handler(state: DemoState):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 - http.server API
            if self.path == "/api/state":
                body = json.dumps(state.snapshot()).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
            elif self.path in ("/", "/index.html"):
                body = _PAGE.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
            else:
                self.send_response(404)
                body = b"not found"
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):  # keep the demo terminal clean
            pass

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--epsilon",
        type=float,
        default=0.5,
        help="privacy budget per disjoint window (default 0.5)",
    )
    parser.add_argument(
        "--interval", type=float, default=1.0, help="seconds between window releases (default 1)"
    )
    args = parser.parse_args()
    state = DemoState(epsilon=args.epsilon)
    state.tick()  # first release immediately so the dashboard is never empty

    def loop():
        while True:
            time.sleep(args.interval)
            state.tick()

    threading.Thread(target=loop, daemon=True).start()
    server = ThreadingHTTPServer((args.host, args.port), make_handler(state))
    print(f"DPTI live demo: http://{args.host}:{args.port}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
