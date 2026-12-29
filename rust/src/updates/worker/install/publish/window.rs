//! Bounded, private publication window for the installed service probe.
//! The caller holds publish.lock. A damaged or replaced receipt must never
//! turn a previous start into the success of another installation.
use crate::{
    platform,
    updates::{commit_id, number},
};
use anyhow::{Result, ensure};
use serde::{Deserialize, Serialize};
use std::path::{Path, PathBuf};

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Entry {
    commit: String,
    kind: String,
    result: String,
    time: u64,
}

pub(super) struct Window {
    path: PathBuf,
    pending: Vec<u8>,
    commit: String,
}

impl Window {
    pub(super) fn start(root: &Path, commit: &str) -> Result<Self> {
        ensure!(commit_id(commit), "Invalid switch commit");
        let path = root.join("state/publish-events.log");
        let mut rows = Vec::new();
        if path.try_exists()? {
            let bytes = platform::read(&path)?;
            ensure!(
                bytes.len() <= 4096 && bytes.ends_with(b"\n"),
                "Invalid publication window"
            );
            for raw in bytes.split_inclusive(|v| *v == b'\n') {
                let row: Entry = serde_json::from_slice(raw)?;
                ensure!(
                    row.kind == "artifact"
                        && commit_id(&row.commit)
                        && row.time > 0
                        && matches!(
                            row.result.as_str(),
                            "started" | "published" | "rolledBack" | "failed"
                        ),
                    "Invalid prior switch event"
                );
                rows.push(row);
            }
        } else {
            // A dangling symlink also looks absent to try_exists.
            ensure!(
                path.symlink_metadata()
                    .is_err_and(|e| e.kind() == std::io::ErrorKind::NotFound),
                "Unsafe publication window"
            );
        }
        let mut pending = Vec::new();
        for row in &rows[rows.len().saturating_sub(22)..] {
            serde_json::to_writer(&mut pending, row)?;
            pending.push(b'\n');
        }
        let mut this = Self {
            path,
            pending,
            commit: commit.into(),
        };
        this.record("started")?;
        Ok(this)
    }

    fn record(&mut self, result: &str) -> Result<()> {
        let row = Entry {
            commit: self.commit.clone(),
            kind: "artifact".into(),
            result: result.into(),
            time: number() as u64,
        };
        ensure!(row.time > 0, "Missing clock for publication");
        serde_json::to_writer(&mut self.pending, &row)?;
        self.pending.push(b'\n');
        ensure!(self.pending.len() <= 4096, "Publication window too long");
        platform::replace_private(&self.path, &self.pending)
    }

    pub(super) fn finish(mut self, result: &str) -> Result<()> {
        ensure!(
            platform::read(&self.path)?.as_slice() == self.pending.as_slice(),
            "Publication window changed"
        );
        self.record(result)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn switch_window_is_bounded_and_requires_the_original_private_start() -> Result<()> {
        let (_temp, root) = platform::test_directory()?;
        let parent = root.join("state");
        platform::create_dir(&parent)?;
        let file = parent.join("publish-events.log");
        let id = "c".repeat(40);
        for _ in 0..17 {
            Window::start(&root, &id)?.finish("published")?;
        }
        let data = platform::read(&file)?;
        assert!(data.len() < 4096);
        assert_eq!(data.split_inclusive(|v| *v == b'\n').count(), 24);
        let pending = Window::start(&root, &id)?;
        platform::replace_private(&file, &data)?;
        assert!(pending.finish("published").is_err());
        assert_eq!(*platform::read(&file)?, *data);
        platform::replace_private(&file, b"partial")?;
        assert!(Window::start(&root, &id).is_err());
        assert_eq!(platform::read(&file)?.as_slice(), b"partial");
        std::fs::remove_file(&file)?;
        std::os::unix::fs::symlink("missing", &file)?;
        assert!(Window::start(&root, &id).is_err());
        assert!(file.is_symlink());
        Ok(())
    }
}
