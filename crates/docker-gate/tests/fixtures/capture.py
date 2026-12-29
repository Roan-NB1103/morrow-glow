"""Record the Docker API requests docker-py 7.2.0 sends for DockerRunLauncher's calls."""
import json, os, socket, sys, threading
from http.server import BaseHTTPRequestHandler
import socketserver
sys.path.insert(0, sys.argv[1])  # extracted docker wheel
import docker
SOCK = os.path.join(os.getcwd(), "d.sock")
LOG = []
class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def _do(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else b""
        LOG.append({"method": self.command, "path": self.path, "body": json.loads(body) if body else None})
        if self.path.endswith("/containers/create") or "/containers/create?" in self.path:
            out = {"Id": "c0ffee", "Warnings": []}; code = 201
        elif "/networks/" in self.path and self.command == "GET":
            out = {"Id": "n1", "Name": "mg_internal"}; code = 200
        elif "/containers/c0ffee/json" in self.path:
            out = {"Id": "c0ffee", "Name": "/x", "State": {"Status": "running"}, "Config": {"Labels": {}}}; code = 200
        else:
            out = None; code = 204
        data = json.dumps(out).encode() if out is not None else b""
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
    do_GET = do_POST = do_DELETE = _do
    def log_message(self, *a): pass
class S(socketserver.ThreadingMixIn, socketserver.UnixStreamServer): daemon_threads = True
if os.path.exists(SOCK): os.remove(SOCK)
srv = S(SOCK, H); threading.Thread(target=srv.serve_forever, daemon=True).start()
c = docker.DockerClient(base_url="unix://" + SOCK, version="1.45")
k = dict(entrypoint=["/opt/morrow-glow/entry.sh"], user="10021:10021", group_add=["10010"],
         tmpfs={"/tmp": "size=512m,noexec,nosuid,nodev"}, cap_drop=["ALL"], security_opt=["no-new-privileges:true"],
         auto_remove=True, read_only=True, mem_limit="2g", pids_limit=512,
         volumes={"mg_dagster-data": {"bind": "/var/lib/dagster", "mode": "rw"},
                  "/srv/mg/secrets/prod/polaris_writer_secret": {"bind": "/run/secrets/polaris_writer_secret", "mode": "ro"}})
ct = c.containers.create(image="morrow-glow-pipeline:local", command=["dagster", "api", "execute_run", "{}"], detach=True,
                         environment={"DAGSTER_RUN_JOB_NAME": "retail_daily"}, network="mg_internal",
                         labels={"morrow-glow.run": "r1", "morrow-glow.environment": "prod"}, name="mg-run-r1", **k)
c.networks.get("mg_internal").connect(ct)
ct.start(); c.containers.get("c0ffee"); ct.stop(timeout=10)
json.dump(LOG, sys.stdout, indent=1, sort_keys=True)
srv.shutdown(); os.remove(SOCK)
