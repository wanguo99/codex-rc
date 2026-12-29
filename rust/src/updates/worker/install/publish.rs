//! Switch only the installed RC. The publication lock covers both publishers.
//! An unverified rollback leaves the transaction in place for manual recovery.
mod window;
use super::{
    Access, Prepared, managed, platform,
    service::{Service, verify_file},
};
use crate::store::{SCHEMA, Store, snapshot};
use anyhow::{Context, Result, ensure};
use serde_json::{Value, json};
use std::{
    fs::{self, File},
    io,
    os::unix::fs::{OpenOptionsExt, PermissionsExt},
    path::{Path, PathBuf},
};

pub(super) enum Outcome {
    Checked,
    Published,
    RolledBack,
}

struct Transaction<'a> {
    root: &'a Path,
    current: PathBuf,
    old: PathBuf,
    new: PathBuf,
    journal: PathBuf,
    previous: &'a str,
    candidate: &'a str,
    record: Value,
    linked: bool,
    staged: bool,
    recorded: bool,
    window: Option<window::Window>,
    switched: bool,
}

impl Transaction<'_> {
    fn sync(&self) -> Result<()> {
        File::open(self.root)?.sync_all()?;
        Ok(())
    }

    fn stage(&mut self, prepared: &Prepared) -> Result<()> {
        let mut src = prepared.open_verified()?;
        let mut dst = File::options()
            .write(true)
            .create_new(true)
            .mode(0o700)
            .open(&self.new)?;
        self.staged = true;
        io::copy(&mut src, &mut dst)?;
        dst.set_permissions(fs::Permissions::from_mode(0o700))?;
        dst.sync_all()?;
        drop(dst);
        verify_file(&self.new, self.candidate, 1)?;
        prepared.recheck()?;
        fs::hard_link(&self.current, &self.old)?;
        self.linked = true;
        self.pair()?;
        platform::write_new(&self.journal, &serde_json::to_vec(&self.record)?)?;
        self.recorded = true;
        self.sync()
    }

    fn pair(&self) -> Result<()> {
        ensure!(
            verify_file(&self.current, self.previous, 2)?
                == verify_file(&self.old, self.previous, 2)?,
            "Missing rollback link"
        );
        Ok(())
    }

    fn matches(&self) -> Result<()> {
        ensure!(
            platform::read(&self.journal)?.as_slice() == serde_json::to_vec(&self.record)?,
            "Publication record changed"
        );
        Ok(())
    }

    fn write(&mut self, phase: &str, backup: Option<&Path>) -> Result<()> {
        self.matches()?;
        self.record["phase"] = json!(phase);
        if let Some(backup) = backup {
            self.record["backup"] = json!(
                backup
                    .file_name()
                    .and_then(|v| v.to_str())
                    .context("Missing backup name")?
            );
        }
        platform::replace_private(&self.journal, &serde_json::to_vec(&self.record)?)
    }

    fn clear(&mut self) -> Result<()> {
        if self.recorded {
            self.matches()?;
        }
        if self.linked {
            if self.switched {
                verify_file(&self.current, self.candidate, 1)?;
                verify_file(&self.old, self.previous, 1)?;
            } else {
                self.pair()?;
            }
            fs::remove_file(&self.old)?;
            self.linked = false;
        }
        if self.staged {
            verify_file(&self.new, self.candidate, 1)?;
            fs::remove_file(&self.new)?;
            self.staged = false;
        }
        if self.recorded {
            fs::remove_file(&self.journal)?;
            self.recorded = false;
        }
        self.sync()
    }

    async fn switch(
        &mut self,
        access: &mut Access<'_>,
        service: &Service<'_>,
        prepared: &Prepared,
    ) -> Result<()> {
        self.stage(prepared)?;
        Store::release_state(access.state, true).await?;
        service.unchanged(true)?;
        self.pair()?;
        access.boundary(Some("restarting")).await?;
        self.window = Some(window::Window::start(self.root, &prepared.offer().commit)?);
        service.stop()?;
        {
            let _stopped = platform::lock(access.state)?;
            Store::release_state(access.state, true).await?;
            let backup = snapshot::create(&access.state.join("central.sqlite3")).await?;
            let key = access.state.join("backup-key");
            let recheck_backup = snapshot::guard_switch(&backup, &key).await?;
            Store::release_state(access.state, true).await?;
            service.unchanged(false)?;
            self.pair()?;
            verify_file(&self.new, self.candidate, 1)?;
            self.write("switching", Some(&backup))?;
            // Check the still-live original login after the potentially slow
            // backup. No Web writer can run while this instance lock is held.
            access.boundary(None).await?;
            recheck_backup()?;
            self.matches()?;
            fs::rename(&self.new, &self.current)?;
            self.switched = true;
            self.staged = false;
            self.sync()?;
        }
        service.start(self.candidate).await?;
        Store::release_state(access.state, false).await?;
        Ok(())
    }

    async fn rollback(&mut self, state: &Path, service: &Service<'_>) -> Result<()> {
        service.stop()?;
        {
            let _stopped = platform::lock(state)?;
            Store::release_state(state, false).await?;
            service.unchanged(false)?;
            self.write("rollingBack", None)?;
            if self.switched {
                verify_file(&self.old, self.previous, 1)?;
                verify_file(&self.current, self.candidate, 1)?;
                fs::hard_link(&self.current, &self.new)?;
                self.staged = true;
                fs::rename(&self.old, &self.current)?;
                self.switched = false;
            } else {
                self.pair()?;
                fs::remove_file(&self.old)?;
            }
            self.linked = false;
            self.sync()?;
            verify_file(&self.current, self.previous, 1)?;
        }
        service.start(self.previous).await?;
        Store::release_state(state, false).await?;
        Ok(())
    }

    fn finish(&mut self, result: &str) -> Result<()> {
        self.window
            .take()
            .context("Missing publication window")?
            .finish(result)
    }
}

pub(super) async fn run(
    access: &mut Access<'_>,
    current: &Value,
    prepared: &Prepared,
    check_only: bool,
) -> Result<Outcome> {
    let root = access.root;
    let _lock = platform::named_lock(root, "publish.lock")?;
    managed::can_switch(root)?;
    let offer = prepared.offer();
    let service = Service::identify(root, access.state)?;
    Store::release_state(access.state, true).await?;
    let path = prepared.recheck()?;
    service.check(path)?;
    service.unchanged(true)?;
    access
        .boundary(if check_only { None } else { Some("switching") })
        .await?;
    if check_only {
        return Ok(Outcome::Checked);
    }
    let mut tx = Transaction {
        root,
        current: root.join("codex-rc"),
        old: root.join("codex-rc.old"),
        new: root.join("codex-rc.new"),
        journal: root.join("publish-transaction.json"),
        previous: &offer.previous_binary,
        candidate: &offer.binary,
        record: json!({"phase":"prepared","schema":SCHEMA,"from":current["commit"],"to":offer.commit,
            "manifest":offer.manifest_hash,"previousSha256":offer.previous_binary,"candidateSha256":offer.binary}),
        linked: false,
        staged: false,
        recorded: false,
        window: None,
        switched: false,
    };
    match tx.switch(access, &service, prepared).await {
        Ok(()) => {
            tx.finish("published")?;
            tx.clear()?;
            Ok(Outcome::Published)
        }
        Err(_) if tx.window.is_some() => {
            if let Err(error) = tx.rollback(access.state, &service).await {
                tx.finish("failed")?;
                return Err(error);
            }
            tx.finish("rolledBack")?;
            tx.clear()?;
            Ok(Outcome::RolledBack)
        }
        Err(error) => {
            tx.clear()?;
            Err(error)
        }
    }
}
