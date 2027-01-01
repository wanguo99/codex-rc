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
    pub(crate) dismissed: Option<dismissals::Markers>,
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

struct Reply {
    id: String,
    display: String,
}

fn replies(item: &Value) -> Option<Vec<Reply>> {
    let parts = item["content"].as_array()?;
    let mut joined = String::new();
    let mut text = if let [part] = parts.as_slice() {
        if part["type"] != "text" {
            return None;
        }
        part["text"].as_str()?
    } else {
        for (i, part) in parts.iter().enumerate() {
            if i != 0 {
                joined.push('\n');
            }
            if part["type"] == "text" {
                joined.push_str(part["text"].as_str()?);
            } else {
                joined.push('[');
                joined.push_str(part["type"].as_str().unwrap_or("附件"));
                joined.push(']');
            }
        }
        joined.as_str()
    }
    .trim();
    if text.starts_with("# Context from my IDE setup:\n") {
        text = text.rsplit_once("\n## My request for Codex:\n")?.1.trim();
    }
    if text.len() > MAX_BYTES {
        return None;
    }
    let raw: Value = serde_json::from_str(text.strip_prefix(START)?.strip_suffix(END)?).ok()?;
    let rows = match raw {
        Value::Object(_) => vec![raw],
        Value::Array(rows) if (1..=16).contains(&rows.len()) => rows,
        _ => return None,
    };
    rows.into_iter()
        .map(|row| {
            let ids: Vec<Value> = serde_json::from_str(row["questionItemId"].as_str()?).ok()?;
            if ids.len() != 3 || ids[0] != "request_user_input_async" {
                return None;
            }
            Some(Reply {
                id: identity(ids[1].as_str()?, ids[2].as_u64()?),
                display: format!(
                    "> {}\n\n{}",
                    row["question"].as_str()?,
                    row["answer"].as_str()?
                ),
            })
        })
        .collect()
}

pub(crate) fn answer_preview(item: &Value) -> Option<String> {
    Some(
        replies(item)?
            .into_iter()
            .map(|row| row.display)
            .collect::<Vec<_>>()
            .join("\n\n"),
    )
}

impl Questions {
    pub(crate) fn restore(&mut self, markers: Option<dismissals::Markers>) {
        if let Some(set) = &markers {
            for group in &mut self.groups {
                group.cards.retain(|card| !set.contains(card));
            }
            self.groups.retain(|g| !g.cards.is_empty());
        }
        self.dismissed = markers;
    }
    pub(crate) fn item_keys<'a>(&'a self, item: &'a str) -> impl Iterator<Item = &'a str> {
        self.groups
            .iter()
            .filter(move |g| g.item == item)
            .flat_map(|g| g.cards.iter().map(|c| c.key.as_str()))
    }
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
            if let Some(rows) = replies(item) {
                for row in rows {
                    self.resolve(&row.id);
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
        group.cards.retain(|c| {
            !self.answered(c.question["id"].as_str().unwrap())
                && !self.dismissed.as_ref().is_some_and(|set| set.contains(c))
        });
        if let Some(i) = self.groups.iter().position(|g| g.item == group.item) {
            let old = self.groups.remove(i).unwrap();
            if !group.cards.is_empty() {
                // Previously visible questions keep their order. A changed,
                // previously dismissed prompt reappears after its siblings.
                group.cards.sort_by_key(|c| {
                    old.cards
                        .iter()
                        .position(|prior| prior.key == c.key)
                        .unwrap_or(usize::MAX)
                });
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
        // The UI can hold an answer through a pending approval on this
        // turn. The token grants no right to send while the prompt is blocked.
        let queueable = t.meta["canAcceptDirectInput"] == true
            && (t.meta["status"]["type"] == "idle"
                || (t.meta["status"]["type"] == "active" && t.active.is_some()))
            && t.pending
                .values()
                .any(|r| crate::interaction::child_approval(&r.method))
            && t.meta["status"]["activeFlags"]
                .as_array()
                .is_none_or(|flags| flags.iter().all(|f| f == "waitingOnApproval"));
        let mut v = json!({"key":self.key,"method":"agentMessage/asyncQuestion",
            "title":"Codex 提问（异步）","reason":"","options":[],"questions":[self.question],
            "blocking":false,"submitted":self.submitted,"responseDisabled":!ready,"contextVersion":null});
        if t.attached && !t.uncertain && !self.submitted {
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
            let binding = binding.to_string();
            v["dismissVersion"] = json!(app.store.keys.digest("async-dismiss", &binding));
            if (ready || queueable)
                && self.question["id"]
                    .as_str()
                    .is_some_and(|s| s.chars().count() <= 128)
            {
                v["contextVersion"] = json!(app.store.keys.digest("async-answer", &binding));
            }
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
    fn native_answers_are_atomic_and_survive_repeated_hydration() {
        let user = |s: &str| json!({"type":"userMessage","id":"u","clientId":"echo","content":[{"type":"text","text":s}]});
        let answer = json!({"questionItemId":"[\"request_user_input_async\", \"one\", 1]","question":"二","answer":"甲"});
        let mut wrong = answer.clone();
        wrong["questionItemId"] = json!("[\"request_user_input_async\",\"one\",true]");
        let raw = format!("{START}{answer}{END}");
        for text in [
            format!("quoted {raw}"),
            format!("{raw} extra"),
            format!("{START}[{answer},{wrong}]{END}"),
            format!("{START}{}{END}", json!(vec![answer.clone(); 17])),
        ] {
            assert!(answer_preview(&user(&text)).is_none());
        }
        let text = format!("# Context from my IDE setup:\nfile\n## My request for Codex:\n{raw}");
        let reply = user(&text);
        assert_eq!(answer_preview(&reply).as_deref(), Some("> 二\n\n甲"));
        let meta = json!({"id":"root","source":"cli","status":{"type":"idle"},"canAcceptDirectInput":true});
        let mut t = Thread::new(&meta);
        for _ in 0..2 {
            let snapshot = Snapshot {
                prior: vec![
                    json!({"id":"old","status":"completed","items":[prompt("one")]}),
                    json!({"id":"older","status":"completed","items":[prompt("stale")]}),
                ],
                head: json!({"id":"now","status":"completed","items":[reply]}),
                inline: true,
            };
            t.finish_attachment(&meta, Ok(Some(snapshot))).unwrap();
            let item = &t.cached_turn("now").unwrap()["items"][0];
            assert_eq!(item["text"], "> 二\n\n甲");
            assert_eq!(item["clientId"], "echo");
            assert_eq!(t.summary()["lastMessage"]["preview"], "> 二 甲");
            assert_eq!(t.summary()["pendingCount"], 2);
            assert!(t.questions.answered(&identity("one", 1)));
        }
        t.hydrate(None, true).unwrap();
        let key = t.questions.cards().next().unwrap().key.clone();
        t.questions.mark(&key, true);
        t.questions.observe("root", &prompt("one"), true);
        assert_eq!(t.summary()["pendingCount"], 2);
        assert_eq!(t.summary()["pendingKeys"].as_array().unwrap().len(), 1);
        assert!(t.questions.get(&key).unwrap().submitted);
    }

    #[test]
    fn answer_sizes_use_utf8_for_titles_and_characters_for_input() {
        let mut item = prompt("one");
        item["questions"][0]["title"] = json!(format!("a\r\n{}🌏", "界".repeat(169)));
        let mut q = Questions::default();
        q.observe("root", &item, true);
        let card = q.cards().next().unwrap().clone();
        let id = card.question["id"].as_str().unwrap();
        let text = card.reply(&json!({id:["好".repeat(8000)]})).unwrap();
        let row: Value =
            serde_json::from_str(text.strip_prefix(START).unwrap().strip_suffix(END).unwrap())
                .unwrap();
        assert_eq!(row[0]["question"], format!("a  {}", "界".repeat(169)));
        assert!(card.reply(&json!({id:["好".repeat(8001)]})).is_err());
        let escaped = "\n".repeat(7999) + "x";
        assert!(card.reply(&json!({id:[escaped]})).is_err());
        assert!(card.reply(&json!({id:["a"],"other":["b"]})).is_err());
        for n in 0..=2048 {
            q.resolve(&identity("seen", n));
        }
        assert_eq!(q.answered.len(), 2048);
        assert!(!q.answered(&identity("seen", 0)));
        assert!(q.answered(&identity("seen", 2048)));
    }

    #[test]
    fn dismissal_tracks_content_and_survives_group_growth() {
        let mut q = Questions::default();
        let mut group = prompt("item");
        q.observe("thread", &group, true);
        let key = q.cards().next().unwrap().key.clone();
        let mut markers = dismissals::Markers::new(b"fixture");
        markers.remember(markers.digest(q.get(&key).unwrap()));
        q.restore(Some(markers));
        assert!(q.answered.is_empty());
        group["questions"]
            .as_array_mut()
            .unwrap()
            .push(json!({"title":"more"}));
        q.observe("thread", &group, true);
        assert!(q.get(&key).is_none());
        assert_eq!(q.cards().count(), 3);
        group["questions"][0]["options"] = json!(["new"]);
        q.observe("thread", &group, true);
        assert!(q.get(&key).is_some());
        assert_eq!(q.cards().last().unwrap().key, key);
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
