//! Structured, non-blocking agent messages are independent of RPC approvals.
use super::*;
use ring::digest;
use uuid::Uuid;

const MAX_BYTES: usize = 64 * 1024;
const START: &str = "<send_user_message_question_reply>";
const END: &str = "</send_user_message_question_reply>";

#[derive(Default)]
pub(crate) struct Questions {
    groups: VecDeque<Group>,
    answered: VecDeque<String>,
}
struct Group {
    item: String,
    cards: Vec<Card>,
}
#[derive(Clone)]
pub(crate) struct Card {
    pub key: String,
    pub question: Value,
    pub submitted: bool,
}

// UUIDv5 uses the same public name and URL namespace as the native UI adapter.
// This stable display key is never used as authorization.
fn card_key(thread: &str, id: &str) -> String {
    let name = format!("[{}, {}]", json!(thread), json!(id));
    let mut hash = digest::Context::new(&digest::SHA1_FOR_LEGACY_USE_ONLY);
    hash.update(Uuid::NAMESPACE_URL.as_bytes());
    hash.update(name.as_bytes());
    let mut bytes = [0; 16];
    bytes.copy_from_slice(&hash.finish().as_ref()[..16]);
    uuid::Builder::from_sha1_bytes(bytes)
        .into_uuid()
        .to_string()
}

fn identity(item: &str, position: u64) -> String {
    json!(["request_user_input_async", item, position]).to_string()
}

fn parse(thread: &str, item: &Value) -> Option<Group> {
    let id = item["id"]
        .as_str()
        .filter(|id| !id.is_empty() && id.len() <= 512)?;
    let questions = item["questions"]
        .as_array()
        .filter(|q| (1..=16).contains(&q.len()))?;
    let mut cards = Vec::new();
    let mut size = 2usize;
    for (index, raw) in questions.iter().enumerate() {
        let title = raw["title"]
            .as_str()
            .filter(|t| !t.trim().is_empty() && t.len() <= MAX_BYTES)?;
        let labels = match &raw["options"] {
            Value::Null => &[][..],
            Value::Array(labels) => labels.as_slice(),
            _ => return None,
        };
        let mut options = Vec::new();
        for label in labels {
            let label = label
                .as_str()
                .filter(|l| !l.trim().is_empty() && l.len() <= MAX_BYTES)?;
            if options.len() >= MAX_BYTES / 32 {
                return None;
            }
            options.push(json!({"label":label,"description":""}));
        }
        let ident = identity(id, index as u64);
        if ident.len() > 512 {
            return None;
        }
        let header = if questions.len() == 1 {
            "问题 1".into()
        } else {
            format!("问题 {}/{}", index + 1, questions.len())
        };
        let question =
            json!({"id":ident,"header":header,"question":title,"isOther":true,"options":options});
        // Include the reference encoder's spaces after commas and colons.
        size += question.to_string().len()
            + 9
            + 3 * options.len()
            + options.len().saturating_sub(1)
            + 2 * usize::from(index > 0);
        if size > MAX_BYTES {
            return None;
        }
        cards.push(Card {
            key: card_key(thread, &ident),
            question,
            submitted: false,
        });
    }
    Some(Group {
        item: id.into(),
        cards,
    })
}

fn replies(item: &Value) -> Option<Vec<String>> {
    let mut text = String::new();
    for (i, part) in item["content"].as_array()?.iter().enumerate() {
        if part["type"] != "text" {
            return None;
        }
        if i != 0 {
            text.push('\n');
        }
        text.push_str(part["text"].as_str()?);
    }
    let mut text = text.trim();
    if text.starts_with("# Context from my IDE setup:\n") {
        text = text.rsplit_once("\n## My request for Codex:\n")?.1.trim();
    }
    if text.len() > MAX_BYTES {
        return None;
    }
    let raw: Value = serde_json::from_str(text.strip_prefix(START)?.strip_suffix(END)?).ok()?;
    let rows = match raw {
        Value::Object(_) => vec![raw],
        Value::Array(rows) if rows.len() <= 16 => rows,
        _ => return None,
    };
    rows.into_iter()
        .map(|row| {
            row["answer"].as_str()?;
            row["question"].as_str()?;
            let ids: Vec<Value> = serde_json::from_str(row["questionItemId"].as_str()?).ok()?;
            if ids.len() != 3 || ids[0] != "request_user_input_async" {
                return None;
            }
            Some(identity(ids[1].as_str()?, ids[2].as_u64()?))
        })
        .collect()
}

impl Questions {
    pub(crate) fn cards(&self) -> impl Iterator<Item = &Card> {
        self.groups.iter().rev().flat_map(|g| &g.cards)
    }
    pub(crate) fn get(&self, key: &str) -> Option<&Card> {
        self.cards().find(|c| c.key == key)
    }
    pub(crate) fn is_empty(&self) -> bool {
        self.groups.is_empty()
    }
    pub(crate) fn mark(&mut self, key: &str, submitted: bool) {
        if let Some(c) = self
            .groups
            .iter_mut()
            .flat_map(|g| &mut g.cards)
            .find(|c| c.key == key)
        {
            c.submitted = submitted;
        }
    }
    pub(crate) fn answered(&self, id: &str) -> bool {
        self.answered.iter().any(|s| s == id)
    }
    pub(crate) fn resolve(&mut self, id: &str) {
        if !self.answered(id) {
            if self.answered.len() >= 2048 {
                self.answered.pop_front();
            }
            self.answered.push_back(id.into());
        }
        for group in &mut self.groups {
            group.cards.retain(|c| c.question["id"] != id);
        }
        self.groups.retain(|g| !g.cards.is_empty());
    }
    pub(super) fn observe(&mut self, thread: &str, item: &Value, discover: bool) {
        self.observe_ordered(thread, item, discover, false);
    }
    pub(super) fn observe_ordered(
        &mut self,
        thread: &str,
        item: &Value,
        discover: bool,
        reorder: bool,
    ) {
        if item["type"] == "userMessage" {
            if let Some(ids) = replies(item) {
                for id in ids {
                    self.resolve(&id);
                }
            }
            return;
        }
        if !discover || item["type"] != "agentMessage" || item["delivery"] != "async" {
            return;
        }
        let Some(mut group) = parse(thread, item) else {
            return;
        };
        group
            .cards
            .retain(|c| !self.answered(c.question["id"].as_str().unwrap()));
        if let Some(i) = self.groups.iter().position(|g| g.item == group.item) {
            let old = self.groups.remove(i).unwrap();
            if !group.cards.is_empty() {
                for c in &mut group.cards {
                    c.submitted = old
                        .cards
                        .iter()
                        .any(|prior| prior.key == c.key && prior.submitted);
                }
                if reorder {
                    self.groups.push_back(group);
                } else {
                    self.groups.insert(i, group);
                }
            }
        } else if !group.cards.is_empty() {
            if self.groups.len() == 16 {
                self.groups.pop_front();
            }
            self.groups.push_back(group);
        }
    }
}

impl Card {
    pub(crate) fn reply(&self, answers: &Value) -> Api<String> {
        let id = self.question["id"].as_str().ok_or(NATIVE)?;
        let fail = crate::web::STALE;
        if answers.as_object().is_none_or(|a| a.len() != 1) {
            return Err(fail);
        }
        let [value] = answers[id].as_array().ok_or(fail)?.as_slice() else {
            return Err(fail);
        };
        let answer = value
            .as_str()
            .filter(|s| !s.trim().is_empty() && s.chars().count() <= 8000)
            .ok_or(fail)?;
        let title = self.question["question"].as_str().ok_or(fail)?;
        let title = title[..title.floor_char_boundary(512)].replace(['\r', '\n'], " ");
        let data = json!([{"answer":answer,"question":title,"questionItemId":id}]);
        let text = format!("{START}\n{data}\n{END}");
        if text.chars().count() > 16000 {
            return Err(fail);
        }
        Ok(text)
    }
    pub(crate) fn view(
        &self,
        app: &crate::web::App,
        user: &crate::auth::User,
        l: &crate::connections::Live,
        t: &Thread,
    ) -> Value {
        let ready = t.can_input()
            && t.pending.is_empty()
            && t.waiting_children.is_empty()
            && t.meta["status"]["activeFlags"]
                .as_array()
                .is_none_or(Vec::is_empty);
        let mut v = json!({"key":self.key,"method":"agentMessage/asyncQuestion",
            "title":"Codex 提问（异步）","reason":"","options":[],"questions":[self.question],
            "blocking":false,"submitted":self.submitted,"responseDisabled":!ready,"contextVersion":null});
        if ready
            && !self.submitted
            && self.question["id"]
                .as_str()
                .is_some_and(|s| s.chars().count() <= 128)
        {
            let binding = json!([
                user.workspace,
                user.id,
                user.device,
                l.target.id,
                l.revision(),
                l.operation_scope,
                l.epoch,
                t.instance,
                t.active,
                self.key,
                self.question
            ]);
            v["contextVersion"] =
                json!(app.store.keys.digest("async-answer", &binding.to_string()));
        }
        v
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn prompt(id: &str) -> Value {
        json!({"id":id,"type":"agentMessage","delivery":"async","questions":[{"title":"a"},{"title":"b","options":["yes","no"]},{"title":"c"}]})
    }
    #[test]
    fn structured_only_and_no_partial_group() {
        let mut q = Questions::default();
        let mut bad = prompt("bad");
        bad["questions"][2]["options"] = json!([" "]);
        q.observe("root", &bad, true);
        q.observe(
            "root",
            &json!({"id":"x","type":"agentMessage","text":"?","questions":[{"title":"?"}]}),
            true,
        );
        q.observe("root", &prompt("partial"), false);
        assert!(q.is_empty());
        let mut huge = prompt("large");
        huge["questions"][1]["title"] = json!("界".repeat(22000));
        q.observe("root", &huge, true);
        assert!(q.is_empty());
        q.observe("root", &prompt("one"), true);
        let first = q.cards().next().unwrap().clone();
        let key = first.question["id"].as_str().unwrap();
        let text = first.reply(&json!({key:["🌏"]})).unwrap();
        assert!(first.reply(&json!({key:[" "]})).is_err());
        let user = |s: &str| json!({"type":"userMessage","content":[{"type":"text","text":s}]});
        q.observe("root", &user(&format!("quote {text}")), true);
        assert_eq!(q.cards().count(), 3);
        q.observe("root", &user(&text), false);
        q.observe("root", &prompt("one"), true);
        assert!(q.get(&first.key).is_none());
        assert_eq!(q.cards().count(), 2);
    }

    #[test]
    fn snapshot_joins_missed_groups_without_reordering_live_edits() {
        let mut q = Questions::default();
        q.observe("root", &prompt("latest"), true);
        for id in ["first", "latest", "new"] {
            q.observe_ordered("root", &prompt(id), true, true);
        }
        let mut changed = prompt("first");
        changed["questions"][0]["title"] = json!("different");
        q.observe("root", &changed, true);
        assert_eq!(
            q.groups.iter().map(|g| g.item.as_str()).collect::<Vec<_>>(),
            ["first", "latest", "new"]
        );
    }
    #[test]
    fn evicts_only_whole_groups() {
        let mut q = Questions::default();
        for i in 0..17 {
            q.observe("root", &prompt(&i.to_string()), true);
        }
        assert_eq!(q.cards().count(), 48);
        assert_eq!(q.groups.front().unwrap().item, "1");
        assert_eq!(q.cards().next().unwrap().question["header"], "问题 1/3");
    }
}
