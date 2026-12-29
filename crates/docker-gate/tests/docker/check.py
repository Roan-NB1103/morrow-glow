"""Drive the gate against a real Docker daemon (called by run.sh).

Usage: python3 -I check.py GATE_SOCKET DOCKER_SOCKET SETTINGS_JSON
Prints one line per check and exits 1 if any check fails.
"""
import http.client
import json
import socket
import sys

gate_socket, docker_socket, settings_file = sys.argv[1:4]
settings = json.load(open(settings_file))
failures = 0


class UnixConnection(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("docker")
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(self.path)


def call(path_socket, method, path, body=None):
    connection = UnixConnection(path_socket)
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"} if data else {}
    connection.request(method, path, body=data, headers=headers)
    reply = connection.getresponse()
    text = reply.read()
    connection.close()
    return reply.status, (json.loads(text) if text else None)


def check(name, ok, detail=""):
    global failures
    failures += 0 if ok else 1
    print(f"{'ok  ' if ok else 'FAIL'} {name}{': ' + str(detail) if detail and not ok else ''}")


def body(**changes):
    """A create body as docker-py sends it, for this test's policy."""
    net = settings["network"]
    created = {
        "Image": settings["image"], "Entrypoint": ["/bin/sh", "-c"], "Cmd": [settings["script"]],
        "User": settings["user"], "Env": ["PROBE=1"], "Labels": {"morrow-glow.environment": settings["environment"]},
        "AttachStdin": False, "AttachStdout": False, "AttachStderr": False, "OpenStdin": False, "StdinOnce": False,
        "Tty": False, "NetworkDisabled": False, "NetworkingConfig": {net: None},
        "Volumes": {"/data": {}, "/scratch": {}},
        "HostConfig": {
            "Binds": [f"{settings['data_volume']}:/data:rw", f"{settings['noexec_volume']}:/scratch:rw"],
            "Tmpfs": {"/tmp": "size=16m,noexec,nosuid,nodev"}, "ReadonlyRootfs": True, "CapDrop": ["ALL"],
            "SecurityOpt": ["no-new-privileges:true"], "NetworkMode": net,
            "Memory": settings["memory_bytes"], "PidsLimit": settings["pids"],
        },
    }
    for path, value in changes.items():
        target = created
        *parents, last = path.split("__")
        for parent in parents:
            target = target[parent]
        target[last] = value
    return created


# The allowed run, end to end through the gate.
status, reply = call(gate_socket, "POST", "/containers/create?name=" + settings["name"], body())
check("allowed create", status == 201, (status, reply))
container = (reply or {}).get("Id", "missing")
status, _ = call(gate_socket, "POST", f"/containers/{container}/start")
check("start", status == 204, status)
status, reply = call(gate_socket, "POST", f"/containers/{container}/wait")
check("wait: the probe exits 0", status == 200 and reply.get("StatusCode") == 0, (status, reply))
status, reply = call(gate_socket, "GET", f"/containers/{container}/json")
check("inspect", status == 200 and reply["HostConfig"]["ReadonlyRootfs"] is True, status)
status, _ = call(gate_socket, "POST", f"/containers/{container}/exec", {"Cmd": ["id"]})
check("exec refused", status == 403, status)

# Creates that would widen the container's reach never reach Docker.
before = call(docker_socket, "GET", "/containers/json?all=1")[1]
for name, changed in [
    ("host root mount", body(HostConfig__Binds=["/:/host:rw"])),
    ("Docker socket mount", body(HostConfig__Binds=["/var/run/docker.sock:/var/run/docker.sock"])),
    ("privileged", body(HostConfig__Privileged=True)),
    ("root user", body(User="0:0")),
    ("added capability", body(HostConfig__CapAdd=["SYS_ADMIN"])),
    ("writable root", body(HostConfig__ReadonlyRootfs=False)),
    ("host network", body(HostConfig__NetworkMode="host")),
    ("no memory limit", body(HostConfig__Memory=None)),
    ("other image", body(Image="alpine:latest")),
]:
    status, _ = call(gate_socket, "POST", "/containers/create", changed)
    check(f"refused: {name}", status == 403, status)
status, _ = call(gate_socket, "POST", "/images/create?fromImage=alpine&tag=latest")
check("refused: pull", status == 403, status)
after = call(docker_socket, "GET", "/containers/json?all=1")[1]
check("no container created by a refused request", len(after) == len(before), (len(before), len(after)))

# A container made outside the gate cannot be driven through it.
status, outsider = call(docker_socket, "POST", "/containers/create", {"Image": settings["image"], "Cmd": ["true"]})
outsider_id = (outsider or {}).get("Id", "missing")
for method, path in [("GET", "json"), ("POST", "start"), ("POST", "stop")]:
    status, _ = call(gate_socket, method, f"/containers/{outsider_id}/{path}")
    check(f"refused on an outside container: {path}", status == 403, status)
call(docker_socket, "DELETE", f"/containers/{outsider_id}?force=1")

# The probe's findings, read with the real socket (logs are not a gate call).
connection = UnixConnection(docker_socket)
connection.request("GET", f"/containers/{container}/logs?stdout=1&stderr=1")
raw = connection.getresponse().read()
lines = []
while len(raw) >= 8:  # Docker's multiplexed log frames: 8-byte header, then the payload
    size = int.from_bytes(raw[4:8], "big")
    lines += raw[8:8 + size].decode().splitlines()
    raw = raw[8 + size:]
print("probe:", " ".join(lines))
for expected in settings["expect"]:
    check(f"inside: {expected}", expected in lines, lines)
status, _ = call(gate_socket, "DELETE", f"/containers/{container}?force=1")
check("remove", status == 204, status)
sys.exit(1 if failures else 0)
