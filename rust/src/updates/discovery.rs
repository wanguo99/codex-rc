//! Read-only GitHub release metadata. No jobs, installer or signing keys.
//!
//! The worker may call discover directly, or use schedule::Schedule to
//! reserve a check and reject late replies. Only publish the returned cache
//! after rechecking the policy. A candidate never authorizes an installation.
mod atom;
pub(super) mod https;
pub(super) mod schedule;

use super::Channel;
use https::{Endpoint, Reply};
use serde::{Deserialize, Serialize};
use std::{collections::BTreeMap, time::Duration};
use tokio::time::timeout;

const TAG_PREFIX: &str = "https://github.com/wanguo99/codex-rc/releases/tag/v";
const MAX_PAGES: u8 = 5;
const PER_PAGE: usize = 30;
const MAX_TAGS: usize = 256;
const ASSETS: [&str; 3] = [
    "codex-rc-rust-linux-amd64.json",
    "codex-rc-rust-linux-amd64.json.sig",
    "codex-rc-rust-linux-amd64.tar.gz",
];

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Failure {
    Unavailable,
    Invalid,
    RateLimited {
        retry_after: Option<u64>,
        reset: Option<u64>,
    },
}

/// Exact release_version ordering, including bare "-rc" == "-rc.0".
pub(super) type Version = ([u32; 3], bool, u32);

pub(super) fn release_version(tag: &str) -> Option<Version> {
    fn digits(s: &str, limit: usize) -> Option<u32> {
        if s.len() > limit || !s.bytes().all(|b| b.is_ascii_digit()) {
            return None;
        }
        s.parse().ok()
    }
    let (base, stable, rc) = match tag.split_once("-rc") {
        None => (tag, true, 0),
        Some((base, "")) => (base, false, 0),
        Some((base, n)) => (base, false, digits(n.strip_prefix('.')?, 6)?),
    };
    let mut pieces = base.split('.');
    let mut numbers = [0; 3];
    for n in &mut numbers {
        let part = pieces.next()?;
        if part.len() > 1 && part.starts_with('0') {
            return None;
        }
        *n = digits(part, 7)?;
    }
    pieces.next().is_none().then_some((numbers, stable, rc))
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Candidate {
    pub(super) version: String,
    preview: bool,
    /// None for Atom. Even Some(true) describes only the names in the listing.
    pub(super) assets: Option<bool>,
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Page {
    number: u8, // zero is reserved for Atom
    etag: Option<String>,
    items: Vec<Candidate>,
    more: bool,
}

impl Page {
    // Never send unvalidated cache bytes as headers or reuse another page's rows.
    fn validator(&self, number: u8) -> Option<&str> {
        let atom = number == 0;
        let etag = self.etag.as_deref()?;
        let max_items = if atom { MAX_TAGS } else { PER_PAGE };
        if self.number != number
            || !https::valid_etag(etag)
            || (atom && (self.items.is_empty() || self.more))
            || self.items.len() > max_items
            || self.items.iter().any(|row| {
                row.assets.is_none() != atom
                    || release_version(&row.version).is_none()
                    || (row.version.contains("-rc") && !row.preview)
                    || (atom && row.preview != row.version.contains("-rc"))
            })
        {
            return None;
        }
        Some(etag)
    }
}

/// Validators belong to unfiltered representations, never to a chosen channel.
#[derive(Clone, Debug, Default, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Cache {
    atom: Option<Page>,
    pages: Vec<Page>,
}

#[derive(Debug)]
pub(super) struct Discovery {
    /// Strictly newer candidates, highest version first.
    pub(super) candidates: Vec<Candidate>,
    pub(super) cache: Cache,
}

impl Discovery {
    pub(super) fn latest(&self) -> Option<&str> {
        self.candidates.first().map(|row| row.version.as_str())
    }
}

#[derive(Deserialize)]
struct Asset {
    name: String,
}

#[derive(Deserialize)]
struct Release {
    tag_name: serde_json::Value,
    draft: bool,
    prerelease: bool,
    #[serde(default)]
    assets: Vec<Asset>,
}

fn api_rows(body: &[u8]) -> Result<(Vec<Candidate>, bool), Failure> {
    let rows: Vec<Release> = serde_json::from_slice(body).map_err(|_| Failure::Invalid)?;
    if rows.len() > PER_PAGE {
        return Err(Failure::Invalid);
    }
    let more = rows.len() == PER_PAGE;
    let items = rows
        .into_iter()
        .filter(|row| !row.draft)
        .filter_map(|row| {
            let tag = row.tag_name.as_str()?.strip_prefix('v')?;
            let (_, stable, _) = release_version(tag)?;
            Some(Candidate {
                version: tag.to_owned(),
                preview: row.prerelease || !stable,
                assets: Some(
                    row.assets.len() == ASSETS.len()
                        && ASSETS
                            .iter()
                            .all(|name| row.assets.iter().any(|asset| asset.name == *name)),
                ),
            })
        })
        .collect();
    Ok((items, more))
}

trait Source {
    async fn fetch(&self, endpoint: Endpoint, etag: Option<&str>) -> Result<Reply, Failure>;
}

struct GitHub;

impl Source for GitHub {
    async fn fetch(&self, endpoint: Endpoint, etag: Option<&str>) -> Result<Reply, Failure> {
        https::fetch(endpoint, etag).await
    }
}

async fn page(source: &impl Source, number: u8, old: Option<&Page>) -> Result<Page, Failure> {
    let endpoint = if number == 0 {
        Endpoint::Atom
    } else {
        Endpoint::Page(number)
    };
    let validator = old.and_then(|p| p.validator(number));
    let (body, etag) = match source.fetch(endpoint, validator).await? {
        Reply::NotModified if validator.is_some() => return old.cloned().ok_or(Failure::Invalid),
        Reply::Data { body, etag } if body.len() <= https::MAX_BODY => (body, etag),
        _ => return Err(Failure::Invalid),
    };
    let (items, more) = if number == 0 {
        (atom::parse(&body)?, false)
    } else {
        api_rows(&body)?
    };
    Ok(Page {
        number,
        etag: etag.filter(|value| https::valid_etag(value)),
        items,
        more,
    })
}

fn ordered<'a>(
    rows: impl IntoIterator<Item = &'a Candidate>,
    channel: Channel,
) -> BTreeMap<Version, Candidate> {
    let mut ranked: BTreeMap<Version, Candidate> = BTreeMap::new();
    for row in rows {
        if (matches!(channel, Channel::Preview) || !row.preview)
            && let Some(version) = release_version(&row.version)
        {
            // Distinct textual rc suffixes can have the same numeric rank.
            // Prefer the shortest one regardless of pagination order.
            if ranked
                .get(&version)
                .is_none_or(|old| row.version.len() < old.version.len())
            {
                ranked.insert(version, row.clone());
            }
        }
    }
    ranked
}

fn newer(rows: BTreeMap<Version, Candidate>, current: Version) -> Vec<Candidate> {
    rows.into_iter()
        .rev()
        .take_while(|(version, _)| *version > current)
        .map(|(_, row)| row)
        .collect()
}

async fn from_atom(
    source: &impl Source,
    cache: &Cache,
    channel: Channel,
    current: Version,
) -> Result<Discovery, Failure> {
    let feed = page(source, 0, cache.atom.as_ref()).await?;
    let rows = ordered(&feed.items, channel);
    if matches!(channel, Channel::Stable) && rows.is_empty() {
        return Err(Failure::Invalid);
    }
    let mut candidates = newer(rows, current);
    if matches!(channel, Channel::Stable)
        && let Some(row) = candidates.first()
    {
        // Atom lacks the prerelease bit. Even after 304, check the exact
        // redirect for the highest new plain tag. Never visit Location.
        let expected = format!("{TAG_PREFIX}{}", row.version);
        match source.fetch(Endpoint::Latest, None).await? {
            Reply::Location(actual) if actual == expected => candidates.truncate(1),
            _ => return Err(Failure::Invalid),
        }
    }
    Ok(Discovery {
        candidates,
        cache: Cache {
            atom: Some(feed),
            pages: cache.pages.clone(),
        },
    })
}

async fn from_api(
    source: &impl Source,
    cache: &Cache,
    channel: Channel,
    current: Version,
) -> Result<Discovery, Failure> {
    let mut pages = Vec::new();
    for number in 1..=MAX_PAGES {
        let old = cache.pages.get(usize::from(number - 1));
        let result = page(source, number, old).await?;
        let more = result.more;
        pages.push(result);
        if !more {
            break;
        }
    }
    // Publish pages as a unit. An error half way through must not replace
    // any validators. A shorter listing drops all stale trailing pages.
    let rows = ordered(pages.iter().flat_map(|p| &p.items), channel);
    Ok(Discovery {
        candidates: newer(rows, current),
        cache: Cache {
            atom: cache.atom.clone(),
            pages,
        },
    })
}

async fn discover_with(
    source: &impl Source,
    channel: Channel,
    current: &str,
    cache: &Cache,
) -> Result<Discovery, Failure> {
    let version = release_version(current).ok_or(Failure::Invalid)?;
    let lookup = async {
        let atom = from_atom(source, cache, channel, version);
        match timeout(Duration::from_secs(4), atom).await {
            Ok(Ok(found)) => Ok(found),
            Ok(Err(limit @ Failure::RateLimited { .. })) => Err(limit),
            _ => from_api(source, cache, channel, version).await,
        }
    };
    timeout(Duration::from_secs(20), lookup)
        .await
        .map_err(|_| Failure::Unavailable)?
}

pub(super) async fn discover(
    channel: Channel,
    current: &str,
    cache: &Cache,
) -> Result<Discovery, Failure> {
    discover_with(&GitHub, channel, current, cache).await
}

#[cfg(test)]
mod tests;
