---
name: lilac
description: 用于 lilac（Arch Linux 仓库自动化打包系统）的包级配置编写、维护与运行原理理解。当用户需要为软件包仓库中的包编写或修正 lilac.yaml / lilac.py、配置 update_on 取数规则或 tag 匹配方式、按依赖配置 alias 别名与 repo_depends 触发重建、排查构建为何触发或不触发、排查构建失败（超时/soname 破坏/AUR 校验/产物没进仓库）、用命令行手动构建指定包、或在 CI 中校验配置时使用。按上游真实形态决策，生成最小、规范、安全、兼容面广的配置。文中的「自纠错、自更新」指技能自身的核对与随 lilac2 升级的维护机制，非软件包自更新。
---

# lilac：配置编写 + 运行理解

一个 skill 覆盖两件事：**① 怎么写 lilac.yaml/lilac.py（操作）② lilac 怎么运行、为何触发/不触发（理解）**。
速查（字段契约、update_on 全 source、别名目录、API、自纠错表、故障速查）见 `references/config.md`（唯一权威速查）；本文保留决策流程、核心结论与排障要点。

## 运行原理速览
lilac 是**两阶段**编排器：`git pull` → **nvchecker** 实时抓每个包的上游版本（即"抓 tag"）→ 与 `oldver` 比对得更新集合 → 叠加 pkgrel/依赖/失败重构建因 → `repo_depends` 拓扑排序 → Worker 构建（`build_prefix='makepkg'` 走 bwrap 沙箱，默认 `extra-<arch>` 走 devtools chroot）并执行 `pre_build`/`post_build` 钩子 → 按需在 `post_build` 内发 AUR（仅当包同步 AUR 时）→ 签名拷贝、`nvtake` 记新 oldver。
**6 条核心结论**：
1. `update_on` 写的是**取数规则**，不是写死版本，每次运行实时计算；nvchecker 三类事件 `updated`/`up-to-date`/`error`（`error` 发邮件且该 source 在 `nvdata` 填 `(None,None)`，其余 source 仍参与比对，不整包剔除）。
2. 构建原因 7 类（`nomypy.py` `BuildReason`，报告可见）：`NvChecker`/`UpdatedFailed`/`UpdatedPkgrel`/`Depended`/`FailedByDeps`/`OnBuild`/`Cmdline`；**失败包无自身变更不因 NvChecker 重试**，详见下「排查"为什么触发了构建"」。
3. **信任边界**：source PKGBUILD 视为不可信外部代码，仅其取数/校验命令用 `run_protected` 进 bwrap；`prepare`/`pre_build`/`post_build` 钩子在 worker 进程可信，切勿在钩子里拼接/exec PKGBUILD 内容（两套隔离参数与沙箱判定见 `references/config.md` §2 安全、§3）。
4. **两层配置 + secret 红线**：包级 `lilac.yaml`/`lilac.py` vs 仓库级 `~/.lilac/config.toml`（仓库根 `config.toml.sample` 只是模板，须复制过去）；取数密钥走 `~/.lilac/nvchecker_keyfile.toml`，`github_token`/smtp 密码等仓库级凭证绝不进包级配置（见 `references/config.md` §5）。
5. **CLI 手动运维**：顶层 `lilac` 脚本无 argparse，命令行参数即包名位置参数——`lilac <pkg>` 构建指定包（连带 `repo_depends`）；`<pkg>:<name>` 后者仅作命令行构建理由标记（`BuildReason.Cmdline`）；无参数 = 全仓库调度。
6. **产物收尾**：lilac **只把包签名后放进仓库目录，不更新 pacman 仓库数据库**（`repo-add`/`archrepo2` 由外部处理，或经 `~/.lilac/config.toml` 的 `postrun` 上传）——「构建成功但仓库没更新」优先查这条（见 `references/config.md` §5、§7 #13）。

> 其余机制权威细节见 `references/config.md`：§3 worker 构建管线与 may_update_pkgrel 窗口、两套 bwrap 隔离参数（§2/§3）、`SkipBuild` 与 `single_main` 边界（§3/§2）、构建历史 db/OnBuild/throttle（§4.5/§5）、顶层调度防护/收尾/日志/remoteworker（§5）。
**排查"为什么不更新"**：nvchecker `up-to-date`（tag 没变）？`error`（发邮件、该 source 填 `(None,None)`）？`prefix` 写错导致版本带 `v` 比不上？`include_regex` 把 tag 全过滤了？`use_max_tag` 与 `use_latest_release` 用反？
**排查"为什么触发了构建"**（`nomypy.py` 的 `BuildReason`，报告里可见）：
- `NvChecker`：nvchecker 检测到版本变化 → 正常触发；`UpdatedFailed`：上次构建失败且本批目录有 git 变更（`failed_prev ∩ changed`）——**失败不无条件重试**。
- `UpdatedPkgrel`：上次运行后**已提交进 HEAD** 的 PKGBUILD `pkgrel` 变更（`git diff` 检出 `+pkgrel=`；不含 worker 内自动 +1，该工作树改动被 `git_reset_hard` 丢弃，除非钩子提交）。
- `Depended`：被下游包依赖且尚无已构建产物（`DEPMAP` 为含 `repo_makedepends` 的完整传递依赖链，随下游包一起进构建集；`db.USE` 时跳过上次失败的依赖）；`FailedByDeps`：上次因缺这些依赖失败、本次依赖已构建完成，连带重建。
- `OnBuild`：命中 `update_on_build`（被依赖包刚构建）；`Cmdline`：被命令行显式指定。据此可快速判断"误触发"是否源于 `repo_depends`/`alias`/`update_on_build` 配置过宽（db/throttle 见 `references/config.md` §4.5/§5）。

## 配置生成工作流
### 步骤 0：收集上下文
**落点铁律**：`lilac.yaml` 是包被 lilac 发现的**必需文件**（`lilac2/lilacyaml.py:35` `iter_pkgdir` 仅遍历含 `lilac.yaml` 的目录）；`lilac.py` 只能与之共存，二者放在 `<repodir>/<pkgbase>/` **同一目录**。只写 `lilac.py` 会被顶层静默忽略，绝不单独产出。
确认：① `PKGBUILD`（必需，无则停下询问；split 包注意 `package()` 多 `pkgname`，推断失败需 `package.list`）；② 维护者（yaml `maintainers` 仅构建失败通知对象，**schema 唯一顶层 `required` 项**（`schema-docs/lilac-yaml-schema.yaml:143-144`），运行时容忍省略并回退、但按规范应填写；可只写 `{github}`；空值会递归继承 `repo_depends` 下游维护者并回退 git log；AUR 上游覆盖需给 `aur_pre_build(maintainers=[...])` 传白名单实参，与 yaml `maintainers` 通知对象独立，详见 `references/config.md` §1/§2）；③ **AUR 策略三态**（决定步骤 2 第 5 项与步骤 4 第 1 项的钩子/白名单实参）：**不同步 AUR** / **同步推送 AUR**（目标打包仓库更新推送到 AUR，需 `update_aur_repo()`）/ **AUR 上游覆盖**（以 AUR 包为上游 `aur_pre_build()` 拉取覆盖，须给 `aur_pre_build(maintainers=[...])` 传白名单实参）；若涉及后两态，追加采集 AUR 页面的 **Last Packager**（若其值为 `'lilac'` 即已被接管，改取 **Maintainer** 栏），作为白名单实参的可信账号来源（而非 yaml `maintainers` 字段，见 `references/config.md` §2 `aur_pre_build`；`source: aur` 与推送独立的边界见步骤 2 第 5 项）；④ 目标仓库现有包列表（探测 `repo_depends`）；⑤ 依赖中的解释器/库（决定 `alias` 条目，见步骤 2 第 3 项）；⑥ 上游版本是否在多个位置需联合判断（决定多 source）；⑦ 目标仓库 `build_prefix` 实值（默认 `extra-<arch>`，很多仓库用 `<repo>-<arch>`，须按现有配置收集，避免按默认生成进错构建环境，见 `references/config.md` §3）。
### 步骤 1：提取 PKGBUILD 信号
> **消歧铁律（多信号同现时用）**：`url` 只是主页，**以"实际下载 tarball 的来源主域"为准**判定 source；先展开 PKGBUILD 变量再匹配。优先级：`pypi.org`/`files.pythonhosted.org`→pypi；`crates.io`→cratesio；`registry.npmjs.org`→npm；`cpan.org`/`metacpan.org`→cpan；`rubygems.org`→gems；`hackage.haskell.org`→hackage；其次 `github.com`→github；`codeberg.org` 等已知 gitea→gitea（带 `host:`）；含 `gitlab`→gitlab（带 `host:`，gitlab.com 也显式写）；`bitbucket.org`→bitbucket；`git+https://` 任意→git。命名约定兜底（仅在变量展开后仍全不命中主域时）：`python-*`→pypi、`perl-*`→cpan、`ruby-*`→gems、`haskell-*`→hackage、`rust-*`/`cargo`→cratesio、`nodejs-*`/`npm-*`→npm；兜底结果**必须实查注册站存在该名**才采用，否则停下问用户。多条信号指向不同 source 时以"下载源主域"裁决，不靠 `url`。主域仅在有可用版本 tag/Release 资产时推导对应生态或 git source；若无干净版本 tag 或资产名需正则提取，改用 `source: regex`，不强行套 `github`/`use_max_tag`。

| 信号 | 推导 |
|---|---|
| 下载源主域为 pypi/cratesio/npm/cpan/gems/hackage | 对应生态 source（见上铁律） |
| 下载源主域 `github.com/<o>/<r>` | `source: github` + `github: <o>/<r>` |
| 下载源为 gitlab/gitea 实例 | `source: gitlab`/`gitea`（均带 `host:`） |
| `source` 含 `#tag=` | pre_build 里改 tag 行（`edit_file`） |
| `pkgname` 以 `-git/-hg/-svn/-bzr` 结尾 | **VCS 包**：`-git` 主流为 `source: github` + `github: owner/repo`（无 tag 策略）+ `pre_build: vcs_update`，版本由 PKGBUILD `pkgver()` 产生（§4.4）；另一形态 `source: vcs` + `vcs: <git url>`（无 `use_max_tag` 时版本为 `1.<count+1>.<rev>`，要 tag 列表才加 `use_max_tag`，仅 git 支持）；按 commit 取数用 `source: git` + `use_commit: true`（配 `branch`/`lilac_throttle`，见 §4.1/§4.2） |
| 上游只在 Releases 发版 | `use_latest_release: true`（非 use_max_tag） |
| 厂商官网/API/目录页，或资产名含版本号（含 GitHub 无干净 tag 的 Releases 资产页） | source: regex（url + 单捕获组正则；上游挡默认 UA 时加 user_agent，见 §4.2/§4.4） |
| 跟随 AUR 已有包 | `source: aur` + `aur: <pkgname>`（跟随 AUR 已有包版本，与推送 AUR 独立，见步骤 2 第 5 项；按实际上游取数选 source，否则回环取自己刚推送的 AUR 版本） |
| `depends`/`makedepends` 含解释器/库 | 生成 `- alias: <别名键>`（`references/config.md` §4.2 判定操作；键≠包名：openssl→libssl/libcrypto、boost-libs→boost） |
| 依赖官方包 soname/ABI 版 | **优先 `- alias: <名>`（§4.2 目录命中即禁用 alpm 写法）**；目录外冷门 so 才手写 `source: alpm`(+`provided`+`strip_release`) 或 `alpmfiles` |
| 依赖**目标打包仓库自产包**版本 | `alpm-lilac`（非 `alpm`） |
| 版本无法自动检测 | `manual: <实际版本号>`（固定版本占位，非每次重建） |
| 依赖仅目标仓库提供的包 | `repo_depends`/`repo_makedepends` |

**三者边界（避免误配）**：① `alias`/`alpm`/`alpm-lilac` 是**取数探测**（让 lilac 感知依赖版本变化以决定是否重建本包）；② `repo_depends` 是**构建顺序**（目标打包仓库包间拓扑，非版本探测）；③ `update_on_build` 是**被依赖包刚构建就连带重建**（依赖提供头文件但 so 未变、或版本归一型时用；schema 建议被引 pkgbase 同时列入 `repo_depends`，但 lilac 按 pkgbase 直接查 pkglog，**不强制校验**）。三者可叠加，互不替代。**禁止**：无法从 PKGBUILD 推断出真实上游（经变量展开+主域判定+命名兜底后仍无果）时停下问用户，不凭空猜 source。
### 步骤 2：决策引擎（核心，可回退）
1. **选 source**（步骤 1 + `references/config.md` §4.4 选型表）。上游版本需**多位置联合判断**（主程序 tag + 子模块/数据版本）时，列多个 `update_on` 条目（多 source）。`-git` 包优先 §4.4 主流形态（`github` + `github: owner/repo` 无 tag 策略 + `pre_build: vcs_update`，版本由 PKGBUILD `pkgver()` 产生），与 `source: vcs` / `git`+`use_commit` 区分。网页取数若上游挡默认 UA 加 `user_agent`；登录态或需脚本取数用 `source: cmd`，勿误落 `manual`（`manual: <实际版本号>` 是固定版本占位，见 §4.2/§4.4）。**空值键注意**：`vcs:` 与布尔键须整键省略（见步骤 3）。
2. **判定版本取法**：`use_max_tag` / `use_latest_tag` / `use_latest_release` / `prefix` / `include_regex` / `exclude_regex` / `from_pattern`→`to_pattern`。`use_max_tag` 按 `pkg_resources.parse_version` 排序取最大、**不保证上游时序**（字母后缀/预发布可能被误判），**仅 tag 为干净 semver 且与发布资产一致时用**，否则用 `use_latest_release`/`include_regex`。**必须主动实查，不靠猜**：对 git/github 上游执行 `git ls-remote --tags <url>`（或 Releases API）确认真实 tag 形态，确保产出 Arch 合规 `x.y.z`（无 `v` 前缀、无预发布后缀）；模拟/复现产出版本（前置：取数密钥 keyfile 与 `~/.lilac/oldver` 就绪，调用 `_gen_config_from_lilacinfos(infos)` 生成 `~/.lilac/nvchecker.toml` 配合 keyfile 跑 `nvchecker` 观察每源事件与产出版本，确认无 `error` 且版本单调合规）的 `--keyfile` 命令骨架见 `references/config.md` §7 #1。
3. **别名探测（核心；命中优先用 alias，禁手写 alpm）**：扫 `depends`/`makedepends`——① 解释器/运行时（python/ruby/perl/lua/r 模块包）**惯例必配**对应 `alias`（主.次版本升级触发模块包全量重建）；② 链接的 so/库包命中 `references/config.md` §4.2 的 20 个别名目录 → 写 `- alias: <别名键>`（键≠包名，见步骤 1 表与 `references/config.md` §4.2）。**禁止手写 `source: alpm` + `provided` + `strip_release`**（alias 是 alpm 的封装，已含仓库验证参数）；目录外冷门 so 才退回手写，目标打包仓库自产包用 `alpm-lilac`；纯可选运行时、不链接该 so、无 ABI 跟随需求**不配**（避免无谓重建）。**soname 版本化 provides（见 `references/config.md` §4.7）**：本包自己提供 `.so`（库包）时 `provides` 应写版本化（`libfoo.so=1`），`add_provides()` 同样传版本化串；`check_library_provides()`（`lilac2/api.py`）是 **opt-in 校验函数**，worker 不会自动调用，仅 `post_build` 显式调用时才拦截未版本化 `.so`，但版本化是 Arch 规范良好实践；下游用 `alias` 触发重建与此独立。
4. **repo_depends 探测**：仅目标仓库提供、Arch/AUR 无此包的依赖 → `repo_depends`（仅构建期则 `repo_makedepends`）；split 包精确指定产出用 `- <pkgbase>: <pkgname>`。
5. **AUR 发布探测（仅当步骤 0 ③ 选「同步推送 AUR」或「AUR 上游覆盖」）**：`source: aur` 是跟随 AUR 上已有包的版本；推送到 AUR 由 `update_aur_repo()` 完成，二者独立，按实际上游取数选 source（否则会回环取自己刚推送的 AUR 版本）。同步推送 AUR → 内联 `git_pkgbuild_commit()+update_aur_repo()` 提交目标打包仓库并推送 AUR；`post_build: aur_post_build` 不等价于 `git_pkgbuild_commit()+update_aur_repo()`——仅用于 AUR 上游覆盖场景收尾本地 git 索引（清理/提交，依赖 `aur_pre_build()` 设置的 `_g.aur_pre_files`/`_g.aur_building_files`，见 `references/config.md` §2）、不推送 AUR（推送仍由 `update_aur_repo()` 完成）；AUR 上游覆盖须给 `aur_pre_build(maintainers=[...])` 传与步骤 0 ③ 采集的 AUR Last Packager／Maintainer 相符的白名单实参（与 yaml `maintainers` 通知对象独立，见 `references/config.md` §2）。
6. **特殊字段**：独立 `_tagname=`/`_ver=` 变量 → `edit_file('PKGBUILD')` 替换；超时风险大 → 提示 `time_limit_hours`；自定义 chroot 前缀 → `build_prefix`。
### 步骤 3：生成最小 lilac.yaml
只写必要字段，按需从下列**完整拼装模板**取用槽位（占位符按需删减；tag 仅当干净 semver 且与发布资产一致时用 `use_max_tag`，否则 `use_latest_release`/`include_regex`，见步骤 2 第 2 项）。文件落在 `<repodir>/<pkgbase>/lilac.yaml`：
```yaml
maintainers:                     # 构建失败通知对象，见步骤 0②、references/config.md §1（schema 唯一顶层 required）
  - github: <user>
    email: <email>
update_on:
  - source: github               # 按步骤 2 第 1/2 项选 source 与 tag 策略
    github: <owner>/<repo>
    use_max_tag: true
    prefix: v
  - alias: <alias-key>           # 按步骤 2 第 3 项：依赖解释器/库时追加，命中 §4.2 别名目录
repo_depends:                    # 按步骤 2 第 4 项：仅列目标打包仓库提供的依赖（构建顺序）
  - <pkgbase>                    # 或 - <pkgbase>: <pkgname>
# build_prefix: <prefix>         # 可选：按步骤 0 ⑦ 实值填写（如 <repo>-<arch>），默认 extra-<arch>
post_build_script: |             # 通常需要，否则顶层 git_reset_hard 丢弃 PKGBUILD/pkgrel 工作树改动
  git_pkgbuild_commit()
  # 同步推送 AUR 时再追加 update_aur_repo()（见步骤 2 第 5 项）
```
- **非 AUR 同步的最小 post_build**：不同步 AUR 也通常需要 `post_build_script: |` + `git_pkgbuild_commit()` 提交 PKGBUILD/pkgrel 改动（含 pkgrel 自动 +1），否则顶层 `git_reset_hard` 会丢弃工作树改动；真实包常见仅 `git_pkgbuild_commit()`（不调 `update_aur_repo()`）。
- **钩子的两种等价写法**（`references/config.md` §1）：`*_script` 内联脚本可直接用 api 函数与 `_G`，无需 import；引用名则必须由 `lilac2/api.py` 解析。**pre/post 槽可独立混用**（如 `pre_build: vcs_update` + `post_build_script: |`），各槽二选一即可（同时写不报错，但优先级取决于 YAML 键顺序，见 §1）：
| 槽 | 写法 A（内联脚本） | 写法 B（引用 api 函数名） |
|---|---|---|
| pre | `pre_build_script: \|` + `update_pkgver_and_pkgrel(_G.newver)` | `pre_build: pypi_pre_build` |
| post | `post_build_script: \|` + `git_pkgbuild_commit()` + `update_aur_repo()` | `post_build: pypi_post_build` |
> 适用范围：`update_pkgver_and_pkgrel(_G.newver)` 仅适用于 PKGBUILD 直接写 `pkgver=` 的包；`_tagname` 派生型与派生 tag 映射见 `references/config.md` §4.8（配方 1、配方 4）。**勿混淆** `aur_post_build` 与 `update_aur_repo()`，见步骤 2 第 5 项。
- 默认可省字段不写（`managed`/`staging`/`allowed_workers`/`time_limit_hours`）。
- `update_on` 内除 `to_pattern` 外的空值键会被填充为包目录名（`pkgbase`）（`nvchecker.py` `_gen_config_from_lilacinfos` 兼容逻辑，**只遍历条目中已存在的键、不新增键**），不只是 `<source-type>:` 键，不必重复写；仅当目录名 ≠ 上游仓库名时必须显式写（如目录 `foo-git` 对应上游 `owner/foo`）。**但 `vcs:` 留空会变成 pkgbase 破坏取数、布尔键如 `use_max_tag:` 留空会变真值——这两类须整键省略（勿留空）**（见 `references/config.md` §1）。
- **多 source**：列多个 `update_on` 条目即可；多 source 时版本以列表传递——`_G.newver`/`_G.oldver` 仅取第一个 source，`_G.newvers`/`_G.oldvers` 与条目**顺序一一对应**，pre_build 逐源处理用后者。**触发语义**：nvchecker 结果按 `pkgbase` 聚合，**任一** source 的 `oldver != newver` 即整包进 `nv_changed`（生成 `NvChecker` 原因），非逐 source 独立进集；某 source 的 `error` 发邮件且该 source 在 `nvdata` 填 `(None,None)` 占位，其余 source 仍参与比对。
- 版本 `-` 转 `_` 分两类：PKGBUILD 直接写 `pkgver=` 时用 source 级 `from_pattern`/`to_pattern`；PKGBUILD 用独立 `_tagname` 派生 pkgver 时走 pre_build 配方（`references/config.md` §4.8，勿用 `from_pattern` 污染 `_G.newver`，勿用 `update_pkgver_and_pkgrel` 覆写 `pkgver=` 行）。
- `repo_depends` 只列目标仓库提供的包（写 `- <pkg>` 或 `- <pkgbase>: <pkgname>`）；**这是编写约束**，运行时无存在性校验（`packages.py` 直接拼 `<repodir>/<pkgbase>/<pkgname>` 路径）；缺失时 lilac 逐包向维护者发 nonexistent-deps 邮件（列直接/间接缺失项）但**不中止本轮**（见 `references/config.md` §5、§7 #5）。
### 步骤 4：生成 lilac.py（仅当 yaml 无法表达）
**生成阈值**：仅当内联 `*_script` 与 api 函数引用**均无法表达**时才写 `lilac.py`，否则只用 yaml（yaml 能表达的全部用 yaml）。下列四项均有 yaml 等价写法，**均非必须写 `.py` 的理由**：
1. `aur_pre_build()`（AUR 上游覆盖）→ 内联 `pre_build_script: |` 调用 `aur_pre_build(maintainers=[...])`（白名单来源见步骤 0 ③、`references/config.md` §2）；
2. `edit_file` 改独立 tag 变量（`_tagname=`/`_ver=`）或逐源改写 PKGBUILD 段（多 source 时 `_G.newvers[i]`）→ 内联 `pre_build_script: |`（脚本内可直接用 `edit_file` 与 `_G`）；
3. `add_into_array`/`pypi_pre_build`/`mediawiki_pre_build`/`download_official_pkgbuild` 等 → 无参或默认参数即可用时引用 api 函数（如 `pre_build: pypi_pre_build`）；需传参（如 `mediawiki_pre_build(name, mwver, desc, license)`、`download_official_pkgbuild(name)`）或组合 `add_into_array` 调用则用内联 `pre_build_script: |`；
4. 自定义 `prepare()`（仅返回 str 由 worker 转 `SkipBuild` 触发跳过，状态 skipped；钩子内不可直接抛出 `SkipBuild` 类，见 `references/config.md` §3）→ 内联 `prepare_script: |`，靠通用 `_script` 分支生成 `def prepare():`（见 `references/config.md` §1/§3；**切勿在 yaml 写 `prepare:`**，那只是字符串会导致 TypeError）。
真正需要 `lilac.py` 的情形仅限：需在模块顶层定义复杂辅助函数/类或 import 标准库配合钩子、且不便于塞进内联脚本；此时仍须与 `lilac.yaml` 同目录共存（见步骤 0）。惯例：首行 `#!/usr/bin/env python3`，随后 `from lilaclib import *`，再写 `def pre_build():` 等；api 符号由 `lilaclib` 注入（内联 `*_script` 写法无需 import）。注意 VCS 类 source 下 `_G.newver` 可能是 `version@commit` 格式，需 split 处理。
### 步骤 5：自纠错（必做）
1. **字段自检（见 `references/config.md` §6 自纠错表）**：`maintainers`（见步骤 0②）、`source` 合法与 `github` 格式、`pre_build`/`post_build` 引用函数名存在、`post_build_always` 若引用须带 `success` 参数、`prefix` 匹配真实 tag、`repo_depends` 名是否目标仓库内包、勿将可自动检测版本误落 `manual`。
2. **构建前校验**：`check_srcinfo` 拒绝降级包与官方 groups/replaces 冲突包（§7 #4；**仅顶层调度生效，`single_main` 不生效**，官方表为 90 天缓存非实时）；确认取数规则产出的版本必高于仓库现有版本（`git show HEAD:<pkgbase>/PKGBUILD` 查 `pkgver`/`pkgrel`，或对照 `~/.lilac/oldver`；若新版本 ≤ 现有即 §7 #2 降级，须修正 `prefix`/`use_max_tag`）。
3. **动态 PKGBUILD 核对（见 `references/config.md` §4.8 配方 3、配方 5；故障见 §7 #14/#15）**：`pre_build` 动态生成 `pkgname`/`depends` 后须用 `makepkg --printsrcinfo` 校验（`bash -n` 仅查语法）；split 包须含 `package_<pkgname>()` 或 `package.list` 条目，否则 `sign_and_copy` 按 `get_package_names()` 过滤会漏签漏拷产物；模板变量一律双引号、pyproject extra 标记 `[...]` 须剥离、meta 依赖勿加版本锁，动态 depends 按 §4.8 配方 5 用 `makepkg --printsrcinfo` + `pacman -Si`/AUR RPC/`pacman -Qo` 核验存在性；`srcdir ≠ ./src`（设 BUILDDIR 时为 `$BUILDDIR/$pkgbase/src`）与 pre_build 禁用不带 `-d` 的 `makepkg -o`（会做依赖检查，必失败 exit 8），改用 `makepkg -do`/`-od`（`vcs_update()` 即跑 `makepkg -od`）。有疑问回退修正。
## 工程实战要点
见 `README.md`「工程实战要点（面向 AI agent）」。
## 常见运行时故障
完整故障速查（**按构建生命周期**，含统一诊断模板）见 `references/config.md` §7；下面以**典型**的 soname/ABI 破坏事务为例，**权威处置见 §7 #9**：
- **现象**：chroot 内 `pacman` 更新报 `:: 安装 <dep> (<newver>) 破坏依赖 'libxxx.so=N.M.0-64'（<pkg> 需要）` → `错误：无法准备事务处理` / `更新已中止`。
- **根因**：依赖包升主版本致 so 版本号变化（`<oldver>→<newver>`），下游 `<pkg>` 仍链接旧 `.so=N.M.0-64`，未跟随重建。
- **处理**：① 确认 `<pkg>` 的 `lilac.yaml` 声明了对应 `alias`（§4.2 别名目录），`alias` 展开为 `update_on` 的 `source: alpm`，使 lilac 在依赖版本变化时纳入重建集合；② 漏加 → 补 `alias: <x>` 重跑 lilac，已加仍报则手动 `lilac <pkg>` 强制重建（进仓库顺序/时机问题）；③ 库包 `provides = libxxx.so` 应带版本号（`libxxx.so=1`），`check_library_provides` 为 opt-in（§7 #10b）。
- **例外**：纯运行时可选依赖、或不链接该 so 的下游，不必加 alias（避免无谓重建）。

## 自更新 SOP
见 `README.md`「维护与更新（自更新）」/ `references/config.md` §8。
