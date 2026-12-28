//! Opaque, authenticated native cursors and SFTP selections. A URL cannot
//! change a page size, swap a target, or carry a raw native path or cursor.
use crate::{
    auth::User,
    connections::Live,
    store::now,
    web::{Api, App, BAD, INTERNAL, STALE},
};
use base64::{Engine, engine::general_purpose::URL_SAFE_NO_PAD};
use serde_json::{Value, json};

pub fn input_version(app: &App, user: &User, l: &Live, thread: &crate::sessions::Thread) -> String {
    let data = json!([
        user.workspace,
        user.id,
        user.device,
        l.target.id,
        l.epoch,
        l.revision(),
        thread.meta["id"],
        thread.instance.to_string(),
        thread.input_mode(),
        thread.last_turn(),
        thread.active,
        thread.last_input()
    ]);
    app.store.keys.digest("input-version", &data.to_string())
}

fn scope(user: &User, l: &Live, purpose: &Value) -> Vec<u8> {
    json!([
        "codex-rc:selection:v1",
        user.workspace,
        user.id,
        user.device,
        l.target.id,
        l.epoch,
        l.revision(),
        purpose
    ])
    .to_string()
    .into_bytes()
}
pub fn issue(
    app: &App,
    user: &User,
    l: &Live,
    purpose: &Value,
    value: Option<String>,
) -> Api<Option<String>> {
    let Some(value) = value else { return Ok(None) };
    let plain = json!([now() + 1800., value]).to_string();
    let (nonce, data) = app
        .store
        .keys
        .seal(&scope(user, l, purpose), plain.as_bytes())
        .map_err(|_| INTERNAL)?;
    Ok(Some(
        URL_SAFE_NO_PAD.encode([&nonce[..], &data[..]].concat()),
    ))
}
pub fn read(
    app: &App,
    user: &User,
    l: &Live,
    purpose: &Value,
    token: Option<&str>,
) -> Api<Option<String>> {
    let Some(token) = token else { return Ok(None) };
    if token.len() > 16384 {
        return Err(BAD);
    }
    let bytes = URL_SAFE_NO_PAD.decode(token).map_err(|_| BAD)?;
    if bytes.len() < 29 {
        return Err(BAD);
    }
    let plain = app
        .store
        .keys
        .open(&scope(user, l, purpose), &bytes[..12], &bytes[12..])
        .map_err(|_| STALE)?;
    let (expiry, value): (f64, String) = serde_json::from_slice(&plain).map_err(|_| BAD)?;
    if expiry < now() {
        return Err(STALE);
    }
    Ok(Some(value))
}
