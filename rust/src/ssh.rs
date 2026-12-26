//! SSH client channels. No PTY, local App Server socket, forwarding listener or free-form commands.
use crate::{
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
    net::SocketAddrV4,
    sync::{Arc, OnceLock},
    time::Duration,
};
use tokio::time::timeout;
use tokio_tungstenite::{
    WebSocketStream, client_async_with_config, tungstenite::protocol::WebSocketConfig,
};
use zeroize::Zeroizing;

pub const LINK: Fault = Fault(
    StatusCode::BAD_GATEWAY,
    "ssh_unavailable",
    "SSH 连接不可用。",
);
pub const HOST: Fault = Fault(
    StatusCode::FORBIDDEN,
    "ssh_host_changed",
    "SSH 主机公钥与可信配置不符。",
);
pub const CREDENTIAL: Fault = Fault(
    StatusCode::FORBIDDEN,
    "ssh_auth_failed",
    "SSH 认证失败，请检查账号和凭据。",
);
pub const CHANNEL: Fault = Fault(
    StatusCode::BAD_GATEWAY,
    "ssh_socket_unavailable",
    "共享 Codex 控制通道不可用，请核对 CLI 路径和后台状态。",
);
pub const START: Fault = Fault(
    StatusCode::BAD_GATEWAY,
    "ssh_daemon_start_failed",
    "共享后台启动未确认，请在目标机核对。",
);
pub const SFTP: Fault = Fault(
    StatusCode::BAD_GATEWAY,
    "ssh_sftp_unavailable",
    "此账号的 SFTP 目录不可用。",
);
const WAIT: Duration = Duration::from_secs(5);

pub enum Credential {
    Password(Zeroizing<String>),
    Key(Zeroizing<String>, Option<Zeroizing<String>>),
}

struct HostVerifier {
    pin: Option<String>,
    observed: Arc<OnceLock<String>>,
}
impl client::Handler for HostVerifier {
    type Error = russh::Error;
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

async fn connect(addr: SocketAddrV4, pin: Option<String>) -> Api<(Handle, String)> {
    let mut config = client::Config::default();
    config.preferred.key = Cow::Owned(vec![Algorithm::Ed25519]);
    config.keepalive_interval = Some(Duration::from_secs(15));
    config.keepalive_max = 3;
    let observed = Arc::new(OnceLock::new());
    let verifier = HostVerifier {
        pin: pin.clone(),
        observed: observed.clone(),
    };
    let session = timeout(WAIT, client::connect(Arc::new(config), addr, verifier))
        .await
        .map_err(|_| LINK)?
        .map_err(|_| {
            if observed.get().is_some() && pin.as_ref() != observed.get() {
                HOST
            } else {
                LINK
            }
        })?;
    let key = observed.get().ok_or(HOST)?.clone();
    if pin.is_some_and(|p| p != key) {
        return Err(HOST);
    }
    Ok((session, key))
}

/// KEX only. This handle is destroyed before any credential can be submitted.
pub async fn discover(addr: SocketAddrV4) -> Api<String> {
    let (_handle, key) = connect(addr, None).await?;
    Ok(key)
}

pub struct Ssh {
    handle: Handle,
}
impl Ssh {
    pub async fn authenticate(binding: &Binding, secret: &Credential) -> Api<Self> {
        let (mut handle, _) = connect(binding.addr, Some(binding.pin.key.clone())).await?;
        let name = binding.login.clone();
        let outcome = match secret {
            Credential::Password(password) => {
                timeout(
                    WAIT,
                    handle.authenticate_password(name, password.to_string()),
                )
                .await
            }
            Credential::Key(pem, passphrase) => {
                let pem = pem.clone();
                let passphrase = passphrase.clone();
                let key = tokio::task::spawn_blocking(move || {
                    keys::decode_secret_key(&pem, passphrase.as_ref().map(|v| v.as_str()))
                })
                .await
                .map_err(|_| CREDENTIAL)?
                .map_err(|_| CREDENTIAL)?;
                if key.algorithm() != Algorithm::Ed25519 {
                    return Err(CREDENTIAL);
                }
                timeout(
                    WAIT,
                    handle.authenticate_publickey(
                        name,
                        PrivateKeyWithHashAlg::new(Arc::new(key), None),
                    ),
                )
                .await
            }
        };
        if !outcome
            .map_err(|_| LINK)?
            .map_err(|_| CREDENTIAL)?
            .success()
        {
            return Err(CREDENTIAL);
        }
        Ok(Self { handle })
    }

    async fn fixed(&self, command: Fixed, os: Os) -> Api<Vec<u8>> {
        let timeout_secs = if matches!(command, Fixed::Start) {
            10
        } else {
            5
        };
        let cmd = command.text(os)?;
        timeout(Duration::from_secs(timeout_secs), async {
            let mut channel = self
                .handle
                .channel_open_session()
                .await
                .map_err(|_| CHANNEL)?;
            channel.exec(true, cmd).await.map_err(|_| CHANNEL)?;
            let mut output = Vec::new();
            let mut count = 0;
            let mut success = false;
            while let Some(msg) = channel.wait().await {
                match msg {
                    ChannelMsg::Data { data } => {
                        count += data.len();
                        if count <= 4096 {
                            output.extend_from_slice(&data)
                        }
                    }
                    ChannelMsg::ExtendedData { data, .. } => count += data.len(),
                    ChannelMsg::ExitStatus { exit_status: 0 } => success = true,
                    ChannelMsg::ExitStatus { .. }
                    | ChannelMsg::ExitSignal { .. }
                    | ChannelMsg::Failure => return Err(CHANNEL),
                    ChannelMsg::Close => break,
                    _ => {}
                }
                if count > 4096 {
                    return Err(CHANNEL);
                }
            }
            if !success {
                return Err(CHANNEL);
            }
            Ok(output)
        })
        .await
        .map_err(|_| CHANNEL)?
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
    async fn open(&self, binding: &Binding) -> Api<Ws> {
        let channel = if binding.pin.os == Os::Linux {
            self.handle
                .channel_open_direct_streamlocal(binding.socket.clone())
                .await
                .map_err(|_| CHANNEL)?
        } else {
            let mut ch = self
                .handle
                .channel_open_session()
                .await
                .map_err(|_| CHANNEL)?;
            ch.exec(true, Fixed::Proxy.text(binding.pin.os)?)
                .await
                .map_err(|_| CHANNEL)?;
            loop {
                match ch.wait().await {
                    Some(ChannelMsg::Success) => break,
                    Some(ChannelMsg::ExtendedData { .. }) => continue,
                    _ => return Err(CHANNEL),
                }
            }
            ch
        };
        let cfg = WebSocketConfig::default()
            .max_message_size(Some(32 * 1024 * 1024))
            .max_frame_size(Some(32 * 1024 * 1024));
        client_async_with_config("ws://localhost/", channel.into_stream(), Some(cfg))
            .await
            .map(|v| v.0)
            .map_err(|_| CHANNEL)
    }
    pub async fn websocket(&self, binding: &Binding) -> Api<Ws> {
        timeout(WAIT, self.open(binding))
            .await
            .map_err(|_| CHANNEL)?
    }

    pub async fn missing(&self, binding: &Binding) -> bool {
        let Ok(out) = self.fixed(Fixed::Probe, binding.pin.os).await else {
            return false;
        };
        match binding.pin.os {
            Os::Linux => {
                out == format!("{}\n", binding.socket).as_bytes()
                    && binding
                        .socket
                        .ends_with("/.codex/app-server-control/app-server-control.sock")
            }
            Os::Macos => out == b"missing\n",
            Os::Windows => out == b"missing\r\n" || out == b"missing\n",
        }
    }

    /// The caller must revalidate the account and claim the start before this.
    pub async fn start(&self, binding: &Binding) -> Api<Ws> {
        self.fixed(Fixed::Start, binding.pin.os)
            .await
            .map_err(|_| START)?;
        self.websocket(binding).await.map_err(|_| START)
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
