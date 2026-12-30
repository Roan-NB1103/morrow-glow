//! Reads from a real RustFS (crates/control-plane/tests/objects/run.sh
//! starts one, writes the objects and runs this test): what the Control
//! Plane's reader can and cannot read (ADR-0021 decision 16; RUN-07), and
//! the store's behaviour it relies on (docs/architecture/interfaces.md
//! IF-S3-3, IF-S3-4). Ignored in `cargo test`: it needs the store that the
//! script starts.

use morrow_glow_control_plane::objects::{Credentials, Failure, Object, ObjectStore};

/// The objects run.sh writes into runs-dev and runs-prod.
const LOG: &str = "dagster/storage/run-1/compute_logs/step a.out";
const EMPTY: &str = "dagster/storage/run-1/compute_logs/step a.err";
const MISSING: &str = "dagster/storage/run-1/compute_logs/none.out";
const REGION: &str = "us-east-1"; // RustFS's default region (IF-S3)

fn var(name: &str) -> String {
    std::env::var(name).unwrap_or_else(|_| panic!("{name} is set by tests/objects/run.sh"))
}

fn store(key: &str, secret: &str) -> ObjectStore {
    ObjectStore::new(
        &var("MG_TEST_S3_URL"),
        REGION,
        Credentials::new(key, secret).unwrap(),
    )
    .unwrap()
}

fn reader() -> ObjectStore {
    let read = |name: &str| {
        std::fs::read_to_string(var(name))
            .unwrap()
            .trim()
            .to_owned()
    };
    store(
        &read("MG_TEST_READER_KEY_FILE"),
        &read("MG_TEST_READER_SECRET_FILE"),
    )
}

#[tokio::test]
#[ignore = "needs the RustFS that tests/objects/run.sh starts"]
async fn ranges_of_the_readers_own_bucket() {
    let store = reader();
    // The log is "0123456789" (run.sh); IF-S3-3.
    let found = |b: &[u8]| Ok(Object::Found(b.to_vec()));
    assert_eq!(store.get("runs-dev", LOG, 0, 4).await, found(b"0123"));
    assert_eq!(store.get("runs-dev", LOG, 4, 100).await, found(b"456789"));
    assert_eq!(store.get("runs-dev", LOG, 10, 4).await, found(b""));
    assert_eq!(store.get("runs-dev", EMPTY, 0, 4).await, found(b""));
    // IF-S3-4: missing in its own bucket, without s3:ListBucket.
    assert_eq!(
        store.get("runs-dev", MISSING, 0, 4).await,
        Ok(Object::Missing)
    );
}

#[tokio::test]
#[ignore = "needs the RustFS that tests/objects/run.sh starts"]
async fn refusals_keep_their_code() {
    let refused = |code: &str| Err(Failure::Refused(code.to_owned()));
    let store = reader();
    // Another environment's bucket: refused whether the key exists or not.
    assert_eq!(
        store.get("runs-prod", LOG, 0, 4).await,
        refused("AccessDenied")
    );
    assert_eq!(
        store.get("runs-prod", MISSING, 0, 4).await,
        refused("AccessDenied")
    );
    let key = std::fs::read_to_string(var("MG_TEST_READER_KEY_FILE")).unwrap();
    let wrong_secret = self::store(key.trim(), "not-the-secret");
    assert_eq!(
        wrong_secret.get("runs-dev", LOG, 0, 4).await,
        refused("SignatureDoesNotMatch")
    );
    let unknown = self::store("AKIDUNKNOWN0000000000", "not-the-secret");
    assert_eq!(
        unknown.get("runs-dev", LOG, 0, 4).await,
        refused("InvalidAccessKeyId")
    );
}
