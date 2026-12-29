use super::{
    Expected, Offer, Source,
    archive::{self, PROGRAM, SUMS, checksum, copy_hash},
    manifest::{LIMIT, Manifest, SMALL},
    process::{self, fd_path},
};
use crate::platform;
use anyhow::{Result, ensure};
use std::{
    ffi::CString,
    fs::{self, File, Metadata, OpenOptions, Permissions},
    io::{self, Read, Seek},
    os::fd::AsRawFd,
    os::unix::fs::{DirBuilderExt, FileExt, MetadataExt, OpenOptionsExt, PermissionsExt},
    path::{Path, PathBuf},
};
use uuid::Uuid;

const MANIFEST: &str = "codex-rc-rust-linux-amd64.json";
const SIGNATURE: &str = "codex-rc-rust-linux-amd64.json.sig";
const ARCHIVE: &str = "codex-rc-rust-linux-amd64.tar.gz";

fn same(a: &Metadata, b: &Metadata) -> bool {
    a.dev() == b.dev() && a.ino() == b.ino()
}

struct Directory {
    path: PathBuf,
    handle: File,
}

impl Directory {
    fn open(path: &Path) -> Result<Self> {
        platform::check_private(path, true)?;
        ensure!(
            path.canonicalize()?.as_os_str() == path.as_os_str(),
            "Noncanonical release path"
        );
        let handle = File::options()
            .read(true)
            .custom_flags(libc::O_DIRECTORY | libc::O_NOFOLLOW | libc::O_NONBLOCK)
            .open(path)?;
        let dir = Self {
            path: path.to_owned(),
            handle,
        };
        dir.check()?;
        Ok(dir)
    }

    fn check(&self) -> Result<()> {
        platform::check_private(&self.path, true)?;
        ensure!(
            same(&self.handle.metadata()?, &self.path.symlink_metadata()?),
            "Release directory replaced"
        );
        Ok(())
    }

    fn at(&self, name: &str) -> PathBuf {
        fd_path(&self.handle).join(name)
    }

    fn contents(&self, names: &[&str]) -> Result<()> {
        self.check()?;
        let mut count = 0;
        for entry in fs::read_dir(fd_path(&self.handle))? {
            let name = entry?.file_name();
            ensure!(
                name.to_str().is_some_and(|n| names.contains(&n)),
                "Unexpected release file"
            );
            count += 1;
        }
        ensure!(count == names.len(), "Incomplete release directory");
        Ok(())
    }
}

/// Keep the original descriptor and inode stamp, including across the probe.
/// Reopening through procfs creates an independent offset on the same file.
struct Pinned {
    path: PathBuf,
    handle: File,
    stamp: Metadata,
}

impl Pinned {
    fn open(dir: &Directory, name: &str, limit: u64) -> Result<Self> {
        let path = dir.path.join(name);
        platform::check_private(&path, false)?;
        let handle = File::options()
            .read(true)
            .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
            .open(dir.at(name))?;
        let stamp = handle.metadata()?;
        ensure!(
            stamp.is_file() && (1..=limit).contains(&stamp.len()) && stamp.mode() & 0o7000 == 0,
            "Unsafe release file"
        );
        let pinned = Self {
            path,
            handle,
            stamp,
        };
        pinned.check()?;
        Ok(pinned)
    }

    fn check(&self) -> Result<()> {
        platform::check_private(&self.path, false)?;
        let now = self.handle.metadata()?;
        ensure!(
            same(&now, &self.path.symlink_metadata()?)
                && now.nlink() == 1
                && now.len() == self.stamp.len()
                && now.ctime() == self.stamp.ctime()
                && now.ctime_nsec() == self.stamp.ctime_nsec()
                && now.mode() == self.stamp.mode(),
            "Release input changed"
        );
        Ok(())
    }

    fn bytes(&self) -> Result<Vec<u8>> {
        let mut bytes = vec![0; self.stamp.len() as usize];
        self.handle.read_exact_at(&mut bytes, 0)?;
        self.check()?;
        Ok(bytes)
    }

    fn verify(&self, digest: &str, output: impl io::Write) -> Result<()> {
        self.check()?;
        let mut reader = File::open(fd_path(&self.handle))?;
        ensure!(
            copy_hash(&mut reader, output, self.stamp.len())? == digest
                && reader.read(&mut [0])? == 0,
            "Release file digest mismatch"
        );
        self.check()
    }

    fn executable(&self, digest: &str) -> Result<()> {
        ensure!(
            self.stamp.mode() & 0o100 != 0,
            "Expected private executable"
        );
        self.verify(digest, io::sink())
    }
}

struct Bundle {
    root: Directory,
    current: Pinned,
    inbox: Directory,
    manifest: Pinned,
    signature: Pinned,
    sums: Pinned,
    archive: Pinned,
    signed: Manifest,
    offer: Offer,
}

impl Bundle {
    fn open(root: &Path, inbox: &Path, expected: &Expected<'_>) -> Result<Self> {
        platform::require_user()?;
        let root = Directory::open(root)?;
        let inbox = Directory::open(inbox)?;
        inbox.contents(&[MANIFEST, SIGNATURE, ARCHIVE, SUMS])?;
        let manifest = Pinned::open(&inbox, MANIFEST, SMALL)?;
        let signature = Pinned::open(&inbox, SIGNATURE, 64)?;
        let raw = manifest.bytes()?;
        let signed = Manifest::verify(&raw, &signature.bytes()?, expected)?;
        let offer = signed.offer(&raw);
        let current = Pinned::open(&root, PROGRAM, LIMIT)?;
        current.executable(&signed.previous_binary)?;
        let sums = Pinned::open(&inbox, SUMS, SMALL)?;
        let archive = Pinned::open(&inbox, ARCHIVE, signed.size)?;
        ensure!(
            archive.stamp.len() == signed.size
                && sums.bytes()? == checksum(ARCHIVE, &signed.sha256).as_bytes(),
            "Wrong archive size or checksum record"
        );
        Ok(Self {
            root,
            current,
            inbox,
            manifest,
            signature,
            sums,
            archive,
            signed,
            offer,
        })
    }

    fn check(&self) -> Result<()> {
        self.root.check()?;
        self.inbox.contents(&[MANIFEST, SIGNATURE, ARCHIVE, SUMS])?;
        for input in [
            &self.manifest,
            &self.signature,
            &self.sums,
            &self.archive,
            &self.current,
        ] {
            input.check()?;
        }
        Ok(())
    }
}

pub(super) fn inspect(root: &Path, inbox: &Path, expected: &Expected<'_>) -> Result<Offer> {
    let bundle = Bundle::open(root, inbox, expected)?;
    bundle.archive.verify(&bundle.signed.sha256, io::sink())?;
    bundle.check()?;
    Ok(bundle.offer)
}

// Only a new private directory under the installation is used. Clean up just
// the inode we created, even if a path was replaced or the worker moved it.
struct Stage {
    dir: Directory,
    program: Option<File>,
}

impl Stage {
    fn new(root: &Directory) -> Result<Self> {
        root.check()?;
        let name = format!(".rust-release-{}", Uuid::new_v4());
        fs::DirBuilder::new().mode(0o700).create(root.at(&name))?;
        let dir = Directory::open(&root.path.join(name))?;
        root.check()?;
        Ok(Self { dir, program: None })
    }

    fn anonymous(&self, flags: i32) -> Result<File> {
        Ok(OpenOptions::new()
            .read(true)
            .write(true)
            .mode(0o600)
            .custom_flags(libc::O_TMPFILE | flags)
            .open(fd_path(&self.dir.handle))?)
    }

    fn unpack(&mut self, bundle: &Bundle, expected: &Expected<'_>) -> Result<Pinned> {
        // An anonymous, non-linkable archive copy avoids reopening a pathname
        // between hashing and decompression. gzip sees only this descriptor.
        let mut compressed = self.anonymous(libc::O_EXCL)?;
        bundle
            .archive
            .verify(&bundle.signed.sha256, &mut compressed)?;
        bundle.check()?;
        let mut magic = [0; 3];
        compressed.read_exact_at(&mut magic, 0)?;
        ensure!(
            magic == [0x1f, 0x8b, 8] && bundle.signed.size >= 18,
            "Expected gzip"
        );
        let mut length = [0; 4];
        compressed.read_exact_at(&mut length, bundle.signed.size - 4)?;
        compressed.rewind()?;

        // No executable pathname exists until the self-report succeeds.
        let mut output = self.anonymous(0)?;
        let (report, size) = process::decompress(compressed, &self.dir.path, |mut input| {
            archive::unpack(&mut input, &mut output, &bundle.signed, expected)
        })?;
        ensure!(size == u32::from_le_bytes(length), "Wrong gzip trailer");
        let mut elf = [0; 64];
        output.read_exact_at(&mut elf, 0)?;
        ensure!(
            &elf[..7] == b"\x7fELF\x02\x01\x01" && elf[16..20] == [3, 0, 62, 0],
            "Expected x86-64 PIE program"
        );
        output.set_permissions(Permissions::from_mode(0o500))?;
        output.sync_all()?;
        let mut program = File::open(fd_path(&output))?;
        drop(output);
        let stamp = program.metadata()?;
        ensure!(
            stamp.nlink() == 0
                && (1..=LIMIT).contains(&stamp.len())
                && copy_hash(&mut program, io::sink(), stamp.len())? == bundle.signed.binary,
            "Invalid anonymous program"
        );
        bundle.check()?;
        self.dir.contents(&[])?;
        process::probe(&program, &self.dir.path, &report)?;
        bundle.check()?;
        self.dir.contents(&[])?;

        // Publish exactly the probed inode under a fixed name, without
        // overwriting anything or requiring elevated AT_EMPTY_PATH access.
        let source = CString::new(fd_path(&program).as_os_str().as_encoded_bytes())?;
        let name = CString::new(PROGRAM)?;
        self.program = Some(program);
        // SAFETY: both names are live NUL-terminated strings. Both descriptors
        // are owned by self, and the only followed symlink is our procfs fd.
        let rc = unsafe {
            libc::linkat(
                libc::AT_FDCWD,
                source.as_ptr(),
                self.dir.handle.as_raw_fd(),
                name.as_ptr(),
                libc::AT_SYMLINK_FOLLOW,
            )
        };
        if rc != 0 {
            return Err(io::Error::last_os_error().into());
        }
        let candidate = Pinned::open(&self.dir, PROGRAM, LIMIT)?;
        ensure!(same(&candidate.stamp, &stamp), "Staged program replaced");
        self.dir.handle.sync_all()?;
        Ok(candidate)
    }
}

impl Drop for Stage {
    fn drop(&mut self) {
        let path = self.dir.at(PROGRAM);
        if let Some(program) = &self.program
            && let (Ok(file), Ok(current)) = (program.metadata(), path.symlink_metadata())
            && same(&file, &current)
        {
            let _ = fs::remove_file(path);
        }
        if self.dir.check().is_ok() {
            let _ = fs::remove_dir(&self.dir.path);
        }
    }
}

/// Retain both executable descriptors. The caller may move the checked file
/// while holding the update lock. Dropping the guard cleans an unused stage.
pub(in crate::updates) struct Prepared {
    root: Directory,
    current: Pinned,
    stage: Stage,
    candidate: Pinned,
    offer: Offer,
}

impl Prepared {
    pub fn offer(&self) -> &Offer {
        &self.offer
    }

    pub fn path(&self) -> &Path {
        &self.candidate.path
    }

    pub fn recheck(&self) -> Result<&Path> {
        self.root.check()?;
        self.stage.dir.contents(&[PROGRAM])?;
        self.current.executable(&self.offer.previous_binary)?;
        self.candidate.executable(&self.offer.binary)?;
        Ok(self.path())
    }

    /// Obtain an independent reader for the pinned program, without looking
    /// the stage name up again after verification.
    pub fn open_verified(&self) -> Result<File> {
        self.recheck()?;
        Ok(File::open(fd_path(&self.candidate.handle))?)
    }
}

pub(super) fn prepare(
    root: &Path,
    inbox: &Path,
    expected: &Expected<'_>,
    target: &str,
    manifest_hash: &str,
) -> Result<Prepared> {
    let bundle = Bundle::open(root, inbox, expected)?;
    let approved = match expected.source {
        Source::Local => &bundle.offer.commit,
        Source::Github => &bundle.offer.version,
    };
    ensure!(
        target == approved && manifest_hash == bundle.offer.manifest_hash,
        "Unapproved release target"
    );
    let mut stage = Stage::new(&bundle.root)?;
    let candidate = stage.unpack(&bundle, expected)?;
    bundle.check()?;
    let ready = Prepared {
        root: bundle.root,
        current: bundle.current,
        stage,
        candidate,
        offer: bundle.offer,
    };
    ready.recheck()?;
    Ok(ready)
}
