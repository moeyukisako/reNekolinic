# Nekolinic

Nekolinic 是面向小型诊所的临床、药房与运营一体化工作台。项目采用 FastAPI + PostgreSQL 作为后端，Vite + React + TypeScript 作为前端，当前处于内部开发阶段，尚未进入正式部署。

## 当前能力

- JWT 登录、`/auth/me` 会话恢复、refresh token 轮换与 logout；
- RBAC 权限模型，权限点和角色默认权限集中维护在 [`app/domain/access.py`](app/domain/access.py)；
- 患者、病历、处方、药品、批次、库存、采购、支付和审计管理；
- 处方状态流转：`DRAFT -> CONFIRMED -> PAID -> DISPENSED`；
- 确认处方时按 FEFO 规则预占库存，发药时按批次扣减；
- 患者退药退费、供应商退货、库存调整、过期处理与调整撤销；
- 支付确认、退款单和平台订单号扩展字段；
- workflow 事件池、待办任务、任务抢占、链式取消和 SSE/Outbox 通知；
- 审计日志保留一年，并采用业务操作 Header 与数据库变更 Detail 的主从结构；
- 中文、英文和日文 `ja-JP` 界面；
- 浅色蓝绿色主题、深色洋红主题和按用户隔离的显示偏好；
- 背景图片上传、图库、轮换、模糊与动态遮罩；
- PostgreSQL 开发 schema 由 `0001_initial_baseline.py` 和兼容性迁移 `0002_retail_returns.py` 组成；正式发布后再从新的迁移版本维护变更。

## 技术栈

### 后端

- Python 3.12+
- FastAPI
- SQLAlchemy 2.x
- PostgreSQL
- Alembic
- Pydantic Settings
- PyJWT
- bcrypt
- Uvicorn

### 前端

- React 18
- TypeScript
- Vite
- React Router v6
- TanStack React Query
- Zustand
- Ant Design
- i18next / react-i18next
- Axios

## 项目结构

```text
reNekolinic/
├── app/
│   ├── api/                  # FastAPI 路由、依赖与 schema
│   ├── application/          # 业务服务、发药服务、workflow 服务
│   ├── domain/               # 权限、领域异常和领域规则
│   ├── infrastructure/       # SQLAlchemy 模型、数据库连接和仓储
│   └── shared/               # 配置、ID、日志等公共能力
├── frontend/
│   ├── src/
│   │   ├── api/              # API client、endpoint 和类型
│   │   ├── features/         # 按患者、处方、药房等领域拆分的页面
│   │   ├── layouts/          # Header、Drawer、应用壳层
│   │   ├── shared/           # 公共组件、格式化和查询状态
│   │   ├── types/            # TypeScript 类型
│   │   ├── i18n.ts           # zh-CN / en-US / ja-JP 字典
│   │   └── styles.css        # 全局主题变量与壳层样式
│   └── public/               # 静态资源和背景图库
├── migrations/
│   └── alembic/versions/
│       ├── 0001_initial_baseline.py
│       └── 0002_retail_returns.py
├── scripts/
│   └── import_icd10.py
├── logs/                         # 本地运行日志，不提交
├── tests/
├── create_admin.py           # 创建或重置开发管理员
├── alembic.ini
├── pyproject.toml
└── README.md
```

更详细的后端约定见 [`guideline.md`](guideline.md)，前端约定见 [`frontendguideline.md`](frontendguideline.md)。

## 环境要求

- Python 3.12 或更高版本；
- Node.js 18 或更高版本；
- PostgreSQL 14 或更高版本；
- Windows、Linux 和 macOS 均可运行，本文命令以 Windows PowerShell/CMD 为例。

## 配置环境变量

复制示例文件：

```cmd
copy .env.example .env
```

至少配置：

```env
DATABASE_URL=postgresql+psycopg://nekolinic:your-password@127.0.0.1:5432/nekolinic
JWT_SECRET=replace-with-at-least-32-random-characters
APP_ENV=development
ACCESS_TOKEN_MINUTES=30
REFRESH_TOKEN_DAYS=30
```

说明：

- `.env` 不应提交到 Git；
- `JWT_SECRET` 应使用随机且不少于 32 个字符的值；
- 当前 access token 默认有效期为 30 分钟；
- refresh token 默认有效期为 30 天，并在刷新时轮换；
- 当前开发环境可以使用本地 PostgreSQL 端口，例如 `127.0.0.1:3999`。

可选的版本更新环境变量：

```env
NEKOLINIC_LATEST_VERSION=0.1.0
NEKOLINIC_RELEASE_URL=https://github.com/moeyukisako/reNekolinic/releases
```

这些变量由 `/api/v1/system/version` 读取，为未来接入 GitHub Release 或内部更新服务预留接口。

## 初始化开发数据库

当前开发环境以 `0001_initial_baseline.py` 为完整 schema 基线，并用 `0002_retail_returns.py` 为已有开发数据库补充匿名零售退货兼容性：

```cmd
python -m alembic upgrade head
```

如果数据库是全新的，Alembic 会按顺序执行两个 revision，创建完整 schema、索引、审计触发器和 PostgreSQL 扩展；`0002` 会允许没有患者的零售退货单。

如果需要清空当前开发数据库，可以只重置 `public` schema：

```sql
DROP SCHEMA public CASCADE;
CREATE SCHEMA public;
```

然后重新执行：

```cmd
python -m alembic upgrade head
```

重要：正式部署后不得重置数据库，也不得修改或删除已经应用的 migration。正式版本的 schema 变更应从新的迁移文件开始维护。

## 创建开发管理员

项目根目录提供幂等脚本 [`create_admin.py`](create_admin.py)：

```cmd
python create_admin.py
```

脚本会创建或重置以下开发账号：

```text
username: devadmin
password: yukisaki39
role: admin
```

如果账号已经存在，脚本会将其恢复为启用的管理员、重置密码并清除权限覆盖。该账号和密码仅用于本地开发，正式部署前必须删除或替换。

## 启动后端

在项目根目录运行：

```cmd
uvicorn app.main:app --reload --port 8000
```

常用地址：

- API 根路径：`http://127.0.0.1:8000`；
- Swagger：`http://127.0.0.1:8000/docs`；
- ReDoc：`http://127.0.0.1:8000/redoc`；
- 服务状态：`http://127.0.0.1:8000/health`；
- 数据库状态：`http://127.0.0.1:8000/health/database`；
- 前端友好的状态接口：`http://127.0.0.1:8000/api/v1/system/health`；
- 版本更新接口：`http://127.0.0.1:8000/api/v1/system/version`。
- 管理员日志文件：`http://127.0.0.1:8000/api/v1/system/logs/files`。

后端在检测到 `frontend/dist` 时可以直接托管构建后的前端，并对前端路由回退到 `index.html`。开发阶段仍建议使用 Vite，因为它提供热更新和 `/api` 代理。

## 启动前端

```cmd
cd frontend
npm install
npm run dev
```

开发地址：

```text
http://127.0.0.1:5173
```

不要直接双击 `frontend/index.html` 或使用 `file://` 打开，因为 React、Vite 模块和 API 代理需要由开发服务器提供。

前端默认通过 Axios 请求：

```text
/api/v1
```

Vite 会将 `/api` 请求转发到 FastAPI。需要自定义后端地址时，可以配置：

```env
VITE_API_BASE_URL=/api/v1
```

## 登录和会话

登录接口：

```http
POST /api/v1/auth/login
```

当前会话流程：

```text
登录
  ↓
access token + refresh token
  ↓
/auth/me 恢复当前用户与 RBAC 权限
  ↓
access token 过期时自动刷新并轮换 refresh token
  ↓
logout 或密码修改后撤销 refresh token
```

前端除登录页外的页面均由路由守卫保护。未登录用户会被送回 `/login`，后端仍然是最终的认证和权限边界。

## RBAC

权限点定义在：

```text
app/domain/access.py
```

API 通过明确的 permission dependency 进行授权，例如：

```python
operator = Depends(require_permission(PERM_INVENTORY_READ))
```

角色只绑定权限集合：

- `doc`：临床、患者、病历和处方相关权限；
- `nurse`：药房、收款、发药、库存操作相关权限；
- `admin`：全部权限，管理员权限不提供取消接口；
- 用户级 permission override 由管理员页面管理。

前端会根据权限隐藏菜单和按钮，但不能将前端隐藏视为安全机制。所有业务接口仍必须在后端进行 RBAC 校验。

## 核心业务规则

### 患者与病历

- 患者使用 UUIDv7；
- 病历绑定患者，不单独作为顶层页面；
- 病历按 `created_at` 和 UUIDv7 时间顺序展示；
- 处方强绑定患者的最新病历，历史病历只读，不提供从历史病历开方的入口；
- 患者合并采用软删除，原记录保留备查，不提供恢复接口；
- 已删除患者不能继续查询或创建新的业务数据。

### 处方

- 只能从患者详情页创建处方；
- 创建处方时要求至少有一个药品明细；
- 数量不能超过可销售库存；
- `DRAFT` 不锁库存；
- `CONFIRMED` 按 FEFO 规则预占库存；
- 取消处方时释放预占；
- 支付确认后进入 `PAID`；
- 发药时按已分配批次扣减库存并记录流水；
- 发药接口需要 `Idempotency-Key`，避免重复扣库存；
- 已发药和未发药处方分别支持不同的退药退费流程。

### 库存与药房

- 库存数量统一使用最小单位整数；
- `quantity_delta_min_unit` 表示库存变化量，不是库存绝对值；
- 采购入库只创建新批次；
- 零售价由药品控制，修改药品零售价会同步该药品所有批次；
- 过期批次不参与可销售库存计算；
- 低库存、无库存和临期库存分别展示；
- 库存调整必须填写原因并生成库存流水和审计记录；
- 库存调整支持在权限允许范围内查询和撤销；
- 发药按照 FEFO 选择最早有效期批次。

### 支付、退款和采购退货

- 现金支付也必须经过“登记收款”和“确认收款”两个阶段；
- 支付宝、微信或聚合支付可以填写平台订单号；
- 患者退药生成与处方关联的退药/退费单；
- 供应商退货生成与采购单关联的供应商退货单；
- 退货数量不能超过剩余可退数量；
- 退款和退货单保留后续财务系统接入所需的金额、渠道和平台字段。

## Workflow 与通知

业务事件保存在：

```text
workflow_events
```

待办任务保存在：

```text
workflow_tasks
```

实时通知通过：

```text
notification_outbox
PostgreSQL LISTEN / NOTIFY
SSE
```

任务支持：

- 待登记支付；
- 待确认支付；
- 待发药；
- 待确认退款；
- 任务领取；
- 并发领取冲突返回 `409 Conflict`；
- 处方取消后自动取消关联待办；
- 前端工作台实时刷新任务列表。

## 审计日志

审计日志只允许管理员查看，保留一年。

主列表查询业务操作：

```http
GET /api/v1/operations/audit-operations
```

展开操作详情：

```http
GET /api/v1/operations/audit-operations/{event_id}/details
```

审计导出：

```http
GET /api/v1/operations/audit-logs/export
```

系统运行日志不是审计日志。应用会在 `logs/` 下按日期自动写入统一的 UTF-8 JSONL 文件，例如 `NekolinicLogs-2026-08-09.log`。设置页的“系统日志”只展示文件名、日期、大小和更新时间，并通过以下管理员接口下载文件：

```http
GET /api/v1/system/logs/files
GET /api/v1/system/logs/files/{filename}
```

INFO、WARNING、ERROR 和 CRITICAL 共用当天文件，目前不设置自动清理期限；正式部署时应由运维策略负责保留和归档。

审计数据会自动移除：

- `password_hash`；
- `phone`；
- `id_card`。

审计上下文由当前请求的操作者和 request ID 设置。没有有效操作者上下文的直接 SQL 不会伪造为用户审计操作。

## 测试

运行不依赖 PostgreSQL 的测试：

```cmd
python -m pytest -q -m "not postgres"
```

运行 PostgreSQL 工作流测试：

```cmd
python -m pytest -q -s tests/test_postgres_workflow.py
```

PostgreSQL 测试会：

- 使用当前 `.env` 数据库；
- 确认 baseline 已应用；
- 测试登录、refresh token、患者、病历、处方、库存、支付、发药、退货、审计和 logout；
- 保留测试数据，便于手动查看数据库。

当前完整测试目标包括：

- RBAC 与未授权访问；
- 处方 FEFO 预占和发药；
- 发药事务回滚；
- 支付确认；
- 退药退费边界；
- 供应商退货边界；
- 库存调整和撤销；
- 审计 Header–Detail 查询；
- 审计 CSV 导出；
- workflow 任务状态和并发领取。

前端构建检查：

```cmd
cd frontend
npm run build
```

## 部署边界

当前项目是开发阶段单体应用：

- FastAPI 负责 API；
- Vite 负责开发期前端；
- 生产构建后 FastAPI 可以托管 `frontend/dist`；
- PostgreSQL 是唯一正式数据库；
- 文件上传目前保存到本地公共目录，正式部署前应改为持久化卷或对象存储；
- 背景图片偏好目前主要保存在按用户区分的 localStorage；
- 审计数据不能通过前端删除或修改；
- 正式部署后必须保留 baseline，并使用新的增量迁移；
- `devadmin / yukisaki39` 只允许用于开发环境。

## 版本与更新接口

版本接口：

```http
GET /api/v1/system/version
```

该接口返回：

- 当前版本；
- 最新版本；
- 是否有更新；
- GitHub 仓库；
- Release 地址。

当前仓库：

<https://github.com/moeyukisako/reNekolinic>

未来可以接入 GitHub Release、内部更新服务或部署平台，而不需要修改设置页面的数据结构。

## 安全提示

- 不要把 `.env`、生产 JWT secret 或真实患者数据提交到 Git；
- 不要在正式环境使用开发管理员账号；
- 不要用前端隐藏按钮代替后端权限校验；
- 不要在正式环境直接执行 `DROP SCHEMA public CASCADE`；
- 不要修改已经发布的 Alembic baseline；
- 不要把患者身份证号、电话、密码哈希写入外部日志或导出文件；
- 部署前应重新审查 CORS、文件上传、反向代理、HTTPS、备份和数据库账号权限。
### Current Development Migrations

The development schema is represented by `migrations/alembic/versions/0001_initial_baseline.py` plus `0002_retail_returns.py`. The first revision creates the complete schema; the second keeps already-created development databases compatible with anonymous retail return documents. Run `python -m alembic upgrade head` for a new or reset database. Once a release is deployed, never rewrite or delete an applied revision; add a new migration for every schema change.

ICD-10 master data is imported from the supplied workbook with:

```cmd
python scripts/import_icd10.py --file 202006071591510274566155.xlsx --version 2020
```

Use `--dry-run` first to inspect the SHA-256 and row count. The importer stores six-character and extension codes, disease names, pinyin search fields, and source version. Medical-record diagnoses must reference an imported code.

Application diagnostics are written as UTF-8 JSONL files under `logs/`, one unified file per day (`NekolinicLogs-YYYY-MM-DD.log`). Administrators can view the available dated files and download them from Settings; INFO/WARNING/ERROR/CRITICAL records share the same file, while audit history remains a separate immutable database concern.
