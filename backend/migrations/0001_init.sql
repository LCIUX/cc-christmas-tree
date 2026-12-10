-- 0001_init.sql —— 建表。跑法：python -m backend.cli migrate
-- 约定：
--   * id 用 identity（bigint），公开列表按 id 做 keyset 分页，不用 offset；
--   * 图片只存 sha1，字节内容在磁盘 <DATA_DIR>/media/<sha1[0:2]>/<sha1>.webp，
--     DB 是"能不能对外看"的唯一事实来源（文件在磁盘上不代表可见）；
--   * status 三态：approved 对外可见；pending 只在 REQUIRE_APPROVAL=1 时出现；
--     rejected = 已下架（对外一律 404，不给 403，免得泄漏"存在但未审"）。
--     列默认值是 'approved'——上传即公开是常态，先审后发是代码显式选的例外。
--   * 所有时间 timestamptz，交给 PG，代码里不拼时区。

create table if not exists submissions (
    id            bigint generated always as identity primary key,
    nickname      text,
    body          text,
    image_sha1    char(40),
    image_width   int  not null default 0,
    image_height  int  not null default 0,
    thumb_width   int  not null default 0,
    thumb_height  int  not null default 0,
    image_bytes   int  not null default 0,
    status        text not null default 'approved'
                  constraint submissions_status_chk
                  check (status in ('pending', 'approved', 'rejected')),
    reject_reason text,
    source_ip     inet,
    user_agent    text,
    created_at    timestamptz not null default now(),
    updated_at    timestamptz not null default now(),
    approved_at   timestamptz,
    -- 至少要有点东西：空提交（只有昵称）没有意义
    constraint submissions_has_content
    check (body is not null or image_sha1 is not null)
);

-- 公开列表主查询：status='approved' order by id desc
create index if not exists submissions_status_id_idx
    on submissions (status, id desc);

-- 配额统计按天扫 created_at
create index if not exists submissions_created_at_idx
    on submissions (created_at desc);

-- 同一张图不允许重复出现在墙上（rejected 的不算，允许对方换一张后重新来）
create unique index if not exists submissions_active_image_key
    on submissions (image_sha1)
    where image_sha1 is not null and status <> 'rejected';

-- 磁盘对象引用计数：删审核记录时靠它决定文件能不能真删
create table if not exists media_objects (
    sha1       char(40) primary key,
    bytes      int  not null default 0,
    refcount   int  not null default 1,
    created_at timestamptz not null default now()
);

-- 审核留痕：上传、上架、下架、删除各记一行。
-- 只有状态真的变了才写（幂等重复点不记），所以这张表能当操作流水看。
-- submission_id 用 on delete set null：硬删一条提交之后，审计链要还在，
-- 只是指向"这个 id 已经不存在了"（不然删一次就丢一次证据）。
create table if not exists moderation_events (
    id            bigint generated always as identity primary key,
    submission_id bigint references submissions (id) on delete set null,
    action        text not null constraint moderation_action_chk
                  check (action in ('submit', 'approve', 'reject', 'delete')),
    note          text,
    at            timestamptz not null default now()
);

create index if not exists moderation_events_sub_idx
    on moderation_events (submission_id, id desc);

-- updated_at 由触发器维护，省得每条 UPDATE 都记得带上
create or replace function touch_updated_at() returns trigger as $$
begin
    new.updated_at := now();
    return new;
end;
$$ language plpgsql;

drop trigger if exists submissions_touch_updated_at on submissions;
create trigger submissions_touch_updated_at
    before update on submissions
    for each row execute function touch_updated_at();
