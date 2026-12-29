"""Setup of tests/objects/run.sh: buckets runs-dev and runs-prod, the reader
runs-dev-reader of runs-dev only (the policy measured on RustFS 1.0.7 on
2026-12-29) and the object both tests read. Waits for RustFS to answer.
Uses the botocore of the pipeline image (dlt's; no boto3 there); prints no
key."""
import hashlib
import json
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, "/opt/morrow-glow/ingest-site")
import botocore.session  # noqa: E402
from botocore.auth import SigV4Auth  # noqa: E402
from botocore.awsrequest import AWSRequest  # noqa: E402
from botocore.config import Config  # noqa: E402
from botocore.credentials import Credentials  # noqa: E402

keys, endpoint = sys.argv[1], sys.argv[2]
read = lambda name: open(f"{keys}/{name}", encoding="utf-8").read().strip()  # noqa: E731
root = Credentials(read("root-key"), read("root-secret"))
WAIT_SECONDS = 60  # RustFS 1.0.7 answers within a few seconds of start (measured)


def admin(method, path, body=b""):
    """A signed call to the RustFS admin API (docs.rustfs.com, IAM policies)."""
    req = AWSRequest(method=method, url=endpoint + path, data=body,
                     headers={"x-amz-content-sha256": hashlib.sha256(body).hexdigest()})
    SigV4Auth(root, "s3", "us-east-1").add_auth(req)
    call = urllib.request.Request(req.url, data=body or None, method=method, headers=dict(req.headers))
    with urllib.request.urlopen(call) as answer:
        assert answer.status == 200, (path, answer.status)


for _ in range(WAIT_SECONDS):
    try:
        urllib.request.urlopen(endpoint + "/health")
        break
    except (urllib.error.URLError, ConnectionError):
        time.sleep(1)
else:
    sys.exit("RustFS did not start")

s3 = botocore.session.get_session().create_client("s3", endpoint_url=endpoint, aws_access_key_id=root.access_key,
                  aws_secret_access_key=root.secret_key, region_name="us-east-1",
                  config=Config(s3={"addressing_style": "path"}))
for bucket in ("runs-dev", "runs-prod"):
    s3.create_bucket(Bucket=bucket)
    s3.put_object(Bucket=bucket, Key="dagster/storage/run-1/compute_logs/step a.out", Body=b"0123456789")
policy = {"Version": "2012-10-17", "Statement": [
    {"Effect": "Allow", "Action": ["s3:ListBucket", "s3:GetBucketLocation"], "Resource": ["arn:aws:s3:::runs-dev"]},
    {"Effect": "Allow", "Action": ["s3:GetObject"], "Resource": ["arn:aws:s3:::runs-dev/*"]}]}
admin("PUT", "/rustfs/admin/v3/add-canned-policy?name=runs-dev-read", json.dumps(policy).encode())
admin("PUT", f"/rustfs/admin/v3/add-user?accessKey={read('reader-key')}",
      json.dumps({"secretKey": read("reader-secret"), "status": "enabled"}).encode())
admin("PUT", "/rustfs/admin/v3/set-user-or-group-policy?policyName=runs-dev-read"
      f"&userOrGroup={read('reader-key')}&isGroup=false")
print("setup: buckets runs-dev and runs-prod, a reader of runs-dev, one object")
