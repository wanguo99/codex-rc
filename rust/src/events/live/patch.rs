//! The original client merges turn and item IDs in insertion order. A patch
//! cannot remove, move or change the role of a previous entry.
use serde_json::Value;

fn metadata(value: &Value, skip: &str) -> Option<Value> {
    Some(Value::Object(
        value
            .as_object()?
            .iter()
            .filter(|(key, _)| key.as_str() != skip)
            .map(|(key, v)| (key.clone(), v.clone()))
            .collect(),
    ))
}

fn items(previous: &[Value], current: &[Value]) -> Option<Vec<Value>> {
    let mut changed = Vec::new();
    for (old, row) in previous.iter().zip(current.get(..previous.len())?) {
        if old == row {
            continue;
        }
        if old["id"] != row["id"] || old["type"] != row["type"] {
            return None;
        }
        if let Some(suffix) = row["text"].as_str()?.strip_prefix(old["text"].as_str()?) {
            // A timestamp/status update can carry the empty suffix. Do not
            // copy the previous message into the outgoing frame even briefly.
            let mut item = metadata(row, "text")?;
            item["delta"] = Value::String(suffix.to_owned());
            changed.push(item);
        } else {
            changed.push(row.clone());
        }
    }
    changed.extend_from_slice(&current[previous.len()..]);
    Some(changed)
}

/// None requires a full reset. An empty vector means no text projection
/// changed, so activity or collaboration can still be sent independently.
pub(super) fn diff(previous: &[Value], current: &[Value]) -> Option<Vec<Value>> {
    let mut changed = Vec::new();
    for (old, row) in previous.iter().zip(current.get(..previous.len())?) {
        if old == row {
            continue;
        }
        if old["id"] != row["id"] {
            return None;
        }
        let mut turn = metadata(row, "items")?;
        turn["items"] = Value::Array(items(old["items"].as_array()?, row["items"].as_array()?)?);
        changed.push(turn);
    }
    changed.extend_from_slice(&current[previous.len()..]);
    Some(changed)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn send_only_selected_tail_and_reset_on_rotation() {
        let turn = |id: &str, text: &str| json!({"id":id,"status":"inProgress","items":[{"id":"item","type":"agentMessage","text":text}]});
        assert!(diff(&[turn("a", "x")], &[turn("b", "xy")]).is_none());
        let diff = diff(&[turn("a", "x")], &[turn("a", "xy")]).unwrap();
        assert_eq!(diff[0]["items"][0]["delta"], "y");
        assert!(diff[0]["items"][0].get("text").is_none());
    }

    fn message(id: &str, text: &str) -> Value {
        json!({"id":id,"type":"agentMessage","text":text})
    }

    #[test]
    fn metadata_keeps_original_text_and_edits_replace_it() {
        let body = "中💬\n".repeat(5000);
        let old = message("item", &body);
        let mut updated = old.clone();
        updated["status"] = json!("completed");
        updated["completedAtMs"] = json!(2700);
        let delta = items(std::slice::from_ref(&old), std::slice::from_ref(&updated)).unwrap();
        assert_eq!(
            delta[0],
            json!({"id":"item","type":"agentMessage","status":"completed","completedAtMs":2700,"delta":""})
        );
        assert_eq!(updated["text"], body);
        for new_text in ["中", "中💬\r", "different", ""] {
            let replacement = message("item", new_text);
            let patch = items(
                std::slice::from_ref(&old),
                std::slice::from_ref(&replacement),
            )
            .unwrap();
            assert_eq!(patch, vec![replacement]);
        }
        let mut longer = old.clone();
        longer["text"] = json!(format!("{body}好🖊️"));
        let delta = items(&[old], &[longer]).unwrap();
        assert_eq!(delta[0]["delta"], "好🖊️");
    }

    #[test]
    fn item_reorder_removal_and_type_changes_require_reset() {
        let pair = [message("one", "a"), message("two", "b")];
        assert!(items(&pair, &pair[..1]).is_none());
        let mut reversed = pair.clone();
        reversed.reverse();
        assert!(items(&pair, &reversed).is_none());
        let mut changed = pair.clone();
        changed[1]["type"] = json!("userMessage");
        assert!(items(&pair, &changed).is_none());
        assert!(items(&pair, &pair).unwrap().is_empty());
    }

    #[test]
    fn turn_metadata_and_append_do_not_resend_earlier_items() {
        let old = json!({"id":"one","status":"inProgress","items":[message("same","first")]});
        let mut updated = old.clone();
        updated["status"] = json!("completed");
        let next = json!({"id":"two","status":"inProgress","items":[message("same","second")]});
        let both = [updated, next.clone()];
        let patch = diff(std::slice::from_ref(&old), &both).unwrap();
        assert_eq!(
            patch,
            vec![json!({"id":"one","status":"completed","items":[]}), next]
        );
        assert!(diff(&both, &[old]).is_none());
        assert!(diff(&both, &both).unwrap().is_empty());
    }
}
