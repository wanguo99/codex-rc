//! Anonymous service verification against this executable. Never read Web credentials,
//! accept a command-line URL, follow redirects, or print an origin or response body.
use super::{Frontend, resource};
use crate::{
    config::Config,
    crypto, doctor,
    http_wire::{line, read_body},
    platform,
};
use anyhow::{Context, Result, ensure};
use axum::http::Uri;
use base64::{Engine, engine::general_purpose::STANDARD};
use rustls::pki_types::ServerName;
use serde_json::{Value, json};
use std::{fs, time::Duration};
use tokio::{
    io::{AsyncWriteExt, BufReader},
    net::TcpStream,
    time::timeout,
};
use tokio_rustls::TlsConnector;

const EVENTS: &str = "/api/v2/events";

struct Probe<'a> {
    tls: &'a TlsConnector,
    origin: &'a str,
    uri: Uri,
}

impl Probe<'_> {
    async fn get(&self, path: &str, status: u16, limit: usize) -> Result<Vec<u8>> {
        timeout(Duration::from_secs(12), self.request(path, status, limit)).await?
    }

    async fn request(&self, path: &str, status: u16, limit: usize) -> Result<Vec<u8>> {
        let authority = self.uri.authority().context("Missing HTTPS origin")?;
        let host = authority.host().trim_matches(['[', ']']);
        let stream = TcpStream::connect((host, authority.port_u16().unwrap_or(443))).await?;
        let mut socket = self
            .tls
            .connect(ServerName::try_from(host.to_owned())?, stream)
            .await?;
        let connection = if path == EVENTS {
            let key = STANDARD.encode(crypto::random::<16>());
            format!(
                "Upgrade\r\nUpgrade: websocket\r\nOrigin: {}\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13",
                self.origin
            )
        } else {
            "close".into()
        };
        let wire = format!(
            "GET {path} HTTP/1.1\r\nHost: {authority}\r\nAccept-Encoding: identity\r\nConnection: {connection}\r\n\r\n"
        );
        socket.write_all(wire.as_bytes()).await?;
        socket.flush().await?;
        let mut input = BufReader::new(socket);
        let mut raw = Vec::new();
        while !raw.ends_with(b"\r\n\r\n") {
            line(&mut input, &mut raw, 32 * 1024).await?;
        }
        let mut headers = [httparse::EMPTY_HEADER; 96];
        let mut response = httparse::Response::new(&mut headers);
        ensure!(
            response.parse(&raw)? == httparse::Status::Complete(raw.len())
                && response.code == Some(status),
            "Unexpected service response, expected {status}"
        );
        let mut length = None;
        let mut transfer = None;
        for h in response.headers.iter() {
            ensure!(
                !h.name.eq_ignore_ascii_case("Set-Cookie"),
                "Anonymous request set a cookie"
            );
            if h.name.eq_ignore_ascii_case("Content-Length") {
                ensure!(
                    length.is_none() && h.value.iter().all(u8::is_ascii_digit),
                    "Invalid content length"
                );
                length = Some(std::str::from_utf8(h.value)?.parse()?);
            } else if h.name.eq_ignore_ascii_case("Transfer-Encoding") {
                ensure!(transfer.is_none(), "Duplicate transfer encoding");
                transfer = Some(std::str::from_utf8(h.value)?);
            } else if h.name.eq_ignore_ascii_case("Content-Encoding") {
                ensure!(
                    h.value.eq_ignore_ascii_case(b"identity"),
                    "Unexpected encoding"
                );
            }
        }
        // A rejected WebSocket handshake may leave the HTTP connection open.
        if status != 200 {
            return Ok(Vec::new());
        }
        Ok(read_body(&mut input, length, transfer, limit).await?)
    }

    async fn verify(&self, assets: &[String]) -> Result<()> {
        for (endpoint, status) in [("live", "ok"), ("ready", "ready")] {
            let reply = self
                .get(&format!("/api/v2/health/{endpoint}"), 200, 8192)
                .await?;
            ensure!(
                serde_json::from_slice::<Value>(&reply)? == json!({"status":status}),
                "Unexpected health result"
            );
        }
        self.get("/api/v2/targets", 401, 0).await?;
        self.get("/api/v1/threads", 404, 0).await?;
        self.get(EVENTS, 403, 0).await?;
        for path in ["/", "/central/", "/sw.js"]
            .into_iter()
            .chain(assets.iter().map(String::as_str))
        {
            let name = resource(path).context("Invalid bundled asset")?;
            let file = Frontend::get(name).context("Missing bundled asset")?;
            let bytes = self.get(path, 200, file.data.len()).await?;
            ensure!(
                bytes.as_slice() == file.data.as_ref(),
                "Unexpected deployed asset"
            );
        }
        Ok(())
    }
}

pub(crate) async fn probe_service(config: &Config) -> Result<Value> {
    ensure!(
        super::built() && !config.origins.is_empty(),
        "No release or origins"
    );
    let pem = if config.generate_tls {
        platform::read(&config.cert)?
    } else {
        zeroize::Zeroizing::new(fs::read(&config.cert)?)
    };
    let tls = doctor::connector(&pem)?;
    let mut assets = Vec::new();
    for name in Frontend::iter() {
        if matches!(
            name.as_ref(),
            "index.html" | "sw.js" | "portable-release.json"
        ) || name.ends_with(".gz")
            || name.ends_with(".br")
        {
            continue;
        }
        ensure!(
            name.bytes()
                .all(|c| c.is_ascii_alphanumeric() || b"-_./".contains(&c)),
            "Invalid bundled path"
        );
        assets.push(format!("/{name}"));
    }
    assets.sort_unstable();
    for (i, origin) in config.origins.iter().enumerate() {
        let uri: Uri = origin.parse()?;
        ensure!(
            uri.scheme_str() == Some("https"),
            "Only HTTPS origins are supported"
        );
        Probe {
            tls: &tls,
            origin,
            uri,
        }
        .verify(&assets)
        .await
        .with_context(|| format!("Service verification failed at origin {}", i + 1))?;
    }
    Ok(
        json!({"origins":config.origins.len(),"assetsPerOrigin":assets.len(),"anonymousTargets":401,"anonymousEvents":403,"status":"verified"}),
    )
}
