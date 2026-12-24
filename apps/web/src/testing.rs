use laravel::Application;
use laravel::foundation::ApplicationBuilder;
use std::sync::OnceLock;

/// The access token of the tests' token file.
pub const TOKEN: &str = "test-token-0123456789-abcdefghijklmnopqrstuvwxyz";

/// A token file holding [`TOKEN`], mode 0600, once per test process.
fn token_file() -> &'static str {
    static FILE: OnceLock<String> = OnceLock::new();
    FILE.get_or_init(|| {
        let dir = std::env::temp_dir().join(format!("mg-web-tests-{}", std::process::id()));
        std::fs::create_dir_all(&dir).expect("token directory");
        let file = dir.join("token");
        std::fs::write(&file, format!("{TOKEN}\n")).expect("token file");
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            std::fs::set_permissions(&file, std::fs::Permissions::from_mode(0o600))
                .expect("token file mode");
        }
        file.to_string_lossy().into_owned()
    })
}

/// A fresh application for tests, with the overrides below.
pub fn create() -> Application {
    configure().create()
}

pub fn configure() -> ApplicationBuilder {
    crate::configure()
        .for_testing(env!("CARGO_MANIFEST_DIR"))
        .with_envs([
            ("APP_ENV", "testing"),
            ("APP_DEBUG", "true"),
            ("BROADCAST_CONNECTION", "discard"),
            ("CACHE_STORE", "memory"),
            ("CONTROL_PLANE_TOKEN_FILE", token_file()),
            ("FEATURE_STORE", "memory"),
            ("INERTIA_SSR", "false"),
            ("MAIL_MAILER", "log"),
            ("OTEL_SDK_DISABLED", "true"),
            ("QUEUE_CONNECTION", "sync"),
            ("SESSION_DRIVER", "memory"),
            ("SMS_SENDER", "log"),
            ("WORKFLOW_STORE", "memory"),
        ])
}
