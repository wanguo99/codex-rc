//! Device-owned push settings. Only presence flags and the application public key leave the server.
mod delivery;
mod provider;
use crate::{
    auth::User,
    crypto::{self, Secrets},
    store::now,
    web::{Api, App, DENIED, Fault, INVALID_BODY, header_value},
};
use axum::{
    Json, Router,
    extract::{State, rejection::JsonRejection},
    http::{HeaderMap, StatusCode},
    routing::get,
};
use base64::{
    Engine, alphabet,
    engine::{GeneralPurpose, GeneralPurposeConfig, general_purpose::URL_SAFE_NO_PAD as B64},
};
pub(crate) use delivery::start;
use ring::{
    aead, agreement,
    rand::SystemRandom,
    signature::{ECDSA_P256_SHA256_FIXED_SIGNING, EcdsaKeyPair, KeyPair},
};
use rustls::pki_types::{PrivatePkcs8KeyDer, pem::PemObject};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use sqlx::SqliteConnection;
use zeroize::Zeroizing;
const VAPID: &[u8] = b"central-push-vapid-v1";
const CONFIG: &[u8] = b"central-notifications-v2";
const UNREADABLE: Fault = Fault(
    StatusCode::SERVICE_UNAVAILABLE,
    "HTTP_503",
    "无法读取通知配置。",
);
#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Keys {
    auth: String,
    p256dh: String,
}
#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Subscription {
    endpoint: String,
    keys: Keys,
}
#[derive(Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
enum Change {
    Subscription(Option<Subscription>),
    BarkKey(Option<String>),
}
fn endpoint(value: &str) -> bool {
    if value.len() > 2048 || !value.bytes().all(|b| b.is_ascii_graphic()) {
        return false;
    }
    let Some((scheme, rest)) = value.strip_suffix('#').unwrap_or(value).split_once("://") else {
        return false;
    };
    let Some((host, path)) = rest.split_once('/') else {
        return false;
    };
    scheme.eq_ignore_ascii_case("https")
        && matches!(
            host,
            "web.push.apple.com"
                | "fcm.googleapis.com"
                | "updates.push.services.mozilla.com"
                | "wns2-pn1p.notify.windows.com"
        )
        && !path.contains('#')
        && !path.is_empty()
        && !path.starts_with('?')
}
fn decode(s: &str, max: usize, len: usize) -> Api<Vec<u8>> {
    if s.len() > max {
        return Err(INVALID_BODY);
    }
    let mut s = s.replace('-', "+").replace('_', "/");
    while !s.len().is_multiple_of(4) {
        s.push('=');
    }
    let codec = GeneralPurpose::new(
        &alphabet::STANDARD,
        GeneralPurposeConfig::new().with_decode_allow_trailing_bits(true),
    );
    codec
        .decode(s)
        .ok()
        .filter(|b| b.len() == len)
        .ok_or(INVALID_BODY)
}
fn validate(c: &Change) -> Api<()> {
    match c {
        Change::BarkKey(Some(k))
            if !(8..=128).contains(&k.len())
                || !k
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-')) =>
        {
            Err(INVALID_BODY)
        }
        Change::Subscription(Some(s)) => {
            if !endpoint(&s.endpoint) {
                return Err(INVALID_BODY);
            }
            let _auth = Zeroizing::new(decode(&s.keys.auth, 32, 16)?);
            let point = decode(&s.keys.p256dh, 100, 65)?;
            let alg = &agreement::ECDH_P256;
            let local = agreement::EphemeralPrivateKey::generate(alg, &SystemRandom::new())
                .map_err(|_| UNREADABLE)?;
            agreement::agree_ephemeral(
                local,
                &agreement::UnparsedPublicKey::new(alg, point),
                |_| (),
            )
            .map_err(|_| INVALID_BODY)
        }
        _ => Ok(()),
    }
}
fn seal(key: aead::LessSafeKey, aad: &[u8], mut buf: Zeroizing<Vec<u8>>) -> Api<Vec<u8>> {
    let nonce = crypto::random::<12>();
    key.seal_in_place_append_tag(
        aead::Nonce::assume_unique_for_key(nonce),
        aead::Aad::from(aad),
        &mut *buf,
    )
    .map_err(|_| UNREADABLE)?;
    Ok([nonce.as_slice(), buf.as_slice()].concat())
}
fn open(key: aead::LessSafeKey, aad: &[u8], bytes: &[u8]) -> Api<Zeroizing<Vec<u8>>> {
    let (nonce, data) = bytes.split_at_checked(12).ok_or(UNREADABLE)?;
    let nonce = aead::Nonce::try_assume_unique_for_key(nonce).map_err(|_| UNREADABLE)?;
    let mut buf = Zeroizing::new(data.to_vec());
    let len = key
        .open_in_place(nonce, aead::Aad::from(aad), &mut buf)
        .map_err(|_| UNREADABLE)?
        .len();
    buf.truncate(len);
    Ok(buf)
}
async fn key(db: &mut SqliteConnection, k: &Secrets) -> Api<EcdsaKeyPair> {
    let found = sqlx::query_as::<_, (Vec<u8>, Vec<u8>)>(
        "SELECT nonce,ciphertext FROM central_push_key WHERE id=1",
    )
    .fetch_optional(&mut *db)
    .await?;
    let cipher = k.session_cipher(VAPID);
    let pem = if let Some((nonce, ct)) = found {
        if nonce.len() != 12 {
            return Err(UNREADABLE);
        }
        open(cipher, VAPID, &[nonce, ct].concat())?
    } else {
        let fresh =
            rcgen::KeyPair::generate_for(&rcgen::PKCS_ECDSA_P256_SHA256).map_err(|_| UNREADABLE)?;
        let pem = Zeroizing::new(fresh.serialize_pem().into_bytes());
        let raw = seal(cipher, VAPID, pem.clone())?;
        sqlx::query("INSERT INTO central_push_key VALUES(1,?,?)")
            .bind(&raw[..12])
            .bind(&raw[12..])
            .execute(&mut *db)
            .await?;
        pem
    };
    let der = PrivatePkcs8KeyDer::from_pem_slice(&pem).map_err(|_| UNREADABLE)?;
    EcdsaKeyPair::from_pkcs8(
        &ECDSA_P256_SHA256_FIXED_SIGNING,
        der.secret_pkcs8_der(),
        &SystemRandom::new(),
    )
    .map_err(|_| UNREADABLE)
}
async fn load(db: &mut SqliteConnection, k: &Secrets, user: &str, device: &str) -> Api<Value> {
    let data = sqlx::query_scalar::<_, String>(
        "SELECT data FROM central_push_subscriptions WHERE user_id=? AND device_id=?",
    )
    .bind(user)
    .bind(device)
    .fetch_optional(&mut *db)
    .await?;
    let Some(data) = data else {
        return Ok(json!({}));
    };
    let raw = B64.decode(data).map_err(|_| UNREADABLE)?;
    let buf = open(
        k.session_cipher(CONFIG),
        format!("{user}:{device}").as_bytes(),
        &raw,
    )?;
    let v: Value = serde_json::from_slice(&buf).map_err(|_| UNREADABLE)?;
    if !v.is_object() {
        return Err(UNREADABLE);
    }
    Ok(v)
}
async fn save(db: &mut SqliteConnection, k: &Secrets, u: &User, v: &Value) -> Api<()> {
    let digest = if let Some(ep) = v["subscription"]["endpoint"].as_str() {
        let digest = crypto::sha256(ep.as_bytes());
        sqlx::query("DELETE FROM central_push_subscriptions WHERE endpoint_digest=? AND NOT EXISTS (SELECT 1 FROM web_sessions s WHERE s.device_id=central_push_subscriptions.device_id AND s.expires_at>?)").bind(&digest).bind(now()).execute(&mut *db).await?;
        digest
    } else if v["barkKey"].is_string() {
        format!("device:{}", u.device)
    } else {
        sqlx::query("DELETE FROM central_push_subscriptions WHERE user_id=? AND device_id=?")
            .bind(&u.id)
            .bind(&u.device)
            .execute(&mut *db)
            .await?;
        return Ok(());
    };
    let plain = Zeroizing::new(serde_json::to_vec(v).map_err(|_| UNREADABLE)?);
    let raw = seal(
        k.session_cipher(CONFIG),
        format!("{}:{}", u.id, u.device).as_bytes(),
        plain,
    )?;
    sqlx::query("INSERT INTO central_push_subscriptions(device_id,user_id,endpoint_digest,data) VALUES(?,?,?,?) ON CONFLICT(device_id) DO UPDATE SET endpoint_digest=excluded.endpoint_digest,data=excluded.data")
        .bind(&u.device).bind(&u.id).bind(digest).bind(B64.encode(raw)).execute(db).await.map_err(|e|match e{
            sqlx::Error::Database(ref d) if d.is_unique_violation()=>Fault(StatusCode::CONFLICT,"HTTP_409","此浏览器已有其他订阅，请先取消旧订阅。"),
            _=>Fault::from(e)})?;
    Ok(())
}
async fn signer<'a>(a: &'a App, u: &User) -> Api<&'a EcdsaKeyPair> {
    let db = &a.store.db;
    let k = &a.store.keys;
    let signing = a
        .push_key
        .get_or_try_init(|| async {
            let mut tx = db.begin_with("BEGIN IMMEDIATE").await?;
            u.validate(&mut tx, false).await?;
            let signing = key(&mut tx, k).await?;
            tx.commit().await?;
            Ok::<_, Fault>(signing)
        })
        .await?;

    Ok(signing)
}
async fn settings(a: App, u: User, change: Option<(Change, String)>) -> Api {
    let db = &a.store.db;
    let k = &a.store.keys;
    let public = B64.encode(signer(&a, &u).await?.public_key().as_ref());
    let mut tx = if change.is_some() {
        db.begin_with("BEGIN IMMEDIATE").await?
    } else {
        db.begin().await?
    };
    u.validate(&mut tx, false).await?;
    let mut data = load(&mut tx, k, &u.id, &u.device).await?;
    if let Some((c, origin)) = change {
        let Value::Object(fields) = serde_json::to_value(c).map_err(|_| UNREADABLE)? else {
            return Err(INVALID_BODY);
        };
        data.as_object_mut().ok_or(UNREADABLE)?.extend(fields);
        data["origin"] = Value::String(origin);
        save(&mut tx, k, &u, &data).await?;
    }
    u.validate(&mut tx, false).await?;
    tx.commit().await?;
    Ok(Json(
        json!({"publicKey":public,"enabled":data["subscription"].is_object(),"bark":data["barkKey"].is_string()}),
    ))
}
async fn status(State(a): State<App>, u: User) -> Api {
    settings(a, u, None).await
}
async fn change(
    State(a): State<App>,
    u: User,
    h: HeaderMap,
    body: Result<Json<Value>, JsonRejection>,
) -> Api {
    let Json(v) = body.map_err(|_| INVALID_BODY)?;
    let s = &v["subscription"];
    if !v.is_object() || (!s.is_null() && (!s.is_object() || !s["keys"].is_object())) {
        return Err(INVALID_BODY);
    }
    let c: Change = serde_json::from_value(v).map_err(|_| INVALID_BODY)?;
    let origin = header_value(&h, "origin")
        .filter(|s| a.cfg.origins.iter().any(|o| o == *s))
        .ok_or(DENIED)?;
    validate(&c)?;
    settings(a, u, Some((c, origin.to_owned()))).await
}
pub(crate) fn routes() -> Router<App> {
    Router::new()
        .route("/notifications", get(status).put(change))
        .route("/notifications/test", axum::routing::post(delivery::test))
        .route("/notifications/open/{ticket}", get(delivery::open_link))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn protected_state() {
        let k = Secrets::new(&[2; 32], &[3; 32]).unwrap();
        let mut buf = seal(
            k.session_cipher(CONFIG),
            b"u:d",
            Zeroizing::new(b"fixture".to_vec()),
        )
        .unwrap();
        assert_eq!(
            open(k.session_cipher(CONFIG), b"u:d", &buf)
                .unwrap()
                .as_slice(),
            b"fixture"
        );
        assert!(open(k.session_cipher(CONFIG), b"u:other", &buf).is_err());
        assert!(open(k.session_cipher(VAPID), b"u:d", &buf).is_err());
        buf[13] ^= 1;
        assert!(open(k.session_cipher(CONFIG), b"u:d", &buf).is_err());
    }
}
// The native stream never blocks on a delivery or stores message contents.
use std::{collections::VecDeque, sync::Mutex};
#[derive(Clone, Debug, PartialEq, Eq, Hash)]
pub(crate) struct Notice {
    user: String,
    workspace: String,
    target: String,
    epoch: String,
    thread: String,
    kind: &'static str,
    ident: String,
}
#[derive(Default)]
struct Pending {
    links: VecDeque<delivery::Link>,
    invalidated: std::collections::HashSet<Notice>,
    seen: VecDeque<Notice>,
    queue: VecDeque<(tokio::time::Instant, Notice)>,
}
#[derive(Default)]
pub(crate) struct Alerts {
    pending: Mutex<Pending>,
    ready: tokio::sync::Notify,
}
impl Alerts {
    fn enqueue(
        &self,
        (user, workspace): (&str, &str),
        target: &str,
        epoch: &str,
        thread: &str,
        kind: &'static str,
        ident: &str,
    ) {
        if ident.is_empty() || ident.chars().count() > 256 {
            return;
        }
        let Ok(mut pending) = self.pending.lock() else {
            return;
        };
        let now = tokio::time::Instant::now();
        while pending
            .queue
            .front()
            .is_some_and(|(t, _)| now.duration_since(*t) > std::time::Duration::from_secs(60))
        {
            pending.queue.pop_front();
        }
        if pending.queue.len() >= 128 {
            return;
        }
        // Capture the authorized connection owner before queuing. A different
        // account may save the same target and thread as an offline mute.
        let key = Notice {
            user: user.into(),
            workspace: workspace.into(),
            target: target.into(),
            epoch: epoch.into(),
            thread: thread.into(),
            kind,
            ident: ident.into(),
        };
        if pending.seen.contains(&key) {
            return;
        }
        pending.seen.push_back(key.clone());
        if pending.seen.len() > 2048
            && let Some(old) = pending.seen.pop_front()
        {
            pending.invalidated.remove(&old);
        }
        pending.queue.push_back((now, key));
        self.ready.notify_one();
    }
    pub(crate) fn record(
        &self,
        owner: (&str, &str),
        target: &str,
        epoch: &str,
        book: &crate::sessions::Book,
        event: Event,
    ) {
        let source = event.source.as_str();
        let path = book
            .paths
            .get(source)
            .map(Vec::as_slice)
            .unwrap_or_default();
        let root = path.last().map(String::as_str).unwrap_or(source);
        let Some(t) = book.threads.get(root) else {
            return;
        };
        let send = |kind, ident: &str| self.enqueue(owner, target, epoch, root, kind, ident);
        if let Some(raw) = event.request {
            if let Some(req) = t
                .pending
                .values()
                .find(|r| r.approval_path == path && r.raw_id == raw)
            {
                send(
                    if req.method == "item/tool/requestUserInput" {
                        "question"
                    } else {
                        "approval"
                    },
                    &req.key,
                );
            }
        } else if path.is_empty() {
            if event.kind == "question" {
                for key in t.questions.item_keys(&event.ident) {
                    send("question", key);
                }
            } else {
                send(event.kind, &event.ident);
            }
        }
    }
}

pub(crate) struct Event {
    source: String,
    request: Option<Value>,
    kind: &'static str,
    ident: String,
}
impl Event {
    pub(crate) fn capture(frame: &Value) -> Option<Self> {
        let p = &frame["params"];
        let (kind, ident) = if frame.get("id").is_some() {
            ("request", "")
        } else {
            match frame["method"].as_str()? {
                "turn/completed" => {
                    let kind = match p["turn"]["status"].as_str()? {
                        "failed" => "failure",
                        "completed" => "complete",
                        _ => return None,
                    };
                    (kind, p["turn"]["id"].as_str()?)
                }
                "item/completed" => ("question", p["item"]["id"].as_str()?),
                _ => return None,
            }
        };
        Some(Self {
            source: p["threadId"].as_str()?.into(),
            request: frame.get("id").cloned(),
            kind,
            ident: ident.into(),
        })
    }
}
#[cfg(test)]
mod queue_tests {
    use super::*;
    #[test]
    fn admission_is_bounded_by_native_identity() {
        let a = Alerts::default();
        let owner = ("u", "w");
        for _ in 0..2 {
            for kind in ["approval", "question", "complete", "failure"] {
                a.enqueue(owner, "t", "epoch", "thread", kind, "same");
            }
        }
        for (t, e, r, i) in [
            ("t2", "epoch", "thread", "same"),
            ("t", "epoch2", "thread", "same"),
            ("t", "epoch", "thread2", "same"),
            ("t", "epoch", "thread", "other"),
        ] {
            a.enqueue(owner, t, e, r, "complete", i);
        }
        a.enqueue(owner, "t", "e", "r", "failure", "");
        a.enqueue(owner, "t", "e", "r", "failure", &"a".repeat(257));
        assert_eq!(a.pending.lock().unwrap().queue.len(), 8);
        for i in 0..150 {
            a.enqueue(owner, "t", "e", "r", "failure", &i.to_string());
        }
        let q = a.pending.lock().unwrap();
        assert_eq!(q.queue.len(), 128);
        assert_eq!(q.seen.len(), 128);
    }
}
