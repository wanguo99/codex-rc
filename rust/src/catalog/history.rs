//! A historical lookup is only proof for one read. It never adds a Thread to
//! the live book and cannot grant permission to attach, send or approve.
use super::*;
mod overlay;
mod pages;
pub(crate) mod projection;
mod warm;
pub(super) use warm::latest;

const HISTORY_BYTES: usize = 2 * 1024 * 1024;
/// Chat, activity, message clocks and search use the same native byte budget.
/// A metadata page consumes bytes but never changes the item density estimate.
pub(super) struct Budget {
    remaining: usize,
    pub(super) batch: usize,
    calls: usize,
}
impl Budget {
    pub(super) fn new(calls: usize) -> Self {
        Self {
            remaining: HISTORY_BYTES,
            batch: 4,
            calls,
        }
    }
    pub(super) fn more(&self) -> bool {
        self.calls != 0 && self.remaining != 0
    }
    pub(super) fn begin(&mut self) -> Api<()> {
        self.calls = self.calls.checked_sub(1).ok_or(NATIVE)?;
        Ok(())
    }
    pub(super) fn charge(&mut self, bytes: usize, entries: usize) {
        self.remaining = self.remaining.saturating_sub(bytes);
        if entries > 0 {
            self.batch = (self.remaining.min(256 * 1024) * entries / bytes.max(1)).clamp(1, 16);
        }
    }
}

pub(crate) enum Purpose {
    Transcript,
    Bookmark,
}

pub(crate) struct Scope<'a> {
    entry: &'a Live,
    id: &'a str,
    pub(crate) removals: u64,
    pub(crate) indexed: bool,
    pub(crate) attached: Option<uuid::Uuid>,
    attempt: Option<uuid::Uuid>,
}

impl Scope<'_> {
    pub(crate) fn empty(&self) -> Api<bool> {
        self.check()?;
        let book = self.entry.book()?;
        Ok(self.attached.is_some_and(|instance| {
            book.threads
                .get(self.id)
                .is_some_and(|t| t.instance == instance && t.empty_history())
        }))
    }

    pub(crate) fn check(&self) -> Api<()> {
        let book = self.entry.book()?;
        self.check_book(&book)
    }

    fn check_book(&self, book: &sessions::Book) -> Api<()> {
        if !self.entry.usable()
            || book.removed_after(self.id, self.removals)
            || self.attempt.is_some_and(|attempt| {
                !book
                    .threads
                    .get(self.id)
                    .is_some_and(|t| t.owns_attachment(attempt))
            })
            || self.attached.is_some_and(|instance| {
                !book
                    .attached_root(self.id)
                    .is_some_and(|thread| thread.instance == instance)
            })
        {
            return Err(STALE);
        }
        Ok(())
    }
}

fn saved(id: &str, purpose: Purpose, archived: bool) -> Value {
    let mut params = listing(
        match purpose {
            Purpose::Transcript => 40,
            Purpose::Bookmark => 1,
        },
        None,
    );
    params["archived"] = json!(archived);
    params["useStateDbOnly"] = json!(true);
    params["includedThreadIds"] = json!([id]);
    params
}

pub(crate) async fn authorize<'a>(
    entry: &'a Live,
    id: &'a str,
    purpose: Purpose,
    archived: bool,
) -> Api<Scope<'a>> {
    Ok(authorized_row(entry, id, purpose, archived).await?.0)
}

pub(crate) async fn authorized_row<'a>(
    entry: &'a Live,
    id: &'a str,
    purpose: Purpose,
    archived: bool,
) -> Api<(Scope<'a>, Option<Value>)> {
    entry.thread_scope.require(id)?;
    let indexed = |row: &Value| row["recencyAt"].as_f64().is_some_and(|at| at > 0.0);
    let mut scope = {
        let book = entry.book()?;
        Scope {
            entry,
            id,
            removals: book.removals,
            attempt: None,
            indexed: book.threads.get(id).is_some_and(|t| indexed(&t.meta)),
            attached: book
                .attached_root(id)
                .filter(|_| !archived)
                .map(|t| t.instance),
        }
    };
    match purpose {
        Purpose::Bookmark => entry.private_identity(true).await?,
        Purpose::Transcript => entry.identity().await?,
    }
    scope.check()?;
    if scope.attached.is_none() {
        let reply = entry
            .rpc
            .call("thread/list", saved(id, purpose, archived))
            .await?;
        // A removal observed before this older response invalidates even
        // a positive state-database match.
        scope.check()?;
        let (rows, _) = catalog_page(&reply)?;
        match rows {
            [row] if row["id"] == id && allowed(row, archived) => {
                scope.indexed = indexed(row);
                return Ok((scope, Some(row.clone())));
            }
            [] | [_] => return Err(MISSING),
            _ => return Err(NATIVE),
        }
    }
    Ok((scope, None))
}

fn allowed(row: &Value, archived: bool) -> bool {
    row.get("archived")
        .is_none_or(|flag| flag.as_bool() == Some(archived))
        && row["parentThreadId"].is_null()
        && row["attachedToThreadId"].is_null()
        && row["source"].get("subAgent").is_none()
        && row["ephemeral"] != true
}

#[derive(Deserialize)]
pub(super) struct ChildQuery {
    epoch: String,
    cursor: Option<String>,
}

pub(super) async fn child(
    State(app): State<App>,
    user: User,
    Path((target, id, child)): Path<(String, String, String)>,
    q: Result<Query<ChildQuery>, axum::extract::rejection::QueryRejection>,
) -> ReadResponse {
    let q = q.map_err(|_| crate::web::INVALID_BODY)?.0;
    if !(1..=128).contains(&q.epoch.chars().count())
        || q.cursor.as_ref().is_some_and(|s| s.chars().count() > 4200)
    {
        return Err(crate::web::INVALID_BODY.into());
    }
    let l = live(&app, &user, &target, Some(&q.epoch)).await?;
    reads::run(&app, &user, &l, Kind::Child, async {
        l.thread_scope.require(&child)?;
        let purpose = json!(["child", id, child]);
        let pos = crate::tokens::history_read(&app, &user, &l, &purpose, q.cursor.as_deref())?;
        let root = authorize(&l, &id, Purpose::Transcript, false).await?;
        if root.attached.is_none() || id == child {
            return Err(MISSING);
        }
        let access = Scope {
            entry: &l,
            id: &child,
            removals: root.removals,
            attached: None,
            indexed: false,
            attempt: None,
        };
        let descendants = children::list(&l, &id).await?;
        root.check()?;
        if !descendants["items"]
            .as_array()
            .is_some_and(|rows| rows.iter().any(|row| row["id"] == child))
        {
            return Err(MISSING);
        }
        access.check()?;
        let (mut view, next, _) =
            pages::transcript(&access, pages::Position::parse(pos.as_deref())?).await?;
        root.check()?;
        access.check()?;
        view["nextCursor"] = json!(crate::tokens::history_issue(
            &app, &user, &l, &purpose, next, 0
        )?);
        view["targetId"] = json!(target);
        view["threadId"] = json!(child);
        view["epoch"] = json!(l.epoch);
        projection::check_page(&view)?;
        Ok(Json(view))
    })
    .await
}

pub(super) async fn transcript(
    State(app): State<App>,
    user: User,
    Path((target, id)): Path<(String, String)>,
    Query(query): Query<ReadQuery>,
) -> ReadResponse {
    let l = live(&app, &user, &target, None).await?;
    l.thread_scope.require(&id)?;
    reads::run(&app, &user, &l, Kind::Transcript, async {
        let archived = query.archived.unwrap_or_default();
        let purpose = json!(["transcript", id, archived]);
        let position =
            crate::tokens::history_read(&app, &user, &l, &purpose, query.cursor.as_deref())?;
        let pos = pages::Position::parse(position.as_deref())?;
        let access = authorize(&l, &id, Purpose::Transcript, archived).await?;
        l.recheck(&app, &user).await?;
        access.check()?;

        // Only in-flight native work is shared. The read proof in the task
        // and each HTTP waiter's own proof must still hold when it completes.
        let Scope {
            removals,
            attached,
            indexed,
            ..
        } = access;
        // A preference write can change the projection without changing
        // native membership. Capture the two revisions in one critical section.
        let (revision, preferences) = {
            let book = l.book()?;
            (book.revision, book.preferences)
        };
        let key = reads::PageKey::Transcript {
            preferences,
            thread: id.clone(),
            position: position.clone(),
            archived,
            attached,
        };
        let entry = l.clone();
        let thread = id.clone();
        let (mut view, next, candidate) = l
            .pages
            .read(l.revision(), revision, key, async move {
                let reader = Scope {
                    entry: &entry,
                    attempt: None,
                    id: &thread,
                    removals,
                    attached,
                    indexed,
                };
                let page = pages::transcript(&reader, pos).await?;
                reader.check()?;
                Ok(page)
            })
            .await?;
        access.check()?;
        view["nextCursor"] = json!(crate::tokens::history_issue(
            &app,
            &user,
            &l,
            &purpose,
            next.clone(),
            0
        )?);
        view["targetId"] = json!(target);
        view["threadId"] = json!(id);
        view["epoch"] = json!(l.epoch);
        // Measure the actual HTTP payload, including the newly scoped
        // continuation and the caller-specific target and epoch fields.
        projection::check_page(&view)?;
        // Shared reads may finish after an account or attachment changed.
        // Only a still-authorized waiter can publish this page's candidate.
        if let Some(instance) = attached {
            l.recheck(&app, &user).await?;
            let mut book = l.book()?;
            access.check_book(&book)?;
            let t = book
                .threads
                .get_mut(&id)
                .filter(|t| t.instance == instance)
                .ok_or(STALE)?;
            if t.restore_proposal(position.as_deref(), next.as_deref(), candidate) {
                book.changed();
                drop(book);
                l.wake();
            }
        }
        Ok(Json(view))
    })
    .await
}

#[derive(Deserialize)]
pub(super) struct ActivityQuery {
    cursor: Option<String>,
    limit: Option<usize>,
    archived: Option<String>,
}

pub(super) async fn activity(
    State(app): State<App>,
    user: User,
    Path((target, id, turn)): Path<(String, String, String)>,
    Query(query): Query<ActivityQuery>,
) -> ReadResponse {
    let limit = query.limit.unwrap_or(30);
    if !(1..=50).contains(&limit) {
        return Err(BAD.into());
    }
    let l = live(&app, &user, &target, None).await?;
    l.thread_scope.require(&id)?;
    reads::run(&app, &user, &l, Kind::Native, async {
        let archived = super::detail::flag(query.archived.as_ref())?;
        let purpose = json!(["activity", id, turn, archived]);
        let (walk, cursor) =
            crate::tokens::Walk::activity(&app, &user, &l, &purpose, query.cursor.as_deref())?;
        let access = authorize(&l, &id, Purpose::Transcript, archived).await?;
        l.recheck(&app, &user).await?;
        let (items, next) = pages::activity(&access, &turn, cursor, limit).await?;
        access.check()?;
        // A repeated successor across HTTP pages lets either Web client
        // reject this page and retry the original position explicitly.
        let cursor = walk.successor(next)?;
        let view = json!({"items":items,"nextCursor":cursor});
        projection::check_page(&view)?;
        Ok(Json(view))
    })
    .await
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn lookups_are_private_and_never_include_history_bodies() {
        for (purpose, limit) in [(Purpose::Transcript, 40), (Purpose::Bookmark, 1)] {
            let req = saved("opaque", purpose, false);
            assert_eq!(req["limit"], limit);
            assert_eq!(req["currentAccountOnly"], true);
            assert_eq!(req["useStateDbOnly"], true);
            assert_eq!(req["includedThreadIds"], json!(["opaque"]));
            assert_eq!(req["archived"], false);
        }
    }

    #[test]
    fn archive_authority_is_distinct_and_only_includes_roots() {
        let req = saved("opaque", Purpose::Bookmark, true);
        assert_eq!(req["archived"], true);
        assert_eq!(req["useStateDbOnly"], true);
        assert!(allowed(&json!({"id":"r","archived":true}), true));
        assert!(!allowed(&json!({"id":"r","archived":true}), false));
        assert!(!allowed(&json!({"id":"r","archived":false}), true));
        for child in [
            json!({"parentThreadId":"p"}),
            json!({"attachedToThreadId":"p"}),
            json!({"ephemeral":true}),
            json!({"source":{"subAgent":{}}}),
        ] {
            assert!(!allowed(&child, true));
            assert!(!allowed(&child, false));
        }
    }

    #[test]
    fn pending_or_not_loaded_is_not_an_attached_read() {
        let mut t = Thread::new(&json!({"id":"opaque","status":{"type":"idle"},"source":"cli"}));
        assert!(!t.attached_as("opaque"));
        t.attached = true;
        assert!(t.attached_as("opaque"));
        t.meta["status"]["type"] = json!("notLoaded");
        assert!(!t.attached_as("opaque"));
    }
}
