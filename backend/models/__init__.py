"""models 层：SQLAlchemy 2.0 的表映射 + 对外用的类型化视图 + 状态机。

2026-12-10 之前这层只有"行的类型化视图"（没有 ORM，SQL 全手写在 crud 里）；
现在按用户要求换成 SQLAlchemy + asyncpg + Alembic。分工仍然要守住：

* `Base` 和三个 `*Row` 是**表映射**——只有 `crud/` 该 import 它们（Alembic 的 env 也要
  import 这个包才能 autogenerate，见 backend/alembic/env.py）；
* `Submission`（视图）才是 services / schemas / api 可以碰的东西，字段名就是 JSON 契约；
* 模型不认识 HTTP、不认识设置、不会去拼 URL——这条没变。

规则靠 tests/test_layers.py 兜着：`models` 里不许出现 fastapi/sqlalchemy 之外的框架依赖，
`api`/`services` 里出现 ORM 实体名会被拦。
"""
from backend.models.base import Base, ip_to_text
from backend.models.media import EncodedImage, MediaObjectRow, is_sha1
from backend.models.submission import (MODERATION_ACTIONS, ADMIN_EXTRA_COLUMNS,
                                       PUBLIC_COLUMNS, ModerationEventRow, Submission,
                                       SubmissionRow, SubmissionStatus)

__all__ = [
    "Base", "ip_to_text",
    "Submission", "SubmissionRow", "SubmissionStatus", "ModerationEventRow",
    "MediaObjectRow", "EncodedImage", "is_sha1",
    "MODERATION_ACTIONS", "PUBLIC_COLUMNS", "ADMIN_EXTRA_COLUMNS",
]
