use super::process::UNIT;
use crate::updates::release::manifest::is_hex;
use serde::de::{self, Deserializer};
use serde_json::{Map, Value, json};
use std::{collections::BTreeMap, fmt, net::SocketAddrV4};

/// All evidence fields are top-level. Do not let a second spelling of a key
/// replace the authenticated scope, timestamp, caller or message.
pub(super) fn object(bytes: &[u8]) -> Option<Value> {
    struct Unique;
    impl<'de> de::Visitor<'de> for Unique {
        type Value = Value;

        fn expecting(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
            f.write_str("a single object")
        }

        fn visit_map<A: de::MapAccess<'de>>(self, mut input: A) -> Result<Value, A::Error> {
            let mut fields = Map::new();
            while let Some((key, value)) = input.next_entry()? {
                if fields.insert(key, value).is_some() {
                    return Err(de::Error::custom("duplicate field"));
                }
            }
            Ok(Value::Object(fields))
        }
    }
    let mut input = serde_json::Deserializer::from_slice(bytes);
    let row = input.deserialize_map(Unique).ok()?;
    input.end().ok()?;
    Some(row)
}

pub(super) fn pid(raw: &str) -> Option<u32> {
    let number: u32 = raw.parse().ok()?;
    (number > 0 && number <= i32::MAX as u32 && number.to_string() == raw).then_some(number)
}

fn diagnostic(message: &str, priority: u8) -> Option<&'static str> {
    let lower = message.to_ascii_lowercase();
    if priority > 4
        && ![
            "warn",
            "error",
            "exception",
            "critical",
            "fatal",
            "traceback",
            "deprecat",
            "failed",
            "panic",
            "shutdown grace period elapsed",
            "timeout graceful shutdown",
            "timed out",
        ]
        .iter()
        .any(|word| lower.contains(word))
    {
        return None;
    }
    if message.contains("HTTPS shutdown grace period elapsed") {
        return Some("shutdown_timeout");
    }
    if message.contains("timeout graceful shutdown exceeded") {
        return Some(if message.contains("Cancel 0 running task(s)") {
            "shutdown_idle"
        } else {
            "shutdown_timeout"
        });
    }
    if message.contains("Workspace read failed") {
        let has = |key| message.split_whitespace().any(|word| word == key);
        if has("status=409") {
            return Some("workspace_conflict");
        }
        if has("status=429") {
            for (field, name) in [
                ("limit=target", "workspace_limit_target"),
                ("limit=owner", "workspace_limit_owner"),
                ("limit=process", "workspace_limit_process"),
                ("limit=request_rate", "workspace_limit_request_rate"),
            ] {
                if has(field) {
                    return Some(name);
                }
            }
        }
        if has("status=503") {
            return Some("workspace_unavailable");
        }
    }
    Some(if message.contains("ConnectionClosedError") {
        "websocket"
    } else if lower.contains("deprecat") {
        "deprecation"
    } else {
        "other"
    })
}

#[derive(Default)]
struct Lifecycle {
    prior: Option<u32>,
    stopped: bool,
    initialized: bool,
    port: Option<u16>,
    lan: bool,
}

impl Lifecycle {
    fn observe(&mut self, message: &str, process: u32, current: u32) -> Option<()> {
        // Only the former and current service PIDs belong to this switch.
        if process != current && *self.prior.get_or_insert(process) != process {
            return None;
        }
        if message == "Application shutdown complete." {
            if process == current || self.stopped {
                return None;
            }
            self.stopped = true;
        } else if message.starts_with("HTTPS certificate SHA-256:") {
            let digest = message.strip_prefix("HTTPS certificate SHA-256: ")?;
            if !self.stopped || self.initialized || process != current || !is_hex(digest, 64) {
                return None;
            }
            self.initialized = true;
        } else if message.starts_with("Codex RC is available") {
            let addr: SocketAddrV4 = message
                .strip_prefix("Codex RC is available at https://")?
                .strip_suffix("/login")?
                .parse()
                .ok()?;
            if !self.initialized || process != current || addr.port() == 0 {
                return None;
            }
            match self.port {
                None if addr.ip() == &std::net::Ipv4Addr::LOCALHOST => {
                    self.port = Some(addr.port())
                }
                Some(port) if !self.lan && !addr.ip().is_loopback() && port == addr.port() => {
                    self.lan = true;
                }
                _ => return None,
            }
        }
        Some(())
    }
}

fn summarize(bytes: &[u8], start: u64, now: u64, uid: u32, current: u32) -> Option<Value> {
    let mut seen = BTreeMap::new();
    let mut counts = BTreeMap::new();
    let mut lifecycle = Lifecycle::default();
    let mut previous = start.checked_mul(1_000_000)?;
    let until = now.checked_add(1)?.checked_mul(1_000_000)?;
    let uid = uid.to_string();
    for line in bytes.split_inclusive(|&b| b == b'\n') {
        if line.len() > 64 * 1024 {
            return None;
        }
        let row = object(line)?;
        let cursor = row["__CURSOR"].as_str().filter(|s| !s.is_empty())?;
        if let Some(old) = seen.get(cursor) {
            if old != &row {
                return None;
            }
            continue;
        }
        let timestamp = row["__REALTIME_TIMESTAMP"].as_str()?;
        if row["_UID"] != uid
            || row["_SYSTEMD_USER_UNIT"] != UNIT
            || timestamp.len() > 20
            || !timestamp.bytes().all(|b| b.is_ascii_digit())
        {
            return None;
        }
        let instant = timestamp.parse().ok()?;
        if !(previous..until).contains(&instant) {
            return None;
        }
        previous = instant;
        let [priority @ b'0'..=b'7'] = row["PRIORITY"].as_str()?.as_bytes() else {
            return None;
        };
        let message = row["MESSAGE"].as_str()?;
        lifecycle.observe(message, pid(row["_PID"].as_str()?)?, current)?;
        if let Some(category) = diagnostic(message, priority - b'0') {
            *counts.entry(category).or_insert(0usize) += 1;
        }
        seen.insert(cursor.to_owned(), row);
    }
    lifecycle.port?;
    Some(json!({
        "result": if counts.is_empty() { "clean" } else { "diagnostics" },
        "lines": seen.len(),
        "diagnostics": counts,
    }))
}

pub(super) fn inspect(
    bytes: &[u8],
    start: u64,
    now: u64,
    uid: u32,
    current: u32,
) -> Result<Value, &'static str> {
    if bytes.is_empty() {
        return Err("journal");
    }
    // Request the extra record to detect truncation before cursor deduplication.
    if bytes.split_inclusive(|&b| b == b'\n').nth(500).is_some() {
        return Err("overflow");
    }
    summarize(bytes, start, now, uid, current).ok_or("records")
}
