//! A verified offer is only a download choice. At each boundary re-read the
//! installation, enrollment, original session and the exact selected manifest.
mod publish;
mod service;
use super::{
    CACHE, JOB, LOCK, POLICY, REVOKED, authorized, channel, managed, mark, number, platform,
    public, read, save, trusted,
};
use crate::{
    store::Store,
    updates::release::{self, Expected, Offer, Prepared, Source},
    web,
};
use anyhow::{Context, Result, ensure};
use serde_json::{Value, json};
use std::path::{Path, PathBuf};

const RECOVER: &str = "切换或回退未能核验，请停服后人工核对程序、备份和事务记录。";
const FAILED: &str = "升级未完成，请核对签名、运行状态和发布记录。";
const ROLLED_BACK: &str = "升级未完成，已核验先前运行版本。";

struct Input {
    root: PathBuf,
    current: Value,
    policy: Value,
    publisher: managed::Local,
}

/// Validate a private directory of signed attachments without enqueueing a
/// job or stopping RC. A local source is always read from the enrolled path.
#[derive(clap::Args)]
pub(crate) struct Verify {
    #[arg(long)]
    root: PathBuf,
    /// Use the enrolled repository key instead of the local publisher key.
    #[arg(long)]
    github_inbox: Option<PathBuf>,
}

impl Verify {
    pub(crate) async fn run(self) -> Result<Value> {
        let root = self.root;
        let state = managed::validate_root(&root)?;
        Store::require_stamp(&state)?;
        let _owner = platform::named_lock(&state, "update-worker.lock")?;
        let _publish = platform::named_lock(&root, "publish.lock")?;
        managed::can_switch(&root)?;
        let policy = read(&state, POLICY)?;
        ensure!(trusted(&root, &policy)?, "Update key changed");
        let current = web::package_info().await?;
        let (source, inbox, key) = if let Some(dir) = self.github_inbox {
            (
                Source::Github,
                dir,
                managed::public_key(&platform::read(&root.join("config/github-public.pem"))?)?,
            )
        } else {
            let local =
                managed::local_binding(&state, &policy).context("Missing local publisher")?;
            (Source::Local, local.source, local.key)
        };
        let expected = Expected {
            commit: current["commit"].as_str().context("Missing commit")?,
            channel: channel(&policy),
            current: &current,
            key,
            source,
        };
        let offer = release::inspect(&root, &inbox, &expected)?;
        let target = match source {
            Source::Github => &offer.version,
            Source::Local => &offer.commit,
        };
        let prepared = release::prepare(&root, &inbox, &expected, target, &offer.manifest_hash)?;
        prepared.recheck()?;
        ensure!(
            read(&state, POLICY)? == policy
                && trusted(&root, &policy)?
                && (source == Source::Github || managed::local_binding(&state, &policy).is_some()),
            "Enrollment changed"
        );
        Ok(
            json!({"commit":offer.commit,"version":offer.version,"manifestHash":offer.manifest_hash,
            "bytes":offer.size,"state":"verified"}),
        )
    }
}

impl Input {
    fn new(root: &Path, state: &Path, policy: &Value, current: &Value) -> Result<Self> {
        let publisher =
            managed::local_binding(state, policy).context("Local publisher not enrolled")?;
        Ok(Self {
            root: root.into(),
            current: current.clone(),
            policy: policy.clone(),
            publisher,
        })
    }
    fn expected(&self) -> Result<Expected<'_>> {
        Ok(Expected {
            commit: self.current["commit"].as_str().context("Missing commit")?,
            channel: channel(&self.policy),
            current: &self.current,
            key: self.publisher.key,
            source: Source::Local,
        })
    }
    fn inspect(&self) -> Result<Offer> {
        release::inspect(&self.root, &self.publisher.source, &self.expected()?)
    }
    fn prepare(&self, target: &str, hash: &str) -> Result<Prepared> {
        release::prepare(
            &self.root,
            &self.publisher.source,
            &self.expected()?,
            target,
            hash,
        )
    }
}

pub(super) async fn inspect_local(
    root: &Path,
    state: &Path,
    policy: &Value,
    current: &Value,
) -> Option<Offer> {
    let input = Input::new(root, state, policy, current).ok()?;
    tokio::task::spawn_blocking(move || input.inspect())
        .await
        .ok()?
        .ok()
}

pub(super) fn select(
    state: &Path,
    policy: &Value,
    cache: &mut Value,
    failed: bool,
    local: Option<Offer>,
) -> bool {
    if let Some(offer) = local
        && managed::local_binding(state, policy).is_some()
    {
        cache["source"] = json!("local");
        cache["localPublisher"] = policy["localPublisher"].clone();
        cache["publisherBinding"] = policy["publisherBinding"].clone();
        cache["latest"] = json!(offer.version);
        cache["localCommit"] = json!(offer.commit);
        cache["manifestHash"] = json!(offer.manifest_hash);
        cache["archiveBytes"] = json!(offer.size);
        cache["checkedAt"] = json!(number());
        cache["installable"] = json!(true);
        cache["error"] = Value::Null;
        return false;
    }
    if !failed && !policy["localPublisher"].is_null() && cache["latest"].is_null() {
        cache["error"] = json!("仅核对了 GitHub，本地源暂不可用。");
    }
    failed
}

pub(super) struct Task {
    pub(super) job: Value,
    pub(super) policy: Value,
    pub(super) cache: Value,
}

impl Task {
    fn selected(&self, current: &Value) -> Result<(&str, &str)> {
        let offer = &self.job["offer"];
        let target = self.job["target"].as_str().context("Missing target")?;
        ensure!(
            self.job["source"] == "local"
                && self.cache["source"] == "local"
                && self.cache["installable"] == true
                && self.cache["channel"] == channel(&self.policy)
                && self.cache["currentCommit"] == current["commit"]
                && self.cache["localCommit"] == target
                && self.cache["localPublisher"] == self.policy["localPublisher"]
                && self.cache["publisherBinding"] == self.policy["publisherBinding"]
                && [
                    "manifestHash",
                    "currentCommit",
                    "publisherBinding",
                    "latest",
                    "localCommit"
                ]
                .iter()
                .all(|k| self.cache[*k] == offer[*k]),
            "Selected update changed"
        );
        Ok((
            target,
            offer["manifestHash"]
                .as_str()
                .context("Missing signed offer")?,
        ))
    }

    async fn execute(
        &mut self,
        root: &Path,
        state: &Path,
        current: &Value,
    ) -> Result<publish::Outcome> {
        let input = Input::new(root, state, &self.policy, current)?;
        let (target, hash) = self.selected(current)?;
        let target = target.to_owned();
        let hash = hash.to_owned();
        let mut access = Access {
            root,
            state,
            policy: self.policy.clone(),
            task: Some(self),
        };
        access.boundary(Some("verifying")).await?;
        let prepared = tokio::task::spawn_blocking(move || input.prepare(&target, &hash)).await??;
        ensure!(
            self.cache["latest"] == prepared.offer().version
                && self.cache["archiveBytes"] == prepared.offer().size,
            "Offer no longer matches release"
        );
        let mut access = Access {
            root,
            state,
            policy: self.policy.clone(),
            task: Some(self),
        };
        publish::run(&mut access, current, &prepared, false).await
    }

    pub(super) async fn install(
        mut self,
        root: &Path,
        state: &Path,
        current: &Value,
    ) -> Result<Value> {
        let result = self.execute(root, state, current).await;
        let _mail = platform::named_lock(state, LOCK)?;
        let actual = read(state, JOB)?;
        if actual != self.job {
            return Ok(public(&actual));
        }
        match result {
            Ok(publish::Outcome::Published) => {
                if read(state, CACHE)? == self.cache {
                    save(
                        state,
                        CACHE,
                        &json!({"source":"github","currentCommit":self.cache["localCommit"],
                        "channel":channel(&self.policy),"nextCheck":number()+60.0}),
                    )?;
                }
                mark(state, &mut self.job, "completed", None)?;
            }
            Ok(publish::Outcome::RolledBack) => {
                mark(state, &mut self.job, "rolledBack", Some(ROLLED_BACK))?
            }
            _ => {
                let recovery = self.job["restarting"] == true
                    && root
                        .join("publish-transaction.json")
                        .symlink_metadata()
                        .is_ok();
                // Even with an unreadable or newer ledger, record the failure in
                // the private mailbox. An operational error never grants access.
                let error = if recovery {
                    RECOVER
                } else {
                    match (
                        read(state, POLICY),
                        authorized(state, &self.policy, &self.job).await,
                    ) {
                        (Ok(policy), Ok(valid)) if !valid || policy != self.policy => REVOKED,
                        _ => FAILED,
                    }
                };
                mark(state, &mut self.job, "failed", Some(error))?;
            }
        }
        Ok(public(&self.job))
    }
}

struct Access<'a> {
    root: &'a Path,
    state: &'a Path,
    policy: Value,
    task: Option<&'a mut Task>,
}

impl Access<'_> {
    async fn boundary(&mut self, phase: Option<&str>) -> Result<()> {
        let _mail = platform::named_lock(self.state, LOCK)?;
        ensure!(
            read(self.state, POLICY)? == self.policy
                && trusted(self.root, &self.policy)?
                && managed::local_binding(self.state, &self.policy).is_some(),
            "Publisher or enrollment changed"
        );
        if let Some(task) = &mut self.task {
            ensure!(
                read(self.state, JOB)? == task.job
                    && read(self.state, CACHE)? == task.cache
                    && authorized(self.state, &self.policy, &task.job).await?,
                "Operation or authorization changed"
            );
            if let Some(name) = phase {
                let restarting = name == "restarting";
                task.job["restarting"] = json!(restarting);
                mark(
                    self.state,
                    &mut task.job,
                    if restarting { "switching" } else { name },
                    None,
                )?;
            }
        } else {
            ensure!(
                !super::active(&read(self.state, JOB)?),
                "Managed update in progress"
            );
        }
        Ok(())
    }
}

/// The fixed owner launcher is invoked in the verified private root. Neither
/// artifact locations, executable names nor service names are command arguments.
#[derive(clap::Args)]
pub(crate) struct Publisher {
    #[arg(long)]
    publisher: String,
    #[arg(long)]
    check_only: bool,
}

impl Publisher {
    pub(crate) async fn run(self) -> Result<Value> {
        let root = std::env::current_dir()?;
        let state = managed::validate_root(&root)?;
        Store::require_stamp(&state)?;
        let _owner = platform::named_lock(&state, "update-worker.lock")?;
        let policy = read(&state, POLICY)?;
        ensure!(
            policy["localPublisher"] == self.publisher,
            "Publisher not enrolled"
        );
        let current = web::package_info().await?;
        let input = Input::new(&root, &state, &policy, &current)?;
        let prepared = tokio::task::spawn_blocking(move || {
            let offer = input.inspect()?;
            input.prepare(&offer.commit, &offer.manifest_hash)
        })
        .await??;
        let mut access = Access {
            root: &root,
            state: &state,
            policy,
            task: None,
        };
        let result = match publish::run(&mut access, &current, &prepared, self.check_only).await? {
            publish::Outcome::Checked => "checked",
            publish::Outcome::Published => "published",
            publish::Outcome::RolledBack => {
                anyhow::bail!("Verified previous version after rollback")
            }
        };
        Ok(json!({"state":result,"commit":prepared.offer().commit}))
    }
}
