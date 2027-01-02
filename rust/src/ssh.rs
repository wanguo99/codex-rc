//! SSH client channels. The optional interactive PTY uses its own SSH login.
pub(crate) mod terminal;
use crate::{
    rpc,
    trust::{Binding, Os},
    web::{Api, DENIED, Fault},
};
use axum::http::StatusCode;
use base64::{Engine, engine::general_purpose::STANDARD};
use russh::{
    ChannelMsg, ChannelStream, client,
    keys::{self, Algorithm, PrivateKeyWithHashAlg, PublicKeyOrCertificate},
};
use russh_sftp::client::RawSftpSession;
use std::{
    borrow::Cow,
    net::{SocketAddr, SocketAddrV4},
    sync::{Arc, OnceLock},
    time::Duration,
};
use tokio::time::timeout;
use tokio_tungstenite::{
    WebSocketStream, client_async_with_config,
    tungstenite::{Error as WsError, error::ProtocolError, protocol::WebSocketConfig},
};
use tokio_util::sync::CancellationToken;
use zeroize::Zeroizing;

pub const LINK: Fault = Fault(
    StatusCode::SERVICE_UNAVAILABLE,
    "ssh_connection",
    "无法连接 SSH 服务，请核对主机、端口和网络。",
);
const LINK_REJECTED: Fault = Fault(StatusCode::BAD_GATEWAY, LINK.1, LINK.2);
pub const HOST: Fault = Fault(
    StatusCode::FORBIDDEN,
    "ssh_host_identity",
    "SSH 主机指纹不匹配，请核对可信主机配置。",
);
pub const CREDENTIAL: Fault = Fault(
    StatusCode::FORBIDDEN,
    "ssh_authentication",
    "SSH 认证失败，请核对密码或私钥。",
);
pub const CHANNEL: Fault = Fault(
    StatusCode::BAD_GATEWAY,
    "ssh_socket_unavailable",
    "SSH 认证成功，但无法访问 Codex 控制 Socket，请检查后台和路径权限。",
);
pub const SOCKET_IO: Fault = Fault(StatusCode::SERVICE_UNAVAILABLE, CHANNEL.1, CHANNEL.2);
pub const HANDSHAKE: Fault = Fault(
    StatusCode::BAD_GATEWAY,
    "codex_handshake",
    "SSH 已认证，但 Codex Socket 握手失败。",
);
pub const HANDSHAKE_IO: Fault = Fault(StatusCode::SERVICE_UNAVAILABLE, HANDSHAKE.1, HANDSHAKE.2);
pub const PROXY: Fault = Fault(
    StatusCode::BAD_GATEWAY,
    "ssh_windows_proxy_unavailable",
    "SSH 已认证，但 Windows Codex 代理不可用。请检查 Codex CLI、同账号后台和默认控制 Socket。",
);
const WINDOWS_CLI: Fault = Fault(
    StatusCode::BAD_GATEWAY,
    "ssh_windows_codex_unavailable",
    "SSH 已认证，但该账号的 SSH 环境无法运行 cmd.exe /d /c codex --version。请检查 Codex CLI 安装和 SSH 的 PATH。",
);
const WINDOWS_UNVERIFIED: Fault = Fault(
    StatusCode::BAD_GATEWAY,
    "ssh_windows_daemon_unverified",
    "SSH 能运行 Codex CLI，但默认后台状态查询失败。请核对 CLI 版本、运行 Codex 的 Windows 账号和 CODEX_HOME。",
);
const WINDOWS_HANDSHAKE: Fault = Fault(
    StatusCode::BAD_GATEWAY,
    "ssh_windows_proxy_handshake",
    "Windows 默认 Codex 后台可以访问，但通过 SSH 的代理握手失败。请检查 SSH 默认 Shell 的输出及 Codex 代理兼容性。",
);
pub const CHANGED: Fault = Fault(
    StatusCode::CONFLICT,
    "authorization_changed",
    "环境授权已变化，请重新登录后验证。",
);
pub const START: Fault = Fault(
    StatusCode::BAD_GATEWAY,
    "ssh_daemon_start_failed",
    "SSH 已认证，但自动启动 Codex 共享后台后仍无法打开默认 Socket，请核对 CLI 和后台状态。",
);
const WINDOWS_START: Fault = Fault(
    StatusCode::BAD_GATEWAY,
    "ssh_windows_daemon_start_failed",
    "已尝试启动 Windows Codex 共享后台，但后台未就绪。请用同一账号在非管理员 PowerShell 中检查 Codex 后台。",
);
pub const SFTP: Fault = Fault(
    StatusCode::BAD_GATEWAY,
    "ssh_sftp_unavailable",
    "此账号的 SFTP 目录不可用。",
);
const WAIT: Duration = Duration::from_secs(5);

/// Check the full failure, since permanent and temporary failures can share a stage.
pub fn retryable(error: Fault) -> bool {
    matches!(
        error,
        LINK | SOCKET_IO | HANDSHAKE_IO | rpc::INIT_IO | rpc::CATALOG_LOST
    )
}

pub fn enrollment_error(error: Fault) -> Fault {
    match error {
        LINK
        | LINK_REJECTED
        | HOST
        | CREDENTIAL
        | CHANNEL
        | SOCKET_IO
        | PROXY
        | WINDOWS_CLI
        | WINDOWS_UNVERIFIED
        | WINDOWS_HANDSHAKE
        | HANDSHAKE
        | HANDSHAKE_IO
        | CHANGED
        | START
        | WINDOWS_START
        | rpc::INIT
        | rpc::INIT_IO
        | rpc::INIT_TIMEOUT
        | rpc::CATALOG_TIMEOUT
        | rpc::CATALOG_REJECTED
        | rpc::CATALOG_LOST => Fault(StatusCode::CONFLICT, "HTTP_409", error.2),
        _ => error,
    }
}

fn io_failure(error: &russh::Error) -> bool {
    matches!(
        error,
        russh::Error::IO(_)
            | russh::Error::HUP
            | russh::Error::Disconnect
            | russh::Error::ConnectionTimeout
            | russh::Error::KeepaliveTimeout
            | russh::Error::InactivityTimeout
    )
}

/// Only a refused connection to the standard Linux path, or a failed fixed
/// proxy handshake, can lead to the separate absence probe.
#[derive(Debug)]
pub struct OpenFailure {
    pub fault: Fault,
    pub probe: bool,
}

impl OpenFailure {
    fn deny(fault: Fault) -> Self {
        Self {
            fault,
            probe: false,
        }
    }

    fn linux(error: russh::Error) -> Self {
        let probe = matches!(
            error,
            russh::Error::ChannelOpenFailure(russh::ChannelOpenFailure::ConnectFailed)
        );
        Self {
            fault: if probe || io_failure(&error) {
                SOCKET_IO
            } else {
                CHANNEL
            },
            probe,
        }
    }

    fn handshake(os: Os, io: bool) -> Self {
        match os {
            Os::Windows => Self {
                fault: PROXY,
                probe: true,
            },
            Os::Macos => Self {
                fault: CHANNEL,
                probe: true,
            },
            Os::Linux => Self::deny(if io { HANDSHAKE_IO } else { HANDSHAKE }),
        }
    }

    fn after_start(self, os: Os) -> Fault {
        // Linux reopens just the original socket. Once it is open, a
        // WebSocket failure belongs to the handshake, including its retry
        // classification. Windows verifies the proxy as part of startup.
        match (os, self.fault) {
            (Os::Linux, error @ (HANDSHAKE | HANDSHAKE_IO)) => error,
            (Os::Windows, _) => WINDOWS_START,
            _ => START,
        }
    }

    pub(crate) fn history(self) -> Fault {
        // Once the fixed proxy accepted a stream, a failed history
        // handshake has its own diagnostic. No CLI probe on this path.
        match self {
            Self {
                fault: PROXY | CHANNEL,
                probe: true,
            } => HANDSHAKE,
            _ => self.fault,
        }
    }
}

pub enum Credential {
    Password(Zeroizing<String>),
    Key(Arc<keys::PrivateKey>),
}

fn server_platform(id: &[u8]) -> Option<Os> {
    let id = std::str::from_utf8(id).ok()?;
    if id.starts_with("SSH-2.0-OpenSSH_for_Windows_") {
        Some(Os::Windows)
    } else if id.starts_with("SSH-2.0-OpenSSH_") && (id.contains("Ubuntu") || id.contains("Debian"))
    {
        Some(Os::Linux)
    } else {
        None
    }
}

struct HostVerifier {
    platform: Arc<OnceLock<Option<Os>>>,
    pin: Option<String>,
    observed: Arc<OnceLock<String>>,
}
impl client::Handler for HostVerifier {
    type Error = russh::Error;
    async fn kex_done(
        &mut self,
        _: Option<&[u8]>,
        _: &russh::Names,
        session: &mut client::Session,
    ) -> Result<(), Self::Error> {
        // Classify the same key exchange that supplied the public key. Never
        // retain a raw banner and never use a banner to grant host trust.
        if self.pin.is_none() {
            self.platform
                .get_or_init(|| server_platform(session.remote_sshid()));
        }
        Ok(())
    }
    async fn check_server_key(
        &mut self,
        presented: &PublicKeyOrCertificate,
    ) -> Result<bool, Self::Error> {
        let PublicKeyOrCertificate::PublicKey { key, .. } = presented else {
            return Ok(false);
        };
        if key.algorithm() != Algorithm::Ed25519 {
            return Ok(false);
        }
        let Ok(encoded) = key.to_openssh() else {
            return Ok(false);
        };
        let canonical = encoded
            .split_whitespace()
            .take(2)
            .collect::<Vec<_>>()
            .join(" ");
        let observed = self.observed.get_or_init(|| canonical.clone());
        Ok(observed == &canonical && self.pin.as_ref().is_none_or(|pin| pin == &canonical))
    }
}

type Handle = client::Handle<HostVerifier>;
type Wire = ChannelStream<client::Msg>;
pub type Ws = WebSocketStream<Wire>;

async fn connect(addr: SocketAddr, pin: Option<String>) -> Api<(Handle, String, Option<Os>)> {
    let mut config = client::Config::default();
    config.preferred.key = Cow::Owned(vec![Algorithm::Ed25519]);
    config.keepalive_interval = Some(Duration::from_secs(15));
    config.keepalive_max = 3;
    let observed = Arc::new(OnceLock::new());
    let platform = Arc::new(OnceLock::new());
    let verifier = HostVerifier {
        platform: platform.clone(),
        pin: pin.clone(),
        observed: observed.clone(),
    };
    let session = timeout(WAIT, client::connect(Arc::new(config), addr, verifier))
        .await
        .map_err(|_| LINK)?
        .map_err(|error| {
            if observed.get().is_some() && pin.as_ref() != observed.get() {
                HOST
            } else if io_failure(&error) {
                LINK
            } else {
                LINK_REJECTED
            }
        })?;
    let key = observed.get().ok_or(HOST)?.clone();
    if pin.is_some_and(|p| p != key) {
        return Err(HOST);
    }
    Ok((session, key, platform.get().copied().flatten()))
}

/// KEX only. This handle is destroyed before any credential can be submitted.
pub async fn discover(addr: SocketAddrV4) -> Api<(String, Option<Os>)> {
    let (_handle, key, platform) = connect(addr.into(), None).await?;
    Ok((key, platform))
}

pub struct Ssh {
    handle: Handle,
    #[cfg(target_os = "linux")]
    control: Option<crate::platform::SelfSocket>,
}
impl Ssh {
    pub async fn authenticate(
        binding: &Binding,
        secret: &Credential,
        cfg: &crate::config::Config,
    ) -> Api<Self> {
        #[cfg(target_os = "linux")]
        let control = if cfg
            .service_ssh
            .as_ref()
            .is_some_and(|service| service.endpoint == binding.addr)
            && binding.check(cfg)?
        {
            Some(cfg.sources.control.clone().ok_or(DENIED)?)
        } else {
            None
        };
        #[cfg(not(target_os = "linux"))]
        let _ = cfg;
        let (mut handle, _, _) = connect(binding.addr, Some(binding.pin.key.clone())).await?;
        let name = binding.login.clone();
        let outcome = match secret {
            Credential::Password(password) => {
                timeout(
                    WAIT,
                    handle.authenticate_password(name, password.to_string()),
                )
                .await
            }
            Credential::Key(key) => {
                timeout(
                    WAIT,
                    handle.authenticate_publickey(
                        name,
                        PrivateKeyWithHashAlg::new(key.clone(), None),
                    ),
                )
                .await
            }
        };
        if !outcome
            .map_err(|_| LINK)?
            .map_err(|error| if io_failure(&error) { LINK } else { CREDENTIAL })?
            .success()
        {
            return Err(CREDENTIAL);
        }
        Ok(Self {
            handle,
            #[cfg(target_os = "linux")]
            control,
        })
    }

    async fn fixed(&self, command: Fixed, os: Os) -> Api<Vec<u8>> {
        let (code, output) = self.fixed_status(command, os).await?;
        if code != 0 {
            return Err(CHANNEL);
        }
        Ok(output)
    }

    async fn fixed_status(&self, command: Fixed, os: Os) -> Api<(u32, Vec<u8>)> {
        let timeout_secs = match command {
            Fixed::Start => 10,
            Fixed::Probe | Fixed::Version | Fixed::DaemonVersion => 3,
            _ => 5,
        };
        let cmd = command.text(os)?;
        timeout(Duration::from_secs(timeout_secs), async {
            let mut channel = self
                .handle
                .channel_open_session()
                .await
                .map_err(|_| CHANNEL)?;
            channel.exec(true, cmd).await.map_err(|_| CHANNEL)?;
            channel.eof().await.map_err(|_| CHANNEL)?;
            let mut output = Vec::new();
            let mut status = None;
            while let Some(msg) = channel.wait().await {
                match msg {
                    ChannelMsg::Data { data } => {
                        if data.len() > 4096 - output.len() {
                            return Err(CHANNEL);
                        }
                        output.extend_from_slice(&data);
                    }
                    // As with DEVNULL on the reference, drain and discard stderr.
                    ChannelMsg::ExtendedData { .. } => continue,
                    ChannelMsg::ExitStatus { exit_status } if status.is_none() => {
                        status = Some(exit_status)
                    }
                    ChannelMsg::ExitStatus { .. }
                    | ChannelMsg::ExitSignal { .. }
                    | ChannelMsg::Failure => return Err(CHANNEL),
                    ChannelMsg::Close => break,
                    _ => {}
                }
            }
            Ok((status.ok_or(CHANNEL)?, output))
        })
        .await
        .map_err(|_| CHANNEL)?
    }

    async fn diagnose_windows(&self) -> Fault {
        let Ok((code, version)) = self.fixed_status(Fixed::Version, Os::Windows).await else {
            return PROXY;
        };
        if code != 0 {
            return WINDOWS_CLI;
        }
        if !version
            .split(|b| matches!(*b, b'\r' | b'\n'))
            .any(|line| line.trim_ascii_start().starts_with(b"codex-cli "))
        {
            return PROXY;
        }
        let Ok((code, daemon)) = self.fixed_status(Fixed::DaemonVersion, Os::Windows).await else {
            return PROXY;
        };
        if code != 0 {
            return WINDOWS_UNVERIFIED;
        }
        if serde_json::from_slice::<serde_json::Value>(&daemon)
            .is_ok_and(|v| v["status"] == "running")
        {
            return WINDOWS_HANDSHAKE;
        }
        PROXY
    }

    /// A channel refusal is terminal. Only diagnose a failed primary proxy
    /// handshake. Never infer missing state from an unknown diagnostic.
    pub async fn check_start(
        &self,
        binding: &Binding,
        failure: OpenFailure,
        allowed: bool,
    ) -> Api<()> {
        if !failure.probe {
            return Err(failure.fault);
        }
        let reason = if binding.pin.os == Os::Windows {
            let stage = self.diagnose_windows().await;
            if stage != WINDOWS_UNVERIFIED {
                return Err(stage);
            }
            stage
        } else {
            failure.fault
        };
        if !allowed || !self.missing(binding).await {
            return Err(reason);
        }
        Ok(())
    }
    pub async fn verify_local_identity(&self, binding: &Binding) -> Api<()> {
        #[cfg(windows)]
        let expected = crate::platform::current_sid().map_err(|_| DENIED)?;
        #[cfg(unix)]
        let expected = crate::platform::local_uid(&binding.login)
            .map_err(|_| DENIED)?
            .to_string();
        let out = self.fixed(Fixed::Identity, binding.pin.os).await?;
        if std::str::from_utf8(&out).map_err(|_| DENIED)?.trim() != expected {
            return Err(DENIED);
        }
        Ok(())
    }
    pub async fn websocket(&self, binding: &Binding, wait: Duration) -> Result<Ws, OpenFailure> {
        let os = binding.pin.os;
        let wire = timeout(wait, self.open_channel(binding, None))
            .await
            .map_err(|_| {
                OpenFailure::deny(match os {
                    Os::Linux => SOCKET_IO,
                    Os::Windows => PROXY,
                    Os::Macos => CHANNEL,
                })
            })??;
        Self::handshake(os, wire).await
    }

    // A channel-open request cannot be withdrawn. The history reader keeps
    // its slot until SSH confirms the channel, even if its caller times out.
    pub(crate) async fn history_websocket(
        &self,
        binding: &Binding,
        abandoned: CancellationToken,
    ) -> Api<Ws> {
        let wire = self
            .open_channel(binding, Some(&abandoned))
            .await
            .map_err(OpenFailure::history)?;
        tokio::select! {
            biased;
            _ = abandoned.cancelled() => Err(HANDSHAKE),
            result = Self::handshake(binding.pin.os, wire) => result.map_err(OpenFailure::history),
        }
    }

    async fn open_channel(
        &self,
        binding: &Binding,
        abandoned: Option<&CancellationToken>,
    ) -> Result<Wire, OpenFailure> {
        let os = binding.pin.os;
        if os == Os::Linux {
            #[cfg(target_os = "linux")]
            let path = if let Some(control) = &self.control {
                control
                    .resolve(&binding.socket)
                    .map_err(|_| OpenFailure::deny(CHANGED))?
            } else {
                binding.socket.clone()
            };
            #[cfg(not(target_os = "linux"))]
            let path = binding.socket.clone();
            return self
                .handle
                .channel_open_direct_streamlocal(path)
                .await
                .map(|channel| channel.into_stream())
                .map_err(OpenFailure::linux);
        }
        let failed = if os == Os::Windows { PROXY } else { CHANNEL };
        let mut ch = self
            .handle
            .channel_open_session()
            .await
            .map_err(|_| OpenFailure::deny(failed))?;
        if abandoned.is_some_and(CancellationToken::is_cancelled) {
            let _ = ch.close().await;
            return Err(OpenFailure::deny(failed));
        }
        let command = Fixed::Proxy.text(os).map_err(OpenFailure::deny)?;
        ch.exec(true, command)
            .await
            .map_err(|_| OpenFailure::deny(failed))?;
        loop {
            match ch.wait().await {
                Some(ChannelMsg::Success) => return Ok(ch.into_stream()),
                Some(ChannelMsg::ExtendedData { .. }) => continue,
                _ => return Err(OpenFailure::deny(failed)),
            }
        }
    }

    async fn handshake(os: Os, wire: Wire) -> Result<Ws, OpenFailure> {
        let cfg = WebSocketConfig::default()
            .max_message_size(Some(32 * 1024 * 1024))
            .max_frame_size(Some(32 * 1024 * 1024));
        timeout(
            WAIT,
            client_async_with_config("ws://localhost/", wire, Some(cfg)),
        )
        .await
        .map_err(|_| OpenFailure::handshake(os, true))?
        .map(|v| v.0)
        .map_err(|error| {
            OpenFailure::handshake(
                os,
                matches!(
                    error,
                    WsError::Io(_) | WsError::Protocol(ProtocolError::HandshakeIncomplete)
                ),
            )
        })
    }

    pub async fn missing(&self, binding: &Binding) -> bool {
        if binding.socket != binding.pin.os.socket(&binding.login) {
            return false;
        }
        let Ok(out) = self.fixed(Fixed::Probe, binding.pin.os).await else {
            return false;
        };
        match binding.pin.os {
            Os::Linux => out == format!("{}\n", binding.socket).as_bytes(),
            Os::Macos => out == b"missing\n",
            Os::Windows => out == b"missing\r\n" || out == b"missing\n",
        }
    }

    /// The caller must revalidate the account and claim the start before this.
    pub async fn start(&self, os: Os) -> Api<()> {
        let outcome = self.fixed(Fixed::Start, os).await;
        // Linux checks the original socket even if the CLI exited without
        // returning a status. Never repeat the side effect.
        match os {
            Os::Linux => Ok(()),
            Os::Windows => outcome.map(|_| ()).map_err(|_| WINDOWS_START),
            Os::Macos => outcome.map(|_| ()).map_err(|_| START),
        }
    }

    pub async fn reopen(&self, binding: &Binding) -> Api<Ws> {
        let os = binding.pin.os;
        let deadline = match os {
            Os::Linux => Duration::from_secs(3),
            Os::Windows | Os::Macos => WAIT,
        };
        self.websocket(binding, deadline)
            .await
            .map_err(|failure| failure.after_start(os))
    }

    pub async fn sftp(&self) -> Api<RawSftpSession> {
        timeout(WAIT, async {
            let channel = self.handle.channel_open_session().await.map_err(|_| SFTP)?;
            channel
                .request_subsystem(true, "sftp")
                .await
                .map_err(|_| SFTP)?;
            let sftp = RawSftpSession::new(channel.into_stream());
            sftp.init().await.map_err(|_| SFTP)?;
            sftp.set_timeout(5);
            Ok(sftp)
        })
        .await
        .map_err(|_| SFTP)?
    }
}

enum Fixed {
    Identity,
    Proxy,
    Probe,
    Start,
    Version,
    DaemonVersion,
}

const MAC_PATH: &str = r#"PATH="$PATH:/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$HOME/.npm-global/bin:$HOME/.codex/packages/standalone/current/bin:$HOME/.codex/packages/standalone/current"; export PATH"#;

fn sh(script: &str) -> String {
    format!("sh -c '{}'", script.replace('\'', "'\"'\"'"))
}
fn powershell(script: &str) -> String {
    let bytes = script
        .encode_utf16()
        .flat_map(u16::to_le_bytes)
        .collect::<Vec<_>>();
    format!(
        "cmd.exe /d /c powershell.exe -NoLogo -NoProfile -NonInteractive -EncodedCommand {}",
        STANDARD.encode(bytes)
    )
}
impl Fixed {
    fn text(self, os: Os) -> Api<String> {
        // The only interpolated values are built-in, audited script fragments.
        // No target, path or other request field is ever interpreted as a command.
        Ok(match (os, self) {
            (Os::Windows, Self::Identity) => powershell(
                "[Console]::WriteLine([Security.Principal.WindowsIdentity]::GetCurrent().User.Value)",
            ),
            (_, Self::Identity) => "/usr/bin/id -u".into(),
            (Os::Linux, Self::Proxy) => return Err(DENIED),
            (Os::Windows, Self::Proxy) => "cmd.exe /d /c codex app-server proxy".into(),
            (Os::Windows, Self::Version) => "cmd.exe /d /c codex --version".into(),
            (Os::Windows, Self::DaemonVersion) => {
                "cmd.exe /d /c codex app-server daemon version".into()
            }
            (_, Self::Version | Self::DaemonVersion) => return Err(DENIED),
            (Os::Macos, Self::Proxy) => sh(&format!("{MAC_PATH}; exec codex app-server proxy")),
            (Os::Linux, Self::Probe) => sh(&format!(
                "{}printf '%s\\n' \"$sock\"",
                include_str!("probes/linux.sh")
            )),
            (Os::Windows, Self::Probe) => powershell(include_str!("probes/windows.ps1")),
            (Os::Macos, Self::Probe) => sh(&format!(
                "{}printf 'missing\\n'",
                include_str!("probes/macos.sh")
            )),
            (Os::Windows, Self::Start) => "cmd.exe /d /c codex app-server daemon start".into(),
            (Os::Macos, Self::Start) => sh(&format!(
                "{}{MAC_PATH}; exec codex app-server daemon start",
                include_str!("probes/macos.sh")
            )),
            (Os::Linux, Self::Start) => sh(&format!(
                r#"{}
if ! command -v codex >/dev/null 2>&1; then
    PATH="$PATH:$HOME/.local/bin:$HOME/.npm-global/bin:$base/packages/standalone/current/bin:$base/packages/standalone/current"
    export PATH
fi
exec codex app-server daemon start
"#,
                include_str!("probes/linux.sh")
            )),
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn distinguish_temporary_transport_from_refusal_and_absence() {
        let absent = OpenFailure::linux(russh::Error::ChannelOpenFailure(
            russh::ChannelOpenFailure::ConnectFailed,
        ));
        let denied = OpenFailure::linux(russh::Error::ChannelOpenFailure(
            russh::ChannelOpenFailure::AdministrativelyProhibited,
        ));
        let reset = OpenFailure::linux(russh::Error::Disconnect);
        assert!(absent.probe && !denied.probe && !reset.probe);
        let eof = OpenFailure::handshake(Os::Linux, true);
        let refused = OpenFailure::handshake(Os::Linux, false);
        assert!(!eof.probe && !refused.probe);
        assert_eq!(
            OpenFailure::handshake(Os::Windows, false).history(),
            HANDSHAKE
        );
        assert_eq!(OpenFailure::deny(PROXY).history(), PROXY);
        for failure in [LINK, absent.fault, reset.fault, eof.fault, rpc::INIT_IO] {
            assert!(retryable(failure));
        }
        for failure in [
            HOST,
            CREDENTIAL,
            denied.fault,
            refused.fault,
            LINK_REJECTED,
            PROXY,
            START,
            rpc::INIT,
            rpc::INIT_TIMEOUT,
        ] {
            assert!(!retryable(failure));
            assert_eq!(enrollment_error(failure).1, "HTTP_409");
        }
    }
    #[test]
    fn reopening_distinguishes_linux_socket_from_websocket_and_windows_proxy() {
        for failure in [CHANNEL, SOCKET_IO] {
            assert_eq!(OpenFailure::deny(failure).after_start(Os::Linux), START);
        }
        for io in [true, false] {
            let linux = OpenFailure::handshake(Os::Linux, io).after_start(Os::Linux);
            assert_eq!(retryable(linux), io);
            assert_eq!(enrollment_error(linux).2, HANDSHAKE.2);
            assert_eq!(
                OpenFailure::handshake(Os::Windows, io).after_start(Os::Windows),
                WINDOWS_START
            );
        }
    }

    #[test]
    fn only_fixed_commands() {
        assert!(Fixed::Proxy.text(Os::Linux).is_err());
        assert_eq!(
            Fixed::Proxy.text(Os::Windows).unwrap(),
            "cmd.exe /d /c codex app-server proxy"
        );
        assert!(
            Fixed::Proxy
                .text(Os::Macos)
                .unwrap()
                .contains("/opt/homebrew/bin")
        );
        for os in [Os::Macos, Os::Windows, Os::Linux] {
            let start = Fixed::Start.text(os).unwrap();
            assert!(start.contains("app-server daemon start"));
            assert!(!start.contains("restart"));
        }
    }
}

#[cfg(test)]
mod discovery_tests {
    use super::*;
    use russh::{
        keys::ssh_key::private::{Ed25519Keypair, KeypairData},
        server,
    };
    use std::sync::atomic::{AtomicBool, Ordering};

    fn host_key() -> anyhow::Result<keys::PrivateKey> {
        Ok(keys::PrivateKey::new(
            KeypairData::Ed25519(Ed25519Keypair::from_seed(&crate::crypto::random())),
            "",
        )?)
    }

    #[tokio::test]
    async fn pin_rejects_changed_key_at_initial_exchange_and_rekey() -> anyhow::Result<()> {
        use client::Handler;
        let expected = host_key()?;
        let presented = |key: &keys::PrivateKey| PublicKeyOrCertificate::PublicKey {
            key: key.public_key().clone(),
            hash_alg: None,
        };
        let pin = expected.public_key().to_openssh()?;
        let changed = presented(&host_key()?);
        for rekey in [false, true] {
            let mut verifier = HostVerifier {
                platform: Arc::default(),
                pin: Some(pin.clone()),
                observed: Arc::default(),
            };
            if rekey {
                assert!(verifier.check_server_key(&presented(&expected)).await?);
            }
            assert!(!verifier.check_server_key(&changed).await?);
        }
        Ok(())
    }

    struct Server(Arc<AtomicBool>);
    impl server::Handler for Server {
        type Error = russh::Error;
        async fn auth_none(&mut self, _: &str) -> Result<server::Auth, Self::Error> {
            self.0.store(true, Ordering::SeqCst);
            Ok(server::Auth::reject())
        }
        async fn auth_password(&mut self, _: &str, _: &str) -> Result<server::Auth, Self::Error> {
            self.0.store(true, Ordering::SeqCst);
            Ok(server::Auth::reject())
        }
    }

    #[tokio::test]
    async fn one_key_exchange_returns_the_pin_and_only_a_platform_hint() -> anyhow::Result<()> {
        let _ports = crate::listener::TEST_PORTS.lock().await;
        for (version, expected) in [
            ("SSH-2.0-OpenSSH_for_Windows_9.5", Some(Os::Windows)),
            ("SSH-2.0-OpenSSH_9.6p1 Ubuntu", Some(Os::Linux)),
            ("SSH-2.0-OpenSSH_9.2p1 Debian", Some(Os::Linux)),
            ("SSH-2.0-Other Ubuntu", None),
            ("SSH-2.0-OpenSSH_9.2p1", None),
        ] {
            let mut config = server::Config::default();
            config.server_id = russh::SshId::Standard(version.into());
            let key = host_key()?;
            let expected_key = key.public_key().to_openssh()?;
            config.keys.push(key);
            let auth = Arc::new(AtomicBool::new(false));
            let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await?;
            let SocketAddr::V4(addr) = listener.local_addr()? else {
                unreachable!()
            };
            let accept = async {
                let (stream, _) = listener.accept().await?;
                server::run_stream(Arc::new(config), stream, Server(auth.clone())).await
            };
            let (session, result) = timeout(Duration::from_secs(4), async {
                tokio::join!(accept, discover(addr))
            })
            .await?;
            let session = session?;
            let _ = session
                .handle()
                .disconnect(
                    russh::Disconnect::ByApplication,
                    String::new(),
                    String::new(),
                )
                .await;
            let _ = timeout(Duration::from_secs(2), session).await?;
            assert_eq!(result, Ok((expected_key, expected)));
            assert!(!auth.load(Ordering::SeqCst));
        }
        Ok(())
    }
}
