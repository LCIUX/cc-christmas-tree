"""后台接口。全部经过 `require_admin`：没带对令牌 401，没配令牌 503。

默认策略是"上传即公开"，所以这里**没有放行队列，只有下架动作**：
`reject` 把一条摘下来（对外立刻 404，记录和文件都留着），`approve` 再挂回去，
`DELETE` 才是真删。`pending` 只在 REQUIRE_APPROVAL=1 时才会出现。

后台界面还没写，但接口够它直接开画：列表项里的 `preview_url` 带签名，
`<img src>` 就能显示未公开图。命令行也能干同样的事：
`python -m backend.cli queue` / `approve 123` / `reject 123 --reason "..."`。

幂等性用响应头 `X-Status-Changed: 0|1` 表示——
状态本来就是那个值时不写审计、不刷时间，但客户端要能知道"这次其实没动"。
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Body, Depends, Query, Request, Response

from backend.api import deps
from backend.schemas.common import AdminStatsResponse, QueueMeta
from backend.schemas.submission import AdminItem, AdminList, RejectIn, to_admin
from backend.services import moderation

router = APIRouter(
    tags=["审核"],
    dependencies=[Depends(deps.require_admin)],
)

StatusParam = Literal["pending", "approved", "rejected"]


@router.get("/submissions", response_model=AdminList,
            summary="后台列表（默认墙上最新的；?status=pending 看还没放上去的）")
async def queue(
    request: Request,
    status: StatusParam = Query("approved"),
    limit: int = Query(50, ge=1, le=200),
    before: int | None = Query(None, ge=1),
) -> AdminList:
    s = deps.get_settings(request)
    rows = await moderation.queue(deps.get_db(request), status=status, limit=limit,
                                  before_id=before)
    return AdminList(
        data=[to_admin(r, s) for r in rows],
        meta=QueueMeta(status=status, limit=limit,
                       next_before=rows[-1].id if len(rows) == limit else None),
    )


@router.get("/submissions/{submission_id}", response_model=AdminItem,
            summary="单条（后台视图，含来源与状态）")
async def detail(request: Request, submission_id: int) -> AdminItem:
    row = await moderation.detail(deps.get_db(request), submission_id)
    return AdminItem(data=to_admin(row, deps.get_settings(request)))


@router.post("/submissions/{submission_id}/approve", response_model=AdminItem,
             summary="上架 / 重新上架（幂等）")
async def approve(request: Request, submission_id: int, response: Response) -> AdminItem:
    return await _item(request, response,
                       await moderation.approve(deps.get_db(request), submission_id))


@router.post("/submissions/{submission_id}/reject", response_model=AdminItem,
             summary="下架：对外立刻不可见，记录与文件都留着，随时能上回来")
async def reject(request: Request, submission_id: int, response: Response,
                 payload: RejectIn | None = Body(None)) -> AdminItem:
    return await _item(request, response, await moderation.reject(
        deps.get_db(request), submission_id, payload.reason if payload else None))


@router.delete("/submissions/{submission_id}", status_code=204,
               summary="硬删：连没人再引用的图片文件一起清")
async def delete(request: Request, submission_id: int) -> Response:
    _, removed = await moderation.remove(
        deps.get_db(request), deps.get_settings(request), submission_id)
    # 204 不能有 body，清了几个文件就放头里
    return Response(status_code=204, headers={"X-Removed-Media-Files": str(removed)})


@router.get("/stats", response_model=AdminStatsResponse, summary="各状态数量 + 孤儿图片数")
async def admin_stats(request: Request) -> AdminStatsResponse:
    data = await moderation.stats(deps.get_db(request))
    return AdminStatsResponse.model_validate({"data": data})


async def _item(request: Request, response: Response, result) -> AdminItem:
    row, changed = result
    response.headers["X-Status-Changed"] = "1" if changed else "0"
    return AdminItem(data=to_admin(row, deps.get_settings(request)))
