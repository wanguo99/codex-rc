//! Read only the deterministic ustar dialect emitted by rust_linux_candidate.
//! Archive names never become filesystem paths. Only the program is copied.
use super::{
    Expected,
    manifest::{LIMIT, Manifest, REPORT, SMALL, is_hex},
};
use crate::crypto::{hex, sha256};
use anyhow::{Context, Result, ensure};
use ring::digest::{self, SHA256};
use serde::{Deserialize, Deserializer, de};
use serde_json::Value;
use std::{
    collections::BTreeMap,
    io::{Read, Write},
};

pub(super) const PROGRAM: &str = "codex-rc";
pub(super) const SUMS: &str = "SHA256SUMS";
const BLOCK: usize = 512;
const RECORD: usize = 20 * BLOCK;
const MEMBERS: [(&str, u64); 9] = [
    (PROGRAM, LIMIT),
    ("package-info.json", REPORT),
    ("build-evidence.json", REPORT),
    ("component-inventory.json", 16 * 1024 * 1024),
    ("notice-review.json", 64 * 1024 * 1024),
    ("README.md", 1024 * 1024),
    ("rust-rc.toml.example", 1024 * 1024),
    ("rust-rc.service", REPORT),
    (SUMS, SMALL),
];

pub(super) fn checksum(name: &str, sha: &str) -> String {
    format!("{sha}  {name}\n")
}

pub(super) fn copy_hash(
    input: &mut impl Read,
    mut output: impl Write,
    mut size: u64,
) -> Result<String> {
    let mut digest = digest::Context::new(&SHA256);
    let mut buffer = [0; 65536];
    while size != 0 {
        let chunk = &mut buffer[..size.min(65536) as usize];
        input.read_exact(chunk)?;
        digest.update(chunk);
        output.write_all(chunk)?;
        size -= chunk.len() as u64;
    }
    Ok(hex(digest.finish().as_ref()))
}

// Reconstruct the entire header, including unused fields, checksum and
// terminators. This also excludes extension records, links and name aliases.
fn header(name: &str, size: u64) -> [u8; BLOCK] {
    let mut h = [0u8; BLOCK];
    h[..name.len()].copy_from_slice(name.as_bytes());
    h[100..107].copy_from_slice(if name == PROGRAM {
        b"0000755"
    } else {
        b"0000644"
    });
    h[108..115].fill(b'0');
    h[116..123].fill(b'0');
    h[124..135].copy_from_slice(format!("{size:011o}").as_bytes());
    h[136..147].fill(b'0');
    h[148..156].fill(b' ');
    h[156] = b'0';
    h[257..263].copy_from_slice(b"ustar\0");
    h[263..265].copy_from_slice(b"00");
    h[265..269].copy_from_slice(b"root");
    h[297..301].copy_from_slice(b"root");
    let sum: u32 = h.iter().map(|&v| u32::from(v)).sum();
    h[148..154].copy_from_slice(format!("{sum:06o}").as_bytes());
    h[154] = 0;
    h
}

fn zeroes(input: &mut impl Read, length: usize) -> Result<()> {
    let mut bytes = [0; RECORD + 2 * BLOCK];
    input.read_exact(&mut bytes[..length])?;
    ensure!(
        bytes[..length].iter().all(|b| *b == 0),
        "Unexpected ustar padding or extra member"
    );
    Ok(())
}

pub(super) fn unpack(
    input: &mut impl Read,
    program: &mut impl Write,
    m: &Manifest,
    expected: &Expected<'_>,
) -> Result<(Vec<u8>, u32)> {
    let mut offset = 0;
    let mut total = 0;
    let mut program_size = 0;
    let mut report = Vec::new();
    let mut info = Value::Null;
    let mut sums = String::new();
    for (name, limit) in MEMBERS {
        let mut h = [0; BLOCK];
        input.read_exact(&mut h)?;
        let size = u64::from_str_radix(std::str::from_utf8(&h[124..135])?, 8)?;
        total += size;
        ensure!(
            (1..=limit).contains(&size) && total <= LIMIT && h == header(name, size),
            "Unexpected ustar member"
        );
        if name == PROGRAM {
            program_size = size;
            ensure!(
                copy_hash(input, &mut *program, size)? == m.binary,
                "Binary digest mismatch"
            );
            sums.push_str(&checksum(name, &m.binary));
        } else {
            let mut bytes = vec![0; size as usize];
            input.read_exact(&mut bytes)?;
            let hash = sha256(&bytes);
            match name {
                "package-info.json" => {
                    info = m.candidate(&bytes, expected)?;
                    report = bytes;
                }
                "build-evidence.json" => evidence(&bytes, m)?,
                "component-inventory.json" => inventory(&bytes, m, &info, program_size)?,
                "notice-review.json" => review(&bytes, m)?,
                "README.md" => ensure!(
                    std::str::from_utf8(&bytes)?.contains(&format!(
                        "https://github.com/wanguo99/codex-rc/archive/{}.tar.gz",
                        m.commit
                    )),
                    "Wrong source archive"
                ),
                "rust-rc.toml.example" => {
                    ensure!(info["exampleSha256"] == hash, "Wrong configuration example")
                }
                "rust-rc.service" => (),
                SUMS => ensure!(bytes == sums.as_bytes(), "Wrong inner checksums"),
                _ => unreachable!(),
            }
            sums.push_str(&checksum(name, &hash));
        }
        let length = size as usize;
        let padded = length.next_multiple_of(BLOCK);
        zeroes(input, padded - length)?;
        offset += BLOCK + padded;
    }
    let end = (offset + 2 * BLOCK).next_multiple_of(RECORD);
    zeroes(input, end - offset)?;
    ensure!(input.read(&mut [0])? == 0, "Trailing decompressed data");
    Ok((report, end as u32))
}

fn parse<'a, T: Deserialize<'a>>(bytes: &'a [u8]) -> Result<T> {
    ensure!(
        bytes.trim_ascii_start().first() == Some(&b'{'),
        "Expected a report object"
    );
    serde_json::from_slice(bytes)
        .ok()
        .context("Invalid build report")
}

fn present<'de, D: Deserializer<'de>>(d: D) -> Result<Option<&'de str>, D::Error> {
    <&str>::deserialize(d).map(Some)
}

fn evidence(bytes: &[u8], m: &Manifest) -> Result<()> {
    #[derive(Deserialize)]
    #[serde(rename_all = "camelCase")]
    struct Evidence<'a> {
        source_commit: &'a str,
        profile: &'a str,
        binary_sha256: &'a str,
        package_info_sha256: &'a str,
        previous_commit: &'a str,
        previous_binary_sha256: &'a str,
        #[serde(default, deserialize_with = "present")]
        previous_package_info_sha256: Option<&'a str>,
        #[serde(default)]
        tracked_source_modified: bool,
    }
    let e: Evidence = parse(bytes)?;
    ensure!(
        e.source_commit == m.commit
            && e.profile == "update"
            && !e.tracked_source_modified
            && e.binary_sha256 == m.binary
            && e.package_info_sha256 == m.package_info_sha256
            && e.previous_commit == m.previous
            && e.previous_binary_sha256 == m.previous_binary
            && e.previous_package_info_sha256
                .is_none_or(|v| v == m.previous_package_info_sha256),
        "Wrong build evidence"
    );
    Ok(())
}

// Deserialize only the fields we need. In particular, do not materialize the
// full dependency/license trees in a large notice report.
#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Binding<'a> {
    commit: &'a str,
    previous_commit: &'a str,
    package_sha256: &'a str,
    requires_manual_review: bool,
}

fn binding(bytes: &[u8], m: &Manifest) -> Result<()> {
    let b: Binding = parse(bytes)?;
    ensure!(
        b.commit == m.commit
            && b.previous_commit == m.previous
            && b.package_sha256 == m.binary
            && b.requires_manual_review,
        "Wrong review binding"
    );
    Ok(())
}

fn review(bytes: &[u8], m: &Manifest) -> Result<()> {
    #[derive(Deserialize)]
    struct Review {
        #[serde(rename = "missingTexts")]
        _missing: [(); 0],
    }
    binding(bytes, m)?;
    parse::<Review>(bytes)?;
    Ok(())
}

fn embedded<'de, D: Deserializer<'de>>(d: D) -> Result<BTreeMap<String, String>, D::Error> {
    struct Assets;
    impl<'de> de::Visitor<'de> for Assets {
        type Value = BTreeMap<String, String>;

        fn expecting(&self, f: &mut std::fmt::Formatter) -> std::fmt::Result {
            f.write_str("a unique embedded file inventory")
        }

        fn visit_map<A: de::MapAccess<'de>>(self, mut map: A) -> Result<Self::Value, A::Error> {
            let mut entries = BTreeMap::new();
            while let Some((name, sha)) = map.next_entry::<String, String>()? {
                if name.contains('\0') || !is_hex(&sha, 64) || entries.insert(name, sha).is_some() {
                    return Err(de::Error::custom("Invalid embedded file"));
                }
            }
            Ok(entries)
        }
    }
    d.deserialize_map(Assets)
}

fn inventory(bytes: &[u8], m: &Manifest, info: &Value, size: u64) -> Result<()> {
    #[derive(Deserialize)]
    struct Inventory {
        #[serde(rename = "packageBytes")]
        package_bytes: u64,
        #[serde(deserialize_with = "embedded")]
        embedded: BTreeMap<String, String>,
        rust: Value,
        frontend: Value,
        native: Value,
    }
    binding(bytes, m)?;
    let inv: Inventory = parse(bytes)?;
    ensure!(
        inv.package_bytes == size
            && inv.rust["target"] == "x86_64-unknown-linux-gnu"
            && inv.rust["version"] == m.version
            && inv.frontend["current"]["version"] == info["webVersion"]
            && inv.native["sqlite"]["VERSION"] == info["sqliteVersion"]
            && inv.embedded.contains_key("index.html")
            && inv.embedded.contains_key("sw.js")
            && info["frontendFiles"].as_u64() == Some(inv.embedded.len() as u64),
        "Mismatched build inventory"
    );
    let mut tree = digest::Context::new(&SHA256);
    for (name, sha) in inv.embedded {
        tree.update(name.as_bytes());
        tree.update(&[0]);
        let mut raw = [0; 32];
        for (i, byte) in raw.iter_mut().enumerate() {
            *byte = u8::from_str_radix(&sha[i * 2..i * 2 + 2], 16)?;
        }
        tree.update(&raw);
    }
    ensure!(
        info["frontendSha256"] == hex(tree.finish().as_ref()),
        "Wrong embedded tree"
    );
    Ok(())
}
