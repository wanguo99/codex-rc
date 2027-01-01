//! Format 1 protects the keys, not the SQLite file. Only seal a private,
//! already staged database. Snapshot creation and publication are separate.
use super::{
    DB_FILE, MARKER, PERSONAL, SCHEMA, Store, VAULT_CONTEXT, VAULT_MARK, installed, key_status,
    present,
};
use crate::{config, crypto, platform};
use anyhow::{Context, Result, anyhow, ensure};
use base64::{Engine, engine::general_purpose::STANDARD};
use ring::{aead, digest, hmac};
use serde::{Deserialize, Serialize};
use sqlx::{Connection, Row, SqliteConnection};
use std::{
    fs,
    io::{self, Read, Write},
    path::{Path, PathBuf},
};
use zeroize::Zeroizing;

const MANIFEST: &str = "manifest.json";
const ENVELOPE: &str = "key-envelope";
const COMPANION: &str = "rust-snapshot.json";
pub(super) const RECOVERY: &str = "backup-key";
const ENVELOPE_LIMIT: usize = 4096;
const INVALID: &str = "Invalid backup key or envelope";
type Secret = Zeroizing<Vec<u8>>;

#[derive(clap::Args)]
pub(crate) struct BackupKeys {
    /// Private snapshot directory containing central.sqlite3.
    #[arg(long)]
    backup_dir: PathBuf,
    /// Seal a new offline stage under the explicit Rust data directory's backups/.
    #[arg(long, conflicts_with = "recovery_key")]
    seal: bool,
    /// Separate private recovery key for read-only verification.
    #[arg(long, required_unless_present = "seal")]
    recovery_key: Option<PathBuf>,
}

impl BackupKeys {
    pub(crate) async fn run(self, data_dir: Option<&Path>) -> Result<()> {
        let cwd = std::env::current_dir()?;
        let directory = config::resolve(&cwd, self.backup_dir)?;
        let schema = match (self.seal, data_dir, self.recovery_key) {
            (true, Some(state), None) => {
                seal(&config::resolve(&cwd, state.to_owned())?, &directory).await?
            }
            (false, None, Some(key)) => verify(&directory, &config::resolve(&cwd, key)?).await?,
            _ => anyhow::bail!("Specify --seal with --data-dir or verify with --recovery-key"),
        };
        println!(
            "{}",
            serde_json::json!({"format": 1, "schema": schema, "keysVerified": true})
        );
        Ok(())
    }
}

fn limited(path: &Path, max: usize) -> Result<Secret> {
    ensure!(path.symlink_metadata()?.len() <= max as u64, INVALID);
    let bytes = platform::read(path)?;
    ensure!(bytes.len() <= max, INVALID);
    Ok(bytes)
}

pub(super) fn key(path: &Path) -> Result<Secret> {
    let bytes = limited(path, 32)?;
    ensure!(bytes.len() == 32, INVALID);
    Ok(bytes)
}

fn history(backups: &Path) -> Result<bool> {
    for entry in fs::read_dir(backups)? {
        let entry = entry?;
        let path = entry.path();
        if entry.file_type()?.is_dir() {
            platform::check_private(&path, true)?;
            if present(&path.join(MANIFEST))?
                || present(&path.join(ENVELOPE))?
                || present(&path.join(COMPANION))?
            {
                return Ok(true);
            }
        } else {
            // Do not follow a link in place of a previous snapshot.
            platform::check_private(&path, false)?;
        }
    }
    Ok(false)
}

pub(super) fn recovery_key(state: &Path) -> Result<Secret> {
    platform::check_private(state, true)?;
    let backups = state.join("backups");
    platform::check_private(&backups, true)?;
    let path = state.join(RECOVERY);
    if !present(&path)? {
        if history(&backups)? {
            // Another first backup may have finished during the scan.
            ensure!(
                present(&path)?,
                "Existing backups require the original recovery key"
            );
        } else {
            let fresh = Zeroizing::new(crypto::random::<32>());
            if let Err(error) = platform::write_new(&path, fresh.as_slice())
                && !error
                    .downcast_ref::<io::Error>()
                    .is_some_and(|e| e.kind() == io::ErrorKind::AlreadyExists)
            {
                return Err(error);
            }
        }
    }
    // Atomic no-replace publication means every concurrent caller reads
    // the same complete winner, including the process that wrote it.
    key(&path)
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Manifest {
    format: u8,
    schema: i64,
    files: Files,
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Files {
    #[serde(rename = "central.sqlite3")]
    database: String,
    #[serde(rename = "key-envelope")]
    envelope: String,
}

#[derive(PartialEq)]
pub(super) struct Keys {
    session: Secret,
    vault: Option<Secret>,
}

// Borrow the Base64 strings from the zeroized plaintext. A present vault-key
// must be a string even when the database has no initialized vault.
#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields, rename_all = "kebab-case")]
struct Payload<'a> {
    session_key: &'a str,
    #[serde(
        default,
        deserialize_with = "vault_string",
        skip_serializing_if = "Option::is_none"
    )]
    vault_key: Option<&'a str>,
}

fn vault_string<'de, D: serde::Deserializer<'de>>(
    deserializer: D,
) -> std::result::Result<Option<&'de str>, D::Error> {
    <&str>::deserialize(deserializer).map(Some)
}

fn decode(value: &str) -> Result<Secret> {
    let mut bytes = Zeroizing::new(vec![0; 32]);
    ensure!(
        value.len() == 44 && STANDARD.decode_slice(value, &mut bytes).ok() == Some(32),
        INVALID
    );
    Ok(bytes)
}

fn cipher(key: &[u8]) -> Result<aead::LessSafeKey> {
    let key = aead::UnboundKey::new(&aead::AES_256_GCM, key).map_err(|_| anyhow!(INVALID))?;
    Ok(aead::LessSafeKey::new(key))
}

fn aad(schema: i64, database: &str) -> String {
    format!("codex-rc:central-backup:v1:{schema}:{database}")
}

impl Keys {
    pub(super) fn load(state: &Path) -> Result<Self> {
        platform::check_private(state, true)?;
        ensure!(installed(state)?, "Expected an installed Rust profile");
        let keys = Self::read_files(state)?;
        let stamp = crypto::Secrets::state_stamp(&keys.session, MARKER)?;
        ensure!(
            platform::read(&state.join(MARKER))?.as_slice() == stamp.as_bytes(),
            "State identity mismatch"
        );
        Ok(keys)
    }

    /// Only explicit offline preparation or recovery accepts unmarked Python state.
    pub(super) fn legacy(state: &Path) -> Result<Self> {
        platform::check_private(state, true)?;
        for marker in [MARKER, ".rust-init-v1", ".rust-ready-v1", ".portable-init"] {
            ensure!(
                !present(&state.join(marker))?,
                "Expected a completed legacy installation"
            );
        }
        Self::read_files(state)
    }

    fn read_files(state: &Path) -> Result<Self> {
        let vault = state.join("vault-key");
        Ok(Self {
            session: key(&state.join("session-key"))?,
            vault: present(&vault)?.then(|| key(&vault)).transpose()?,
        })
    }

    pub(super) fn rust_keys(&self) -> Result<crypto::Secrets> {
        let vault = self.vault.as_deref().context("Missing Rust vault key")?;
        ensure!(vault != &*self.session, "Duplicate key material");
        crypto::Secrets::new(&self.session, vault)
    }

    pub(super) fn independent(&self, recovery: &[u8]) -> Result<()> {
        ensure!(
            self.session.as_slice() != recovery
                && self.vault.as_ref().is_none_or(|k| k.as_slice() != recovery),
            "A separate recovery key is required"
        );
        Ok(())
    }

    fn wrap(&self, recovery: &[u8], schema: i64, database: &str) -> Result<Vec<u8>> {
        self.independent(recovery)?;
        let session = Zeroizing::new(STANDARD.encode(&self.session));
        let vault = self
            .vault
            .as_ref()
            .map(|k| Zeroizing::new(STANDARD.encode(k)));
        let mut data = Zeroizing::new(Vec::with_capacity(160));
        serde_json::to_writer(
            &mut *data,
            &Payload {
                session_key: &session,
                vault_key: vault.as_ref().map(|k| k.as_str()),
            },
        )?;
        let nonce = crypto::random::<12>();
        let tag = cipher(recovery)?
            .seal_in_place_separate_tag(
                aead::Nonce::assume_unique_for_key(nonce),
                aead::Aad::from(aad(schema, database).as_bytes()),
                &mut data,
            )
            .map_err(|_| anyhow!(INVALID))?;
        Ok([nonce.as_slice(), data.as_slice(), tag.as_ref()].concat())
    }

    fn unpack(recovery: &[u8], schema: i64, database: &str, envelope: &[u8]) -> Result<Self> {
        ensure!((28..=ENVELOPE_LIMIT).contains(&envelope.len()), INVALID);
        let (nonce, ciphertext) = envelope.split_at(12);
        let mut data = Zeroizing::new(ciphertext.to_vec());
        let plain = cipher(recovery)?
            .open_in_place(
                aead::Nonce::try_assume_unique_for_key(nonce).map_err(|_| anyhow!(INVALID))?,
                aead::Aad::from(aad(schema, database).as_bytes()),
                &mut data,
            )
            .map_err(|_| anyhow!(INVALID))?;
        ensure!(plain.trim_ascii_start().starts_with(b"{"), INVALID);
        let payload: Payload<'_> = serde_json::from_slice(plain).map_err(|_| anyhow!(INVALID))?;
        let keys = Keys {
            session: decode(payload.session_key)?,
            vault: payload.vault_key.map(decode).transpose()?,
        };
        keys.independent(recovery)?;
        Ok(keys)
    }

    pub(super) async fn authenticate_vault(
        &self,
        db: &mut SqliteConnection,
        schema: i64,
    ) -> Result<()> {
        if schema < 3 {
            return Ok(());
        }
        let rows = sqlx::query("SELECT id,nonce,key_check FROM vault_metadata LIMIT 2")
            .fetch_all(&mut *db)
            .await?;
        if rows.is_empty() {
            // An uninitialized vault is legitimate only before any secrets
            // have been stored. Never initialize a marker while inspecting it.
            for (introduced, sql) in [
                (
                    3,
                    "SELECT 1 FROM target_credentials WHERE ciphertext IS NOT NULL LIMIT 1",
                ),
                (
                    5,
                    "SELECT 1 FROM candidate_credentials WHERE ciphertext IS NOT NULL LIMIT 1",
                ),
                (
                    10,
                    "SELECT 1 FROM target_passwords WHERE ciphertext IS NOT NULL LIMIT 1",
                ),
            ] {
                if schema >= introduced {
                    ensure!(
                        sqlx::query(sql).fetch_optional(&mut *db).await?.is_none(),
                        INVALID
                    );
                }
            }
            return Ok(());
        }
        ensure!(
            rows.len() == 1 && rows[0].try_get::<i64, _>("id")? == 1,
            INVALID
        );
        let vault = self.vault.as_ref().context("Missing vault key")?;
        let keys = crypto::Secrets::new(&self.session, vault)?;
        let nonce: &[u8] = rows[0].try_get("nonce")?;
        let check: &[u8] = rows[0].try_get("key_check")?;
        ensure!(
            check.len() == VAULT_MARK.len() + 16
                && keys.open(VAULT_CONTEXT, nonce, check)?.as_slice() == VAULT_MARK,
            INVALID
        );
        Ok(())
    }

    /// Python may have provisioned the vault file without opening its empty
    /// credential store. Initialize that marker only on the restored image.
    pub(super) async fn restore_vault(&self, db: &mut SqliteConnection, schema: i64) -> Result<()> {
        self.authenticate_vault(db, schema).await?;
        if let Some(vault) = &self.vault
            && sqlx::query("SELECT id FROM vault_metadata LIMIT 1")
                .fetch_optional(&mut *db)
                .await?
                .is_none()
        {
            let secrets = crypto::Secrets::new(&self.session, vault)?;
            let (nonce, check) = secrets.seal(VAULT_CONTEXT, VAULT_MARK)?;
            let inserted =
                sqlx::query("INSERT INTO vault_metadata(id,nonce,key_check) VALUES(1,?,?)")
                    .bind(nonce.as_slice())
                    .bind(check)
                    .execute(&mut *db)
                    .await?;
            ensure!(
                inserted.rows_affected() == 1,
                "Cannot initialize restored vault"
            );
            self.authenticate_vault(db, schema).await?;
        }
        Ok(())
    }

    pub(super) async fn authenticate_session(
        &self,
        db: &mut SqliteConnection,
        version: i64,
    ) -> Result<()> {
        let Some(row) = sqlx::query("SELECT nonce,wrapped FROM web_auth_key WHERE id=1")
            .fetch_optional(db)
            .await?
        else {
            ensure!(version == 1, INVALID);
            return Ok(());
        };
        let nonce: &[u8] = row.try_get("nonce")?;
        let wrapped: &[u8] = row.try_get("wrapped")?;
        ensure!(wrapped.len() == 48, INVALID);
        let root = hmac::Key::new(hmac::HMAC_SHA256, &self.session);
        let derived = hmac::sign(&root, b"central:web-session-key-wrap:v1");
        let mut data = Zeroizing::new(wrapped.to_vec());
        cipher(derived.as_ref())?
            .open_in_place(
                aead::Nonce::try_assume_unique_for_key(nonce).map_err(|_| anyhow!(INVALID))?,
                aead::Aad::from(version.to_string().as_bytes()),
                &mut data,
            )
            .map_err(|_| anyhow!(INVALID))?;
        Ok(())
    }
}

// The platform's key-file reader is capped at 1 MiB. Hash larger SQLite
// images in bounded chunks, checking the private file before and after.
pub(super) fn database_digest(path: &Path) -> Result<String> {
    stream_database(path, None)
}

fn stream_database(path: &Path, mut copy: Option<&mut fs::File>) -> Result<String> {
    key_status::standalone(path)?;
    let mut options = fs::OpenOptions::new();
    options.read(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK);
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::OpenOptionsExt;
        use windows_sys::Win32::Storage::FileSystem::{
            FILE_FLAG_OPEN_REPARSE_POINT, FILE_SHARE_READ,
        };
        options
            .custom_flags(FILE_FLAG_OPEN_REPARSE_POINT)
            .share_mode(FILE_SHARE_READ);
    }
    let mut file = options.open(path)?;
    let original = file.metadata()?;
    ensure!(original.is_file(), "Invalid backup database");
    let mut hash = digest::Context::new(&digest::SHA256);
    let mut buf = Zeroizing::new(vec![0u8; 64 * 1024]);
    let mut size = 0;
    loop {
        let len = file.read(&mut buf)?;
        if len == 0 {
            break;
        }
        size += len as u64;
        ensure!(size <= original.len(), "Backup database grew");
        hash.update(&buf[..len]);
        if let Some(out) = &mut copy {
            out.write_all(&buf[..len])?;
        }
    }
    key_status::standalone(path)?;
    let current = path.symlink_metadata()?;
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        ensure!(
            (original.dev(), original.ino()) == (current.dev(), current.ino()),
            "Backup database replaced"
        );
    }
    ensure!(
        original.len() == size
            && current.len() == size
            && original.modified()? == current.modified()?,
        "Backup database changed"
    );
    Ok(crypto::hex(hash.finish().as_ref()))
}

fn check_directory(directory: &Path, sealed: bool) -> Result<()> {
    platform::check_private(directory, true)?;
    for entry in fs::read_dir(directory)? {
        let entry = entry?;
        let name = entry.file_name();
        ensure!(
            name == DB_FILE
                || sealed
                    && (name == MANIFEST
                        || name == ENVELOPE
                        || name == PERSONAL
                        || name == COMPANION),
            "Unexpected snapshot contents"
        );
        platform::check_private(&entry.path(), false)?;
    }
    Ok(())
}

pub(super) async fn stream(db: &mut SqliteConnection) -> Result<String> {
    let id: String = sqlx::query_scalar("SELECT stream FROM audit_stream WHERE id=1")
        .fetch_one(db)
        .await?;
    ensure!(
        id.len() == 32 && id.bytes().all(|b| b.is_ascii_hexdigit()),
        "Invalid store identity"
    );
    Ok(id)
}

async fn source_stream(state: &Path) -> Result<String> {
    let db = super::pool(&state.join(DB_FILE), false, true).await?;
    let mut tx = db.begin().await?;
    Store::check_schema(&mut tx, SCHEMA).await?;
    let id = stream(&mut tx).await?;
    tx.rollback().await?;
    db.close().await;
    Ok(id)
}

async fn inspect(path: &Path, schema: i64, keys: &Keys, source: Option<&str>) -> Result<()> {
    let mut db = key_status::open(path).await?;
    let result = inspect_connection(&mut db, schema, keys, source).await;
    db.close().await?;
    result
}

pub(super) async fn inspect_connection(
    db: &mut SqliteConnection,
    schema: i64,
    keys: &Keys,
    source: Option<&str>,
) -> Result<()> {
    let mut tx = db.begin().await?;
    ensure!(
        Store::check_schema(&mut tx, 1).await? == schema,
        "Backup schema mismatch"
    );
    if let Some(expected) = source {
        ensure!(
            stream(&mut tx).await? == expected,
            "Backup belongs to another store"
        );
    }
    if schema == SCHEMA {
        Store::verify_layout(&mut tx, true).await?;
    } else {
        super::check_integrity(&mut tx).await?;
        ensure!(
            sqlx::query("PRAGMA foreign_key_check")
                .fetch_optional(&mut *tx)
                .await?
                .is_none()
                && sqlx::query(
                    "SELECT 1 FROM users WHERE platform_role='admin' AND enabled=1 LIMIT 1"
                )
                .fetch_optional(&mut *tx)
                .await?
                .is_some(),
            "Invalid backup database"
        );
    }
    let status = key_status::inspect(&mut tx, schema).await?;
    ensure!(
        status.pending_version.is_none(),
        "Pending vault key rotation"
    );
    keys.authenticate_vault(&mut tx, schema).await?;
    if schema >= 16 {
        keys.authenticate_session(&mut tx, status.web_session_version)
            .await?;
    }
    tx.rollback().await?;
    Ok(())
}

fn write_manifest(
    stage: &Path,
    keys: &Keys,
    recovery: &[u8],
    schema: i64,
    database: String,
) -> Result<String> {
    let envelope = keys.wrap(recovery, schema, &database)?;
    platform::write_new(&stage.join(ENVELOPE), &envelope)?;
    let manifest = Manifest {
        format: 1,
        schema,
        files: Files {
            database,
            envelope: crypto::sha256(&envelope),
        },
    };
    let data = serde_json::to_vec(&manifest)?;
    platform::write_new(&stage.join(MANIFEST), &data)?;
    Ok(crypto::sha256(&data))
}

/// Finish a caller-owned private stage under state/backups. The caller
/// retains responsibility for discarding failed stages and publishing one.
pub(crate) async fn seal(state: &Path, stage: &Path) -> Result<i64> {
    let backups = state.join("backups");
    ensure!(
        stage.parent() == Some(&backups),
        "Expected a separate backup stage"
    );
    platform::check_private(&backups, true)?;
    check_directory(stage, false)?;
    let keys = Keys::load(state)?;
    let source = source_stream(state)
        .await
        .map_err(|_| anyhow!("Invalid Rust source database"))?;
    let path = stage.join(DB_FILE);
    let database = database_digest(&path)?;
    inspect(&path, SCHEMA, &keys, Some(&source))
        .await
        .map_err(|_| anyhow!("Cannot authenticate staged database and keys"))?;
    let recovery = recovery_key(state)?;
    let manifest = write_manifest(stage, &keys, &recovery, SCHEMA, database)?;
    let sealed = unpack(stage, &state.join(RECOVERY)).await?;
    ensure!(
        sealed.manifest_digest == manifest
            && sealed.personal.is_none()
            && sealed.keys == keys
            && sealed.recovery == recovery
            && Keys::load(state)? == keys,
        "Backup inputs changed"
    );
    Ok(sealed.manifest.schema)
}

struct Personal {
    schema: i64,
    digest: String,
}

impl Personal {
    async fn schema(path: &Path) -> Result<i64> {
        let mut db = key_status::open(path).await?;
        let result = async {
            let schema = super::personal_version(&mut db).await?;
            super::check_integrity(&mut db).await?;
            Ok(schema)
        }
        .await;
        db.close().await?;
        result
    }

    async fn authenticate(directory: &Path, keys: &Keys, manifest: &str) -> Result<Self> {
        let data = limited(&directory.join(COMPANION), 4096)?;
        let schema = serde_json::from_slice::<serde_json::Value>(&data)?["personalSchema"]
            .as_i64()
            .context("Missing personal schema")?;
        let path = directory.join(PERSONAL);
        let image = Self {
            schema,
            digest: database_digest(&path)?,
        };
        // Authenticate the complete canonical record against the actual bytes
        // before giving a possibly substituted personal file to SQLite.
        ensure!(data.as_slice() == image.companion(keys, manifest)?, INVALID);
        ensure!(
            Self::schema(&path).await? == schema,
            "Personal schema mismatch"
        );
        Ok(image)
    }

    // Keep Python format 1 byte-compatible. A separate, canonical Rust record
    // binds the personal image and installation stamp to the *specific* sealed
    // manifest, including its random envelope. Never trust file names from JSON.
    fn companion(&self, keys: &Keys, manifest: &str) -> Result<Vec<u8>> {
        let secrets = keys.rust_keys()?;
        let marker = secrets.digest("isolation", MARKER);
        let tag = secrets.digest(
            "rust-snapshot-v1",
            &format!("{manifest}:{}:{}:{marker}", self.schema, self.digest),
        );
        Ok(serde_json::to_vec(&serde_json::json!({
            "format": 1,
            "manifestSha256": manifest,
            "personalSchema": self.schema,
            "personalSha256": self.digest,
            "marker": marker,
            "tag": tag,
        }))?)
    }
}

pub(super) async fn seal_snapshot(stage: &Path, keys: &Keys, recovery: &[u8]) -> Result<String> {
    let path = stage.join(PERSONAL);
    let personal = Personal {
        schema: Personal::schema(&path).await?,
        digest: database_digest(&path)?,
    };
    let database = database_digest(&stage.join(DB_FILE))?;
    let manifest = write_manifest(stage, keys, recovery, SCHEMA, database)?;
    platform::write_new(
        &stage.join(COMPANION),
        &personal.companion(keys, &manifest)?,
    )?;
    Ok(manifest)
}

pub(super) async fn seal_legacy(
    stage: &Path,
    keys: &Keys,
    recovery: &[u8],
    schema: i64,
    stream_id: &str,
) -> Result<String> {
    ensure!((21..=SCHEMA).contains(&schema), "Unsupported source schema");
    check_directory(stage, false)?;
    let path = stage.join(DB_FILE);
    inspect(&path, schema, keys, Some(stream_id)).await?;
    write_manifest(stage, keys, recovery, schema, database_digest(&path)?)
}

pub(super) struct Verified {
    manifest: Manifest,
    manifest_digest: String,
    keys: Keys,
    recovery: Secret,
    personal: Option<Personal>,
}

impl Verified {
    pub(super) fn is_native(&self) -> bool {
        self.personal.is_some()
    }

    pub(super) fn schema(&self) -> i64 {
        self.manifest.schema
    }

    pub(super) fn personal_schema(&self) -> Result<i64> {
        ensure!(self.manifest.schema == SCHEMA, "Unsupported Rust schema");
        Ok(self
            .personal
            .as_ref()
            .context("Missing Rust companion")?
            .schema)
    }

    pub(super) fn matches(&self, keys: &Keys, recovery: &[u8], manifest: &str) -> bool {
        self.keys == *keys
            && self.recovery.as_slice() == recovery
            && self.manifest_digest == manifest
    }

    pub(super) fn recheck(&self, directory: &Path, recovery: &Path) -> Result<()> {
        check_directory(directory, true)?;
        ensure!(
            crypto::sha256(&limited(&directory.join(MANIFEST), 65536)?) == self.manifest_digest
                && crypto::sha256(&limited(&directory.join(ENVELOPE), ENVELOPE_LIMIT)?)
                    == self.manifest.files.envelope
                && database_digest(&directory.join(DB_FILE))? == self.manifest.files.database,
            "Backup changed"
        );
        let sidecar = directory.join(COMPANION);
        let path = directory.join(PERSONAL);
        if let Some(personal) = &self.personal {
            ensure!(
                database_digest(&path)? == personal.digest
                    && limited(&sidecar, 4096)?.as_slice()
                        == personal.companion(&self.keys, &self.manifest_digest)?,
                "Rust backup changed"
            );
        } else {
            ensure!(
                !present(&path)? && !present(&sidecar)?,
                "Unexpected Rust companion"
            );
        }
        platform::check_private(
            recovery
                .parent()
                .context("Missing recovery key directory")?,
            true,
        )?;
        ensure!(key(recovery)? == self.recovery, INVALID);
        Ok(())
    }

    fn restore_central(&self, directory: &Path, root: &Path) -> Result<()> {
        platform::check_private(root, true)?;
        ensure!(
            fs::read_dir(root)?.next().is_none(),
            "Expected empty restore directory"
        );
        copy_verified(directory, root, DB_FILE, &self.manifest.files.database)?;
        platform::write_new(&root.join("session-key"), &self.keys.session)?;
        if let Some(vault) = &self.keys.vault {
            platform::write_new(&root.join("vault-key"), vault)?;
        }
        Ok(())
    }

    pub(super) fn restore_legacy(&self, directory: &Path, root: &Path) -> Result<Keys> {
        ensure!(
            self.personal.is_none() && (1..=SCHEMA).contains(&self.schema()),
            "Expected a legacy backup"
        );
        self.restore_central(directory, root)?;
        let keys = Keys::legacy(root)?;
        ensure!(keys == self.keys, INVALID);
        Ok(keys)
    }

    pub(super) fn restored_keys(&self, root: &Path) -> Result<Keys> {
        let keys = if self.is_native() {
            Keys::load(root)?
        } else {
            Keys::legacy(root)?
        };
        ensure!(keys == self.keys, INVALID);
        Ok(keys)
    }

    pub(super) fn restore_recovery_key(&self, root: &Path) -> Result<()> {
        self.restored_keys(root)?;
        let path = root.join(RECOVERY);
        platform::write_new(&path, &self.recovery)?;
        ensure!(key(&path)? == self.recovery, INVALID);
        Ok(())
    }

    /// Materialize only authenticated Rust images in the caller's new private
    /// directory. Never copy the recovery key into the published archive.
    pub(super) fn restore(&self, directory: &Path, root: &Path) -> Result<()> {
        self.personal_schema()?;
        let personal = self.personal.as_ref().context("Missing Rust companion")?;
        let secrets = self.keys.rust_keys()?;
        self.restore_central(directory, root)?;
        copy_verified(directory, root, PERSONAL, &personal.digest)?;
        platform::write_new(
            &root.join(MARKER),
            secrets.digest("isolation", MARKER).as_bytes(),
        )?;
        ensure!(Keys::load(root)? == self.keys, INVALID);
        Ok(())
    }
}

fn copy_verified(directory: &Path, root: &Path, name: &str, digest: &str) -> Result<()> {
    let dest = root.join(name);
    platform::write_new(&dest, &[])?;
    let mut file = private_writer(&dest)?;
    ensure!(
        stream_database(&directory.join(name), Some(&mut file))? == digest,
        "Backup changed during restore"
    );
    file.sync_all()?;
    drop(file);
    ensure!(database_digest(&dest)? == digest, "Invalid restored image");
    Ok(())
}

fn private_writer(path: &Path) -> Result<fs::File> {
    key_status::standalone(path)?;
    let mut options = fs::OpenOptions::new();
    options.write(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK);
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::OpenOptionsExt;
        use windows_sys::Win32::Storage::FileSystem::FILE_FLAG_OPEN_REPARSE_POINT;
        options
            .custom_flags(FILE_FLAG_OPEN_REPARSE_POINT)
            .share_mode(0);
    }
    let file = options.open(path)?;
    let metadata = file.metadata()?;
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        let current = path.symlink_metadata()?;
        ensure!(
            (metadata.dev(), metadata.ino()) == (current.dev(), current.ino())
                && metadata.nlink() == 1
                && metadata.mode() & 0o077 == 0,
            "Restore destination changed"
        );
        platform::check_private(path, false)?;
    }
    ensure!(
        metadata.is_file() && metadata.len() == 0,
        "Invalid restore destination"
    );
    Ok(file)
}

/// Authenticate both directions of format 1. Only Rust snapshots have a
/// companion. A keys-only verification never implies a successful rehearsal.
pub(crate) async fn verify(directory: &Path, recovery_key: &Path) -> Result<i64> {
    Ok(unpack(directory, recovery_key).await?.manifest.schema)
}

pub(super) async fn unpack(directory: &Path, recovery_key: &Path) -> Result<Verified> {
    check_directory(directory, true)?;
    let parent = recovery_key
        .parent()
        .context("Missing recovery key directory")?;
    ensure!(
        !recovery_key.starts_with(directory),
        "Keep the recovery key separate"
    );
    platform::check_private(parent, true)?;
    let data = limited(&directory.join(MANIFEST), 65536)?;
    // Serde also accepts structs in positional array form. Format 1 has
    // only named objects and scalar values, including the files member.
    ensure!(!data.contains(&b'['), "Invalid backup manifest");
    let manifest: Manifest =
        serde_json::from_slice(&data).map_err(|_| anyhow!("Invalid backup manifest"))?;
    let schema = manifest.schema;
    ensure!(
        manifest.format == 1 && (1..=SCHEMA).contains(&schema),
        "Unsupported backup format"
    );
    let path = directory.join(DB_FILE);
    let envelope = limited(&directory.join(ENVELOPE), ENVELOPE_LIMIT)?;
    let database = database_digest(&path)?;
    ensure!(
        manifest.files.database == database && manifest.files.envelope == crypto::sha256(&envelope),
        "Backup checksum mismatch"
    );
    let recovery = key(recovery_key)?;
    let keys = Keys::unpack(&recovery, schema, &database, &envelope)?;
    inspect(&path, schema, &keys, None)
        .await
        .map_err(|_| anyhow!("Cannot authenticate backup database and keys"))?;
    let manifest_digest = crypto::sha256(&data);
    let personal = if present(&directory.join(COMPANION))? {
        ensure!(schema == SCHEMA, "Unsupported Rust schema");
        let personal = Personal::authenticate(directory, &keys, &manifest_digest)
            .await
            .map_err(|_| anyhow!("Invalid Rust personal database"))?;
        Some(personal)
    } else {
        None
    };
    let verified = Verified {
        manifest,
        manifest_digest,
        keys,
        recovery,
        personal,
    };
    verified.recheck(directory, recovery_key)?;
    Ok(verified)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::Barrier;

    fn sample(vault: bool) -> Keys {
        Keys {
            session: Zeroizing::new(vec![1; 32]),
            vault: vault.then(|| Zeroizing::new(vec![2; 32])),
        }
    }

    #[test]
    fn opens_python_format_one_and_binds_both_aad_fields() -> Result<()> {
        // Python json.dumps, b64encode, AESGCM. Synthetic keys 01/02/03
        // repeated 32 times, nonce bytes(range(12)).
        let database = crypto::sha256(b"synthetic-db");
        for (vault, fixture) in [
            (
                false,
                "AAECAwQFBgcICQoLPJMFKbyTNGFf6A3Dnsu91Z2RL3t7nvNdXNxYL8YcSmYnPnDff0YoShZGAU9xB3A/9lXu7bHcnLX5BcWdQtUyF3rPlpNynJ+D2sTYp1rqSw==",
            ),
            (
                true,
                "AAECAwQFBgcICQoLPJMFKbyTNGFf6A3Dnsu91Z2RL3t7nvNdXNxYL8YcSmYnPnDff0YoShZGAU9xB3A/9lXu7bHcnLX5BcWdQtVjqnYd568E0MxXnhg55VW1/hUtre05v3i+pQUq8mm2P0+wFah3AEWyKrMBcOapM/kG2Yye70YhUAQK51VWYhoYLtgVrouR12xrG0AUdfs=",
            ),
        ] {
            let bytes = STANDARD.decode(fixture)?;
            let keys = Keys::unpack(&[3; 32], 25, &database, &bytes)?;
            assert!(keys == sample(vault));
            let envelope = keys.wrap(&[3; 32], 25, &database)?;
            assert_ne!(envelope, keys.wrap(&[3; 32], 25, &database)?);
            assert!(Keys::unpack(&[3; 32], 25, &database, &envelope)? == keys);
            assert!(Keys::unpack(&[3; 32], 24, &database, &envelope).is_err());
            assert!(Keys::unpack(&[3; 32], 25, &crypto::sha256(b"other"), &envelope).is_err());
            assert!(Keys::unpack(&[4; 32], 25, &database, &envelope).is_err());
            assert!(keys.wrap(&[1; 32], 25, &database).is_err());
            for index in [0, 12, envelope.len() - 1] {
                let mut bad = envelope.clone();
                bad[index] ^= 1;
                assert!(Keys::unpack(&[3; 32], 25, &database, &bad).is_err());
            }
        }
        for length in [0, 11, 12, 27, 28, 4097] {
            assert!(Keys::unpack(&[3; 32], 25, &database, &vec![0; length]).is_err());
        }
        Ok(())
    }

    #[test]
    fn rejects_authenticated_bad_key_lists_and_lengths() -> Result<()> {
        let encoded = STANDARD.encode([1; 32]);
        let pair = format!(r#""session-key":"{encoded}""#);
        let digest = crypto::sha256(b"synthetic-db");
        for json in [
            "{}".to_string(),
            format!(r#"["{encoded}"]"#),
            format!(r#"{{"vault-key":"{encoded}"}}"#),
            format!(r#"{{{pair},{pair}}}"#),
            format!(r#"{{{pair},"other":"{encoded}"}}"#),
            format!(r#"{{{pair},"vault-key":null}}"#),
            format!(r#"{{{pair},"vault-key":true}}"#),
            format!(r#"{{{pair},"vault-key":"!"}}"#),
            format!(r#"{{{pair},"vault-key":"{}"}}"#, STANDARD.encode([2; 31])),
            format!(r#"{{"session-key":"{}"}}"#, STANDARD.encode([1; 33])),
            format!(r#"{{"session-key":"{}"}}"#, STANDARD.encode([1; 31])),
        ] {
            let mut bytes = json.into_bytes();
            let nonce = crypto::random::<12>();
            cipher(&[3; 32])?
                .seal_in_place_append_tag(
                    aead::Nonce::assume_unique_for_key(nonce),
                    aead::Aad::from(aad(25, &digest).as_bytes()),
                    &mut bytes,
                )
                .unwrap();
            let envelope = [nonce.as_slice(), &bytes].concat();
            assert!(Keys::unpack(&[3; 32], 25, &digest, &envelope).is_err());
        }
        Ok(())
    }

    fn directory() -> Result<(tempfile::TempDir, PathBuf)> {
        let tmp = tempfile::tempdir()?;
        #[cfg(unix)]
        let state = tmp.path().canonicalize()?.join("state");
        #[cfg(windows)]
        let state = tmp.path().join("state");
        platform::create_dir(&state)?;
        platform::create_dir(&state.join("backups"))?;
        Ok((tmp, state))
    }

    #[test]
    fn concurrent_first_key_has_one_winner_and_lost_key_is_never_recreated() -> Result<()> {
        let (_tmp, state) = directory()?;
        let barrier = Barrier::new(12);
        std::thread::scope(|scope| -> Result<()> {
            let tasks: Vec<_> = (0..12)
                .map(|_| {
                    scope.spawn(|| {
                        barrier.wait();
                        recovery_key(&state)
                    })
                })
                .collect();
            for task in tasks {
                assert!(task.join().unwrap()? == key(&state.join(RECOVERY))?);
            }
            Ok(())
        })?;
        assert_eq!(fs::read_dir(&state)?.count(), 2);
        let prior = state.join("backups/older");
        platform::create_dir(&prior)?;
        fs::remove_file(state.join(RECOVERY))?;
        for name in [MANIFEST, ENVELOPE] {
            platform::write_new(&prior.join(name), b"damaged")?;
            assert!(recovery_key(&state).is_err());
            assert!(!state.join(RECOVERY).exists());
            fs::remove_file(prior.join(name))?;
        }
        for length in [0, 31, 33, 65536] {
            platform::write_new(&state.join(RECOVERY), &vec![1; length])?;
            assert!(recovery_key(&state).is_err());
            assert_eq!(state.join(RECOVERY).metadata()?.len(), length as u64);
            fs::remove_file(state.join(RECOVERY))?;
        }
        Ok(())
    }

    async fn profile(vault: bool) -> Result<(tempfile::TempDir, PathBuf)> {
        let (tmp, state) = directory()?;
        let keys = sample(vault);
        platform::write_new(&state.join("session-key"), &keys.session)?;
        let stamp = crypto::Secrets::state_stamp(&keys.session, MARKER)?;
        platform::write_new(&state.join(MARKER), stamp.as_bytes())?;
        let db = super::super::pool(&state.join(DB_FILE), true, false).await?;
        sqlx::raw_sql(include_str!("../schema.sql"))
            .execute(&db)
            .await?;
        sqlx::query("INSERT INTO users VALUES('id','fixture','synthetic','admin',1,0,0,NULL)")
            .execute(&db)
            .await?;
        if let Some(vault) = keys.vault {
            platform::write_new(&state.join("vault-key"), &vault)?;
            let secrets = crypto::Secrets::new(&keys.session, &vault)?;
            let (nonce, check) = secrets.seal(VAULT_CONTEXT, VAULT_MARK)?;
            sqlx::query("INSERT INTO vault_metadata VALUES(1,?,?)")
                .bind(nonce.to_vec())
                .bind(check)
                .execute(&db)
                .await?;
        }
        db.close().await;
        Ok((tmp, state))
    }

    fn stage(state: &Path, name: &str) -> Result<PathBuf> {
        let dir = state.join("backups").join(name);
        platform::create_dir(&dir)?;
        platform::write_new(&dir.join(DB_FILE), &fs::read(state.join(DB_FILE))?)?;
        Ok(dir)
    }

    #[tokio::test]
    async fn explicit_cli_seals_and_verifies_but_rejects_mixed_key_sources() -> Result<()> {
        use crate::config::{Cli, Command};
        use clap::Parser;
        let (_tmp, state) = profile(true).await?;
        let dir = stage(&state, "offline")?;
        let key = state.join(RECOVERY);
        let args = ["rc", "backup-keys", "--backup-dir", dir.to_str().unwrap()];
        let run = |options: &[&str]| {
            let cli = Cli::try_parse_from(args.into_iter().chain(options.iter().copied()));
            async move {
                let cli = cli?;
                let Some(Command::BackupKeys(form)) = cli.command else {
                    anyhow::bail!("Unexpected command");
                };
                form.run(cli.data_dir.as_deref()).await
            }
        };
        let state = state.to_str().unwrap();
        let key = key.to_str().unwrap();
        assert!(run(&[]).await.is_err());
        assert!(run(&["--seal"]).await.is_err());
        assert!(
            run(&["--seal", "--data-dir", state, "--recovery-key", key])
                .await
                .is_err()
        );
        assert!(
            run(&["--data-dir", state, "--recovery-key", key])
                .await
                .is_err()
        );
        assert!(!Path::new(key).exists());
        run(&["--seal", "--data-dir", state]).await?;
        run(&["--recovery-key", key]).await?;
        Ok(())
    }

    #[tokio::test]
    async fn authenticates_python_wrapped_session_version_and_vault_inventory() -> Result<()> {
        let (_tmp, state) = profile(true).await?;
        let dir = stage(&state, "rotated")?;
        let path = dir.join(DB_FILE);
        let db = super::super::pool(&path, false, false).await?;
        // session_keys.cipher with the synthetic root, nonce bytes(range(12))
        // and a 32-byte Web key. Version 7 is the authenticated context.
        let wrapped =
            STANDARD.decode("IxR1rWw1yhtEWe7/saVKMbQaMvzRnsvtTYQLuGU1sQkj2lbTbPR/E/QyoGGQFA1M")?;
        sqlx::query("INSERT INTO web_auth_key VALUES(1,7,?,?)")
            .bind((0..12_u8).collect::<Vec<_>>())
            .bind(wrapped)
            .execute(&db)
            .await?;
        db.close().await;
        inspect(&path, 25, &sample(true), None).await?;
        assert!(inspect(&path, 25, &sample(false), None).await.is_err());
        let mut wrong = sample(true);
        wrong.session[0] ^= 1;
        assert!(inspect(&path, 25, &wrong, None).await.is_err());
        let db = super::super::pool(&path, false, false).await?;
        sqlx::query("UPDATE web_auth_key SET version=8")
            .execute(&db)
            .await?;
        db.close().await;
        assert!(seal(&state, &dir).await.is_err());
        assert!(!dir.join(MANIFEST).exists());
        Ok(())
    }

    #[tokio::test]
    async fn swapped_databases_and_rehashed_envelopes_do_not_authenticate() -> Result<()> {
        let (_tmp, state) = profile(true).await?;
        let first = stage(&state, "one")?;
        let second = stage(&state, "two")?;
        let key = state.join(RECOVERY);
        let path = second.join(DB_FILE);
        let db = super::super::pool(&path, false, false).await?;
        sqlx::query("UPDATE users SET username='changed'")
            .execute(&db)
            .await?;
        db.close().await;
        seal(&state, &first).await?;
        seal(&state, &second).await?;
        let original = fs::read(first.join(MANIFEST))?;
        let mut manifest: Manifest = serde_json::from_slice(&original)?;
        let file = first.join(ENVELOPE);
        let envelope = fs::read(&file)?;
        fs::copy(second.join(ENVELOPE), &file)?;
        manifest.files.envelope = crypto::sha256(&fs::read(&file)?);
        fs::write(first.join(MANIFEST), serde_json::to_vec(&manifest)?)?;
        assert!(verify(&first, &key).await.is_err());
        fs::write(&file, &envelope)?;
        for data in [
            vec![b' '; 65537],
            br#"{"format":1,"schema":25,"files":{}}"#.to_vec(),
            br#"{"format":1,"format":1,"schema":25,"files":{}}"#.to_vec(),
        ] {
            fs::write(first.join(MANIFEST), data)?;
            assert!(verify(&first, &key).await.is_err());
        }
        fs::write(first.join(MANIFEST), original)?;
        verify(&first, &key).await?;
        fs::copy(path, first.join(DB_FILE))?;
        assert!(verify(&first, &key).await.is_err());
        Ok(())
    }

    #[test]
    fn streams_database_digests_beyond_the_private_key_file_limit() -> Result<()> {
        let (_tmp, state) = directory()?;
        let data = vec![0xa5; 1024 * 1024 + 37];
        let path = state.join(DB_FILE);
        platform::write_new(&path, &data)?;
        assert_eq!(database_digest(&path)?, crypto::sha256(&data));
        Ok(())
    }

    #[tokio::test]
    async fn seals_only_private_copies_and_verifies_with_and_without_vault() -> Result<()> {
        for vault in [false, true] {
            let (_tmp, state) = profile(vault).await?;
            let dir = stage(&state, "first")?;
            let key = state.join(RECOVERY);
            assert!(seal(&state, &state).await.is_err());
            assert!(!key.exists());
            assert_eq!(seal(&state, &dir).await?, 25);
            assert!(seal(&state, &dir).await.is_err());
            assert_eq!(verify(&dir, &key).await?, 25);
            assert_eq!(fs::read_dir(&dir)?.count(), 3);
            assert!(!dir.join(RECOVERY).exists());
            let original = platform::read(&key)?;
            fs::write(&key, [8; 32])?;
            assert!(verify(&dir, &key).await.is_err());
            fs::write(&key, &original)?;
            let second = stage(&state, "second")?;
            assert_eq!(seal(&state, &second).await?, 25);
            assert!(platform::read(&key)? == original);
            assert_ne!(
                fs::read(dir.join(ENVELOPE))?,
                fs::read(second.join(ENVELOPE))?
            );
            fs::copy(second.join(ENVELOPE), dir.join(ENVELOPE))?;
            assert!(verify(&dir, &key).await.is_err());
            fs::remove_file(&key)?;
            assert!(verify(&second, &key).await.is_err());
            assert!(seal(&state, &stage(&state, "third")?).await.is_err());
            assert!(!key.exists());
        }
        Ok(())
    }

    #[tokio::test]
    async fn wrong_profile_vault_session_or_pending_rotation_cannot_seal() -> Result<()> {
        let (_tmp, state) = profile(true).await?;
        let dir = stage(&state, "bad")?;
        let (_other_tmp, other) = profile(true).await?;
        fs::copy(other.join(DB_FILE), dir.join(DB_FILE))?;
        assert!(seal(&state, &dir).await.is_err());
        fs::copy(state.join(DB_FILE), dir.join(DB_FILE))?;
        for name in ["vault-key", "session-key", MARKER] {
            let path = state.join(name);
            let original = platform::read(&path)?;
            fs::write(&path, [9; 32])?;
            assert!(seal(&state, &dir).await.is_err());
            fs::write(&path, &original)?;
        }
        let db = super::super::pool(&dir.join(DB_FILE), false, false).await?;
        sqlx::query("UPDATE vault_manifest SET pending=2,decrypt_until=0")
            .execute(&db)
            .await?;
        db.close().await;
        assert!(seal(&state, &dir).await.is_err());
        assert!(!state.join(RECOVERY).exists());
        assert_eq!(fs::read_dir(&dir)?.count(), 1);
        Ok(())
    }

    #[cfg(unix)]
    #[test]
    fn recovery_key_must_be_private_regular_and_unlinked() -> Result<()> {
        use std::os::unix::fs::{PermissionsExt, symlink};
        let (_tmp, state) = directory()?;
        let path = state.join(RECOVERY);
        recovery_key(&state)?;
        assert_eq!(path.metadata()?.permissions().mode() & 0o777, 0o600);
        fs::set_permissions(&path, fs::Permissions::from_mode(0o644))?;
        assert!(recovery_key(&state).is_err());
        fs::set_permissions(&path, fs::Permissions::from_mode(0o600))?;
        let other = state.join("other");
        fs::hard_link(&path, &other)?;
        assert!(recovery_key(&state).is_err());
        fs::remove_file(&path)?;
        symlink(&other, &path)?;
        assert!(recovery_key(&state).is_err());
        fs::remove_file(&other)?;
        assert!(recovery_key(&state).is_err());
        assert!(!other.exists());
        Ok(())
    }
}
