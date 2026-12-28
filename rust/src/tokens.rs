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
mod pages;
pub(crate) use pages::LongPages;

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
    let value = encode(app, &scope(user, l, purpose), value, Some(1800))?;
    if purpose[0] == "list" {
        l.long_pages.store(value, 4200)
    } else {
        Ok(value)
    }
}

fn encode(
    app: &App,
    context: &[u8],
    value: Option<String>,
    seconds: Option<u32>,
) -> Api<Option<String>> {
    let Some(value) = value else { return Ok(None) };
    let plain = json!([seconds.map(|s| now() + f64::from(s)), value]).to_string();
    let (nonce, data) = app
        .store
        .keys
        .seal(context, plain.as_bytes())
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
    if token.is_some_and(|s| s.len() > 16384) {
        return Err(BAD);
    }
    if purpose[0] == "list" {
        let token = l.long_pages.resolve(token)?;
        return decode(app, &scope(user, l, purpose), token.as_deref(), false).map_err(|_| STALE);
    }
    decode(app, &scope(user, l, purpose), token, false)
}

fn decode(app: &App, context: &[u8], token: Option<&str>, history: bool) -> Api<Option<String>> {
    let Some(token) = token else { return Ok(None) };
    let bytes = URL_SAFE_NO_PAD.decode(token).map_err(|_| BAD)?;
    if bytes.len() < 29 {
        return Err(BAD);
    }
    let plain = app
        .store
        .keys
        .open(context, &bytes[..12], &bytes[12..])
        .map_err(|_| STALE)?;
    let (expiry, value): (Option<f64>, String) = serde_json::from_slice(&plain).map_err(|_| BAD)?;
    if expiry.map_or(!history, |v| v < now()) {
        return Err(STALE);
    }
    Ok(Some(value))
}

// Each page request separately verifies the current device. Only history
// positions are portable between devices belonging to the same account.
fn history_scope(user: &User, l: &Live, purpose: &Value) -> Vec<u8> {
    json!([
        "codex-rc:history:v1",
        user.workspace,
        user.id,
        l.target.id,
        l.epoch,
        purpose
    ])
    .to_string()
    .into_bytes()
}
fn history_limit(purpose: &Value) -> usize {
    if purpose[0] == "history-search" {
        16384
    } else {
        4200
    }
}

pub(crate) fn history_issue(
    app: &App,
    user: &User,
    l: &Live,
    purpose: &Value,
    value: Option<String>,
    seconds: u32,
) -> Api<Option<String>> {
    let result = encode(
        app,
        &history_scope(user, l, purpose),
        value,
        (seconds > 0).then_some(seconds),
    )?;
    l.long_pages.store(result, history_limit(purpose))
}
pub(crate) fn history_read(
    app: &App,
    user: &User,
    l: &Live,
    purpose: &Value,
    token: Option<&str>,
) -> Api<Option<String>> {
    if token.is_some_and(|s| s.chars().count() > history_limit(purpose)) {
        return Err(BAD);
    }
    let token = l.long_pages.resolve(token)?;
    decode(
        app,
        &history_scope(user, l, purpose),
        token.as_deref(),
        true,
    )
    .map_err(|_| STALE)
}
