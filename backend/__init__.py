"""祝福墙后端（FastAPI + SQLAlchemy 2 / asyncpg + PostgreSQL，全异步）。

分层与依赖方向（只许从上往下依赖，反向算违规）：

    api/        HTTP 形状：路由、依赖注入、异常翻译      ← 只有这层碰 Request
      ↓
    services/   业务编排：校验、配额、落盘回滚、状态机
      ↓
    crud/       唯一允许出现 ORM 实体（*Row）的地方，对外返回 models 的视图
      ↓
    db/         异步引擎/会话 + Alembic 迁移执行器，不认识业务表
    models/     声明式映射（表结构的事实来源）+ 行数据的类型化视图 + 状态枚举
    alembic/    迁移脚本；结构变了生成一条新的，别手工 ALTER 库
    schemas/    对外契约（pydantic 请求/响应模型）
    utils/      纯工具：图片流水线、磁盘、文本清洗
    core/       配置、错误、安全 —— 谁都能依赖，它谁都不依赖

跑起来（backend/.env 会被 cli 自己读，已有的环境变量优先）：
    python -m backend.cli check / migrate / queue / approve 123
    python -m backend.cli serve --port 8000          # 文档 http://127.0.0.1:8000/api/docs
"""
__version__ = "0.1.0"
