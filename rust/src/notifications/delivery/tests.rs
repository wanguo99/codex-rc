use super::*;
use std::cell::Cell;

fn channels() -> Value {
    json!({
        "subscription":{"endpoint":"https://web.push.apple.com/unit","keys":{"auth":"fixture","p256dh":"fixture"}},
        "barkKey":"unit-bark", "origin":"https://fixture.invalid"
    })
}

#[tokio::test]
async fn mute_retires_only_the_owners_matching_queue_in_flight_and_links() {
    let (_db, user, peer) = devices().await;
    let mut other_user = user.clone();
    other_user.id = "other".into();
    let mut other_workspace = user.clone();
    other_workspace.workspace = "other".into();
    let alerts = Alerts::default();
    let enqueue = |u: &User, target, thread, ident| {
        alerts.enqueue(
            (&u.id, &u.workspace),
            target,
            "epoch",
            thread,
            "complete",
            ident,
        );
    };
    enqueue(&user, "t", "r", "sending");
    let sending = alerts.pending.lock().unwrap().queue.pop_front().unwrap().1;
    let first = alerts.issue(&user, &sending).unwrap();
    let second = alerts.issue(&peer, &sending).unwrap();
    enqueue(&user, "t", "r", "queued");
    for other in [&other_user, &other_workspace] {
        assert!(alerts.issue(other, &sending).is_err());
        assert!(alerts.link(other, &first).is_err());
        alerts.mute_changed(other, "t", "r");
        assert!(alerts.link(&user, &first).is_ok());
        assert!(alerts.issue(&peer, &sending).is_ok());
        assert_eq!(alerts.pending.lock().unwrap().queue.len(), 1);
    }

    let mut unaffected = Vec::new();
    for (u, target, thread) in [
        (&other_user, "t", "r"),
        (&other_workspace, "t", "r"),
        (&user, "other", "r"),
        (&user, "t", "other"),
    ] {
        enqueue(u, target, thread, "queued");
        let notice = {
            let pending = alerts.pending.lock().unwrap();
            pending.queue.back().unwrap().1.clone()
        };
        let ticket = alerts.issue(u, &notice).unwrap();
        unaffected.push((u, notice, ticket));
    }
    alerts.mute_changed(&peer, "t", "r");
    assert!(alerts.link(&user, &first).is_err());
    assert!(alerts.link(&peer, &second).is_err());
    assert!(alerts.issue(&user, &sending).is_err());
    assert_eq!(alerts.pending.lock().unwrap().queue.len(), unaffected.len());
    for (u, notice, ticket) in unaffected {
        let queued = alerts.pending.lock().unwrap().queue.pop_front().unwrap().1;
        assert_eq!(queued, notice);
        assert!(alerts.link(u, &ticket).is_ok());
        assert!(alerts.issue(u, &queued).is_ok());
    }

    // An event received while muted must not be delivered after unmuting.
    enqueue(&user, "t", "r", "muted");
    alerts.mute_changed_for(&user.id, &user.workspace, "t", "r");
    for ident in ["sending", "queued", "muted"] {
        enqueue(&user, "t", "r", ident);
    }
    assert!(alerts.pending.lock().unwrap().queue.is_empty());
    assert!(alerts.link(&user, &first).is_err());
    enqueue(&user, "t", "r", "fresh");
    assert_eq!(alerts.pending.lock().unwrap().queue.len(), 1);
}

#[tokio::test]
async fn web_first_and_gone_only_removes_the_original_subscription() {
    for (status, same, channel, expected) in [
        (200, true, "web", (1, 0, 0)),
        (299, true, "web", (1, 0, 0)),
        (0, true, "bark", (2, 0, 1)),
        (503, true, "bark", (2, 0, 1)),
        (404, true, "bark", (2, 1, 1)),
        (410, true, "bark", (2, 1, 1)),
        (410, false, "failed", (1, 1, 0)),
    ] {
        let checks = Cell::new(0);
        let removed = Cell::new(0);
        let backup = Cell::new(0);
        let outcome = dispatch(
            channels(),
            async |v: Value| {
                assert_eq!(v["subscription"].is_object(), removed.get() == 0);
                checks.set(checks.get() + 1);
                Ok(true)
            },
            async |s: Subscription| {
                assert_eq!(checks.get(), 1);
                assert_eq!(s.endpoint, "https://web.push.apple.com/unit");
                status
            },
            async |mut v: Value| {
                removed.set(removed.get() + 1);
                assert_eq!(v, channels());
                if same {
                    v.as_object_mut().unwrap().remove("subscription");
                }
                Ok(same.then_some(v))
            },
            async |k: String, origin: Option<String>| {
                assert_eq!(checks.get(), 2);
                assert_eq!(
                    (k.as_str(), origin.as_deref()),
                    ("unit-bark", Some("https://fixture.invalid"))
                );
                backup.set(backup.get() + 1);
                true
            },
        )
        .await;
        assert_eq!(outcome, Ok(channel));
        assert_eq!((checks.get(), removed.get(), backup.get()), expected);
    }
}

#[tokio::test]
async fn backup_rechecks_device_login_foreground_mute_and_subscription() {
    let (db, user, peer) = devices().await;
    let keys = Secrets::new(&[2; 32], &[3; 32]).unwrap();
    let alerts = Alerts::default();
    let visible = Cell::new(false);
    for event in [
        "foreground",
        "hidden",
        "mute",
        "replaced",
        "revoked",
        "peer",
    ] {
        let u = if event == "peer" { &peer } else { &user };
        let mut data = channels();
        if event == "peer" {
            data["subscription"]["endpoint"] = json!("https://web.push.apple.com/peer");
        }
        save(&mut db.acquire().await.unwrap(), &keys, u, &data)
            .await
            .unwrap();
        alerts.enqueue((&u.id, &u.workspace), "t", "epoch", "r", "complete", event);
        let n = alerts.pending.lock().unwrap().queue.pop_front().unwrap().1;
        let ticket = alerts.issue(u, &n).unwrap();
        visible.set(false);
        let sent = Cell::new(false);
        let result = dispatch(
            data,
            async |v: Value| {
                let mut tx = db.begin().await?;
                u.validate(&mut tx, false).await?;
                Ok(load(&mut tx, &keys, &u.id, &u.device).await? == v
                    && !(u.device == "d" && visible.get())
                    && alerts.link(u, &ticket).is_ok())
            },
            async |_| {
                match event {
                    "foreground" | "peer" => visible.set(true),
                    "mute" => alerts.mute_changed(u, "t", "r"),
                    "revoked" => {
                        sqlx::query("UPDATE devices SET revoked_at=unixepoch() WHERE id='d'")
                            .execute(&db)
                            .await
                            .unwrap();
                    }
                    "replaced" => {
                        save(
                            &mut db.acquire().await.unwrap(),
                            &keys,
                            u,
                            &json!({"barkKey":"different"}),
                        )
                        .await
                        .unwrap();
                    }
                    _ => (),
                }
                503
            },
            async |_| panic!("transient error removed subscription"),
            async |_, _| {
                sent.set(true);
                true
            },
        )
        .await;
        let expected = matches!(event, "hidden" | "peer");
        assert_eq!(sent.get(), expected, "{event}");
        if event == "revoked" {
            assert_eq!(result, Err(auth::SESSION_CHANGED));
        } else {
            assert_eq!(result, Ok(if expected { "bark" } else { "failed" }));
        }
    }
}
