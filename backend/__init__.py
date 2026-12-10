"""祝福墙后端（FastAPI + PostgreSQL + 全异步）。

分层与依赖方向（只许从上往下依赖，反向算违规）：

    api/        HTTP 形状：路由、依赖注入、异常翻译      ← 只有这层碰 Request
      ↓
    services/   业务编排：校验、配额、落盘回滚、状态机
      ↓
    crud/       唯一写 SQL 的地方，返回 models
      ↓
    db/         连接池与迁移，不认识业务表
    models/     行数据的类型化视图 + 状态枚举（没有 ORM）
    schemas/    对外契约（pydantic 请求/响应模型）
    utils/      纯工具：图片流水线、磁盘、文本清洗
    core/       配置、错误、安全 —— 谁都能依赖，它谁都不依赖

跑起来：
    python -m backend.cli check / migrate / queue / approve 123
    python -m backend.cli serve --port 8080          # 文档 http://127.0.0.1:8080/api/docs
"""
__version__ = "0.1.0"
