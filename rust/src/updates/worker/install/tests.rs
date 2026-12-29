use super::*;

fn sample(version: &str, commit: &str) -> Offer {
    Offer {
        version: version.into(),
        commit: commit.into(),
        size: 50,
        manifest_hash: "1".repeat(64),
        previous_binary: "2".repeat(64),
        binary: "3".repeat(64),
    }
}

#[test]
fn signed_offers_use_numeric_versions_and_prefer_github_on_ties() {
    for (remote, local, is_local) in [
        ("0.0.11", "0.0.9", false),
        ("0.1.0", "0.1.0", false),
        ("0.1.0-rc.2", "0.1.0-rc.10", true),
        ("0.2.0-rc", "0.2.0", true),
    ] {
        let (source, best) =
            choose(Some(sample(remote, "remote")), Some(sample(local, "local"))).unwrap();
        assert_eq!(source == Source::Local, is_local);
        assert_eq!(best.commit, if is_local { "local" } else { "remote" });
    }
    assert!(choose(None, None).is_none());
    let (source, local) = choose(None, Some(sample("0.0.4", "different"))).unwrap();
    assert!(source == Source::Local);
    assert_eq!(local.commit, "different");
}
#[test]
fn pin_approved_tag_and_allow_only_monotonic_current_transfer_progress() {
    let (_tmp, dir) = crate::platform::test_directory().unwrap();
    let policy = json!({"channel":"stable"});
    let current = json!({"commit":"a".repeat(40)});
    let cache = json!({"source":"github","channel":"stable","checkedAt":number()-1.0,
        "currentCommit":current["commit"],"installable":true,"latest":"0.0.5","manifestHash":"c".repeat(64),
        "archiveBytes":35});
    let job = json!({"source":"github","state":"downloading","target":"0.0.5","offer":crate::updates::offer(&cache)});
    let mut task = Task { job, policy, cache };
    assert_eq!(task.selected(&current).unwrap().0, "0.0.5");
    for (file, data) in [
        (CACHE, &task.cache),
        (JOB, &task.job),
        (POLICY, &task.policy),
    ] {
        save(&dir, file, data).unwrap();
    }
    let write = |task: &mut Task, n| {
        task.progress(
            &dir,
            download::Progress {
                downloaded_bytes: n,
                total_bytes: 35,
            },
        )
    };
    write(&mut task, 7).unwrap();
    for n in [7, 1, 36] {
        assert!(write(&mut task, n).is_err())
    }
    write(&mut task, 33).unwrap();
    assert_eq!(read(&dir, JOB).unwrap()["downloadedBytes"], 33);
    save(&dir, POLICY, &json!({"channel":"preview"})).unwrap();
    assert!(write(&mut task, 35).is_err());
    for (field, bad) in [
        ("channel", json!("preview")),
        ("installable", json!(false)),
        ("currentCommit", json!("d".repeat(40))),
        ("checkedAt", json!(number() - 86401.0)),
        ("checkedAt", json!(number() + 2.0)),
        ("source", json!("local")),
        ("manifestHash", json!("d".repeat(64))),
        ("latest", json!("0.0.6")),
        ("localCommit", json!("1".repeat(40))),
    ] {
        let old = task.cache[field].take();
        task.cache[field] = bad;
        assert!(task.selected(&current).is_err(), "{field}");
        task.cache[field] = old;
    }
}
