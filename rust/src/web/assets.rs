//! Only the public routes and bundled files served by the stock workbench.
use axum::{
    http::{HeaderMap, HeaderValue, Method, Uri, header},
    response::{IntoResponse, Response},
};
use rust_embed::RustEmbed;

mod probe;
pub(crate) use probe::probe_service;

use super::{INTERNAL, METHOD, MISSING};

#[derive(RustEmbed)]
#[folder = "../frontend/dist/"]
struct Frontend;

pub(crate) fn built() -> bool {
    Frontend::get("index.html").is_some_and(|index| !index.data.is_empty())
}

/// Compute exactly the sorted path, NUL, content-digest stream used by the
/// stock Web builder. All inputs are embedded in this executable.
fn asset_digest() -> anyhow::Result<(String, usize)> {
    use ring::digest::{Context, SHA256, digest};
    let mut result = Context::new(&SHA256);
    let mut files = Frontend::iter().collect::<Vec<_>>();
    files.sort_unstable();
    anyhow::ensure!(
        built() && files.iter().any(|f| f == "sw.js"),
        "Missing bundled Web application"
    );
    for file in &files {
        let bytes = Frontend::get(file).ok_or_else(|| anyhow::anyhow!("Missing embedded asset"))?;
        result.update(file.as_bytes());
        result.update(&[0]);
        result.update(digest(&SHA256, &bytes.data).as_ref());
    }
    Ok((crate::crypto::hex(result.finish().as_ref()), files.len()))
}

pub(crate) async fn package_info() -> anyhow::Result<serde_json::Value> {
    use crate::{crypto::sha256, store};
    use sqlx::Connection;
    let source = option_env!("CODEX_RC_RUST_COMMIT");
    let web = option_env!("CODEX_RC_WEB_COMMIT");
    let profile = option_env!("CODEX_RC_BUILD_PROFILE");
    let is_sha = |s: &str| {
        s.len() == 40
            && s.bytes()
                .all(|c| c.is_ascii_hexdigit() && !c.is_ascii_uppercase())
    };
    anyhow::ensure!(
        source.is_some_and(is_sha)
            && web.is_some_and(is_sha)
            && profile.is_some_and(|s| !s.is_empty()),
        "No embedded release manifest"
    );
    let (assets, count) = asset_digest()?;
    let manifest: serde_json::Value =
        serde_json::from_slice(include_bytes!("../../../frontend/package.json"))?;
    let web_version = manifest["version"]
        .as_str()
        .ok_or_else(|| anyhow::anyhow!("Missing Web version"))?;
    let example = include_bytes!("../../../examples/rust-rc.toml");
    let key = include_bytes!("../../../scripts/github-release.pub");
    let mut db = sqlx::SqliteConnection::connect("sqlite::memory:").await?;
    let sqlite: String = sqlx::query_scalar("SELECT sqlite_version()")
        .fetch_one(&mut db)
        .await?;
    db.close().await?;
    Ok(
        serde_json::json!({"version":env!("CARGO_PKG_VERSION"),"webVersion":web_version,"schemaVersion":store::SCHEMA,
        "os":std::env::consts::OS,"arch":std::env::consts::ARCH,"apiVersion":2,"coreSessionsOnly":true,
        "commit":source,"rustCommit":source,"webCommit":web,"buildProfile":profile,
        "frontendSha256":assets,"frontendFiles":count,"exampleSha256":sha256(example),
        "updateKeySha256":sha256(key),"sqliteVersion":sqlite}),
    )
}

pub(crate) async fn export_assets(destination: &std::path::Path) -> anyhow::Result<()> {
    use crate::{platform, store::snapshot};
    use anyhow::{Context, ensure};
    use std::path::Component;
    package_info().await?;
    snapshot::publish_tree(destination, |stage| {
        for name in Frontend::iter() {
            let path = std::path::Path::new(name.as_ref());
            ensure!(
                path.components()
                    .all(|part| matches!(part, Component::Normal(_))),
                "Unexpected bundled path"
            );
            let mut folder = stage.to_owned();
            for child in path.parent().context("Missing asset name")?.components() {
                folder.push(child);
                if !folder.try_exists()? {
                    platform::create_dir(&folder)?;
                }
                platform::check_private(&folder, true)?;
            }
            let file = Frontend::get(&name).context("Missing bundled asset")?;
            platform::write_new(&stage.join(path), &file.data)?;
        }
        Ok(())
    })
}

/// Mark only successful fingerprinted file responses, never a matching URL alone.
#[derive(Clone)]
pub(super) struct Immutable;

fn resource(path: &str) -> Option<&str> {
    match path {
        "/" | "/login" | "/central/" | "/central/login" => Some("index.html"),
        "/sw.js" | "/central/sw.js" => Some("sw.js"),
        "/manifest.webmanifest"
        | "/icons/icon.svg"
        | "/icons/icon-192.png"
        | "/icons/icon-512.png" => Some(&path[1..]),
        _ => {
            let name = path.strip_prefix("/assets/")?;
            if name.ends_with(".br")
                || name.ends_with(".gz")
                || name.contains(['\\', '%'])
                || name.contains("..")
                || name
                    .split('/')
                    .any(|part| part.is_empty() || part.starts_with('.'))
            {
                return None;
            }
            Some(&path[1..])
        }
    }
}

// Mirror static_assets.FINGERPRINTED. A Vite hash may itself contain hyphens.
fn fingerprinted(name: &str) -> bool {
    let Some(stem) = name
        .strip_suffix(".js")
        .or_else(|| name.strip_suffix(".css"))
    else {
        return false;
    };
    if !stem.split('.').all(|part| {
        !part.is_empty()
            && part
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-'))
    }) {
        return false;
    }
    let last = stem.rsplit('.').next().unwrap_or_default();
    last.match_indices('-')
        .any(|(i, _)| i > 0 && last.len() - i > 8)
}

fn compressed<T>(
    value: &str,
    mut lookup: impl FnMut(&str) -> Option<T>,
) -> Option<(T, &'static str)> {
    let (mut br, mut gzip, mut wildcard) = (None, None, None);
    for entry in value.to_ascii_lowercase().split(',') {
        let mut parts = entry.trim().split(';');
        let slot = match parts.next()? {
            "br" => &mut br,
            "gzip" => &mut gzip,
            "*" => &mut wildcard,
            _ => continue,
        };
        let mut q = 1.0;
        for param in parts.map(str::trim) {
            let (key, raw) = param.split_once('=').unwrap_or((param, ""));
            if key == "q" {
                q = raw.trim().parse::<f64>().unwrap_or(0.0);
            }
        }
        *slot = Some(if q > 0.0 && q <= 1.0 { q } else { 0.0 });
    }
    let mut choices = [
        (br.or(wildcard).unwrap_or_default(), "br", ".br"),
        (gzip.or(wildcard).unwrap_or_default(), "gzip", ".gz"),
    ];
    if choices[1].0 > choices[0].0 {
        choices.reverse();
    }
    choices
        .into_iter()
        .filter(|(q, _, _)| *q > 0.0)
        .find_map(|(_, coding, suffix)| lookup(suffix).map(|file| (file, coding)))
}

fn content_type(path: &str, encoded: bool) -> HeaderValue {
    let media = match path {
        "sw.js" => "application/javascript",
        "manifest.webmanifest" => "application/manifest+json",
        _ if path.ends_with(".js") => "text/javascript",
        _ => mime_guess::from_path(path)
            .first_raw()
            .unwrap_or("application/octet-stream"),
    };
    if !encoded && media.starts_with("text/") {
        HeaderValue::from_str(&format!("{media}; charset=utf-8")).expect("static MIME type")
    } else {
        HeaderValue::from_static(media)
    }
}

pub(super) async fn serve(method: Method, uri: Uri, headers: HeaderMap) -> Response {
    let Some(path) = resource(uri.path()) else {
        return MISSING.into_response();
    };
    // Only the mounted assets directory in the original application supports HEAD.
    if method == Method::HEAD && !path.starts_with("assets/") {
        return METHOD.into_response();
    }
    let immutable = path.strip_prefix("assets/").is_some_and(fingerprinted);
    let variant = if immutable {
        let value = headers
            .get(header::ACCEPT_ENCODING)
            .and_then(|h| h.to_str().ok())
            .unwrap_or_default();
        compressed(value, |suffix| Frontend::get(&format!("{path}{suffix}")))
    } else {
        None
    };
    let (file, coding) = match variant {
        Some((file, coding)) => (file, Some(coding)),
        None => match Frontend::get(path) {
            Some(file) => (file, None),
            None if path == "index.html" => return INTERNAL.into_response(),
            None => return MISSING.into_response(),
        },
    };
    let mut response = file.data.into_response();
    if immutable {
        response.extensions_mut().insert(Immutable);
        response
            .headers_mut()
            .insert(header::VARY, HeaderValue::from_static("Accept-Encoding"));
    }
    let headers = response.headers_mut();
    headers.insert(header::CONTENT_TYPE, content_type(path, coding.is_some()));
    if let Some(coding) = coding {
        headers.insert(header::CONTENT_ENCODING, HeaderValue::from_static(coding));
    }
    response
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_named_icons_and_legacy_bookmarks_are_public() {
        assert_eq!(resource("/central/login"), Some("index.html"));
        assert_eq!(resource("/central/"), Some("index.html"));
        assert_eq!(resource("/central/sw.js"), Some("sw.js"));
        for bad in [
            "/central",
            "/central/login/",
            "/central/assets/boot.js",
            "/central/manifest.webmanifest",
            "/icons/extra.png",
            "/icons/nested/icon.svg",
            "/icons/../icon.svg",
            "/assets/.private",
            "/assets/%2E%2E/index.html",
            "/assets/../index.html",
            "/assets/dir\\name",
            "/assets//boot.js",
            "/assets/a.js.br",
            "/assets/a.js.gz",
        ] {
            assert_eq!(resource(bad), None, "{bad}");
        }
    }

    #[test]
    fn only_top_level_fingerprinted_js_and_css() {
        for good in [
            "WorkspaceModal.vue_setup-abcdefgh.js",
            "runtime-dom.esm-bundler-abcdefgh.js",
            "polyfill-Xm-u7sMb.js",
            "a-BV45_u--.css",
        ] {
            assert!(fingerprinted(good), "{good}");
        }
        for bad in [
            ".hidden-abcdefgh.js",
            "../asset-abcdefgh.js",
            "nested/a-abcdefgh.js",
            "unhashed.js",
            "data-abcdefgh.json",
            "a..b-abcdefgh.css",
            "a.-abcdefgh.js",
            "a-1234567.js",
            "a-12345678.JS",
        ] {
            assert!(!fingerprinted(bad), "{bad}");
        }
    }

    #[test]
    fn choose_available_codings_in_quality_order() {
        for (header, expected) in [
            ("gzip;q=0.8, br;q=0.4", Some("gzip")),
            ("br;q=0, *;q=0.5", Some("gzip")),
            ("gzip;q=invalid, identity", None),
            ("gzip;q=0.8, BR;Q=.8", Some("br")),
            ("gzip;q=NaN, br;q=2", None),
            ("br, gzip, br;q=0", Some("gzip")),
            ("", None),
        ] {
            assert_eq!(
                compressed(header, |_| Some(())).map(|(_, name)| name),
                expected
            );
        }
        let gzip_only = |suffix: &str| (suffix == ".gz").then_some(());
        assert_eq!(compressed("br, gzip;q=.1", gzip_only), Some(((), "gzip")));
        assert_eq!(compressed("br, gzip;q=0", gzip_only), None);
        assert_eq!(compressed("*", |_| None::<()>), None);
    }
}
