//! Only a fixed user RC unit may be started or stopped. FRPC is observed only.
use crate::{crypto, platform};
use anyhow::{Context, Result, ensure};
use std::{
    fs::{self, File},
    io::{BufReader, Read},
    os::unix::fs::{MetadataExt, OpenOptionsExt},
    path::{Path, PathBuf},
    process::{Command, Stdio},
    thread,
    time::{Duration, Instant},
};

const SERVICE: &str = "codex-rc-rust.service";
const PROXY: &str = "codex-rc-frpc.service";

fn command(path: &Path, root: &Path) -> Command {
    let mut cmd = Command::new(path);
    cmd.current_dir(root)
        .env_clear()
        .env("PATH", "/usr/bin:/bin")
        .env("LANG", "C.UTF-8")
        .env("HOME", root)
        .env("TMPDIR", root)
        .env("TMP", root)
        .env("TEMP", root)
        .stdin(Stdio::null())
        .stderr(Stdio::null());
    cmd
}

fn run(mut command: Command, seconds: u64, output: bool) -> Result<String> {
    let until = Instant::now() + Duration::from_secs(seconds);
    let mut child = command
        .stdout(if output {
            Stdio::piped()
        } else {
            Stdio::null()
        })
        .spawn()?;
    loop {
        if let Some(status) = child.try_wait()? {
            ensure!(status.success(), "Service command failed");
            let mut value = String::new();
            if let Some(stdout) = child.stdout.take() {
                stdout.take(128).read_to_string(&mut value)?;
                ensure!(value.len() < 128, "Long service property");
            }
            return Ok(value.trim().into());
        }
        if Instant::now() >= until {
            let _ = child.kill();
            child.wait()?;
            anyhow::bail!("Service command timed out");
        }
        thread::sleep(Duration::from_millis(20));
    }
}

fn systemctl(root: &Path) -> Command {
    // SAFETY: geteuid neither reads nor writes any caller-provided memory.
    let runtime = format!("/run/user/{}", unsafe { libc::geteuid() });
    let mut cmd = command(Path::new("/usr/bin/systemctl"), root);
    cmd.env("XDG_RUNTIME_DIR", &runtime)
        .env(
            "DBUS_SESSION_BUS_ADDRESS",
            format!("unix:path={runtime}/bus"),
        )
        .arg("--user");
    cmd
}

fn pid(root: &Path, unit: &str) -> Result<u32> {
    let prop = |key: &str| -> Result<String> {
        let mut cmd = systemctl(root);
        cmd.args(["show", unit, "-p", key, "--value"]);
        run(cmd, 15, true)
    };
    let pid = prop("MainPID")?.parse::<u32>()?;
    ensure!(
        pid > 0 && prop("ActiveState")? == "active",
        "Service unavailable"
    );
    if unit == SERVICE {
        let proc = PathBuf::from(format!("/proc/{pid}"));
        let binary = root.join("codex-rc");
        let running = fs::metadata(proc.join("exe"))?;
        let entry = binary.symlink_metadata()?;
        ensure!(
            entry.is_file()
                && entry.dev() == running.dev()
                && entry.ino() == running.ino()
                && proc.join("cwd").canonicalize()? == root,
            "Unexpected RC process"
        );
    }
    Ok(pid)
}

pub(super) fn verify_file(path: &Path, expected: &str, links: u64) -> Result<(u64, u64)> {
    use ring::digest::{Context, SHA256};
    let mut hash = Context::new(&SHA256);
    let file = File::options()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
        .open(path)?;
    let meta = file.metadata()?;
    // SAFETY: geteuid takes no arguments.
    ensure!(
        meta.is_file()
            && meta.nlink() == links
            && meta.uid() == unsafe { libc::geteuid() }
            && meta.mode() & 0o7777 == 0o700
            && meta.len() <= 512 * 1024 * 1024,
        "Unexpected program"
    );
    let mut input = BufReader::new(file);
    let mut chunk = [0u8; 32768];
    loop {
        let n = input.read(&mut chunk)?;
        if n == 0 {
            break;
        }
        hash.update(&chunk[..n]);
    }
    let after = path.symlink_metadata()?;
    ensure!(
        after.ino() == meta.ino()
            && after.dev() == meta.dev()
            && after.nlink() == links
            && crypto::hex(hash.finish().as_ref()) == expected,
        "Program changed"
    );
    Ok((meta.dev(), meta.ino()))
}

pub(super) struct Service<'a> {
    root: &'a Path,
    config: PathBuf,
    digest: String,
    before: u32,
    frpc: u32,
}
impl<'a> Service<'a> {
    pub(super) fn identify(root: &'a Path, state: &Path) -> Result<Self> {
        let config = root.join("config/central.toml");
        let raw = platform::read(&config)?;
        let profile: toml::Value = toml::from_str(std::str::from_utf8(&raw)?)?;
        let configured = profile
            .get("config_dir")
            .and_then(toml::Value::as_str)
            .context("Missing managed database")?;
        ensure!(
            Path::new(configured).as_os_str() == state.as_os_str(),
            "Different managed state"
        );
        Ok(Self {
            root,
            config,
            digest: crypto::sha256(&raw),
            before: pid(root, SERVICE)?,
            frpc: pid(root, PROXY)?,
        })
    }

    pub(super) fn unchanged(&self, running: bool) -> Result<()> {
        ensure!(
            crypto::sha256(&platform::read(&self.config)?) == self.digest
                && pid(self.root, PROXY)? == self.frpc
                && (!running || pid(self.root, SERVICE)? == self.before),
            "Deployment changed"
        );
        Ok(())
    }

    pub(super) fn check(&self, binary: &Path) -> Result<()> {
        let mut cmd = command(binary, self.root);
        cmd.arg("-c").arg(&self.config).arg("--check");
        run(cmd, 60, false)?;
        Ok(())
    }

    pub(super) fn stop(&self) -> Result<()> {
        let mut cmd = systemctl(self.root);
        cmd.args(["stop", SERVICE]);
        run(cmd, 60, false)?;
        Ok(())
    }

    pub(super) async fn start(&self, expected: &str) -> Result<()> {
        let mut cmd = systemctl(self.root);
        cmd.args(["start", SERVICE]);
        run(cmd, 60, false)?;
        let binary = self.root.join("codex-rc");
        let until = Instant::now() + Duration::from_secs(45);
        loop {
            self.unchanged(false)?;
            if let Ok(current) = pid(self.root, SERVICE) {
                verify_file(&binary, expected, 1)?;
                let mut probe = command(&binary, self.root);
                probe.arg("-c").arg(&self.config).arg("--probe-service");
                if run(probe, 60, false).is_ok() {
                    ensure!(
                        pid(self.root, SERVICE)? == current,
                        "Service changed during verification"
                    );
                    self.unchanged(false)?;
                    verify_file(&binary, expected, 1)?;
                    return Ok(());
                }
            }
            ensure!(Instant::now() < until, "Service did not become ready");
            tokio::time::sleep(Duration::from_millis(300)).await;
        }
    }
}
