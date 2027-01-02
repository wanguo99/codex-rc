//! A structured async answer is a single ordinary turn input. It never
//! resolves a blocking native server request.
use super::*;

impl Dispatch {
    pub(super) async fn dismiss_card(&self, key: &str, form: &Answer) -> Api<Outcome> {
        self.check_account().await?;
        // Acquire the local writer before the final version check. No native
        // call or book lock is held across the SQLite commit.
        let mut tx = if let Some(scope) = &self.l.scope {
            let mut db = self
                .app
                .store
                .personal
                .begin_with("BEGIN IMMEDIATE")
                .await?;
            let deleted: bool = sqlx::query_scalar(
                "SELECT EXISTS(SELECT 1 FROM thread_deletions WHERE target=? AND scope=? AND thread=?)",
            )
            .bind(&self.l.target.id)
            .bind(scope)
            .bind(&self.thread)
            .fetch_one(&mut *db)
            .await?;
            if deleted {
                return Err(STALE);
            }
            Some(db)
        } else {
            None
        };
        // Use the personal-before-central order shared with reading positions.
        // A revocation must precede the final check or follow the commit.
        let mut authority = self.app.store.db.begin_with("BEGIN IMMEDIATE").await?;
        self.verify(&mut authority).await?;
        let (instance, mut markers, marker) = {
            let book = self.l.book()?;
            if book.deleted.contains(&self.thread) {
                return Err(STALE);
            }
            let t = book.attached_root(&self.thread).ok_or(STALE)?;
            let card = t.questions.get(key).ok_or(INTERACTION_CHANGED)?;
            if card.view(&self.app, &self.user, &self.l, t)["dismissVersion"]
                != form.context_version
            {
                return Err(INTERACTION_CHANGED);
            }
            let set = t
                .questions
                .dismissed
                .clone()
                .unwrap_or_else(|| self.l.empty_markers(&self.thread));
            let marker = set.digest(card);
            self.mark(false)?;
            (t.instance, set, marker)
        };
        if let Some(db) = tx.as_mut() {
            self.l.save_marker(db, &self.thread, &marker).await?;
        }
        if let Some(tx) = tx {
            tx.commit().await?;
        }
        authority.rollback().await?;
        self.current()?;
        markers.remember(marker);
        let mut book = self.l.book()?;
        if self.l.scope.is_none() {
            book.remember_ephemeral(&self.thread, markers.clone());
        }
        if let Some(t) = book
            .threads
            .get_mut(&self.thread)
            .filter(|t| t.instance == instance)
        {
            // A concurrent edit can reuse this key with changed content.
            t.questions.restore(Some(markers));
            t.version += 1;
            book.changed();
            self.l.wake();
        }
        Ok(Outcome::Complete)
    }

    fn verify_card(&self, t: &Thread, key: &str, version: &str) -> Api<()> {
        let card = t.questions.get(key).ok_or(STALE)?;
        if card.submitted || !t.can_input() {
            return Err(STALE);
        }
        let view = card.view(&self.app, &self.user, &self.l, t);
        if view["responseDisabled"] != false {
            return Err(STALE);
        }
        if view["contextVersion"] != version {
            return Err(INTERACTION_CHANGED);
        }
        Ok(())
    }

    pub(super) async fn answer_card(self: &Arc<Self>, key: &str, form: &Answer) -> Api<Outcome> {
        let l = &self.l;
        let thread = &self.thread;
        let version = form.context_version.clone();
        let (instance, expected, question, text) = {
            let b = l.book()?;
            let t = b.attached_root(thread).ok_or(STALE)?;
            self.verify_card(t, key, &version)?;
            let card = t.questions.get(key).ok_or(STALE)?;
            let text = card.reply(&form.answers)?;
            (t.instance, t.active.clone(), card.question.clone(), text)
        };
        let meta = catalog::read(l, thread).await?;
        if meta["canAcceptDirectInput"] != true
            || !meta["status"]["activeFlags"]
                .as_array()
                .is_none_or(Vec::is_empty)
        {
            return Err(STALE);
        }
        let mut args = json!({"threadId":thread,"input":[{"type":"text","text":text}],"clientUserMessageId":self.op});
        let method = match (meta["status"]["type"].as_str(), &expected) {
            (Some("idle"), None) => "turn/start",
            (Some("active"), Some(turn)) => {
                args["expectedTurnId"] = json!(turn);
                "turn/steer"
            }
            _ => return Err(STALE),
        };
        let public = key.to_owned();
        let guard = self.guard(move |dispatch| {
            let mut b = dispatch.l.book()?;
            let t = b.attached_root(&dispatch.thread).ok_or(STALE)?;
            dispatch.verify_card(t, &public, &version)?;
            dispatch.mark(false)?;
            let t = b.threads.get_mut(&dispatch.thread).unwrap();
            t.questions.mark(&public, true);
            let _ = dispatch.input_instance.set(t.instance);
            t.dispatching = true;
            t.version += 1;
            b.changed();
            dispatch.l.wake();
            Ok(())
        });
        let (result, reason) =
            crate::reads::observe(l.rpc.guarded(method, args, Some(guard))).await;
        if !self.sent.load(Ordering::Acquire) {
            return Err(result.err().unwrap_or(STALE));
        }
        let mut book = l.book()?;
        let t = book
            .threads
            .get_mut(thread)
            .filter(|t| t.instance == instance)
            .ok_or(STALE)?;
        let id = question["id"].as_str().ok_or(STALE)?;
        if !t.questions.answered(id)
            && !t
                .questions
                .get(key)
                .is_some_and(|c| c.submitted && c.question == question)
        {
            t.dispatching = false;
            return Err(STALE);
        }
        // Only an explicit rejection releases this card. The dispatched
        // receipt still requires review before a new attempt.
        if matches!(result, Err(rpc::NATIVE))
            && matches!(
                reason,
                Some(crate::reads::Reason::Rpc(_) | crate::reads::Reason::ItemsUnavailable)
            )
        {
            t.questions.mark(key, false);
            t.version += 1;
        }
        accept_message(t, expected.as_deref(), result)?;
        t.questions.resolve(id);
        book.changed();
        l.wake();
        Ok(Outcome::Complete)
    }
}
