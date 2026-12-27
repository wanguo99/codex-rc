//! Explicit environment mapping. Never mutate the process environment while
//! resolving a profile, including on error. Environment paths use the caller's cwd.
use super::{Settings, resolve};
use anyhow::{Context, Result, bail, ensure};
use serde::Serialize;
use std::{env, path::Path, str::FromStr};

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct MessageLimits {
    pub message_chars: usize,
    pub image_count: usize,
    pub image_source_bytes: usize,
    pub file_count: usize,
    pub text_file_bytes: usize,
    pub project_file_bytes: usize,
}

fn value(key: &str) -> Result<Option<String>> {
    let Some(value) = env::var_os(key) else {
        return Ok(None);
    };
    let text = value
        .into_string()
        .map_err(|_| anyhow::anyhow!("Invalid setting {key}"))?;
    ensure!(!text.contains(['\0', '\r', '\n']), "Invalid setting {key}");
    Ok(Some(text))
}

fn setting<T: FromStr>(key: &str, profile: Option<T>) -> Result<Option<T>> {
    match value(key)? {
        None => Ok(profile),
        Some(raw) => Ok(Some(
            raw.trim()
                .parse()
                .ok()
                .with_context(|| format!("Invalid setting {key}"))?,
        )),
    }
}

fn list<T: FromStr>(key: &str, profile: Vec<T>) -> Result<Vec<T>> {
    let Some(raw) = value(key)? else {
        return Ok(profile);
    };
    raw.split(',')
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .map(|v| {
            v.parse()
                .ok()
                .with_context(|| format!("Invalid setting {key}"))
        })
        .collect()
}

fn flag(key: &str, profile: bool) -> Result<bool> {
    match value(key)?.as_deref() {
        None => Ok(profile),
        Some("0") => Ok(false),
        Some("1") => Ok(true),
        _ => bail!("Expected 0 or 1 for {key}"),
    }
}

pub(super) fn validate_environment() -> Result<()> {
    ensure!(
        value("CODEX_RC_MODE")?.is_none_or(|mode| mode == "central"),
        "Unsupported deployment mode"
    );
    for key in [
        "CODEX_RC_LOCAL_SOCKET",
        "CODEX_RC_SOCKET",
        "CODEX_RC_CONFIG_DIR",
        "CODEX_RC_AUTH_MODE",
        "CODEX_RC_LOCAL_ENABLED",
        "CODEX_RC_LOCAL_OWNER_USER_ID",
        "CODEX_RC_LOCAL_TARGET_SOCKET",
        "CODEX_RC_LOCAL_LEGACY_DB",
        "CODEX_RC_LOCAL_TARGET_ALLOWLIST",
    ] {
        ensure!(env::var_os(key).is_none(), "Unset retired setting {key}");
    }
    Ok(())
}

impl Settings {
    pub(super) fn apply(&mut self, cwd: &Path, dir: &Path) -> Result<()> {
        ensure!(
            self.mode.as_deref().is_none_or(|v| v == "central"),
            "Unsupported deployment mode"
        );
        if let Some(path) = value("CODEX_RC_CENTRAL_DIR")? {
            ensure!(
                resolve(cwd, path.into())? == dir,
                "CODEX_RC_CENTRAL_DIR must agree with the explicit Rust data directory"
            );
        }
        for (key, field) in [
            ("CODEX_RC_TLS_CERT", &mut self.tls_cert),
            ("CODEX_RC_TLS_KEY", &mut self.tls_key),
            ("CODEX_RC_SSH_KNOWN_HOSTS", &mut self.ssh_known_hosts),
            (
                "CODEX_RC_WINDOWS_SSH_KNOWN_HOSTS",
                &mut self.windows_ssh_known_hosts,
            ),
            (
                "CODEX_RC_MACOS_SSH_KNOWN_HOSTS",
                &mut self.macos_ssh_known_hosts,
            ),
        ] {
            if let Some(path) = field.as_ref() {
                super::valid_path(path)?;
            }
            if let Some(path) = value(key)? {
                *field = Some(resolve(cwd, path.into())?);
            }
        }
        ensure!(
            self.port.is_none_or(|p| p >= 1024) && self.remember_days.is_none_or(|d| d <= 30),
            "Invalid profile bounds"
        );
        self.port = setting("CODEX_RC_PORT", self.port)?;
        self.remember_days = setting("CODEX_RC_REMEMBER_DAYS", self.remember_days)?;
        self.lan_host = setting("CODEX_RC_LAN_HOST", self.lan_host)?;
        if let Some(origins) = &self.origins {
            ensure!(
                origins
                    .iter()
                    .all(|v| !v.trim().is_empty() && !v.contains([',', '\0', '\n', '\r'])),
                "Invalid origin list"
            );
        }
        if env::var_os("CODEX_RC_ORIGINS").is_some() {
            self.origins = Some(list("CODEX_RC_ORIGINS", vec![])?);
        }
        self.ssh_direct_only = flag("CODEX_RC_SSH_DIRECT_ONLY", self.ssh_direct_only)?;
        self.ssh_terminal_enabled =
            flag("CODEX_RC_SSH_TERMINAL_ENABLED", self.ssh_terminal_enabled)?;
        self.ssh_first_use_networks = list(
            "CODEX_RC_SSH_FIRST_USE_NETWORKS",
            std::mem::take(&mut self.ssh_first_use_networks),
        )?;
        self.ssh_auto_first_use_networks = list(
            "CODEX_RC_SSH_AUTO_FIRST_USE_NETWORKS",
            std::mem::take(&mut self.ssh_auto_first_use_networks),
        )?;
        self.self_ssh_owner_user_id = setting(
            "CODEX_RC_SELF_SSH_OWNER_USER_ID",
            self.self_ssh_owner_user_id,
        )?;
        self.self_ssh_socket = setting("CODEX_RC_SELF_SSH_SOCKET", self.self_ssh_socket.take())?;
        self.self_ssh_endpoint =
            setting("CODEX_RC_SELF_SSH_ENDPOINT", self.self_ssh_endpoint.take())?;
        ensure!(
            !flag("CODEX_RC_PUBLIC_REGISTRATION", self.public_registration)?,
            "Public registration is unavailable"
        );
        self.initial_password_policy = setting(
            "CODEX_RC_INITIAL_PASSWORD_POLICY",
            self.initial_password_policy.take(),
        )?;
        ensure!(
            self.initial_password_policy
                .as_deref()
                .is_none_or(|v| v == "manual"),
            "Unsupported initial password policy"
        );
        ensure!(
            self.hsts_seconds.unwrap_or_default() <= 63_072_000,
            "Invalid HSTS duration"
        );
        self.hsts_seconds = setting("CODEX_RC_HSTS_SECONDS", self.hsts_seconds)?;
        ensure!(
            self.hsts_seconds.unwrap_or_default() <= 63_072_000,
            "Invalid HSTS duration"
        );
        Ok(())
    }

    pub(super) fn message_limits(&self) -> Result<MessageLimits> {
        fn bound(key: &str, raw: Option<usize>, max: usize) -> Result<usize> {
            let n = setting(key, raw)?.unwrap_or(max);
            ensure!(
                raw.is_none_or(|v| (1..=max).contains(&v)) && (1..=max).contains(&n),
                "Invalid limit {key}"
            );
            Ok(n)
        }
        Ok(MessageLimits {
            message_chars: bound("CODEX_RC_MAX_MESSAGE_CHARS", self.max_message_chars, 64000)?,
            image_count: bound("CODEX_RC_MAX_IMAGE_COUNT", self.max_image_count, 10)?,
            image_source_bytes: bound(
                "CODEX_RC_MAX_IMAGE_SOURCE_BYTES",
                self.max_image_source_bytes,
                20_000_000,
            )?,
            file_count: bound("CODEX_RC_MAX_FILE_COUNT", self.max_file_count, 10)?,
            text_file_bytes: bound(
                "CODEX_RC_MAX_TEXT_FILE_BYTES",
                self.max_text_file_bytes,
                1024 * 1024,
            )?,
            project_file_bytes: bound(
                "CODEX_RC_MAX_PROJECT_FILE_BYTES",
                self.max_project_file_bytes,
                1024 * 1024 * 1024,
            )?,
        })
    }
}
