# 人行缓坡积雪消退延迟补测

静禾社区养护站八人冬季观测班，管理六个普通人行缓坡测试区的纯后端工作流。观测班用固定摄像刻度和人工复测记录积雪消退到半覆盖所需分钟。平均用时淹没慢消退尾部，极少记录的典型时段常被跳过，同一区段多个相近候选又会造成重复录像核查。按异常消退概率交接待补测区段和监测窗口，在容量内优先覆盖不同区段的慢消退样本。

## 本机启动

```bash
cp .env.example .env
python3 -c 'import pathlib,secrets; p=pathlib.Path(".env"); s=p.read_text(); p.write_text(s.replace("replace-with-a-random-string-of-32-or-more-characters",secrets.token_hex(32))); p.chmod(0o600)'
docker compose up -d --build --wait
curl --fail http://127.0.0.1:18313/healthz
curl --fail http://127.0.0.1:18313/api/workflow
```

直接访问 API 使用端口 19313，通过网关使用 18313，PostgreSQL 映射至 17813。所有对外端口绑定到回环地址。`/openapi.json` 提供请求与响应结构。Redis、PostgreSQL、API、后台作业和 Nginx 网关各自带健康检查。

首次启动会按 `SEED_DEMO=true` 准备 `jinghe-snow-melt-checks-J9.csv` 的合成观测及三种角色。可在容器里执行 `docker compose exec -T backend python -m scripts.seed_demo` 重跑装载。密码 `Local-snow-2026!` 仅供本地演示。非演示部署应设置独立的 `JWT_SECRET` 和 `POSTGRES_PASSWORD`，禁用 `SEED_DEMO`，并按部署环境配置 TLS。手工清理使用 `docker compose down`。只有明确要清除本地数据时才加 `-v`。

| 用户 | 角色权限 |
|---|---|
| analyst | 导入观测、提交计算、浏览并下载已发布产物 |
| reviewer | 审核门槛、记录最终结论、读取审计、下载已发布产物 |
| reader | 查看观测、运行摘要和已发布产物 |

## 按班次交接

1. 分析员在 08:30 从 `POST /api/auth/login` 获得令牌。
2. 值班员通过 `GET /api/walking-ramp-snow-melt-trials` 定位 `jinghe-snow-melt-checks-J9.csv`。自有批次通过 `POST /api/walking-ramp-snow-melt-trials` 以名称和 JSON 行导入。
3. 通过 `POST /api/runs` 提交 `dataset_id` 及可选 `parameters`。重复请求复用 `Idempotency-Key`。
4. 运行从 `queued` 进入 `running`，最终保存 `succeeded` 或 `failed`。使用 `GET /api/runs/{id}` 获取结果。该结果的 `handoff.review_ids` 列出待复核项。
5. 审核员检查 POT 广义帕累托尾部拟合 指标 `holdout_tail_calibration_gap`。门槛为 ≤ 0.36，低质量输出只能拒绝。
6. 审核员向 `PUT /api/runs/{id}/review` 写入 `approve` 或 `reject` 及说明。
7. 下游从 `GET /api/runs/{id}/release` 取带输入 SHA-256 的发布清单，并从同前缀的 `release.csv` 获取观测级或特征级交付。

登录请求样例

```bash
curl --fail http://127.0.0.1:18313/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"analyst","password":"Local-snow-2026!"}'
```

后续请求需提供 `Authorization: Bearer <access_token>`。读接口使用 `limit`、`offset` 分页。数据名称在同一工程内唯一，重复上传相同内容返回同一批次 ID。

## 容量约束交接

审批通过后，`GET /api/runs/{id}/release/slope-remeasurement-rounds?capacity=5` 生成本班次计划。
容量接受 0–500 的整数。容量为 0 时交接项为空，同时保留本批的需求摘要。下游可用返回的输入 SHA-256 定位源批次。

首次生成即持久化当轮窗口，之后同 `run_id` 与容量的请求原样回读，不随后续轮次改变。响应中的 `basis` 给出开拍依据（发布 ID、输入 SHA-256、审核结论与尾部拟合诊断），`items` 给出实际覆盖时段。已交接窗口的时段与占额照旧：后续轮次先扣除已占名额，同区段能接上既有窗口（时段相交或首尾相接）的候选作为续拍并入该窗口、不另占名额，接不上的用剩余名额另排。`GET /api/walking-ramp-snow-melt-trials/{dataset_id}/remeasurement-windows` 按批次回读全部已交接窗口。

养护员记录普通缓坡测试区积雪开始观测的厚度和消退至半覆盖的分钟数。导入 `jinghe-snow-melt-checks-J9.csv` 对应的 JSON 后，领班审核能否发布针对慢消退时段的测试复测窗口。样本覆盖六个区段和三种遮挡描述。

固定种子划出五分之一留出记录。以拟合集用时分位数为 POT 阈值，广义帕累托拟合超额分钟，位置参数固定为 0。尾概率为拟合超阈占比乘以超额条件生存函数。放行指标取两类误差的最大值，分别为留出与拟合超阈频率的差，以及留出条件概率积分变换在 0.25、0.50、0.75 处的累积比例与理想均匀比例的差。阈值下的行保留原用时，尾概率为空。超过阈值的拟合或留出观测不足、超额离散过少，或参数落于允许范围之外时，要求补采。该模型按测试批次整体拟合，遮挡和积雪初始深度供复测对照。

`capacity` 计一次重新布设观测的测试复核窗口，优先给不同区段，再覆盖不同遮挡条件。同优先级按尾部稀少度排序。窗口从先前用时前 12 分钟开始，到后 12 分钟结束，以新一次观测开始时刻为零点。发布给养护观察班，用于填补时段数据。

验证容量 0、5 和全部候选，检查区段覆盖计数和窗口起止，再把测量时长设置成同一个值，以验证不足拟合数据的失败行为。

## 右删失与补录

停测时积雪未化到半覆盖的记录按右删失处理：导入时置 `melt_complete=false`，用时为停测时刻的下界。阈值与超阈占比改用 Kaplan-Meier 估计，广义帕累托拟合中删失超额以生存函数项进入似然，留出校准只取完整观测。删失行的尾概率按停测时刻计，属保守上界。无删失记录时估计量与原先一致。

晚到的实测记录通过 `POST /api/walking-ramp-snow-melt-trials/{dataset_id}/supplements` 补录：每行 `id` 必须对应批次内一条仍为删失的记录，区段与遮挡须与原记录一致，且 `melt_complete=true`。补录整行替换同次删失记录并更新批次校验和，留出归组只按 `id` 划分，故照旧不变。补录与开拍并发时按确认先后生效（补录对批次行加排他锁，运行领取时加共享锁）；未开拍的运行领取时读到补录后的数据重拟，校准达标后按尾概率重排，已开拍运行的报告与已交接窗口不受影响。

## 观测与算法

每行均需提供批次内唯一的 `id`。范围、参数默认值和错误由 `/api/workflow` 与 API 共同约束。

| 字段 | 输入范围 |
|---|---|
| `ramp_sector` | 类别字符串 |
| `exposure` | 类别字符串 |
| `elapsed_minutes` | 1–1440 |
| `starting_snow_cm` | 0.5–60 |
| `melt_complete` | 布尔，默认 `true`；`false` 表示停测时未达半覆盖（右删失） |

调优字段为 `tail_quantile`。可查阅 `backend/src/domain/algorithm.py` 中的拟合、指标和导出字段。`fixture.py` 固定模拟数据随机种子，作业保存输入哈希及算法参数。演示数据用于验证代码和交接流程，门槛为该模拟团队的验收设置。

## 源码

- `backend/src/domain/` 定义观测、算法、复核门槛和样本。
- `backend/src/routes/`、`schemas/`、`services/`、`models/` 分别处理 HTTP、数据结构、业务和查询。
- `backend/src/worker.py` 执行后台任务。PostgreSQL 保存队列和领取租约，Redis 加速唤醒并执行请求配额。
- `backend/migrations/` 保存数据库约束。角色、作业状态及审核枚举同时见 `backend/src/enums.py`。

本地开发使用 Python 3.11.2，容器构建时验证补丁版本。安装 `backend/requirements.txt` 并设置 `DATABASE_URL`、`REDIS_URL`、`JWT_SECRET` 后，在 `backend/` 执行 `uvicorn src.app:app` 及 `python -m src.worker`。也可以直接通过 Compose 验证完整工作流。

License: MIT
