use super::*;
use crate::store::{MARKER, insert_user, migrations, pool, prepare_personal};
use std::{fs, path::Path};

// Stop only our synthetic child after the rename, with an uncommitted
// journal. The progress callback never touches its SQLite connection.
#[cfg(target_os = "linux")]
#[tokio::test]
async fn process_death_after_rename_can_resume() -> Result<()> {
    use std::{
        os::unix::process::ExitStatusExt,
        process::{Command, Stdio},
        time::Instant,
    };
    const CHILD: &str = "CODEX_RC_TEST_VAULT_CUTOVER";
    if std::env::var_os(CHILD).is_some() {
        let root = std::env::current_dir()?;
        assert!(root.starts_with(std::env::temp_dir().canonicalize()?));
        let dir = root.join("private-fixture");
        assert!(backup::key(&dir.join("session-key"))?.as_slice() == [1; 32]);
        let path = dir.join(DB_FILE);
        let candidate = dir.join("vault-key.next-2");
        let journal = dir.join(format!("{DB_FILE}-journal"));
        let files = Profile::open(&path, 2).await?;
        let mut db = connection(&path).await?;
        db.lock_handle().await?.set_progress_handler(4, move || {
            if !candidate.exists() && journal.metadata().is_ok_and(|m| m.len() > 0) {
                std::thread::park_timeout(Duration::from_secs(10));
                return false;
            }
            true
        });
        run(&path, 1).rotate(&mut db, &files).await?;
        return Ok(());
    }
    let tmp = tempfile::tempdir()?;
    let path = fixture(tmp.path()).await?;
    assert_eq!(
        Rotate {
            one_batch: true,
            ..run(&path, 1)
        }
        .run()
        .await?,
        summary(1, 2)
    );
    let candidate = path.with_file_name("vault-key.next-2");
    let next = backup::key(&candidate)?;
    let journal = path.with_file_name(format!("{DB_FILE}-journal"));
    let mut child = Command::new(std::env::current_exe()?)
        .args([
            "--exact",
            "store::vault_rotation::tests::process_death_after_rename_can_resume",
        ])
        .current_dir(tmp.path())
        .env(CHILD, "1")
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()?;
    let start = Instant::now();
    let ready = loop {
        if !candidate.exists() && journal.metadata().is_ok_and(|m| m.len() > 0) {
            break true;
        }
        if start.elapsed() > Duration::from_secs(8) || !matches!(child.try_wait(), Ok(None)) {
            break false;
        }
        tokio::time::sleep(Duration::from_millis(5)).await;
    };
    let killed = child.kill();
    let status = child.wait()?;
    assert!(
        ready && killed.is_ok() && status.signal() == Some(libc::SIGKILL),
        "cutover reached={ready}, child status={status}"
    );
    assert!(backup::key(&path.with_file_name("vault-key"))? == next);
    assert_eq!(run(&path, 1).run().await?, summary(2, 0));
    assert_eq!(
        events(&path).await?,
        ["vault.rotate.begin", "vault.rotate.finish"]
    );
    Ok(())
}

#[tokio::test]
async fn empty_vault_still_requires_an_authenticated_marker_and_safe_files() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let db = fixture(tmp.path()).await?;
    edit(
        &db,
        "DELETE FROM target_passwords; DELETE FROM target_credentials;",
    )
    .await?;
    let active = db.with_file_name("vault-key");
    let candidate = db.with_file_name("vault-key.next-2");
    fs::hard_link(&active, &candidate)?;
    assert!(run(&db, 1).run().await.is_err());
    fs::remove_file(&candidate)?;
    #[cfg(unix)]
    {
        std::os::unix::fs::symlink(&active, &candidate)?;
        assert!(run(&db, 1).run().await.is_err());
        fs::remove_file(&candidate)?;
    }
    assert!(events(&db).await?.is_empty());
    let result = Rotate {
        one_batch: true,
        ..run(&db, 1)
    }
    .run()
    .await?;
    assert_eq!(result, summary(2, 0));
    assert_eq!(
        events(&db).await?,
        ["vault.rotate.begin", "vault.rotate.finish"]
    );
    let key = backup::key(&active)?;
    edit(&db, "DELETE FROM vault_metadata").await?;
    assert!(run(&db, 1).run().await.is_err());
    assert!(run(&db, 2).run().await.is_err());
    assert!(!db.with_file_name("vault-key.next-3").exists());
    assert!(key == backup::key(&active)?);
    Ok(())
}

#[tokio::test]
async fn blocked_updates_cannot_report_an_incomplete_batch_as_progress() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let db = fixture(tmp.path()).await?;
    edit(
        &db,
        "CREATE TRIGGER ignore_candidate BEFORE UPDATE ON candidate_credentials
                  BEGIN SELECT RAISE(IGNORE); END",
    )
    .await?;
    assert!(
        Rotate {
            batch_size: 2,
            one_batch: true,
            ..run(&db, 1)
        }
        .run()
        .await
        .is_err()
    );
    let mut reader = key_status::open(&db).await?;
    assert_eq!(State::read(&mut reader).await?.status.remaining, 3);
    reader.close().await?;
    edit(&db, "DROP TRIGGER ignore_candidate").await?;
    assert_eq!(
        Rotate {
            batch_size: 2,
            one_batch: true,
            ..run(&db, 1)
        }
        .run()
        .await?,
        summary(1, 1)
    );
    assert_eq!(
        Rotate {
            one_batch: true,
            ..run(&db, 1)
        }
        .run()
        .await?,
        summary(2, 0)
    );
    Ok(())
}

#[tokio::test]
async fn revoked_bindings_stay_revoked_and_public_only_keys_are_not_migrated() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let db = fixture(tmp.path()).await?;
    edit(
        &db,
        "UPDATE approved_bindings SET enabled=0;
               UPDATE targets SET status='disabled';",
    )
    .await?;
    // Revocation removed the password, but retained the two private keys.
    assert_eq!(
        Rotate {
            one_batch: true,
            ..run(&db, 1)
        }
        .run()
        .await?,
        summary(1, 1)
    );
    assert_eq!(run(&db, 1).run().await?, summary(2, 0));
    let mut reader = key_status::open(&db).await?;
    let closed: bool = sqlx::query_scalar(
        "SELECT (SELECT enabled=0 FROM approved_bindings) AND (SELECT status='disabled' FROM targets)
         AND NOT EXISTS(SELECT 1 FROM target_passwords)
         AND (SELECT key_version=2 FROM target_credentials)
         AND (SELECT key_version=2 FROM candidate_credentials)
         AND EXISTS(SELECT 1 FROM revocations WHERE kind='binding' AND object_id='b')
         AND EXISTS(SELECT 1 FROM revocations WHERE kind='target' AND object_id='t')",
    ).fetch_one(&mut reader).await?;
    assert!(closed);
    reader.close().await?;
    edit(
        &db,
        "UPDATE target_credentials SET kind='public_only',nonce=NULL,ciphertext=NULL",
    )
    .await?;
    assert_eq!(run(&db, 2).run().await?, summary(3, 0));
    let mut reader = key_status::open(&db).await?;
    let preserved: bool = sqlx::query_scalar(
        "SELECT (SELECT key_version=2 AND ciphertext IS NULL AND public_key='first' FROM target_credentials)
            AND (SELECT key_version=3 FROM candidate_credentials)",
    ).fetch_one(&mut reader).await?;
    assert!(preserved);
    reader.close().await?;
    Ok(())
}

#[tokio::test]
async fn protected_profile_boundaries_and_atomic_audit() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let db = fixture(tmp.path()).await?;
    let dir = db.parent().unwrap();
    let personal = dir.join(PERSONAL);
    let prior = fs::read(&personal)?;
    let pending = dir.join("vault-key.next-2");
    assert!(run(&personal, 1).run().await.is_err());
    fs::write(&personal, b"broken")?;
    assert!(run(&db, 1).run().await.is_err());
    fs::write(&personal, prior)?;
    edit(
        &db,
        "CREATE TABLE restore_checkpoint(id INTEGER PRIMARY KEY,checkpoint TEXT,state TEXT);
              INSERT INTO restore_checkpoint VALUES(1,'fixture','isolated')",
    )
    .await?;
    assert!(run(&db, 1).run().await.is_err());
    edit(
        &db,
        "UPDATE restore_checkpoint SET state='released';
              UPDATE target_passwords SET key_version=3",
    )
    .await?;
    assert!(run(&db, 1).run().await.is_err());
    assert!(!pending.exists());
    edit(
        &db,
        "UPDATE target_passwords SET key_version=1;
              CREATE TRIGGER deny BEFORE INSERT ON audit WHEN NEW.action='vault.rotate.begin'
              BEGIN SELECT RAISE(IGNORE); END",
    )
    .await?;
    let before = fs::read(&db)?;
    assert!(run(&db, 1).run().await.is_err());
    assert!(fs::read(&db)? == before);
    let staged = backup::key(&pending)?;
    assert!(events(&db).await?.is_empty());
    edit(&db, "DROP TRIGGER deny").await?;
    assert_eq!(run(&db, 1).run().await?, summary(2, 0));
    assert!(backup::key(&dir.join("vault-key"))? == staged);
    let mut reader = key_status::open(&db).await?;
    let retained: bool = sqlx::query_scalar(
        "SELECT (SELECT checkpoint='fixture' AND state='released' FROM restore_checkpoint)
          AND (SELECT code_digest='recovery-fixture' FROM account_recovery)
          AND (SELECT revoked_at IS NULL FROM devices) AND (SELECT count(*)=1 FROM web_sessions)",
    )
    .fetch_one(&mut reader)
    .await?;
    assert!(retained);
    reader.close().await?;
    Ok(())
}

#[tokio::test]
async fn rejects_wrong_keys_versions_and_competing_locks() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let db = fixture(tmp.path()).await?;
    let dir = db.parent().unwrap();
    let pending = dir.join("vault-key.next-2");
    let key = dir.join("vault-key");
    let before = fs::read(&db)?;
    for version in [0, -1, 2, 1_i64 << 31] {
        assert!(run(&db, version).run().await.is_err());
    }
    for batch_size in [-1, 0, 1001] {
        assert!(
            Rotate {
                batch_size,
                ..run(&db, 1)
            }
            .run()
            .await
            .is_err()
        );
    }
    let lock = platform::lock(dir)?;
    assert!(run(&db, 1).run().await.is_err());
    drop(lock);
    let lock = snapshot::lock(dir)?;
    assert!(run(&db, 1).run().await.is_err());
    drop(lock);
    assert!(!pending.exists());
    fs::write(&key, [8; 32])?;
    assert!(run(&db, 1).run().await.is_err());
    fs::write(&key, [2; 32])?;
    platform::write_new(&pending, &[1; 32])?;
    for duplicate in [1, 2, 3] {
        fs::write(&pending, [duplicate; 32])?;
        assert!(run(&db, 1).run().await.is_err());
    }
    assert!(before == fs::read(&db)?);
    assert!(events(&db).await?.is_empty());
    fs::write(&pending, [4; 32])?;
    assert_eq!(
        Rotate {
            one_batch: true,
            ..run(&db, 1)
        }
        .run()
        .await?,
        summary(1, 2)
    );
    let started = fs::read(&db)?;
    fs::write(&pending, [5; 32])?;
    assert!(
        Rotate {
            renew_window: true,
            ..run(&db, 1)
        }
        .run()
        .await
        .is_err()
    );
    fs::remove_file(&pending)?;
    assert!(run(&db, 1).run().await.is_err());
    platform::write_new(&pending, &[4; 32])?;
    fs::write(&key, [8; 32])?;
    assert!(
        Rotate {
            renew_window: true,
            ..run(&db, 1)
        }
        .run()
        .await
        .is_err()
    );
    assert!(fs::read(&db)? == started);
    fs::write(&key, [2; 32])?;
    assert_eq!(run(&db, 1).run().await?, summary(2, 0));
    assert!(backup::key(&key)?.as_slice() == [4; 32]);
    Ok(())
}

#[tokio::test]
async fn authentication_failure_rolls_back_whole_batch_and_never_switches_key() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let db = fixture(tmp.path()).await?;
    edit(
        &db,
        "UPDATE target_passwords SET ciphertext=randomblob(length(ciphertext))",
    )
    .await?;
    assert!(
        Rotate {
            batch_size: 1000,
            ..run(&db, 1)
        }
        .run()
        .await
        .is_err()
    );
    let mut reader = key_status::open(&db).await?;
    assert_eq!(State::read(&mut reader).await?.status.remaining, 3);
    reader.close().await?;
    assert_eq!(events(&db).await?, ["vault.rotate.begin"]);
    assert!(backup::key(&db.with_file_name("vault-key"))?.as_slice() == [2; 32]);
    Ok(())
}

#[tokio::test]
async fn final_pass_authenticates_rows_moved_in_an_earlier_run() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let db = fixture(tmp.path()).await?;
    assert_eq!(
        Rotate {
            one_batch: true,
            ..run(&db, 1)
        }
        .run()
        .await?,
        summary(1, 2)
    );
    edit(&db, "UPDATE target_credentials SET public_key='changed'").await?;
    assert!(run(&db, 1).run().await.is_err());
    assert!(backup::key(&db.with_file_name("vault-key"))?.as_slice() == [2; 32]);
    let mut reader = key_status::open(&db).await?;
    assert_eq!(State::read(&mut reader).await?.status.remaining, 0);
    reader.close().await?;
    edit(&db, "UPDATE target_credentials SET public_key='first'").await?;
    assert_eq!(run(&db, 1).run().await?, summary(2, 0));
    Ok(())
}

async fn fixture(root: &Path) -> Result<PathBuf> {
    #[cfg(unix)]
    let root = root.canonicalize()?;
    let dir = root.join("private-fixture");
    platform::create_dir(&dir)?;
    platform::write_new(&dir.join("session-key"), &[1; 32])?;
    platform::write_new(&dir.join("vault-key"), &[2; 32])?;
    platform::write_new(&dir.join(backup::RECOVERY), &[3; 32])?;
    platform::write_new(
        &dir.join(MARKER),
        Secrets::state_stamp(&[1; 32], MARKER)?.as_bytes(),
    )?;
    let personal = pool(&dir.join(PERSONAL), true, false).await?;
    prepare_personal(&personal, true).await?;
    sqlx::query("INSERT INTO appearance VALUES ('w','u','{}')")
        .execute(&personal)
        .await?;
    personal.close().await;
    let path = dir.join(DB_FILE);
    let db = pool(&path, true, false).await?;
    let mut tx = db.begin().await?;
    migrations::initialize(&mut tx).await?;
    insert_user(&mut tx, "fixture", "synthetic", "admin").await?;
    let source = Secrets::new(&[1; 32], &[2; 32])?;
    let (nonce, proof) = source.seal(VAULT_CONTEXT, VAULT_MARK)?;
    sqlx::query("INSERT INTO vault_metadata VALUES (1,?,?)")
        .bind(nonce.as_slice())
        .bind(proof)
        .execute(&mut *tx)
        .await?;
    sqlx::raw_sql(
        "
        INSERT INTO users VALUES ('u','member','synthetic','user',1,1,0,NULL);
        INSERT INTO workspaces VALUES ('w','u','fixture');
        INSERT INTO memberships VALUES ('w','u','owner');
        INSERT INTO targets(id,workspace_id,label,kind,status,created_at)
            VALUES ('t','w','fixture','ssh','unconfigured',1);
        INSERT INTO target_grants VALUES ('w','t','u','owner');
        INSERT INTO approved_bindings VALUES
            ('b','w','u','fixture','127.0.0.1',22,'fixture','/fixture','host',1,'t',1);
        INSERT INTO account_recovery(user_id,code_digest) VALUES ('u','recovery-fixture');
        INSERT INTO devices(id,user_id,created_at) VALUES ('d','u',1);
        INSERT INTO web_sessions VALUES ('fixture','u','d',1,2);",
    )
    .execute(&mut *tx)
    .await?;
    for (statement, revision, public) in [
        (
            "INSERT INTO target_credentials VALUES ('t','b','w','u',1,'dedicated','first',?,?,1,1)",
            json!(1),
            "first",
        ),
        (
            "INSERT INTO candidate_credentials VALUES ('t','candidate',2,'second',?,?,1)",
            json!(2),
            "second",
        ),
        (
            "INSERT INTO target_passwords VALUES ('t','b','w','u','rev',?,?,1,1)",
            json!("rev"),
            "",
        ),
    ] {
        let fields = json!([
            "codex-rc:credential:v1",
            "b",
            "w",
            "u",
            "127.0.0.1",
            22,
            "fixture",
            "/fixture",
            "host",
            "t",
            revision,
            public
        ]);
        let prefix = if public.is_empty() {
            "codex-rc:ssh-password:v1:"
        } else {
            ""
        };
        let (nonce, data) =
            source.seal(format!("{prefix}{fields}").as_bytes(), b"private-fixture")?;
        sqlx::query(statement)
            .bind(nonce.as_slice())
            .bind(data)
            .execute(&mut *tx)
            .await?;
    }
    tx.commit().await?;
    db.close().await;
    Ok(path)
}

fn run(path: &Path, version: i64) -> Rotate {
    Rotate {
        database: path.into(),
        from_version: version,
        batch_size: 1,
        one_batch: false,
        renew_window: false,
    }
}

async fn edit(path: &Path, sql: &'static str) -> Result<()> {
    let db = pool(path, false, false).await?;
    sqlx::raw_sql(sql).execute(&db).await?;
    db.close().await;
    Ok(())
}

async fn events(path: &Path) -> Result<Vec<String>> {
    let mut db = key_status::open(path).await?;
    let actions = sqlx::query_scalar(
        "SELECT action FROM audit WHERE action LIKE 'vault.rotate.%' AND outcome='success'
         AND seq IS NOT NULL AND event_key IS NOT NULL ORDER BY seq",
    )
    .fetch_all(&mut db)
    .await?;
    db.close().await?;
    Ok(actions)
}

#[tokio::test]
async fn batches_expiry_renewal_and_interrupted_file_switch() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let db = fixture(tmp.path()).await?;
    let dir = db.parent().unwrap();
    let pending = dir.join("vault-key.next-2");
    let current = dir.join("vault-key");
    let personal = fs::read(dir.join(PERSONAL))?;
    let first = Rotate {
        one_batch: true,
        ..run(&db, 1)
    }
    .run()
    .await?;
    assert_eq!(first, json!({"version":1,"remaining":2,"complete":false}));
    let next = backup::key(&pending)?;
    assert!(next.as_slice() != [2; 32]);
    assert!(backup::key(&current)?.as_slice() == [2; 32]);
    edit(&db, "UPDATE vault_manifest SET decrypt_until=0").await?;
    assert!(run(&db, 1).run().await.is_err());
    edit(
        &db,
        "CREATE TRIGGER stop BEFORE INSERT ON audit WHEN NEW.action='vault.rotate.finish'
               BEGIN SELECT RAISE(ABORT,'private-fixture'); END",
    )
    .await?;
    let error = Rotate {
        renew_window: true,
        ..run(&db, 1)
    }
    .run()
    .await
    .unwrap_err();
    assert!(!format!("{error:#}").contains("private-fixture"));
    assert!(!pending.exists() && backup::key(&current)? == next);
    assert_eq!(
        events(&db).await?,
        ["vault.rotate.begin", "vault.rotate.extend"]
    );
    let mut reader = key_status::open(&db).await?;
    let state = State::read(&mut reader).await?;
    assert_eq!(state.status.pending_version, Some(2));
    assert_eq!(state.status.remaining, 0);
    assert_eq!(state.status.vault_version, 1);
    reader.close().await?;
    edit(&db, "DROP TRIGGER stop").await?;
    assert!(
        Rotate {
            renew_window: true,
            ..run(&db, 1)
        }
        .run()
        .await
        .is_err()
    );
    assert_eq!(run(&db, 1).run().await?, summary(2, 0));
    let before = fs::read(&db)?;
    assert_eq!(run(&db, 1).run().await?, summary(2, 0));
    assert_eq!(fs::read(&db)?, before);
    assert_eq!(
        events(&db).await?,
        [
            "vault.rotate.begin",
            "vault.rotate.extend",
            "vault.rotate.finish"
        ]
    );
    assert_eq!(run(&db, 2).run().await?, summary(3, 0));
    assert!(run(&db, 1).run().await.is_err());
    assert!(backup::key(&current)? != next);
    assert!(fs::read(dir.join(PERSONAL))? == personal);
    assert!(backup::key(&dir.join("session-key"))?.as_slice() == [1; 32]);
    assert!(backup::key(&dir.join(backup::RECOVERY))?.as_slice() == [3; 32]);
    Ok(())
}
