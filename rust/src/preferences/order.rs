//! Atomic ordering of one visible pin tier across account-scoped targets.
use super::*;
use std::{collections::BTreeSet, sync::Arc};

const fn conflict(detail: &'static str) -> Fault {
    Fault(StatusCode::CONFLICT, "HTTP_409", detail)
}
const SCOPE_CHANGED: Fault = Fault(STALE.0, STALE.1, "账户作用域已变化。");
fn account_error(error: Fault) -> Fault {
    if error.1 == crate::rpc::ACCOUNT.1 {
        SCOPE_CHANGED
    } else {
        error
    }
}
const RESTRICTED: Fault = conflict("受限会话范围内不覆盖账户共享偏好。");
const CAPACITY: Fault = conflict("已超出会话手动排序上限。");

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(super) struct Order {
    pinned: bool,
    targets: Vec<Item>,
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Item {
    target_id: String,
    connection_epoch: String,
    scope: String,
    revision: i64,
    positions: HashMap<String, usize>,
}
struct Checked<'a> {
    item: &'a Item,
    live: Arc<Live>,
    before: u64,
    ids: HashSet<String>,
}
impl Order {
    fn validate(&self) -> Api<()> {
        let mut targets = HashSet::new();
        let mut positions = BTreeSet::new();
        if !(1..=128).contains(&self.targets.len()) {
            return Err(BAD);
        }
        let valid = |s: &str| (1..=128).contains(&s.chars().count());
        for t in &self.targets {
            if !valid(&t.target_id)
                || !targets.insert(&t.target_id)
                || !valid(&t.connection_epoch)
                || t.revision < 0
                || t.scope.len() != 64
                || !t
                    .scope
                    .bytes()
                    .all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
                || t.positions.is_empty()
                || t.positions
                    .iter()
                    .any(|(id, n)| !valid(id) || *n >= 2000 || !positions.insert(*n))
            {
                return Err(BAD);
            }
        }
        if positions.len() < 2 || !positions.iter().copied().eq(0..positions.len()) {
            return Err(BAD);
        }
        Ok(())
    }
}
struct Record {
    data: Prefs,
    ranks: HashMap<String, i64>,
}
impl Checked<'_> {
    fn check_before_commit(&self) -> Api<()> {
        self.check()?;
        if !self.live.latest_private_scope_matches() {
            return Err(SCOPE_CHANGED);
        }
        Ok(())
    }

    fn check(&self) -> Api<()> {
        if self.live.thread_scope.restricted() {
            return Err(RESTRICTED);
        }
        if self.live.scope.as_ref() != Some(&self.item.scope) {
            return Err(SCOPE_CHANGED);
        }
        check_refs(&self.live, &self.ids, self.before)
    }
    async fn read(&self, db: &mut SqliteConnection, user: &User, pinned: bool) -> Api<Record> {
        let v = preferences(db, user, &self.live).await?;
        if v["revision"] != self.item.revision {
            return Err(conflict("其他设备已更新偏好，请刷新后重试。"));
        }
        let data: Prefs = serde_json::from_value(v["data"].clone()).map_err(|_| INTERNAL)?;
        let ranks: HashMap<String, i64> = v
            .get("manualRanks")
            .cloned()
            .map(serde_json::from_value)
            .transpose()
            .map_err(|_| INTERNAL)?
            .unwrap_or_default();
        if self.ids.iter().any(|id| data.pins.contains(id) != pinned) {
            return Err(conflict("会话置顶状态已变化，请刷新。"));
        }
        if ranks.keys().chain(&self.ids).collect::<HashSet<_>>().len() > 2000
            || data
                .manual_order
                .iter()
                .chain(&self.ids)
                .collect::<HashSet<_>>()
                .len()
                > 2000
        {
            return Err(CAPACITY);
        }
        Ok(Record { data, ranks })
    }
    async fn verify(&self, app: &App, user: &User, pinned: bool) -> Api<()> {
        let _slot = app
            .reads
            .preference_slot(user, &self.item.target_id)
            .await?;
        let l = &self.live;
        l.recheck(app, user).await?;
        self.check()?;
        l.private_identity(false).await.map_err(account_error)?;
        l.recheck(app, user).await?;
        self.check()?;
        self.read(&mut *app.store.db.acquire().await?, user, pinned)
            .await?;
        let mut ids: Vec<_> = {
            let book = l.book()?;
            self.ids
                .iter()
                .filter(|id| !book.attached_root(id).is_some_and(|t| t.created_here))
                .map(String::as_str)
                .collect()
        };
        ids.sort_unstable();
        for batch in ids.chunks(100) {
            self.check()?;
            let mut p = catalog::listing(100, None);
            p["useStateDbOnly"] = json!(true);
            p["includedThreadIds"] = json!(batch);
            let reply = l.rpc.call("thread/list", p).await?;
            self.check()?;
            l.recheck(app, user).await?;
            let rows = catalog::catalog_page(&reply)?.0;
            if batch.iter().any(|id| {
                !rows
                    .iter()
                    .any(|r| r["id"] == *id && crate::sessions::root(r))
            }) {
                return Err(conflict("部分会话不在当前账户的授权目录中。"));
            }
        }
        Ok(())
    }
}
fn assign(record: &mut Record, item: &Item, slots: &[i64]) {
    for (id, index) in &item.positions {
        record.ranks.insert(id.clone(), slots[*index]);
    }
    let mut ids: Vec<_> = item.positions.keys().cloned().collect();
    ids.sort_by_key(|k| item.positions[k]);
    let mut ordered = ids.into_iter();
    let mut seen = HashSet::new();
    record
        .data
        .manual_order
        .retain(|id| seen.insert(id.clone()));
    for old in &mut record.data.manual_order {
        if item.positions.contains_key(old) {
            *old = ordered.next().expect("distinct selected slot");
        }
    }
    record.data.manual_order.extend(ordered);
}
async fn stage(
    app: &App,
    user: &User,
    pinned: bool,
    checks: &[Checked<'_>],
) -> Api<Option<PendingWrite>> {
    // Checking the second target can yield while another request observes
    // a different or unverifiable identity on the first connection.
    for c in checks {
        c.check_before_commit()?;
    }
    let mut db = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    let mut records = Vec::new();
    let mut slots = BTreeSet::new();
    let mut count = 0;
    for c in checks {
        c.check()?;
        let item = c.item;
        let target = targets::lookup(&mut db, user, &item.target_id).await?;
        target.binding.check(&app.cfg, &user.id)?;
        if !app
            .hub
            .current(&target)?
            .is_some_and(|l| Arc::ptr_eq(&l, &c.live))
        {
            return Err(STALE);
        }
        let r = c.read(&mut db, user, pinned).await?;
        slots.extend(c.ids.iter().filter_map(|id| r.ranks.get(id).copied()));
        count += c.ids.len();
        records.push(r);
    }
    let groups: Vec<_> = checks
        .iter()
        .map(|c| (c.item.target_id.as_str(), c.item.scope.as_str(), &c.ids))
        .collect();
    if !deletion_check(app, &groups).await? {
        db.rollback().await?;
        return Ok(None);
    }
    let mut slots: Vec<_> = slots.into_iter().collect();
    if slots.len() < count {
        let max:i64=sqlx::query_scalar("SELECT COALESCE(MAX(r.value),-1) FROM central_preferences p, json_each(CASE WHEN json_valid(p.data) THEN p.data ELSE '{}' END,'$.manualRanks') r WHERE p.workspace_id=? AND p.user_id=? AND r.type='integer'")
         .bind(&user.workspace).bind(&user.id).fetch_one(&mut *db).await?;
        let end = max
            .checked_add((count - slots.len()) as i64)
            .filter(|v| *v <= 9007199254740991)
            .ok_or(CAPACITY)?;
        slots.extend(max + 1..=end);
    }
    let mut result = Vec::new();
    for (c, mut record) in checks.iter().zip(records) {
        let i = c.item;
        assign(&mut record, i, &slots);
        let mut data = json!(record.data);
        data["manualRanks"] = json!(record.ranks);
        result.push(store_preferences(&mut db, user, &c.live, i.revision, data).await?);
    }
    for c in checks {
        c.check_before_commit()?;
    }
    if app.draining.is_cancelled() {
        return Err(STALE);
    }
    Ok(Some(PendingWrite {
        db,
        watchers: app.hub.watchers.clone(),
        changes: checks.iter().map(|c| c.live.clone()).collect(),
        response: Value::Array(result),
    }))
}
async fn execute(app: &App, user: &User, form: &Order) -> Api<PendingWrite> {
    let mut checks = Vec::new();
    for item in &form.targets {
        let l = live(app, user, &item.target_id, Some(&item.connection_epoch)).await?;
        if l.thread_scope.restricted() {
            return Err(RESTRICTED);
        }
        let before = l.book()?.removals;
        checks.push(Checked {
            item,
            live: l,
            before,
            ids: item.positions.keys().cloned().collect(),
        });
    }
    for c in &checks {
        c.verify(app, user, form.pinned).await?;
    }
    let mut delays = retry_delays();
    loop {
        for c in &checks {
            let _slot = app.reads.preference_slot(user, &c.item.target_id).await?;
            c.live.recheck(app, user).await?;
            c.check()?;
            c.live.private_identity(true).await.map_err(account_error)?;
            c.live.recheck(app, user).await?;
            c.check()?;
        }
        if let Some(result) = stage(app, user, form.pinned, &checks).await? {
            return Ok(result);
        }
        tokio::time::sleep(delays.next().ok_or(PERSONAL_UNAVAILABLE)?).await;
    }
}
pub(super) async fn save(State(app): State<App>, user: User, Json(raw): Json<Value>) -> Api {
    if !raw["targets"]
        .as_array()
        .is_some_and(|items| items.iter().all(Value::is_object))
    {
        return Err(BAD);
    }
    let form: Order = serde_json::from_value(raw).map_err(|_| BAD)?;
    form.validate()?;
    let requests = app.tasks.requests.clone();
    commit_before(
        &requests,
        tokio::time::Instant::now() + WRITE_TIMEOUT,
        async move { execute(&app, &user, &form).await },
    )
    .await
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn tier_and_permutation() {
        let mut v = json!({"pinned":false,"targets":[{"targetId":"t","scope":"a".repeat(64),"connectionEpoch":"e","revision":0,"positions":{"a":1,"b":0}}]});
        let valid = |v: &Value| Order::deserialize(v).is_ok_and(|f| f.validate().is_ok());
        assert!(valid(&v));
        let row = v["targets"][0].clone();
        for (key, bad) in [
            ("revision", json!(true)),
            ("positions", json!({})),
            ("positions", json!({"a":0,"b":2})),
            ("positions", json!({"a":0,"b":0})),
            ("targetId", json!("")),
            ("scope", json!("A".repeat(64))),
        ] {
            let mut b = v.clone();
            b["targets"][0][key] = bad;
            assert!(!valid(&b));
        }
        v["targets"] = json!([row, row]);
        assert!(!valid(&v));
    }

    #[tokio::test]
    async fn deadline_rolls_back_staging_but_never_abandons_commit() {
        use sqlx::sqlite::{SqliteConnectOptions, SqlitePoolOptions};
        use tokio::time::{Duration, Instant, timeout_at};
        assert_eq!(
            retry_delays().collect::<Vec<_>>(),
            [50, 200].map(Duration::from_millis)
        );
        assert_eq!(WRITE_TIMEOUT, Duration::from_secs(20));
        let dir = tempfile::tempdir().unwrap();
        let pool = SqlitePoolOptions::new()
            .max_connections(2)
            .connect_with(
                SqliteConnectOptions::new()
                    .filename(dir.path().join("orders.db"))
                    .create_if_missing(true)
                    .busy_timeout(Duration::from_secs(3)),
            )
            .await
            .unwrap();
        sqlx::query("CREATE TABLE entries(n INTEGER)")
            .execute(&pool)
            .await
            .unwrap();
        let staged = || async {
            let mut db = pool.begin_with("BEGIN IMMEDIATE").await.unwrap();
            sqlx::query("INSERT INTO entries VALUES(1)")
                .execute(&mut *db)
                .await
                .unwrap();
            PendingWrite {
                db,
                watchers: Default::default(),
                changes: vec![],
                response: json!("ok"),
            }
        };
        let requests = tokio_util::task::TaskTracker::new();
        let expired = staged().await;
        assert_eq!(
            commit_before(&requests, Instant::now(), std::future::ready(Ok(expired)))
                .await
                .unwrap_err(),
            READ_UNAVAILABLE
        );
        let mut reader = pool.begin().await.unwrap();
        assert_eq!(
            sqlx::query_scalar::<_, i64>("SELECT count(*) FROM entries")
                .fetch_one(&mut *reader)
                .await
                .unwrap(),
            0
        );
        let ready = staged().await;
        let deadline = Instant::now() + Duration::from_millis(100);
        let finish = commit_before(&requests, deadline, std::future::ready(Ok(ready)));
        tokio::pin!(finish);
        assert!(
            timeout_at(deadline + Duration::from_millis(25), &mut finish)
                .await
                .is_err()
        );
        reader.rollback().await.unwrap();
        assert_eq!(finish.await.unwrap().0, json!("ok"));
        assert_eq!(
            sqlx::query_scalar::<_, i64>("SELECT count(*) FROM entries")
                .fetch_one(&pool)
                .await
                .unwrap(),
            1
        );
        pool.close().await;
    }

    #[tokio::test]
    async fn disconnected_waiter_only_cancels_reversible_work() {
        use tokio::time::{Instant, timeout};
        use tokio_util::task::TaskTracker;
        let dir = tempfile::tempdir().unwrap();
        let pool = sqlx::SqlitePool::connect_with(
            sqlx::sqlite::SqliteConnectOptions::new()
                .filename(dir.path().join("detached.db"))
                .create_if_missing(true),
        )
        .await
        .unwrap();
        sqlx::query("CREATE TABLE entries(n INTEGER)")
            .execute(&pool)
            .await
            .unwrap();
        for ready in [false, true] {
            // A reader forces COMMIT to wait. On this single-thread runtime
            // the sender polls COMMIT before the test can receive its signal.
            let mut reader = pool.begin().await.unwrap();
            let count = || sqlx::query_scalar::<_, i64>("SELECT count(*) FROM entries");
            assert_eq!(count().fetch_one(&mut *reader).await.unwrap(), 0);
            let tracker = TaskTracker::new();
            let (signal, started) = tokio::sync::oneshot::channel();
            let mut db = pool.begin_with("BEGIN IMMEDIATE").await.unwrap();
            sqlx::query("INSERT INTO entries VALUES(1)")
                .execute(&mut *db)
                .await
                .unwrap();
            let mut request = Box::pin(commit_before(
                &tracker,
                Instant::now() + WRITE_TIMEOUT,
                async move {
                    signal.send(()).unwrap();
                    if !ready {
                        std::future::pending::<()>().await;
                    }
                    Ok(PendingWrite {
                        db,
                        watchers: Default::default(),
                        changes: vec![],
                        response: json!(null),
                    })
                },
            ));
            tokio::select! {
                result = started => result.unwrap(),
                _ = &mut request => panic!("returned before commit"),
            }
            drop(request);
            tracker.close();
            if ready {
                assert!(
                    timeout(Duration::from_millis(40), tracker.wait())
                        .await
                        .is_err()
                );
            }
            reader.rollback().await.unwrap();
            timeout(Duration::from_secs(2), tracker.wait())
                .await
                .unwrap();
            assert_eq!(count().fetch_one(&pool).await.unwrap(), i64::from(ready));
        }
        pool.close().await;
    }
}
