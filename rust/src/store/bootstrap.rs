//! Only interactive first setup may create state. Never infer a setup from
//! loose keys, a database, a Python marker or a partially written file.
use super::*;
use crate::tls;

const INIT: &str = ".rust-init-v1";
const READY: &str = ".rust-ready-v1";
const SESSION: &str = "session-key";
const VAULT: &str = "vault-key";
pub(super) const MUTE_OWNERS: &str = "CREATE TABLE thread_mute_owners(workspace TEXT NOT NULL,user TEXT NOT NULL,target TEXT NOT NULL,thread TEXT NOT NULL,scope TEXT NOT NULL,PRIMARY KEY(workspace,user,target,thread));";
pub(super) const PLAN_PREFERENCES: &str = "CREATE TABLE plan_preferences(workspace TEXT NOT NULL,user TEXT NOT NULL,stage_order TEXT NOT NULL,PRIMARY KEY(workspace,user));";
pub(super) const MENUS: &str = "CREATE TABLE session_menus(workspace TEXT NOT NULL,user TEXT NOT NULL,shortcuts TEXT NOT NULL,action_order TEXT NOT NULL,PRIMARY KEY(workspace,user));";
pub(super) const CHAT_CONTROLS: &str = "CREATE TABLE chat_controls(workspace TEXT NOT NULL,user TEXT NOT NULL,swipe_left TEXT NOT NULL,buttons TEXT NOT NULL,PRIMARY KEY(workspace,user));";
pub(super) const PERSONAL_SCHEMA: &str = "CREATE TABLE appearance(workspace TEXT,user TEXT,data TEXT NOT NULL, PRIMARY KEY(workspace,user));
    CREATE TABLE reading(target TEXT,scope TEXT,thread TEXT,archived INTEGER,
        revision INTEGER NOT NULL,mark TEXT,PRIMARY KEY(target,scope,thread,archived));";

pub(super) const DELETIONS: &str = "CREATE TABLE thread_deletions(
    target TEXT,scope TEXT,thread TEXT,workspace TEXT NOT NULL,user TEXT NOT NULL,
    epoch TEXT NOT NULL,pending INTEGER NOT NULL,PRIMARY KEY(target,scope,thread));
    CREATE INDEX thread_deletions_pending ON thread_deletions(pending) WHERE pending=1;";

pub(super) const DISMISSALS: &str = "CREATE TABLE thread_dismissals(
    target TEXT NOT NULL,binding TEXT NOT NULL,thread TEXT NOT NULL,scope TEXT NOT NULL,
    marker BLOB NOT NULL CHECK(length(marker)=32),PRIMARY KEY(target,binding,thread,scope,marker));";

pub(super) const TERMINALS: &str = "CREATE TABLE thread_terminals(
    target TEXT NOT NULL,binding TEXT NOT NULL,thread TEXT NOT NULL,scope TEXT NOT NULL,
    slot INTEGER NOT NULL CHECK(slot BETWEEN 1 AND 4),
    instance TEXT NOT NULL CHECK(length(instance)=32 AND instance NOT GLOB '*[^0-9a-f]*'),
    state TEXT NOT NULL CHECK(state IN ('active','idle','unknown','ended')),
    confirmed_at INTEGER NOT NULL CHECK(confirmed_at BETWEEN 1 AND 8640000000000000),
    PRIMARY KEY(target,binding,thread,scope,slot));";

pub(super) const PLANS:&str="CREATE TABLE thread_plans(
    target TEXT NOT NULL,binding TEXT NOT NULL,thread TEXT NOT NULL,scope TEXT NOT NULL,
    confirmed_at INTEGER NOT NULL,nonce BLOB NOT NULL CHECK(length(nonce)=12),ciphertext BLOB NOT NULL,
    PRIMARY KEY(target,binding,thread,scope));";

pub(super) fn present(path: &Path) -> Result<bool> {
    match path.symlink_metadata() {
        Ok(_) => {
            platform::check_private(path, false)?;
            Ok(true)
        }
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => Ok(false),
        Err(error) => Err(error.into()),
    }
}

pub(super) fn installed(dir: &Path) -> Result<bool> {
    ensure!(
        !present(&dir.join(".portable-init"))?,
        "Foreign initialization marker"
    );
    let pending = present(&dir.join(INIT))?;
    ensure!(
        pending || !present(&dir.join(READY))?,
        "Unexpected setup seal"
    );
    Ok(!pending && present(&dir.join(MARKER))?)
}

fn scratch(name: &str) -> bool {
    // A killed process may leave a scratch SQLite journal. Never read,
    // adopt or remove these orphans, even when the basename is recognized.
    let base = ["-journal", "-shm", "-wal"]
        .iter()
        .find_map(|s| name.strip_suffix(s))
        .unwrap_or(name);
    base.strip_prefix(".private-write-")
        .is_some_and(|s| s.len() == 32 && s.bytes().all(|c| c.is_ascii_hexdigit()))
}

#[derive(serde::Serialize, serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Setup {
    owner: uuid::Uuid,
    loopback_tls: bool,
}

impl Setup {
    pub(super) fn require_new(config: &Config) -> Result<()> {
        let dir = &config.dir;
        ensure!(!installed(dir)?, "Administrator already exists.");
        ensure!(
            !present(&dir.join(INIT))?,
            "Interrupted setup. Resume interactive service startup."
        );
        Self::inspect(config)
    }

    pub(super) fn inspect(config: &Config) -> Result<()> {
        let dir = &config.dir;
        let pending = present(&dir.join(INIT))?;
        let sealed = present(&dir.join(READY))?;
        let complete = present(&dir.join(MARKER))?;
        for entry in fs::read_dir(dir)? {
            let entry = entry?;
            let name = entry.file_name();
            let name = name.to_str().context("Unknown state file")?;
            ensure!(
                matches!(name, "central.toml" | "rust-server.lock")
                    || scratch(name)
                    || pending
                        && (matches!(name, INIT | READY | MARKER | SESSION | VAULT)
                            || config.generate_tls && matches!(name, "tls.crt" | "tls.key")
                            || (sealed || complete) && matches!(name, DB_FILE | PERSONAL)),
                "Refusing to open an unmarked data directory"
            );
            platform::check_private(&entry.path(), false)?;
            if name == "rust-server.lock" {
                ensure!(entry.metadata()?.len() == 0, "Unexpected state lock");
            }
        }
        Ok(())
    }

    // Recheck after taking the directory lock. Another process may have
    // completed initialization between discovery and acquiring that lock.
    pub(super) fn begin(config: &Config) -> Result<Self> {
        Self::inspect(config)?;
        let path = config.dir.join(INIT);
        if present(&path)? {
            let bytes = platform::read(&path)?;
            let setup: Self =
                serde_json::from_slice(&bytes).context("Invalid Rust setup marker")?;
            ensure!(
                setup.owner.get_version_num() == 4
                    && setup.loopback_tls == config.generate_tls
                    && serde_json::to_vec(&setup)? == *bytes,
                "Invalid Rust setup marker"
            );
            Ok(setup)
        } else {
            let setup = Self {
                owner: uuid::Uuid::new_v4(),
                loopback_tls: config.generate_tls,
            };
            platform::write_new(&path, &serde_json::to_vec(&setup)?)?;
            Ok(setup)
        }
    }

    pub(super) fn materials(&self, config: &Config) -> Result<(Secrets, String)> {
        let dir = &config.dir;
        let ready = dir.join(READY);
        let sealed = present(&ready)?;
        let complete = present(&dir.join(MARKER))?;
        let has_db = present(&dir.join(DB_FILE))?;
        let has_personal = present(&dir.join(PERSONAL))?;
        ensure!(
            (!has_db || has_personal) && (!complete || has_db),
            "Incomplete Rust databases"
        );
        let session = dir.join(SESSION);
        let vault = dir.join(VAULT);
        let fixed = sealed || complete || has_db || has_personal;
        let cert = self.loopback_tls && present(&config.cert)?;
        let key = self.loopback_tls && present(&config.key)?;
        ensure!(!cert || key, "Missing original TLS key");
        if !present(&session)? {
            ensure!(
                !fixed && !present(&vault)? && !key,
                "Missing original session key"
            );
            platform::write_new(&session, &crypto::random::<32>())?;
        }
        let session = platform::read(&session)?;
        ensure!(session.len() == 32, "Invalid session key");
        if !present(&vault)? {
            ensure!(!fixed && !key, "Missing original vault key");
            platform::write_new(&vault, &crypto::random::<32>())?;
        }
        let vault = platform::read(&vault)?;
        let keys = Secrets::new(&session, &vault)?;
        if self.loopback_tls && !cert {
            ensure!(!fixed, "Missing original TLS material");
            let pem = if key {
                tls::issue_for_existing_key(std::str::from_utf8(&platform::read(&config.key)?)?)?
            } else {
                let (pem, key) = tls::generate_loopback()?;
                platform::write_new(&config.key, key.as_bytes())?;
                pem
            };
            platform::write_new(&config.cert, pem.as_bytes())?;
        }
        let (_, fingerprint) = tls::load(config)?;
        let stamp = keys.digest(
            "rust-setup-v1",
            &format!(
                "{}:{}:{}:{}",
                self.owner,
                self.loopback_tls,
                crypto::sha256(&vault),
                fingerprint
            ),
        );
        if complete {
            verify_marker(dir, &keys)?;
        }
        Ok((keys, stamp))
    }

    // The signed receipt is the only durable commit of the initial account.
    // Before it exists scratch files have no authority. Afterwards a restart
    // publishes only the original images, and never generates another password.
    // Layout: 64 ASCII hex MAC, big-endian personal image length, both images.
    pub(super) async fn databases(
        &self,
        dir: &Path,
        keys: &Secrets,
        stamp: &str,
        credentials: Option<(&str, Zeroizing<String>, String)>,
    ) -> Result<Option<Initial>> {
        let ready = dir.join(READY);
        let personal = dir.join(PERSONAL);
        let central = dir.join(DB_FILE);
        let mut initial = None;
        let sign = |images: &[u8]| {
            keys.digest(
                "rust-images-v1",
                &format!("{stamp}:{}", crypto::sha256(images)),
            )
        };
        if !present(&ready)? {
            if present(&dir.join(MARKER))? {
                // Marker publication was durable, cleanup stopped at INIT.
                verify_personal(&personal).await?;
                return Ok(None);
            }
            ensure!(
                !present(&personal)? && !present(&central)?,
                "Unsealed setup databases"
            );
            let scratch = Scratch::new(dir).await?;
            prepare_personal(&scratch.db, true).await?;
            let first = scratch.image().await?;
            let (second, admin) = self.admin_image(dir, keys, credentials).await?;
            let mut images = Zeroizing::new(vec![0; 64]);
            images.extend_from_slice(&u32::try_from(first.len())?.to_be_bytes());
            images.extend_from_slice(&first);
            images.extend_from_slice(&second);
            ensure!(
                images.len() <= 1024 * 1024,
                "Initial database images exceed private file limit"
            );
            let mac = sign(&images[64..]);
            images[..64].copy_from_slice(mac.as_bytes());
            platform::write_new(&ready, &images)?;
            initial = Some(admin);
        }
        let bytes = platform::read(&ready)?;
        ensure!(
            bytes.len() > 68 && sign(&bytes[64..]).as_bytes() == &bytes[..64],
            "Invalid setup receipt or changed materials"
        );
        let length = u32::from_be_bytes(bytes[64..68].try_into()?) as usize;
        ensure!(
            length > 0 && length < bytes.len() - 68,
            "Invalid setup images"
        );
        let (first, second) = bytes[68..].split_at(length);
        // Verify all already published files before creating any missing one.
        for (path, expected) in [(&personal, first), (&central, second)] {
            if present(path)? {
                ensure!(
                    platform::read(path)?.as_slice() == expected,
                    "Unexpected setup database"
                );
            }
        }
        for (path, expected) in [(&personal, first), (&central, second)] {
            if !present(path)? {
                platform::write_new(path, expected)?;
            }
        }
        verify_personal(&personal).await?;
        Ok(initial)
    }

    async fn admin_image(
        &self,
        dir: &Path,
        keys: &Secrets,
        credentials: Option<(&str, Zeroizing<String>, String)>,
    ) -> Result<(Zeroizing<Vec<u8>>, Initial)> {
        let scratch = Scratch::new(dir).await?;
        let mut tx = scratch.db.begin().await?;
        sqlx::raw_sql(include_str!("../schema.sql"))
            .execute(&mut *tx)
            .await?;
        let (nonce, encrypted) = keys.seal(VAULT_CONTEXT, VAULT_MARK)?;
        sqlx::query("INSERT INTO vault_metadata VALUES(1,?,?)")
            .bind(nonce.to_vec())
            .bind(encrypted)
            .execute(&mut *tx)
            .await?;
        let (username, password, hash) = if let Some(prepared) = credentials {
            prepared
        } else {
            let password = Zeroizing::new(crypto::token());
            let hash = crypto::hash_password(&password)?;
            ("admin", password, hash)
        };
        let owner = self.owner.to_string();
        insert_user_id(&mut tx, &owner, username, &hash, "admin").await?;
        tx.commit().await?;
        Ok((scratch.image().await?, (owner, password)))
    }

    pub(super) async fn verify_owner(&self, db: &SqlitePool) -> Result<()> {
        let owner: Option<(String,String)> = sqlx::query_as("SELECT u.id,u.username FROM users u
            JOIN workspaces w ON w.owner_id=u.id
            JOIN memberships m ON m.user_id=u.id AND m.workspace_id=w.id AND m.role='owner'
            WHERE u.platform_role='admin' AND u.enabled=1
              AND u.must_change_password=1 AND u.departed_at IS NULL AND (SELECT count(*) FROM users)=1")
            .fetch_optional(db).await?;
        ensure!(
            owner.is_some_and(|(id, name)| id == self.owner.to_string()
                && crate::auth::normalize(&name).is_ok_and(|normalized| normalized == name)),
            "Unexpected setup administrator"
        );
        Ok(())
    }

    pub(super) fn finish(&self, dir: &Path, keys: &Secrets) -> Result<()> {
        let marker = dir.join(MARKER);
        if !present(&marker)? {
            platform::write_new(&marker, keys.digest("isolation", MARKER).as_bytes())?;
        }
        verify_marker(dir, keys)?;
        let ready = dir.join(READY);
        if present(&ready)? {
            fs::remove_file(ready)?;
            #[cfg(unix)]
            fs::File::open(dir)?.sync_all()?;
        }
        fs::remove_file(dir.join(INIT))?;
        #[cfg(unix)]
        fs::File::open(dir)?.sync_all()?;
        Ok(())
    }
}

struct Scratch {
    db: SqlitePool,
    path: std::path::PathBuf,
}

impl Scratch {
    async fn new(dir: &Path) -> Result<Self> {
        let path = dir.join(format!(".private-write-{}", uuid::Uuid::new_v4().simple()));
        let db = pool(&path, true, false).await?;
        Ok(Self { db, path })
    }

    async fn image(self) -> Result<Zeroizing<Vec<u8>>> {
        self.db.close().await;
        platform::read(&self.path)
    }
}

impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.path);
    }
}

#[cfg(test)]
mod tests;
