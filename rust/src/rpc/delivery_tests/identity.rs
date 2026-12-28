//! Match account/read + active managed session without refreshing either account.
use super::*;

async fn check(state: Value, sessions: Option<Value>, expected: Api<Account>) {
    let (rpc, mut peer, task) = link().await;
    let (actual, ()) = tokio::join!(rpc.identity(), async {
        for (method, params, result) in [
            ("account/read", json!({"refreshToken":false}), Some(state)),
            (
                "accountSession/list",
                json!({"refreshWorkspaceMetadata":false}),
                sessions,
            ),
        ] {
            if let Some(data) = result {
                let req = next(&mut peer).await;
                assert_eq!(req["method"], method);
                assert_eq!(req["params"], params);
                peer.send(Message::Text(
                    json!({"id":req["id"],"result":data}).to_string().into(),
                ))
                .await
                .unwrap();
            }
        }
    });
    assert!(actual == expected);
    // Sentinel would instead read the unexpected request if fallback was used.
    finish(rpc, peer, task).await;
}

#[tokio::test]
async fn complete_account_preserves_both_raw_identifiers_and_avoids_session_reads() {
    let user = format!(" 用户{} ", "a".repeat(512));
    let routing = " 工作区🙂 ";
    check(
        json!({"account":{"type":"chatgpt"},"userId":user,
            "workspaceRouting":{"chatgptAccountId":routing}}),
        None,
        Ok(Account::Chat(user, routing.into())),
    )
    .await;
    for (account, expected) in [
        (Value::Null, Ok(Account::LoggedOut)),
        (json!({"type":"apiKey"}), Ok(Account::ApiKey)),
    ] {
        check(
            json!({"requiresOpenaiAuth":false,"account":account}),
            None,
            expected,
        )
        .await;
        check(
            json!({"requiresOpenaiAuth":"false","account":account}),
            None,
            Err(ACCOUNT),
        )
        .await;
    }
    check(json!({"requiresOpenaiAuth":true}), None, Err(ACCOUNT)).await;
}

#[tokio::test]
async fn missing_identifiers_require_one_active_session_with_no_conflicts() {
    let row = json!({"isActive":true,"sessionId":"selected","userId":"u","selectedWorkspaceAccountId":"w"});
    let other = json!({"isActive":false,"sessionId":"alternative","userId":"v","selectedWorkspaceAccountId":"z"});
    let list = json!({"activeSessionId":"selected","sessions":[other,row]});
    for (user, workspace, good) in [
        (Value::Null, Value::Null, true),
        (json!("u"), json!("  "), true),
        (json!(false), json!("w"), true),
        (json!("v"), Value::Null, false),
        (Value::Null, json!("z"), false),
    ] {
        check(
            json!({"account":{"type":"chatgpt"},"userId":user,"workspaceRouting":{"chatgptAccountId":workspace}}),
            Some(list.clone()),
            if good { Ok(Account::Chat("u".into(), "w".into())) } else { Err(ACCOUNT) },
        )
        .await;
    }
    for invalid in [
        json!({"activeSessionId":"selected","sessions":[row,row]}),
        json!({"activeSessionId":"selected","sessions":[other]}),
        json!({"activeSessionId":"other","sessions":[row]}),
        json!({"activeSessionId":" ","sessions":[row]}),
        json!({"activeSessionId":"selected","sessions":{}}),
        json!({"activeSessionId":"selected","sessions":[{"isActive":true,"sessionId":"selected","userId":"u","selectedWorkspaceAccountId":" "}]}),
        json!({"activeSessionId":"selected","sessions":[{"isActive":1,"sessionId":"selected","userId":"u","selectedWorkspaceAccountId":"w"}]}),
    ] {
        check(
            json!({"account":{"type":"chatgpt"}}),
            Some(invalid),
            Err(ACCOUNT),
        )
        .await;
    }
}

#[tokio::test]
async fn private_and_operation_evidence_are_separate_and_fresh_probes_are_independent() {
    let (rpc, mut peer, task) = link().await;
    let cache = Identities::default();
    let expected = Account::Chat("user".into(), "one".into());
    let result = |id: &Value, workspace: &str| {
        let body = json!({"id":id,"result":{"account":{"type":"chatgpt"},
            "userId":"user","workspaceRouting":{"chatgptAccountId":workspace}}});
        Message::Text(body.to_string().into())
    };
    for purpose in [Purpose::Private, Purpose::Operation] {
        let (proof, ()) = tokio::join!(cache.verify(&rpc, &expected, purpose, false), async {
            let frame = next(&mut peer).await;
            assert_eq!(frame["method"], "account/read");
            peer.send(result(&frame["id"], "one")).await.unwrap();
        });
        assert_eq!(proof, Ok(true));
        assert_eq!(
            cache.verify(&rpc, &expected, purpose, false).await,
            Ok(true)
        );
    }
    let probe = || cache.verify(&rpc, &expected, Purpose::Operation, true);
    let complete = Notify::new();
    let (early, late, ()) = tokio::join!(biased; probe(),async {
        let verified = probe().await;
        complete.notify_one();
        verified
    }, async {
        let first = next(&mut peer).await;
        let second = next(&mut peer).await;
        peer.send(result(&second["id"],"one")).await.unwrap();
        timeout(LIMIT, complete.notified()).await.unwrap();
        peer.send(result(&first["id"],"other")).await.unwrap();
    });
    assert_eq!(late, Ok(true));
    assert_eq!(early, Err(ACCOUNT));
    assert_eq!(
        cache
            .verify(&rpc, &expected, Purpose::Operation, false)
            .await,
        Ok(true)
    );
    finish(rpc, peer, task).await;
}
