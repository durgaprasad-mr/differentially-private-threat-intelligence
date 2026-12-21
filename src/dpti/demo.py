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
*{box-sizing:border-box}
body{font-family:-apple-system,system-ui,"Segoe UI",sans-serif;background:#ffffff;
color:#111111;margin:0;padding:56px 28px 72px}
.wrap{max-width:1080px;margin:0 auto}
.badge{display:inline-block;background:#f5f5f7;color:#2f6f5e;border-radius:999px;
padding:7px 16px;font-size:12px;font-weight:700;letter-spacing:.08em;margin-bottom:20px}
h1{margin:0 0 12px;font-size:42px;font-weight:800;letter-spacing:-.02em;color:#000000}
.sub{color:#6e6e73;font-size:16px;line-height:1.6;max-width:640px;margin:0 0 36px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));
gap:18px;margin-bottom:22px}
.card{background:#f5f5f7;border-radius:18px;padding:26px 24px;
box-shadow:0 2px 14px rgba(0,0,0,.04)}
.card b{font-size:34px;font-weight:800;color:#000000;display:block;margin-bottom:6px}
.card span{color:#6e6e73;font-size:13px;line-height:1.45;display:block}
.panel{background:#ffffff;border:1px solid #ececf0;border-radius:18px;
padding:30px;margin-bottom:22px;box-shadow:0 4px 24px rgba(0,0,0,.05)}
.panel h3{margin:0 0 20px;font-size:18px;font-weight:700;color:#000000}
.bar{display:flex;align-items:center;gap:14px;margin:12px 0}
.bar label{width:76px;color:#6e6e73;font-size:13px;font-weight:600}
.bar .track{flex:1;background:#f0f0f2;border-radius:999px;height:22px;overflow:hidden}
.bar .fill{height:22px;border-radius:999px;background:#2f6f5e;min-width:0}
.bar output{width:64px;text-align:right;font-weight:700;color:#111111}
ul{list-style:none;margin:0;padding:0}
li{background:#f5f5f7;border-radius:999px;padding:11px 18px;margin:9px 0;
color:#333333;font-size:14px}
.spike{color:#2f6f5e;font-weight:700}
canvas{width:100%;height:150px;display:block}
</style>
<div class="wrap">
<span class="badge">● LIVE · SYNTHETIC DATA</span>
<h1>DPTI Realtime Live Demo</h1>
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
<canvas id="chart" width="900" height="150"></canvas></div>
<div class="panel"><h3>Recent synthetic events</h3><ul id="feed"></ul></div>
</div>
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
 ctx.clearRect(0,0,cv.width,cv.height);ctx.strokeStyle='#2f6f5e';ctx.lineWidth=2.5;
 ctx.lineJoin='round';ctx.lineCap='round';ctx.beginPath();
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
