//! Blocking format-2 verification for the update worker. The caller owns the
//! job, lock, current package report and authenticated policy. Recheck all four
//! at the handoff. Nothing in this module installs or starts a service.
use anyhow::Result;
use serde_json::Value;
use std::path::Path;

#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum Source {
    Local,
    Github,
}

/// The trusted key comes from the enrolled publisher or GitHub policy, never
/// from the inbox. Current is the running program's web::package_info().
pub(super) struct Expected<'a> {
    pub commit: &'a str,
    pub channel: &'a str,
    pub current: &'a Value,
    pub key: [u8; 32],
    pub source: Source,
}

#[derive(Debug, PartialEq, Eq)]
pub(super) struct Offer {
    pub version: String,
    pub commit: String,
    pub size: u64,
    pub manifest_hash: String,
    pub binary: String,
    pub previous_binary: String,
}

#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
mod archive;
#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
mod linux;
#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
pub(super) mod manifest;
#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
mod process;
#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
pub(super) use linux::Prepared;
#[cfg(not(all(target_os = "linux", target_arch = "x86_64")))]
pub(super) enum Prepared {}

#[cfg(not(all(target_os = "linux", target_arch = "x86_64")))]
impl Prepared {
    pub fn offer(&self) -> &Offer {
        match *self {}
    }

    pub fn path(&self) -> &Path {
        match *self {}
    }

    pub fn recheck(&self) -> Result<&Path> {
        anyhow::bail!("Expected Linux amd64")
    }

    pub fn open_verified(&self) -> Result<std::fs::File> {
        anyhow::bail!("Expected Linux amd64")
    }
}

/// Verify the signed offer, archive digest and predecessor without expanding
/// the archive, executing a candidate or writing to the installation.
pub(super) fn inspect(root: &Path, inbox: &Path, expected: &Expected<'_>) -> Result<Offer> {
    #[cfg(all(target_os = "linux", target_arch = "x86_64"))]
    {
        linux::inspect(root, inbox, expected)
    }
    #[cfg(not(all(target_os = "linux", target_arch = "x86_64")))]
    {
        let _ = (root, inbox, expected);
        anyhow::bail!("Expected Linux amd64")
    }
}

/// Require both the approved target (local commit or GitHub version) and the
/// exact hash returned by inspect. Keep Prepared alive through the handoff.
pub(super) fn prepare(
    root: &Path,
    inbox: &Path,
    expected: &Expected<'_>,
    target: &str,
    manifest_hash: &str,
) -> Result<Prepared> {
    #[cfg(all(target_os = "linux", target_arch = "x86_64"))]
    {
        linux::prepare(root, inbox, expected, target, manifest_hash)
    }
    #[cfg(not(all(target_os = "linux", target_arch = "x86_64")))]
    {
        let _ = (root, inbox, expected, target, manifest_hash);
        anyhow::bail!("Expected Linux amd64")
    }
}

#[cfg(all(test, target_os = "linux", target_arch = "x86_64"))]
mod tests;
