use super::{
    process::{self, Query},
    records::{self, object},
};
use crate::{
    platform,
    updates::{managed, release::manifest::is_hex},
};
use serde_json::{Value, json};
use std::{
    env,
    fs::{self, File, Metadata},
    io,
    os::{
        fd::AsRawFd,
        unix::fs::{FileExt, MetadataExt, OpenOptionsExt},
    },
    path::{Path, PathBuf},
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

pub(super) fn commit(package: &Value) -> Option<&str> {
    let commit = package["commit"].as_str()?;
    (is_hex(commit, 40)
        && package["rustCommit"] == commit
        && package["webCommit"] == commit
        && package["os"] == "linux"
        && package["arch"] == "x86_64"
        && matches!(
            package["buildProfile"].as_str(),
            Some("build" | "package" | "update")
        ))
    .then_some(commit)
}

pub(super) fn unverified(stage: &'static str) -> Value {
    json!({"result":"unverified","stage":stage})
}

type Id = (u64, u64);

fn id(m: &Metadata) -> Id {
    (m.dev(), m.ino())
}

#[derive(PartialEq, Eq)]
struct Stamp {
    id: Id,
    length: u64,
    changed: (i64, i64),
}

fn stamp(m: &Metadata, uid: u32) -> Option<Stamp> {
    (m.is_file() && m.uid() == uid && m.mode() & 0o7077 == 0 && m.nlink() == 1 && m.len() > 0).then(
        || Stamp {
            id: id(m),
            length: m.len(),
            changed: (m.ctime(), m.ctime_nsec()),
        },
    )
}

fn directory(path: &Path, uid: u32) -> Option<File> {
    let file = File::options()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_DIRECTORY)
        .open(path)
        .ok()?;
    let m = file.metadata().ok()?;
    (m.uid() == uid && m.mode() & 0o077 == 0 && id(&path.symlink_metadata().ok()?) == id(&m))
        .then_some(file)
}

fn at(folder: &File, name: &str) -> PathBuf {
    PathBuf::from(format!("/proc/self/fd/{}", folder.as_raw_fd())).join(name)
}

struct Installation {
    root: File,
    state: File,
    central: File,
    exe: Stamp,
    uid: u32,
}

impl Installation {
    fn open(root: &Path, state: &Path) -> Option<Self> {
        platform::require_user().ok()?;
        if root.starts_with("/tmp")
            || env::current_dir().ok()? != root
            || managed::validate_root(root).ok()?.as_os_str() != state.as_os_str()
        {
            return None;
        }
        // SAFETY: geteuid takes no arguments.
        let uid = unsafe { libc::geteuid() };
        let root = directory(root, uid)?;
        let state = directory(&at(&root, "state"), uid)?;
        let central = directory(&at(&state, "central"), uid)?;
        let entry = at(&root, "codex-rc").symlink_metadata().ok()?;
        let exe = stamp(&entry, uid)?;
        if entry.mode() & 0o100 == 0 || exe.id != id(&fs::metadata("/proc/self/exe").ok()?) {
            return None;
        }
        Some(Self {
            root,
            state,
            central,
            exe,
            uid,
        })
    }

    fn same(&self, other: &Self) -> Option<()> {
        for (held, current) in [
            (&self.root, &other.root),
            (&self.state, &other.state),
            (&self.central, &other.central),
        ] {
            if id(&held.metadata().ok()?) != id(&current.metadata().ok()?) {
                return None;
            }
        }
        (self.exe == other.exe && self.uid == other.uid).then_some(())
    }

    fn process(&self, root: &Path, pid: u32) -> Option<Id> {
        let proc = PathBuf::from(format!("/proc/{pid}"));
        let info = proc.metadata().ok()?;
        (info.uid() == self.uid
            && proc.join("cwd").read_link().ok()? == root
            && id(&proc.join("cwd").metadata().ok()?) == id(&self.root.metadata().ok()?)
            && id(&proc.join("root").metadata().ok()?)
                == id(&fs::metadata("/proc/self/root").ok()?)
            && proc.join("exe").read_link().ok()? == root.join("codex-rc")
            && stamp(&proc.join("exe").metadata().ok()?, self.uid)? == self.exe)
            .then_some(id(&info))
    }
}

/// Read through a pinned directory, never through a caller-selected file.
/// Discard the partial first row when a long event tail starts mid-record.
fn read(path: &Path, uid: u32, tail: bool) -> Option<(Vec<u8>, Stamp)> {
    let file = File::options()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
        .open(path)
        .ok()?;
    let before = stamp(&file.metadata().ok()?, uid)?;
    let offset = before.length.saturating_sub(4096);
    if !tail && offset != 0 {
        return None;
    }
    let mut bytes = vec![0; (before.length - offset) as usize];
    file.read_exact_at(&mut bytes, offset).ok()?;
    if offset != 0 {
        let cut = bytes.iter().position(|b| *b == b'\n')?;
        bytes.drain(..=cut);
    }
    if before != stamp(&file.metadata().ok()?, uid)?
        || before != stamp(&path.symlink_metadata().ok()?, uid)?
    {
        return None;
    }
    Some((bytes, before))
}

#[derive(PartialEq, Eq)]
struct Publication {
    start: u64,
    events: Stamp,
    transaction: Option<Stamp>,
}

fn publication(root: &File, state: &File, uid: u32, commit: &str, now: u64) -> Option<Publication> {
    let (tail, events) = read(&at(state, "publish-events.log"), uid, true)?;
    let mut rows = tail.strip_suffix(b"\n")?.rsplit(|b| *b == b'\n');
    let mut event = |result: &str| {
        let row = object(rows.next()?)?;
        let time = row["time"].as_u64()?;
        let caller = match row.get("caller") {
            Some(value) => Some(value.as_str()?.to_owned()),
            None => None,
        };
        (time != 0
            && row["commit"] == commit
            && row["kind"] == "artifact"
            && row["result"] == result)
            .then_some((time, caller))
    };
    let path = at(root, "publish-transaction.json");
    let (end, transaction) = match path.symlink_metadata() {
        Ok(_) => {
            let (bytes, stamp) = read(&path, uid, false)?;
            let tx = object(&bytes)?;
            if tx["phase"] != "switching" || tx["to"] != commit {
                return None;
            }
            (None, Some(stamp))
        }
        Err(error) if error.kind() == io::ErrorKind::NotFound => (Some(event("published")?), None),
        Err(_) => return None,
    };
    let (start, caller) = event("started")?;
    let finish = if let Some((time, publisher)) = end {
        if publisher != caller || now.checked_sub(time)? > 600 {
            return None;
        }
        time
    } else {
        now
    };
    (finish.checked_sub(start)? <= 600).then_some(Publication {
        start,
        events,
        transaction,
    })
}

fn inspect(
    install: &Installation,
    root: &Path,
    state: &Path,
    commit: &str,
) -> Result<Value, &'static str> {
    let uid = install.uid;
    let now = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_err(|_| "publication")?
        .as_secs();
    let snapshot = || publication(&install.root, &install.state, uid, commit, now);
    let before = snapshot().ok_or("publication")?;
    let until = Instant::now() + Duration::from_secs(5);
    let service = || {
        let pid = process::service(root, uid, until)?;
        Some((pid, install.process(root, pid)?))
    };
    let active = service().ok_or("runtime")?;
    let bytes = Query::Journal {
        start: before.start,
        now,
    }
    .read(root, uid, until)
    .ok_or("journal")?;
    let summary = records::inspect(&bytes, before.start, now, uid, active.0)?;
    if service() != Some(active) {
        return Err("runtime");
    }
    let current = Installation::open(root, state).ok_or("runtime")?;
    install.same(&current).ok_or("runtime")?;
    if snapshot() != Some(before) {
        return Err("publication");
    }
    Ok(summary)
}

pub(super) fn report(state: &Path, commit: &str) -> Option<Value> {
    let root = state.parent()?.parent()?;
    let install = Installation::open(root, state)?;
    Some(inspect(&install, root, state, commit).unwrap_or_else(unverified))
}
