# Fitness Assistant Learning

基于 FastAPI 的健身助手后端，提供邮箱验证码、注册登录、JWT 鉴权和 AI 健身计划生成，使用 MySQL 持久化用户数据，使用 Redis 保存验证码、限流状态和计划缓存。

本项目用于学习异步 Web 开发、数据库分层、Redis 缓存与大模型应用集成。生成的健身与饮食建议仅供参考，有疾病、伤病或特殊营养需求时应咨询专业人员。

## 功能与技术栈

- 用户认证包括邮箱验证码、注册、密码哈希与 JWT 登录。
- Redis 保存验证码、发送间隔、失败计数和临时封禁状态。
- AI 计划生成使用 Ollama，包含 JSON 提取、Pydantic 校验、超时控制和失败重试。
- 程序计算 BMI、BMR、TDEE 和营养目标，并注入模型提示词。
- 计划接口使用 Redis 缓存和分布式锁，缓存有效期带随机偏移。
- 后端采用 FastAPI、SQLAlchemy 异步会话、aiomysql、Alembic、Redis、FastAPI-Mail 和 LangChain。

## 目录结构

```text
Fitness_Assistant/
├── app/
│   ├── main.py                 # FastAPI 应用、路由注册及原有演示接口
│   ├── api/
│   │   ├── dependencies.py     # 数据库会话和邮件依赖注入
│   │   └── routes/
│   │       ├── auth.py         # 验证码、注册、登录接口
│   │       └── plan.py         # 计划接口、缓存与分布式锁
│   ├── core/
│   │   ├── config.py           # 项目根路径与 .env 加载
│   │   └── security.py         # JWT 创建、验证与当前用户依赖
│   ├── db/
│   │   ├── base.py             # ORM 基类和约束命名
│   │   └── session.py          # 异步数据库引擎与会话工厂
│   ├── integrations/
│   │   ├── mail.py             # SMTP 邮件客户端工厂
│   │   └── redis.py            # Redis 客户端
│   ├── models/
│   │   └── user.py             # User、EmailCode 数据表模型
│   ├── repositories/
│   │   └── user.py             # 用户及邮箱验证码数据库操作
│   ├── schemas/
│   │   ├── common.py           # 通用响应
│   │   ├── user.py             # 注册、登录与用户数据结构
│   │   ├── plan.py             # 计划请求与响应
│   │   └── agent.py            # 模型输出结构及校验
│   └── services/
│       ├── agent.py            # 模型调用、提示词、JSON 校验与重试
│       └── metrics.py          # 身体指标计算与提示词事实数据
├── alembic/                   # 现有迁移脚本，版本历史保持不变
├── tests/                     # 单元测试和模型输出回归检查
├── docs/requests.http         # HTTP 请求示例
├── .env.example               # 环境变量示例，无真实凭据
├── alembic.ini
├── requirements.txt
└── main.py                    # 兼容原有启动命令
```

包目录均包含 `__init__.py`。应用内部统一使用 `app.*` 绝对导入。

## 本地运行

准备 Python 3.12、MySQL、Redis、SMTP 邮件账户和 Ollama。在 PowerShell 中克隆仓库。

```powershell
git clone https://github.com/Tropic408/Fitness_Assistant_learning.git
Set-Location Fitness_Assistant_learning
```

创建环境并安装依赖。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

已有 `.env` 时保留原文件。填写数据库、Redis、SMTP 和 JWT 配置，准备好对应外部服务后再启动。模型客户端保持原有 Ollama 配置 `qwen3.5:9B`，需在本地 Ollama 中准备该模型。

```powershell
ollama pull qwen3.5:9B
```

确保 Ollama 服务正在运行。模型名称当前在 `app/services/agent.py` 中配置。DeepSeek 客户端示例保留为注释，填写 API Key 后还需调整客户端代码才能启用。

数据库需先自行创建，以下 SQL 使用与 `.env.example` 一致的数据库名。数据库用户和权限也需自行配置。

```sql
CREATE DATABASE fitness_assistant CHARACTER SET utf8mb4;
```

### 环境变量

| 变量 | 用途 |
| --- | --- |
| `DB_URI` | MySQL 异步连接地址，驱动使用 `mysql+aiomysql` |
| `REDIS_HOST`、`REDIS_PORT`、`REDIS_DB`、`REDIS_PASSWORD` | Redis 连接配置 |
| `JWT_SECRET_KEY`、`JWT_ALGORITHM`、`JWT_EXPIRE_MINUTES` | JWT 密钥、算法和有效期 |
| `MAIL_USERNAME`、`MAIL_PASSWORD`、`MAIL_FROM` | SMTP 账户、授权码和发件人 |
| `MAIL_SERVER`、`MAIL_PORT`、`MAIL_FROM_NAME` | SMTP 服务器、端口和显示名称 |
| `MAIL_STARTTLS`、`MAIL_SSL_TLS` | 按邮件服务商要求选择加密方式 |
| `DEEPSEEK_API_KEY` | 可选，仅用于手动启用 DeepSeek 客户端 |

请勿提交真实 `.env`。JWT 密钥应使用独立生成的随机值，SMTP 密码通常需要使用服务商提供的授权码。环境变量示例仅用于本地配置。

### 迁移与启动

```powershell
python -m alembic upgrade head
python -m uvicorn app.main:app --reload
```

原命令 `python main.py` 和 `python -m uvicorn main:app --reload` 仍然可用。默认监听 `127.0.0.1:8000`，接口文档位于 `/docs`。

## 接口概览

| 方法 | 路径 | 功能 | 鉴权 |
| --- | --- | --- | --- |
| GET | `/auth/code?email=...` | 发送邮箱验证码 | 无 |
| POST | `/auth/register` | 注册用户 | 无 |
| POST | `/auth/login` | 登录并返回访问令牌 | 无 |
| POST | `/plan` | 生成或读取缓存的健身计划 | Bearer Token |
| GET | `/`、`/hello/{name}` | 演示接口 | 无 |
| GET | `/mail/test?email=...` | 邮件发送测试 | 无 |

推荐通过 `/docs` 依次发送验证码、注册、登录，取得 `access_token` 后在 Authorize 中填写令牌，再调用计划接口。

计划请求示例，发送时附加 `Authorization: Bearer <access_token>` 请求头。

```json
{
  "gender": "男",
  "height": 175,
  "weight": 65.5,
  "age": 19,
  "demand": "只有哑铃，每周训练三次"
}
```

身高单位为厘米，体重单位为千克。响应的 `plans` 列表包含 `bmi`、`plan`、`goal`、`reason`、`food_suggestion` 和 `rest`。注册、登录字段及完整响应结构以 `/docs` 为准。

## 测试

```powershell
python -m unittest discover -s tests -v
python -m unittest tests.test_agent_guard -v
```

现有计划生成测试使用模拟模型，不会调用真实 AI 服务。完整 API 联调仍需要 MySQL、Redis、SMTP 和 Ollama。

## 分层与迁移说明

- `api` 接收请求并组织响应，`services` 承载 AI 生成与指标计算，`repositories` 承载数据库访问。
- `models` 定义数据库表，`schemas` 定义接口和模型输出的数据结构。
- `db` 管理数据库基础设施，`integrations` 管理邮件和 Redis，`core` 管理公共配置与鉴权。
- 当前认证流程和计划缓存流程继续保留在原路由中，避免目录整理时改变业务行为。后续随复杂度增长，可将这些流程提取到对应服务。
- Alembic 显式导入 `app.models` 注册所有表，ORM 元数据可独立于数据库引擎加载。
- `.env` 始终从本目录加载，系统环境变量优先。真实 `.env`、虚拟环境与 IDE 配置未迁移。
- 目录重构保留原有接口路径、数据表名、迁移版本、提示词和模型配置。

## 当前限制

- 项目处于学习开发阶段，尚未完成外部服务端到端联调和生产环境加固。
- `/mail/test` 是公开的邮件测试接口，公开部署前应删除或限制访问。
- JWT 代码保留开发用默认密钥，实际运行务必配置 `JWT_SECRET_KEY`。数据库 SQL 日志当前开启，部署前应按需关闭。
- 登录失败计数的首次 `expire` 调用缺少有效期参数，错误密码路径需要后续修复和集成测试。
- 计划锁释放尚未放入 `finally`，异常或部分提前返回时可能等待锁自动过期。
- 身体指标基于固定公式与默认活动系数，不能替代个体化医疗或营养评估。
