use super::{linux, process::UNIT, records, report};
use serde_json::{Value, json};
use std::{fs, io, os::unix::fs::MetadataExt, path::Path};

const UID: u32 = 1085;
const READY: &str = "Codex RC is available at https://127.0.0.1:6202/login";
const LAN: &str = "Codex RC is available at https://192.0.2.6:6202/login";

fn package() -> Value {
    let sha = "a".repeat(40);
    json!({"os":"linux","arch":"x86_64","buildProfile":"update",
        "commit":sha,"rustCommit":sha,"webCommit":sha})
}

fn row(pid: u32, cursor: usize, message: &str) -> Value {
    json!({"__CURSOR":format!("private-{cursor}"),"__REALTIME_TIMESTAMP":"110000000",
        "_UID":UID.to_string(),"_SYSTEMD_USER_UNIT":UNIT,"_PID":pid.to_string(),
        "PRIORITY":"6","MESSAGE":message})
}

fn switch() -> Vec<Value> {
    vec![
        row(11, 0, "Application shutdown complete."),
        row(
            12,
            1,
            &format!("HTTPS certificate SHA-256: {}", "e".repeat(64)),
        ),
        row(12, 2, READY),
    ]
}

fn inspect(rows: &[Value]) -> Result<Value, &'static str> {
    let bytes = rows
        .iter()
        .map(Value::to_string)
        .collect::<Vec<_>>()
        .join("\n");
    records::inspect(bytes.as_bytes(), 100, 150, UID, 12)
}

#[test]
fn packaged_linux_identity_only() {
    for profile in ["update", "package", "build"] {
        let mut data = package();
        data["buildProfile"] = json!(profile);
        assert_eq!(linux::commit(&data), data["commit"].as_str());
    }
    for (name, value) in [
        ("buildProfile", "dev"),
        ("os", "windows"),
        ("arch", "aarch64"),
        ("webCommit", &"b".repeat(40)),
        ("rustCommit", &"b".repeat(40)),
    ] {
        let mut data = package();
        data[name] = json!(value);
        assert!(linux::commit(&data).is_none());
    }
    for bad in ["a".repeat(39), "F".repeat(40), "g".repeat(40)] {
        let mut data = package();
        for name in ["commit", "rustCommit", "webCommit"] {
            data[name] = json!(bad);
        }
        assert!(linux::commit(&data).is_none());
    }
}

#[test]
fn require_old_shutdown_new_certificate_and_ordered_listeners() {
    let original = switch();
    assert_eq!(
        inspect(&original),
        Ok(json!({"result":"clean","lines":3,"diagnostics":{}}))
    );
    for i in 0..3 {
        let mut rows = original.clone();
        rows.remove(i);
        assert_eq!(inspect(&rows), Err("records"));
        let mut rows = original.clone();
        rows[i]["_PID"] = json!(if i == 0 { "12" } else { "11" });
        assert_eq!(inspect(&rows), Err("records"));
        let mut rows = original.clone();
        let mut repeat = original[i].clone();
        repeat["__CURSOR"] = json!("repeat");
        rows.push(repeat);
        assert_eq!(inspect(&rows), Err("records"));
    }
    let mut rows = original;
    rows.reverse();
    assert_eq!(inspect(&rows), Err("records"));
    rows.reverse();
    rows[1]["MESSAGE"] = json!(format!("HTTPS certificate SHA-256: {}", "A".repeat(64)));
    assert_eq!(inspect(&rows), Err("records"));
    for message in [
        LAN.to_string(),
        READY.replace("6202", "0"),
        READY.replace("6202", "65536"),
        READY.replace("127.0.0.1", "127.0.0.2"),
        READY.replace("login", "login?x"),
        READY.replace("https", "http"),
    ] {
        let mut rows = switch();
        rows[2]["MESSAGE"] = json!(message);
        assert_eq!(inspect(&rows), Err("records"));
    }
    let mut rows = switch();
    rows.push(row(12, 3, &LAN.replace("6202", "6060")));
    assert_eq!(inspect(&rows), Err("records"));
    rows[3] = row(12, 3, LAN);
    rows.push(rows[3].clone());
    assert_eq!(inspect(&rows).unwrap()["lines"], 4);
    rows.push(row(12, 4, LAN));
    assert_eq!(inspect(&rows), Err("records"));
}

#[test]
fn reject_wrong_scope_time_and_conflicting_cursors() {
    for (key, value) in [
        ("PRIORITY", json!("8")),
        ("PRIORITY", json!(3)),
        ("_UID", json!("0")),
        ("_PID", json!("0")),
        ("_PID", json!("012")),
        ("_PID", json!("13")),
        ("_SYSTEMD_USER_UNIT", json!("codex-rc.service")),
        ("MESSAGE", Value::Null),
        ("__CURSOR", json!("")),
        ("__REALTIME_TIMESTAMP", json!("99999999")),
        ("__REALTIME_TIMESTAMP", json!("151000000")),
        ("__REALTIME_TIMESTAMP", json!("+110000000")),
    ] {
        let mut rows = switch();
        rows[2][key] = value;
        assert_eq!(inspect(&rows), Err("records"), "{key}");
    }
    let mut rows = switch();
    rows[0]["__REALTIME_TIMESTAMP"] = json!("100000000");
    rows[2]["__REALTIME_TIMESTAMP"] = json!("150999999");
    assert_eq!(inspect(&rows).unwrap()["lines"], 3);
    rows[1]["__REALTIME_TIMESTAMP"] = json!("150999999");
    rows[2]["__REALTIME_TIMESTAMP"] = json!("110000000");
    assert_eq!(inspect(&rows), Err("records"));
    let mut rows = switch();
    rows.push(row(13, 3, "private"));
    assert_eq!(inspect(&rows), Err("records"));
    rows[3] = row(12, 2, "private");
    assert_eq!(inspect(&rows), Err("records"));
    for raw in [
        r#"{"MESSAGE":"x","MESS\u0041GE":"y"}"#,
        r#"{"time":0,"time":1}"#,
        "[]",
        "{} {}",
    ] {
        assert!(records::object(raw.as_bytes()).is_none());
    }
}

#[test]
fn physical_limit_precedes_deduplication() {
    let mut rows = switch();
    rows.extend((3..500).map(|n| row(12, n, "quiet")));
    assert_eq!(inspect(&rows).unwrap()["lines"], 500);
    rows.push(rows[499].clone());
    assert_eq!(inspect(&rows), Err("overflow"));
    assert_eq!(inspect(&[]), Err("journal"));
    assert_eq!(
        records::inspect(b"private", 100, 150, UID, 12),
        Err("records")
    );
    assert_eq!(
        records::inspect(&vec![b'x'; 65537], 100, 150, UID, 12),
        Err("records")
    );
}

#[test]
fn only_diagnostic_counters_leave_the_window() {
    let mut rows = switch();
    for message in [
        "HTTPS shutdown grace period elapsed",
        "ERROR: Cancel 0 running task(s), timeout graceful shutdown exceeded private",
        "Workspace read failed view=threads status=409 private",
        "Workspace read failed view=threads status=503 reason=timeout private",
        "WARNING ConnectionClosedError private",
        "DeprecationWarning private",
        "Workspace read failed status=429 limit=target",
        "Workspace read failed status=429 limit=process",
        "Workspace read failed status=429 limit=owner",
        "Workspace read failed status=429 limit=request_rate",
        "Workspace read failed status=429 limit=target-extra",
        "Workspace read failed status=4090",
        "private",
    ] {
        let mut entry = row(
            if message.contains("shutdown") { 11 } else { 12 },
            rows.len(),
            message,
        );
        if message == "private" {
            entry["PRIORITY"] = json!("4");
        }
        rows.extend([entry.clone(), entry]);
    }
    let result = inspect(&rows).unwrap();
    assert_eq!(
        result,
        json!({"result":"diagnostics","lines":16,"diagnostics":{
            "shutdown_timeout":1,"shutdown_idle":1,"workspace_conflict":1,
            "workspace_unavailable":1,"websocket":1,"deprecation":1,"other":3,
            "workspace_limit_target":1,"workspace_limit_process":1,
            "workspace_limit_owner":1,"workspace_limit_request_rate":1
        }})
    );
}

/// Only the read-only, network-none fixture mounts the same synthetic
/// executable at both fixed command paths. Never run the system utilities.
#[tokio::test]
#[ignore = "run with scripts/test_rust_release_journal.sh in the isolated builder"]
async fn installed_probe() {
    let root = std::env::current_dir().unwrap();
    assert!(root.starts_with("/r") && Path::new("/.dockerenv").exists());
    let fake = fs::metadata("/work/synthetic.sh").unwrap();
    for program in ["/usr/bin/systemctl", "/usr/bin/journalctl"] {
        let m = fs::metadata(program).unwrap();
        assert_eq!((m.dev(), m.ino()), (fake.dev(), fake.ino()));
    }
    let request: Value = serde_json::from_reader(io::stdin()).unwrap();
    let result = report(&root.join("state/central"), &package()).await;
    assert_eq!(json!(result), request);
    println!("fixture matched");
}
