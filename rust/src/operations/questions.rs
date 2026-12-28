//! A structured async answer is a single ordinary turn input. It never
//! resolves a blocking native server request.
use super::*;

impl Dispatch {
    pub(super) async fn dismiss_card(&self, key: &str, form: &Answer) -> Api<Outcome> {
        self.check_account().await?;
        self.validate().await?;
        let mut book = self.l.book()?;
        let t = book.attached_root(&self.thread).ok_or(STALE)?;
        let card = t.questions.get(key).ok_or(INTERACTION_CHANGED)?;
        if card.view(&self.app, &self.user, &self.l, t)["dismissVersion"] != form.context_version {
            return Err(INTERACTION_CHANGED);
        }
        self.mark(false)?;
        let t = book.threads.get_mut(&self.thread).ok_or(STALE)?;
        t.questions.dismiss(key);
        t.version += 1;
        book.changed();
        self.l.wake();
        Ok(Outcome::Complete)
    }

    fn verify_card(&self, t: &Thread, key: &str, version: &str) -> Api<()> {
        let card = t.questions.get(key).ok_or(STALE)?;
        if card.submitted || !t.can_input() {
            return Err(STALE);
        }
        if card.view(&self.app, &self.user, &self.l, t)["contextVersion"] != version {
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
