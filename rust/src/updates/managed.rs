//! Owner-installed, single-identity update policy. Never use an SSH identity
//! to authorize a Web operation or accept an artifact location from HTTP.
use super::{CACHE, JOB, LOCK, POLICY, active, read_named};
use crate::{crypto, platform, store, web};
use anyhow::{Context, Result, bail, ensure};
use base64::{Engine, engine::general_purpose::STANDARD};
use serde_json::{Value, json};
use sqlx::{Connection, SqliteConnection, sqlite::SqliteConnectOptions};
use std::{
    collections::BTreeSet,
    path::{Path, PathBuf},
};
use uuid::Uuid;

pub(super) const SERVICE: &str = "codex-rc-rust-update.service";
const TIMER: &str = "codex-rc-rust-update.timer";

#[derive(clap::Args)]
pub(crate) struct Install {
    /// Private installation containing this exact executable, config and state/central.
    #[arg(long)]
    root: PathBuf,
    /// Existing private user unit directory. Staging does not contact a service manager.
    #[arg(long)]
    unit_dir: PathBuf,
    #[arg(long)]
    public_key: Option<PathBuf>,
    #[arg(long,value_parser=["stable","preview"],default_value="stable")]
    channel: String,
    #[arg(long)]
    local_publisher: Option<String>,
    #[arg(long = "admin")]
    admins: Vec<String>,
    /// Activate only the current owner's installed user timer.
    #[arg(long)]
    enable: bool,
}

// No caller-supplied command, argument, environment or output ever reaches
// this fixed unit. Losing the bus preserves the original durable request.
#[cfg(target_os = "linux")]
pub(super) fn wake(state: &Path) -> Result<()> {
    use std::{
        process::Stdio,
        time::{Duration, Instant},
    };
    let root = state
        .parent()
        .and_then(Path::parent)
        .context("Missing installation")?;
    ensure!(validate_root(root)? == state, "Different update directory");
    // SAFETY: geteuid has no arguments and does not retain references.
    let runtime = format!("/run/user/{}", unsafe { libc::geteuid() });
    let deadline = Instant::now() + Duration::from_secs(1);
    let mut child = std::process::Command::new("/usr/bin/systemctl")
        .env_clear()
        .env("XDG_RUNTIME_DIR", &runtime)
        .env(
            "DBUS_SESSION_BUS_ADDRESS",
            format!("unix:path={runtime}/bus"),
        )
        .args(["--user", "--no-block", "start", SERVICE])
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()?;
    loop {
        if let Some(status) = child.try_wait()? {
            ensure!(status.success(), "Timer will process the update");
            return Ok(());
        }
        if Instant::now() >= deadline {
            let _ = child.kill();
            child.wait()?;
            bail!("Timer will process the update");
        }
        std::thread::sleep(Duration::from_millis(10));
    }
}

fn valid_publisher(name: &str) -> bool {
    name.len() <= 64
        && name
            .as_bytes()
            .first()
            .is_some_and(|c| c.is_ascii_alphabetic() || *c == b'_')
        && name
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-'))
}

pub(super) fn public_key(data: &[u8]) -> Result<[u8; 32]> {
    let mut lines = std::str::from_utf8(data)?.lines();
    ensure!(
        lines.next() == Some("-----BEGIN PUBLIC KEY-----"),
        "Expected an Ed25519 public key"
    );
    let der = STANDARD.decode(lines.next().context("Missing public key")?)?;
    ensure!(
        lines.next() == Some("-----END PUBLIC KEY-----")
            && lines.next().is_none()
            && der.len() == 44
            && der.starts_with(&[48, 42, 48, 5, 6, 3, 43, 101, 112, 3, 33, 0]),
        "Expected Ed25519"
    );
    let raw: [u8; 32] = der[12..].try_into()?;
    ensure!(raw != [0; 32], "Invalid public key");
    Ok(raw)
}

pub(super) struct Local {
    pub source: PathBuf,
    pub key: [u8; 32],
}

impl Local {
    fn read(root: &Path, name: &str) -> Result<Self> {
        ensure!(valid_publisher(name), "Invalid publisher");
        let directory = root.join("config/binary-publishers");
        platform::check_private(&root.join("config"), true)?;
        platform::check_private(&directory, true)?;
        let binding = platform::read(&directory.join(format!("{name}.source")))?;
        let path = std::str::from_utf8(&binding)?.trim_end_matches('\n');
        ensure!(
            !path.contains(['\n', '\r', '\0']),
            "Invalid publisher directory"
        );
        let source = PathBuf::from(path);
        require_dir(&source)?;
        ensure!(
            !source.starts_with(root.join("state")) && !root.starts_with(&source),
            "Overlapping publisher directory"
        );
        let key = public_key(&platform::read(&directory.join(format!("{name}.pem")))?)?;
        Ok(Self { source, key })
    }

    pub(super) fn stamp(&self, name: &str) -> String {
        crypto::sha256(
            &serde_json::to_vec(&(name, &self.source, self.key))
                .expect("validated UTF-8 path and key"),
        )
    }
}

fn require_dir(path: &Path) -> Result<()> {
    ensure!(
        path.is_absolute() && path.canonicalize()?.as_os_str() == path.as_os_str(),
        "Expected a canonical private directory"
    );
    platform::check_private(path, true)
}

pub(super) fn local_binding(state: &Path, policy: &Value) -> Option<Local> {
    if policy["managed"] != true || policy["policyVersion"] != 2 {
        return None;
    }
    let name = policy["localPublisher"].as_str()?;
    let root = state.parent()?.parent()?;
    if root.join("state/central") != state {
        return None;
    }
    require_dir(root).ok()?;
    let local = Local::read(root, name).ok()?;
    (policy["publisherBinding"] == local.stamp(name)).then_some(local)
}

pub(super) fn validate_root(root: &Path) -> Result<PathBuf> {
    ensure!(cfg!(target_os = "linux"), "Managed updates require Linux");
    ensure!(
        root.to_str().is_some_and(|s| s
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'/' | b'_' | b'-' | b'.'))),
        "Expected a canonical managed installation path"
    );
    require_dir(root)?;
    for child in ["config", "state", "state/central"] {
        require_dir(&root.join(child))?;
    }
    let exe = root.join("codex-rc");
    platform::check_private(&exe, false)?;
    ensure!(
        std::env::current_exe()?.canonicalize()? == exe,
        "Run the installed Rust executable"
    );
    Ok(root.join("state/central"))
}

pub(super) fn can_switch(root: &Path) -> Result<()> {
    for file in ["codex-rc.new", "codex-rc.old", "publish-transaction.json"] {
        match root.join(file).symlink_metadata() {
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => {}
            _ => bail!("An incomplete release requires review"),
        }
    }
    Ok(())
}

async fn administrators(state: &Path, names: &[String], initial: bool) -> Result<Vec<String>> {
    store::Store::inspect_offline(state).await?;
    let options = SqliteConnectOptions::new()
        .filename(state.join("central.sqlite3"))
        .read_only(true)
        .create_if_missing(false);
    let mut database = SqliteConnection::connect_with(&options).await?;
    let eligible:Vec<(String,String)>=sqlx::query_as("SELECT username,id FROM users WHERE enabled=1 AND departed_at IS NULL AND platform_role='admin' ORDER BY id").fetch_all(&mut database).await?;
    database.close().await?;
    if names.is_empty() {
        ensure!(
            initial && eligible.len() == 1,
            "Specify administrators explicitly"
        );
        return Ok(vec![eligible[0].1.clone()]);
    }
    let mut admins = BTreeSet::new();
    for name in names {
        let (_, id) = eligible
            .iter()
            .find(|(user, _)| user == name)
            .context("Requires an active Web administrator")?;
        admins.insert(id.clone());
    }
    Ok(admins.into_iter().collect())
}

const TIMER_BODY:&[u8]=b"[Unit]\nDescription=Check the private Codex RC Rust update queue\n\n[Timer]\nOnStartupSec=10s\nOnUnitInactiveSec=15s\nAccuracySec=2s\n\n[Install]\nWantedBy=timers.target\n";

fn systemctl(args: &[&str]) -> Result<()> {
    let status = std::process::Command::new("/usr/bin/systemctl")
        .arg("--user")
        .args(args)
        .stdin(std::process::Stdio::null())
        .stdout(std::process::Stdio::null())
        .stderr(std::process::Stdio::null())
        .status()?;
    ensure!(status.success(), "Cannot activate the user update timer");
    Ok(())
}

impl Install {
    pub(crate) async fn run(self) -> Result<Value> {
        let state = validate_root(&self.root)?;
        require_dir(&self.unit_dir)?;
        if self.enable {
            ensure!(
                std::env::home_dir()
                    .is_some_and(|home| self.unit_dir == home.join(".config/systemd/user")),
                "Use the current user unit directory to enable the timer"
            );
        }
        let declared = web::package_info().await?;
        ensure!(
            declared["os"] == "linux"
                && matches!(
                    declared["buildProfile"].as_str(),
                    Some("build" | "update" | "package")
                ),
            "Requires a packaged executable"
        );
        let key = match &self.public_key {
            Some(path) => platform::read(path)?.to_vec(),
            None => include_bytes!("../../../scripts/github-release.pub").to_vec(),
        };
        let trusted = public_key(&key)?;
        let lock = platform::named_lock(&state, LOCK)?;
        let release = platform::named_lock(&self.root, "publish.lock")?;
        can_switch(&self.root)?;
        let read = |file| {
            read_named(&state, file).map_err(|_| anyhow::anyhow!("Invalid private update state"))
        };
        ensure!(
            !read(JOB)?.as_ref().is_some_and(active),
            "Update operation in progress"
        );
        let admins = administrators(&state, &self.admins, read(POLICY)?.is_none()).await?;
        let mut policy = json!({"managed":true,"policyVersion":2,"channel":self.channel,"admins":admins,
            "enrollment":Uuid::new_v4(),"releaseKey":crypto::sha256(&trusted),"timerEnabled":self.enable});
        if let Some(name) = &self.local_publisher {
            let local = Local::read(&self.root, name)?;
            policy["localPublisher"] = json!(name);
            policy["publisherBinding"] = json!(local.stamp(name));
        }
        let root = self.root.display();
        let service = format!(
            "[Unit]\nDescription=Codex RC Rust update worker\n\n[Service]\nType=oneshot\nUMask=0077\nNoNewPrivileges=yes\nWorkingDirectory={root}\nExecStart={root}/codex-rc update-worker --root {root}\nTimeoutStartSec=15min\nTimeoutStopSec=5min\n"
        );
        platform::replace_private(&self.unit_dir.join(SERVICE), service.as_bytes())?;
        platform::replace_private(&self.unit_dir.join(TIMER), TIMER_BODY)?;
        // Re-enrollment cannot inherit an earlier offer or auto-install delegation.
        // Publish policy last. A partial write leaves the old mailbox disabled.
        platform::replace_private(&state.join(POLICY), b"{}")?;
        platform::replace_private(&state.join(CACHE), b"{}")?;
        platform::replace_private(&state.join(JOB), b"{}")?;
        platform::replace_private(&self.root.join("config/github-public.pem"), &key)?;
        platform::replace_private(&state.join(POLICY), &serde_json::to_vec(&policy)?)?;
        drop(release);
        drop(lock);
        if self.enable {
            systemctl(&["daemon-reload"])?;
            systemctl(&["enable", "--now", TIMER])?;
        }
        Ok(
            json!({"channel":self.channel,"administrators":admins.len(),"localAvailable":self.local_publisher.is_some(),"timerEnabled":self.enable}),
        )
    }
}
