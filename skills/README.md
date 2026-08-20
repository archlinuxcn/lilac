# lilac Skill（AI 辅助打包配置）

单个 skill 覆盖 lilac 打包配置的**编写**与**运行理解**：
```
skills/
├── README.md                  # 本文件：定位、用法、维护说明
└── lilac/                     # 唯一 skill：配置生成/维护 + 运行原理 + 速查
    ├── SKILL.md               # 运行原理速览 + BuildReason 诊断 + 配置生成工作流 0→5 + 典型故障
    └── references/
        └── config.md          # 唯一权威速查：§1 字段 / §2 API / §3 模块变量 / §4 update_on 全 source+别名+选型+配方 / §5 仓库级配置 / §6 自纠错 / §7 故障速查 / §8 扩展 SOP
```

## 用法
| 场景 | 做法 |
|---|---|
| 「根据 PKGBUILD 生成 / 修正 lilac.yaml」 | 加载 `lilac`，走 SKILL 步骤 0→5 |
| 「update_on 某 source 怎么写 / tag 选型」 | `references/config.md` §4（§4.1 tag 策略、§4.2 全量 source+别名目录、§4.4 选型表、§4.5 update_on_build、§4.6 多 source/split、§4.7 soname、§4.8 配方 1-5） |
| 「依赖解释器/库，alias 怎么配」 | `references/config.md` §4.2 别名目录 + SKILL 步骤 2 第 3 项 |
| 「字段是否合法 / lilac.py 能用哪些函数」 | `references/config.md` §1–§3、§5、§6 自纠错表 |
| 「lilac 怎么运行 / 为何不触发更新」 | SKILL 运行原理 + `references/config.md` §7 |
| 「为何触发了构建 / 误触发排查」 | SKILL BuildReason 诊断（`nomypy.py` 7 类构建原因） |
| 「手动构建某个包 / 产物没进仓库」 | `lilac <pkg>`（位置参数）+ `references/config.md` §5、§7 #13 |
| 「构建失败如何排查（soname/超时/AUR 校验等）」 | `references/config.md` §7 故障速查 |

> **决策不依赖仓库风格**：按上游真实形态驱动，对任何 lilac 仓库通用。
> **只写规则与字段契约，不写具体包版本快照**：实际 tag 形态由决策引擎 `git ls-remote` 实查后生成；易变量以 `lilac2/*` 源码与 `schema-docs/` 为权威源。

## 工程实战要点（面向 AI agent）
1. **新包接入**：取 PKGBUILD → 走 SKILL 0→5，产出最小配置 → 提醒放入仓库正确目录。
2. **配置修正**：先读现有 lilac.yaml，对照 `references/config.md` §6 与当前上游真实 tag 形态改，不整体重写。
3. **拿不准 tag 形态**：`git ls-remote --tags` 实查，不靠猜。
4. **alias 生成**：扫 `depends`/`makedepends`，解释器/运行时惯例必配；库命中 `references/config.md` §4.2 目录用「别名键」（openssl→libssl/libcrypto、boost-libs→boost）；目录外冷门 so 才手写 alpm（SKILL 步骤 2 第 3 项）。
5. **CLI 操作**：`lilac <pkg>`（位置参数；`<pkg>:<name>` 仅作构建理由标记）；产物收尾不归 lilac（外部 `archrepo2`/`postrun`）。
6. **安全**：secret 走 `~/.lilac/nvchecker_keyfile.toml` 与 `~/.lilac/config.toml`（仓库根 `config.toml.sample` 是模板，须复制过去），绝不进包级 `lilac.yaml`；不替用户执行构建命令，禁止拼接/exec 不可信 PKGBUILD 内容，仅取数/校验命令进 `run_protected`（详见 `references/config.md` §2 安全）。

## 维护与更新（自更新）
技能随 lilac2 升级更新，遵循 `references/config.md` §8「扩展 SOP」；按下表从源码变更定位需更新小节（权威映射见 §8）：
| lilac2 源码变更 | 需更新 |
|---|---|
| `lilacyaml.py` / `typing.py` / `schema-docs/` | `references/config.md` §1 + SKILL 步骤 0/3/5 |
| `api.py` | `references/config.md` §2 / §3 |
| `aliases.yaml` | `references/config.md` §4.2、§4.7 |
| `nvchecker.py` / `nomypy.py` | SKILL 运行原理 + `references/config.md` §7 |
| `worker.py` / `cmd.py` / `pkgbuild.py` | SKILL 运行原理 + `references/config.md` §7 |
| `building.py` / `db.py` / `scripts/` | SKILL 运行原理核心结论 6（产物收尾） + `references/config.md` §5、§7 |
| `lilac2/l10n/*/mail.ftl` | `references/config.md` §7（以**类型**为准） |
| `update_on` 新增 source/别名/tag 策略/pre_build 配方 | `references/config.md` §4（§4.2/§4.6/§4.8）+ SKILL 步骤 1/2/3 |
| 仓库级配置项 / `config.toml.sample` / `docs/*.rst` | `references/config.md` §5「部署与运维前置速查」 |
**扩展新 source 与验证**：① 按 `references/config.md` §8 追加写法并更新选型表（§4.4）；② 对照 `lilac2/aliases.yaml` 与 nvchecker 文档，必要时抽真实包走 SKILL 步骤 1→2 实查上游 tag；③ 按 `references/config.md` §7 #1 诊断骨架复现 nvchecker 产出并与真实 lilac.yaml 比对。测试：仓库 `tests/` 跑 `pytest`；字段改动优先查 `schema-docs/`；改动后按 skill 规范自查 frontmatter 与交叉引用，并对照 `references/config.md` 核对字段契约与章节编号。
