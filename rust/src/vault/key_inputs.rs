//! Bounded parsing of explicitly supplied OpenSSH keys before attempting SSH.
use super::*;
use base64::{Engine, engine::general_purpose::STANDARD};
use russh::keys::{Algorithm, PrivateKey, ssh_key::Kdf};
use std::{
    collections::VecDeque,
    sync::{Arc, Mutex},
    time::{Duration, Instant},
};
use tokio::sync::Semaphore;

const KEY: Fault = Fault(
    StatusCode::UNPROCESSABLE_ENTITY,
    "HTTP_422",
    "请提供 OpenSSH Ed25519 私钥及正确解密口令。",
);

pub fn enrollment_error(error: Fault) -> Fault {
    if error == KEY {
        Fault(
            KEY.0,
            KEY.1,
            "请检查 SSH 用户、OpenSSH Ed25519 私钥及解密口令。",
        )
    } else {
        error
    }
}

const PER_USER: usize = 8;
const GLOBAL: usize = 64;

fn limit(label: &'static str, elapsed: Duration) -> Fault {
    super::verification_limit(label, WINDOW - elapsed.as_secs() as usize)
}

pub struct KeyInputs {
    attempts: Mutex<VecDeque<(Instant, String)>>,
    slots: Arc<Semaphore>,
}

impl Default for KeyInputs {
    fn default() -> Self {
        Self {
            attempts: Mutex::default(),
            slots: Arc::new(Semaphore::new(2)),
        }
    }
}

impl KeyInputs {
    fn admit(&self, owner: &str, clock: impl FnOnce() -> Instant) -> Api<()> {
        let mut attempts = self.attempts.lock().map_err(|_| INTERNAL)?;
        let now = clock();
        while attempts
            .front()
            .is_some_and(|(at, _)| now.duration_since(*at).as_secs() >= WINDOW as u64)
        {
            attempts.pop_front();
        }
        // A full owner's oldest attempt is at least as recent as the
        // global oldest attempt. The reference selects the longer wait.
        if let Some((at, _)) = attempts
            .iter()
            .rev()
            .filter(|(_, id)| owner == id)
            .nth(PER_USER - 1)
        {
            return Err(limit("当前账号的私钥", now.duration_since(*at)));
        }
        if attempts.len() >= GLOBAL {
            return Err(limit("服务器的私钥", now.duration_since(attempts[0].0)));
        }
        attempts.push_back((now, owner.to_owned()));
        Ok(())
    }

    pub(super) async fn decode(
        &self,
        app: &App,
        user: &User,
        pem: Zeroizing<String>,
        phrase: Option<Zeroizing<String>>,
    ) -> Api<Credential> {
        self.admit(&user.id, Instant::now)?;
        let slot = self
            .slots
            .clone()
            .acquire_owned()
            .await
            .map_err(|_| INTERNAL)?;
        user.recheck(app).await?;
        let key = tokio::task::spawn_blocking(move || {
            // A cancelled HTTP request must not release a running CPU slot.
            let _slot = slot;
            parse(&pem, phrase.as_ref().map(|s| s.as_str()))
        })
        .await
        .map_err(|_| INTERNAL)?
        .ok_or(KEY)?;
        user.recheck(app).await?;
        Ok(Credential::Key(Arc::new(key)))
    }
}

fn parse(pem: &str, phrase: Option<&str>) -> Option<PrivateKey> {
    let mut lines = pem.trim().lines();
    if lines.next()? != "-----BEGIN OPENSSH PRIVATE KEY-----"
        || lines.next_back()? != "-----END OPENSSH PRIVATE KEY-----"
    {
        return None;
    }
    // Line wrapping differs between ssh-keygen and AsyncSSH. Decode the
    // bounded body once; ssh-key enforces OpenSSH framing and exactly one key.
    let mut encoded = Zeroizing::new(String::with_capacity(pem.len()));
    for line in lines {
        encoded.push_str(line);
    }
    let mut wire = Zeroizing::new(Vec::with_capacity(encoded.len()));
    STANDARD.decode_vec(encoded.as_bytes(), &mut wire).ok()?;
    let key = PrivateKey::from_bytes(&wire).ok()?;
    if key.algorithm() != Algorithm::Ed25519 || !supported(key.is_encrypted(), key.kdf()) {
        return None;
    }
    if key.is_encrypted() {
        key.decrypt(phrase?).ok()
    } else {
        Some(key)
    }
}

fn supported(encrypted: bool, kdf: &Kdf) -> bool {
    match kdf {
        Kdf::None => !encrypted,
        Kdf::Bcrypt { salt, rounds } => {
            encrypted && (1..=64).contains(&salt.len()) && (1..=32).contains(rounds)
        }
        _ => false,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn check_envelope_parameters_before_decryption() {
        assert!(supported(false, &Kdf::None));
        assert!(!supported(true, &Kdf::None));
        for (size, rounds, allowed) in [
            (1, 1, true),
            (64, 32, true),
            (0, 16, false),
            (65, 16, false),
            (16, 0, false),
            (16, 33, false),
        ] {
            let params = Kdf::Bcrypt {
                salt: vec![0; size],
                rounds,
            };
            assert_eq!(supported(true, &params), allowed);
            assert!(!supported(false, &params));
        }
    }

    #[tokio::test]
    async fn revoke_while_both_private_key_workers_are_busy() -> anyhow::Result<()> {
        use crate::{
            auth,
            config::{Cli, Config},
            crypto,
            store::Store,
        };
        use axum::http::{HeaderMap, header::COOKIE};
        use clap::Parser;
        let tmp = tempfile::tempdir()?;
        let dir = tmp.path().join("profile");
        let cfg = Config::load(&Cli::try_parse_from([
            "rc",
            "--data-dir",
            dir.to_str().unwrap(),
        ])?)?;
        let (store, initial) = Store::prepare(&cfg, false, true).await?;
        let (owner, _) = initial.unwrap();
        let app = App::assemble(cfg, store)?;
        let token = crypto::token();
        let device = id();
        let time = now();
        let mut tx = app.store.db.begin().await?;
        sqlx::query("UPDATE users SET must_change_password=0 WHERE id=?")
            .bind(&owner)
            .execute(&mut *tx)
            .await?;
        sqlx::query("INSERT INTO devices(id,user_id,created_at) VALUES(?,?,?)")
            .bind(&device)
            .bind(&owner)
            .bind(time)
            .execute(&mut *tx)
            .await?;
        sqlx::query("INSERT INTO web_sessions VALUES(?,?,?,?,?)")
            .bind(app.store.keys.digest("session", &token))
            .bind(&owner)
            .bind(&device)
            .bind(time)
            .bind(time + 300.)
            .execute(&mut *tx)
            .await?;
        tx.commit().await?;
        let mut headers = HeaderMap::new();
        headers.insert(
            COOKIE,
            format!("__Host-rc-login-{}={token}", app.cfg.port).parse()?,
        );
        let user = auth::identity(&app, &headers).await.unwrap().unwrap();
        user.recheck(&app).await.unwrap();

        // Poll once to put the real decoder on the semaphore queue, then
        // revoke its device before releasing the two occupied permits.
        let inputs = &app.key_inputs;
        let busy = inputs.slots.clone().try_acquire_many_owned(2)?;
        let mut waiting =
            Box::pin(inputs.decode(&app, &user, Zeroizing::new("invalid".into()), None));
        assert!(futures_util::poll!(&mut waiting).is_pending());
        assert_eq!(inputs.attempts.lock().unwrap().len(), 1);
        let mut tx = app.store.db.begin().await?;
        auth::revoke(&mut tx, &owner).await.unwrap();
        tx.commit().await?;
        assert!(futures_util::poll!(&mut waiting).is_pending());
        drop(busy);
        let result = tokio::time::timeout(Duration::from_secs(3), waiting).await?;
        // Invalid key data would return KEY if the parser ran before authorization.
        assert_eq!(result.err(), Some(auth::SESSION_CHANGED));
        assert_eq!(inputs.slots.available_permits(), 2);
        app.writer.close().await;
        app.store.db.close().await;
        app.store.personal.close().await;
        Ok(())
    }

    #[test]
    fn account_and_service_budgets_share_no_denied_attempts() {
        let inputs = KeyInputs::default();
        let now = Instant::now();
        for user in 0..8 {
            for _ in 0..PER_USER {
                inputs.admit(&user.to_string(), || now).unwrap();
            }
            let denied = inputs.admit(&user.to_string(), || now).unwrap_err();
            assert_eq!(
                denied.2,
                "当前账号的私钥验证次数达到上限，请 300 秒后重试。"
            );
        }
        let denied = inputs
            .admit("fresh", || now + Duration::from_millis(299_999))
            .unwrap_err();
        assert_eq!(denied.2, "服务器的私钥验证次数达到上限，请 1 秒后重试。");
        for _ in 0..PER_USER {
            inputs
                .admit("fresh", || now + Duration::from_secs(300))
                .unwrap();
        }
        assert_eq!(inputs.attempts.lock().unwrap().len(), 8);
    }

    #[test]
    fn shape_checks_count_characters_and_validate_before_dispatch() {
        let id = uuid::Uuid::new_v4();
        let password = |p: &str| {
            serde_json::from_value::<Input>(
                json!({"method":"password","operationId":id,"password":p}),
            )
        };
        assert!(password("").is_err());
        assert!(password(&"a".repeat(1025)).is_err());
        for p in ["x", &"🔑".repeat(1024)] {
            let value = password(p).unwrap();
            assert_eq!(value.operation_id(), id);
            assert!(matches!(
                value,
                Input::Password {
                    remember: false,
                    ..
                }
            ));
        }
        let key = |pem: &str, phrase: Option<&str>| {
            serde_json::from_value::<Input>(
                json!({"method":"private_key","operationId":id,"privateKey":pem,"passphrase":phrase}),
            )
        };
        assert!(key("", None).is_err());
        assert!(key(&"a".repeat(16385), None).is_err());
        assert!(key("k", Some(&"a".repeat(1025))).is_err());
        assert!(key("k", Some("")).is_ok());
        assert!(key("k", None).is_ok());
        assert!(key(&"a".repeat(16384), Some(&"字".repeat(1024))).is_ok());
    }
}
