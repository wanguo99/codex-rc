//! Explicit one-way conversion of an offline Python copy. Its originals never
//! become service paths. A cross-format release must also prove that both
//! staged databases are exactly the images produced by this command.
use super::{
    DB_FILE, Image, PERSONAL, SCHEMA, Source, Store, backup, instance, paths, platform, present,
    reconciliation, require_clean, restore, snapshot,
};
use crate::{
    crypto::{self, Secrets},
    store::{MARKER, import_personal, key_status, vault_init, verify_personal, web_rotation},
};
use anyhow::{Context, Result, anyhow, ensure};
use ring::hmac;
use serde_json::{Value, json};
use sqlx::{
    Connection, SqliteConnection,
    sqlite::{SqliteConnectOptions, SqliteSynchronous},
};
use std::{fs, io, path::Path};
use zeroize::Zeroizing;

pub(in crate::store) const RECEIPT: &str = "rust-import-v1";
const ROLLBACK: &str = "python-rollback";

/// Read raw database bytes only while the two service locks are held and
/// before opening SQLite handles. A second open/close would drop POSIX locks.
fn receipt(dir: &Path, legacy: &Path) -> Result<(hmac::Key, Vec<u8>)> {
    let session = backup::key(&dir.join("session-key"))?;
    let key = hmac::Key::new(hmac::HMAC_SHA256, &session);
    ensure!(
        session == backup::key(&legacy.join("session-key"))?,
        "Import identity changed"
    );
    let vault = backup::key(&dir.join("vault-key"))?;
    let had_vault = present(&legacy.join("vault-key"))?;
    if had_vault {
        ensure!(
            vault == backup::key(&legacy.join("vault-key"))?,
            "Source vault changed"
        );
    }
    let mut message = b"codex-rc:offline-python-import:v1\0".to_vec();
    message.push(u8::from(had_vault));
    for value in [
        crypto::sha256(&vault),
        crypto::sha256(&backup::key(&dir.join(backup::RECOVERY))?),
        backup::database_digest(&dir.join(DB_FILE))?,
        backup::database_digest(&dir.join(PERSONAL))?,
    ] {
        message.extend_from_slice(value.as_bytes());
    }
    Ok((key, message))
}

pub(in crate::store) fn verify_import(legacy: &Path, dir: &Path) -> Result<()> {
    let (key, message) = receipt(dir, legacy)?;
    hmac::verify(&key, &message, &platform::read(&dir.join(RECEIPT))?)
        .map_err(|_| anyhow!("Isolated import was replaced or modified"))
}

async fn ensure_vault(dir: &Path) -> Result<()> {
    let vault = dir.join("vault-key");
    if !present(&vault)? {
        // A missing key is valid only for a never-initialized, empty vault.
        let key = Zeroizing::new(crypto::random::<32>());
        platform::write_new(&vault, key.as_slice())?;
        let keys = backup::Keys::legacy(dir)?;
        let options = SqliteConnectOptions::new()
            .filename(dir.join(DB_FILE))
            .create_if_missing(false)
            .foreign_keys(true)
            .synchronous(SqliteSynchronous::Full)
            .pragma("trusted_schema", "OFF")
            .pragma("temp_store", "MEMORY");
        let mut db = SqliteConnection::connect_with(&options).await?;
        let mut tx = db.begin_with("BEGIN IMMEDIATE").await?;
        ensure!(
            vault_init::version(&mut tx).await? == 1
                && sqlx::query("SELECT 1 FROM vault_metadata LIMIT 1")
                    .fetch_optional(&mut *tx)
                    .await?
                    .is_none(),
            "Cannot rebuild a lost vault"
        );
        keys.restore_vault(&mut tx, SCHEMA).await?;
        tx.commit().await?;
        db.close().await?;
    }
    Ok(())
}

async fn validate(dir: &Path) -> Result<Secrets> {
    verify_personal(&dir.join(PERSONAL)).await?;
    let keys = backup::Keys::legacy(dir)?;
    keys.independent(&backup::key(&dir.join(backup::RECOVERY))?)?;
    let mut runtime = keys.rust_keys()?;
    let mut db = key_status::open(&dir.join(DB_FILE)).await?;
    let checkpoint: String = sqlx::query_scalar(
        "SELECT checkpoint FROM restore_checkpoint
         WHERE id=1 AND state='isolated' AND length(checkpoint)>0",
    )
    .fetch_one(&mut db)
    .await?;
    restore::validate_isolated(&mut db, SCHEMA, &checkpoint, &keys).await?;
    Store::verify_dependencies(&mut db, true).await?;
    Store::verify_vault(&mut db, &runtime, None).await?;
    web_rotation::load(&mut db, dir, &mut runtime).await?;
    db.close().await?;
    Ok(runtime)
}

async fn convert(source: &Path, dest: &Path) -> Result<Value> {
    platform::require_user()?;
    paths(source, dest)?;
    let parent = dest.parent().context("Missing import parent")?;
    let parent_id = snapshot::identity(parent)?;
    let _owner = instance(source)?;
    for name in ["rust-server.lock", "rust-backup.lock", RECEIPT] {
        ensure!(!present(&source.join(name))?, "Mixed installation formats");
    }
    let mut original = Source::open(source, true).await?;
    let personal = Image::inspect(source, PERSONAL)?;
    let stage = snapshot::Stage::new(parent, "rc-import")?;
    let dir = &stage.path;
    let rollback = snapshot::Stage::new(parent, "rc-import-rollback")?;
    let (archive, verified) = original.backup(&rollback.path).await?;
    let recovery = rollback.path.join(backup::RECOVERY);
    verified.recheck(&archive, &recovery)?;
    restore::copy(&archive, &verified, dir, true).await?;
    let name = archive.file_name().context("Missing backup name")?;
    let rollback = rollback.nest_rollback(&stage)?;
    let archive = rollback.join("backups").join(name);
    let recovery = rollback.join(backup::RECOVERY);
    verified.recheck(&archive, &recovery)?;
    ensure_vault(dir).await?;
    let copied = import_personal::copy(source, dir).await?;
    ensure!(
        copied == personal.is_some(),
        "Unexpected personal import result"
    );
    // Capture the exact bytes to be inspected. Never sign an image first read
    // after the authorization comparison or the credential checks.
    let (seal, message) = receipt(dir, source)?;
    let keys = validate(dir).await?;
    let mut report = reconciliation::preview(&source.join(DB_FILE), &dir.join(DB_FILE)).await?;
    require_clean(&report)?;
    stage.check()?;
    let (checked_key, checked) = receipt(dir, source)?;
    let tag = hmac::sign(&seal, &message);
    hmac::verify(&checked_key, &checked, tag.as_ref())
        .map_err(|_| anyhow!("Import changed during verification"))?;
    platform::write_new(&dir.join(RECEIPT), tag.as_ref())?;
    platform::write_new(
        &dir.join(MARKER),
        keys.digest("isolation", MARKER).as_bytes(),
    )?;
    for item in fs::read_dir(dir)? {
        let name = item?.file_name();
        ensure!(
            [
                MARKER,
                RECEIPT,
                ROLLBACK,
                DB_FILE,
                PERSONAL,
                "session-key",
                "vault-key",
                backup::RECOVERY
            ]
            .iter()
            .any(|s| name == *s),
            "Unexpected file in import"
        );
    }
    verified.recheck(&archive, &recovery)?;
    ensure!(
        backup::key(&recovery)? == backup::key(&dir.join(backup::RECOVERY))?,
        "Recovery key changed"
    );
    verify_import(source, dir)?;
    backup::Keys::load(dir)?.rust_keys()?;
    paths(source, dest)?;
    ensure!(
        snapshot::identity(parent)? == parent_id && Image::inspect(source, PERSONAL)? == personal,
        "Import parent or source personal image changed"
    );
    original.unchanged().await?;
    let schema = original.schema;
    original.db.close().await?;
    report["sourceSchema"] = json!(schema);
    report["schema"] = json!(SCHEMA);
    report["backup"] = json!(
        archive
            .file_name()
            .and_then(|s| s.to_str())
            .context("Missing backup name")?
    );
    report["personalCopied"] = json!(copied);
    stage.publish_to(dest)?;
    Ok(report)
}

pub(crate) async fn import_python(source: &Path, dest: &Path) -> Result<Value> {
    convert(source, dest).await.map_err(|error| {
        if error.is::<sqlx::Error>() || error.is::<io::Error>() {
            anyhow!("Offline import could not verify the private copies")
        } else {
            error
        }
    })
}
