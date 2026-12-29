//! Reads from a real RustFS (crates/control-plane/tests/objects/run.sh
//! starts one, writes the objects and runs this test): what the Control
//! Plane's reader can and cannot read (ADR-0021 decision 16; RUN-07).
//! Ignored in `cargo test`: it needs the store that the script starts.

use morrow_glow_control_plane::objects::{Credentials, Failure, Object, ObjectStore};

fn store() -> ObjectStore {
    let var = |name: &str| {
        std::env::var(name).unwrap_or_else(|_| panic!("{name} is set by tests/objects/run.sh"))
    };
    let key = std::fs::read_to_string(var("MG_TEST_READER_KEY_FILE")).unwrap();
    let secret = std::fs::read_to_string(var("MG_TEST_READER_SECRET_FILE")).unwrap();
    let credentials = Credentials::new(key.trim(), secret.trim()).unwrap();
    ObjectStore::new(&var("MG_TEST_S3_URL"), "us-east-1", credentials).unwrap()
}

#[tokio::test]
#[ignore = "needs the RustFS that tests/objects/run.sh starts"]
async fn the_reader_reads_its_own_bucket_only() {
    let store = store();
    let key = "dagster/storage/run-1/compute_logs/step a.out";
    // The object is "0123456789" (run.sh).
    assert_eq!(
        store.get("runs-dev", key, 0, 4).await,
        Ok(Object::Found(b"0123".to_vec()))
    );
    assert_eq!(
        store.get("runs-dev", key, 4, 100).await,
        Ok(Object::Found(b"456789".to_vec()))
    );
    assert_eq!(
        store.get("runs-dev", key, 10, 4).await,
        Ok(Object::Found(Vec::new()))
    );
    assert_eq!(
        store
            .get("runs-dev", "dagster/storage/run-1/none.out", 0, 4)
            .await,
        Ok(Object::Missing)
    );
    // The same key in another environment's bucket: refused, not missing.
    assert_eq!(
        store.get("runs-prod", key, 0, 4).await,
        Err(Failure::Refused)
    );
}

#[tokio::test]
#[ignore = "needs the RustFS that tests/objects/run.sh starts"]
async fn a_wrong_secret_is_refused() {
    let var = |name: &str| std::env::var(name).unwrap();
    let key = std::fs::read_to_string(var("MG_TEST_READER_KEY_FILE")).unwrap();
    let wrong = Credentials::new(key.trim(), "not-the-secret").unwrap();
    let store = ObjectStore::new(&var("MG_TEST_S3_URL"), "us-east-1", wrong).unwrap();
    let key = "dagster/storage/run-1/compute_logs/step a.out";
    assert_eq!(
        store.get("runs-dev", key, 0, 4).await,
        Err(Failure::Refused)
    );
}
