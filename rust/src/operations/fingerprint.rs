//! OperationJournal wire digests. The caller supplies validated, normalized
//! fields including defaults. Settings supply explicitly provided fields only.
use crate::{
    crypto::Secrets,
    web::{Api, BAD},
};
use serde_json::{Value, json};

pub(super) fn compute(
    keys: &Secrets,
    owner: (&str, &str),
    target: &str,
    thread: &str,
    action: &str,
    mut body: Value,
    request: Option<&str>,
) -> Api<String> {
    let fields = body.as_object_mut().ok_or(BAD)?;
    match action {
        "settings" | "permissions" => {
            let op = fields.remove("operationId").ok_or(BAD)?;
            let epoch = fields.remove("connectionEpoch").ok_or(BAD)?;
            body = json!({"version":2,"operationId":op,"connectionEpoch":epoch,"settings":fields});
        }
        "delete"
            if fields
                .get("savedSideChatIds")
                .and_then(Value::as_array)
                .is_some_and(Vec::is_empty) =>
        {
            fields.remove("savedSideChatIds");
        }
        _ => {}
    }
    // Exclude later extensions only where the wire model does so. In
    // particular, an explicit null service tier inside settings is significant.
    let mut parts = vec![
        json!(owner.0),
        json!(owner.1),
        json!(target),
        json!(thread),
        json!(action),
        body,
    ];
    if let Some(key) = request {
        parts.push(json!(key));
    }
    let intent = Value::Array(parts);
    let digest = keys.json_digest(&intent);
    if action == "goal" && intent[5]["useAttachment"] == true {
        return Ok(keys.goal_fingerprint(&digest, intent[5]["objective"].as_str().ok_or(BAD)?));
    }
    Ok(digest)
}

#[cfg(test)]
mod tests {
    use super::*;

    // Vectors generated with the frozen Python models and
    // OperationJournal.fingerprint, using only deterministic synthetic input.
    fn fingerprint(action: &str, mut fields: Value) -> String {
        let secret: Vec<u8> = (0..32).collect();
        let keys = Secrets::new(&secret, &[0; 32]).unwrap();
        fields["operationId"] = json!("12345678-1234-4123-8123-123456789abc");
        fields["connectionEpoch"] = json!("original");
        compute(
            &keys,
            ("workspace", "owner"),
            "target",
            "thread",
            action,
            fields,
            None,
        )
        .unwrap()
    }

    #[test]
    fn settings_omit_only_unspecified_fields() {
        assert_eq!(
            fingerprint("settings", json!({})),
            "140f4913af1af7e00c2b5860fb59ba5e2ef3e9aa203a573687d630b841f1f087"
        );
        let clear = json!({"serviceTier":null});
        let normalized = super::super::Write::Settings(clear.clone())
            .normalized("12345678-1234-4123-8123-123456789abc", "original");
        assert_eq!(
            fingerprint("settings", normalized),
            fingerprint("settings", clear.clone())
        );
        assert_eq!(
            fingerprint("settings", clear.clone()),
            "b9e821b0baf3fd1f263cdf07a96d1ef7f45b3d8166f51c4755e71dd9245cd8e0"
        );
        assert_eq!(
            fingerprint("permissions", clear),
            "7f7a62b756135b77cfec3b8426d83e27c8d920ec3057e9464df51004c8c0cff3"
        );
    }

    #[test]
    fn previous_delete_intent_survives_empty_side_chat_set() {
        let mut data = json!({"confirmId":"thread","archived":false});
        let prior = fingerprint("delete", data.clone());
        assert_eq!(
            prior,
            "163343c85d030d702dc783a64b3f8cc14dac872794d694fda507092f781529b1"
        );
        data["savedSideChatIds"] = json!([]);
        assert_eq!(fingerprint("delete", data.clone()), prior);
        data["savedSideChatIds"] = json!(["side"]);
        assert_eq!(
            fingerprint("delete", data),
            "b9678e6027f86e650e4d7ed7ae1afd42ad73cdd5429449b6a1d40236884837c1"
        );
    }

    #[test]
    fn goal_text_is_bound_in_a_separate_domain() {
        assert_eq!(
            fingerprint(
                "goal",
                json!({"change":"pause","expectedUpdatedAt":9,"objective":null})
            ),
            "d8d0fbf7305d837c46bf99140d87534c40f2990f9d3c2eecb25154796494331e"
        );
        let data = json!({"change":"create","expectedUpdatedAt":null,
            "useAttachment":true,"objective":"示例🙂".repeat(1350)});
        assert_eq!(
            fingerprint("goal", data),
            concat!(
                "g1:37ac4d8d7dd441ade3c4cc62784b2cc72673c6443383b747a7ef916d3a7e4c09:",
                "0e69bcf53fc94ba99b8b7c76c4b64d238834c9fdb35ff41a2984d62f55362f4b"
            )
        );
    }
}
