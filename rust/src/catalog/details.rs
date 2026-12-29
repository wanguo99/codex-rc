//! Each section is independently readable. A failed native method must
//! remain distinct from a successful read with no goal or no descendants.
use super::*;
use crate::web::INVALID_BODY;

#[derive(Deserialize)]
pub(super) struct Sections {
    section: Option<String>,
    archived: Option<String>,
}

pub(super) async fn read(
    State(app): State<App>,
    user: User,
    Path((target, id)): Path<(String, String)>,
    Query(q): Query<Sections>,
) -> ReadResponse {
    let archived = detail::flag(q.archived.as_ref())?;
    let section = q.section.as_deref();
    if !matches!(section, None | Some("goal" | "children" | "plan")) {
        return Err(INVALID_BODY.into());
    }
    let l = live(&app, &user, &target, None).await?;
    reads::run(
        &app,
        &user,
        &l,
        Kind::Native,
        view(&app, &user, &l, &id, archived, section),
    )
    .await
}

async fn view(
    app: &App,
    user: &User,
    l: &std::sync::Arc<Live>,
    id: &str,
    archived: bool,
    section: Option<&str>,
) -> Api {
    let (access, row) =
        history::authorized_row(l, id, history::Purpose::Transcript, archived).await?;
    let mut result = json!({"targetId":l.target.id,"threadId":id,"epoch":l.epoch,
        "children":null,"goal":null,"plan":null,"lastPlan":null,
        "planConfirmedAt":null,"lastPlanConfirmedAt":null,"planIssue":null,
        "proposal":null,"proposalPending":false,"adoptedProposal":null});
    let requested = section.is_none_or(|s| s == "plan");
    let mut goal = None;
    if access.attached.is_some() {
        if section.is_none_or(|s| s == "children") {
            result["children"] = match reads::observe(children::list(l, id)).await {
                (Err(NATIVE), Some(reads::Reason::Rpc(_))) => Value::Null,
                (reply, _) => reply?,
            };
            access.check()?;
        }
        if section.is_none_or(|s| s == "goal") {
            goal = goal::present_goal(app, user, l, id).await?;
        }
    }
    let needs_history = requested
        && (access.attached.is_none()
            || !l
                .book()?
                .attached_root(id)
                .is_some_and(Thread::has_live_steps));
    let saved = if needs_history {
        sessions::checklist::history::lookup(app, l, id).await?
    } else {
        None
    };
    access.check()?;
    let mut use_saved = true;
    if let Some(instance) = access.attached {
        let book = l.book()?;
        let t = book
            .attached_root(id)
            .filter(|t| t.instance == instance)
            .ok_or(STALE)?;
        result["thread"] = t.summary();
        if section == Some("plan") {
            result["adoptedProposal"] = t.adopted_proposal();
        } else if let Some((v, adopted, seq)) = goal
            && seq == t.goal_seq
            && adopted == t.adopted_proposal()
        {
            result["goal"] = v;
            result["adoptedProposal"] = adopted;
        }
        if requested {
            t.show_steps(&mut result);
        }
        use_saved = !t.has_live_steps();
    } else {
        result["thread"] = Thread::new(&row.ok_or(MISSING)?).summary();
    }
    if use_saved && let Some((plan, at)) = saved {
        result["lastPlan"] = plan;
        result["lastPlanConfirmedAt"] = json!(at);
    }
    Ok(Json(result))
}
