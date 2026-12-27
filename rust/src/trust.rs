//! A connection can only use a preconfigured host pin or a device-confirmed private host.
mod budget;
mod files;
use crate::{
    auth::User,
    config::{Config, SelfGrant, endpoint},
    platform,
    store::id,
    web::{Api, App, BAD, BUSY, DENIED, INTERNAL, STALE},
};
use anyhow::{Context, Result, ensure};
use axum::{Json, extract::State};
use russh::keys::{Algorithm, HashAlg, PublicKey};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::{
    collections::HashMap,
    net::{IpAddr, SocketAddr, UdpSocket},
    path::Path,
    sync::Mutex,
    time::{Duration, Instant},
};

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
            Self::Linux => {
                format!("/home/{login}/.codex/app-server-control/app-server-control.sock")
            }
            Self::Windows => "windows-default".into(),
            Self::Macos => "macos-default".into(),
        }
    }
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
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

struct Challenge {
    device: String,
    owner: String,
    endpoint: SocketAddr,
    login: String,
    key: String,
    linux_only: bool,
    until: Instant,
}

#[derive(Default)]
pub struct Trust {
    pending: Mutex<HashMap<String, Challenge>>,
    probes: Mutex<budget::Budget>,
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
    Ok(pins)
}
pub fn validate(cfg: &Config) -> Result<()> {
    let pins = configured(cfg)?;
    if let Some(grant) = &cfg.own {
        ensure!(
            pins.get(&grant.endpoint).is_some_and(|pin| pin.os.native()),
            "Self SSH needs the native OS and a configured loopback pin"
        );
    }
    Ok(())
}
fn learned_path(cfg: &Config, addr: SocketAddr) -> std::path::PathBuf {
    cfg.dir
        .join(format!("trusted-{}-{}.json", addr.ip(), addr.port()))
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
fn network(cfg: &Config, addr: SocketAddr) -> Api<bool> {
    let SocketAddr::V4(addr) = addr else {
        return Err(DENIED);
    };
    let allows = |net: &ipnet::Ipv4Net| {
        net.contains(addr.ip())
            && (net.prefix_len() >= 31
                || (*addr.ip() != net.network() && *addr.ip() != net.broadcast()))
    };
    if addr.port() != 22 || local((*addr.ip()).into())? {
        return Err(DENIED);
    }
    if cfg.auto_use.iter().any(allows) {
        return Ok(false);
    }
    if cfg.first_use.iter().any(allows) {
        return Ok(true);
    }
    Err(DENIED)
}
fn existing(cfg: &Config, addr: SocketAddr) -> Api<Option<Pin>> {
    let pins = configured(cfg).map_err(|_| DENIED)?;
    if let Some(pin) = pins.get(&addr) {
        return Ok(Some(pin.clone()));
    }
    if addr.is_ipv6() {
        return Ok(None);
    }
    let path = learned_path(cfg, addr);
    if !path.try_exists().map_err(|_| DENIED)? {
        return Ok(None);
    }
    let only_linux = network(cfg, addr)?;
    let pin: Pin =
        serde_json::from_slice(&platform::read(&path).map_err(|_| DENIED)?).map_err(|_| DENIED)?;
    if only_linux && pin.os != Os::Linux {
        return Err(DENIED);
    }
    Ok(Some(Pin::parse(pin.os, &pin.key).map_err(|_| DENIED)?))
}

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
}
impl Binding {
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
    fn authorize_local(&self, grant: Option<&SelfGrant>, owner: &str, own: bool) -> Api<bool> {
        if !own {
            return if self.pin.os == Os::Windows {
                Err(DENIED)
            } else {
                Ok(false)
            };
        }
        if !grant
            .is_some_and(|g| g.endpoint == self.addr && g.owner == owner && g.socket == self.socket)
        {
            return Err(DENIED);
        }
        Ok(true)
    }
    pub fn check(&self, cfg: &Config, owner: &str) -> Api<bool> {
        let known = existing(cfg, self.addr)?.ok_or(DENIED)?;
        if known != self.pin || login_name(&self.login, self.pin.os)? != self.login {
            return Err(DENIED);
        }
        let pins = configured(cfg).map_err(|_| DENIED)?;
        let same_machine = local(self.addr.ip())?
            || pins
                .iter()
                .any(|(addr, p)| addr.ip().is_loopback() && p.key == known.key);
        let own = if same_machine {
            if !known.os.native() || !self.addr.ip().is_loopback() {
                return Err(DENIED);
            }
            let own = platform::is_own_user(&self.login).map_err(|_| DENIED)?;
            self.authorize_local(cfg.own.as_ref(), owner, own)?
        } else {
            false
        };
        if !own && self.socket != known.os.socket(&self.login) {
            return Err(DENIED);
        }
        if known.os == Os::Linux
            && pins
                .values()
                .any(|pin| pin.os == Os::Windows && pin.key == known.key)
        {
            return Err(DENIED);
        }
        #[cfg(unix)]
        if own && known.os == Os::Linux {
            platform::verify_self_socket(Path::new(&self.socket)).map_err(|_| DENIED)?;
        }
        if known.os == Os::Linux && !crate::config::valid_socket_path(&self.socket) {
            return Err(BAD);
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
    let name = login_name(login, os)?;
    let pin = if let Some(code) = confirmation {
        let item = app
            .trust
            .pending
            .lock()
            .map_err(|_| INTERNAL)?
            .remove(&code)
            .ok_or(STALE)?;
        if item.device != user.device
            || item.owner != user.id
            || item.endpoint != addr
            || item.login != login
            || item.until < Instant::now()
            || ((network(&app.cfg, addr)? || item.linux_only) && os != Os::Linux)
        {
            return Err(DENIED);
        }
        let pin = Pin::parse(os, &item.key).map_err(|_| DENIED)?;
        if existing(&app.cfg, addr)?.is_some() {
            return Err(STALE);
        }
        let bytes = serde_json::to_vec(&pin).map_err(|_| INTERNAL)?;
        platform::write_new(&learned_path(&app.cfg, addr), &bytes).map_err(|_| STALE)?;
        pin
    } else {
        existing(&app.cfg, addr)?.ok_or(DENIED)?
    };
    // The stock workspace submits every non-Windows address to /enroll-ssh.
    // Only an existing verified Mac pin may select the Mac proxy here.
    // A first-use confirmation remains bound to its explicit platform.
    if pin.os != os && (confirmed_now || os != Os::Linux || pin.os != Os::Macos) {
        return Err(DENIED);
    }
    let os = pin.os;
    let mut binding = Binding {
        id: id(),
        addr,
        pin,
        socket: os.socket(&name),
        login: name,
    };
    if let Some(grant) = app
        .cfg
        .own
        .as_ref()
        .filter(|g| g.endpoint == addr && g.owner == user.id)
        && platform::is_own_user(&binding.login).map_err(|_| DENIED)?
    {
        binding.socket.clone_from(&grant.socket);
    }
    binding.check(&app.cfg, &user.id)?;
    Ok(binding)
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Probe {
    address: String,
    port: u16,
    linux_user: String,
}

pub async fn require_first_use(app: &App, user: &User) -> Api<()> {
    let mut tx = app.store.db.begin().await?;
    user.validate(&mut tx, false).await?;
    if crate::targets::has_policy(&mut tx).await? {
        return Err(DENIED);
    }
    tx.commit().await?;
    Ok(())
}

pub async fn check_host(State(app): State<App>, user: User, Json(probe): Json<Probe>) -> Api {
    let addr = crate::config::address(&probe.address, probe.port).map_err(|_| BAD)?;
    let login = login_name(&probe.linux_user, Os::Linux)?;
    if !crate::config::valid_socket_path(&Os::Linux.socket(&login)) {
        return Err(BAD);
    }
    if let Some(pin) = existing(&app.cfg, addr)? {
        if pin.os != Os::Linux {
            require_first_use(&app, &user).await?;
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
    let key = {
        let _permit = budget::Slot::acquire(&app.trust.probes, &user.id, Instant::now)?;
        tokio::time::timeout(Duration::from_secs(6), crate::ssh::discover(ipv4))
            .await
            .ok()
            .and_then(Result::ok)
            .ok_or(crate::web::Fault(
                axum::http::StatusCode::BAD_GATEWAY,
                "HTTP_502",
                "无法获取 SSH 主机指纹，请核对设备地址和 SSH 服务。",
            ))?
    };
    let pins = configured(&app.cfg).map_err(|_| DENIED)?;
    if pins
        .iter()
        .any(|(address, p)| address.ip().is_loopback() && p.key == key)
    {
        return Err(DENIED);
    }
    require_first_use(&app, &user).await?;
    let code = id();
    let fingerprint = Pin::parse(Os::Linux, &key)
        .map_err(|_| DENIED)?
        .fingerprint()?;
    let mut pending = app.trust.pending.lock().map_err(|_| INTERNAL)?;
    pending.retain(|_, v| v.until > Instant::now());
    if pending.len() >= 128 {
        return Err(BUSY);
    }
    pending.insert(
        code.clone(),
        Challenge {
            device: user.device,
            owner: user.id,
            endpoint: addr,
            login,
            key,
            linux_only,
            until: Instant::now() + Duration::from_secs(120),
        },
    );
    Ok(Json(
        json!({"sshPlatform":if linux_only{"linux"}else{"unknown"},"confirmationId":code,"fingerprint":fingerprint}),
    ))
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
        };
        assert_eq!(binding("alpha").socket, binding("beta").socket);
        assert_ne!(
            binding("alpha").persisted_socket(),
            binding("beta").persisted_socket()
        );
    }
    #[test]
    fn local_windows_only_allows_the_owner_of_the_starting_user() {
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
            };
            let mut grant = SelfGrant {
                owner: "owner".into(),
                endpoint: b.addr,
                socket: b.socket.clone(),
            };
            assert!(b.authorize_local(None, "owner", true).is_err());
            assert!(b.authorize_local(Some(&grant), "owner", true).unwrap());
            assert!(b.authorize_local(Some(&grant), "admin", true).is_err());
            for web_user in ["owner", "other"] {
                let ordinary = b.authorize_local(Some(&grant), web_user, false);
                if os == Os::Windows {
                    assert!(ordinary.is_err());
                } else {
                    assert!(!ordinary.unwrap());
                }
            }
            grant.endpoint.set_port(2222);
            assert!(b.authorize_local(Some(&grant), "owner", true).is_err());
            grant.endpoint = b.addr;
            grant.socket.push_str(".other");
            assert!(b.authorize_local(Some(&grant), "owner", true).is_err());
        }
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
