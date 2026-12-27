//! The constants follow `config/defaults.env`, read here independently.

use std::collections::HashMap;

fn file_values() -> HashMap<String, String> {
    let text = include_str!("../../../config/defaults.env");
    text.lines()
        .map(str::trim)
        .filter(|l| !l.is_empty() && !l.starts_with('#'))
        .filter_map(|l| l.split_once('='))
        .map(|(k, v)| (k.to_owned(), v.to_owned()))
        .collect()
}

#[test]
fn constants_equal_the_file() {
    let values = file_values();
    let checked = [
        (
            "MG_WEB_CONTAINER_PORT",
            u64::from(morrow_glow_defaults::WEB_CONTAINER_PORT),
        ),
        (
            "MG_CONTROL_PLANE_CONTAINER_PORT",
            u64::from(morrow_glow_defaults::CONTROL_PLANE_CONTAINER_PORT),
        ),
        (
            "MG_RUSTFS_S3_CONTAINER_PORT",
            u64::from(morrow_glow_defaults::RUSTFS_S3_CONTAINER_PORT),
        ),
        (
            "MG_POLARIS_UID",
            u64::from(morrow_glow_defaults::POLARIS_UID),
        ),
        (
            "MG_PRODUCT_GID",
            u64::from(morrow_glow_defaults::PRODUCT_GID),
        ),
    ];
    for (key, constant) in checked {
        assert_eq!(values[key], constant.to_string(), "{key}");
    }
}
