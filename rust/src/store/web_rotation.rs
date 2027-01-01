//! Offline rotation of the WebAuth digest key. The installation keys stay in place.
use super::{
    DB_FILE, MARKER, Secrets, Store, crypto, installed, installed_keys, now, platform, pool,
    present, verify_marker,
};
use anyhow::{Context, Result, anyhow, ensure};
use ring::{
    aead,
    rand::{SecureRandom, SystemRandom},
};
use serde_json::{Value, json};
use sqlx::{Row, SqliteConnection};
use std::path::Path;
use zeroize::Zeroizing;

const WRAP: &[u8] = b"central:web-session-key-wrap:v1";
const MAX_VERSION: i64 = 1 << 31;
const INVALID: &str = "Web session digest key authentication failed";

// Authenticate before installing a key, including on a retry of an already
// committed rotation. Never interpret a malformed record as a fresh store.
async fn active(db: &mut SqliteConnection, keys: &mut Secrets) -> Result<i64> {
    let rows = sqlx::query(
        "SELECT id,version,
            CASE WHEN typeof(nonce)='blob' AND length(nonce)=12 THEN nonce END AS nonce,
            CASE WHEN typeof(wrapped)='blob' AND length(wrapped)=48 THEN wrapped END AS wrapped
         FROM web_auth_key LIMIT 2",
    )
    .fetch_all(db)
    .await?;
    let row = match rows.as_slice() {
        [] => {
            keys.set_web_auth_key(None);
            return Ok(1);
        }
        [row] if row.try_get::<i64, _>("id")? == 1 => row,
        _ => anyhow::bail!(INVALID),
    };
    let version: i64 = row.try_get("version")?;
    ensure!((1..=MAX_VERSION).contains(&version), INVALID);
    let nonce = aead::Nonce::try_assume_unique_for_key(row.try_get("nonce")?)
        .map_err(|_| anyhow!(INVALID))?;
    let wrapped: &[u8] = row.try_get("wrapped")?;
    let mut data = Zeroizing::new(wrapped.to_vec());
    let plain: &[u8] = keys
        .session_cipher(WRAP)
        .open_in_place(
            nonce,
            aead::Aad::from(version.to_string().as_bytes()),
            &mut data,
        )
        .map_err(|_| anyhow!(INVALID))?;
    keys.set_web_auth_key(Some(plain.try_into().map_err(|_| anyhow!(INVALID))?));
    Ok(version)
}

/// Read-only, for both startup and doctor. First setup verifies its signed
/// images before publishing the installation marker.
pub(crate) async fn load(db: &mut SqliteConnection, dir: &Path, keys: &mut Secrets) -> Result<()> {
    let stamp = Secrets::state_stamp(&platform::read(&dir.join("session-key"))?, MARKER)?;
    ensure!(
        stamp == keys.digest("isolation", MARKER),
        "State identity mismatch"
    );
    if present(&dir.join(MARKER))? {
        verify_marker(dir, keys)?;
    }
    active(db, keys).await.map_err(|_| anyhow!(INVALID))?;
    Ok(())
}

fn wrap(keys: &Secrets, version: i64) -> Result<([u8; 12], Vec<u8>)> {
    let nonce = crypto::random();
    let mut data = Zeroizing::new([0_u8; 32]);
    SystemRandom::new()
        .fill(data.as_mut_slice())
        .map_err(|_| anyhow!("Web session key generation failed"))?;
    let tag = keys
        .session_cipher(WRAP)
        .seal_in_place_separate_tag(
            aead::Nonce::assume_unique_for_key(nonce),
            aead::Aad::from(version.to_string().as_bytes()),
            data.as_mut_slice(),
        )
        .map_err(|_| anyhow!("Web session key encryption failed"))?;
    Ok((nonce, [data.as_slice(), tag.as_ref()].concat()))
}

async fn change(db: &mut SqliteConnection, keys: &mut Secrets, expected: i64) -> Result<Value> {
    Store::verify_layout(db, true).await?;
    Store::verify_vault(db, keys, None).await?;
    let version = active(db, keys).await?;
    if version == expected + 1 {
        return Ok(json!({"version": version, "revokedDevices": 0}));
    }
    ensure!(version == expected, "Session key version changed");
    let next = version + 1;
    let (nonce, wrapped) = wrap(keys, next)?;
    sqlx::query(
        "INSERT INTO web_auth_key(id,version,nonce,wrapped) VALUES(1,?,?,?)
         ON CONFLICT(id) DO UPDATE SET version=excluded.version,
             nonce=excluded.nonce,wrapped=excluded.wrapped",
    )
    .bind(next)
    .bind(nonce.as_slice())
    .bind(wrapped)
    .execute(&mut *db)
    .await?;
    let revoked_at = now();
    let revoked = sqlx::query("UPDATE devices SET revoked_at=? WHERE revoked_at IS NULL")
        .bind(revoked_at)
        .execute(&mut *db)
        .await?
        .rows_affected();
    sqlx::query("DELETE FROM web_sessions")
        .execute(&mut *db)
        .await?;
    let audit = sqlx::query(
        "INSERT INTO audit(action,outcome,created_at) VALUES('web_sessions.rotate','success',?)",
    )
    .bind(now())
    .execute(&mut *db)
    .await?;
    // The schema triggers clean up subscriptions, record revocations and
    // sequence audit entries. An ignored trigger write must roll back as well.
    let complete: bool = sqlx::query_scalar(
        "SELECT NOT EXISTS(SELECT 1 FROM devices WHERE revoked_at IS NULL)
            AND NOT EXISTS(SELECT 1 FROM web_sessions)
            AND NOT EXISTS(
                SELECT 1 FROM devices d WHERE d.revoked_at=? AND (
                    EXISTS(SELECT 1 FROM central_push_subscriptions WHERE device_id=d.id)
                    OR NOT EXISTS(SELECT 1 FROM revocations WHERE kind='device' AND object_id=d.id)
                )
            )
            AND EXISTS(SELECT 1 FROM audit WHERE id=? AND action='web_sessions.rotate'
                       AND outcome='success' AND seq IS NOT NULL AND event_key IS NOT NULL)",
    )
    .bind(revoked_at)
    .bind(audit.last_insert_rowid())
    .fetch_one(&mut *db)
    .await?;
    ensure!(
        audit.rows_affected() == 1 && complete && active(db, keys).await? == next,
        "Incomplete Web session rotation"
    );
    Ok(json!({"version": next, "revokedDevices": revoked}))
}

async fn offline(database: &Path, expected: i64) -> Result<Value> {
    let dir = database.parent().context("Missing database directory")?;
    ensure!(
        database == dir.join(DB_FILE),
        "Expected a Rust service database"
    );
    platform::check_private(dir, true)?;
    ensure!(
        installed(dir)?,
        "An installed Rust state directory is required"
    );
    let _lock = platform::lock(dir)?;
    ensure!(installed(dir)?, "Incomplete Rust state directory");
    let mut keys = installed_keys(dir)?;
    let inspected = pool(database, false, true).await?;
    Store::verify_installed(&inspected, &keys).await?;
    let version = active(&mut *inspected.acquire().await?, &mut keys).await?;
    ensure!(
        version == expected || version == expected + 1,
        "Session key version changed"
    );
    inspected.close().await;

    // Online snapshots do not take the service lock. Keep their publication
    // lock until commit and authenticate the key again in the write transaction.
    let _backup = super::snapshot::lock(dir)?;
    let db = pool(database, false, false).await?;
    let mut tx = db.begin_with("BEGIN IMMEDIATE").await?;
    let result = change(&mut tx, &mut keys, expected).await;
    if result.is_ok() {
        tx.commit().await?;
    } else {
        tx.rollback().await?;
    }
    db.close().await;
    result
}

pub(crate) async fn rotate(database: &Path, expected: i64) -> Result<Value> {
    ensure!(
        (1..MAX_VERSION).contains(&expected),
        "Invalid expected session key version"
    );
    offline(database, expected).await.map_err(|error| {
        // SQLite diagnostics (including trigger messages) can contain private data.
        if error.is::<sqlx::Error>() {
            anyhow!("Cannot rotate Web sessions in this database")
        } else {
            error
        }
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{auth, config::Cli, config::Config, web::App};
    use axum::http::{HeaderMap, header::COOKIE};
    use base64::{Engine, engine::general_purpose::STANDARD};
    use clap::Parser;
    use sqlx::Connection;
    use std::fs;

    #[tokio::test]
    async fn python_web_auth_vector_preserves_root_and_existing_ciphertexts() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        let dir = tmp.path().join("profile");
        platform::create_dir(&dir)?;
        platform::write_new(&dir.join("session-key"), &[1; 32])?;
        let root = Secrets::new(&[1; 32], &[2; 32])?;
        let mut keys = Secrets::new(&[1; 32], &[2; 32])?;
        let mut db = SqliteConnection::connect("sqlite::memory:").await?;
        sqlx::query(
            "CREATE TABLE web_auth_key(id INTEGER,version INTEGER,nonce BLOB,wrapped BLOB)",
        )
        .execute(&mut db)
        .await?;
        load(&mut db, &dir, &mut keys).await?;
        assert_eq!(
            keys.digest("session", "fixture"),
            root.digest("session", "fixture")
        );
        platform::write_new(
            &dir.join(MARKER),
            root.digest("isolation", MARKER).as_bytes(),
        )?;

        // session_keys.cipher(bytes([1])*32).encrypt(bytes(range(12)), bytes([9])*32, b"7")
        let wrapped =
            STANDARD.decode("LRp7o2I7xBVKV+Dxv6tEP7oUPPLfkMXjQ4oFtms7vwdSeDga7bmj2bDfJ4POFIaj")?;
        sqlx::query("INSERT INTO web_auth_key VALUES(1,7,?,?)")
            .bind((0..12_u8).collect::<Vec<_>>())
            .bind(wrapped)
            .execute(&mut db)
            .await?;
        load(&mut db, &dir, &mut keys).await?;
        assert_eq!(
            keys.digest("session", "fixture"),
            "c83baa4e043082cf634c2ebe31dcf85f3fdb3792fb1f632e967c6b60ae019997"
        );
        assert_eq!(
            keys.digest("browser", "fixture"),
            "aced1417497ccfbe6a4fd4b0a7ecf7ea6ba5ffcc8264179faf7053e9c09c829e"
        );
        let web = Secrets::new(&[9; 32], &[2; 32])?;
        for purpose in [
            "login-name",
            "login-source",
            "register-source",
            "recovery-name",
            "recovery-source",
        ] {
            assert_eq!(keys.digest(purpose, "x"), web.digest(purpose, "x"));
        }
        for purpose in [
            "isolation",
            "rust-setup-v1",
            "rust-images-v1",
            "input-version",
            "directory-selection",
            "interaction-version",
            "async-dismiss",
            "async-answer",
            "operation",
            "native-interaction",
            "thread-dismissal-binding",
        ] {
            assert_eq!(keys.digest(purpose, "x"), root.digest(purpose, "x"));
        }
        let scope = json!(["target", "thread"]);
        assert!(keys.verify_cursor(&scope, &root.cursor_signature(&scope)));
        assert_eq!(keys.json_digest(&scope), root.json_digest(&scope));
        assert!(keys.verify_recovery("code", &root.account_digest("self-recovery", "code")));
        let (nonce, vault) = root.seal(b"binding", b"saved")?;
        assert_eq!(keys.open(b"binding", &nonce, &vault)?.as_slice(), b"saved");
        for label in [
            b"codex-rc/personal/plan/v1".as_slice(),
            b"central-push-vapid-v1",
            b"central-notifications-v2",
        ] {
            let nonce = crypto::random();
            let mut data = b"retained".to_vec();
            root.session_cipher(label)
                .seal_in_place_append_tag(
                    aead::Nonce::assume_unique_for_key(nonce),
                    aead::Aad::from(label),
                    &mut data,
                )
                .unwrap();
            assert_eq!(
                keys.session_cipher(label)
                    .open_in_place(
                        aead::Nonce::assume_unique_for_key(nonce),
                        aead::Aad::from(label),
                        &mut data,
                    )
                    .unwrap(),
                b"retained"
            );
        }
        assert!(
            active(&mut db, &mut Secrets::new(&[4; 32], &[2; 32])?)
                .await
                .is_err()
        );
        for sql in [
            "UPDATE web_auth_key SET version=8",
            "UPDATE web_auth_key SET version=0",
            "UPDATE web_auth_key SET version=2147483649",
            "UPDATE web_auth_key SET nonce=zeroblob(11)",
            "UPDATE web_auth_key SET nonce=zeroblob(12)",
            "UPDATE web_auth_key SET wrapped=zeroblob(48)",
            "UPDATE web_auth_key SET wrapped=zeroblob(47)",
            "UPDATE web_auth_key SET wrapped=CAST(wrapped AS TEXT)",
            "UPDATE web_auth_key SET id=2",
            "INSERT INTO web_auth_key SELECT * FROM web_auth_key",
        ] {
            let mut tx = db.begin().await?;
            sqlx::query(sql).execute(&mut *tx).await?;
            assert!(load(&mut tx, &dir, &mut keys).await.is_err());
            assert_eq!(keys.digest("session", "x"), web.digest("session", "x"));
            tx.rollback().await?;
        }
        Ok(())
    }

    async fn login(app: &App, device: &str) -> Result<HeaderMap> {
        let token = crypto::token();
        let time = now();
        sqlx::query("INSERT INTO devices(id,user_id,created_at) SELECT ?,id,? FROM users")
            .bind(device)
            .bind(time)
            .execute(&app.store.db)
            .await?;
        sqlx::query("INSERT INTO web_sessions SELECT ?,id,?,?,? FROM users")
            .bind(app.store.keys.digest("session", &token))
            .bind(device)
            .bind(time)
            .bind(time + 600.0)
            .execute(&app.store.db)
            .await?;
        let mut headers = HeaderMap::new();
        headers.insert(
            COOKIE,
            format!("__Host-rc-login-{}={token}", app.cfg.port).parse()?,
        );
        Ok(headers)
    }

    async fn close(app: App) {
        app.writer.close().await;
        app.store.db.close().await;
        app.store.personal.close().await;
    }

    #[tokio::test]
    async fn exclusive_atomic_rotation_revokes_once_and_invalidates_old_identities() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        let dir = tmp.path().join("profile");
        let path = dir.join(DB_FILE);
        let config = || {
            Config::load(&Cli::parse_from([
                "rc",
                "--data-dir",
                dir.to_str().unwrap(),
            ]))
        };
        let cfg = config()?;
        let (store, _) = Store::prepare(&cfg, false, true).await?;
        let root = fs::read(dir.join("session-key"))?;
        let app = App::assemble(cfg, store)?;
        let old = login(&app, "first").await?;
        login(&app, "second").await?;
        let identity = auth::identity(&app, &old).await.unwrap().unwrap();
        sqlx::raw_sql(
            "INSERT INTO devices(id,user_id,created_at,revoked_at) SELECT 'past',id,1,2 FROM users;
             INSERT INTO central_push_subscriptions SELECT 'first',id,'endpoint','data' FROM users;
             CREATE TRIGGER interrupt BEFORE INSERT ON audit WHEN NEW.action='web_sessions.rotate'
               BEGIN SELECT RAISE(ABORT,'private-fixture'); END;",
        )
        .execute(&app.store.db)
        .await?;
        assert!(
            rotate(&path, 1)
                .await
                .unwrap_err()
                .to_string()
                .contains("already in use")
        );
        close(app).await;

        let before = fs::read(&path)?;
        for version in [0, -1, 2, MAX_VERSION, i64::MAX, 1] {
            let error = rotate(&path, version).await.unwrap_err();
            assert!(!format!("{error:#}").contains("private-fixture"));
            assert!(fs::read(&path)? == before);
        }
        let db = pool(&path, false, false).await?;
        // Keep the fixture DDL on one connection so each CREATE observes
        // the preceding DROP before SQLite resolves the trigger name.
        let mut ddl = db.acquire().await?;
        sqlx::raw_sql("DROP TRIGGER interrupt")
            .execute(&mut *ddl)
            .await?;
        for sql in [
            "CREATE TRIGGER interrupt BEFORE INSERT ON revocations BEGIN SELECT RAISE(IGNORE); END",
            "CREATE TRIGGER interrupt BEFORE DELETE ON central_push_subscriptions BEGIN SELECT RAISE(IGNORE); END",
            "CREATE TRIGGER interrupt BEFORE INSERT ON audit BEGIN SELECT RAISE(IGNORE); END",
        ] {
            sqlx::raw_sql(sql).execute(&mut *ddl).await?;
            let before = fs::read(&path)?;
            assert!(rotate(&path, 1).await.is_err());
            assert!(fs::read(&path)? == before);
            sqlx::raw_sql("DROP TRIGGER interrupt")
                .execute(&mut *ddl)
                .await?;
        }
        drop(ddl);
        db.close().await;
        {
            let _backup = super::super::snapshot::lock(&dir)?;
            assert!(rotate(&path, 1).await.is_err());
        }
        assert_eq!(
            rotate(&path, 1).await?,
            json!({"version": 2, "revokedDevices": 2})
        );
        assert!(root == fs::read(dir.join("session-key"))?);
        let cfg = config()?;
        let (mut store, _) = Store::prepare(&cfg, false, false).await?;
        load(&mut *store.db.acquire().await?, &dir, &mut store.keys).await?;
        let app = App::assemble(cfg, store)?;
        assert!(auth::identity(&app, &old).await.unwrap().is_none());
        assert!(
            identity
                .validate(&mut *app.store.db.acquire().await?, true)
                .await
                .is_err()
        );
        let result: bool = sqlx::query_scalar(
            "SELECT (SELECT count(*) FROM devices WHERE revoked_at IS NOT NULL)=3
                AND (SELECT revoked_at FROM devices WHERE id='past')=2
                AND (SELECT count(*) FROM revocations WHERE kind='device')=2
                AND NOT EXISTS(SELECT 1 FROM central_push_subscriptions)
                AND NOT EXISTS(SELECT 1 FROM web_sessions)
                AND (SELECT count(*) FROM audit WHERE action='web_sessions.rotate'
                    AND user_id IS NULL AND device_id IS NULL AND outcome='success'
                    AND seq IS NOT NULL AND event_key IS NOT NULL)=1",
        )
        .fetch_one(&app.store.db)
        .await?;
        assert!(result);
        let fresh = login(&app, "later").await?;
        assert!(auth::identity(&app, &fresh).await.unwrap().is_some());
        close(app).await;
        let after = fs::read(&path)?;
        assert_eq!(
            rotate(&path, 1).await?,
            json!({"version": 2, "revokedDevices": 0})
        );
        assert!(fs::read(&path)? == after);
        assert_eq!(
            rotate(&path, 2).await?,
            json!({"version": 3, "revokedDevices": 1})
        );
        assert!(rotate(&path, 1).await.is_err());

        let db = pool(&path, false, false).await?;
        sqlx::query("UPDATE web_auth_key SET version=4")
            .execute(&db)
            .await?;
        db.close().await;
        let damaged = fs::read(&path)?;
        for expected in [3, 4] {
            assert!(rotate(&path, expected).await.is_err());
            assert!(fs::read(&path)? == damaged);
        }
        Ok(())
    }

    #[tokio::test]
    async fn last_version_is_readable_by_backup_and_rejects_a_swapped_root() -> Result<()> {
        use super::super::{SCHEMA, backup};

        let tmp = tempfile::tempdir()?;
        let dir = tmp.path().join("state");
        let cfg = Config::load(&Cli::parse_from([
            "rc",
            "--data-dir",
            dir.to_str().unwrap(),
        ]))?;
        let (store, _) = Store::prepare(&cfg, false, true).await?;
        let path = dir.join(DB_FILE);
        let (nonce, wrapped) = wrap(&store.keys, MAX_VERSION - 1)?;
        sqlx::query("INSERT INTO web_auth_key VALUES(1,?,?,?)")
            .bind(MAX_VERSION - 1)
            .bind(nonce.as_slice())
            .bind(wrapped)
            .execute(&store.db)
            .await?;
        store.db.close().await;
        store.personal.close().await;
        drop(store);
        for _ in 0..2 {
            assert_eq!(
                rotate(&path, MAX_VERSION - 1).await?,
                json!({"version": MAX_VERSION, "revokedDevices": 0})
            );
        }
        assert!(rotate(&path, MAX_VERSION).await.is_err());
        let backups = dir.join("backups");
        platform::create_dir(&backups)?;
        let stage = backups.join("rotated");
        platform::create_dir(&stage)?;
        let before = fs::read(&path)?;
        platform::write_new(&stage.join(DB_FILE), &before)?;
        assert_eq!(backup::seal(&dir, &stage).await?, SCHEMA);
        assert_eq!(
            backup::verify(&stage, &dir.join("backup-key")).await?,
            SCHEMA
        );

        // Even a matching installation marker cannot authenticate an existing
        // Web key under a different root. A retry must reject it too.
        let other = Zeroizing::new(crypto::random::<32>());
        fs::write(dir.join("session-key"), other.as_slice())?;
        assert!(rotate(&path, MAX_VERSION - 1).await.is_err());
        fs::write(
            dir.join(MARKER),
            Secrets::state_stamp(other.as_slice(), MARKER)?,
        )?;
        let mut wrong = installed_keys(&dir)?;
        let db = pool(&path, false, true).await?;
        assert!(
            load(&mut *db.acquire().await?, &dir, &mut wrong)
                .await
                .is_err()
        );
        db.close().await;
        assert!(rotate(&path, MAX_VERSION - 1).await.is_err());
        assert!(fs::read(&path)? == before);
        Ok(())
    }
}
