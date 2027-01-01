//! A pre-restart tab may request preferences before login/WSS restoration
//! publishes its connection. A GET can observe one attempt, never initiate one.
use super::*;
use tokio::sync::oneshot;

const WINDOW: Duration = Duration::from_secs(15);
const WAIT: Duration = Duration::from_millis(1500);
const TIMEOUT: Fault = Fault(
    StatusCode::CONFLICT,
    "HTTP_409",
    "运行环境仍在连接，请稍后重试。",
);

pub(super) struct Reads {
    until: Instant,
    state: Mutex<State>,
}

impl Default for Reads {
    fn default() -> Self {
        Self {
            until: Instant::now() + WINDOW,
            state: Mutex::default(),
        }
    }
}

#[derive(Default)]
struct State {
    active: HashMap<String, Arc<Verification>>,
    waiting: Vec<(String, oneshot::Sender<Arc<Verification>>)>,
}

struct Verification {
    owner: String,
    workspace: String,
    automatic: bool,
    epoch: String,
    done: CancellationToken,
}

pub(super) struct Guard<'a> {
    reads: &'a Reads,
    target: String,
    verification: Arc<Verification>,
}

impl Drop for Guard<'_> {
    fn drop(&mut self) {
        let mut state = self.reads.state.lock().unwrap_or_else(|e| e.into_inner());
        if state
            .active
            .get(&self.target)
            .is_some_and(|v| Arc::ptr_eq(v, &self.verification))
        {
            state.active.remove(&self.target);
        }
        self.verification.done.cancel();
    }
}

struct Reader<'a> {
    reads: &'a Reads,
    rx: oneshot::Receiver<Arc<Verification>>,
}

enum Observation<'a> {
    Published(String),
    Verifying(Arc<Verification>),
    Waiting(Reader<'a>),
}

impl Drop for Reader<'_> {
    fn drop(&mut self) {
        self.rx.close();
        self.reads
            .state
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .waiting
            .retain(|(_, tx)| !tx.is_closed());
    }
}

impl Reads {
    pub(super) fn observe(&self, attempt: &attempts::Pending) -> Guard<'_> {
        self.register(
            &attempt.target.id,
            Verification {
                owner: attempt.target.owner.clone(),
                workspace: attempt.target.workspace.clone(),
                automatic: matches!(attempt.mode, Mode::Login | Mode::Retry),
                epoch: attempt.slot.epoch.clone(),
                done: CancellationToken::new(),
            },
        )
    }

    fn register(&self, target: &str, verification: Verification) -> Guard<'_> {
        let verification = Arc::new(verification);
        let mut state = self.state.lock().unwrap_or_else(|e| e.into_inner());
        state.active.insert(target.to_owned(), verification.clone());
        for (_, tx) in state.waiting.extract_if(.., |(id, _)| id == target) {
            let _ = tx.send(verification.clone());
        }
        Guard {
            reads: self,
            target: target.to_owned(),
            verification,
        }
    }

    // Only requests waiting for an attempt to appear occupy these slots.
    // Once verification is in progress, readers observe its own completion.
    fn queue(&self, state: &mut State, target: &str, now: Instant) -> Api<Reader<'_>> {
        if now >= self.until
            || state.waiting.len() >= 32
            || state.waiting.iter().filter(|(id, _)| id == target).count() >= 4
        {
            return Err(OFFLINE);
        }
        let (tx, rx) = oneshot::channel();
        state.waiting.push((target.to_owned(), tx));
        Ok(Reader { reads: self, rx })
    }
}

pub(crate) async fn for_preferences(app: &App, user: &User, target: &str) -> Api<Arc<Live>> {
    let t = targets::get(app, user, target).await?;
    t.binding.check(&app.cfg, &user.id)?;
    let reads = &app.hub.startup;
    let observed = {
        // Check publication while holding the registration lock so a fast
        // verification cannot pass unnoticed between lookup and enqueue.
        let mut state = reads.state.lock().map_err(|_| INTERNAL)?;
        if let Some(l) = app.hub.raw(target)? {
            if Hub::matches_attempt(&l, &t) {
                return Ok(l);
            }
            // The durable operation may have changed while the first SQL
            // snapshot was being read. Revalidate only this published epoch.
            Observation::Published(l.epoch.clone())
        } else if let Some(current) = state.active.get(target) {
            Observation::Verifying(current.clone())
        } else {
            Observation::Waiting(reads.queue(&mut state, target, Instant::now())?)
        }
    };
    let wait = async {
        let entry = match observed {
            Observation::Published(epoch) => return Ok(epoch),
            Observation::Verifying(current) => current,
            Observation::Waiting(mut reader) => (&mut reader.rx).await.map_err(|_| OFFLINE)?,
        };
        if !entry.automatic || entry.owner != user.id || entry.workspace != user.workspace {
            return Err(OFFLINE);
        }
        entry.done.cancelled().await;
        Ok(entry.epoch.clone())
    };
    let epoch = tokio::select! {
        _ = app.draining.cancelled() => return Err(OFFLINE),
        result = timeout(WAIT, wait) => result.map_err(|_| TIMEOUT)??,
    };
    // Recheck the session, owner, endpoint, operation and exact epoch after
    // the wait. A failure or a replacement never restarts the wait.
    live(app, user, target, Some(&epoch)).await
}

#[cfg(test)]
mod tests {
    use super::*;

    fn reader<'a>(reads: &'a Reads, target: &str, now: Instant) -> Api<Reader<'a>> {
        let mut state = reads.state.lock().unwrap();
        reads.queue(&mut state, target, now)
    }

    #[test]
    fn cancellation_releases_the_target_and_service_limits() {
        let reads = Reads::default();
        let now = reads.until - Duration::from_nanos(1);
        let mut waiting: Vec<_> = (0..32)
            .map(|i| reader(&reads, &(i / 4).to_string(), now).unwrap())
            .collect();
        assert!(reader(&reads, "extra", now).is_err());
        waiting.pop();
        assert!(reader(&reads, "0", now).is_err());
        waiting.push(reader(&reads, "7", now).unwrap());
        drop(waiting);
        assert!(reads.state.lock().unwrap().waiting.is_empty());
        assert!(reader(&reads, "0", reads.until).is_err());
    }

    #[test]
    fn cancellation_or_replacement_cannot_retarget_a_reader() {
        let reads = Reads::default();
        let now = Instant::now();
        let mut first = reader(&reads, "one", now).unwrap();
        let mut other = reader(&reads, "other", now).unwrap();
        let register = |epoch: &str| {
            reads.register(
                "one",
                Verification {
                    owner: "owner".into(),
                    workspace: "workspace".into(),
                    automatic: true,
                    epoch: epoch.into(),
                    done: CancellationToken::new(),
                },
            )
        };
        let original = register("a");
        let replacement = register("b");
        drop(original);
        let observed = first.rx.try_recv().unwrap();
        assert_eq!(observed.epoch, "a");
        assert!(observed.done.is_cancelled());
        assert_eq!(reads.state.lock().unwrap().active["one"].epoch, "b");
        assert!(!replacement.verification.done.is_cancelled());
        drop(replacement);
        assert!(reads.state.lock().unwrap().active.is_empty());
        assert!(other.rx.try_recv().is_err());
    }
}
