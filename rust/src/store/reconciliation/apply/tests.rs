use super::*;
use crate::store::{DB_FILE, MARKER, pool};
use std::{fs, path::PathBuf};

const DATA:&str="
    INSERT INTO users(id,username,password_hash,platform_role,enabled,created_at)
    VALUES('a','owner','fixture','admin',1,1),('u','member','fixture','user',1,1),
          ('off','departing','fixture','user',1,1);
    INSERT INTO workspaces SELECT 'w-'||id,id,'fixture' FROM users;
    INSERT INTO memberships SELECT id,owner_id,'owner' FROM workspaces;
    INSERT INTO targets(id,workspace_id,label,kind,status,created_at,config_revision)
        VALUES ('t','w-u','fixture','ssh','unconfigured',1,17);
    INSERT INTO target_grants VALUES ('w-u','t','u','owner');
    INSERT INTO approved_bindings VALUES
        ('b','w-u','u','fixture','127.0.0.1',22,'fixture','/fixture/control','synthetic',1,'t',1);
    INSERT INTO socket_claims VALUES ('socket','b');
    INSERT INTO target_credentials VALUES ('t','b','w-u','u',4,'public_only','fixture',NULL,NULL,1,1);
    INSERT INTO target_passwords VALUES ('t','b','w-u','u','revision',X'00',X'0102',1,1);
    INSERT INTO environment_requests SELECT id,workspace_id,user_id,'fixture','127.0.0.1',22,
        'fixture','/fixture/request',1 FROM (SELECT 'request' id, 'w-u' workspace_id, 'u' user_id);
    INSERT INTO environment_requests VALUES('other','w-a','a','fixture','127.0.0.1',22,
        'fixture','/fixture/other',1);
    INSERT INTO revocations VALUES('device','first',40.25), ('device','second',50.25);";

struct Fixture {
    _tmp: tempfile::TempDir,
    src: PathBuf,
    dst: PathBuf,
}

async fn edit(dir: &Path, sql: &'static str) -> Result<()> {
    let db = pool(&dir.join(DB_FILE), false, false).await?;
    sqlx::raw_sql(sql).execute(&db).await?;
    db.close().await;
    Ok(())
}

async fn fixture(version: i64) -> Result<Fixture> {
    let tmp = tempfile::tempdir()?;
    #[cfg(unix)]
    let root = tmp.path().canonicalize()?;
    #[cfg(windows)]
    let root = tmp.path().to_owned();
    let src = root.join("current");
    let dst = root.join("staged");
    for dir in [&src, &dst] {
        platform::create_dir(dir)?;
        platform::write_new(&dir.join("session-key"), &[1; 32])?;
        platform::write_new(&dir.join("vault-key"), &[2; 32])?;
    }
    let db = pool(&src.join(DB_FILE), true, false).await?;
    let mut conn = db.acquire().await?;
    migrations::legacy_fixture(&mut conn, version).await?;
    backup::Keys::legacy(&src)?
        .restore_vault(&mut conn, version)
        .await?;
    sqlx::raw_sql(DATA).execute(&mut *conn).await?;
    drop(conn);
    db.close().await;
    platform::write_new(&dst.join(DB_FILE), &fs::read(src.join(DB_FILE))?)?;
    edit(
        &dst,
        "CREATE TABLE restore_checkpoint (id INTEGER PRIMARY KEY CHECK(id=1),
        checkpoint TEXT NOT NULL,state TEXT NOT NULL CHECK(state IN ('isolated','released')));
        INSERT INTO restore_checkpoint VALUES(1,'staged','isolated');",
    )
    .await?;
    Ok(Fixture {
        _tmp: tmp,
        src,
        dst,
    })
}

fn image(dir: &Path) -> Result<Vec<u8>> {
    Ok(fs::read(dir.join(DB_FILE))?)
}

#[tokio::test]
async fn preview_and_apply_preserve_scope_explicit_times_and_newer_ledger_entries() -> Result<()> {
    let p = fixture(25).await?;
    edit(
        &p.src,
        "
        UPDATE users SET enabled=0 WHERE id='u';
        UPDATE users SET enabled=0,departed_at=123.75 WHERE id='off';
        DELETE FROM environment_requests WHERE id='other';
        UPDATE revocations SET revoked=100.125 WHERE kind='user' AND object_id='u';
        UPDATE revocations SET revoked=45.25 WHERE object_id IN ('first','second');
        INSERT INTO revocations VALUES('departure','off',123.75);",
    )
    .await?;
    edit(
        &p.dst,
        "INSERT INTO revocations VALUES('target','t',9000000000.5)",
    )
    .await?;
    let before = image(&p.src)?;
    let staged = image(&p.dst)?;
    let preview = run(&p.src, &p.dst, false).await?;
    assert_eq!(
        preview,
        json!({"authorization":"isolated","conflicts":[],
        "changes":{"disabledUsers":1,"departedUsers":1,"disabledTargets":1,"revokedBindings":1,"removedGrants":1}})
    );
    assert_eq!(image(&p.src)?, before);
    assert_eq!(image(&p.dst)?, staged);
    let applied = run(&p.src, &p.dst, true).await?;
    assert_eq!(applied["changes"], preview["changes"]);
    assert_eq!(applied["authorization"], "released");
    assert_eq!(image(&p.src)?, before);
    let mut db = key_status::open(&p.dst.join(DB_FILE)).await?;
    let valid:bool=sqlx::query_scalar(
        "SELECT (SELECT count(*) FROM users WHERE enabled=0 AND password_hash='!restore-closed')=2
         AND EXISTS(SELECT 1 FROM users WHERE id='off' AND departed_at=123.75)
         AND EXISTS(SELECT 1 FROM targets WHERE id='t' AND status='disabled' AND config_revision=17)
         AND EXISTS(SELECT 1 FROM approved_bindings WHERE id='b' AND enabled=0)
         AND NOT EXISTS(SELECT 1 FROM socket_claims)
         AND NOT EXISTS(SELECT 1 FROM environment_requests)
         AND NOT EXISTS(SELECT 1 FROM target_credentials)
         AND NOT EXISTS(SELECT 1 FROM target_passwords)
         AND NOT EXISTS(SELECT 1 FROM target_grants)
         AND EXISTS(SELECT 1 FROM revocations WHERE kind='user' AND object_id='u' AND revoked=100.125)
         AND EXISTS(SELECT 1 FROM revocations WHERE kind='target' AND object_id='t' AND revoked=9000000000.5)
         AND EXISTS(SELECT 1 FROM revocations WHERE kind='departure' AND object_id='off' AND revoked=123.75)
         AND EXISTS(SELECT 1 FROM revocations WHERE object_id='first' AND revoked=45.25)
         AND EXISTS(SELECT 1 FROM revocations WHERE object_id='second' AND revoked=50.25)"
    ).fetch_one(&mut db).await?;
    assert!(valid);
    assert_eq!(checkpoint(&mut db, "released").await?, "staged");
    db.close().await?;
    assert!(!p.dst.join(MARKER).exists());
    assert!(run(&p.src, &p.dst, true).await.is_err());
    Ok(())
}

#[tokio::test]
async fn no_conflict_is_required_even_after_a_clean_preview() -> Result<()> {
    let p = fixture(21).await?;
    assert_eq!(run(&p.src, &p.dst, false).await?["conflicts"], json!([]));
    edit(
        &p.src,
        "UPDATE users SET password_hash='different' WHERE id='a';
        UPDATE users SET enabled=0 WHERE id='u';
        INSERT INTO connection_attempts VALUES('t','stop',5,NULL,'manual_disconnect')",
    )
    .await?;
    let before = image(&p.dst)?;
    let result = run(&p.src, &p.dst, true).await?;
    assert_eq!(
        result["conflicts"],
        json!(["account_credentials_or_role", "connection_attempts"])
    );
    assert_eq!(result["authorization"], "isolated");
    assert_eq!(image(&p.dst)?, before);
    Ok(())
}

#[tokio::test]
async fn residual_privilege_difference_rolls_back_credentials_and_grants() -> Result<()> {
    let p = fixture(25).await?;
    // Removing this grant also removes credentials from an otherwise
    // identical live binding. The second comparison must catch the new delta.
    edit(&p.src, "UPDATE target_grants SET role='read'").await?;
    let before = image(&p.dst)?;
    assert_eq!(
        run(&p.src, &p.dst, false).await?["changes"]["removedGrants"],
        1
    );
    let err = run(&p.src, &p.dst, true).await.unwrap_err();
    assert!(
        err.to_string()
            .contains("still has authorization differences"),
        "{err}"
    );
    assert_eq!(image(&p.dst)?, before);
    Ok(())
}

#[tokio::test]
async fn replaced_key_after_private_release_rolls_everything_back() -> Result<()> {
    let p = fixture(25).await?;
    edit(&p.src, "UPDATE users SET enabled=0 WHERE id='u'").await?;
    let original = image(&p.src)?;
    let staged = image(&p.dst)?;
    let pair = Pair::lock(&p.src, &p.dst)?;
    let mut current = open(&pair.source, true).await?;
    let mut restored = open(&pair.staged, true).await?;
    let mut other = open(&pair.source, true).await?;
    let mut src = current.begin_with("BEGIN IMMEDIATE").await?;
    let mut dst = restored.begin_with("BEGIN IMMEDIATE").await?;
    let decision = decide(&pair, &mut src, &mut dst, true).await?;
    assert!(matches!(decision, Decision::Release(_)));
    assert_eq!(checkpoint(&mut dst, "released").await?, "staged");
    assert!(
        sqlx::query("UPDATE users SET password_hash='race' WHERE id='a'")
            .execute(&mut other)
            .await
            .is_err()
    );
    fs::write(p.dst.join("session-key"), [9; 32])?;
    assert!(finish(&pair, dst, decision).await.is_err());
    src.rollback().await?;
    restored.close().await?;
    current.close().await?;
    other.close().await?;
    assert_eq!(image(&p.src)?, original);
    assert_eq!(image(&p.dst)?, staged);
    Ok(())
}

#[tokio::test]
async fn minimal_ledger_and_missing_user_never_regrant_access() -> Result<()> {
    let p = fixture(18).await?;
    edit(
        &p.src,
        "DELETE FROM memberships WHERE user_id='off';
         DELETE FROM workspaces WHERE owner_id='off'; DELETE FROM users WHERE id='off'",
    )
    .await?;
    let result = run(&p.src, &p.dst, true).await?;
    assert_eq!(result["authorization"], "released");
    assert_eq!(result["changes"]["departedUsers"], 1);
    let mut db = key_status::open(&p.dst.join(DB_FILE)).await?;
    let valid: bool = sqlx::query_scalar(
        "SELECT enabled=0 AND departed_at IS NOT NULL
        AND password_hash='!restore-closed' FROM users WHERE id='off'",
    )
    .fetch_one(&mut db)
    .await?;
    assert!(valid);
    db.close().await?;
    Ok(())
}

#[tokio::test]
async fn upgrade_and_same_schema_restore_require_the_original_pending_scope() -> Result<()> {
    for version in [21, 25] {
        let p = fixture(version).await?;
        for dir in [&p.src, &p.dst] {
            edit(
                dir,
                "INSERT INTO connection_attempts VALUES ('t','verified',3,4,NULL)",
            )
            .await?;
            if version == 25 {
                edit(
                    dir,
                    "CREATE TABLE restore_connection_checks (
                        workspace_id TEXT NOT NULL,user_id TEXT NOT NULL,target_id TEXT NOT NULL,
                        PRIMARY KEY(workspace_id,user_id,target_id));
                     INSERT INTO restore_connection_checks VALUES ('w-u','u','t')",
                )
                .await?;
            }
        }
        if version == 21 {
            edit(&p.dst, "UPDATE restore_checkpoint SET state='released'").await?;
            let db = pool(&p.dst.join(DB_FILE), false, false).await?;
            let mut tx = db.begin().await?;
            migrations::upgrade_copy(&mut tx, version).await?;
            tx.commit().await?;
            db.close().await;
            edit(&p.dst, "UPDATE restore_checkpoint SET state='isolated'").await?;
        }
        assert_eq!(run(&p.src, &p.dst, false).await?["conflicts"], json!([]));
        for change in [
            "UPDATE restore_connection_checks SET user_id='a'",
            "DELETE FROM restore_connection_checks",
            "DROP TABLE restore_connection_checks",
        ] {
            edit(&p.dst, change).await?;
            let before = image(&p.dst)?;
            let result = run(&p.src, &p.dst, true).await?;
            assert_eq!(result["authorization"], "isolated");
            assert_eq!(result["conflicts"], json!(["restore_connection_checks"]));
            assert_eq!(image(&p.dst)?, before);
        }
    }
    Ok(())
}

#[tokio::test]
async fn old_stage_cannot_hide_newer_history_even_when_the_new_tables_are_empty() -> Result<()> {
    let p = fixture(21).await?;
    let db = pool(&p.src.join(DB_FILE), false, false).await?;
    let mut tx = db.begin().await?;
    migrations::upgrade_copy(&mut tx, 21).await?;
    tx.commit().await?;
    db.close().await;
    let staged = image(&p.dst)?;
    let report = run(&p.src, &p.dst, true).await?;
    assert_eq!(
        report["conflicts"],
        json!(["operation_schema", "target_recovery"])
    );
    assert_eq!(image(&p.dst)?, staged);
    Ok(())
}

#[tokio::test]
async fn native_pair_needs_both_service_locks_and_retains_the_authenticated_personal_copy()
-> Result<()> {
    use crate::{
        config::{Cli, Config},
        store::{PERSONAL, Store, restore::StageRestore, snapshot},
    };
    use clap::Parser;
    #[derive(Parser)]
    struct Flags {
        #[command(flatten)]
        restore: StageRestore,
    }
    let tmp = tempfile::tempdir()?;
    #[cfg(unix)]
    let root = tmp.path().canonicalize()?;
    #[cfg(windows)]
    let root = tmp.path().to_owned();
    let src = root.join("current");
    let dst = root.join("staged");
    let cli = Cli::try_parse_from(["rc", "--data-dir", src.to_str().unwrap()])?;
    let (store, _) = Store::prepare(&Config::load(&cli)?, false, true).await?;
    let mut c = store.db.acquire().await?;
    let member = crate::store::insert_user(&mut c, "member", "fixture", "user").await?;
    drop(c);
    let archive = snapshot::create(&src.join(DB_FILE)).await?;
    let flags = Flags::try_parse_from([
        "stage-restore",
        "--backup-dir",
        archive.to_str().unwrap(),
        "--restore-dir",
        dst.to_str().unwrap(),
    ])?;
    flags.restore.run().await?;
    assert!(run(&src, &dst, false).await.is_err());
    sqlx::query("UPDATE users SET enabled=0 WHERE id=?")
        .bind(&member)
        .execute(&store.db)
        .await?;
    store.db.close().await;
    store.personal.close().await;
    drop(store);
    let other = platform::lock(&dst)?;
    assert!(run(&src, &dst, true).await.is_err());
    drop(other);
    let personal = fs::read(dst.join(PERSONAL))?;
    let marker = fs::read(dst.join(MARKER))?;
    let original = image(&src)?;
    let result = run(&src, &dst, true).await?;
    assert_eq!(result["authorization"], "released");
    assert_eq!(result["changes"]["disabledUsers"], 1);
    assert_eq!(original, image(&src)?);
    assert_eq!(personal, fs::read(dst.join(PERSONAL))?);
    assert_eq!(marker, fs::read(dst.join(MARKER))?);
    let mut db = key_status::open(&dst.join(DB_FILE)).await?;
    assert_eq!(Store::check_schema(&mut db, 25).await?, 25);
    db.close().await?;
    Ok(())
}

#[tokio::test]
async fn rejects_contamination_aliases_bad_roots_and_busy_instances() -> Result<()> {
    let p = fixture(18).await?;
    let held = Pair::lock(&p.src, &p.dst)?;
    assert!(run(&p.src, &p.dst, false).await.is_err());
    drop(held);
    assert!(run(&p.src, &p.src, true).await.is_err());
    for sql in [
        "INSERT INTO account_tickets SELECT 'test','invite','invite',NULL,id,'ticket',1 FROM users WHERE id='a'",
        "DELETE FROM account_tickets; UPDATE audit_stream SET stream='11111111111111111111111111111111'",
    ] {
        edit(&p.dst, sql).await?;
        let before = image(&p.dst)?;
        assert!(run(&p.src, &p.dst, true).await.is_err());
        assert_eq!(image(&p.dst)?, before);
    }
    fs::write(p.dst.join("session-key"), [3; 32])?;
    assert!(run(&p.src, &p.dst, false).await.is_err());
    Ok(())
}
