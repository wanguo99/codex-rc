use super::*;
use crate::config::Cli;
use clap::Parser;

fn private() -> Result<(tempfile::TempDir, Config)> {
    let tmp = tempfile::tempdir()?;
    let dir = tmp.path().join("bootstrap");
    platform::create_dir(&dir)?;
    let args = Cli::try_parse_from(["rc", "--data-dir", dir.to_str().unwrap()])?;
    Ok((tmp, Config::load(&args)?))
}

async fn admin(dir: &Path) -> Result<(String, String)> {
    let db = pool(&dir.join(DB_FILE), false, true).await?;
    let row = sqlx::query_as(
        "SELECT id,password_hash FROM users WHERE username='admin' AND must_change_password=1",
    )
    .fetch_one(&db)
    .await?;
    db.close().await;
    Ok(row)
}

async fn fail_display(config: &Config) -> Result<()> {
    let mut called = false;
    let result = Store::start(config, false, true, |initial| {
        let (_, password) = initial.expect("first run");
        for name in [INIT, READY, DB_FILE, PERSONAL] {
            assert!(
                !platform::read(&config.dir.join(name))?
                    .windows(password.len())
                    .any(|s| s == password.as_bytes())
            );
        }
        called = true;
        anyhow::bail!("terminal failed")
    })
    .await;
    assert!(called && result.is_err());
    assert!(!config.dir.join(MARKER).exists());
    Ok(())
}

#[tokio::test]
async fn resumes_after_keys_and_after_partial_tls_only_interactively() -> Result<()> {
    for tls_key in [false, true] {
        let (_tmp, cfg) = private()?;
        let dir = &cfg.dir;
        Setup::begin(&cfg)?;
        let session = crypto::random::<32>();
        let vault = crypto::random::<32>();
        platform::write_new(&dir.join(SESSION), &session)?;
        platform::write_new(&dir.join(VAULT), &vault)?;
        let (_, key) = tls::generate_loopback()?;
        if tls_key {
            platform::write_new(&cfg.key, key.as_bytes())?;
        }
        assert!(Store::prepare(&cfg, false, false).await.is_err());
        assert!(Store::prepare(&cfg, true, true).await.is_err());
        assert!(!dir.join(DB_FILE).exists() && !cfg.cert.exists());
        let (store, initial) = Store::prepare(&cfg, false, true).await?;
        let (id, password) = initial.context("missing initial credentials")?;
        assert!(platform::read(&dir.join(SESSION))?.as_slice() == session);
        assert!(platform::read(&dir.join(VAULT))?.as_slice() == vault);
        if tls_key {
            assert!(platform::read(&cfg.key)?.as_slice() == key.as_bytes());
        }
        let (owner, hash) = admin(dir).await?;
        assert_eq!(id, owner);
        assert!(crypto::verify_password(&hash, &password));
        drop(store);
        assert!(Store::prepare(&cfg, false, false).await?.1.is_none());
    }
    Ok(())
}

#[tokio::test]
async fn interrupted_display_or_publication_does_not_reissue_credentials() -> Result<()> {
    for published in 0..=2 {
        let (_tmp, cfg) = private()?;
        fail_display(&cfg).await?;
        let dir = &cfg.dir;
        let before = admin(dir).await?;
        let cert = platform::read(&cfg.cert)?;
        // Reproduce the durable snapshots after receipt, first image, both images.
        if published < 2 {
            fs::remove_file(dir.join(DB_FILE))?;
        }
        if published == 0 {
            fs::remove_file(dir.join(PERSONAL))?;
        }
        let mut notified = false;
        let store = Store::start(&cfg, false, true, |initial| {
            assert!(initial.is_none());
            notified = true;
            Ok(())
        })
        .await?;
        assert!(notified);
        assert!(admin(dir).await? == before);
        assert!(platform::read(&cfg.cert)? == cert);
        assert!(installed(dir)?);
        assert!(!dir.join(INIT).exists() && !dir.join(READY).exists());
        drop(store);
        Store::start(&cfg, false, false, |_| {
            panic!("installed account cannot be redisplayed")
        })
        .await?;
    }
    Ok(())
}

#[tokio::test]
async fn changed_material_receipt_or_database_stops_before_publication() -> Result<()> {
    let (_tmp, cfg) = private()?;
    fail_display(&cfg).await?;
    let dir = &cfg.dir;
    let before = admin(dir).await?;
    for name in [
        INIT, READY, SESSION, VAULT, "tls.key", "tls.crt", DB_FILE, PERSONAL,
    ] {
        let file = dir.join(name);
        let original = platform::read(&file)?;
        fs::write(&file, b"bad")?;
        assert!(Store::prepare(&cfg, false, true).await.is_err(), "{name}");
        assert!(fs::read(&file)? == b"bad");
        assert!(!dir.join(MARKER).exists());
        fs::write(&file, &*original)?;
    }
    assert!(admin(dir).await? == before);
    Ok(())
}

#[tokio::test]
async fn foreign_or_incomplete_state_is_not_a_bootstrap() -> Result<()> {
    for name in [
        DB_FILE,
        PERSONAL,
        SESSION,
        VAULT,
        ".portable-init",
        READY,
        "other",
    ] {
        let (_tmp, cfg) = private()?;
        let path = cfg.dir.join(name);
        platform::write_new(&path, b"unknown")?;
        assert!(Store::prepare(&cfg, false, true).await.is_err());
        assert_eq!(fs::read_dir(&cfg.dir)?.count(), 1);
        assert!(fs::read(path)? == b"unknown");
    }
    let (_tmp, cfg) = private()?;
    Setup::begin(&cfg)?;
    platform::write_new(&cfg.dir.join(DB_FILE), b"unknown")?;
    assert!(Store::prepare(&cfg, false, true).await.is_err());
    assert!(!cfg.dir.join(SESSION).exists());
    Ok(())
}

#[tokio::test]
async fn validates_installed_database_before_writes_and_rejects_quarantine() -> Result<()> {
    let (_tmp, cfg) = private()?;
    let (store, _) = Store::prepare(&cfg, false, true).await?;
    let path = cfg.dir.join(DB_FILE);
    store.db.close().await;
    store.personal.close().await;
    drop(store);
    for sql in [
        "PRAGMA user_version=24",
        "PRAGMA user_version=26",
        "PRAGMA application_id=1",
        "DELETE FROM vault_metadata",
        "UPDATE vault_manifest SET pending=2",
        "CREATE TABLE restore_checkpoint(id INTEGER,checkpoint TEXT,state TEXT);INSERT INTO restore_checkpoint VALUES(1,'test','isolated')",
    ] {
        let original = platform::read(&path)?;
        let db = pool(&path, false, false).await?;
        sqlx::raw_sql(sql).execute(&db).await?;
        db.close().await;
        let changed = platform::read(&path)?;
        assert!(Store::prepare(&cfg, true, false).await.is_err(), "{sql}");
        assert!(Store::prepare(&cfg, false, false).await.is_err(), "{sql}");
        assert!(platform::read(&path)? == changed);
        if sql.starts_with("CREATE") {
            assert!(Store::audit_db(&path).await.is_err());
            let db = pool(&path, false, false).await?;
            sqlx::query("UPDATE restore_checkpoint SET state='released'")
                .execute(&db)
                .await?;
            db.close().await;
            Store::prepare(&cfg, true, false).await?;
            break;
        }
        fs::write(&path, &*original)?;
    }
    Ok(())
}

#[tokio::test]
async fn accepts_private_scratch_sidecars_without_adopting_or_removing_them() -> Result<()> {
    let (_tmp, cfg) = private()?;
    let name = format!(".private-write-{}", uuid::Uuid::new_v4().simple());
    for suffix in ["", "-journal", "-wal", "-shm"] {
        platform::write_new(&cfg.dir.join(format!("{name}{suffix}")), b"orphan")?;
    }
    for invalid in [
        ".private-write-x-wal",
        ".private-write-00000000000000000000000000000000-wal-shm",
        "central.sqlite3-journal",
    ] {
        assert!(!scratch(invalid));
    }
    let (_store, initial) = Store::prepare(&cfg, false, true).await?;
    assert!(initial.is_some());
    for suffix in ["", "-journal", "-wal", "-shm"] {
        assert_eq!(
            fs::read(cfg.dir.join(format!("{name}{suffix}")))?,
            b"orphan"
        );
    }
    Ok(())
}

#[tokio::test]
async fn interrupted_marker_cleanup_never_replays_the_password() -> Result<()> {
    let (_tmp, cfg) = private()?;
    fail_display(&cfg).await?;
    let dir = &cfg.dir;
    let before = admin(dir).await?;
    let stamp = Secrets::state_stamp(&platform::read(&dir.join(SESSION))?, MARKER)?;
    platform::write_new(&dir.join(MARKER), stamp.as_bytes())?;
    fs::remove_file(dir.join(READY))?;
    assert!(Store::prepare(&cfg, false, false).await.is_err());
    assert!(Store::prepare(&cfg, false, true).await?.1.is_none());
    assert!(installed(dir)? && admin(dir).await? == before);
    Ok(())
}
