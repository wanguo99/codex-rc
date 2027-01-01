//! Signed GitHub attachments for the managed Linux amd64 worker.
//!
//! At discovery call check with the bare version, then pin manifest_hash and
//! size in the selected offer. At install pass the approved version and that
//! saved hash to fetch. Keep Inbox alive through release::prepare. The caller
//! owns enrollment, job/actor checks, locking and publication.
mod inbox;
mod routes;
mod wire;

use super::release::manifest;

use super::{
    discovery::release_version,
    release::{self, Expected, Offer, Source},
};
use crate::crypto::sha256;
use anyhow::{Context, Result, ensure};
use inbox::{Archive, Folder};
use routes::{Asset, Request};
use std::{path::Path, time::Duration};
use tokio::time::timeout;
use wire::{Body, Github, Incomplete, Reply, Transport};

const MANIFEST: &str = "codex-rc-rust-linux-amd64.json";
const SIGNATURE: &str = "codex-rc-rust-linux-amd64.json.sig";
const ARCHIVE: &str = "codex-rc-rust-linux-amd64.tar.gz";
const SUMS: &str = "SHA256SUMS";
const CHECK_LIMIT: Duration = Duration::from_secs(60);
const DOWNLOAD_LIMIT: Duration = Duration::from_secs(600);

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) struct Progress {
    pub downloaded_bytes: u64,
    pub total_bytes: u64,
}

pub(super) struct Inbox {
    folder: Folder,
    offer: Offer,
}

impl Inbox {
    pub fn path(&self) -> &Path {
        &self.folder.path
    }
    pub fn offer(&self) -> &Offer {
        &self.offer
    }
}

struct Session<'a, T> {
    conn: &'a mut T,
    version: &'a str,
    repo: Option<u64>,
    api: bool,
}

struct Signed {
    raw: Vec<u8>,
    signature: Vec<u8>,
    archive: Asset,
    digest: String,
    offer: Offer,
}

impl<'a, T: Transport> Session<'a, T> {
    fn new(conn: &'a mut T, version: &'a str, expected: &Expected<'_>) -> Result<Self> {
        let new = release_version(version).context("Invalid approved version")?;
        let old = expected.current["version"]
            .as_str()
            .and_then(release_version)
            .context("Invalid installed version")?;
        ensure!(
            expected.source == Source::Github
                && expected.key != [0; 32]
                && expected.current["updateKeySha256"] == manifest::pem_hash(&expected.key)
                && expected.current["commit"] == expected.commit
                && manifest::is_hex(expected.commit, 40)
                && new > old
                && (expected.channel == "preview" || expected.channel == "stable" && new.1),
            "Invalid GitHub release selection"
        );
        Ok(Self {
            conn,
            version,
            repo: None,
            api: false,
        })
    }

    async fn json(&mut self, req: Request) -> Result<Vec<u8>> {
        wire::request(self.conn, &req)
            .await?
            .body()?
            .bytes(4 * 1024 * 1024, false)
            .await
    }

    async fn attachment(&mut self, asset: &Asset) -> Result<Body<T::Socket>> {
        let req = Request::file(self.version, asset, self.api);
        match wire::request(self.conn, &req).await? {
            Reply::Body(body) => Ok(body),
            Reply::Redirect(location) => {
                let (cdn, id) = routes::redirect(&location, asset)?;
                if self.repo.is_none() {
                    let raw = self.json(Request::repository()).await?;
                    self.repo = Some(routes::repository_id(&raw)?);
                }
                ensure!(self.repo == Some(id), "CDN repository mismatch");
                wire::request(self.conn, &cdn).await?.body()
            }
        }
    }

    async fn small(&mut self, asset: &Asset) -> Result<Vec<u8>> {
        // One transition to the already validated ids, only for incomplete
        // transport before signature verification. Never mix partial bytes.
        loop {
            let result =
                async { self.attachment(asset).await?.bytes(asset.size, true).await }.await;
            match result {
                Err(e) if !self.api && e.is::<Incomplete>() => self.api = true,
                _ => {
                    let bytes = result?;
                    asset.verify_hash(&sha256(&bytes))?;
                    return Ok(bytes);
                }
            }
        }
    }

    async fn signed(&mut self, expected: &Expected<'_>, approved: Option<&str>) -> Result<Signed> {
        let bytes = self.json(Request::tag(self.version)).await?;
        let catalog = routes::catalog(&bytes, self.version)?;
        let raw = self.small(&catalog.manifest).await?;
        if let Some(hash) = approved {
            ensure!(hash == sha256(&raw), "Selected release changed");
        }
        let signature = self.small(&catalog.signature).await?;
        let m = manifest::Manifest::verify(&raw, &signature, expected)?;
        ensure!(
            m.version == self.version && m.size == catalog.archive.size,
            "Signed attachment mismatch"
        );
        catalog.archive.verify_hash(&m.sha256)?;
        let offer = m.offer(&raw);
        Ok(Signed {
            raw,
            signature,
            archive: catalog.archive,
            digest: m.sha256,
            offer,
        })
    }
}

/// Check the exact tag and its signed manifest without downloading the archive.
/// This preflight cannot authorize an installation or verify the old file.
pub(super) async fn check(version: &str, expected: &Expected<'_>) -> Result<Offer> {
    check_with(&mut Github, version, expected).await
}

async fn check_with(
    conn: &mut impl Transport,
    version: &str,
    expected: &Expected<'_>,
) -> Result<Offer> {
    let mut session = Session::new(conn, version, expected)?;
    let signed = timeout(CHECK_LIMIT, session.signed(expected, None)).await??;
    Ok(signed.offer)
}

/// The synchronous, fallible callback receives only successfully written
/// archive bytes. It may abort the attempt if the job has been cancelled.
/// Keep mailbox critical sections short. Do not hold one across this future.
pub(super) async fn fetch(
    root: &Path,
    version: &str,
    manifest_hash: &str,
    expected: &Expected<'_>,
    progress: impl FnMut(Progress) -> Result<()>,
) -> Result<Inbox> {
    fetch_with(
        &mut Github,
        root,
        version,
        manifest_hash,
        expected,
        progress,
    )
    .await
}

async fn fetch_with(
    conn: &mut impl Transport,
    root: &Path,
    version: &str,
    manifest_hash: &str,
    expected: &Expected<'_>,
    mut progress: impl FnMut(Progress) -> Result<()>,
) -> Result<Inbox> {
    ensure!(
        manifest::is_hex(manifest_hash, 64),
        "Missing approved release hash"
    );
    let mut session = Session::new(conn, version, expected)?;
    timeout(DOWNLOAD_LIMIT, async {
        let signed = timeout(CHECK_LIMIT, session.signed(expected, Some(manifest_hash))).await??;
        let mut folder = Folder::new(root)?;
        folder.save(MANIFEST, signed.raw).await?;
        folder.save(SIGNATURE, signed.signature).await?;
        let mut archive = Archive::new(folder.create(ARCHIVE)?, signed.offer.size, &mut progress);
        // After verification there is exactly one archive transfer. A partial
        // write, transport fault or integrity failure terminates the attempt.
        session
            .attachment(&signed.archive)
            .await?
            .stream(signed.offer.size, true, &mut archive)
            .await?;
        let complete = archive.finish(&signed.digest)?;
        folder
            .save(SUMS, format!("{}  {ARCHIVE}\n", signed.digest).into_bytes())
            .await?;

        // Reopen all four finished files through the same verifier used by
        // installation. Do not re-read the approval or key from the download.
        let root = root.to_owned();
        let current = expected.current.clone();
        let commit = expected.commit.to_owned();
        let channel = expected.channel.to_owned();
        let key = expected.key;
        // Keep the cleanup guard in the async task even during blocking I/O,
        // so cancelling the future immediately unlinks the partial inbox.
        folder.sync().await?;
        let path = folder.path.clone();
        let offer = tokio::task::spawn_blocking(move || {
            let expected = Expected {
                current: &current,
                commit: &commit,
                channel: &channel,
                key,
                source: Source::Github,
            };
            release::inspect(&root, &path, &expected)
        })
        .await??;
        ensure!(offer == signed.offer, "Downloaded release changed");
        folder.check()?;
        progress(complete)?;
        folder.check()?;
        Ok(Inbox { folder, offer })
    })
    .await?
}

#[cfg(test)]
mod tests;
