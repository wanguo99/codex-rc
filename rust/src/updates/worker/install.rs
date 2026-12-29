//! A verified offer is only a download choice. At each boundary re-read the
//! installation, enrollment, original session and the exact selected manifest.
mod publish;
mod service;
use super::{
    CACHE, JOB, LOCK, POLICY, REVOKED, authorized, channel, managed, mark, number, platform,
    public, read, save, trusted,
};
use crate::updates::{
    discovery::{Discovery, Failure, release_version},
    download,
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

#[cfg(test)]
mod tests;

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

fn github<'a>(root: &Path, policy: &Value, current: &'a Value) -> Result<Expected<'a>> {
    let key = managed::public_key(&platform::read(&root.join("config/github-public.pem"))?)?;
    ensure!(
        policy["releaseKey"] == crate::crypto::sha256(&key),
        "Changed verification key"
    );
    Ok(Expected {
        source: Source::Github,
        current,
        key,
        channel: if policy["channel"] == "preview" {
            "preview"
        } else {
            "stable"
        },
        commit: current["commit"]
            .as_str()
            .context("Missing previous commit")?,
    })
}

/// Never treat metadata as a signed offer. Missing attachments may be skipped,
/// but allow no alternate transport or version on a signature failure.
pub(super) async fn discover_remote(
    root: &Path,
    policy: &Value,
    current: &Value,
    check: &super::Check,
) -> (Result<Discovery, Failure>, Option<Offer>) {
    let found = match check.run().await {
        Ok(found) => found,
        Err(failure) => return (Err(failure), None),
    };
    let Some(candidate) = found.candidates.iter().find(|c| c.assets != Some(false)) else {
        return (Ok(found), None);
    };
    let preflight = async {
        let expected = github(root, policy, current)?;
        let offer = download::check(&candidate.version, &expected).await?;
        let path = root.join("codex-rc");
        tokio::task::spawn_blocking(move || {
            service::verify_file(&path, &offer.previous_binary, 1)?;
            Ok::<_, anyhow::Error>(offer)
        })
        .await?
    };
    match preflight.await {
        Ok(offer) => (Ok(found), Some(offer)),
        Err(_) => (Err(Failure::Unavailable), None),
    }
}

fn choose(remote: Option<Offer>, local: Option<Offer>) -> Option<(Source, Offer)> {
    match (remote, local) {
        (Some(git), Some(local))
            if release_version(&local.version) > release_version(&git.version) =>
        {
            Some((Source::Local, local))
        }
        (Some(git), _) => Some((Source::Github, git)),
        (_, Some(local)) => Some((Source::Local, local)),
        _ => None,
    }
}

pub(super) fn select(
    state: &Path,
    policy: &Value,
    cache: &mut Value,
    failed: bool,
    remote: Option<Offer>,
    local: Option<Offer>,
) -> bool {
    let local = local.filter(|_| managed::local_binding(state, policy).is_some());
    if let Some((source, offer)) = choose(remote, local) {
        if source == Source::Local {
            cache["source"] = json!("local");
            cache["localPublisher"] = policy["localPublisher"].clone();
            cache["publisherBinding"] = policy["publisherBinding"].clone();
            cache["localCommit"] = json!(offer.commit);
        }
        cache["releaseCommit"] = json!(offer.commit);
        cache["latest"] = json!(offer.version);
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
    fn selected(&self, current: &Value) -> Result<(String, String)> {
        let target = self.job["target"].as_str().context("Missing target")?;
        let offer = &self.cache;
        let age = number()
            - offer["checkedAt"]
                .as_f64()
                .context("Unverified offer age")?;
        ensure!(
            (0.0..86400.0).contains(&age)
                && self.job["source"] == offer["source"]
                && offer["installable"] == true
                && offer["channel"] == channel(&self.policy)
                && offer["currentCommit"] == current["commit"]
                && crate::updates::offer(offer) == self.job["offer"]
                && match self.job["source"].as_str() {
                    Some("local") =>
                        offer["localCommit"] == target
                            && offer["localPublisher"] == self.policy["localPublisher"]
                            && offer["publisherBinding"] == self.policy["publisherBinding"],
                    Some("github") =>
                        offer["latest"] == target
                            && offer["localCommit"].is_null()
                            && offer["publisherBinding"].is_null(),
                    _ => false,
                },
            "Selected update changed"
        );
        Ok((
            target.to_owned(),
            offer["manifestHash"]
                .as_str()
                .context("Missing signed offer")?
                .to_owned(),
        ))
    }

    fn progress(&mut self, state: &Path, progress: download::Progress) -> Result<()> {
        let _mailbox = platform::named_lock(state, LOCK)?;
        ensure!(
            read(state, JOB)? == self.job
                && read(state, POLICY)? == self.policy
                && read(state, CACHE)? == self.cache
                && self.job["state"] == "downloading"
                && self.cache["archiveBytes"] == progress.total_bytes
                && progress.downloaded_bytes > self.job["downloadedBytes"].as_u64().unwrap_or(0)
                && progress.downloaded_bytes <= progress.total_bytes,
            "Download progress changed"
        );
        self.job["downloadedBytes"] = json!(progress.downloaded_bytes);
        self.job["totalBytes"] = json!(progress.total_bytes);
        save(state, JOB, &self.job)
    }

    async fn validate(&mut self, root: &Path, state: &Path, phase: Option<&str>) -> Result<()> {
        Access {
            root,
            state,
            policy: self.policy.clone(),
            task: Some(self),
        }
        .boundary(phase)
        .await
    }

    async fn execute(
        &mut self,
        root: &Path,
        state: &Path,
        current: &Value,
    ) -> Result<publish::Outcome> {
        let (target, hash) = self.selected(current)?;
        self.validate(root, state, None).await?;
        let prepared = if self.job["source"] == "github" {
            let expected = github(root, &self.policy, current)?;
            let inbox =
                download::fetch(root, &target, &hash, &expected, |p| self.progress(state, p))
                    .await?;
            self.validate(root, state, Some("verifying")).await?;
            ensure!(
                inbox.offer().manifest_hash == hash,
                "Downloaded offer changed"
            );
            let root = root.to_path_buf();
            let policy = self.policy.clone();
            let current = current.clone();
            tokio::task::spawn_blocking(move || {
                let expected = github(&root, &policy, &current)?;
                release::prepare(&root, inbox.path(), &expected, &target, &hash)
            })
            .await??
        } else {
            let input = Input::new(root, state, &self.policy, current)?;
            self.validate(root, state, Some("verifying")).await?;
            tokio::task::spawn_blocking(move || input.prepare(&target, &hash)).await??
        };
        ensure!(
            self.cache["latest"] == prepared.offer().version
                && self.cache["archiveBytes"] == prepared.offer().size
                && self.cache["releaseCommit"] == prepared.offer().commit,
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
                        &json!({"source":"github","currentCommit":self.cache["releaseCommit"],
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
                && (self
                    .task
                    .as_ref()
                    .is_some_and(|t| t.job["source"] == "github")
                    || managed::local_binding(self.state, &self.policy).is_some()),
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
