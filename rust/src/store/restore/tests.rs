use super::*;
use crate::{
    config::{Cli, Config},
    store::{Store, pool, reconciliation},
};
use clap::Parser;
use std::fs;

#[derive(Parser)]
struct Options {
    #[command(flatten)]
    restore: StageRestore,
}

fn request(directory: &Path, target: &Path) -> StageRestore {
    StageRestore {
        backup_dir: directory.to_owned(),
        restore_dir: Some(target.to_owned()),
        recovery_key: None,
        dry_run: false,
        upgrade: false,
        python_backup: false,
    }
}

fn config(dir: &Path) -> Result<Config> {
    let cli = Cli::try_parse_from(["rc", "--data-dir", dir.to_str().unwrap()])?;
    Config::load(&cli)
}

async fn native(root: &Path) -> Result<(PathBuf, PathBuf)> {
    let dir = root.join("state");
    let (store, _) = Store::prepare(&config(&dir)?, false, true).await?;
    sqlx::raw_sql(
        "CREATE TABLE sample(data BLOB);
         INSERT INTO sample VALUES(zeroblob(2097152));
         INSERT INTO devices(id,user_id,created_at) SELECT 'dev',id,1 FROM users;
         INSERT INTO web_sessions SELECT 'login',id,'dev',1,2 FROM users;
         INSERT INTO central_push_subscriptions SELECT 'dev',id,'endpoint','{}' FROM users;
         INSERT INTO targets(id,workspace_id,label,kind,status,created_at)
            SELECT 'target',id,'fixture','ssh','unconfigured',1 FROM workspaces;
         INSERT INTO target_grants SELECT id,'target',owner_id,'owner' FROM workspaces;
         INSERT INTO approved_bindings SELECT 'binding',id,owner_id,'fixture','127.0.0.1',22,
            'fixture','/fixture/control','synthetic',1,'target',1 FROM workspaces;
         INSERT INTO target_credentials SELECT 'target','binding',id,owner_id,1,'public_only',
            'fixture',NULL,NULL,1,1 FROM workspaces;
         INSERT INTO candidate_credentials VALUES ('target','candidate',1,'fixture',X'00',X'01',1);
         INSERT INTO account_tickets SELECT 'invite','invite','new',NULL,id,'digest',1 FROM users;
         INSERT INTO account_recovery SELECT id,'proof','question','answer' FROM users;
         INSERT INTO central_operations(target_id,workspace_id,user_id,operation_id,thread_id,action,
            fingerprint,state,created_at,updated_at)
            SELECT 'target',id,owner_id,state,'thread',
              CASE WHEN state='awaiting_confirmation' THEN 'interaction' ELSE 'archive' END,
              'fixture',state,1,1
            FROM workspaces CROSS JOIN (SELECT 'confirmed' AS state UNION ALL SELECT 'submitting'
            UNION ALL SELECT 'awaiting_confirmation' UNION ALL SELECT 'unknown');"
    ).execute(&store.db).await?;
    sqlx::query("INSERT INTO appearance VALUES('fixture','member','{}')")
        .execute(&store.personal)
        .await?;
    let archive = snapshot::create(&dir.join(DB_FILE)).await?;
    store.db.close().await;
    store.personal.close().await;
    Ok((dir, archive))
}

fn scratch() -> Result<(tempfile::TempDir, PathBuf)> {
    let tmp = tempfile::tempdir()?;
    #[cfg(unix)]
    let root = tmp.path().canonicalize()?;
    #[cfg(windows)]
    let root = tmp.path().to_owned();
    Ok((tmp, root))
}

#[test]
fn arguments_require_an_explicit_archive_and_destination_for_publication() {
    for flags in [
        vec!["rc"],
        vec!["rc", "--dry-run"],
        vec!["rc", "--backup-dir", "fixture"],
        vec!["rc", "--backup-dir", "fixture", "--apply"],
    ] {
        assert!(Options::try_parse_from(flags).is_err());
    }
    for flag in ["--upgrade", "--upgrade-schema"] {
        let args =
            Options::try_parse_from(["rc", "--backup-dir", "fixture", "--dry-run", flag]).unwrap();
        assert!(args.restore.upgrade && args.restore.dry_run);
    }
}

#[tokio::test]
async fn interrupted_operations_on_departure_are_scoped_to_one_user_and_action() -> Result<()> {
    let (_tmp, root) = scratch()?;
    let (source, _) = native(&root).await?;
    let database = pool(&source.join(DB_FILE), false, false).await?;
    let mut tx = database.begin().await?;
    let owner: String = sqlx::query_scalar("SELECT user_id FROM central_operations LIMIT 1")
        .fetch_one(&mut *tx)
        .await?;
    sqlx::query("UPDATE central_operations SET state='awaiting_confirmation' WHERE operation_id='confirmed'")
        .execute(&mut *tx)
        .await?;
    crate::store::settle_interrupted(&mut tx, SCHEMA, 2.0, Some("other")).await?;
    crate::store::settle_interrupted(&mut tx, SCHEMA, 3.0, Some(&owner)).await?;
    let changed: Vec<String> = sqlx::query_scalar(
        "SELECT operation_id FROM central_operations WHERE state='unknown' AND updated_at=3 ORDER BY operation_id",
    )
    .fetch_all(&mut *tx)
    .await?;
    assert_eq!(changed, ["awaiting_confirmation", "submitting"]);
    let invalid: bool = sqlx::query_scalar(
        "SELECT state='awaiting_confirmation' AND updated_at=1 FROM central_operations WHERE operation_id='confirmed'",
    )
    .fetch_one(&mut *tx)
    .await?;
    assert!(invalid);
    Ok(())
}

#[tokio::test]
async fn restart_preserves_an_impossible_batch_confirmation_and_blocks_restore() -> Result<()> {
    let (_tmp, root) = scratch()?;
    let (source, _) = native(&root).await?;
    let db = pool(&source.join(DB_FILE), false, false).await?;
    sqlx::raw_sql(
        "UPDATE central_operations SET action='archive' WHERE state='awaiting_confirmation';
         INSERT INTO central_batches
         SELECT 'target','batch',id,owner_id,'dev','account','epoch','executor',
                'archive','fixture',1,1 FROM workspaces;
         INSERT INTO central_batch_members VALUES
           ('target','batch',0,'thread','awaiting_confirmation','fixture','admitted',1);",
    )
    .execute(&db)
    .await?;
    db.close().await;
    let (store, _) = Store::prepare(&config(&source)?, false, true).await?;
    let pending: Vec<String> = sqlx::query_scalar(
        "SELECT operation_id FROM central_operations WHERE state IN ('submitting','awaiting_confirmation')",
    )
    .fetch_all(&store.db)
    .await?;
    assert_eq!(pending, ["awaiting_confirmation"]);
    let archive = snapshot::create(&source.join(DB_FILE)).await?;
    drop(store);
    let destination = root.join("restored");
    let error = request(&archive, &destination).run().await.unwrap_err();
    assert!(format!("{error:#}").contains("pending"), "{error:#}");
    assert!(!destination.exists());
    Ok(())
}

#[tokio::test]
async fn native_restore_revokes_local_access_preserves_history_and_stays_blocked() -> Result<()> {
    let (_tmp, root) = scratch()?;
    let (source, archive) = native(&root).await?;
    let destination = root.join("restored");
    let original = fs::read(source.join(DB_FILE))?;
    let saved = fs::read(archive.join(DB_FILE))?;
    for upgrade in [false, true] {
        let mut rehearsal = request(&archive, &destination);
        rehearsal.dry_run = true;
        rehearsal.upgrade = upgrade;
        assert_eq!(rehearsal.run().await?["restoreVerified"], true);
        assert!(!destination.exists());
    }
    let result = request(&archive, &destination).run().await?;
    assert_eq!(result["personalCopied"], true);
    assert_eq!(result["authorization"], "isolated");
    assert_eq!(
        inspect(&destination).await?,
        json!({"authorization":"isolated"})
    );
    let mut db = key_status::open(&destination.join(DB_FILE)).await?;
    let clean:bool = sqlx::query_scalar(
        "SELECT (SELECT length(data) FROM sample)=2097152
         AND (SELECT count(*) FROM devices WHERE revoked_at IS NOT NULL)=1
         AND NOT EXISTS(SELECT 1 FROM web_sessions)
         AND NOT EXISTS(SELECT 1 FROM central_push_subscriptions)
         AND NOT EXISTS(SELECT 1 FROM account_tickets)
         AND NOT EXISTS(SELECT 1 FROM account_recovery)
         AND NOT EXISTS(SELECT 1 FROM candidate_credentials)
         AND EXISTS(SELECT 1 FROM revocations WHERE kind='device' AND object_id='dev')
         AND EXISTS(SELECT 1 FROM target_credentials WHERE target_id='target')
         AND (SELECT count(*) FROM central_operations)=4
         AND (SELECT count(*) FROM central_operations WHERE state='unknown')=3
         AND EXISTS(SELECT 1 FROM central_operations WHERE operation_id='confirmed' AND state='confirmed' AND updated_at=1)"
    ).fetch_one(&mut db).await?;
    assert!(clean);
    assert!(Store::check_schema(&mut db, SCHEMA).await.is_err());
    db.close().await?;
    let mut personal = key_status::open(&destination.join(PERSONAL)).await?;
    let data: String = sqlx::query_scalar("SELECT data FROM appearance")
        .fetch_one(&mut personal)
        .await?;
    assert_eq!(data, "{}");
    personal.close().await?;
    for name in ["vault-key", "session-key", MARKER, backup::RECOVERY] {
        assert_eq!(
            fs::read(source.join(name))?,
            fs::read(destination.join(name))?
        );
    }
    let preview =
        reconciliation::preview(&source.join(DB_FILE), &destination.join(DB_FILE)).await?;
    assert_eq!(preview["conflicts"], json!([]));
    assert_eq!(preview["authorization"], "isolated");
    assert!(
        Store::prepare(&config(&destination)?, true, false)
            .await
            .is_err()
    );
    assert!(request(&archive, &destination).run().await.is_err());
    assert_eq!(fs::read(source.join(DB_FILE))?, original);
    assert_eq!(fs::read(archive.join(DB_FILE))?, saved);
    Ok(())
}

#[tokio::test]
async fn reject_substitution_missing_companions_and_untrusted_destinations() -> Result<()> {
    let (_tmp, root) = scratch()?;
    let (src, archive) = native(&root).await?;
    let dest = root.join("target");
    for path in [&src, &archive.join("nested"), &root.join("missing/child")] {
        assert!(request(&archive, path).run().await.is_err());
    }
    let other = root.join("unrelated");
    platform::create_dir(&other)?;
    let wrong = other.join("key");
    platform::write_new(&wrong, &[1; 32])?;
    let mut args = request(&archive, &dest);
    args.recovery_key = Some(wrong);
    assert!(args.run().await.is_err());
    let mut wrong_format = request(&archive, &dest);
    wrong_format.python_backup = true;
    assert!(wrong_format.run().await.is_err());
    let key = src.join(backup::RECOVERY);
    let verified = backup::unpack(&archive, &key).await?;
    {
        let stage = snapshot::Stage::new(&root, "restore")?;
        let copy = materialize::copy(&archive, &verified, &stage.path, SCHEMA, true).await?;
        fs::write(stage.path.join(PERSONAL), b"changed")?;
        assert!(copy.check(&stage.path, &verified, &key).is_err());
    }
    fs::remove_file(archive.join(PERSONAL))?;
    assert!(request(&archive, &dest).run().await.is_err());
    fs::remove_file(archive.join("rust-snapshot.json"))?;
    assert!(request(&archive, &dest).run().await.is_err());
    fs::write(archive.join(DB_FILE), b"changed")?;
    {
        let stage = snapshot::Stage::new(&root, "restore")?;
        assert!(verified.restore(&archive, &stage.path).is_err());
    }
    assert!(other.is_dir());
    assert_eq!(fs::read_dir(&root)?.count(), 2);
    assert!(!dest.exists());
    Ok(())
}

#[tokio::test]
async fn central_only_restoration_upgrades_only_on_request_and_rejects_foreign_triggers()
-> Result<()> {
    let (_tmp, root) = scratch()?;
    let state = root.join("old");
    let backups = state.join("backups");
    platform::create_dir(&state)?;
    platform::create_dir(&backups)?;
    platform::write_new(&state.join("session-key"), &[7; 32])?;
    let keys = backup::Keys::legacy(&state)?;
    let recovery = backup::recovery_key(&state)?;
    for foreign in [false, true] {
        let archive = backups.join(if foreign { "central-2" } else { "central-1" });
        platform::create_dir(&archive)?;
        let db = pool(&archive.join(DB_FILE), true, false).await?;
        let mut conn = db.acquire().await?;
        migrations::legacy_fixture(&mut conn, 21).await?;
        crate::store::insert_user(&mut conn, "fixture", "fixture", "admin").await?;
        sqlx::raw_sql(
            "CREATE TABLE restore_checkpoint(id INTEGER PRIMARY KEY,checkpoint TEXT,state TEXT);
            INSERT INTO restore_checkpoint VALUES(1,'old','released');
            INSERT INTO targets(id,workspace_id,label,kind,status,created_at)
                SELECT 'target',id,'fixture','ssh','unconfigured',1 FROM workspaces;
            INSERT INTO central_operations(target_id,workspace_id,user_id,operation_id,thread_id,action,
                fingerprint,state,created_at,updated_at)
                SELECT 'target',id,owner_id,'old','thread','archive','fixture','awaiting_confirmation',1,1
                FROM workspaces;",
        )
        .execute(&mut *conn)
        .await?;
        if foreign {
            sqlx::raw_sql("CREATE TRIGGER unexpected BEFORE DELETE ON web_sessions BEGIN SELECT RAISE(IGNORE); END")
                .execute(&mut *conn).await?;
        }
        let stream = backup::stream(&mut conn).await?;
        drop(conn);
        db.close().await;
        backup::seal_legacy(&archive, &keys, &recovery, 21, &stream).await?;
        let before = fs::read(archive.join(DB_FILE))?;
        for upgrade in [false, true] {
            let target = root.join(format!("new-{foreign}-{upgrade}"));
            let mut args = request(&archive, &target);
            args.upgrade = upgrade;
            let result = args.run().await;
            if foreign {
                assert!(result.is_err() && !target.exists());
                assert_eq!(fs::read_dir(&root)?.count(), 3);
            } else {
                let report = result?;
                assert_eq!(report["sourceSchema"], 21);
                assert_eq!(report["schema"], if upgrade { SCHEMA } else { 21 });
                assert_eq!(report["personalCopied"], false);
                assert!(!target.join(MARKER).exists() && !target.join(PERSONAL).exists());
                assert_eq!(inspect(&target).await?["authorization"], "isolated");
                let mut db = key_status::open(&target.join(DB_FILE)).await?;
                let changed: bool =
                    sqlx::query_scalar("SELECT checkpoint!='old' FROM restore_checkpoint")
                        .fetch_one(&mut db)
                        .await?;
                assert!(changed);
                let state: String = sqlx::query_scalar(
                    "SELECT state FROM central_operations WHERE operation_id='old'",
                )
                .fetch_one(&mut db)
                .await?;
                assert_eq!(state, "unknown");
                db.close().await?;
            }
            assert_eq!(fs::read(archive.join(DB_FILE))?, before);
        }
    }
    Ok(())
}

#[tokio::test]
async fn inspect_never_releases_or_creates_a_checkpoint() -> Result<()> {
    let (_tmp, root) = scratch()?;
    let state = root.join("inspection");
    platform::create_dir(&state)?;
    assert!(inspect(&state).await.is_err());
    assert!(!state.join(DB_FILE).exists());
    let db = pool(&state.join(DB_FILE), true, false).await?;
    let mut conn = db.acquire().await?;
    migrations::legacy_fixture(&mut conn, 18).await?;
    assert!(inspect(&state).await.is_err());
    sqlx::raw_sql(
        "CREATE TABLE restore_checkpoint(id INTEGER,checkpoint TEXT,state TEXT);
        INSERT INTO restore_checkpoint VALUES(1,'fixture','released')",
    )
    .execute(&mut *conn)
    .await?;
    let before = fs::read(state.join(DB_FILE))?;
    assert_eq!(inspect(&state).await?, json!({"authorization":"released"}));
    assert_eq!(fs::read(state.join(DB_FILE))?, before);
    sqlx::query("INSERT INTO restore_checkpoint VALUES(2,'second','isolated')")
        .execute(&mut *conn)
        .await?;
    assert!(inspect(&state).await.is_err());
    drop(conn);
    db.close().await;
    Ok(())
}
