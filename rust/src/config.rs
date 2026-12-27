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

#[derive(Subcommand)]
pub enum Command {
    /// Verify private state, SSH policy and local TLS readiness.
    Doctor,
}

#[derive(Default, Deserialize)]
#[serde(default, deny_unknown_fields)]
struct Settings {
    config_dir: Option<PathBuf>,
    port: Option<u16>,
    lan_host: Option<Ipv4Addr>,
    origins: Vec<String>,
    tls_cert: Option<PathBuf>,
    tls_key: Option<PathBuf>,
    remember_days: Option<u32>,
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
    pub dir: PathBuf,
    pub port: u16,
    pub lan: Option<Ipv4Addr>,
    pub origins: Vec<String>,
    pub cert: PathBuf,
    pub key: PathBuf,
    pub generate_tls: bool,
    pub remember_days: u32,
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

fn resolve(base: &Path, path: PathBuf) -> Result<PathBuf> {
    if let Ok(suffix) = path.strip_prefix("~") {
        return Ok(std::env::home_dir()
            .context("Home directory unavailable")?
            .join(suffix));
    }
    Ok(base.join(path))
}

impl Config {
    pub fn load(args: &Cli) -> Result<Self> {
        for name in [
            "CODEX_RC_MODE",
            "CODEX_RC_LOCAL_SOCKET",
            "CODEX_RC_SOCKET",
            "CODEX_RC_CENTRAL_DIR",
            "CODEX_RC_CONFIG_DIR",
        ] {
            ensure!(
                std::env::var_os(name).is_none(),
                "Unset legacy or external state settings before running the isolated service."
            );
        }
        let cwd = std::env::current_dir()?;
        let (raw, base) = if let Some(path) = &args.config {
            let path = cwd.join(path);
            let value = fs::read_to_string(&path).context("Cannot read configuration file")?;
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
        let from_config = raw.config_dir.map(file_path).transpose()?;
        let argument = args
            .data_dir
            .clone()
            .map(|p| resolve(&cwd, p))
            .transpose()?;
        if let (Some(a), Some(b)) = (&argument, &from_config) {
            ensure!(a == b, "--data-dir and config_dir must agree");
        }
        let dir = argument
            .or(from_config)
            .context("An isolated --data-dir or config_dir is required")?;
        ensure!(
            dir.file_name().is_some()
                && !dir
                    .components()
                    .any(|c| c == std::path::Component::ParentDir),
            "Invalid state directory"
        );
        let port = raw.port.unwrap_or(6202);
        ensure!(port >= 1024, "Port must be unprivileged");
        let mut origins = vec![
            format!("https://127.0.0.1:{port}"),
            format!("https://localhost:{port}"),
        ];
        if let Some(ip) = raw.lan_host {
            ensure!(ip.is_private(), "lan_host must be an RFC1918 address");
            origins.push(format!("https://{ip}:{port}"));
        }
        for origin in raw.origins {
            ensure!(
                origins.contains(&origin),
                "Only configured local and LAN origins are supported"
            );
        }
        let (cert, key, generate_tls) = match (raw.tls_cert, raw.tls_key) {
            (None, None) => (dir.join("tls.crt"), dir.join("tls.key"), true),
            (Some(cert), Some(key)) => (file_path(cert)?, file_path(key)?, false),
            _ => bail!("Configure both TLS certificate and key"),
        };
        ensure!(
            !raw.ssh_terminal_enabled,
            "Interactive SSH terminal is not available in this build"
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
            dir,
            port,
            lan: raw.lan_host,
            origins,
            cert,
            key,
            generate_tls,
            remember_days,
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
