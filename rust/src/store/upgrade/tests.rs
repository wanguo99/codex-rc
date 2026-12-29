use super::*;
use crate::store::{MARKER, pool};

async fn fixture(root: &Path, version: i64) -> Result<(PathBuf, PathBuf)> {
    #[cfg(unix)]
    let root = root.canonicalize()?;
    let source = root.join("old");
    platform::create_dir(&source)?;
    platform::write_new(&source.join("session-key"), &[7; 32])?;
    if version == 24 {
        platform::write_new(&source.join("vault-key"), &[8; 32])?;
    }
    let db = pool(&source.join(DB_FILE), true, false).await?;
    let mut conn = db.acquire().await?;
    migrations::legacy_fixture(&mut conn, version).await?;
    sqlx::raw_sql(
        "INSERT INTO users(id,username,password_hash,platform_role,enabled,created_at) VALUES
            ('admin','fixture-admin','fixture','admin',1,1),('u','member','fixture','user',1,1);
         INSERT INTO workspaces SELECT 'w-'||id,id,'fixture' FROM users;
         INSERT INTO memberships SELECT id,owner_id,'owner' FROM workspaces;
         INSERT INTO targets(id,workspace_id,label,kind,status,created_at)
            VALUES ('t','w-u','fixture','ssh','unconfigured',1);
         INSERT INTO target_grants VALUES ('w-u','t','u','owner');
         INSERT INTO central_operations(target_id,workspace_id,user_id,operation_id,thread_id,action,
            fingerprint,state,created_at,updated_at)
            VALUES ('t','w-u','u','op','thread','archive','fixture','unknown',1,1);
         INSERT INTO devices(id,user_id,created_at) VALUES ('dev','u',1);
         INSERT INTO web_sessions VALUES ('digest','u','dev',1,2);
         INSERT INTO account_tickets VALUES ('ticket','invite','invitee',NULL,'admin','fixture',1);
         INSERT INTO account_recovery(user_id,code_digest) VALUES ('u','code');",
    ).execute(&mut *conn).await?;
    drop(conn);
    db.close().await;
    Ok((source, root.join("new")))
}

#[tokio::test]
async fn preflight_requires_an_unchanged_isolated_database_before_publication() -> Result<()> {
    for case in ["released", "conflict", "one_grant", "clean"] {
        let tmp = tempfile::tempdir()?;
        let (src, dest) = fixture(tmp.path(), 24).await?;
        let mut original = Source::open(&src, false).await?;
        let (archive, verified) = original.backup(&src).await?;
        original.db.close().await?;
        let stage = snapshot::Stage::new(dest.parent().unwrap(), "rc-upgrade")?;
        restore::copy(&archive, &verified, &stage.path, true).await?;
        let staged = stage.path.join(DB_FILE);
        let clean = json!({
            "authorization":"isolated", "conflicts":[],
            "changes":{"disabledUsers":0, "departedUsers":0, "disabledTargets":0,
                       "revokedBindings":0, "removedGrants":0}
        });
        let mut expected = clean.clone();
        match case {
            "released" => {
                edit(
                    &stage.path,
                    "UPDATE restore_checkpoint SET state='released'",
                )
                .await?;
                expected["authorization"] = json!("released");
            }
            "conflict" => {
                edit(
                    &stage.path,
                    "UPDATE users SET password_hash='other' WHERE id='admin'",
                )
                .await?;
                expected["conflicts"] = json!(["account_credentials_or_role"]);
            }
            "one_grant" => {
                edit(&src, "DELETE FROM target_grants WHERE target_id='t'").await?;
                expected["changes"]["removedGrants"] = json!(1);
            }
            "clean" => {}
            _ => unreachable!(),
        }
        let source = src.join(DB_FILE);
        let before = (fs::read(&source)?, fs::read(&staged)?);
        assert_eq!(
            reconciliation::preview(&source, &staged).await?,
            expected,
            "{case}"
        );
        let result = preflight(&src, &stage.path).await;
        assert_eq!((fs::read(&source)?, fs::read(&staged)?), before);
        let private = stage.path.clone();
        if case == "clean" {
            assert_eq!(result?, clean);
            stage.publish_to(&dest)?;
            assert_eq!(preflight(&src, &dest).await?, clean);
        } else {
            assert!(
                result.unwrap_err().to_string().contains("manual review"),
                "{case}"
            );
            drop(stage);
            assert!(!dest.exists());
        }
        assert!(!private.exists());
        assert_eq!(
            snapshot::verify(&archive, &src.join(backup::RECOVERY)).await?["schema"],
            24
        );
    }
    Ok(())
}

#[tokio::test]
async fn changed_root_or_committed_revocation_stops_prior_snapshot_authority() -> Result<()> {
    let scratch = tempfile::tempdir()?;
    let (src, dest) = fixture(scratch.path(), 23).await?;
    let mut original = Source::open(&src, false).await?;
    let session = src.join("session-key");
    platform::replace_private(&session, &[9; 32])?;
    assert!(original.backup(&src).await.is_err());
    platform::replace_private(&session, &[7; 32])?;
    original.unchanged().await?;
    edit(&src, "UPDATE users SET enabled=0 WHERE id='u'").await?;
    assert!(original.backup(&src).await.is_err());
    original.db.close().await?;
    assert!(!src.join("backups").exists() && !dest.exists());
    Ok(())
}

async fn edit(dir: &Path, sql: &'static str) -> Result<()> {
    let db = pool(&dir.join(DB_FILE), false, false).await?;
    sqlx::raw_sql(sql).execute(&db).await?;
    db.close().await;
    Ok(())
}

#[tokio::test]
async fn upgrades_only_the_copy_and_rehearses_the_original_schema() -> Result<()> {
    for version in 21..=24 {
        let tmp = tempfile::tempdir()?;
        let (src, dest) = fixture(tmp.path(), version).await?;
        if version == 22 {
            edit(&src,"CREATE TABLE restore_checkpoint (id INTEGER PRIMARY KEY CHECK(id=1),checkpoint TEXT NOT NULL,state TEXT NOT NULL CHECK(state IN ('isolated','released')));
                       INSERT INTO restore_checkpoint VALUES(1,'previous','released');").await?;
        }
        let before = fs::read(src.join(DB_FILE))?;
        let result = prepare(&src, &dest).await?;
        assert_eq!(result["sourceSchema"], version);
        assert_eq!(result["schema"], SCHEMA);
        assert_eq!(result["authorization"], "isolated");
        assert_eq!(result["personalCopied"], false);
        assert_eq!(result["conflicts"], json!([]));
        let archive = src.join("backups").join(result["backup"].as_str().unwrap());
        let check = snapshot::verify(&archive, &src.join(backup::RECOVERY)).await?;
        assert_eq!(check["schema"], version);
        assert_eq!(check["restoreVerified"], true);
        assert_eq!(fs::read(src.join(DB_FILE))?, before);
        assert!(!dest.join(MARKER).exists());
        assert_eq!(dest.join("vault-key").exists(), version == 24);
        let mut staged = key_status::open(&dest.join(DB_FILE)).await?;
        assert!(Store::check_schema(&mut staged, SCHEMA).await.is_err());
        let retained: bool = sqlx::query_scalar(
           "SELECT (SELECT state FROM central_operations)='unknown'
             AND (SELECT count(*) FROM target_grants)=1
             AND (SELECT count(*) FROM restore_checkpoint WHERE state='isolated' AND checkpoint!='previous')=1
             AND (SELECT count(*) FROM devices WHERE revoked_at IS NOT NULL)=1
             AND NOT EXISTS(SELECT 1 FROM web_sessions)
             AND NOT EXISTS(SELECT 1 FROM account_tickets)
             AND NOT EXISTS(SELECT 1 FROM account_recovery)"
        ).fetch_one(&mut staged).await?;
        assert!(retained);
        staged.close().await?;
        assert!(prepare(&src, &dest).await.is_err());
    }
    Ok(())
}

#[tokio::test]
async fn personal_snapshot_includes_an_open_wal() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let (src, dest) = fixture(tmp.path(), 24).await?;
    let db = pool(&src.join(PERSONAL), true, false).await?;
    let mut writer = db.acquire().await?;
    sqlx::raw_sql(
        "PRAGMA journal_mode=WAL; PRAGMA wal_autocheckpoint=0;
        CREATE TABLE appearance(data TEXT);
        INSERT INTO appearance VALUES('from-wal');",
    )
    .execute(&mut *writer)
    .await?;
    assert!(src.join(format!("{PERSONAL}-wal")).metadata()?.len() > 0);
    assert_eq!(prepare(&src, &dest).await?["personalCopied"], true);
    let mut copied = key_status::open(&dest.join(PERSONAL)).await?;
    let row: String = sqlx::query_scalar("SELECT data FROM appearance")
        .fetch_one(&mut copied)
        .await?;
    assert_eq!(row, "from-wal");
    copied.close().await?;
    drop(writer);
    db.close().await;
    Ok(())
}

#[tokio::test]
async fn closed_wal_images_remain_standalone_and_incomplete_pairs_fail() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let (src, dest) = fixture(tmp.path(), 23).await?;
    edit(
        &src,
        "PRAGMA journal_mode=WAL; UPDATE users SET created_at=2",
    )
    .await?;
    let db = pool(&src.join(PERSONAL), true, false).await?;
    sqlx::raw_sql("PRAGMA journal_mode=WAL; CREATE TABLE appearance(data TEXT);")
        .execute(&db)
        .await?;
    db.close().await;
    let central = src.join(DB_FILE);
    let orphan = src.join(format!("{DB_FILE}-wal"));
    platform::write_new(&orphan, b"orphaned")?;
    assert!(prepare(&src, &dest).await.is_err());
    assert!(!src.join("backups").exists());
    fs::remove_file(&orphan)?;
    let before = fs::read(&central)?;
    assert_eq!(prepare(&src, &dest).await?["personalCopied"], true);
    assert_eq!(fs::read(&central)?, before);
    for path in [&src, &dest] {
        key_status::standalone(&path.join(DB_FILE))?;
        key_status::standalone(&path.join(PERSONAL))?;
    }
    Ok(())
}

#[tokio::test]
async fn central_wal_is_read_without_checkpointing_or_losing_inflight_operations() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let (src, dest) = fixture(tmp.path(), 23).await?;
    let db = pool(&src.join(DB_FILE), false, false).await?;
    let mut writer = db.acquire().await?;
    sqlx::raw_sql(
        "PRAGMA journal_mode=WAL; PRAGMA wal_autocheckpoint=0;
        UPDATE central_operations SET state='awaiting_confirmation'",
    )
    .execute(&mut *writer)
    .await?;
    assert!(prepare(&src, &dest).await.is_err());
    assert!(!src.join("backups").exists());
    sqlx::query("UPDATE central_operations SET state='confirmed'")
        .execute(&mut *writer)
        .await?;
    let before = fs::read(src.join(DB_FILE))?;
    prepare(&src, &dest).await?;
    let mut staged = key_status::open(&dest.join(DB_FILE)).await?;
    let state: String = sqlx::query_scalar("SELECT state FROM central_operations")
        .fetch_one(&mut staged)
        .await?;
    assert_eq!(state, "confirmed");
    assert_eq!(before, fs::read(src.join(DB_FILE))?);
    staged.close().await?;
    drop(writer);
    db.close().await;
    Ok(())
}

#[tokio::test]
async fn refuses_live_or_invalid_sources_before_backing_up() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let (src, dest) = fixture(tmp.path(), 24).await?;
    let guard = instance(&src)?;
    assert!(prepare(&src, &dest).await.is_err());
    drop(guard);
    for path in [&src, &src.join("nested"), Path::new("relative")] {
        assert!(prepare(&src, path).await.is_err());
    }
    platform::write_new(&src.join(MARKER), b"fixture")?;
    assert!(prepare(&src, &dest).await.is_err());
    fs::remove_file(src.join(MARKER))?;
    let mut held = Source::open(&src, false).await?;
    edit(&src, "UPDATE central_operations SET state='submitting'").await?;
    assert!(held.unchanged().await.is_err());
    held.db.close().await?;
    assert!(prepare(&src, &dest).await.is_err());
    edit(
        &src,
        "UPDATE central_operations SET state='awaiting_confirmation'",
    )
    .await?;
    assert!(prepare(&src, &dest).await.is_err());
    edit(
        &src,
        "UPDATE central_operations SET state='confirmed';
               UPDATE vault_manifest SET pending=2",
    )
    .await?;
    assert!(prepare(&src, &dest).await.is_err());
    edit(
        &src,
        "UPDATE vault_manifest SET pending=NULL;
               CREATE TABLE restore_checkpoint(id INTEGER PRIMARY KEY,checkpoint TEXT,state TEXT);
               INSERT INTO restore_checkpoint VALUES(1,'previous','isolated');",
    )
    .await?;
    assert!(prepare(&src, &dest).await.is_err());
    assert!(!src.join("backups").exists());
    assert!(!dest.exists());
    Ok(())
}

#[tokio::test]
async fn rejects_revision_mismatch_and_unexpected_triggers() -> Result<()> {
    for version in [20, 24, 25] {
        let tmp = tempfile::tempdir()?;
        let (src, dest) = fixture(tmp.path(), version).await?;
        if version == 24 {
            edit(&src,"CREATE TRIGGER unexpected AFTER DELETE ON web_sessions BEGIN DELETE FROM targets; END").await?;
        }
        assert!(prepare(&src, &dest).await.is_err());
        assert!(!src.join("backups").exists());
        assert!(!dest.exists());
    }
    Ok(())
}

#[tokio::test]
async fn broken_references_keys_and_foreign_images_fail_before_archive_creation() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let (src, dest) = fixture(tmp.path(), 24).await?;
    let session = src.join("session-key");
    fs::remove_file(&session)?;
    assert!(prepare(&src, &dest).await.is_err());
    platform::write_new(&session, &[7; 32])?;
    edit(
        &src,
        "PRAGMA foreign_keys=OFF; DELETE FROM memberships WHERE user_id='u'",
    )
    .await?;
    assert!(prepare(&src, &dest).await.is_err());
    edit(
        &src,
        "INSERT INTO memberships VALUES('w-u','u','owner'); PRAGMA application_id=123",
    )
    .await?;
    assert!(prepare(&src, &dest).await.is_err());
    fs::write(src.join(DB_FILE), b"invalid sqlite")?;
    assert!(prepare(&src, &dest).await.is_err());
    assert!(!src.join("backups").exists());
    assert!(!dest.exists());
    Ok(())
}

#[test]
fn requires_complete_isolated_report_and_zero_changes() {
    let clean = json!({
        "authorization":"isolated", "conflicts":[],
        "changes":{"disabledUsers":0, "departedUsers":0, "disabledTargets":0,
                   "revokedBindings":0, "removedGrants":0}
    });
    assert!(require_clean(&clean).is_ok());
    for (field, value) in [
        ("authorization", json!("released")),
        ("conflicts", json!(["operation_schema"])),
        ("changes", json!({})),
    ] {
        let mut report = clean.clone();
        report[field] = value;
        assert!(require_clean(&report).is_err());
    }
    for key in clean["changes"].as_object().unwrap().keys() {
        let mut report = clean.clone();
        report["changes"][key] = json!(1);
        assert!(require_clean(&report).is_err());
    }
}

#[tokio::test]
async fn failed_personal_copy_or_real_grant_difference_keeps_only_rollback() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let (src, dest) = fixture(tmp.path(), 24).await?;
    let unrelated = src.with_file_name(".rc-upgrade-unrelated");
    platform::create_dir(&unrelated)?;
    platform::write_new(&src.join(PERSONAL), b"broken preferences")?;
    assert!(prepare(&src, &dest).await.is_err());
    assert!(!dest.exists());
    fs::remove_file(src.join(PERSONAL))?;
    edit(&src, "UPDATE users SET enabled=0 WHERE id='u'").await?;
    let error = prepare(&src, &dest).await.unwrap_err();
    assert!(
        error.to_string().contains("authorization comparison"),
        "{error}"
    );
    assert!(!dest.exists());
    assert!(unrelated.is_dir());
    assert_eq!(fs::read_dir(tmp.path())?.count(), 2);
    assert_eq!(fs::read_dir(src.join("backups"))?.count(), 2);
    fs::remove_file(src.join(backup::RECOVERY))?;
    assert!(prepare(&src, &dest).await.is_err());
    assert!(!src.join(backup::RECOVERY).exists());
    Ok(())
}
