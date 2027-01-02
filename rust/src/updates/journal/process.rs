//! Only two fixed read-only commands. Drain bounded output while the child
//! runs and use one monotonic deadline for both PID checks and journalctl.
use super::records::pid;
use std::{
    io::{self, Read},
    os::{fd::OwnedFd, unix::net::UnixStream},
    path::Path,
    process::{Command, Stdio},
    thread,
    time::{Duration, Instant},
};

pub(super) const UNIT: &str = "codex-rc-rust.service";
const MAX_BYTES: usize = 8 * 1024 * 1024;

pub(super) enum Query {
    Service,
    Journal { start: u64, now: u64 },
}

impl Query {
    fn command(&self, root: &Path, uid: u32) -> Command {
        let mut command = match self {
            Self::Service => {
                let mut command = Command::new("/usr/bin/systemctl");
                let runtime = format!("/run/user/{uid}");
                command
                    .args([
                        "--user",
                        "--no-pager",
                        "show",
                        UNIT,
                        "--property=ActiveState,MainPID",
                    ])
                    .env_clear()
                    .env("XDG_RUNTIME_DIR", &runtime)
                    .env(
                        "DBUS_SESSION_BUS_ADDRESS",
                        format!("unix:path={runtime}/bus"),
                    );
                command
            }
            Self::Journal { start, now } => {
                let mut command = Command::new("/usr/bin/journalctl");
                command.env_clear().args([
                    "--quiet",
                    "--no-pager",
                    "--boot",
                    &format!("--since=@{start}"),
                    &format!("--until=@{}", now + 1),
                    "--lines=501",
                    "--output=json",
                    "--output-fields=MESSAGE,PRIORITY,_PID,_UID,_SYSTEMD_USER_UNIT",
                    &format!("_UID={uid}"),
                    &format!("_SYSTEMD_USER_UNIT={UNIT}"),
                ]);
                command
            }
        };
        command
            .current_dir(root)
            .stdin(Stdio::null())
            .env("LANG", "C")
            .env("PATH", "/usr/bin:/bin");
        for name in ["HOME", "TMPDIR", "TMP", "TEMP", "XDG_CACHE_HOME"] {
            command.env(name, root);
        }
        command
    }

    pub(super) fn read(&self, root: &Path, uid: u32, until: Instant) -> Option<Vec<u8>> {
        let limit = match self {
            Self::Service => 128,
            Self::Journal { .. } => MAX_BYTES,
        };
        let (mut output, writer) = UnixStream::pair().ok()?;
        let (mut error, err_writer) = UnixStream::pair().ok()?;
        output.set_nonblocking(true).ok()?;
        error.set_nonblocking(true).ok()?;
        if Instant::now() >= until {
            return None;
        }
        let mut child = self
            .command(root, uid)
            .stdout(Stdio::from(OwnedFd::from(writer)))
            .stderr(Stdio::from(OwnedFd::from(err_writer)))
            .spawn()
            .ok()?;
        let mut bytes = Vec::new();
        let mut chunk = [0; 16384];
        while Instant::now() < until {
            let silent = match error.read(&mut [0]) {
                Ok(0) => true,
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => false,
                _ => break,
            };
            match output.read(&mut chunk) {
                Ok(0) if silent => match child.try_wait() {
                    Ok(Some(status)) => return status.success().then_some(bytes),
                    Ok(None) => {}
                    Err(_) => break,
                },
                Ok(0) => {}
                Ok(n) if bytes.len() + n <= limit => {
                    bytes.extend_from_slice(&chunk[..n]);
                    continue;
                }
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => {}
                _ => break,
            }
            thread::sleep(Duration::from_millis(5));
        }
        let _ = child.kill();
        let _ = child.wait();
        None
    }
}

pub(super) fn service(root: &Path, uid: u32, until: Instant) -> Option<u32> {
    let bytes = Query::Service.read(root, uid, until)?;
    let mut active = false;
    let mut main = None;
    for line in std::str::from_utf8(&bytes).ok()?.lines() {
        match line.split_once('=')? {
            ("ActiveState", "active") if !active => active = true,
            ("MainPID", value) if main.is_none() => main = Some(pid(value)?),
            _ => return None,
        }
    }
    main.filter(|&id| active && id != std::process::id())
}
