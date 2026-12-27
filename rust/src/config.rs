mod overrides;
use anyhow::{Context, Result, bail, ensure};
use clap::{Parser, Subcommand};
use ipnet::Ipv4Net;
use serde::Deserialize;
use std::{
    fs,
    net::{Ipv4Addr, SocketAddrV4},
    path::{Path, PathBuf},
};

#[derive(Parser)]
#[command(name = "codex-rc", version, about = "Codex RC • isolated Rust server")]
pub struct Cli {
    #[arg(short = 'c', long, global = true)]
    pub config: Option<PathBuf>,
    /// An explicit private Rust data directory, never the Python service directory.
    #[arg(long, global = true)]
    pub data_dir: Option<PathBuf>,
    /// Check existing configuration, schema and certificate without starting.
    #[arg(long, conflicts_with = "package_info")]
    pub check: bool,
    #[arg(long)]
    pub package_info: bool,
    /// Print the outstanding v2 HTTP routes as JSON without opening a data directory.
    #[arg(long, conflicts_with_all = ["check", "package_info"])]
    pub list_stubs: bool,
    #[command(subcommand)]
    pub command: Option<Command>,
}

impl Cli {
    pub fn admin_command(&self) -> Option<&Command> {
        self.command.as_ref().filter(|command| {
            matches!(
                command,
                Command::InitAdmin
                    | Command::TransferPlatformAdmin { .. }
                    | Command::RecoverPlatformAdmin { .. }
            )
        })
    }
}

#[derive(Subcommand)]
pub enum Command {
    /// Verify private state, SSH policy and local TLS readiness.
    Doctor,
    /// Set up the first Web administrator interactively, without starting HTTPS.
    InitAdmin,
    /// Transfer the platform role between existing Web users while stopped.
    TransferPlatformAdmin {
        #[arg(long)]
        from_user: String,
        #[arg(long)]
        to_user: String,
    },
    /// Create a new emergency administrator at an interactive offline terminal.
    RecoverPlatformAdmin {
        #[arg(long)]
        new_user: String,
    },
    /// Revoke an approved SSH binding while the Rust service is stopped.
    RevokeTarget { approval_id: uuid::Uuid },
    /// Read a page of redacted events from an existing private Rust service database.
    ExportAudit(crate::audit::Export),
}

#[derive(Default, Deserialize)]
#[serde(default, deny_unknown_fields)]
struct Settings {
    mode: Option<String>,
    audit_retention_days: Option<i64>,
    audit_capacity: Option<i64>,
    hsts_seconds: Option<u32>,
    public_registration: bool,
    max_message_chars: Option<usize>,
    max_image_count: Option<usize>,
    max_image_source_bytes: Option<usize>,
    max_file_count: Option<usize>,
    max_text_file_bytes: Option<usize>,
    max_project_file_bytes: Option<usize>,
    config_dir: Option<PathBuf>,
    port: Option<u16>,
    lan_host: Option<Ipv4Addr>,
    origins: Option<Vec<String>>,
    tls_cert: Option<PathBuf>,
    tls_key: Option<PathBuf>,
    remember_days: Option<u32>,
    initial_password_policy: Option<String>,
    ssh_known_hosts: Option<PathBuf>,
    windows_ssh_known_hosts: Option<PathBuf>,
    macos_ssh_known_hosts: Option<PathBuf>,
    ssh_direct_only: bool,
    ssh_first_use_networks: Vec<Ipv4Net>,
    ssh_auto_first_use_networks: Vec<Ipv4Net>,
    self_ssh_endpoint: Option<String>,
    self_ssh_socket: Option<String>,
    self_ssh_owner_user_id: Option<uuid::Uuid>,
    ssh_terminal_enabled: bool,
}

pub struct SelfGrant {
    pub owner: String,
    pub endpoint: SocketAddrV4,
    pub socket: String,
}

pub struct Config {
    pub hsts_seconds: u32,
    pub message_limits: overrides::MessageLimits,
    pub audit: crate::audit::Policy,
    pub dir: PathBuf,
    pub port: u16,
    pub lan: Option<Ipv4Addr>,
    pub origins: Vec<String>,
    pub cert: PathBuf,
    pub key: PathBuf,
    pub generate_tls: bool,
    pub remember_days: u32,
    pub public_registration: bool,
    pub initial_password_policy: String,
    pub linux_pins: Option<PathBuf>,
    pub windows_pins: Option<PathBuf>,
    pub mac_pins: Option<PathBuf>,
    pub first_use: Vec<Ipv4Net>,
    pub auto_use: Vec<Ipv4Net>,
    pub own: Option<SelfGrant>,
}

fn valid_socket_path(value: &str) -> bool {
    value.len() <= 107
        && !value.chars().any(char::is_control)
        && value
            .strip_prefix('/')
            .is_some_and(|path| path.split('/').all(|part| !matches!(part, "" | "." | "..")))
}

pub fn endpoint(value: &str) -> Result<SocketAddrV4> {
    let ep = if let Some((host, port)) = value.rsplit_once(':') {
        let host = match host.strip_prefix('[') {
            Some(value) => value
                .strip_suffix(']')
                .context("Unbalanced SSH host brackets")?,
            None => host,
        };
        ensure!(port.bytes().all(|b| b.is_ascii_digit()), "Invalid SSH port");
        SocketAddrV4::new(host.parse()?, port.parse()?)
    } else {
        SocketAddrV4::new(value.parse()?, 22)
    };
    ensure!(
        ep.port() != 0
            && !ep.ip().is_unspecified()
            && !ep.ip().is_multicast()
            && !ep.ip().is_broadcast(),
        "Invalid SSH endpoint"
    );
    Ok(ep)
}

fn valid_path(path: &Path) -> Result<()> {
    let s = path.to_string_lossy();
    ensure!(
        !s.trim().is_empty() && !s.contains(['\0', '\r', '\n']),
        "Expected a non-empty path"
    );
    Ok(())
}

pub fn resolve(base: &Path, path: PathBuf) -> Result<PathBuf> {
    valid_path(&path)?;
    let absolute = if let Ok(suffix) = path.strip_prefix("~") {
        std::env::home_dir()
            .context("Home directory unavailable")?
            .join(suffix)
    } else {
        base.join(path)
    };
    // Do not canonicalize an entire path, which would mask symlinks before
    // the private file checks. Only collapse existing ordinary directories.
    let mut result = PathBuf::new();
    for component in absolute.components() {
        if component == std::path::Component::ParentDir {
            ensure!(
                !cfg!(windows) && result.symlink_metadata()?.is_dir() && result.pop(),
                "Invalid parent component"
            );
        } else {
            result.push(component);
        }
    }
    Ok(result)
}

fn state_path(path: &Path) -> Result<()> {
    crate::platform::validate_state_path(path)
}

fn implicit_config(dir: &Path) -> Result<Option<PathBuf>> {
    state_path(dir)?;
    if !dir.try_exists()? {
        return Ok(None);
    }
    crate::platform::check_private(dir, true)?;
    let path = dir.join("central.toml");
    match path.symlink_metadata() {
        Ok(_) => Ok(Some(path)),
        Err(err) if err.kind() == std::io::ErrorKind::NotFound => Ok(None),
        Err(err) => Err(err.into()),
    }
}

// Stored origins also appear in CSP. Only a host and an optional numeric
// port are allowed. Never interpolate arbitrary URI text into a header.
fn https_origin(raw: &str) -> Result<String> {
    let value = raw.trim().trim_end_matches('/').to_ascii_lowercase();
    let name = value
        .strip_prefix("https://")
        .context("Expected an HTTPS origin")?;
    let authority: axum::http::uri::Authority = name.parse().context("Invalid HTTPS origin")?;
    let host = authority.host();
    let suffix = name.strip_prefix(host).context("Invalid HTTPS host")?;
    ensure!(
        suffix.is_empty()
            || suffix
                .strip_prefix(':')
                .is_some_and(|port| port.bytes().all(|c| c.is_ascii_digit())
                    && port.parse::<u16>().is_ok_and(|n| n > 0)),
        "Invalid HTTPS origin port"
    );
    let ipv6 = host
        .strip_prefix('[')
        .and_then(|s| s.strip_suffix(']'))
        .is_some_and(|s| s.parse::<std::net::Ipv6Addr>().is_ok());
    ensure!(
        ipv6 || (host.len() <= 253
            && host.split('.').all(|part| (1..=63).contains(&part.len())
                && !part.starts_with('-')
                && !part.ends_with('-')
                && part.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'-'))),
        "Invalid HTTPS host"
    );
    Ok(value)
}

impl Config {
    pub fn load(args: &Cli) -> Result<Self> {
        overrides::validate_environment()?;
        let cwd = std::env::current_dir()?;
        let argument = args
            .data_dir
            .clone()
            .or_else(|| {
                args.admin_command()
                    .and_then(|_| std::env::var_os("CODEX_RC_CENTRAL_DIR").map(PathBuf::from))
            })
            .map(|p| resolve(&cwd, p))
            .transpose()?;
        let profile = match (&args.config, &argument) {
            (Some(path), _) => Some(resolve(&cwd, path.clone())?),
            (None, Some(dir)) => implicit_config(dir)?,
            (None, None) => None,
        };
        let (mut raw, base) = if let Some(path) = profile {
            let value = if args.config.is_none() {
                std::str::from_utf8(&crate::platform::read(&path)?)?.to_owned()
            } else {
                fs::read_to_string(&path).context("Cannot read configuration file")?
            };
            let raw = toml::from_str::<Settings>(&value)
                .map_err(|_| anyhow::anyhow!("Invalid or unsupported TOML settings"))?;
            (
                raw,
                path.parent()
                    .context("Invalid configuration path")?
                    .to_owned(),
            )
        } else {
            (Settings::default(), cwd.clone())
        };
        let file_path = |p| resolve(&base, p);
        let from_config = raw.config_dir.take().map(file_path).transpose()?;
        if let (Some(a), Some(b)) = (&argument, &from_config) {
            ensure!(a == b, "--data-dir and config_dir must agree");
        }
        let dir = argument
            .or(from_config)
            .context("An isolated --data-dir or config_dir is required")?;
        state_path(&dir)?;
        if cfg!(target_os = "linux")
            && let Some(socket) = &mut raw.self_ssh_socket
        {
            *socket = resolve(&base, PathBuf::from(&*socket))?
                .into_os_string()
                .into_string()
                .map_err(|_| anyhow::anyhow!("Invalid self SSH socket"))?;
        }
        raw.apply(&cwd, &dir)?;
        let message_limits = raw.message_limits()?;
        let port = raw.port.unwrap_or(6202);
        ensure!(port >= 1024, "Port must be unprivileged");
        let mut origins = raw
            .origins
            .unwrap_or_else(|| {
                vec![
                    format!("https://127.0.0.1:{port}"),
                    format!("https://localhost:{port}"),
                ]
            })
            .iter()
            .filter(|v| !v.trim().is_empty())
            .map(|v| https_origin(v))
            .collect::<Result<Vec<_>>>()?;
        if let Some(ip) = raw.lan_host {
            ensure!(ip.is_private(), "lan_host must be an RFC1918 address");
            origins.push(format!("https://{ip}:{port}"));
        }
        origins.sort_unstable();
        origins.dedup();
        ensure!(!origins.is_empty(), "At least one HTTPS origin is required");
        let (cert, key, generate_tls) = match (raw.tls_cert, raw.tls_key) {
            (None, None) => (dir.join("tls.crt"), dir.join("tls.key"), true),
            (Some(cert), Some(key)) => (file_path(cert)?, file_path(key)?, false),
            _ => bail!("Configure both TLS certificate and key"),
        };
        ensure!(
            !raw.ssh_terminal_enabled,
            "Interactive SSH terminal is not available in this build"
        );
        let initial_password_policy = raw
            .initial_password_policy
            .unwrap_or_else(|| "manual".into());
        ensure!(
            matches!(initial_password_policy.as_str(), "manual" | "random"),
            "initial_password_policy must be manual or random"
        );
        let remember_days = raw.remember_days.unwrap_or(30);
        ensure!(remember_days <= 30, "remember_days exceeds 30");
        let own = match (
            raw.self_ssh_owner_user_id,
            raw.self_ssh_endpoint,
            raw.self_ssh_socket,
        ) {
            (None, None, None) => None,
            (Some(owner), Some(addr), Some(socket)) if raw.ssh_direct_only => {
                let ep = endpoint(&addr)?;
                ensure!(
                    ep.ip().is_loopback(),
                    "Self SSH requires a pinned loopback endpoint"
                );
                ensure!(
                    match std::env::consts::OS {
                        "windows" => socket == "windows-default",
                        "macos" => socket == "macos-default",
                        _ => valid_socket_path(&socket),
                    },
                    "Invalid self SSH control socket"
                );
                Some(SelfGrant {
                    owner: owner.to_string(),
                    endpoint: ep,
                    socket,
                })
            }
            _ => bail!("Self SSH needs direct-only mode, an owner, an endpoint and a socket"),
        };
        let nets = raw
            .ssh_first_use_networks
            .iter()
            .chain(&raw.ssh_auto_first_use_networks);
        ensure!(
            nets.clone().count() <= 16
                && nets.clone().all(|n| n.network().is_private()
                    && n.broadcast().is_private()
                    && n.network().octets()[0] == n.broadcast().octets()[0]),
            "Invalid private SSH networks"
        );
        ensure!(
            raw.ssh_direct_only || nets.count() == 0,
            "First-use networks need ssh_direct_only"
        );
        Ok(Self {
            hsts_seconds: raw.hsts_seconds.unwrap_or_default(),
            message_limits,
            audit: crate::audit::Policy::from_env(raw.audit_retention_days, raw.audit_capacity)?,
            dir,
            port,
            lan: raw.lan_host,
            origins,
            cert,
            key,
            generate_tls,
            remember_days,
            public_registration: raw.public_registration,
            initial_password_policy,
            own,
            linux_pins: raw.ssh_known_hosts.map(file_path).transpose()?,
            windows_pins: raw.windows_ssh_known_hosts.map(file_path).transpose()?,
            mac_pins: raw.macos_ssh_known_hosts.map(file_path).transpose()?,
            first_use: raw.ssh_first_use_networks,
            auto_use: raw.ssh_auto_first_use_networks,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn fixed_socket_and_host_syntax() {
        assert!(valid_socket_path("/tmp/fixture.sock"));
        for invalid in [
            "/",
            "relative",
            "/a/.",
            "/a/../b",
            "/a//b",
            "/a\nb",
            &"/x".repeat(54),
        ] {
            assert!(!valid_socket_path(invalid));
        }
        assert_eq!(
            endpoint("127.0.0.1").unwrap(),
            endpoint("[127.0.0.1]:22").unwrap()
        );
        for invalid in [
            "[127.0.0.1:22",
            "127.0.0.1]:22",
            "[[127.0.0.1]]:22",
            "127.0.0.1:+22",
        ] {
            assert!(endpoint(invalid).is_err());
        }
    }

    fn load(toml: &str) -> Result<Config> {
        let dir = tempfile::tempdir()?;
        let path = dir.path().join("test.toml");
        fs::write(&path, format!("config_dir='state'\n{toml}"))?;
        Config::load(&Cli::try_parse_from(["rc", "-c", path.to_str().unwrap()])?)
    }
    #[test]
    fn external_origins_replace_defaults_and_cannot_inject_csp() {
        let cfg = load(
            "origins=[' HTTPS://RC.Example:8443/ ', 'https://rc.example:8443', 'https://[::1]']",
        )
        .unwrap();
        assert_eq!(cfg.origins, ["https://[::1]", "https://rc.example:8443"]);
        for invalid in [
            "http://rc.example",
            "https://user@rc.example",
            "https://rc.example/x",
            "https://rc.example?token",
            "https://rc.example#fragment",
            "https://*.example",
            "https://rc.example:0",
            "https://rc.example:65536",
            "https://rc.example:",
            "https://rc.example;script-src",
            "https://rc.example other",
            "null",
            "https://",
        ] {
            assert!(https_origin(invalid).is_err(), "{invalid}");
        }
        assert!(load("origins=[]").is_err());
    }

    #[test]
    fn initial_password_policy_is_explicit() {
        assert_eq!(load("").unwrap().initial_password_policy, "manual");
        assert_eq!(
            load("initial_password_policy='random'")
                .unwrap()
                .initial_password_policy,
            "random"
        );
        assert!(load("initial_password_policy='auto'").is_err());
    }

    #[test]
    fn isolated_loopback_defaults() {
        let cfg = load("").unwrap();
        assert_eq!(cfg.port, 6202);
        assert!(cfg.lan.is_none() && cfg.own.is_none() && cfg.auto_use.is_empty());
        assert!(Config::load(&Cli::parse_from(["rc"])).is_err());
        assert!(Cli::try_parse_from(["rc", "--mode", "local"]).is_err());
        assert!(load("mode='local'").is_err());
        assert!(load("lan_host='0.0.0.0'").is_err());
        assert!(load("lan_host='192.168.1.10'").is_ok());
        assert!(load("ssh_direct_only=true\nssh_auto_first_use_networks=['0.0.0.0/0']").is_err());
        assert!(load("self_ssh_socket='/socket'").is_err());
    }
}
