use super::{
    manifest::{Manifest, line},
    *,
};
use crate::crypto::sha256;
use ring::{
    rand::SystemRandom,
    signature::{Ed25519KeyPair, KeyPair},
};
use serde_json::json;
use std::fs;

fn keypair() -> Ed25519KeyPair {
    let pair = Ed25519KeyPair::generate_pkcs8(&SystemRandom::new()).unwrap();
    Ed25519KeyPair::from_pkcs8(pair.as_ref()).unwrap()
}

fn current() -> Value {
    json!({
        "os":"linux", "arch":"x86_64", "version":"1.2.3", "webVersion":"1.2.3",
        "apiVersion":2, "schemaVersion":25, "coreSessionsOnly":true,
        "commit":"a".repeat(40), "rustCommit":"a".repeat(40), "webCommit":"a".repeat(40),
        "buildProfile":"package", "frontendFiles":2, "frontendSha256":sha256(b"tree"),
        "exampleSha256":sha256(b"example"), "updateKeySha256":sha256(b"test pem"),
        "sqliteVersion":"3.54.1"
    })
}

fn data(current: &Value) -> Value {
    json!({
        "format":2, "platform":"linux-amd64", "runtime":"rust", "channel":"private", "tag":null,
        "version":"1.2.3", "previous":"a".repeat(40), "commit":"b".repeat(40), "schema":25,
        "binary":sha256(b"candidate"), "previousBinary":sha256(b"prior"),
        "packageInfoSha256":sha256(b"new report"),
        "previousPackageInfoSha256":sha256(&line(current).unwrap()),
        "size":7, "sha256":sha256(b"archive")
    })
}

#[test]
fn authentic_signature_and_exact_wire_format() {
    let current = current();
    let pair = keypair();
    let expected = Expected {
        current: &current,
        commit: current["commit"].as_str().unwrap(),
        channel: "stable",
        key: pair.public_key().as_ref().try_into().unwrap(),
        source: Source::Local,
    };
    let data = data(&current);
    let raw = line(&data).unwrap();
    let sig = pair.sign(&raw);
    assert!(Manifest::verify(&raw, sig.as_ref(), &expected).is_ok());
    assert!(Manifest::verify(&raw, keypair().sign(&raw).as_ref(), &expected).is_err());
    assert!(Manifest::verify(&raw, &sig.as_ref()[..63], &expected).is_err());
    let invalid = |wire: &[u8]| {
        assert!(Manifest::verify(wire, pair.sign(wire).as_ref(), &expected).is_err());
    };
    invalid(&raw[..raw.len() - 1]);
    invalid(&[b"{\"schema\":25,".as_slice(), &raw[1..]].concat());
    invalid(&serde_json::to_vec_pretty(&data).unwrap());
    let mut missing = data.clone();
    missing.as_object_mut().unwrap().remove("tag");
    invalid(&line(&missing).unwrap());
    for (key, value) in [
        ("runtime", json!("python")),
        ("platform", json!("linux-arm64")),
        ("format", json!(1)),
        ("channel", json!("stable")),
        ("tag", json!("v1.2.3")),
        ("size", json!(0)),
        ("size", json!(167772161)),
        ("schema", json!(24)),
        ("schema", json!(25.0)),
        ("previous", json!("c".repeat(40))),
        ("commit", data["previous"].clone()),
        ("commit", json!("B".repeat(40))),
        ("version", json!("1.2.2")),
        ("version", json!("1.2.4-rc.1")),
        ("version", json!("v1.2.4")),
        ("version", json!("1.02.4")),
        ("extra", json!(true)),
        ("binary", json!("ff")),
        ("previousPackageInfoSha256", json!(sha256(b"altered"))),
    ] {
        let mut changed = data.clone();
        changed[key] = value;
        invalid(&line(&changed).unwrap());
    }
}

fn scratch() -> tempfile::TempDir {
    let tmp = std::env::var_os("TMPDIR").expect("Set a private TMPDIR");
    let dir = Path::new(&tmp).canonicalize().unwrap();
    assert!(!dir.starts_with("/tmp"));
    tempfile::tempdir_in(dir).unwrap()
}

#[test]
fn signed_offer_is_bound_to_approved_job_and_previous_file() {
    use std::os::unix::fs::{PermissionsExt, symlink};
    let work = scratch();
    let root = work.path().join("install");
    let inbox = work.path().join("inbox");
    for dir in [&root, &inbox] {
        fs::create_dir(dir).unwrap();
        fs::set_permissions(dir, fs::Permissions::from_mode(0o700)).unwrap();
    }
    let write = |name: &Path, bytes: &[u8], mode| {
        fs::write(name, bytes).unwrap();
        fs::set_permissions(name, fs::Permissions::from_mode(mode)).unwrap();
    };
    let old = root.join("codex-rc");
    write(&old, b"prior", 0o700);
    let report = current();
    let data = data(&report);
    let raw = line(&data).unwrap();
    let key = keypair();
    let expected = Expected {
        commit: report["commit"].as_str().unwrap(),
        channel: "stable",
        current: &report,
        key: key.public_key().as_ref().try_into().unwrap(),
        source: Source::Local,
    };
    let tar = inbox.join("codex-rc-rust-linux-amd64.tar.gz");
    write(&inbox.join("codex-rc-rust-linux-amd64.json"), &raw, 0o600);
    write(
        &inbox.join("codex-rc-rust-linux-amd64.json.sig"),
        key.sign(&raw).as_ref(),
        0o600,
    );
    write(&tar, b"archive", 0o600);
    write(
        &inbox.join("SHA256SUMS"),
        format!("{}  codex-rc-rust-linux-amd64.tar.gz\n", sha256(b"archive")).as_bytes(),
        0o600,
    );
    let inspect_now = || inspect(&root, &inbox, &expected);
    let offer = inspect_now().unwrap();
    assert_eq!(offer.version, "1.2.3");
    assert_eq!(offer.manifest_hash, sha256(&raw));
    assert_eq!(offer.size, 7);
    assert_eq!(offer.commit, "b".repeat(40));
    assert!(
        inspect(
            &root,
            &inbox,
            &Expected {
                source: Source::Github,
                ..expected
            }
        )
        .is_err()
    );
    for (target, hash) in [
        (&offer.version, &offer.manifest_hash),
        (&offer.commit, &offer.binary),
        (&offer.commit, &offer.manifest_hash), // invalid gzip
    ] {
        assert!(prepare(&root, &inbox, &expected, target, hash).is_err());
        assert_eq!(fs::read_dir(&root).unwrap().count(), 1);
        assert_eq!(fs::read(&old).unwrap(), b"prior");
    }
    let alias = work.path().join("alias");
    fs::hard_link(&tar, &alias).unwrap();
    assert!(inspect_now().is_err());
    fs::remove_file(&alias).unwrap();
    fs::rename(&tar, &alias).unwrap();
    symlink(&alias, &tar).unwrap();
    assert!(inspect_now().is_err());
    fs::remove_file(&tar).unwrap();
    fs::rename(&alias, &tar).unwrap();
    write(&inbox.join("unknown"), b"extra", 0o600);
    assert!(inspect_now().is_err());
    fs::remove_file(inbox.join("unknown")).unwrap();
    write(&old, b"other", 0o700);
    assert!(inspect_now().is_err());
    write(&old, b"prior", 0o700);
    assert_eq!(inspect_now().unwrap(), offer);
    write(&tar, b"changed", 0o600);
    assert!(inspect_now().is_err());
}

#[test]
fn preview_policy_checks_both_tag_and_version_order() {
    let pair = keypair();
    let key = pair.public_key().as_ref().try_into().unwrap();
    let mut report = current();
    report["updateKeySha256"] = json!(manifest::pem_hash(&key));
    let expected = Expected {
        commit: report["commit"].as_str().unwrap(),
        channel: "preview",
        current: &report,
        key,
        source: Source::Github,
    };
    let check = |version: &str, tag: &str, channel: &str, policy: &str| {
        let mut m = data(&report);
        m["version"] = json!(version);
        m["tag"] = json!(tag);
        m["channel"] = json!(channel);
        let raw = line(&m).unwrap();
        Manifest::verify(
            &raw,
            pair.sign(&raw).as_ref(),
            &Expected {
                channel: policy,
                ..expected
            },
        )
        .is_ok()
    };
    assert!(check("1.2.4-rc.1", "v1.2.4-rc.1", "preview", "preview"));
    assert!(check("1.2.4", "v1.2.4", "stable", "preview"));
    assert!(check("1.2.4", "v1.2.4", "stable", "stable"));
    assert!(!check("1.2.3", "v1.2.3", "stable", "stable"));
    assert!(!check("1.2.4-rc.1", "v1.2.4-rc.1", "preview", "stable"));
    assert!(!check("1.2.4-rc.1", "v1.2.4-rc.1", "stable", "preview"));
    assert!(!check("1.2.4", "v1.2.5", "stable", "preview"));
    assert!(!check("1.2.4", "v1.2.4", "stable", "invalid"));
}

/// Explicit bridge for the offline Python signer/assembler interoperability
/// suite. Its only input directory is the suite's own private TMPDIR.
#[test]
#[ignore = "run with scripts/test_rust_release_verify.py and the filtered Rust test binary"]
fn signer_interop() {
    let tmp = std::env::var_os("TMPDIR").unwrap();
    let dir = Path::new(&tmp);
    assert!(!dir.canonicalize().unwrap().starts_with("/tmp"));
    crate::platform::check_private(dir, true).unwrap();
    let options: Value = serde_json::from_reader(std::io::stdin().lock()).unwrap();
    let root = dir.join("prior");
    let inbox = dir.join("signed");
    let expected = Expected {
        commit: options["commit"].as_str().unwrap(),
        channel: options["channel"].as_str().unwrap(),
        current: &options["current"],
        key: serde_json::from_value(options["key"].clone()).unwrap(),
        source: match options["source"].as_str().unwrap() {
            "local" => Source::Local,
            "github" => Source::Github,
            _ => panic!("fixture source"),
        },
    };
    let target = options["target"].as_str().unwrap();
    let hash = options["hash"].as_str().unwrap();
    let result = inspect(&root, &inbox, &expected);
    assert_eq!(result.is_ok(), options["inspect"] == true, "{result:?}");
    let ready = prepare(&root, &inbox, &expected, target, hash);
    if options["prepare"] != true {
        assert!(ready.is_err(), "unexpected preparation");
        println!("fixture rejected");
        return;
    }
    let ready = ready.unwrap();
    assert_eq!(ready.offer(), &result.unwrap());
    assert_eq!(ready.offer().manifest_hash, hash);
    let path = ready.recheck().unwrap().to_owned();
    assert_eq!(ready.path(), path);
    let mut reader = ready.open_verified().unwrap();
    let mut verified = Vec::new();
    std::io::Read::read_to_end(&mut reader, &mut verified).unwrap();
    assert_eq!(verified, fs::read(&path).unwrap());
    assert_eq!(path.parent().unwrap().parent(), Some(root.as_path()));
    assert_eq!(
        fs::read(&path).unwrap(),
        fs::read(dir.join("candidate/codex-rc")).unwrap()
    );
    match options["after"].as_str().unwrap() {
        "replace" => {
            let replacement = dir.join("replacement");
            fs::copy(&path, &replacement).unwrap();
            fs::rename(&replacement, &path).unwrap();
            assert!(ready.recheck().is_err());
            assert!(ready.open_verified().is_err());
            drop(ready);
            assert!(path.is_file()); // the guard does not delete someone else's inode
            fs::remove_file(&path).unwrap();
            fs::remove_dir(path.parent().unwrap()).unwrap();
        }
        "old" => {
            let old = root.join("codex-rc");
            let alias = dir.join("old-copy");
            fs::copy(&old, &alias).unwrap();
            fs::rename(alias, old).unwrap();
            assert!(ready.recheck().is_err());
        }
        "none" => {
            drop(ready);
            assert!(!path.parent().unwrap().exists());
        }
        _ => panic!("unknown postcondition"),
    }
    println!("fixture prepared");
}
