//! A connection can only use a preconfigured host pin or a device-confirmed private host.
mod budget;
mod confirmation;
use confirmation::{Challenge, Scope};
mod files;
mod learned;
pub(crate) use learned::Learned;
#[cfg(target_os = "linux")]
mod sources;
use crate::{
    auth::User,
    config::{Config, ServiceSsh, endpoint},
    platform,
    store::id,
    web::{Api, App, BAD, BUSY, DENIED, Fault, INTERNAL, STALE},
};
use anyhow::{Context, Result, ensure};
use axum::{Json, extract::State, http::StatusCode};
use russh::keys::{Algorithm, HashAlg, PublicKey};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
#[cfg(target_os = "linux")]
pub(crate) use sources::Sources;
use std::{
    collections::HashMap,
    net::{IpAddr, SocketAddr, UdpSocket},
    path::Path,
    sync::Mutex,
    time::{Duration, Instant},
};

const LINUX_CONTROL: &str = ".codex/app-server-control/app-server-control.sock";
#[cfg(target_os = "linux")]
const LOCAL_SSH: SocketAddr = SocketAddr::new(IpAddr::V4(std::net::Ipv4Addr::LOCALHOST), 22);

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Os {
    Linux,
    Windows,
    Macos,
}
impl Os {
    pub fn native(self) -> bool {
        matches!(
            (self, std::env::consts::OS),
            (Self::Linux, "linux") | (Self::Windows, "windows") | (Self::Macos, "macos")
        )
    }
    pub fn socket(self, login: &str) -> String {
        match self {
            Self::Linux => format!("/home/{login}/{LINUX_CONTROL}"),
            Self::Windows => "windows-default".into(),
            Self::Macos => "macos-default".into(),
        }
    }
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Pin {
    pub os: Os,
    pub key: String,
}
impl Pin {
    pub fn parse(os: Os, key: &str) -> Result<Self> {
        let parsed = PublicKey::from_openssh(key)?;
        ensure!(
            parsed.algorithm() == Algorithm::Ed25519,
            "SSH host must use Ed25519"
        );
        let canonical = parsed
            .to_openssh()?
            .split_whitespace()
            .take(2)
            .collect::<Vec<_>>()
            .join(" ");
        Ok(Self { os, key: canonical })
    }
    pub fn fingerprint(&self) -> Api<String> {
        Ok(PublicKey::from_openssh(&self.key)
            .map_err(|_| DENIED)?
            .fingerprint(HashAlg::Sha256)
            .to_string())
    }
}

#[derive(Default)]
pub struct Trust {
    pending: Mutex<HashMap<String, Challenge>>,
    probes: Mutex<budget::Budget>,
}

pub(crate) fn public_pin(file: &Path) -> Result<Pin> {
    let bytes = files::read(file)?;
    let line = std::str::from_utf8(&bytes)?.trim();
    ensure!(
        bytes.len() <= 4096 && line.lines().count() == 1 && line.starts_with("ssh-ed25519 "),
        "Expected one Ed25519 SSH host public key"
    );
    Pin::parse(Os::Linux, line)
}

fn read_pins(file: &Path, os: Os, into: &mut HashMap<SocketAddr, Pin>) -> Result<()> {
    let text = files::read(file)?;
    for line in std::str::from_utf8(&text)?.lines().map(str::trim) {
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        let mut fields = line.split_whitespace();
        let addr = endpoint(fields.next().context("Missing SSH host")?)?;
        let pin = Pin::parse(os, &fields.take(2).collect::<Vec<_>>().join(" "))?;
        ensure!(
            into.insert(addr, pin.clone()).is_none_or(|old| old == pin),
            "SSH host has conflicting pins or platforms"
        );
    }
    Ok(())
}
pub(crate) fn inventory_pins(path: &Path) -> Result<HashMap<SocketAddr, String>> {
    let mut pins = HashMap::new();
    read_pins(path, Os::Linux, &mut pins)?;
    Ok(pins
        .into_iter()
        .map(|(addr, pin)| (addr, pin.key))
        .collect())
}

fn configured(cfg: &Config) -> Result<HashMap<SocketAddr, Pin>> {
    let mut pins = HashMap::new();
    for (os, path) in [
        (Os::Linux, &cfg.linux_pins),
        (Os::Windows, &cfg.windows_pins),
        (Os::Macos, &cfg.mac_pins),
    ] {
        if let Some(path) = path {
            read_pins(path, os, &mut pins)?;
        }
    }
    #[cfg(target_os = "linux")]
    if let Some(pin) = &cfg.sources.system {
        ensure!(
            pins.get(&LOCAL_SSH).is_none_or(|p| p.os == Os::Linux),
            "Local Linux SSH cannot use a proxy platform"
        );
        pins.insert(LOCAL_SSH, pin.clone());
    }
    Ok(pins)
}

#[cfg(target_os = "linux")]
fn service_socket(
    service: &mut Option<ServiceSsh>,
    sources: &mut Sources,
    home: impl FnOnce() -> Result<std::path::PathBuf>,
) -> Result<()> {
    if let Some(explicit) = service {
        sources.control = Some(platform::SelfSocket::capture(Path::new(&explicit.socket))?);
    } else if sources.system.is_some()
        && let Ok(home) = home()
        && home.is_absolute()
        && home.parent().is_some()
        && let Ok(socket) = home.join(LINUX_CONTROL).into_os_string().into_string()
        && crate::config::valid_socket_path(&socket)
        && let Ok(control) = platform::SelfSocket::capture(Path::new(&socket))
    {
        // Automatic access is confined to the system-pinned endpoint. A
        // missing local identity or unsafe path cannot disable other targets.
        *service = Some(ServiceSsh {
            endpoint: LOCAL_SSH,
            socket,
        });
        sources.control = Some(control);
    }
    Ok(())
}

pub fn validate(cfg: &mut Config) -> Result<()> {
    #[cfg(target_os = "linux")]
    if cfg.direct_only {
        cfg.sources = Sources::load()?;
        service_socket(&mut cfg.service_ssh, &mut cfg.sources, || {
            Ok(platform::service_account()?.1)
        })?;
    }
    let pins = configured(cfg)?;
    if let Some(service) = &cfg.service_ssh {
        ensure!(
            pins.get(&service.endpoint)
                .is_some_and(|pin| pin.os.native()),
            "Self SSH needs the native OS and a configured loopback pin"
        );
    }
    Ok(())
}
fn loopback_alias(pins: &HashMap<SocketAddr, Pin>, key: &str) -> bool {
    pins.iter()
        .any(|(address, p)| address.ip().is_loopback() && p.key == key)
}
fn local(ip: IpAddr) -> Api<bool> {
    if ip.is_loopback() {
        return Ok(true);
    }
    match UdpSocket::bind((ip, 0)) {
        Ok(_) => Ok(true),
        Err(err) if err.kind() == std::io::ErrorKind::AddrNotAvailable => Ok(false),
        _ => Err(DENIED),
    }
}
const EXCLUDED: Fault = Fault(
    StatusCode::FORBIDDEN,
    "HTTP_403",
    "此地址不在允许首次连接的 SSH 网段内。",
);

fn first_use_range(
    addr: SocketAddr,
    linux: &[ipnet::Ipv4Net],
    auto: &[ipnet::Ipv4Net],
    is_local: impl FnOnce(IpAddr) -> Api<bool>,
) -> Api<bool> {
    let SocketAddr::V4(addr) = addr else {
        return Err(EXCLUDED);
    };
    let allows = |net: &ipnet::Ipv4Net| {
        net.contains(addr.ip())
            && (net.prefix_len() >= 31
                || (*addr.ip() != net.network() && *addr.ip() != net.broadcast()))
    };
    let linux_only = !auto.iter().any(allows);
    if addr.port() != 22
        || (linux_only && !linux.iter().any(allows))
        || is_local((*addr.ip()).into()).map_err(|_| EXCLUDED)?
    {
        return Err(EXCLUDED);
    }
    Ok(linux_only)
}

fn network(cfg: &Config, addr: SocketAddr) -> Api<bool> {
    first_use_range(addr, &cfg.first_use, &cfg.auto_use, |ip| {
        Ok(cfg.lan.is_some_and(|lan| ip == lan) || local(ip)?)
    })
}

fn existing(cfg: &Config, addr: SocketAddr) -> Api<Option<Pin>> {
    let pins = configured(cfg).map_err(|_| DENIED)?;
    if let Some(pin) = pins.get(&addr) {
        return Ok(Some(pin.clone()));
    }
    #[cfg(target_os = "linux")]
    if let Some(pin) = cfg.sources.lookup(addr)? {
        return Ok(Some(pin));
    }
    if addr.is_ipv6() {
        return Ok(None);
    }
    cfg.learned.lookup(cfg, addr)
}

pub(crate) const WINDOWS_CONFLICT: Fault = Fault(
    StatusCode::CONFLICT,
    "HTTP_409",
    "此主机已配置为 Windows 原生环境。",
);

pub fn login_name(name: &str, os: Os) -> Api<String> {
    let valid = (1..=64).contains(&name.len()) && name.as_bytes()[0].is_ascii_alphabetic()
        || (1..=64).contains(&name.len()) && name.starts_with('_');
    if !valid
        || name == "root"
        || (os != Os::Linux && name.eq_ignore_ascii_case("root"))
        || !name
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'.' | b'-' | b'_'))
    {
        return Err(BAD);
    }
    Ok(if os == Os::Windows {
        name.to_ascii_lowercase()
    } else {
        name.into()
    })
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Binding {
    pub id: String,
    pub addr: SocketAddr,
    pub pin: Pin,
    pub login: String,
    pub socket: String,
    // An application-supplied Linux socket is never accepted. Keep a
    // nonstandard path bound to the exact approval loaded under owner SQL.
    approved_path: Option<String>,
}
impl Binding {
    pub(crate) fn approved(
        id: String,
        addr: SocketAddr,
        pin: Pin,
        login: String,
        socket: String,
    ) -> Self {
        let approved_path =
            (pin.os == Os::Linux && socket != pin.os.socket(&login)).then(|| socket.clone());
        Self {
            id,
            addr,
            pin,
            login,
            socket,
            approved_path,
        }
    }
    fn same_machine(&self, cfg: &Config, pins: &HashMap<SocketAddr, Pin>) -> Api<bool> {
        let local_host = cfg.lan.is_some_and(|lan| self.addr.ip() == lan)
            || local(self.addr.ip())?
            || loopback_alias(pins, &self.pin.key);
        #[cfg(windows)]
        if !local_host && let Some(text) = platform::local_ssh_public_key().map_err(|_| DENIED)? {
            let local = Pin::parse(Os::Windows, text.trim()).map_err(|_| DENIED)?;
            return Ok(local.key == self.pin.key);
        }
        Ok(local_host)
    }
    /// Repeat local identity detection on the authenticated transport,
    /// including aliases for which an address-only test is insufficient.
    pub(crate) fn local_identity(&self, cfg: &Config) -> Api<bool> {
        self.same_machine(cfg, &configured(cfg).map_err(|_| DENIED)?)
    }

    fn allowed_socket(&self, own: bool) -> bool {
        if self.pin.os != Os::Linux {
            return self.socket == self.pin.os.socket(&self.login);
        }
        crate::config::valid_socket_path(&self.socket)
            && (own
                || self.socket == self.pin.os.socket(&self.login)
                || self.approved_path.as_ref() == Some(&self.socket))
    }

    pub fn persisted_socket(&self) -> String {
        // The schema-25 uniqueness key includes socket_path, not the OS login.
        // This is only a database discriminator. No client-supplied path reaches exec.
        if self.pin.os == Os::Macos {
            format!("macos-default:{}", self.login)
        } else {
            self.socket.clone()
        }
    }
    /// Evaluate local access only after the endpoint and OS have been
    /// checked. The effective SSH identity is checked again on the wire.
    fn authorize_local(&self, service: Option<&ServiceSsh>, own: bool) -> Api<bool> {
        if !self.addr.ip().is_loopback() && (own || self.pin.os != Os::Linux) {
            return Err(DENIED);
        }
        if !own {
            return if self.pin.os == Os::Windows {
                Err(DENIED)
            } else {
                Ok(false)
            };
        }
        if !service.is_some_and(|s| s.endpoint == self.addr && s.socket == self.socket) {
            return Err(DENIED);
        }
        Ok(true)
    }
    pub fn check(&self, cfg: &Config) -> Api<bool> {
        // In manual Linux deployments without a configured trust source,
        // the immutable owner-approved record carries its own Ed25519 pin.
        // Web enrollment still requires existing() or a first-use proof
        // before it can construct a Binding. Never fall back from an
        // unreadable file, a conflicting pin, or a direct-only profile.
        let known = match existing(cfg, self.addr)? {
            Some(pin) => pin,
            None if cfg!(target_os = "linux")
                && self.pin.os == Os::Linux
                && !cfg.direct_only
                && cfg.linux_pins.is_none()
                && cfg.windows_pins.is_none()
                && cfg.mac_pins.is_none() =>
            {
                self.pin.clone()
            }
            None => return Err(DENIED),
        };
        if self.pin.os == Os::Linux && known.os == Os::Windows {
            return Err(WINDOWS_CONFLICT);
        }
        if known != self.pin || login_name(&self.login, self.pin.os)? != self.login {
            return Err(DENIED);
        }
        let pins = configured(cfg).map_err(|_| DENIED)?;
        let own = if self.same_machine(cfg, &pins)? {
            if !known.os.native() {
                return Err(DENIED);
            }
            let own = platform::is_own_user(&self.login).map_err(|_| DENIED)?;
            #[cfg(target_os = "linux")]
            if own && platform::service_account().map_err(|_| DENIED)?.0 != self.login {
                return Err(DENIED);
            }
            self.authorize_local(cfg.service_ssh.as_ref(), own)?
        } else {
            false
        };
        if !self.allowed_socket(own) {
            return Err(DENIED);
        }
        if known.os == Os::Linux
            && (pins
                .values()
                .any(|pin| pin.os == Os::Windows && pin.key == known.key)
                || (!cfg.auto_use.is_empty() && cfg.learned.windows_key(&known.key)?))
        {
            return Err(WINDOWS_CONFLICT);
        }
        #[cfg(target_os = "linux")]
        if own {
            cfg.sources
                .control
                .as_ref()
                .ok_or(DENIED)?
                .resolve(&self.socket)
                .map_err(|_| {
                    Fault(
                        StatusCode::CONFLICT,
                        "HTTP_409",
                        "服务账号的 Codex 控制 Socket 尚未就绪或路径已变化。",
                    )
                })?;
        }
        Ok(own)
    }
    pub fn view(&self, target: &str, label: &str) -> Value {
        json!({"id":self.id,"targetId":target,"label":label,"address":self.addr.ip(),"port":self.addr.port(),
            "linuxUser":self.login,"sshPlatform":self.pin.os,"socketPath":self.socket,"hostFingerprint":self.pin.fingerprint().ok()})
    }
}

pub fn approve(
    app: &App,
    user: &User,
    addr: SocketAddr,
    login: &str,
    os: Os,
    confirmation: Option<String>,
) -> Api<Binding> {
    let confirmed_now = confirmation.is_some();
    let name = login_name(login, os).map_err(|e| {
        if os == Os::Windows {
            Fault(
                StatusCode::UNPROCESSABLE_ENTITY,
                "HTTP_422",
                "请填写运行 Codex 的 Windows 本地账户名。",
            )
        } else {
            e
        }
    })?;
    let pin = if let Some(code) = confirmation {
        app.trust
            .confirm(&app.cfg, &code, Scope::new(user, addr, login), os)?
    } else {
        existing(&app.cfg, addr)?.ok_or_else(|| untrusted(os))?
    };
    // The stock workspace submits every non-Windows address to /enroll-ssh.
    // Only an existing verified Mac pin may select the Mac proxy here.
    // A first-use confirmation remains bound to its explicit platform.
    if pin.os != os && (confirmed_now || os != Os::Linux || pin.os != Os::Macos) {
        if os == Os::Linux && pin.os == Os::Windows && app.cfg.learned.has_linux(addr)? {
            return Err(WINDOWS_CONFLICT);
        }
        return Err(untrusted(os));
    }
    let os = pin.os;
    let mut binding = Binding {
        id: id(),
        addr,
        pin,
        socket: os.socket(&name),
        approved_path: None,
        login: name,
    };
    if let Some(service) = app.cfg.service_ssh.as_ref().filter(|s| s.endpoint == addr)
        && platform::is_own_user(&binding.login).map_err(|_| DENIED)?
    {
        binding.socket.clone_from(&service.socket);
        if os == Os::Linux && binding.socket != os.socket(&binding.login) {
            binding.approved_path = Some(binding.socket.clone());
        }
    }
    binding.check(&app.cfg)?;
    Ok(binding)
}

fn untrusted(os: Os) -> Fault {
    match os {
        Os::Linux => Fault(
            StatusCode::FORBIDDEN,
            "HTTP_403",
            "此 SSH 主机不在部署的可信主机范围内。",
        ),
        Os::Windows => Fault(
            StatusCode::FORBIDDEN,
            "HTTP_403",
            "此 SSH 主机未配置为可信 Windows 主机。",
        ),
        Os::Macos => DENIED,
    }
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Probe {
    address: String,
    port: u16,
    linux_user: String,
}

const FIXED_HOSTS: Fault = Fault(
    StatusCode::FORBIDDEN,
    "HTTP_403",
    "当前部署使用预先核验的 SSH 主机。",
);

async fn unrestricted(app: &App, user: &User, blocked: Fault) -> Api<()> {
    let mut tx = app.store.db.begin().await?;
    user.validate(&mut tx, false).await?;
    if crate::targets::has_policy(&mut tx).await? {
        return Err(blocked);
    }
    tx.commit().await?;
    Ok(())
}

pub async fn require_first_use(app: &App, user: &User) -> Api<()> {
    if app.cfg.first_use.is_empty() && app.cfg.auto_use.is_empty() {
        return Err(FIXED_HOSTS);
    }
    unrestricted(app, user, FIXED_HOSTS).await
}

const UNAVAILABLE: Fault = Fault(
    StatusCode::BAD_GATEWAY,
    "HTTP_502",
    "无法获取 SSH 主机指纹，请核对设备地址和 SSH 服务。",
);

impl Trust {
    // Only the unauthenticated key exchange is charged to this budget.
    // The caller must still re-check authorization after the await.
    async fn probe(
        &self,
        owner: &str,
        lookup: impl Future<Output = Api<(String, Option<Os>)>>,
        limit: Duration,
    ) -> Api<(Pin, Option<Os>)> {
        let _permit = budget::Slot::acquire(&self.probes, owner, Instant::now)?;
        let (key, platform) = tokio::time::timeout(limit, lookup)
            .await
            .ok()
            .and_then(Result::ok)
            .ok_or(UNAVAILABLE)?;
        Ok((
            Pin::parse(Os::Linux, &key).map_err(|_| UNAVAILABLE)?,
            platform,
        ))
    }
}

pub async fn check_host(State(app): State<App>, user: User, Json(probe): Json<Probe>) -> Api {
    let addr = crate::config::address(&probe.address, probe.port).map_err(|_| BAD)?;
    let login = login_name(&probe.linux_user, Os::Linux)?;
    if !crate::config::valid_socket_path(&Os::Linux.socket(&login)) {
        return Err(BAD);
    }
    if let Some(pin) = existing(&app.cfg, addr)? {
        if pin.os != Os::Linux {
            let blocked = if pin.os == Os::Windows {
                Fault(
                    StatusCode::FORBIDDEN,
                    "HTTP_403",
                    "当前部署未启用 Windows 接入。",
                )
            } else {
                DENIED
            };
            unrestricted(&app, &user, blocked).await?;
        }
        return Ok(Json(
            json!({"sshPlatform":pin.os,"confirmationId":null,"fingerprint":null}),
        ));
    }
    require_first_use(&app, &user).await?;
    let linux_only = network(&app.cfg, addr)?;
    let SocketAddr::V4(ipv4) = addr else {
        return Err(DENIED);
    };
    let (observed, platform) = app
        .trust
        .probe(&user.id, crate::ssh::discover(ipv4), Duration::from_secs(6))
        .await?;
    require_first_use(&app, &user).await?;
    let pins = configured(&app.cfg).map_err(|_| DENIED)?;
    if loopback_alias(&pins, &observed.key) {
        return Err(crate::web::Fault(
            axum::http::StatusCode::FORBIDDEN,
            "HTTP_403",
            "本机 SSH 主机使用已有的本机授权配置。",
        ));
    }
    if network(&app.cfg, addr)? != linux_only || existing(&app.cfg, addr)?.is_some() {
        return Err(STALE);
    }
    app.trust.issue(
        Scope::new(&user, addr, &login),
        observed,
        linux_only,
        platform,
        Instant::now(),
    )
}

pub async fn policy(State(app): State<App>, user: User) -> Api {
    let mut tx = app.store.db.begin().await?;
    user.validate(&mut tx, false).await?;
    let restricted = crate::targets::has_policy(&mut tx).await?;
    tx.commit().await?;
    let cfg = &app.cfg;
    let pins = configured(cfg).map_err(|_| DENIED)?;
    let auto = !cfg.auto_use.is_empty();
    let can_remember = crate::vault::available(&app).await;
    let mut policy = json!({
        "selfService":cfg.direct_only || pins.values().any(|p|p.os==Os::Linux),
        "directOnly":cfg.direct_only || cfg!(windows),
        "canRememberPassword":can_remember,
        "windowsAvailable":!restricted && (auto||pins.values().any(|p|p.os==Os::Windows)),
        "firstUseAvailable":!restricted && (auto||!cfg.first_use.is_empty())
    });
    if !restricted && pins.values().any(|p| p.os == Os::Macos) {
        policy["macosAvailable"] = json!(true);
    }
    Ok(Json(policy))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn first_use_rejects_nonstandard_local_and_unverifiable_endpoints() {
        let linux = [
            "10.23.4.0/24".parse().unwrap(),
            "10.23.6.0/31".parse().unwrap(),
        ];
        let auto = ["10.23.8.1/32".parse().unwrap()];
        let admit =
            |addr: &str, status| first_use_range(addr.parse().unwrap(), &linux, &auto, |_| status);
        for endpoint in [
            "127.0.0.1:22",
            "[::1]:22",
            "192.0.2.7:22",
            "10.23.4.0:22",
            "10.23.4.255:22",
            "10.23.4.2:2222",
        ] {
            assert_eq!(admit(endpoint, Ok(false)), Err(EXCLUDED));
        }
        assert_eq!(admit("10.23.4.2:22", Ok(true)), Err(EXCLUDED));
        assert_eq!(admit("10.23.4.2:22", Err(DENIED)), Err(EXCLUDED));
        assert_eq!(admit("10.23.4.2:22", Ok(false)), Ok(true));
        assert_eq!(admit("10.23.6.0:22", Ok(false)), Ok(true));
        assert_eq!(admit("10.23.6.1:22", Ok(false)), Ok(true));
        assert_eq!(admit("10.23.8.1:22", Ok(false)), Ok(false));
    }

    #[test]
    fn exact_approved_path_and_local_alias_are_separate_checks() {
        let pin = Pin {
            os: Os::Linux,
            key: "fixture".into(),
        };
        let pins = HashMap::from([("127.0.0.1:2222".parse().unwrap(), pin.clone())]);
        assert!(loopback_alias(&pins, &pin.key));
        assert!(!loopback_alias(&pins, "other"));
        let mut binding = Binding::approved(
            id(),
            "192.0.2.2:22".parse().unwrap(),
            pin,
            "ordinary".into(),
            "/fixture/approved".into(),
        );
        assert!(binding.allowed_socket(false));
        assert_eq!(binding.authorize_local(None, false), Ok(false));
        let service = ServiceSsh {
            endpoint: binding.addr,
            socket: binding.socket.clone(),
        };
        assert_eq!(binding.authorize_local(Some(&service), true), Err(DENIED));
        binding.socket.push_str(".changed");
        assert!(!binding.allowed_socket(false));
        binding.socket = "/fixture/../invalid".into();
        assert!(!binding.allowed_socket(true));
        binding.socket = Os::Linux.socket("ordinary");
        assert!(binding.allowed_socket(false));
        binding.pin.os = Os::Windows;
        assert_eq!(binding.authorize_local(None, false), Err(DENIED));
        assert!(!binding.allowed_socket(false));
    }

    #[test]
    fn distinct_mac_accounts_have_separate_bindings_on_schema_25() {
        let binding = |login: &str| Binding {
            id: id(),
            addr: "127.0.0.1:22".parse().unwrap(),
            pin: Pin {
                os: Os::Macos,
                key: String::new(),
            },
            login: login.into(),
            socket: Os::Macos.socket(login),
            approved_path: None,
        };
        assert_eq!(binding("alpha").socket, binding("beta").socket);
        assert_ne!(
            binding("alpha").persisted_socket(),
            binding("beta").persisted_socket()
        );
    }
    #[test]
    fn service_account_requires_the_exact_endpoint_and_socket() {
        for os in [Os::Windows, Os::Macos, Os::Linux] {
            let b = Binding {
                id: id(),
                addr: "127.0.0.1:22".parse().unwrap(),
                pin: Pin {
                    os,
                    key: String::new(),
                },
                login: "alpha".into(),
                socket: os.socket("alpha"),
                approved_path: None,
            };
            let mut service = ServiceSsh {
                endpoint: b.addr,
                socket: b.socket.clone(),
            };
            assert_eq!(b.authorize_local(None, true), Err(DENIED));
            assert_eq!(b.authorize_local(Some(&service), true), Ok(true));
            let ordinary = b.authorize_local(Some(&service), false);
            if os == Os::Windows {
                assert_eq!(ordinary, Err(DENIED));
            } else {
                assert_eq!(ordinary, Ok(false));
            }
            service.endpoint.set_port(2222);
            assert_eq!(b.authorize_local(Some(&service), true), Err(DENIED));
            service.endpoint = b.addr;
            service.socket.push_str(".other");
            assert_eq!(b.authorize_local(Some(&service), true), Err(DENIED));
        }
    }

    #[cfg(target_os = "linux")]
    #[test]
    fn default_service_socket_needs_system_pin_and_uses_the_account_home() -> Result<()> {
        use std::{
            fs,
            os::unix::{fs::PermissionsExt, net::UnixListener},
        };
        let home = tempfile::tempdir()?;
        let mut service = None;
        let mut sources = Sources::default();
        service_socket(&mut service, &mut sources, || unreachable!())?;
        assert!(service.is_none() && sources.control.is_none());
        sources.system = Some(Pin {
            os: Os::Linux,
            key: "fixture".into(),
        });
        for invalid in ["/", "relative", ""] {
            service_socket(&mut service, &mut sources, || Ok(invalid.into()))?;
            assert!(service.is_none() && sources.control.is_none());
        }
        service_socket(&mut service, &mut sources, || Ok(home.path().into()))?;
        let selected = service.unwrap();
        let alias = home
            .path()
            .join(".codex/app-server-control/app-server-control.sock");
        assert_eq!(selected.endpoint, "127.0.0.1:22".parse::<SocketAddr>()?);
        assert_eq!(Path::new(&selected.socket), alias);
        let control = sources.control.unwrap();
        assert!(control.resolve(&selected.socket).is_err());
        let parent = alias.parent().unwrap();
        fs::create_dir_all(parent)?;
        fs::set_permissions(parent, fs::Permissions::from_mode(0o700))?;
        let _socket = UnixListener::bind(&alias)?;
        fs::set_permissions(&alias, fs::Permissions::from_mode(0o600))?;
        assert_eq!(
            Path::new(&control.resolve(&selected.socket)?),
            alias.canonicalize()?
        );
        Ok(())
    }

    #[test]
    fn reject_paths_and_ambiguous_logins() {
        assert_eq!(login_name("Test_User", Os::Windows).unwrap(), "test_user");
        assert_eq!(login_name("ROOT", Os::Linux).unwrap(), "ROOT");
        assert!(login_name("ROOT", Os::Windows).is_err());
        assert!(login_name("alpha\\alpha", Os::Windows).is_err());
        assert!(login_name("root", Os::Linux).is_err());
        for bad in [
            "",
            "root",
            "..",
            "a/b",
            "x\n",
            "a@host",
            "x;exit",
            "test test",
        ] {
            assert!(login_name(bad, Os::Macos).is_err());
        }
    }
}
