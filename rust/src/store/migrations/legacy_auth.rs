//! Synthetic historical copies only. Exercise the revisions without the
//! subsequent restore cleanup, which could otherwise mask a missing step.
use super::*;

async fn image(version: i64) -> Result<SqliteConnection> {
    let mut db = SqliteConnection::connect("sqlite::memory:").await?;
    legacy_fixture(&mut db, version).await?;
    sqlx::raw_sql(
        "INSERT INTO users(id,username,password_hash,platform_role,enabled,created_at)
           VALUES ('a','alice','fixture','admin',1,1),('b','bob','fixture','user',1,1);
         INSERT INTO workspaces SELECT 'w-'||id,id,'fixture' FROM users;
         INSERT INTO memberships SELECT id,owner_id,'owner' FROM workspaces;
         INSERT INTO targets(id,workspace_id,label,kind,status,created_at)
           VALUES ('t','w-a','fixture','ssh','unconfigured',1);
         INSERT INTO target_grants VALUES ('w-a','t','a','owner');",
    )
    .execute(&mut db)
    .await?;
    Ok(db)
}

async fn check(db: &mut SqliteConnection, predicate: &'static str) -> Result<()> {
    assert!(
        sqlx::query_scalar::<_, bool>(predicate)
            .fetch_one(db)
            .await?,
        "{predicate}"
    );
    Ok(())
}

async fn ambiguous() -> Result<SqliteConnection> {
    let mut db = image(3).await?;
    // One chain overlaps on endpoint then host identity. A second pair
    // includes a pending approval without a target. The comments all differ.
    sqlx::raw_sql(
        "INSERT INTO targets SELECT 'other','w-b','fixture','ssh','unconfigured',1;
         INSERT INTO targets SELECT 'alias','w-a','fixture','ssh','unconfigured',1;
         INSERT INTO targets SELECT 'peer','w-a','fixture','ssh','unconfigured',1;
         INSERT INTO targets SELECT 'safe','w-b','fixture','ssh','unconfigured',1;
         WITH sample(id,owner,host,port,path,key,enabled,target) AS (VALUES
           ('one','a','a',22,'/sock',1,1,'t'),
           ('two','b','a',22,'/sock',2,1,'other'),
           ('three','a','b',23,'/sock',2,1,'alias'),
           ('pending','b','c',22,'/sock',3,1,NULL),
           ('peer','a','d',22,'/sock',3,1,'peer'),
           ('safe','b','a',23,'/sock',4,1,'safe'),
           ('old','b','a',23,'/sock',4,0,NULL),
           ('separate','a','a',22,'/other',1,1,NULL))
         INSERT INTO approved_bindings
           SELECT id,'w-'||owner,owner,'fixture',host,port,owner,path,
                  'ssh-ed25519 '||printf('%068d',key)||' '||id,enabled,target,1 FROM sample;
         INSERT INTO target_credentials VALUES
           ('t','one','w-a','a',7,'public_only','fixture',NULL,NULL,1);",
    )
    .execute(&mut db)
    .await?;
    Ok(db)
}

#[tokio::test]
async fn v3_disables_all_ambiguous_approvals_and_only_their_targets() -> Result<()> {
    let mut db = ambiguous().await?;
    let mut tx = db.begin().await?;
    assert!(restore_copy(&mut tx, 3, SCHEMA).await.is_err());
    restore_copy(&mut tx, 3, BASE).await?;
    check(&mut tx,
        "SELECT (SELECT count(*) FROM approved_bindings)=8
          AND NOT EXISTS(SELECT 1 FROM approved_bindings WHERE enabled!=(id IN ('safe','separate')))
          AND (SELECT count(*) FROM targets)=5
          AND NOT EXISTS(SELECT 1 FROM targets WHERE (status='disabled')!=(id!='safe'))
          AND (SELECT host_key FROM approved_bindings WHERE id='one')='ssh-ed25519 '||printf('%068d',1)||' one'
          AND (SELECT revision FROM target_credentials WHERE binding_id='one')=7
          AND NOT EXISTS(SELECT 1 FROM sqlite_temp_schema WHERE type='table')"
    ).await?;
    assert!(
        sqlx::query("UPDATE approved_bindings SET enabled=1 WHERE id='one'")
            .execute(&mut *tx)
            .await
            .is_err()
    );
    assert!(
        sqlx::query("UPDATE approved_bindings SET host_key='new' WHERE id='safe'")
            .execute(&mut *tx)
            .await
            .is_err()
    );
    tx.rollback().await?;
    check(
        &mut db,
        "SELECT (SELECT user_version FROM pragma_user_version)=3
          AND (SELECT count(*) FROM approved_bindings WHERE enabled=1)=7
          AND NOT EXISTS(SELECT 1 FROM targets WHERE status='disabled')",
    )
    .await
}

const LOGINS: &str = "INSERT INTO devices(id,user_id,created_at,revoked_at,label) VALUES
       ('dev-a','a',1,NULL,'first'),('dev-b','b',1,NULL,'second'),
       ('idle','a',1,NULL,'idle'),('old','a',1,42,'expired');
     INSERT INTO web_sessions VALUES
       ('current','a','dev-a',1,9999999999),('expired','a','dev-a',1,2),
       ('other','b','dev-b',1,9999999999),('stale','a','old',1,2);
     INSERT INTO revocations VALUES ('device','old',42);
     INSERT INTO central_push_subscriptions VALUES ('dev-a','a','fixture','{}');
     INSERT INTO central_push_mutes VALUES ('dev-a','w-a','a','t','thread','account');
     INSERT INTO central_operations(target_id,workspace_id,user_id,operation_id,thread_id,
       action,fingerprint,state,created_at,updated_at) VALUES
       ('t','w-a','a','op','thread','archive','fixture','submitting',1,2);";

#[tokio::test]
async fn v24_requires_fresh_authentication_even_for_idle_and_expired_devices() -> Result<()> {
    let mut db = image(23).await?;
    sqlx::raw_sql(LOGINS).execute(&mut db).await?;
    let mut tx = db.begin().await?;
    authorization::migrate(&mut tx, 23, 24).await?;
    check(
        &mut tx,
        "SELECT (SELECT user_version FROM pragma_user_version)=24
          AND NOT EXISTS(SELECT 1 FROM web_sessions)
          AND NOT EXISTS(SELECT 1 FROM browser_logins)
          AND NOT EXISTS(SELECT 1 FROM central_push_subscriptions)
          AND NOT EXISTS(SELECT 1 FROM central_push_mutes)
          AND (SELECT count(*) FROM devices)=4
          AND NOT EXISTS(SELECT 1 FROM devices WHERE revoked_at IS NULL)
          AND (SELECT revoked_at FROM devices WHERE id='old')=42
          AND (SELECT revoked FROM revocations WHERE kind='device' AND object_id='old')=42
          AND (SELECT count(*) FROM revocations WHERE kind='device' AND revoked>42)=3
          AND (SELECT state FROM central_operations WHERE operation_id='op')='submitting'",
    )
    .await?;
    tx.rollback().await?;
    check(
        &mut db,
        "SELECT (SELECT count(*) FROM web_sessions)=4
          AND (SELECT count(*) FROM devices WHERE revoked_at IS NULL)=3
          AND (SELECT count(*) FROM central_push_mutes)=1
          AND (SELECT count(*) FROM revocations)=1",
    )
    .await
}

async fn duplicate(db: &mut SqliteConnection, sql: &'static str) {
    let err = sqlx::query(sql).execute(db).await.unwrap_err();
    assert!(
        err.as_database_error()
            .is_some_and(|e| e.is_unique_violation()),
        "{err}"
    );
}

#[tokio::test]
async fn v4_indexes_are_global_until_the_owner_scoped_revision() -> Result<()> {
    let mut db = ambiguous().await?;
    let mut tx = db.begin().await?;
    authorization::migrate(&mut tx, 3, 4).await?;
    verify_legacy(&mut tx, 4).await?;
    // 'safe' belongs to b. At v4 both a different key on that endpoint
    // and a different endpoint for the same key still conflict for a.
    duplicate(
        &mut tx,
        "INSERT INTO approved_bindings VALUES
           ('endpoint','w-a','a','fixture','a',23,'linux','/sock','different',1,NULL,1)",
    )
    .await;
    duplicate(
        &mut tx,
        "INSERT INTO approved_bindings VALUES
           ('host','w-a','a','fixture','another',2222,'linux','/sock',
            'ssh-ed25519 '||printf('%068d',4)||' new',1,NULL,1)",
    )
    .await;
    tx.rollback().await?;
    Ok(())
}

#[tokio::test]
async fn v25_scopes_both_active_indexes_without_reassigning_access() -> Result<()> {
    let mut db = image(24).await?;
    sqlx::raw_sql(LOGINS).execute(&mut db).await?;
    sqlx::raw_sql(
        "INSERT INTO browser_logins VALUES ('browser','dev-a','first',7);
         INSERT INTO memberships VALUES ('w-a','b','owner'),('w-b','a','owner');
         INSERT INTO approved_bindings VALUES
           ('one','w-a','a','fixture','host',22,'linux','/sock',
            'ssh-ed25519 '||printf('%068d',1)||' old',1,'t',1);
         INSERT INTO socket_claims VALUES ('private','one');
         INSERT INTO target_credentials(target_id,binding_id,workspace_id,user_id,revision,
            kind,public_key,updated_at) VALUES ('t','one','w-a','a',3,'public_only','fixture',1);",
    )
    .execute(&mut db)
    .await?;
    let other_user = "INSERT INTO approved_bindings SELECT 'user','w-a','b',label,address,port,
        linux_user,socket_path,host_key,1,NULL,1 FROM approved_bindings WHERE id='one'";
    let other_workspace =
        "INSERT INTO approved_bindings SELECT 'workspace','w-b','a',label,address,
        port,linux_user,socket_path,host_key,1,NULL,1 FROM approved_bindings WHERE id='one'";
    duplicate(&mut db, other_user).await;
    duplicate(&mut db, other_workspace).await;
    let mut tx = db.begin().await?;
    upgrade_copy(&mut tx, 24).await?;
    sqlx::query(other_user).execute(&mut *tx).await?;
    sqlx::query(other_workspace).execute(&mut *tx).await?;
    duplicate(
        &mut tx,
        "INSERT INTO approved_bindings VALUES
           ('endpoint','w-a','a','fixture','host',22,'other','/sock','other-key',1,NULL,1)",
    )
    .await;
    duplicate(
        &mut tx,
        "INSERT INTO approved_bindings VALUES
           ('alias','w-a','a','fixture','alias',2222,'linux','/sock',
            'ssh-ed25519 '||printf('%068d',1)||' new',1,NULL,1)",
    )
    .await;
    duplicate(
        &mut tx,
        "INSERT INTO socket_claims VALUES ('private','user')",
    )
    .await;
    sqlx::raw_sql(
        "INSERT INTO approved_bindings SELECT 'inactive',workspace_id,user_id,label,address,
           port,linux_user,socket_path,host_key,0,NULL,1 FROM approved_bindings WHERE id='one';
         INSERT INTO approved_bindings SELECT 'different',workspace_id,user_id,label,address,
           port,linux_user,'/other',host_key,1,NULL,1 FROM approved_bindings WHERE id='one';",
    )
    .execute(&mut *tx)
    .await?;
    check(
        &mut tx,
        "SELECT (SELECT count(*) FROM approved_bindings)=5
          AND (SELECT count(*) FROM target_grants)=1
          AND (SELECT count(*) FROM target_credentials)=1
          AND (SELECT revision FROM target_credentials WHERE binding_id='one')=3
          AND (SELECT binding_id FROM socket_claims WHERE socket_id='private')='one'
          AND (SELECT version FROM browser_logins WHERE device_id='dev-a')='first'
          AND (SELECT count(*) FROM web_sessions)=4
          AND (SELECT count(*) FROM devices WHERE revoked_at IS NULL)=3",
    )
    .await?;
    tx.rollback().await?;
    duplicate(&mut db, other_user).await;
    verify_legacy(&mut db, 24).await
}

#[tokio::test]
async fn incomplete_invalidation_rolls_back_inside_the_copy_transaction() -> Result<()> {
    // Simulate a skipped write using connection-local failure injection. No
    // trigger is added to or accepted from an archived database.
    let mut db = ambiguous().await?;
    let mut tx = db.begin().await?;
    sqlx::query(
        "CREATE TEMP TRIGGER skip_target BEFORE UPDATE OF status ON main.targets
        WHEN OLD.id='t' BEGIN SELECT RAISE(IGNORE); END",
    )
    .execute(&mut *tx)
    .await?;
    let err = restore_copy(&mut tx, 3, BASE).await.unwrap_err();
    assert!(err.to_string().contains("SSH approval"), "{err}");
    check(
        &mut tx,
        "SELECT (SELECT user_version FROM pragma_user_version)=3
          AND (SELECT count(*) FROM approved_bindings WHERE enabled=1)=7
          AND NOT EXISTS(SELECT 1 FROM targets WHERE status='disabled')
          AND NOT EXISTS(SELECT 1 FROM sqlite_temp_schema WHERE type='table')",
    )
    .await?;
    sqlx::query("DROP TRIGGER temp.skip_target")
        .execute(&mut *tx)
        .await?;
    restore_copy(&mut tx, 3, BASE).await?;
    tx.rollback().await?;

    let mut db = image(23).await?;
    sqlx::raw_sql(LOGINS).execute(&mut db).await?;
    let mut tx = db.begin().await?;
    sqlx::query(
        "CREATE TEMP TRIGGER skip_login BEFORE DELETE ON main.web_sessions
        WHEN OLD.digest='current' BEGIN SELECT RAISE(IGNORE); END",
    )
    .execute(&mut *tx)
    .await?;
    let err = upgrade_copy(&mut tx, 23).await.unwrap_err();
    assert!(err.to_string().contains("browser login"), "{err}");
    check(
        &mut tx,
        "SELECT (SELECT user_version FROM pragma_user_version)=23
          AND (SELECT count(*) FROM web_sessions)=4
          AND (SELECT count(*) FROM devices WHERE revoked_at IS NULL)=3
          AND (SELECT count(*) FROM central_push_mutes)=1
          AND (SELECT count(*) FROM revocations)=1",
    )
    .await?;
    verify_legacy(&mut tx, 23).await?;
    tx.rollback().await?;
    Ok(())
}

#[tokio::test]
async fn failed_index_replacement_restores_the_pre_browser_revision() -> Result<()> {
    let mut db = image(23).await?;
    sqlx::raw_sql(LOGINS).execute(&mut db).await?;
    sqlx::query("DROP INDEX binding_host_socket")
        .execute(&mut db)
        .await?;
    assert!(verify_legacy(&mut db, 23).await.is_err());
    let before = definitions(&mut db).await?;
    let mut tx = db.begin().await?;
    assert!(upgrade_copy(&mut tx, 23).await.is_err());
    tx.commit().await?;
    assert_eq!(definitions(&mut db).await?, before);
    check(
        &mut db,
        "SELECT (SELECT user_version FROM pragma_user_version)=23
          AND (SELECT count(*) FROM devices WHERE revoked_at IS NULL)=3
          AND (SELECT count(*) FROM web_sessions)=4
          AND (SELECT count(*) FROM revocations)=1",
    )
    .await
}

#[tokio::test]
async fn offline_prepare_never_adopts_an_older_or_current_copy() -> Result<()> {
    for version in [3, BASE, 20, SCHEMA] {
        let mut db = image(version).await?;
        let mut tx = db.begin().await?;
        assert!(upgrade_copy(&mut tx, version).await.is_err());
        assert!(upgrade_copy(&mut tx, 21).await.is_err());
        verify_legacy(&mut tx, version).await?;
        tx.rollback().await?;
    }
    Ok(())
}
