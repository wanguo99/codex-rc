//! Native pages are indivisible. Only a verified turn position, never a
//! rendered message or a failure description, may become a continuation.
use super::*;
use crate::web::Fault;
use axum::http::StatusCode;

const CHAT_LIMIT: usize = 30;
const CONFLICT: Fault = Fault(
    StatusCode::CONFLICT,
    "HTTP_409",
    "历史记录分页位置已变化，请重新打开会话。",
);

impl Budget {
    pub(super) async fn read(
        &mut self,
        scope: &Scope<'_>,
        turn: &str,
        cursor: Option<&str>,
        room: usize,
        defer: bool,
    ) -> Api<(Vec<Value>, Option<String>)> {
        self.begin()?;
        let mut limit = self.batch.min(room);
        let mut result = loop {
            scope.check()?;
            let mut params = json!({"threadId":scope.id,"turnId":turn,"cursor":cursor,"limit":limit,
                "sortDirection":"desc","deferImages":true});
            if defer {
                params["deferOutput"] = json!({"commandExecution":true,"mcpToolCall":true});
            }
            let request =
                HistoryRead::new("thread/items/list", params)?.during_attachment(scope.attempt);
            match scope
                .entry
                .history
                .read(scope.entry, request, scope.removals)
                .await
            {
                Err(HISTORY_TOO_LARGE) if limit > 1 => {
                    // Warm-up has a strict cap on physical reads, including
                    // channel retries. Ordinary pages count indivisible batches.
                    if scope.attempt.is_some() {
                        self.begin()?;
                    }
                    limit /= 2;
                }
                response => break response?,
            }
        };
        scope.check()?;
        let (rows, next) = page(&result)?;
        if rows.len() > limit {
            return Err(NATIVE);
        }
        self.charge(projection::bytes(&result)?, rows.len());
        let mut items = Vec::with_capacity(rows.len());
        for entry in result["data"].as_array_mut().ok_or(NATIVE)? {
            if !entry["item"].is_object() {
                return Err(NATIVE);
            }
            if entry["turnId"] != turn {
                return Err(CONFLICT);
            }
            let mut item = entry["item"].take();
            // Attachment snapshots require an exact producer identity for
            // every item. A read-only page can skip undisplayable records.
            if scope.attempt.is_some() {
                ident(&item["id"])?;
            }
            for key in ["startedAtMs", "completedAtMs"] {
                if projection::timestamp(&entry[key]).is_some() {
                    item[key] = entry[key].take();
                }
            }
            if entry["outputDeferred"] == true {
                item["outputDeferred"] = json!(true);
            }
            items.push(item);
        }
        Ok((items, next))
    }
}

pub(super) fn metadata(
    result: &Value,
    previous: Option<&str>,
) -> Api<(Option<Value>, Option<String>)> {
    let (rows, next) = page(result)?;
    if rows.len() > 1
        || next
            .as_deref()
            .is_some_and(|s| Some(s) == previous || rows.is_empty())
    {
        return Err(CONFLICT);
    }
    let Some(row) = rows.first() else {
        return Ok((None, None));
    };
    sessions::thread_id(&row["id"])?;
    if row
        .get("items")
        .is_some_and(|v| v.as_array().is_none_or(|a| !a.iter().all(Value::is_object)))
    {
        return Err(NATIVE);
    }
    Ok((Some(row.clone()), next))
}

#[derive(Default, Deserialize, serde::Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Position {
    turns: Option<String>,
    within: Option<(String, String)>,
}
impl Position {
    pub(super) fn parse(cursor: Option<&str>) -> Api<Self> {
        let Some(raw) = cursor else {
            return Ok(Self::default());
        };
        let pos: Self = serde_json::from_str(raw).map_err(|_| CONFLICT)?;
        let valid = |s: &str| !s.trim().is_empty() && s.chars().count() <= 4096;
        if (pos.turns.is_none() && pos.within.is_none())
            || pos.turns.as_deref().is_some_and(|s| !valid(s))
            || pos.within.as_ref().is_some_and(|(id, part)| {
                !valid(part) || id.trim() != id || id.is_empty() || id.chars().count() > 128
            })
        {
            return Err(CONFLICT);
        }
        Ok(pos)
    }

    fn prefetch(&self, opening: bool, budget: &Budget) -> bool {
        opening && self.turns.is_some() && self.within.is_none() && budget.more()
    }

    // A new turn may displace the original anchor. Re-find it within the
    // small metadata window before applying any saved item cursor.
    async fn locate(
        &mut self,
        scope: &Scope<'_>,
        seen: &mut HashSet<String>,
    ) -> Api<Option<(Value, Option<String>)>> {
        for _ in 0..3 {
            scope.check()?;
            let args = json!({"threadId":scope.id,"limit":1,"itemsView":"notLoaded","cursor":self.turns,"sortDirection":"desc"});
            let (result, reason) =
                reads::observe(scope.entry.rpc.call("thread/turns/list", args)).await;
            scope.check()?;
            if result.is_err()
                && reason
                    == Some(reads::Reason::Rpc(
                        crate::rpc::Rejection::HistoryNotMaterialized,
                    ))
                && self.turns.is_none()
                && self.within.is_none()
                && scope.empty()?
            {
                return Ok(None);
            }
            let (row, next) = metadata(&result?, self.turns.as_deref())?;
            if let Some(c) = &next
                && !seen.insert(c.clone())
            {
                return Err(CONFLICT);
            }
            if self
                .within
                .as_ref()
                .is_none_or(|(id, _)| row.as_ref().is_some_and(|r| r["id"] == *id))
            {
                let start = std::mem::replace(&mut self.turns, next);
                return Ok(row.map(|meta| (meta, start)));
            }
            self.turns = Some(next.ok_or(CONFLICT)?);
        }
        Err(CONFLICT)
    }
}

struct Batch {
    proposal: Option<sessions::Historical>,
    items: Vec<Value>,
    has_activity: bool,
    next: Option<String>,
}

async fn collect(
    scope: &Scope<'_>,
    turn: &str,
    mut cursor: Option<String>,
    budget: &mut Budget,
    room: usize,
    chat: bool,
) -> Api<Batch> {
    let mut items = Vec::new();
    let mut seen: HashSet<String> = cursor.iter().cloned().collect();
    let mut ids = HashSet::new();
    let mut has_activity = false;
    let mut proposal = None;
    loop {
        let (batch, next) = budget
            .read(scope, turn, cursor.as_deref(), room - items.len(), chat)
            .await?;
        for item in batch {
            if chat && scope.attached.is_some() && proposal.is_none() && item["type"] == "plan" {
                proposal = Some(sessions::Historical::new(scope.id, turn, &item));
            }
            let tool = projection::is_tool(&item);
            has_activity |= tool;
            let Ok(id) = ident(&item["id"]) else {
                continue;
            };
            if tool == chat || ids.contains(id) {
                continue;
            }
            // Only a visible occurrence reserves its ID. The same native
            // item ID may occur in a different turn on this response.
            if let Some(view) = projection::candidate(&item)? {
                ids.insert(id.to_owned());
                items.push(view);
            }
        }
        cursor = next;
        if let Some(key) = &cursor
            && !seen.insert(key.clone())
        {
            return Err(CONFLICT);
        }
        if cursor.is_none() || !budget.more() || items.len() == room {
            break;
        }
    }
    items.reverse();
    Ok(Batch {
        proposal,
        items,
        has_activity,
        next: cursor,
    })
}

pub(super) async fn transcript(scope: &Scope<'_>, mut pos: Position) -> Api<reads::Page> {
    let opening = pos.turns.is_none() && pos.within.is_none();
    let count = if !opening && pos.within.is_none() {
        2
    } else {
        1
    };
    let mut budget = Budget::new(24);
    let mut room = CHAT_LIMIT;
    let mut seen = HashSet::new();
    let mut cursors = pos.turns.iter().cloned().collect();
    let mut turns = Vec::new();
    let mut proposal = None;
    for _ in 0..count {
        let Some((meta, start)) = pos.locate(scope, &mut cursors).await? else {
            break;
        };
        let key = sessions::thread_id(&meta["id"])?;
        if !seen.insert(key.to_owned()) {
            return Err(CONFLICT);
        }
        budget.charge(projection::bytes(&meta)?, 0);
        let cursor = pos.within.take().map(|(_, item)| item);
        let batch = collect(scope, key, cursor, &mut budget, room, true).await?;
        if proposal.is_none() && meta["status"] == "completed" {
            proposal = batch.proposal;
        }
        room -= batch.items.len();
        if !batch.items.is_empty() {
            let mut row = projection::turn(&meta);
            if meta["status"] == "failed" {
                row["failureMessage"] = json!(sessions::failure(&meta));
            }
            row["items"] = Value::Array(batch.items);
            row["hasActivity"] = json!(batch.has_activity);
            turns.push(row);
        }
        if let Some(next) = batch.next {
            pos.turns = start;
            pos.within = Some((key.to_owned(), next));
            break;
        }
        if pos.turns.is_none() || !budget.more() || room == 0 {
            break;
        }
    }
    turns.reverse();
    overlay::transcript(scope, &mut turns, opening, CHAT_LIMIT)?;
    let prefetch = pos.prefetch(opening, &budget);
    let next = (pos.turns.is_some() || pos.within.is_some()).then(|| json!(pos).to_string());
    let mut view = json!({"prefetchOlder":prefetch});
    view["turns"] = Value::Array(turns);
    Ok((view, next, proposal))
}

pub(super) async fn activity(
    scope: &Scope<'_>,
    turn: &str,
    cursor: Option<String>,
    limit: usize,
) -> Api<(Vec<Value>, Option<String>)> {
    let mut batch = collect(scope, turn, cursor, &mut Budget::new(12), limit, false).await?;
    overlay::activity(scope, turn, &mut batch.items, limit)?;
    Ok((batch.items, batch.next))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_a_complete_opening_turn_with_budget_can_prefetch() {
        let mut pos = Position::default();
        let mut budget = Budget::new(24);
        assert!(!pos.prefetch(true, &budget));
        pos.turns = Some("earlier".into());
        assert!(pos.prefetch(true, &budget));
        assert!(!pos.prefetch(false, &budget));
        pos.within = Some(("latest".into(), "rest".into()));
        assert!(!pos.prefetch(true, &budget));
        pos.within = None;
        assert!(!pos.prefetch(true, &Budget::new(0)));
        budget.charge(HISTORY_BYTES, 0);
        assert!(!pos.prefetch(true, &budget));
    }

    #[test]
    fn one_large_indivisible_page_stops_later_reads() {
        let mut b = Budget::new(24);
        assert_eq!(b.batch, 4);
        b.charge(10, 1);
        assert_eq!(b.batch, 16);
        b.charge(1024 * 1024, 12);
        assert_eq!(b.batch, 3);
        b.charge(HISTORY_BYTES, 9);
        assert_eq!(b.batch, 1);
        assert!(!b.more());
        assert!(!Budget::new(0).more());
    }

    #[test]
    fn continuation_requires_a_native_position_and_advancing_turns() {
        for bad in [
            r#"{}"#,
            r#"{"within":["","x"]}"#,
            r#"{"within":["id",""]}"#,
            r#"{"turns":" "}"#,
            r#"{"turns":"x","foreign":true}"#,
        ] {
            assert!(Position::parse(Some(bad)).is_err());
        }
        assert!(Position::parse(Some(r#"{"turns":"a","within":["id","b"]}"#)).is_ok());
        assert!(metadata(&json!({"data":[],"nextCursor":"p"}), None).is_err());
        assert!(metadata(&json!({"data":[{"id":"t"}],"nextCursor":"p"}), Some("p")).is_err());
        assert!(metadata(&json!({"data":[{"id":"x"},{"id":"y"}]}), None).is_err());
        assert!(metadata(&json!({"data":[{"id":"x","items":[false]}]}), None).is_err());
    }
}
