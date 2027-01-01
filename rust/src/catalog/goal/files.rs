//! Objective attachments live on the native target. An exact reference is
//! necessary but insufficient: the owner must have a matching goal receipt.
use super::*;
use crate::rpc::Guard;
use base64::{Engine, engine::general_purpose::STANDARD};
use futures_util::TryStreamExt;

pub(crate) struct Files<'a> {
    app: &'a App,
    l: &'a Live,
    id: &'a str,
    home: Home<'a>,
    guard: &'a (dyn Fn() -> Guard + Sync),
}

impl<'a> Files<'a> {
    pub(crate) fn new(
        app: &'a App,
        l: &'a Live,
        id: &'a str,
        guard: &'a (dyn Fn() -> Guard + Sync),
    ) -> Api<Self> {
        let home = l
            .rpc
            .codex_home
            .as_deref()
            .and_then(Home::parse)
            .ok_or(INVALID)?;
        l.thread_scope.require(id)?;
        Ok(Self {
            app,
            l,
            id,
            home,
            guard,
        })
    }

    async fn receipt(
        &self,
        operation: Option<&str>,
        directory: Option<Uuid>,
    ) -> Api<(String, String)> {
        let t = &self.l.target;
        let scope = &self.l.operation_scope;
        let mut rows = sqlx::query_as::<_, (String, String)>(
            "SELECT operation_id,fingerprint FROM central_operations
             WHERE workspace_id=? AND user_id=? AND target_id=? AND thread_id=?
               AND account_scope=? AND action='goal' AND fingerprint GLOB 'g1:*'
               AND state=? AND (? IS NULL OR operation_id=?) ORDER BY updated_at DESC",
        )
        .bind(&t.workspace)
        .bind(&t.owner)
        .bind(&t.id)
        .bind(self.id)
        .bind(scope)
        .bind(if operation.is_some() {
            "submitting"
        } else {
            "confirmed"
        })
        .bind(operation)
        .bind(operation)
        .fetch(&self.app.store.db);
        while let Some((op, fp)) = rows.try_next().await? {
            let key = self.app.store.keys.goal_directory(&json!([
                "goal-directory-v1",
                t.workspace,
                t.owner,
                t.id,
                t.binding.id,
                scope,
                self.id,
                self.home.0,
                op,
                fp
            ]));
            if operation.is_some() || Some(key) == directory {
                return Ok((self.home.path(key), fp));
            }
        }
        Err(INVALID)
    }

    async fn call(&self, method: &'static str, path: &str, body: Option<&str>) -> Api<Value> {
        let mut params = json!({"path":path});
        if let Some(text) = body {
            params["dataBase64"] = json!(STANDARD.encode(text.as_bytes()));
        }
        let result = self
            .l
            .rpc
            .guarded(method, params, Some((self.guard)()))
            .await;
        match result {
            Ok(v) if v.is_object() => Ok(v),
            Ok(_) | Err(NATIVE) => Err(INVALID),
            Err(e) => Err(e),
        }
    }
    async fn verify(&self, path: &str, directory: bool) -> Api<Value> {
        let m = self.call("fs/getMetadata", path, None).await?;
        if m["isDirectory"] != directory || m["isFile"] != !directory || m["isSymlink"] != false {
            return Err(INVALID);
        }
        Ok(m)
    }
    async fn parents(&self, path: &str) -> Api<()> {
        // Verify every non-root ancestor in order, including the native home.
        for (end, _) in path.match_indices(self.home.1) {
            if end > 2 || (self.home.1 == '/' && end > 0) {
                self.verify(&path[..end], true).await?;
            }
        }
        Ok(())
    }
    async fn contents(&self, path: &str) -> Api<String> {
        self.parents(path).await?;
        let size = self.verify(path, false).await?["sizeBytes"]
            .as_u64()
            .filter(|n| (1..=120000).contains(n))
            .ok_or(INVALID)? as usize;
        let raw = self.call("fs/readFile", path, None).await?;
        let data = raw["dataBase64"]
            .as_str()
            .filter(|s| s.len() == 4 * size.div_ceil(3))
            .ok_or(INVALID)?;
        let bytes = STANDARD.decode(data).map_err(|_| INVALID)?;
        if bytes.len() != size || STANDARD.encode(&bytes) != data {
            return Err(INVALID);
        }
        let text = String::from_utf8(bytes).map_err(|_| INVALID)?;
        if text.trim().is_empty() || text.contains('\0') || text.chars().take(30001).count() > 30000
        {
            return Err(INVALID);
        }
        Ok(text)
    }
    pub(crate) async fn read(&self, reference: &str) -> Api<String> {
        let key = self.home.key(reference).ok_or(INVALID)?;
        let (path, fp) = self.receipt(None, Some(key)).await?;
        let text = self.contents(&path).await?;
        if !self.app.store.keys.verify_goal_text(&fp, &text) {
            return Err(INVALID);
        }
        Ok(text)
    }
    pub(crate) async fn save(&self, operation: &str, text: &str) -> Api<String> {
        let (path, fp) = self.receipt(Some(operation), None).await?;
        if !(DIRECT + 1..=30000).contains(&text.chars().count())
            || !self.app.store.keys.verify_goal_text(&fp, text)
        {
            return Err(INVALID);
        }
        let (dir, _) = path.rsplit_once(self.home.1).ok_or(INVALID)?;
        let result = self.call("fs/createUniqueDirectory", dir, None).await?;
        if result["path"] != dir || result["subdirectoriesCreated"] != true {
            return Err(INVALID);
        }
        self.parents(&path).await?;
        if self.call("fs/readDirectory", dir, None).await?["entries"] != json!([]) {
            return Err(INVALID);
        }
        if self.call("fs/writeFile", &path, Some(text)).await? != json!({})
            || self.contents(&path).await? != text
        {
            return Err(INVALID);
        }
        Ok(format!("{PREFIX}{path}{SUFFIX}"))
    }
}
