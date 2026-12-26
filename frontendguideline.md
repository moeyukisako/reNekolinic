# Frontend Guideline

> 本文件前半部分是当前前端实现约定；末尾的“工程化欠缺”章节保留为后续 backlog。若 backlog 与前面的当前交互契约冲突，以代码和前面的当前约定为准。

## Current Scope

The frontend lives in `frontend/` and is an independent Vite + React + TypeScript application. The FastAPI application remains an API service under `/api/v1`.

Current module layout:

```text
src/
├── app/                  # Query client and application composition
├── features/             # Auth, dashboard, clinical, pharmacy, finance, audit, settings
├── layouts/              # App shell, Header, Drawer, notifications
├── shared/               # Formatting and reusable page primitives
├── api.ts                # Axios instance and refresh interceptor
├── i18n.ts               # Shared zh-CN/en-US/ja-JP resource dictionary and i18next initialization
├── stores.ts             # Session, preferences, and transient notifications
└── styles.css            # Global tokens, shell, and responsive foundations
```

## Architecture

The API boundary is centralized in `src/api/client.ts` and `src/api/endpoints.ts`, with shared response/domain types under `src/types/`; `src/api.ts` is only a compatibility re-export. New feature code must not introduce `any` for API/domain data. Use a shared type or `unknown` with a narrow runtime guard.

- React Query owns server state and cache; Zustand owns session, preferences, and transient UI state.
- Axios attaches the access token and performs one-at-a-time refresh-token rotation after a `401`.
- `/auth/me` is the source of truth for the current user and RBAC permission points after startup and refresh.
- Route guards protect the application shell. Permission gates will hide actions, while the backend remains the security boundary.
- Business modules should be added under `src/features/`; shared primitives belong under `src/shared/`.
- The application shell is isolated in `src/layouts/AppLayout.tsx`; feature pages must not own global navigation, session cleanup, or API client configuration.
- Feature API hooks stay beside their feature and use React Query keys scoped to that domain.
- The dashboard work queue is backed by `/workflow/tasks` and `/workflow/stream`. SSE is only a live refresh signal; `workflow_tasks` and `notification_outbox` remain the durable sources of truth. Claim actions must handle HTTP 409 as a concurrent claim conflict and invalidate the task query after every claim, resolve, or cancellation.
- Tables and detail views must use backend response fields as-is; do not duplicate or invent server state in Zustand.
- Theme, language, and page-size preferences are loaded from `/api/v1/auth/preferences` after authentication. Local storage is only the startup cache; server preferences are authoritative. Ant Design component and table density stays at the default `middle` size and is not user-configurable.
- Purchase and payment responses include `operator_name` resolved by the API. Detail views display the name and use the UUID only as a fallback.
- All query and mutation activity uses the single compact theme-aware progress bar directly below the 56px header. Feature pages, tables, selects, cards, modals, and buttons must not introduce spinners, skeletons, or additional loading bars; mutation controls may be disabled to prevent duplicate submission.
- Audit history uses the admin-only `audit:read` permission. The Drawer hides the route without that permission, the route renders a plain `403 Unauthorized` state for direct unauthorized navigation, and the API remains the authoritative authorization boundary. Audit filters, ordering, and the single `YYYYMMDD-YYYYMMDD` time-range input live in the feed header. Audit records load in bounded API batches through an infinite query; the page grows naturally and has no frontend pagination or fixed-height table container.
- User management uses the admin-only `user:manage` permission. `access.py` is the canonical permission catalog and role-default map; non-admin user overrides are persisted by the API and evaluated centrally by the same module. Administrator permissions are immutable and always resolve to the complete admin permission set. Deactivating a user revokes all of that user's refresh tokens in the same API transaction, so reactivation always requires a fresh login.
- All fixed user-visible copy, accessible labels, validation messages, option labels, and notifications must use semantic keys from `src/i18n.ts`. Do not create feature-local copy objects or use translated source text as dictionary keys. Business data remains untranslated; enumerated statuses use the shared `status.*` mapping.
- Language changes update i18next, Ant Design locale, date formatting, and currency formatting together. `usePreferences.setLanguage` is the single language mutation entry point. Japanese is represented by `ja-JP` throughout the frontend and the user-preference API/database constraint.

## Visual System

- Header is compact (56px), with hamburger, enlarged Nekolinic wordmark, current-page breadcrumb, and notifications. Theme, language, and logout live in Settings; login keeps a pre-auth language switcher.
- The navigation is a left Drawer opened by the hamburger, with a short transition, full-width icon-first items, a subtle selected surface, and a narrow left-edge current-page marker. The Drawer has no close button.
- Login and the operational workspace share `AppBackground`: an optional cover image, an independently blurred image layer, a slowly animated gradient, and a restrained overlay. Content must never be placed inside the blurred layer.
- Configure an optional background with `VITE_APP_BACKGROUND_IMAGE` and `VITE_APP_BACKGROUND_BLUR`. The image value may be an absolute URL or a Vite public-asset path; blur is clamped to `0-48px`. Without an image, the animated gradient remains the complete background.
- Use Ant Design tokens rather than hard-coded colors. Supported preferences are light/dark and `zh-CN`/`en-US`/`ja-JP`.
- Light mode uses a bright cyan/teal accent. Dark mode uses a deep plum background with a magenta accent around `#B30074`; shared CSS variables and Ant Design tokens must stay aligned.
- Application-specific semantic colors are passed from Ant Design theme tokens into CSS custom properties. Drawer selection markers and feature surfaces must consume those variables instead of declaring component-local accent colors.
- Empty collections and unavailable list content use `shared/components/EmptyText.tsx`. The global Ant Design empty renderer and feature-specific empty states display only `common.empty`, without illustrations or instructional placeholder copy.
- Notifications are transient UI feedback, not audit records, and must not expose sensitive patient data.
- Every pushed notification is shown as a right-top toast for three seconds and is also retained in the recent-notifications popover. The bell uses an orange dot instead of a numeric badge; clearing recent notifications uses an exit animation before removing the records.
- The operational Header uses a restrained cyan-to-teal gradient inspired by the previous Nekolinic interface. Content pages expose the shared background through separate translucent list, detail, card, and table surfaces with local scrolling. Do not wrap a whole work page in one floating card, and do not stack backdrop blur on nested containers.
- High-density domains use a master-detail workspace: the left pane owns search and record selection; the right pane owns detail, history, and edits. Each pane scrolls independently and the browser page itself remains fixed to the viewport.
- Patient, prescription, purchase, and payment routes do not render a detail pane until a record is selected. Their unselected state is the list pane over the shared background, without instructional empty-state copy in the remaining workspace.
- Medical records do not have a top-level navigation entry. They are always displayed within the selected patient context.
- Medical records are edited inline inside independently expandable patient-history panels. Only the newest record exposes prescription creation. Once any linked prescription leaves `DRAFT`, the record becomes read-only and corrections are immutable addenda whose author and timestamp come from the API.
- Diagnoses are ordered ICD snapshots. The first item is always the primary diagnosis; every snapshot keeps the code, disease name, and encounter-specific description so later ICD master-data changes cannot rewrite historical records.
- Diagnosis editors search the authoritative `/api/v1/icd-codes` catalogue (maximum 50 results). They submit only an ICD code and encounter description; disease names are resolved by the backend and must never be free text.
- Patient and prescription lists use the shared `shared/components/ListToolbar.tsx` control. Sorting and grouping are exposed as compact icon-triggered popovers beside search; sorting is explicit and deterministic, while optional grouping is rendered as section headers inside the scrollable list.
- Every master-detail list uses a flex column with a `min-height: 0` scroll region. The list pane must never grow with its content or push the scroll bar outside the viewport.
- Prescription creation is only mounted from a selected patient detail. The modal receives that patient's ID as a required prop and never offers a second patient selector.
- Retail orders use the shared prescription item, FEFO reservation, payment, dispense, refund, audit, and workflow infrastructure but have `order_type=RETAIL`, a `RET-` number, no patient or medical-record binding, and their own `/retail` workspace. Both UI and API must reject `RX`, `RX-SPIRIT-1`, and `RX-SPIRIT-2` drugs.
- Prescription item quantities are capped by the summed available inventory for the selected drug, and submission is blocked with a notification when the requested quantity exceeds stock.
- Pharmacy is the operational inventory workspace with two tabs: dispense queue and drug inventory. Receiving is a modal action. Inventory summarizes drug types, sellable units, reserved units, low-stock items, and near-expiry items. Retail price is a drug-level attribute and is edited from the dashed-underlined value in its own table cell; batches never own or accept a retail price, and the actions column is reserved for stock adjustment.
- Pharmacy keeps receiving as a modal action rather than a permanent page section. New-drug and receiving actions live only in the inventory tab, between inventory search and the shared sort/group controls. Receiving always creates a new batch and submits `new_batch` through `/purchase-receipts`; the form collects the batch identity, expiry, quantity, and purchase price only. The API creates the batch, receipt item, inventory transaction, and quantity change in one transaction. The main workspace is reserved for the dispense queue and inventory catalog; dispense rows expand inline to show each drug, specification, usage, and quantity.
- New-drug forms use a responsive two-column modal at desktop widths and provide concise, small placeholder examples. Required-field rules remain on labels and validation rather than being encoded only in placeholders.
- Every drug has a dispensing category (`OTC-GREEN`, `OTC-RED`, `RX`, `RX-SPIRIT-1`, or `RX-SPIRIT-2`) and reimbursement category (`CLASS_A`, `CLASS_B`, or `CLASS_C`). New-drug and inventory classification editors write these values through the API; they are not frontend-only labels.
- Prescription actions follow the domain state machine: drafts can be edited, confirmed, or cancelled; confirmation reserves FEFO inventory; confirmed prescriptions can register a pending payment or be cancelled; payment confirmation moves the prescription to paid; paid prescriptions wait for pharmacy dispensing.
- Payment registration is deliberately separate from payment confirmation. A cash entry is still pending until an authorized operator confirms it. Cancelling a prescription voids an attached pending payment and releases its inventory reservation.
- Dashboard cards and queue lists are permission-aware React Query views. Its page title is `{{name}}，欢迎回来` without a redundant subtitle. Settings use a centered GitHub-style two-column layout: a section navigator on the left and exactly one active settings section on the right, with shared background visible around both. Settings show the current user UUID and persist theme, language, and page size per user through `/auth/preferences`; local storage is only a startup cache. Settings is available to every authenticated user, while its user-management section is admin-only. Logout is exposed only from Settings.
- Purchase receipt item responses include drug names, batch numbers, and their full UUIDs. Detail tables show readable names first and provide an unframed icon action for copying each UUID.
- Patient detail metadata is shown directly under the patient UUID. A duplicate profile/资料 tab should not be added.

## Development Order

1. Auth/session restoration and route guard.
2. Shared shell, navigation, theme, i18n, and notification primitives.
3. Dashboard work queues by permission.
4. Patients and medical records.
5. Prescriptions, pharmacy, inventory, payments, and purchases.
6. Admin users, audit, and settings.

Current interaction contracts:

- Patient, prescription, payment, and purchase pages use a master-detail workspace.
- Pharmacy is the operational page for dispensing and quick receiving; the existing purchase receipt API remains the single inventory receiving write path.
- Barcode scanners are treated as keyboard input and do not need a separate frontend adapter. Inventory receiving remains a confirmed manual form; attachment storage can be added separately when procurement document retention is implemented.
- Administrators can inspect the dated log-file list from Settings and download a selected file. The backend writes one UTF-8 JSONL file per day under the ignored `logs/` directory (`NekolinicLogs-YYYY-MM-DD.log`); INFO/WARNING/ERROR/CRITICAL records share that file. Logs are operational diagnostics and separate from immutable audit history, and there is currently no automatic retention job.

## Local Development

Audit history is admin-only, retained for one year, redacted for phone/ID/password fields, and exportable as UTF-8 CSV. Pharmacy adjustment history is visible through the inventory RBAC scope (admins see all; other permitted users see their own records). FEFO allocation is authoritative in the API: batch rows are locked in UUID order and allocated in expiry-date order.

Preferences are namespaced by authenticated `user_id` in local storage. Before authentication the anonymous scope uses `/backgrounds/default.png`; if the asset is absent, `AppBackground` falls back to the animated gradient.

Run the API and frontend as two processes:

```cmd
uvicorn app.main:app --reload --port 8000
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173`; do not open `frontend/index.html` directly with `file://`. Vite must serve the TypeScript module graph and its `/api` proxy forwards requests to FastAPI at port 8000.

## CSS Maintenance

`src/styles.css` is intentionally a small global foundation for reset, shell, login, and responsive rules. It is suitable while the application has only a few shared surfaces. It should not become a permanent monolithic stylesheet: once a feature has its own view, move its styles beside that feature (for example `features/patients/patient-list.css`) and keep only tokens, primitives, and layout rules global. Prefer Ant Design tokens for component theming and CSS variables for semantic application colors.

## Current Implementation Status (2026-08-09)

- The dashboard work queue refreshes whenever the dashboard route is entered. Task cards are direct links to the related payment, prescription, retail, or refund detail; the previous Claim/Process buttons are intentionally removed from the UI.
- Medical-record editors compare a business-field snapshot, so opening a reader does not mark it dirty. Only a real edit can trigger the unsaved-change confirmation; confirming discard immediately follows the pending navigation target.
- Prescription, retail-order, payment, purchase, and pharmacy views use shared list-toolbar patterns and independent scroll regions. Detail panes remain unrendered until a list item is selected.
- Prescription and retail workflows share payment, FEFO dispensing, refund, audit, and workflow services. Retail orders use `RET-` identifiers and reject RX-controlled drugs at both API and UI boundaries.
- Settings system logs are a dated file list with download actions, not a row-level log viewer. The API contracts are `GET /api/v1/system/logs/files` and `GET /api/v1/system/logs/files/{filename}`.
- Run `python -m alembic upgrade head` for the current development schema (0007_return_review).


目前项目已经具备继续开发前端的基础：后端领域模型、RBAC、处方库存预占、支付确认、发药扣库、审计日志、软删除、前端路由和主题体系都已经形成；前端 TypeScript 和 Vite 构建通过，后端包含契约测试和 PostgreSQL 工作流测试。

但它目前更接近“可进行内部开发和联调的 beta 版本”，还不适合直接投入真实诊所使用。欠缺主要集中在安全边界、并发一致性、业务闭环和前端工程化四个方面。

## 一、建议优先处理的阻断问题

### 1. Logout 和密码修改后，旧 access token 仍然有效

当前配置中 access token 有效期是 240 分钟：

[config.py](D:/Project%20Repositories/reNekolinic/app/shared/config.py)

```python
access_token_minutes: int = 240
```

而：

[auth.py](D:/Project%20Repositories/reNekolinic/app/api/v1/endpoints/auth.py)

中的 logout、密码修改、用户停用，实际只撤销了数据库中的 refresh token。

这意味着：

- 用户点击 logout 后，旧 access token 在过期前仍可能调用后端接口；
- 修改密码后，当前旧 access token 仍能继续使用；
- 管理员停用用户后，如果该用户手中已有 access token，最多还能继续使用 4 小时；
- 前端跳转到登录页并不等同于后端会话已经失效。

目前前端页面行为看起来正常，但安全语义并不完整。

建议二选一：

1. 将 access token 有效期缩短到 10～30 分钟，并保留 refresh token 轮换；
2. 在 access token 中加入 `jti` 或用户会话版本号，并在数据库中检查撤销状态。

对于当前项目，我建议先采用第一种方案，简单、可靠、维护成本低。后期如果需要多设备会话管理，再增加 session 表。

---

### 2. 采购入库接口与当前约定不一致

当前前端按照 guideline 使用“入库必定新建批次”的流程，但后端仍然允许：

```python
batch_id
new_batch
```

二选一提交。

相关代码：

- [purchase_schemas.py](D:/Project%20Repositories/reNekolinic/app/api/schemas/purchase_schemas.py)
- [purchases.py](D:/Project%20Repositories/reNekolinic/app/api/v1/endpoints/purchases.py)

这和当前已经确定的业务规则不一致：

> 药品入库只允许新建批次，不再允许选择已有批次。

如果只在前端隐藏旧批次选项，接口仍然可以被直接调用绕过。

这会带来几个问题：

- 同一批次可能被重复入库；
- 同一采购单可以重复提交导致库存增加两次；
- 前后端的业务契约不一致；
- 后续财务核算会难以区分补货和重复入库。

建议：

- 删除 `PurchaseItemRequest.batch_id`；
- 只保留 `new_batch`；
- 后端强制每个入库明细创建新批次；
- 增加 `Idempotency-Key`；
- 通过唯一约束防止同一入库请求被重复执行；
- 采购入库成功后一次性写入采购单、采购明细、批次、库存流水和库存变更。

目前发药接口已经具备幂等键，但采购入库还没有，这是业务一致性上的明显不对称。

---

### 3. 部分批量库存操作仍然可能产生死锁

患者合并时已经按照 UUID 排序锁定患者，这是正确的：

[patients.py](D:/Project%20Repositories/reNekolinic/app/api/v1/endpoints/patients.py)

但采购入库和库存调整仍然按照请求中传入的顺序处理批次。

例如两个并发请求：

```text
请求 A：先锁 batch-1，再锁 batch-2
请求 B：先锁 batch-2，再锁 batch-1
```

就可能互相等待。

涉及：

- [purchases.py](D:/Project%20Repositories/reNekolinic/app/api/v1/endpoints/purchases.py)
- [inventory.py](D:/Project%20Repositories/reNekolinic/app/api/v1/endpoints/inventory.py)

建议统一约定：

- 所有多行写操作先提取所有涉及的 UUID；
- 按 UUID 字符串排序；
- 再按照排序后的顺序进行 `FOR UPDATE`；
- 测试并发采购、并发调整、并发确认处方。

处方确认目前已经有较好的 FEFO 锁定逻辑，但还需要补充真正的并发测试，而不是只测试单线程场景。

---

### 4. `updated_at` 当前不会自动更新

[base.py](D:/Project%20Repositories/reNekolinic/app/infrastructure/database/base.py)

中的 `MutableRecordMixin`：

```python
updated_at: Mapped[datetime] = mapped_column(
    DateTime(timezone=True),
    server_default=text("now()"),
    nullable=False,
)
```

这里只有初始默认值，没有 `onupdate`，也没有统一的 SQLAlchemy 事件监听器。

所以患者、药品、采购单、支付单、处方等实体更新后，`updated_at` 很可能仍然保留创建时的时间。

这会影响：

- 数据同步；
- 增量查询；
- 后台运维；
- 审计辅助判断；
- 将来前端显示“最近修改时间”。

建议增加统一的 `onupdate` 或数据库触发器，而不是在每个 endpoint 内手动设置。

---

## 二、业务流程仍然不完整的部分

### 1. 支付目前只有“登记”和“确认”，缺少异常闭环

目前支付流程是：

```text
CONFIRMED 处方
    ↓
登记支付单
    ↓
PENDING
    ↓
确认支付
    ↓
PAID
```

这个流程本身是正确的，也解决了“所有收款自动标记为 paid”的问题。

但还缺少：

- 支付单作废接口；
- 已确认支付的冲正或退款；
- 支付确认操作员和登记操作员的区分；
- 现金、微信、支付宝、银行卡的渠道级校验；
- 金额差异处理；
- 支付记录与处方取消之间更明确的约束；
- 支付单重复请求的幂等处理。

当前 `PaymentOrder.operator_id` 更像是“登记人”，但确认支付时没有单独保存“确认人”。如果未来要做财务审计，建议至少增加：

```text
created_by / operator_id
confirmed_by
confirmed_at
```

暂时不需要接入第三方支付，但支付状态模型最好先完整。

---

### 2. 采购单目前更像“收货单”，还不是完整采购单

当前实体是 `PurchaseReceipt`，状态只有：

```text
RECEIVED
VOID
```

这与用户之前确认的“采购页面主要用于查用和财务统计，暂时不增加复杂采购步骤”是吻合的，但仍需要明确命名：

- 如果它就是收货入库单，建议前端统一叫“入库单”或“采购收货单”；
- 如果未来要扩展采购提单，则需要另建采购单实体；
- 不建议现在把“提单”和“收货”混在同一个 `PurchaseReceipt` 里。

目前没有：

- 供应商实体；
- 发票号；
- 附件；
- 税额；
- 折扣；
- 总采购金额；
- 作废接口；
- 采购单明细金额汇总。

小诊所初期可以暂时不做附件和供应商主数据，但采购单金额汇总建议尽早补上，否则财务统计只能前端临时计算。

---

### 3. 库存流水具备基础能力，但缺少完整的盘点与损耗模型

目前已有：

- PURCHASE；
- DISPENSE；
- RETURN；
- ADJUSTMENT；
- EXPIRE。

这足够支持当前开发，但以后至少要明确：

- 退货是退回供应商还是患者退药；
- 过期药是否需要批量处理接口；
- 损耗、破损、盘亏是否统一归入 ADJUSTMENT；
- 是否需要盘点单实体；
- 是否需要库存调整单号；
- 是否允许调整已被预占的批次；
- 是否需要限制普通护士调整库存。

当前调整库存使用：

```text
source_id = operator.id
```

这意味着一次调整没有独立的事件实体。对于当前阶段可以接受，但如果以后需要财务追踪、复核或批量审批，就需要增加库存调整单。

---

### 4. 处方状态闭环还需要补充“业务规则测试”

当前状态大致是：

```text
DRAFT
  ├─ CONFIRMED
  └─ CANCELLED

CONFIRMED
  ├─ PAID
  └─ CANCELLED

PAID
  └─ DISPENSED
```

库存预占在 `CONFIRMED` 时发生，取消时释放，发药时扣减，这是合理的。

但仍应补充以下测试：

- draft 创建时库存不足；
- draft 创建后库存被其他处方确认；
- 两个处方同时确认争抢最后库存；
- confirmed 处方取消后是否完整释放所有批次；
- 支付已确认后取消是否正确拒绝；
- 发药中途某个药品扣减失败时，所有库存是否回滚；
- 同一 `Idempotency-Key` 重试是否返回同一结果；
- 同一处方使用不同幂等键重复发药是否被状态机拦截；
- 过期批次不可预占；
- 已预占数量不可被库存调整扣除。

特别是“处方创建时是否锁库存”的问题，目前答案应该明确记录在 guideline：

> 创建 draft 不锁库存，确认处方时按 FEFO 预占库存，取消 confirmed 处方时释放预占，发药时从预占批次正式扣减。

---

## 三、审计和数据保护还需要强化

### 1. 审计查询当前使用 offset 分页，不适合长期无限流

前端已经使用 `useInfiniteQuery`，但后端仍然是：

```text
page + page_size + offset
```

相关文件：

- [AuditPage.tsx](D:/Project%20Repositories/reNekolinic/frontend/src/features/audit/AuditPage.tsx)
- [operations.py](D:/Project%20Repositories/reNekolinic/app/api/v1/endpoints/operations.py)

在审计日志持续新增时，offset 分页可能出现：

- 新数据插入导致重复；
- 数据删除或过滤导致跳过；
- 页码越大查询越慢；
- 每次还需要执行 `count(*)`。

如果审计日志量以后比较大，建议改为基于：

```text
created_at + id
```

的 keyset/cursor 分页。

同时现在只有：

```python
Index("ix_audit_logs_record", "table_name", "record_id")
```

建议增加适合筛选和排序的索引：

```text
created_at
operator_id + created_at
table_name + created_at
action + created_at
```

---

### 2. 审计脱敏范围仍然需要形成正式策略

目前只明确移除了：

```text
password_hash
```

而 `phone` 和 `id_card` 会进入审计快照，这是符合你之前的要求的。

但还需要明确：

- 哪些角色可以查看完整手机号；
- 审计页面是否允许显示完整身份证号；
- 是否应该只在审计详情中显示，而不是列表；
- 审计日志保存多久；
- 是否需要导出；
- 是否允许管理员以外的系统运维人员查看；
- 是否需要对医疗详情字段进行进一步脱敏。

当前审计是“能看”，但还没有形成可执行的数据保留和隐私策略。

---

### 3. 审计日志的数据库触发器需要继续验证

目前审计依赖 PostgreSQL 触发器和事务上下文：

[dependencies.py](D:/Project%20Repositories/reNekolinic/app/api/dependencies.py)

这套方式本身比较可靠，但还需要验证：

- 直接 SQL 操作是否一定没有 operator context；
- audit_logs 自身是否不会递归审计；
- rollback 后审计记录是否同步回滚；
- 批量 update/delete 是否能记录完整 before/after；
- migration 重建数据库后触发器是否仍存在；
- 测试数据库和开发数据库的触发器是否一致。

现在工作流测试可以证明主要 API 路径可用，但还不足以证明触发器在所有 SQLAlchemy 操作下都可靠。

---

## 四、前端仍然存在的工程化欠缺

### 1. 前端权限目前主要控制菜单，按钮级权限还不完整

`AppLayout.tsx` 会根据权限隐藏 Drawer 菜单，但很多业务页内部仍然直接渲染操作按钮。

例如：

- 患者创建；
- 患者编辑；
- 患者合并；
- 新建病历；
- 开处方；
- 处方确认；
- 处方取消；
- 药品新建；
- 库存调整；
- 支付登记；
- 支付确认。

后端会正确返回 403，但用户仍可能看到按钮，点击后才得到错误。

这会造成：

- 权限用户看到无法执行的操作；
- 页面体验不一致；
- 前端权限逻辑与后端 RBAC 不完全同步。

建议增加统一组件：

```tsx
<PermissionGate permission="patient:update">
  <Button>...</Button>
</PermissionGate>
```

或者统一 hook：

```tsx
const canEditPatient = useCan('patient:update');
```

后端仍然是最终安全边界，前端只负责减少无效操作。

---

### 2. 查询错误经常被当成空数据处理

目前不少页面使用类似：

```tsx
data?.items || []
```

如果请求失败，页面可能直接显示“这里什么也没有”，用户无法区分：

- 真的没有数据；
- 没有权限；
- 网络断开；
- 数据库不可用；
- 接口返回 500。

这在患者、处方、库存、采购和支付页面都可能发生。

建议统一定义：

```text
loading：使用顶部 LoadingBar
error：显示错误文本、request_id 和重试按钮
empty：只显示“这里什么也没有”
```

这样既符合你不想使用 spinner/skeleton 的要求，也不会吞掉业务错误。

---

### 3. 尚未真正使用 OpenAPI 生成 TypeScript 类型

当前前端仍然存在大量：

```tsx
any
```

以及各页面自行定义的接口类型。

例如：

- [DashboardPage.tsx](D:/Project%20Repositories/reNekolinic/frontend/src/features/dashboard/DashboardPage.tsx)
- [PatientsPage.tsx](D:/Project%20Repositories/reNekolinic/frontend/src/features/patients/PatientsPage.tsx)
- [PharmacyPage.tsx](D:/Project%20Repositories/reNekolinic/frontend/src/features/pharmacy/PharmacyPage.tsx)
- [PrescriptionsPage.tsx](D:/Project%20Repositories/reNekolinic/frontend/src/features/prescriptions/PrescriptionsPage.tsx)

这会导致：

- 后端字段改名时编译器无法提醒；
- `Decimal`、UUID、状态枚举类型容易漂移；
- `operator_name`、`patient_name` 等字段容易在不同页面重复声明；
- 前端长期维护成本上升。

建议下一阶段建立：

```text
frontend/src/types/
frontend/src/api/client.ts
frontend/src/api/endpoints.ts
```

并从 FastAPI OpenAPI 自动生成基础类型，业务页面只组合这些类型，不再重复写 `any`。

---

### 4. 页面组件过于庞大，已开始影响维护性

目前一些页面将：

- 查询；
- mutation；
- 表格列；
- modal；
- 表单；
- 排序；
- 分组；
- 业务格式化；
- JSX 布局；

全部集中在同一个文件中。

尤其是：

- [PatientsPage.tsx](D:/Project%20Repositories/reNekolinic/frontend/src/features/patients/PatientsPage.tsx)
- [PharmacyPage.tsx](D:/Project%20Repositories/reNekolinic/frontend/src/features/pharmacy/PharmacyPage.tsx)
- [PrescriptionsPage.tsx](D:/Project%20Repositories/reNekolinic/frontend/src/features/prescriptions/PrescriptionsPage.tsx)
- [SettingsPage.tsx](D:/Project%20Repositories/reNekolinic/frontend/src/features/settings/SettingsPage.tsx)

已经出现了大段单行 JSX 和多个 `any` 类型。

建议下一阶段拆分为：

```text
features/pharmacy/
├── PharmacyPage.tsx
├── pharmacy.api.ts
├── pharmacy.types.ts
├── PharmacyInventoryTab.tsx
├── PharmacyDispenseTab.tsx
├── ReceiveDrugModal.tsx
├── AdjustInventoryModal.tsx
├── DrugPriceEditor.tsx
└── pharmacy.css
```

这不是功能阻断，但现在继续堆功能会让修改成本快速上升。

---

### 5. 仍有 i18n 和编码一致性问题

当前工程约定要求所有用户可见文本都来自字典，但布局和业务页面中仍然存在硬编码分隔文字，例如顶部栏和患者、处方、药房列表中的文本拼接。

另外：

- [guideline.md](D:/Project%20Repositories/reNekolinic/guideline.md)
- [frontendguideline.md](D:/Project%20Repositories/reNekolinic/frontendguideline.md)

部分内容出现明显的 UTF-8/GBK 编码错乱，例如：

```text
鏈枃妗ｆ槸 Nekolinic ...
```

以及 dashboard 标题等字段的乱码。

这会影响：

- 团队阅读；
- 后续自动化工具解析；
- Git diff；
- 文档搜索；
- 新成员理解项目约定。

建议统一所有源码和文档为 UTF-8，并把分隔符、提示语、页面标题全部改为 i18n key。

---

### 6. 设置中的背景配置不是按用户隔离的

主题、语言、分页大小会通过 `/auth/preferences` 保存到用户级数据库记录，但以下设置仍然保存在浏览器的全局 localStorage：

- 背景图片；
- 背景亮度；
- 背景模糊；
- 遮罩强度；
- 图片轮换列表；
- 轮换开关；
- 轮换间隔。

这意味着同一浏览器切换用户时，后登录的用户会看到前一个用户的背景配置。

当前采用 localStorage 作为背景配置存储是可以接受的，但应该至少改为：

```text
nekolinic:preferences:{user_id}:background
```

如果将来需要多设备同步，再把这些字段放入 `user_preferences` 表。

---

### 7. 当前上传背景图的存储方式不适合正式部署

背景图片直接写入：

```text
frontend/public/backgrounds
```

相关代码：

[backgrounds.py](D:/Project%20Repositories/reNekolinic/app/api/v1/endpoints/backgrounds.py)

开发环境这样做很方便，但正式部署时会遇到：

- 容器重启后文件丢失；
- 多实例部署时各实例文件不一致；
- 无图片备份；
- 无清理策略；
- 无 EXIF 清除；
- 仅检查扩展名和 MIME，不验证真实图片内容；
- 上传目录与前端构建目录耦合。

当前阶段可以保留，但正式部署前需要改为：

- 独立持久化目录；
- 或对象存储；
- 数据库只保存图片元数据；
- 上传内容做真实图片解析和大小限制；
- 删除操作记录审计。

---

## 五、数据库和迁移方面的欠缺

### 1. 当前开发迁移已经收敛为基线加兼容修订

当前文件为：

```text
0001_initial_baseline.py
0002_retail_returns.py
0003_prescription_groups.py
0004_drug_injection_role.py
0005_printing.py
0006_patient_age.py
0007_return_review.py
```

`0001` 创建完整开发 schema；`0002` 仅为已经存在的开发数据库放宽 `patient_returns.patient_id`，以支持没有患者绑定的零售退货。新数据库和重置后的开发数据库统一执行 `alembic upgrade head`。正式发布后，每一次 schema 变化都必须保留新的增量迁移，不能重写或删除已经应用的 revision。

---

### 2. 缺少迁移升级/降级测试

目前主要测试的是业务接口和数据库工作流，但还应补充：

- 空数据库执行 baseline；
- 已有数据库升级到最新版本；
- 迁移后触发器是否存在；
- UUIDv7 字段是否正确；
- 迁移 downgrade 是否至少能安全失败；
- 新建数据库和已有数据库最终 schema 是否一致。

---

## 六、测试覆盖还可以明显加强

当前测试已经覆盖了较好的主流程，但以下场景仍不足：

### 安全与权限

- doc/nurse/admin 的完整权限矩阵；
- permission override 后的实际接口访问；
- 停用用户后旧 access token 是否还能访问；
- 密码修改后旧 access token 的行为；
- logout 后 access token 的行为；
- 未登录访问所有业务接口；
- 直接访问 `/audit` 的 403 页面。

### 并发与事务

- 两个请求同时确认处方抢最后库存；
- 两个请求同时入库；
- 同一个采购请求重复提交；
- 多批次库存调整死锁；
- 发药中途失败时所有批次是否恢复；
- 取消处方和确认支付并发执行。

### 前端

目前没有看到完整的浏览器级自动化测试，建议后续增加至少一条核心 E2E：

```text
登录
→ 患者
→ 新建患者
→ 添加病历
→ 开 draft 处方
→ 确认处方
→ 登记支付
→ 确认支付
→ 药房发药
→ 验证库存和状态
```

还应覆盖：

- 刷新页面后会话恢复；
- access token 过期自动刷新；
- 无权限页面；
- 患者和处方列表滚动；
- 审计无限加载；
- 背景图库上传、多选、删除、轮换；
- 深色主题和中英文切换。

---

## 七、一些可以后置的功能

这些不是当前必须立即补齐的，可以在核心稳定后实现：

- 退款和支付冲正；
- 采购附件；
- 供应商主数据；
- 库存盘点单；
- 过期药批量处理；
- 处方打印和 PDF；
- 医保接口；
- 操作报表和财务汇总；
- 登录失败次数限制；
- 多设备会话管理；
- 对象存储；
- 复杂的字段级脱敏；
- 多租户和组织级权限。

## 我的总体判断

目前项目没有发现必须立即推翻架构的严重问题，核心架构可以继续沿用，前端也可以继续开发。

但在进入“可被真实工作人员使用”的阶段前，我建议先补这六项：

1. 缩短 access token 有效期，明确 logout 和停用用户的失效语义；
2. 后端强制采购入库只创建新批次；
3. 为采购入库增加幂等处理；
4. 统一批量库存操作的 UUID 锁顺序；
5. 修复 `updated_at` 自动更新；
6. 增加前端按钮级权限和请求错误状态。

之后再做：

- 迁移归一为 baseline；
- OpenAPI 类型生成；
- 前端页面拆分；
- i18n 和 guideline 编码清理；
- 背景配置按用户隔离；
- 并发测试和浏览器 E2E 测试。

所以结论是：可以继续前端开发，但不建议现在就把项目标记为“后端已完成”或投入正式环境。最值得优先处理的是 token 失效、采购幂等、锁顺序和前端权限显示这四个问题。

> 以上“总体判断”和其后的优先级列表是早期开发阶段的评估记录，不是当前实现清单。当前代码已经完成其中多项基础修复，以下状态说明具有更高优先级。

## Superseding Current Status

- access token 默认有效期为 30 分钟；refresh token 会轮换，logout、密码修改和停用用户会撤销 refresh 会话。
- 采购入库只接受 `new_batch`，批量库存写操作按 UUID 顺序锁定；`updated_at` 由统一 SQLAlchemy `onupdate` 负责。
- 处方和零售单共用 FEFO、付款确认、发药、退款和 workflow 基础服务。患者退药按剩余可退数量校验，并要求逐项选择 `RESTOCK` 或 `DISPOSE`；供应商退货同样不能超过剩余数量。
- 审计业务操作使用 `workflow_events` Header 与 `audit_logs` Detail，审计页仅管理员可访问并支持 CSV 导出。系统运行日志是 `logs/NekolinicLogs-YYYY-MM-DD.log` 日志文件列表和下载，不再是按级别分页的逐条日志表。
- 工作台待办卡片点击即可进入目标业务详情，前端不再显示领取或处理按钮；进入工作台路由时会重新获取任务列表，SSE 只承担即时刷新信号。
- 病历草稿仅在当前会话内存中按患者和病历区分。新病历手动保存，已有可编辑病历变更后延迟一秒自动保存；历史或已锁定病历只读，锁定病历通过 Addendum 追加。
- 药品可售量统一使用 /inventory/drug-summary 跨批次汇总，禁止按批次列表首页推算。过期预留须重新分配并再次核对。退药申请待审核时不入库，通过后才按所选方式上架或报损。
- 订单、支付、发药与退费完成后使用 invalidateOrders 同步跨页面缓存；纯库存变更使用 invalidateStock。

Remaining engineering backlog should be tracked as separate work items rather than copied into the current interaction contracts: OpenAPI-generated client types, feature-level component extraction, browser E2E coverage, durable object storage for uploaded backgrounds, and production retention/backup policies.
