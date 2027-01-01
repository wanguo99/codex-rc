//! Only the original turns page is eligible for attachment timing. The
//! prefetched window and items/list replies never trigger follow-up reads.
use super::{Attaching, HistoryRead, history::projection::timestamp, ident};
use crate::web::{Api, STALE};
use serde_json::{Value, json};
use std::time::Duration;

const FIELDS: [&str; 2] = ["startedAtMs", "completedAtMs"];

fn visible(item: &Value) -> bool {
    match item["type"].as_str() {
        Some("agentMessage") => item["text"].as_str().is_some_and(|s| !s.is_empty()),
        Some("userMessage") => item["content"].as_array().is_some_and(|parts| {
            parts.len() > 1
                || parts.first().is_some_and(|p| {
                    p["type"] != "text" || p["text"].as_str().is_some_and(|v| !v.is_empty())
                })
        }),
        _ => false,
    }
}

fn missing(items: &[Value]) -> Vec<usize> {
    let mut wanted = Vec::with_capacity(2);
    let mut latest = false;
    for (index, item) in items.iter().enumerate().rev() {
        if !visible(item) || ident(&item["id"]).is_err() {
            continue;
        }
        let user = item["type"] == "userMessage";
        // Resolve the two roles first. A pre-timed last reply is not a
        // reason to retrieve the time of an older assistant message.
        if (!latest || user)
            && FIELDS
                .iter()
                .all(|&field| timestamp(&item[field]).is_none())
        {
            wanted.push(index);
        }
        latest = true;
        if user {
            break;
        }
    }
    wanted
}

fn merge(items: &mut [Value], wanted: &[usize], turn: &str, response: &Value) {
    let Some(entries) = response["data"].as_array() else {
        return;
    };
    for entry in entries {
        if entry["turnId"] != turn {
            continue;
        }
        if let Some(&index) = wanted
            .iter()
            .find(|&&i| items[i]["id"] == entry["item"]["id"])
        {
            for field in FIELDS {
                if let Some(value) = timestamp(&entry[field]) {
                    items[index][field] = Value::from(value);
                }
            }
        }
    }
}

pub(super) async fn fill(pending: &Attaching<'_>, head: &mut Value) -> Api<()> {
    let turn = ident(&head["id"])?.to_owned();
    let Some(items) = head.get_mut("items").and_then(Value::as_array_mut) else {
        return Ok(());
    };
    let wanted = missing(items);
    if wanted.is_empty() {
        return Ok(());
    }
    let l = pending.live;
    let removals = {
        let book = l.book()?;
        if !l.usable()
            || !book
                .threads
                .get(pending.id)
                .is_some_and(|t| t.owns_attachment(pending.attempt))
        {
            return Err(STALE);
        }
        book.removals
    };
    let ids = wanted
        .iter()
        .map(|&index| &items[index]["id"])
        .collect::<Vec<_>>();
    let request = HistoryRead::new(
        "thread/items/read",
        json!({"threadId":pending.id,"turnId":turn,"itemIds":ids}),
    )?
    .during_attachment(Some(pending.attempt));
    // Timing is optional. A busy history client or an older daemon must not
    // cause another resume or delay the scan until its global deadline.
    if let Ok(Ok(response)) =
        tokio::time::timeout(Duration::from_secs(2), l.history.read(l, request, removals)).await
    {
        merge(items, &wanted, &turn, &response);
    }
    // The caller checks the live epoch and attempt again before publication.
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn agent(id: &str) -> Value {
        json!({"id":id, "type":"agentMessage", "text":"hello"})
    }
    fn user() -> Value {
        json!({"id":"u","type":"userMessage","content":[{"type":"text","text":"input"}]})
    }

    #[test]
    fn select_roles_before_filtering_known_times_and_ignore_tools() {
        let mut items = vec![
            user(),
            agent("early"),
            agent("latest"),
            json!({"id":"t","type":"commandExecution","command":"pwd"}),
            json!({"id":"empty","type":"agentMessage","text":""}),
            json!({"id":"bad ","type":"agentMessage","text":"missing id"}),
        ];
        assert_eq!(missing(&items), vec![2, 0]);
        items[2]["completedAtMs"] = json!(0);
        assert_eq!(missing(&items), vec![0]);
        items[0]["startedAtMs"] = json!(45);
        assert!(missing(&items).is_empty());
        items.push(user());
        assert_eq!(missing(&items), vec![6]);
    }

    #[test]
    fn timing_response_has_no_authority_over_message_content_or_other_rows() {
        let mut items = vec![agent("old"), user(), agent("reply")];
        let response = json!({"data":[
          {"turnId":"other","item":{"id":"reply"},"completedAtMs":13},
          {"turnId":"t","item":{"id":"reply","text":"replacement","startedAtMs":14},"completedAtMs":-1},
          {"turnId":"t","item":{"id":"u"},"startedAtMs":45,"completedAtMs":true},
          {"turnId":"t","item":{"id":"old"},"startedAtMs":23},
          {"turnId":"t","item":{"id":"reply"},"completedAtMs":8640000000000001_u64}
        ]});
        let wanted = missing(&items);
        merge(&mut items, &wanted, "t", &response);
        assert_eq!(items[0], agent("old"));
        assert_eq!(items[2], agent("reply"));
        assert_eq!(items[1]["startedAtMs"], 45);
        assert!(items[1]["completedAtMs"].is_null());
    }
}
