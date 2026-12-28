//! One private primary record per endpoint. A separate Linux record can only
//! follow explicit confirmation while the Windows record is outside its range.
//! Neither record may be replaced by discovery or by a concurrent confirmation.
use super::*;
use confirmation::{CHANGED, FAILED};
use std::{collections::HashSet, fs, io::ErrorKind, path::PathBuf};

#[derive(Default)]
pub(crate) struct Learned(Mutex<Index>);

#[derive(Default)]
struct Index {
    records: HashMap<SocketAddr, Records>,
    windows: HashSet<String>,
    bytes: [usize; 2],
}

#[derive(Default, PartialEq, Eq)]
struct Records {
    primary: Option<Pin>,
    linux: Option<Pin>,
}

fn path(dir: &Path, addr: SocketAddr, secondary: bool) -> PathBuf {
    let prefix = if secondary {
        "trusted-linux"
    } else {
        "trusted"
    };
    dir.join(format!("{prefix}-{}-{}.json", addr.ip(), addr.port()))
}

fn read(path: &Path) -> Result<Option<Pin>> {
    match path.symlink_metadata() {
        Err(e) if e.kind() == ErrorKind::NotFound => return Ok(None),
        Err(e) => return Err(e.into()),
        Ok(meta) => ensure!(meta.is_file() && meta.len() <= 4096, "Invalid SSH pin file"),
    }
    let pin: Pin = serde_json::from_slice(&platform::read(path)?)?;
    Ok(Some(Pin::parse(pin.os, &pin.key)?))
}

impl Records {
    fn read(dir: &Path, addr: SocketAddr) -> Result<Self> {
        let primary = read(&path(dir, addr, false))?;
        let linux = read(&path(dir, addr, true))?;
        if let Some(pin) = &linux {
            ensure!(
                pin.os == Os::Linux && primary.as_ref().is_some_and(|p| p.os == Os::Windows),
                "Conflicting SSH platform records"
            );
        }
        Ok(Self { primary, linux })
    }

    fn select(&self, linux_only: bool) -> Option<&Pin> {
        self.primary
            .as_ref()
            .filter(|p| !linux_only || p.os == Os::Linux)
            .or(self.linux.as_ref())
    }
}

impl Index {
    // The reference limit applies independently to each platform, measured
    // as canonical known_hosts lines even though the files here are JSON.
    fn charge(&self, addr: SocketAddr, pin: &Pin) -> Api<[usize; 2]> {
        let mut bytes = self.bytes;
        let total = &mut bytes[usize::from(pin.os == Os::Windows)];
        *total += addr.ip().to_string().len() + pin.key.len() + 2;
        if *total > files::MAX {
            return Err(FAILED);
        }
        Ok(bytes)
    }

    fn verified(&self, dir: &Path, addr: SocketAddr) -> Api<Records> {
        let disk = Records::read(dir, addr).map_err(|_| DENIED)?;
        if self.records.get(&addr) != disk.primary.as_ref().map(|_| &disk) {
            return Err(DENIED);
        }
        Ok(disk)
    }
}

impl Learned {
    pub(crate) fn load(cfg: &Config) -> Result<Self> {
        if cfg.first_use.is_empty() && cfg.auto_use.is_empty() {
            return Ok(Self::default());
        }
        Self::load_dir(&cfg.dir)
    }

    // Called only after the instance lock has been acquired. No address
    // discovery or SSH operation is performed at startup or under --check.
    fn load_dir(dir: &Path) -> Result<Self> {
        let mut index = Index::default();
        for entry in fs::read_dir(dir)? {
            let file = entry?.file_name();
            let Some(name) = file.to_str().and_then(|s| s.strip_suffix("-22.json")) else {
                continue;
            };
            let Some(ip) = name
                .strip_prefix("trusted-linux-")
                .or_else(|| name.strip_prefix("trusted-"))
            else {
                continue;
            };
            let addr = crate::config::address(ip, 22)?;
            ensure!(addr.is_ipv4(), "Invalid first-use endpoint");
            if index.records.contains_key(&addr) {
                continue;
            }
            let records = Records::read(dir, addr)?;
            ensure!(records.primary.is_some(), "Missing SSH host pin");
            for pin in records.primary.iter().chain(&records.linux) {
                index.bytes = index
                    .charge(addr, pin)
                    .map_err(|_| anyhow::anyhow!("Too many SSH pins"))?;
                if pin.os == Os::Windows {
                    index.windows.insert(pin.key.clone());
                }
            }
            index.records.insert(addr, records);
        }
        Ok(Self(Mutex::new(index)))
    }

    pub(super) fn lookup(&self, cfg: &Config, addr: SocketAddr) -> Api<Option<Pin>> {
        let record = self
            .0
            .lock()
            .map_err(|_| INTERNAL)?
            .verified(&cfg.dir, addr)?;
        if record.primary.is_none() {
            return Ok(None);
        }
        let linux_only = network(cfg, addr)?;
        if linux_only && record.primary.as_ref().is_some_and(|p| p.os == Os::Macos) {
            return Err(DENIED);
        }
        Ok(record.select(linux_only).cloned())
    }

    pub(super) fn windows_key(&self, key: &str) -> Api<bool> {
        Ok(self.0.lock().map_err(|_| INTERNAL)?.windows.contains(key))
    }

    pub(super) fn has_linux(&self, addr: SocketAddr) -> Api<bool> {
        Ok(self
            .0
            .lock()
            .map_err(|_| INTERNAL)?
            .records
            .get(&addr)
            .is_some_and(|pins| pins.select(true).is_some()))
    }

    pub(super) fn publish(
        &self,
        dir: &Path,
        addr: SocketAddr,
        pin: &Pin,
        linux_only: bool,
    ) -> Api<()> {
        if pin.os == Os::Macos || (linux_only && pin.os != Os::Linux) {
            return Err(DENIED);
        }
        let mut index = self.0.lock().map_err(|_| INTERNAL)?;
        let mut records = index.verified(dir, addr)?;
        if let Some(old) = records.select(linux_only) {
            return if old == pin { Ok(()) } else { Err(CHANGED) };
        }
        let secondary = records.primary.is_some();
        if secondary {
            if !linux_only
                || pin.os != Os::Linux
                || !records
                    .primary
                    .as_ref()
                    .is_some_and(|p| p.os == Os::Windows)
            {
                return Err(CHANGED);
            }
            records.linux = Some(pin.clone());
        } else {
            records.primary = Some(pin.clone());
        }
        let next = index.charge(addr, pin)?;
        let bytes = serde_json::to_vec(pin).map_err(|_| INTERNAL)?;
        platform::write_new(&path(dir, addr, secondary), &bytes).map_err(|_| FAILED)?;
        index.bytes = next;
        if pin.os == Os::Windows {
            index.windows.insert(pin.key.clone());
        }
        index.records.insert(addr, records);
        Ok(())
    }
}

#[cfg(all(test, unix))]
mod tests {
    use super::*;
    use russh::keys::{
        PrivateKey,
        ssh_key::private::{Ed25519Keypair, KeypairData},
    };

    fn pin(os: Os) -> Pin {
        let key = PrivateKey::new(
            KeypairData::Ed25519(Ed25519Keypair::from_seed(&crate::crypto::random())),
            "",
        )
        .unwrap();
        Pin {
            os,
            key: key.public_key().to_openssh().unwrap(),
        }
    }

    fn fixture() -> (tempfile::TempDir, PathBuf, SocketAddr) {
        let tmp = tempfile::tempdir().unwrap();
        let dir = tmp.path().canonicalize().unwrap().join("private");
        platform::create_dir(&dir).unwrap();
        (tmp, dir, "10.5.0.42:22".parse().unwrap())
    }

    #[test]
    fn per_platform_capacity_never_partially_publishes() {
        let (_tmp, dir, addr) = fixture();
        let pins = Learned::default();
        let linux = pin(Os::Linux);
        let windows = pin(Os::Windows);
        let bytes = format!("{} {}\n", addr.ip(), windows.key).len();
        pins.0.lock().unwrap().bytes = [files::MAX, files::MAX - bytes];
        pins.publish(&dir, addr, &windows, false).unwrap();
        assert_eq!(pins.0.lock().unwrap().bytes, [files::MAX; 2]);
        pins.publish(&dir, addr, &windows, false).unwrap();
        assert_eq!(pins.publish(&dir, addr, &linux, true), Err(FAILED));
        assert!(!path(&dir, addr, true).exists());
        assert_eq!(Records::read(&dir, addr).unwrap().primary, Some(windows));
    }

    #[test]
    fn two_simultaneous_platform_choices_cannot_overwrite_one_another() {
        let (_tmp, dir, addr) = fixture();
        let pins = Learned::default();
        let linux = pin(Os::Linux);
        let windows = pin(Os::Windows);
        let (left, right) = std::thread::scope(|s| {
            let a = s.spawn(|| pins.publish(&dir, addr, &linux, false));
            let b = s.spawn(|| pins.publish(&dir, addr, &windows, false));
            (a.join().unwrap(), b.join().unwrap())
        });
        let winner = match (left, right) {
            (Ok(()), Err(CHANGED)) => linux,
            (Err(CHANGED), Ok(())) => windows,
            _ => panic!("Expected exactly one confirmed platform"),
        };
        assert_eq!(
            pins.publish(&dir, addr, &pin(winner.os), false),
            Err(CHANGED)
        );
        let saved = Records::read(&dir, addr).unwrap();
        assert_eq!(saved.primary, Some(winner));
        assert!(saved.linux.is_none());
    }

    #[test]
    fn require_indexed_primary_and_matching_private_files() {
        let (_tmp, dir, addr) = fixture();
        let linux = pin(Os::Linux);
        let windows = pin(Os::Windows);
        let primary = path(&dir, addr, false);
        let secondary = path(&dir, addr, true);
        let pins = Learned::default();
        platform::write_new(&primary, &serde_json::to_vec(&windows).unwrap()).unwrap();
        assert!(pins.0.lock().unwrap().verified(&dir, addr).is_err());
        let pins = Learned::load_dir(&dir).unwrap();
        assert!(pins.windows_key(&windows.key).unwrap());
        assert!(!pins.has_linux(addr).unwrap());
        pins.publish(&dir, addr, &linux, true).unwrap();
        let pins = Learned::load_dir(&dir).unwrap();
        let records = pins.0.lock().unwrap().verified(&dir, addr).unwrap();
        assert_eq!(records.select(false), Some(&windows));
        assert_eq!(records.select(true), Some(&linux));
        fs::remove_file(&primary).unwrap();
        assert!(pins.0.lock().unwrap().verified(&dir, addr).is_err());
        assert!(Learned::load_dir(&dir).is_err());
        platform::write_new(&primary, &serde_json::to_vec(&linux).unwrap()).unwrap();
        assert!(Learned::load_dir(&dir).is_err());
        fs::remove_file(&secondary).unwrap();
        fs::hard_link(&primary, &secondary).unwrap();
        assert!(Learned::load_dir(&dir).is_err());
        fs::remove_file(&secondary).unwrap();
        fs::write(&primary, b"{}").unwrap();
        assert!(Learned::load_dir(&dir).is_err());
    }
}
