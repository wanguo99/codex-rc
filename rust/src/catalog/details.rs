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
        view(&l, &id, archived, section),
    )
    .await
}

async fn view(l: &Live, id: &str, archived: bool, section: Option<&str>) -> Api {
    let (access, row) =
        history::authorized_row(l, id, history::Purpose::Transcript, archived).await?;
    let mut result = json!({"targetId":l.target.id,"threadId":id,"epoch":l.epoch,
        "children":null,"goal":null,"plan":null,"lastPlan":null,
        "planConfirmedAt":null,"lastPlanConfirmedAt":null,
        "proposal":null,"proposalPending":false,"adoptedProposal":null});
    if let Some(instance) = access.attached {
        if section.is_none_or(|s| s == "children") {
            result["children"] = match reads::observe(children::list(l, id)).await {
                (Err(NATIVE), Some(reads::Reason::Rpc(_))) => Value::Null,
                (reply, _) => reply?,
            };
            access.check()?;
        }
        if section.is_none_or(|s| s == "goal") {
            result["goal"] = goal::present_goal(l, id).await?;
        }
        access.check()?;
        let book = l.book()?;
        let t = book
            .attached_root(id)
            .filter(|t| t.instance == instance)
            .ok_or(STALE)?;
        result["thread"] = t.summary();
        if section.is_none_or(|s| s == "plan") {
            t.show_steps(&mut result);
        }
    } else {
        access.check()?;
        result["thread"] = Thread::new(&row.ok_or(MISSING)?).summary();
    }
    Ok(Json(result))
}
