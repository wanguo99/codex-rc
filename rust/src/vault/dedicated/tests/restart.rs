//! Exercise the same store, credential transactions and offline commands used
//! by the service, without dialing the synthetic SSH destinations.
use super::*;
use crate::store::{restore, snapshot, vault_rotation};
use anyhow::Result;
use std::path::Path as Directory;

const DB: &str = "central.sqlite3";

#[derive(Parser)]
struct RotationArgs {
    #[command(flatten)]
    command: vault_rotation::Rotate,
}

#[derive(Parser)]
struct RestoreArgs {
    #[command(flatten)]
    command: restore::StageRestore,
}

async fn rotate(dir: &Directory, version: i64, pause: bool) -> Result<Value> {
    let database = dir.join(DB);
    let from = version.to_string();
    let mut args = vec![
        "rc",
        "--database",
        database.to_str().unwrap(),
        "--from-version",
        &from,
    ];
    if pause {
        args.extend(["--batch-size", "1", "--one-batch"]);
    }
    RotationArgs::try_parse_from(args)?.command.run().await
}

fn config(dir: &Directory) -> Result<Config> {
    Config::load(&Cli::try_parse_from([
        "rc",
        "--data-dir",
        dir.to_str().unwrap(),
    ])?)
}

async fn start(dir: &Directory, version: i64) -> Result<App> {
    let cfg = config(dir)?;
    let store = Store::open(&cfg, false).await?;
    assert_eq!(store.vault_version, version);
    App::assemble(cfg, store)
}

async fn stop(app: App) {
    test_support::close(&app).await;
}

async fn remember(app: &App, user: &User, target: &str) -> Result<(Proof, String)> {
    let t = targets::get(app, user, target).await.unwrap();
    let proof = Input::Password {
        operation_id: uuid::Uuid::new_v4(),
        password: Zeroizing::new(crate::crypto::token()),
        remember: true,
    }
    .resolve(app, user, &t)
    .await
    .unwrap();
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    let saved = save(app, &mut tx, &t, &proof).await.unwrap().unwrap();
    t.attempt(&mut tx, &proof.op, None).await.unwrap();
    tx.commit().await?;
    Ok((proof, saved))
}

async fn password(app: &App, user: &User, target: &str, original: &Proof, revision: &str) -> Proof {
    let t = targets::get(app, user, target).await.unwrap();
    assert!(t.password.as_deref() == Some(revision));
    let proof = Input::saved(&t, uuid::Uuid::new_v4())
        .unwrap()
        .resolve(app, user, &t)
        .await
        .unwrap();
    assert!(matches!((&proof.credential, &original.credential),
        (Credential::Password(read),Credential::Password(expected)) if read == expected));
    proof
}

async fn candidate(app: &App, user: &User, target: &str) -> (Value, Proof) {
    let Json(info) = prepare_rotation(
        State(app.clone()),
        user.clone(),
        Path(target.to_owned()),
        Json(Rotation {
            expected_revision: 1.try_into().unwrap(),
        }),
    )
    .await
    .unwrap();
    let t = targets::get(app, user, target).await.unwrap();
    let proof = Input::Candidate {
        operation_id: uuid::Uuid::new_v4(),
        candidate_id: info["id"].as_str().unwrap().parse().unwrap(),
        revision: 2,
    }
    .resolve(app, user, &t)
    .await
    .unwrap();
    (info, proof)
}

async fn check_key(
    app: &App,
    user: &User,
    target: &str,
    revision: i64,
    public: &str,
) -> Result<()> {
    let mut tx = app.store.db.begin().await?;
    let t = targets::lookup(&mut tx, user, target).await.unwrap();
    assert_eq!(t.dedicated.as_ref().unwrap().revision, revision);
    let key = load(app, &mut tx, &t, revision, None).await.unwrap();
    assert!(key.public_key().to_openssh()? == public);
    tx.commit().await?;
    Ok(())
}

#[tokio::test]
async fn versioned_password_keys_and_candidates_survive_restarts() -> Result<()> {
    let root = tempfile::tempdir()?;
    let dir = root.path().join("state");
    let (app, user) = test_support::setup(&dir).await?;
    let (target, public) = fixture(&app, &user, 31001).await?;
    let registered_key = new_key().public_key().to_openssh()?;
    let (other, _) = registered(&app, &user, 31002, Some(&registered_key)).await?;
    let (old, revision) = remember(&app, &user, &target).await?;
    let saved = password(&app, &user, &target, &old, &revision).await;
    let (info, previous) = candidate(&app, &user, &other).await;
    let before = targets::get(&app, &user, &target).await.unwrap();
    assert!(rotate(&dir, 1, false).await.is_err());
    stop(app).await;

    assert_eq!(rotate(&dir, 1, true).await?["remaining"], 2);
    assert!(Store::open(&config(&dir)?, false).await.is_err());
    assert!(snapshot::create(&dir.join(DB)).await.is_err());
    assert_eq!(rotate(&dir, 1, false).await?["version"], 2);
    Store::init_vault(&config(&dir)?).await?;
    let app = start(&dir, 2).await?;
    user.recheck(&app).await.unwrap();
    check_key(&app, &user, &target, 1, &public).await?;
    password(&app, &user, &target, &old, &revision).await;
    let current = targets::get(&app, &user, &target).await.unwrap();
    assert!(!before.same_recovery_grant(&current));
    let t = targets::get(&app, &user, &other).await.unwrap();
    assert!(t.dedicated.is_none());
    let (reused, proof) = candidate(&app, &user, &other).await;
    assert!(info == reused);
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    for (target, stale) in [(&current, &old), (&current, &saved), (&t, &previous)] {
        assert_eq!(stale.check_candidate(&mut tx, target).await, Err(STALE));
        assert_eq!(save(&app, &mut tx, target, stale).await, Err(STALE));
    }
    let historical: i64 =
        sqlx::query_scalar("SELECT key_version FROM target_credentials WHERE kind='public_only'")
            .fetch_one(&mut *tx)
            .await?;
    assert_eq!(historical, 1);
    proof.check_candidate(&mut tx, &t).await.unwrap();
    save(&app, &mut tx, &t, &proof).await.unwrap();
    tx.commit().await?;
    let promoted = info["publicKey"].as_str().unwrap();
    check_key(&app, &user, &other, 2, promoted).await?;

    let (updated, next_revision) = remember(&app, &user, &target).await?;
    let (third, generated) = fixture(&app, &user, 31003).await?;
    let (prepared, _) = candidate(&app, &user, &third).await;
    stop(app).await;
    assert_eq!(rotate(&dir, 2, false).await?["version"], 3);
    let app = start(&dir, 3).await?;
    password(&app, &user, &target, &updated, &next_revision).await;
    check_key(&app, &user, &other, 2, promoted).await?;
    check_key(&app, &user, &third, 1, &generated).await?;
    assert!(candidate(&app, &user, &third).await.0 == prepared);
    stop(app).await;
    Ok(())
}

#[tokio::test]
async fn mixed_versions_and_revoked_authority_fail_closed_after_rotation() -> Result<()> {
    let root = tempfile::tempdir()?;
    let dir = root.path().join("source");
    let db = dir.join(DB);
    let (app, original) = test_support::setup(&dir).await?;
    let (target, public) = fixture(&app, &original, 31001).await?;
    let (secret, revision) = remember(&app, &original, &target).await?;
    candidate(&app, &original, &target).await;
    stop(app).await;
    rotate(&dir, 1, false).await?;
    crate::store::web_rotation::rotate(&db, 1).await?;
    let app = start(&dir, 2).await?;
    assert!(original.recheck(&app).await.is_err());
    let user = test_support::login(&app, &original.id).await?;
    let saved = password(&app, &user, &target, &secret, &revision).await;
    let (_, pending) = candidate(&app, &user, &target).await;
    let t = targets::get(&app, &user, &target).await.unwrap();
    assert!(crate::vault::load(&app, &original, &t).await.is_err());
    for change in [
        "UPDATE vault_manifest SET active=3",
        "UPDATE vault_manifest SET pending=3",
        "UPDATE vault_manifest SET pending_check=X'00'",
    ] {
        let mut tx = app.store.db.begin().await?;
        sqlx::query(change).execute(&mut *tx).await?;
        let current = targets::lookup(&mut tx, &user, &target).await.unwrap();
        assert!(!t.matches(&current));
        assert!(current.dedicated.is_none() && current.password == t.password);
        assert!(!available_in(&app, &mut tx).await);
        assert_eq!(pending.check_candidate(&mut tx, &t).await, Err(STALE));
        assert!(save(&app, &mut tx, &t, &saved).await.is_err());
        assert!(save(&app, &mut tx, &t, &pending).await.is_err());
        assert!(writable(&app, &mut tx, &t).await.is_err());
        tx.rollback().await?;
    }
    let checked = Store::open(&config(&dir)?, true).await?;
    assert_eq!(checked.vault_version, 2);
    checked.db.close().await;
    checked.personal.close().await;
    for (statement, password_row) in [
        ("UPDATE target_passwords SET key_version=?", true),
        ("UPDATE target_credentials SET key_version=?", false),
        ("UPDATE candidate_credentials SET key_version=?", false),
    ] {
        sqlx::query(statement)
            .bind(1)
            .execute(&app.store.db)
            .await?;
        assert!(Store::open(&config(&dir)?, true).await.is_err());
        assert!(snapshot::create(&db).await.is_err());
        let mut tx = app.store.db.begin().await?;
        if password_row {
            assert!(writable(&app, &mut tx, &t).await.is_err());
            assert_eq!(save(&app, &mut tx, &t, &saved).await, Err(CANNOT_LOAD));
        } else {
            assert_eq!(pending.check_candidate(&mut tx, &t).await, Err(STALE));
            assert!(save(&app, &mut tx, &t, &pending).await.is_err());
        }
        tx.rollback().await?;
        sqlx::query(statement)
            .bind(2)
            .execute(&app.store.db)
            .await?;
    }
    check_key(&app, &user, &target, 1, &public).await?;
    let archive = snapshot::create(&db).await?;
    stop(app).await;
    assert_eq!(
        snapshot::verify(&archive, &dir.join("backup-key")).await?["restoreVerified"],
        true
    );
    let restored = root.path().join("restored");
    let stage = RestoreArgs::try_parse_from([
        "rc",
        "--backup-dir",
        archive.to_str().unwrap(),
        "--restore-dir",
        restored.to_str().unwrap(),
    ])?
    .command
    .run()
    .await?;
    assert_eq!(stage["authorization"], "isolated");
    for name in ["tls.crt", "tls.key"] {
        std::fs::copy(dir.join(name), restored.join(name))?;
    }
    assert!(Store::open(&config(&restored)?, false).await.is_err());
    assert!(rotate(&restored, 2, false).await.is_err());
    assert_eq!(
        restore::inspect(&restored).await?["authorization"],
        "isolated"
    );
    Ok(())
}
