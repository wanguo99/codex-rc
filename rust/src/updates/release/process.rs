//! Two fixed commands with a wall-clock deadline. A socket permits bounded
//! reads even when a process produces a partial record and stops writing.
use super::manifest::REPORT;
use anyhow::{Result, ensure};
use std::{
    fs::File,
    io::{self, Read},
    os::{
        fd::{AsRawFd, OwnedFd},
        unix::{net::UnixStream, process::CommandExt},
    },
    path::{Path, PathBuf},
    process::{Command, Stdio},
    thread,
    time::{Duration, Instant},
};

pub(super) fn fd_path(file: &File) -> PathBuf {
    PathBuf::from(format!("/proc/self/fd/{}", file.as_raw_fd()))
}

struct Output {
    socket: UnixStream,
    deadline: Instant,
}

impl Read for Output {
    fn read(&mut self, bytes: &mut [u8]) -> io::Result<usize> {
        let remaining = self
            .deadline
            .checked_duration_since(Instant::now())
            .ok_or(io::ErrorKind::TimedOut)?;
        self.socket.set_read_timeout(Some(remaining))?;
        self.socket.read(bytes)
    }
}

fn run<T>(
    mut cmd: Command,
    cwd: &Path,
    timeout: Duration,
    consume: impl FnOnce(&mut Output) -> Result<T>,
) -> Result<T> {
    let (socket, writer) = UnixStream::pair()?;
    cmd.current_dir(cwd)
        .env_clear()
        .process_group(0)
        .stderr(Stdio::null())
        .stdout(Stdio::from(OwnedFd::from(writer)));
    for name in ["HOME", "TMPDIR", "TEMP", "TMP", "XDG_CACHE_HOME"] {
        cmd.env(name, cwd);
    }
    let mut child = cmd.spawn()?;
    drop(cmd);
    let deadline = Instant::now() + timeout;
    let result = consume(&mut Output { socket, deadline });
    if result.is_ok() {
        while Instant::now() < deadline {
            match child.try_wait() {
                Ok(Some(status)) => {
                    ensure!(status.success(), "Release subprocess failed");
                    return result;
                }
                Ok(None) => thread::sleep(Duration::from_millis(5)),
                Err(_) => break,
            }
        }
    }
    // SAFETY: this is the unreaped leader of the private process group above.
    unsafe { libc::kill(-(child.id() as i32), libc::SIGKILL) };
    let _ = child.wait();
    result?;
    anyhow::bail!("Release subprocess timed out")
}

pub(super) fn decompress<T>(
    file: File,
    cwd: &Path,
    consume: impl FnOnce(&mut dyn Read) -> Result<T>,
) -> Result<T> {
    let mut cmd = Command::new("/usr/bin/gzip");
    cmd.arg("-dc").stdin(file);
    run(cmd, cwd, Duration::from_secs(60), |input| consume(input))
}

pub(super) fn probe(file: &File, cwd: &Path, report: &[u8]) -> Result<()> {
    let mut cmd = Command::new(fd_path(file));
    cmd.arg("--package-info").stdin(Stdio::null());
    run(cmd, cwd, Duration::from_secs(10), |input| {
        let mut bytes = Vec::new();
        input.take(REPORT + 1).read_to_end(&mut bytes)?;
        ensure!(
            bytes == report,
            "Candidate self-report differs from signed package"
        );
        Ok(())
    })
}
