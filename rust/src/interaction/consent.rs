//! Allow only the native empty tool-consent form. Never expose underlying
//! parameters when the tool supplied a display projection.
use super::*;
use icu_properties::{
    CodePointMapData,
    props::{GeneralCategory, GeneralCategoryGroup},
};

fn name(value: &Value) -> Option<&str> {
    let value = string(value)?;
    let categories = CodePointMapData::<GeneralCategory>::new();
    (value.chars().count() <= 256
        && value.chars().all(|c| {
            let category = categories.get(c);
            c == ' '
                || (!GeneralCategoryGroup::Other.contains(category)
                    && !GeneralCategoryGroup::Separator.contains(category))
        }))
    .then_some(value)
}

pub(super) fn form(params: &Value) -> Option<Value> {
    let meta = &params["_meta"];
    let schema = &params["requestedSchema"];
    if params["mode"] != "form"
        || meta["codex_approval_kind"] != "mcp_tool_call"
        || !matches!(
            meta["codex_requires_user_input"],
            Value::Null | Value::Bool(false)
        )
        || schema["type"] != "object"
        || schema["properties"] != json!({})
        || !(schema["required"].is_null() || schema["required"] == json!([]))
        || !schema
            .as_object()?
            .keys()
            .all(|key| matches!(key.as_str(), "type" | "properties" | "required" | "$schema"))
    {
        return None;
    }
    let server = name(&params["serverName"])?;
    let tool = name(&meta["tool_name"])?;
    let mut reason = string(&params["message"])?.to_owned();
    if let Some(display) = meta.get("tool_params_display").filter(|v| !v.is_null()) {
        for arg in display.as_array()? {
            let label = string(&arg["display_name"]).or_else(|| string(&arg["name"]))?;
            reason.push_str(&format!("\n{label}: {}", arg.get("value")?));
        }
    } else if !meta["tool_params"].is_null() {
        reason.push('\n');
        reason.push_str(&serde_json::to_string_pretty(&meta["tool_params"]).ok()?);
    }
    if reason.chars().count() > 16_000 {
        return None;
    }
    let scopes = match meta.get("persist") {
        Some(Value::Array(items)) => items.as_slice(),
        Some(v @ Value::String(_)) => std::slice::from_ref(v),
        None => &[],
        _ => return None,
    };
    if !scopes
        .iter()
        .all(|v| matches!(v.as_str(), Some("session" | "always")))
    {
        return None;
    }
    let mut options = vec!["accept"];
    for (scope, choice) in [("session", "acceptForSession"), ("always", "acceptAlways")] {
        if scopes.iter().any(|v| v == scope) {
            options.push(choice);
        }
    }
    options.push("cancel");
    Some(
        json!({"title":format!("MCP 工具审批 · {server}.{tool}"),"reason":reason,
        "approvalKind":"mcpTool","options":options,"environmentId":params["environmentId"]}),
    )
}

pub(super) fn response(choice: &str) -> Api<Value> {
    match choice {
        "cancel" => Ok(
            json!({"action":"cancel","content":null,"_meta":{"codex_approval_cancellation_reason":"user"}}),
        ),
        "accept" => Ok(json!({"action":"accept","content":null})),
        "acceptForSession" | "acceptAlways" => Ok(json!({"action":"accept","content":null,
            "_meta":{"persist":if choice=="acceptAlways" {"always"} else {"session"}}})),
        _ => Err(BAD),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn projection_controls_choices_and_keeps_hidden_arguments_private() {
        let mut p = json!({"mode":"form","serverName":"fixture","message":"Allow?",
            "requestedSchema":{"type":"object","properties":{}},
            "_meta":{"codex_approval_kind":"mcp_tool_call","tool_name":"demo",
            "persist":"session","tool_params":{"detail":"hidden"},
            "tool_params_display":[{"name":"key","value":"visible"}]}});
        let shown = form(&p).unwrap();
        assert_eq!(
            shown["options"],
            json!(["accept", "acceptForSession", "cancel"])
        );
        assert!(!shown.to_string().contains("hidden"));
        assert!(shown.to_string().contains("visible"));
        p["_meta"]["tool_params_display"] = json!([]);
        assert!(!form(&p).unwrap().to_string().contains("hidden"));
        p["requestedSchema"]["properties"] = json!({"answer":{}});
        assert!(form(&p).is_none());
    }
}
