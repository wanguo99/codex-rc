//! Only the release API and direct attachment routes can initiate requests.
//! CDN URLs are single-use redirects from those routes, bound to the numeric
//! repository id and the original attachment filename.
use super::{ARCHIVE, MANIFEST, SIGNATURE, manifest};
use anyhow::{Context, Result, ensure};
use serde::Deserialize;
use uuid::Uuid;

const REPO: &str = "wanguo99/codex-rc";
const API: &str = "/repos/wanguo99/codex-rc";
const WEB: &str = "/wanguo99/codex-rc/releases";

#[derive(Clone, Copy, PartialEq, Eq)]
enum Site {
    Api,
    Web,
    Assets,
    Objects,
}

pub(super) struct Request {
    site: Site,
    path: String,
    binary: bool,
}

impl Request {
    pub(super) fn repository() -> Self {
        Self {
            site: Site::Api,
            path: API.into(),
            binary: false,
        }
    }

    pub(super) fn tag(version: &str) -> Self {
        Self {
            site: Site::Api,
            path: format!("{API}/releases/tags/v{version}"),
            binary: false,
        }
    }

    pub(super) fn file(version: &str, asset: &Asset, api: bool) -> Self {
        let (site, path) = if api {
            (Site::Api, format!("{API}/releases/assets/{}", asset.id))
        } else {
            (
                Site::Web,
                format!("{WEB}/download/v{version}/{}", asset.name),
            )
        };
        Self {
            site,
            path,
            binary: true,
        }
    }

    pub(super) fn host(&self) -> &'static str {
        match self.site {
            Site::Api => "api.github.com",
            Site::Web => "github.com",
            Site::Assets => "release-assets.githubusercontent.com",
            Site::Objects => "objects.githubusercontent.com",
        }
    }

    pub(super) fn wire(&self) -> String {
        let accept = if self.binary {
            "application/octet-stream"
        } else {
            "application/vnd.github+json"
        };
        format!(
            "GET {} HTTP/1.1\r\nHost: {}\r\nUser-Agent: codex-rc-update\r\nAccept: {accept}\r\nAccept-Encoding: identity\r\nConnection: close\r\n\r\n",
            self.path,
            self.host()
        )
    }
}

#[derive(Deserialize)]
struct Repository {
    id: u64,
    full_name: String,
}

pub(super) fn repository_id(raw: &[u8]) -> Result<u64> {
    ensure!(
        raw.trim_ascii_start().starts_with(b"{"),
        "Expected repository object"
    );
    let repo: Repository = serde_json::from_slice(raw)
        .ok()
        .context("Invalid repository")?;
    ensure!(
        repo.id != 0 && repo.full_name == REPO,
        "Unexpected repository"
    );
    Ok(repo.id)
}

#[derive(Deserialize)]
pub(super) struct Asset {
    name: String,
    id: u64,
    pub size: u64,
    state: String,
    url: String,
    browser_download_url: String,
    digest: Option<String>,
}

impl Asset {
    pub(super) fn verify_hash(&self, sha: &str) -> Result<()> {
        if let Some(d) = &self.digest {
            ensure!(
                d.strip_prefix("sha256:") == Some(sha),
                "Different API attachment digest"
            );
        }
        Ok(())
    }
}

pub(super) struct Catalog {
    pub manifest: Asset,
    pub signature: Asset,
    pub archive: Asset,
}

pub(super) fn catalog(raw: &[u8], version: &str) -> Result<Catalog> {
    #[derive(Deserialize)]
    struct Tag {
        tag_name: String,
        draft: bool,
        prerelease: bool,
        html_url: String,
        assets: [Asset; 3],
    }
    ensure!(
        raw.trim_ascii_start().starts_with(b"{"),
        "Expected release object"
    );
    let tag: Tag = serde_json::from_slice(raw)
        .ok()
        .context("Invalid release metadata")?;
    ensure!(
        !tag.draft
            && tag.tag_name == format!("v{version}")
            && tag.prerelease == version.contains("-rc")
            && tag.html_url == format!("https://github.com{WEB}/tag/v{version}"),
        "Unexpected release"
    );
    let mut assets = tag.assets;
    for (i, asset) in assets.iter().enumerate() {
        ensure!(
            asset.id > 0
                && asset.state == "uploaded"
                && asset.size > 0
                && !assets[..i].iter().any(|a| a.id == asset.id)
                && asset.url == format!("https://api.github.com{API}/releases/assets/{}", asset.id)
                && asset.browser_download_url
                    == format!("https://github.com{WEB}/download/v{version}/{}", asset.name),
            "Unexpected attachment"
        );
    }
    assets.sort_by(|a, b| a.name.cmp(&b.name));
    let [manifest, signature, archive] = assets;
    ensure!(
        manifest.name == MANIFEST
            && manifest.size <= manifest::SMALL
            && signature.name == SIGNATURE
            && signature.size == 64
            && archive.name == ARCHIVE
            && archive.size <= manifest::LIMIT,
        "Unexpected attachment set"
    );
    Ok(Catalog {
        manifest,
        signature,
        archive,
    })
}

// Decode only for validation. Forward the original signed request target
// unchanged. Never expose it in an error, log, progress update or cache.
fn decode(s: &str) -> Result<Vec<u8>> {
    let mut result = Vec::new();
    let mut bytes = s.bytes();
    while let Some(c) = bytes.next() {
        let b = match c {
            b'%' => {
                let mut digit = || {
                    bytes
                        .next()
                        .and_then(|b| (b as char).to_digit(16))
                        .context("Invalid CDN escape")
                };
                (digit()? * 16 + digit()?) as u8
            }
            b'+' => b' ',
            _ => c,
        };
        ensure!(!b.is_ascii_control() && b != b'\\', "Unsafe CDN query");
        result.push(b);
    }
    Ok(result)
}

pub(super) fn redirect(location: &str, asset: &Asset) -> Result<(Request, u64)> {
    ensure!(
        location.len() <= 8192
            && location.bytes().all(|c| c.is_ascii_graphic())
            && !location.contains(['#', '\\']),
        "Invalid CDN address"
    );
    let (authority, target) = location
        .strip_prefix("https://")
        .and_then(|s| s.split_once('/'))
        .context("Expected HTTPS asset redirect")?;
    let site = match authority {
        "release-assets.githubusercontent.com" => Site::Assets,
        "objects.githubusercontent.com" => Site::Objects,
        _ => anyhow::bail!("Unexpected asset authority"),
    };
    let (path, query) = target.split_once('?').context("Missing CDN query")?;
    let mut parts = path.split('/');
    let route = parts.next();
    let id = parts.next().context("Missing CDN repository")?;
    let repo: u64 = id.parse().ok().context("Invalid CDN repository")?;
    let object = parts.next().context("Missing CDN object")?;
    let uuid = Uuid::parse_str(object).ok().context("Invalid CDN object")?;
    ensure!(
        matches!(
            route,
            Some("github-production-release-asset" | "github-production-release-asset-2e65be")
        ) && repo != 0
            && repo.to_string() == id
            && uuid.to_string() == object
            && !uuid.is_nil()
            && parts.next().is_none(),
        "Invalid CDN asset path"
    );
    let mut fields = std::collections::BTreeSet::new();
    let mut disposition = false;
    let mut signature = false;
    for pair in query.split('&') {
        let (key, value) = pair.split_once('=').context("Malformed CDN query")?;
        ensure!(
            !key.is_empty()
                && fields.insert(key)
                && key
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_'),
            "Invalid CDN parameter"
        );
        let value = decode(value)?;
        match key {
            "rscd" | "response-content-disposition" => {
                ensure!(
                    value == format!("attachment; filename={}", asset.name).as_bytes()
                        || value == format!("attachment; filename=\"{}\"", asset.name).as_bytes(),
                    "Different CDN attachment"
                );
                disposition = true;
            }
            "repo_id" => ensure!(value == id.as_bytes(), "Conflicting CDN repository"),
            "sig" | "X-Amz-Signature" => {
                ensure!(!signature && !value.is_empty(), "Invalid CDN token");
                signature = true;
            }
            _ => {}
        }
    }
    ensure!(signature && disposition, "Incomplete CDN binding");
    Ok((
        Request {
            site,
            path: format!("/{target}"),
            binary: true,
        },
        repo,
    ))
}
