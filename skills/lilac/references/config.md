# lilac 配置速查（lilac.yaml + lilac.py + update_on sources）
权威来源：`lilac2/lilacyaml.py`、`lilac2/typing.py`、`lilac2/api.py`、`lilac2/aliases.yaml`、`lilac2/nvchecker.py`（`update_on` 经 `**config` 透传 nvchecker；「所有 source 均可用」指**透传机制**，自定义源还依赖 `nvchecker.py` 注入 `PYTHONPATH`，非任意环境开箱可用；空值键填充边界见 §1）、`schema-docs/`（下文 `schema:` 为 `schema-docs/lilac-yaml-schema.yaml`）。**本文只写规则与字段契约，不含具体包/版本快照**（随上游变化，需按 SKILL 步骤 2 实查上游 tag 后生成）。

---

## 1. `lilac.yaml` 字段（LilacInfo）
> 落点铁律：`lilac2/lilacyaml.py:35` `iter_pkgdir` 仅遍历含 `lilac.yaml` 的目录，故 `lilac.yaml` 是包被发现的必需文件，`lilac.py` 只能与之共存。
| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `maintainers` | list[{github,email?}] | `[]` | 构建失败通知对象；与 `aur_pre_build(maintainers=...)` 的 AUR 白名单形参**是两回事、互不传递**（后者按 AUR 页面 Last Packager/Maintainer 校验）；可只写 `{github}`（靠 `github_token` 查公开邮箱）；**schema 必填（唯一顶层 `required`，`lilac-yaml-schema.yaml:143-144`），运行时容忍省略并回退（`load_lilac_yaml()` 默认 `[]`），但按规范应填写**；`email` 按 schema 须形如 `"Name <user@host>"`（`schema:118`；运行时亦接受纯邮箱） |
| `update_on` | list[dict] | `[]` | 上游版本检测（source 见 §4；schema `minItems: 1`，条目 `anyOf[{required:[source], source:string}, {required:[alias], alias:string}]`（`schema:64-85`），运行时不校验；`nvchecker.py` **只遍历条目中已存在的键**，除 `to_pattern` 外空值填 `name`=pkgbase，不新增键。故 `vcs:` 留空会变成 pkgbase 破坏取数（`nvchecker_source/README.rst:10`，真实包整键省略 `- source: vcs`），布尔键如 `use_max_tag:` 留空会变真值——这两类须**整键省略**） |
| `update_on_build` | list[{pkgbase,from_pattern?,to_pattern?}] | `[]` | 依赖包更新时连带重建（由 `build_reasons` 传递闭包生成，**不查 db，无 db 仍触发**；db 仅抑制无变化重建与填充 `on_build_vers`，详见 §4.5）；`from_pattern`/`to_pattern` 默认 None，缺一则跳过变换不报错 |
| `repo_depends` | list[str 或 `{pkgbase: pkgname}`] | `[]` | **目标打包仓库内**构建顺序依赖（非 Arch/AUR 依赖）；str 形式则 pkgbase=pkgname |
| `repo_makedepends` | list[str 或 `{pkgbase: pkgname}`] | `[]` | 与 `repo_depends` **同构**（str 或单键 `{pkgbase: pkgname}` dict，schema `minProperties/maxProperties: 1`、value string，`schema:38-63`），仅影响构建期顺序 |
| `time_limit_hours` | float | `1` | 构建时限（仅 yaml `LilacInfo.time_limit_hours` 生效；在 lilac.py 赋值静默无效）；`< 0` 抛 ValueError（=0 合法） |
| `staging` | bool | `false` | 是否暂存 |
| `managed` | bool | `true` | `false` 则 lilac 不管理该包 |
| `allowed_workers` | list[str] | `[]` | 限定构建机 |
| `throttle_info` | dict[int,timedelta] | `{}` | 按 source 下标**抑制触发**（由 `lilac_throttle` 生成，不手写；需构建历史 db 才生效） |
| `pre_build`/`post_build`/`post_build_always` | str(函数名) | — | **引用 `lilac2/api.py` 函数名**，加载时 `getattr(api, name)` 自动解析（`lilacyaml.py` FUNCTIONS） |
| `pre_build_script`/`post_build_script`/`post_build_always_script` | str(python 代码) | — | 内联脚本，与对应函数名二选一；同时写不报错，但优先级取决于 YAML 键顺序（`lilacpy.py` 按 YAML 键序遍历，后遍历者覆盖前者：`*_script` 键经 `exec def <name>()` 覆盖，或 `setattr` 覆盖先前的函数），故应二选一 |

> `maintainers` 解析链（`repo.py` `parse_maintainers`/`_find_maintainers_impl`、`building.py`、`docs/setup.rst`）：`{github,email}` 直接用；仅 `{github}` 靠 `github_token` 查公开邮箱（查不到/异常记 error）；为空则递归继承 `repo_depends` 下游包维护者，仍无则 `git log` 回溯（`find_maintainer_by_git`）；解析出错也发信给 git 维护者。首个维护者还决定构建环境变量 `PACKAGER = '<lilac name> (on behalf of <maintainer.name>) <maintainer.email>'`。
> 两种钩子写法**加载机制等价**（引用 api 函数名 vs 内联脚本），例 `post_build: pypi_post_build` vs `post_build_script: |`；`aur_post_build` 需配合 `aur_pre_build`，不属此例。内联脚本命名空间自动注入 api 全部公开符号；`_G` 由 worker 单独注入，字段见 §3，无需 `from lilaclib import *`。`post_build_always(_script)` 签名必须是 `def post_build_always(success)`，脚本内可直接用 `success`。钩子槽位跨 pre/post 混用合法（如 `pre_build: vcs_update` + `post_build_script: |`，`lilacyaml.py` 各槽独立解析）；tarball 等非 VCS 源也可写 `pre_build: vcs_update` 下载源码（机制见 §4.8 配方 3）。
> yaml 顶层键（如 `build_prefix`/`build_args`/`makechrootpkg_args`/`makepkg_args`）会原样注入 lilac.py 模块（`lilacpy.py` `setattr(mod, k, v)`），故**既可在 lilac.yaml 顶层写，也可在 lilac.py 里赋值**（完整清单见 §3）；例外：`time_limit_hours` 仅 yaml `LilacInfo` 生效。`lilac.py` 中可读 `lilac.yaml` 信息（已做过基本解析），但**非完全原样注入**：`lilacyaml.py` 会把 `repo_depends`/`repo_makedepends` 字典项转为 `(pkgbase, pkgname)` 二元组、str 项转为 `(x, x)`，并把钩子名 `getattr(api, name)` 解析为 api 函数。`lilac.yaml` **只写 LilacInfo 字段＋§3 顶层控制变量**（`prepare()` 仅在 lilac.py 定义函数或用 `prepare_script`，见 §3）；`license`/`pkgdesc`/`pkgver`/`source` 等 PKGBUILD 字段不进 yaml。

### 打包目录特殊文件（`schema-docs/special-files.md:3-7`）
全名单 5 项：`lilac.py`（打包控制脚本）、`lilac.yaml`（打包配置信息）、`PKGBUILD`（打包脚本）、`package.list`、`.gitignore`。其中 `const.SPECIAL_FILES`（`const.py:13`，`api.py` `clean_directory()` 清理保护名单）是**除 `PKGBUILD` 外的 4 项**（`package.list`/`lilac.py`/`lilac.yaml`/`.gitignore`），勿与这 5 项混淆。
- `package.list`：split 包名无法用正则确定时每行一个包名（模板 `<pkgname-1>`、`<pkgname-2>`）。**优先决定 `get_package_names()`→`get_built_package_files()`**（`packages.py`），进而控制 `sign_and_copy` 签名/硬链接哪些产物；动态 split 不写它且 PKGBUILD 无 `package_<pkgname>()`（`_re_package` 捕获 pkgname）会漏签漏拷。**`Dependency.resolve()` 与 `package.list` 无关**：它独立遍历 `pkgdir` 下 `.pkg.tar.xz`/`.pkg.tar.zst` 按 `pkgname` 匹配实际产物文件名。「防止被自动清理」只是 `SPECIAL_FILES` 的效果。
- `.gitignore`：git 忽略；**不会被清理，也不会被内建 AUR 下载器覆盖**。白名单模板（只保留需跟踪文件）：`*`、`!PKGBUILD`、`!lilac.yaml`、`!lilac.py`；仅写 `*`+`!PKGBUILD` 会忽略同目录 `lilac.yaml`/`lilac.py`，需按实际补齐或仅用于纯 AUR 镜像目录。
> **配置容错边界（重要）**：lilac 对 `lilac.yaml` **顶层**多余/拼错的键不会报错，也不会进任何 "unknown" 集合——会被原样 `setattr` 进 lilac 模块并静默忽略；但 `update_on` 无条目/缺失会进 unknown（`nvchecker.py` `if not confs: errors[name]='unknown'`），`lilac` 收为 unknown 并发 `wrong or missing update_on config` 报告。真正会在**加载期**报错的有：YAML 语法错误、钩子函数名 `getattr` 失败、`time_limit_hours < 0`、未知 alias 触发 `ALIASES[alias]` KeyError（`lilacyaml.py`）、非法 `lilac_throttle`、`update_on_build` 条目缺 `pkgbase`、`update_on` 非 dict、以及 `update_on_build` 条目含非 `{pkgbase,from_pattern,to_pattern}` 的键（解包抛 `TypeError`）；这些以**包为单位**整体落入 `errors`（该包不参与本轮构建）。另：`pkgbase` **不是 lilac.yaml 字段**，lilac 强制取包**目录名**；yaml 里写 `pkgbase` 会被静默覆盖为目录名（冗余写法）。

---

## 2. `lilac.py` 可用 API
函数由 `lilac2/api.py` 提供。`api.py` 无 `__all__`，`lilaclib.py` 与 `lilacpy.py` 导出 `api` 全部非下划线名——除本文档所列外还含 `AurDownloadError`、`VCS_SUFFIXES`、`AUR_BLACKLIST`、`s`（HTTP 客户端，源码 `httpx.Client`）、`at_dir`、`file_lock`（`api.py` 从 `vendor/myutils.py` 导入，经 `lilacpy.py` 注入 api 命名空间，供路径切换／文件锁参考）。两种使用方式：lilac.py 里 `from lilaclib import *`（=`lilac2/api.py` 全量导出）；lilac.yaml 通过 `pre_build`/`post_build`/`post_build_always` 引用函数名（`lilacyaml.py` FUNCTIONS 含三者，自动解析）。
**版本与 PKGBUILD 编辑**
- `update_pkgver_and_pkgrel(newver, *, updpkgsums=True)` — 更新 pkgver/pkgrel 行（pkgver 变则 pkgrel 归 1，否则 `_next_pkgrel`），默认调 `run_protected(['updpkgsums'])` 重算校验和；**直接覆写 `pkgver=` 行**，故 PKGBUILD 用 `_tagname` 派生 pkgver 时**不能**用它（见 §4.8 `_tagname` 配方）。
- `update_pkgrel(rel=None)` — 只 bump pkgrel；可传 `rel=3` 指定，`pkgrel=1.1`、`pkgrel="1"`（带引号）均归一为 `2`。
- `get_pkgver_and_pkgrel()` → `(Optional[str], Optional[PkgRel])`，`PkgRel = Union[int, str]`；缺失为 `(None, None)`，非数字 pkgrel 保留 str。
- `edit_file(filename)` — 逐行 yield，改写后 `print(line)` 回写。
- `add_into_array(which, extra)` / `add_depends`/`add_makedepends`/`add_checkdepends`/`add_conflicts`/`add_replaces`/`add_provides`/`add_groups`/`add_arch` — 向数组追加：**去重、字典序排序、全部双引号**，字段缺失时追加 `which=()` 行，非纯追加。
- `obtain_array(name)` / `obtain_depends()` / `obtain_makedepends()` — 读数组，空数组返回 `None`；`obtain_optdepends(parse_dict: bool = True)` — 默认返回 `{pkg: desc}` 字典，`parse_dict=False` 才返回 list。
- `run_protected(cmd)` / `run_cmd(cmd)` — 沙箱判定见本节「安全」；`vcs_update()` — 更新 VCS 源。
**AUR 同步**
- `aur_pre_build(name=None, *, do_vcs_update=None, maintainers=())` — 拉 AUR 上游覆盖；`maintainers` 是**函数实参白名单**（空则抛异常），与 yaml `maintainers` 字段互不传递：按 AUR 页面 **Last Packager** 校验；若 Last Packager 为 `'lilac'`（已被接管）则改取 **Maintainer** 栏，且该账号不在 `AUR_BLACKLIST`，否则抛异常——填的是 AUR 页面上的可信账号，不是你自己的账号。`do_vcs_update=None` 时按 `name.endswith(VCS_SUFFIXES)` 推导（显式传 `name` 会改变 VCS 判定）；True 则内部 `vcs_update()` 并同步后复检补 bump；而 worker 在 `pre_build()` 后还会无条件再调一次 `vcs_update()`，故 VCS 后缀的 AUR 上游包会执行**两次** `vcs_update()`，可显式 `do_vcs_update=False` 去重。
- `aur_post_build()` — **仅改本地 git 索引并提交**（删 `aur_pre_build()` 记录的文件、加入新下载的文件）；`git_rm_files` 实为 `git rm --cached`（**仅索引、不删磁盘文件**），`_g.aur_pre_files`/`_g.aur_building_files` 是一次性属性（末尾 `del`），`git status -s .` 非空才 commit；依赖 `aur_pre_build()` 设置的这两个属性，**不能脱离 `aur_pre_build()` 单独使用**。
- `update_aur_repo()` — 推送本包到 AUR（需 lilac 有 co-maintainer 权限），要点：①**存在性**：先经 `_aur_exists` 请求 `/pkgbase/<quoted>`（≥500 抛异常、404 才算不存在），AUR 包不存在即 `raise LookupError`，**不自动创建** AUR 包；②**本地缓存**：`~/.lilac/aur/<pkgbase>` 与 `<pkgbase>.lock`，已存在则 `reset --hard origin/master` + `git pull`；③**diff 跳过判定**（`_allow_update_aur_repo`）：**非 VCS 包仅 `pkgrel=` 行变化时不推**（`pkgver=` 变化仍推），**VCS 包仅 `pkgver=`/`pkgrel=` 行变化时不推**；④**提交/推送**：通过 diff 判定后写 `.SRCINFO`、`git add .`，再用 `git diff-index --quiet HEAD` 判空，无差异不 commit/push；⑤**异常与 VCS 判定**：异常吞掉转内部 `const._G.add_report(exc=, subject=)`，**不向上抛**；VCS 判定**只由 pkgbase 后缀（`VCS_SUFFIXES`）决定，与 `update_on` source 无关**（`-git` 包即使 `source: github` 仍按 VCS 规则跳过推送）。
- `git_pkgbuild_commit()` — `git add PKGBUILD`+commit；`git_commit(*, check_status=True)`（`check_status=True` 时若无已跟踪变更直接返回）/ `git_add_files(files, *, force=False)` / `git_rm_files(files: List[str])`（`files` 必填无默认，照抄无参会 TypeError）；`git_pull()` / `git_push()` — 同步仓库（push 失败自动 rebase 重试），`git_pull()` 返回 `bool`（有更新 True，up-to-date False）。
**运行时上下文对象 `_G`**：钩子/内联脚本里的 `_G` **只有 §3 列出的 5 个版本字段**（`oldver`/`newver`/`oldvers`/`newvers`/`on_build_vers`，worker 注入 `mod._G`）；`reponame`/`built_version`/`commit_msg_template`/`mod`/`add_report` 属于 lilac 内部 `const._G`（`lilacpy.py` 过滤下划线名不注入），**非钩子可用**，访问会 AttributeError。
**源生成器**
- `pypi_pre_build(depends=None, python2=False, pypi_name=None, arch=None, makedepends=None, depends_setuptools=True, provides=None, conflicts=None, prepare=None, check=None, optdepends=None, license=None, license_file=None, pep517=False)` / `pypi_post_build()`（`python2=True` 抛 ValueError）。约束：`check` 仅支持 `'nose'`（其余抛 ValueError）；`license_file` 禁用于 wheel-only（无 sdist 抛 PyPIException）；`pep517` 仅 sdist 生效（wheel-only 直接走 `python -m installer`）；`license` 原样写入不加引号（需自带引号，如 `"'MIT'"`）；**整文件覆写 `PKGBUILD`**（`open('PKGBUILD','w')`）；`pypi_name` 默认取 cwd 目录名去首段（`python-foo`→`foo`）。依据 `lilac2/pypi2pkgbuild.py`、`api.py`。
- `mediawiki_pre_build(name, mwver, desc, license)` / `mediawiki_post_build()`：约束 `mwver` 须 `major.minor`（`split('.')` 出主.次，生成 `mediawiki>=mwver`/`<major.(minor+1)` 依赖）；`pkgver` 为当日日期 `%Y%m%d`；模板 `sha256sums=()` 留空靠 `updpkgsums` 填充；联网抓 `Special:ExtensionDistributor` 取扩展下载链接（依据 `lilac2/mediawiki2pkgbuild.py`）。
- `download_official_pkgbuild(name)` — 从 Arch 官方下载 PKGBUILD：取首个非 `testing` 官方结果，拼 gitlab `packaging/packages/{pkgbase}/-/archive/{[epoch-]pkgver-pkgrel}/...tar.bz2`，解压到**当前目录**（跳过 `.SRCINFO`/`.gitignore`/`.nvchecker.toml`/`LICENSES`），返回文件名列表；`scripts/yaourt-G` 先建目录并 `chdir`。`single_main(build_prefix='makepkg')` — 手动单包构建入口。
**校验 / 清理 / 联动 / 密钥**
- `check_library_provides()` — **opt-in 校验函数**，worker 不会自动调用，须在 `post_build`/`post_build_script` 显式启用；规则见 §4.7。`clean_directory()` — 删除非特殊文件的 git 跟踪内容，返回被删文件 `List[str]`。
- **联动更新（OnBuild）**：机制与约束见 §4.5；`_G.on_build_vers` 见 §3。**密钥**：`recv_gpg_keys` 不是 api 函数（是独立脚本），**worker 构建管线自动执行**，无需在配置里调用。
**安全**：`run_protected` 恒进 bwrap 沙箱（拼 `UNTRUSTED_PREFIX`，定义于 `lilac2/cmd.py`，含 `--tmpfs /home` 遮蔽家目录），用于 source PKGBUILD 的命令；`run_cmd` 仅当完整命令**恰为 `['updpkgsums']`**、或**任一参数**是**以 `'makepkg '`（带尾随空格）开头的字符串**（如 `'makepkg --holdver'`；`api.py:193-195`）时才自动走沙箱；`['makepkg', ...]` 列表形式不命中、其余一律裸跑——故仅涉及**不可信 PKGBUILD 取数/校验**的命令用 `run_protected` 封装，勿拼 exec PKGBUILD 内容；受控凭据脚本（如读取 `~/.lilac/` 下 token，会被 `--tmpfs /home` 遮蔽）与 git 操作在沙箱外裸 `_run_cmd` 运行（`api.py`）。

---

## 3. 模块级控制变量（lilac.yaml 顶层或 lilac.py 均可；`prepare()`/`time_limit_hours` 例外见下）
| 变量 | 作用 |
|---|---|
| `build_prefix` | chroot 前缀，默认 `extra-<arch>`（即 devtools 的 `extra-<arch>-build`，非 bwrap）；schema enum 限 5 值（`extra-<arch>`/`multilib` 系列，default `extra-$(uname -m)`，见 `schema-docs/lilac-yaml-schema.yaml:7-16`，**运行时不校验**）；`makepkg` 则在 **bwrap 沙箱内**（`UNTRUSTED_PREFIX` + `--share-net --bind <pwd> /tmp/<basename> --chdir ...` + `makepkg --holdver`，`worker.py`）跑 makepkg，非「脱离 chroot 在本地直接跑」（single_main 默认）；其余任意前缀会被拼成 `<prefix>-build` 命令执行（常见如 `multilib`/`<repo>-<arch>`，具体值取决于目标仓库约定）。**AUR 推送走 `update_aur_repo()`，与 build_prefix 无关** |
| `time_limit_hours` | 覆盖构建时限；**仅 yaml `LilacInfo.time_limit_hours` 生效**（`building.py` 读 lilacinfo），在 lilac.py 赋值静默无效 |
| `build_args` | 追加到 `<prefix>-build`（devtools）命令行，默认 `[]`；**不是 makepkg 参数** |
| `makechrootpkg_args` | 追加到 `makechrootpkg` 参数，默认 `['-l', 'lilac-{worker_no}']` |
| `makepkg_args` | 追加到 `makepkg` 参数，默认 `['--noprogressbar']`，并自动追加 `--holdver` |
| `prepare()` | **清理前执行**（`worker.py` 在 `rm -f *.pkg.tar.*` 之前），返回字符串则 `SkipBuild` 跳过打包；用途是**明知无法打包时留下上一次打的包以便依赖使用**（`schema-docs/lilac-py-fields.md`）；**只能在 lilac.py 定义函数，或用 `prepare_script`，切勿在 yaml 写 `prepare:`**（`lilacyaml.py:18-20` FUNCTIONS 仅 `pre_build/post_build/post_build_always`，schema 无 `prepare` 属性，yaml 顶层写 `prepare:` 只是字符串，worker 调用 `prepare()` 将 TypeError；仅 `prepare_script` 靠通用 `_script` 分支生效）；`SkipBuild` 边界见下文管线段 |
| `_G.newver` | nvchecker 抓到的新版本号（单 source；pre_build 里取用；git 类 source 可能是 `version@commit`）；**可能为 `None`**（`lilac-py-fields.md:16-17`、`nvchecker.py`） |
| `_G.oldver` / `_G.oldvers` / `_G.newvers` | 单 source 旧版本 / 多 source 时旧新版本列表；`_G.oldver` **可能为 `None`**，且被**非第一项 `update_on` 触发（rebuild）时也可能等于新版本号**（`lilac-py-fields.md:16`、`nvchecker.py`） |
| `_G.on_build_vers` | list[tuple[str,str]]；被依赖包（pkgbase）的（旧,新）版本，来自构建历史库 db.py；OnBuild 触发时为 db 查到的（旧,新），**db 启用且非 OnBuild 触发时填 `(new,new)`**，仅该 pkgbase 无 pkglog 记录才为 `('','')`；无 db 时为空列表 |
> 以上三组构建参数由 `worker.py` `call_build_cmd` 拼装；`build_prefix='makepkg'` 时**三者全忽略**（`schema-docs/lilac-py-fields.md`）。`_G` 的钩子可见字段与内部 `const._G` 边界见 §2「运行时上下文对象 `_G`」。

**worker 构建管线与 `may_update_pkgrel` 窗口（权威，`worker.py` `lilac_build`）**：`prepare()` → 容器内清理旧产物（`rm -f -- *.pkg.tar.xz *.pkg.tar.xz.sig *.pkg.tar.zst *.pkg.tar.zst.sig`）→ `may_update_pkgrel()` 包裹 `pre_build()` + `recv_gpg_keys` + `vcs_update()` → `check_srcinfo()`（官方 groups/replaces 冲突 + 目标打包仓库降级校验）→ 设 `_G.built_version` → `call_build_cmd()` 沙箱构建 → `post_build()`（持 `post_build.lock`）→ `finally` 中 `post_build_always(success)`。`may_update_pkgrel()` 进入前与退出后各快照一次 pkgver/pkgrel：若 pkgver 未变且 `vercmp(f'1-{pkgrel}', f'1-{pkgrel2}') >= 0`（即 pkgrel 未增），退出时自动 `pkgrel+1`（非数字 pkgrel 重置 1）——此即「pkgrel 自动 +1」的定义处。`prepare()` 返回 str 由 worker 转 `SkipBuild(msg)`；`SkipBuild` 未由 `api.py` 导出、`lilacpy.py` 不注入，钩子内不可直接抛出（NameError→`failed`），仅靠 `prepare()` 返回 str 触发。

---

## 4. `update_on` source 全量 + tag 策略

### 4.1 通用 tag 处理顺序（对 tag 类 source 生效）
`include_regex`(白名单) → `exclude_regex`(黑名单) → `prefix` 剥前缀 → `from_pattern`→`to_pattern` 映射 → 选版本：`use_max_tag` 按 `pkg_resources.parse_version` 排序取最大（**不保证上游时序**：字母后缀/预发布可能被误判，如纯数字版本判大于带字母后缀的同前缀版本，需 `include_regex` 或 `use_latest_release` 规避）；`use_latest_tag`/`use_latest_release` 按 Git/Release 顺序。
| 字段 | 作用 |
|---|---|
| `use_max_tag: true` | tag 按 `pkg_resources.parse_version` 排序取最大（不保证上游时序，字母后缀/预发布可能被误判，见本节开头） |
| `use_latest_tag: true` | 取最新 tag（按 Git 顺序，慎用） |
| `use_latest_release: true` | 取最新 GitHub/Gitea **Release**（适合只在 Releases 发版的上游） |
| `use_commit: true` | nvchecker 原生 `source: git` 选项（非 lilac 自定义源）：按 `branch` 取最新 commit，实战常与 `lilac_throttle` 配合抑制高频提交触发；**仅 `source: git` 支持，与 `vcs` 源的 `1.<count+1>.<rev>` 协议版本不同** |
| `prefix: v` / `prefix: pkg-v` | 剥掉版本前的固定前缀 |
| `include_regex: 'v\d+\.\d+'` | 只保留匹配的 tag（白名单，配合 `from_pattern` 去前缀） |
| `exclude_regex: '[-_](rc|beta|alpha|dev)'` | 剔除预发布/无关 tag（黑名单；YAML 单引号保留反斜杠，**竖线勿加反斜杠转义**，否则 Python re 视为字面 `|` 而非「或」） |
| `from_pattern` / `to_pattern` | 版本字符串映射（如 `'-'`→`'_'`） |
| `use_sorted_tags: true` | 按排序取最大 tag（bitbucket 等场景） |
| `lilac_throttle: 7d` | **抑制触发而非抑制检查**：周期内 nvchecker 照常检查，仅该 source 不加入构建触发原因（仅 `db.USE` 且该包有成功构建历史记录时生效，无 db 完全忽略；间隔按包上次成功构建时间计） |

### 4.2 source 全量写法
**git 托管**
```yaml
# GitHub（有版本 tag）
- source: github
  github: owner/repo
  use_max_tag: true
  prefix: v

# -git 包主流形态：无 tag 策略，版本由 PKGBUILD pkgver() 产生，配 pre_build: vcs_update
- source: github
  github: owner/repo

# 任意 git 仓库（自建等）
- source: git
  git: https://git.example.com/o/r.git
  use_max_tag: true

# GitLab（需 host）
- source: gitlab
  host: invent.kde.org
  gitlab: owner/repo
  branch: master

# Gitea（自建托管，需 host；裸主机、不带协议）
- source: gitea
  gitea: o/r
  host: git.example.com
  use_max_tag: true

# Bitbucket
- source: bitbucket
  bitbucket: o/r
  use_sorted_tags: true

# VCS 包另一形态（构建时拉 HEAD；无 use_max_tag 时版本为 1.<count+1>.<rev>，PROT_VER=1）
- source: vcs
  vcs: https://github.com/o/r.git
  # vcs: 可省略 → 取 PKGBUILD 首个 VCS URL（需目录名=软件名、cwd=repodir；use_max_tag 返回 tag 列表仅 git 支持）
  # 与 github+vcs_update 区别：vcs 源靠 nvchecker 递增 1.<count+1>.<rev>（count 随 HEAD 变化、rev 为检出 rev）出版本，不依赖 PKGBUILD pkgver()；与 §4.1 use_commit 区别见 §4.4
```
**生态源**
```yaml
- source: pypi
  pypi: package-name        # 无此键则用 pkgname
- source: npm
  npm: package-name
- source: cpan
  cpan: Module::Name
- source: gems
  gems: package-name
- source: hackage
  hackage: package-name
- source: cratesio
  cratesio: crate-name
- source: go
  go: module/path           # Go module（可带 /v3 后缀）
```
> `nvchecker_source/` 自定义源（参数以源码为准；`nvchecker_source/README.rst` 仅文档化 `vcs`/`rpkgs`）：`archfiles` — `pkgpart`（repo/arch/pkgname 路径段）与 `filename`（正则 `fullmatch` 文件 basename）**均必填**，且**返回整个文件名而非捕获组**（需另配 pattern 抽版本）；`pacfiles` — `pkgname`+`filename` 必填，`repo`/`dbpath`/`strip_dir` 可选，正则**最多 1 个捕获组**，**依赖外部 `pacfiles` 二进制**（`lilac2/tools.py` 探测），`lilacyaml.py` 在 pacfiles 可用时自动把 `alpmfiles` 改写为 `pacfiles`；`rpkgs`（CRAN/Bioconductor）— `repo` 必填且限 5 值（`cran`/`bioc`/`bioc-data-annotation`/`bioc-data-experiment`/`bioc-workflows`），`pkgname` 可选（默认 name），可选 `md5: true` 给版本追加 `#<md5>`。
**官方包/系统**
```yaml
# Arch 官方仓库（跟随官方包版本）
- source: archpkg
  archpkg: package-name

# Arch 官方 alpm 依赖的 soname/ABI（alpm 须是官方包名，不是 soname；libssl 位于 openssl 包）
- source: alpm
  alpm: openssl
  provided: libssl.so        # 可选：取该 provided 版本
  strip_release: true        # 去掉 release 段只比版本号

# alpmfiles：取包内某文件的版本（pacfiles 可用时改写为 pacfiles，生效键为 pkgname/filename；
#   pacfiles 另可选 repo/dbpath，正则最多 1 捕获组，依赖外部 pacfiles 二进制）
- source: alpmfiles
  pkgname: <package-name>
  filename: '<regex>'        # 如 'lib(\d+)'；可选 strip_dir: true

# apt（Debian 系版本）
- source: apt
  apt: package-name
```
**AUR / 命令 / 手工**
```yaml
# 跟随 AUR 上已有包的版本；与推送 AUR（update_aur_repo()）是两件事，按实际上游取数选 source
- source: aur
  aur: pkgname

# 正则抓网页版本（上游挡默认 UA 时加 user_agent）
- source: regex
  url: https://example.com/ver
  regex: 'name_v([\d.]+).deb'
  lilac_throttle: 7d
  user_agent: '<ua>'

# 任意 shell 命令输出作为版本（登录态或需脚本取数时用 cmd，勿误落 manual）
- source: cmd
  cmd: curl -sS https://... | grep -oP 'v([\d.]+)'

# 无法自动检测：用固定版本号占位（版本恒为该值，不随上游变化；须填合法 pkgver）
- source: manual
  manual: <实际版本号>
```
> `manual` 是 nvchecker 原生 source：版本永远等于所填版本号，**不会每次都重建**；要触发更新须人工改该值，只用于上游无任何可自动检测取数手段时。其他原生 source：`jq`(url+jq 表达式)、`htmlparser`、`httpheader`，需要时查 nvchecker 文档，不凭空写。
**别名（aliases.yaml 内置 —— 优先于手写 alpm/provided）**
```yaml
- alias: libssl      # 推荐写法：命中别名目录直接用，lilac 以别名默认参数展开为下方 alpm 形式
# 手写等价形式（不推荐，易错且冗余；alpm 须为官方包名 openssl，不是 soname libssl）：
# - source: alpm
#   alpm: openssl
#   provided: libssl.so
#   strip_release: true
```
> **封装关系（关键）**：`alias` 是 `alpm` 的**默认参数预封装**（`aliases.yaml` 全部为 `source: alpm`）——解析时把 `alias` 取出，再拿 `aliases.yaml` 里该名预定义好的字典（含 `source: alpm` + `alpm:` + `provided:`/`from_pattern:` 等）用 `setdefault` 回填到 `update_on` 条目（`lilacyaml.py` `parse_update_on`），故同条目**显式键可覆盖别名默认值**，并非固定等价块；别名写法更短、不会写错 `provided`/`strip_release`。特殊别名 `alpm-lilac` 另有 `dbpath`/`repo` 特殊展开（不在 `aliases.yaml`），用于目标打包仓库自己打的包（见 §4.6）。

**判定表（扫 PKGBUILD 的 `depends`/`makedepends`）**
| 场景 | 判定与操作 |
|---|---|
| 解释器/运行时（python/ruby/perl/lua/r 生态模块包） | **惯例必配**对应 `alias`：属版本归一型（如 python 取 `x.y`），主.次版本升级触发模块包跟随重建，补丁升级不触发 |
| 链接的 so/库包命中别名目录 | **一律用 `alias: <名>`，禁手写 `source: alpm` + `provided` + `strip_release`**（alias 已封装且经仓库验证，手写易错、参数不全） |
| 别名键 ≠ 包名（3 个） | `depends=('openssl')`→`- alias: libssl` + `- alias: libcrypto`；`depends=('boost-libs')`→`- alias: boost`；其余别名键即包名 |
| 目录外冷门 so | 退回手写 `source: alpm` + `provided`/`strip_release`（自行确认 provided 名与 strip 规则） |
| 纯可选运行时、不链接该 so、无 ABI 跟随需求 | **不配**（避免无谓重建） |
> **配置位置**：`alias` 是 `update_on` 列表的**条目级写法**，非顶层字段；与同条目 `source` 互斥（`parse_update_on` 里 `pop` 后按 `aliases.yaml` 展开），可多条共存：
```yaml
update_on:
  - alias: python      # 依赖解释器/运行时，惯例必配
  - source: aur        # 独立条目：AUR 版本跟随（与 alias 并列，互不替代）
    aur: python-foo
  - alias: libssl      # 依赖 openssl → 别名键是 libssl（不是 openssl）
  - alias: libcrypto
  - alias: boost       # 依赖 boost-libs → 别名键是 boost
```
> **触发粒度**：归一型别名仅归一后的版本（主.次或主版本）变化触发；so 型别名在 `provided` 的 `.so` 版本（strip_release 后）变化时触发——都反映「ABI/运行时升级」而非补丁级更新。**完整目录（以 `lilac2/aliases.yaml` 为准）**：python, ruby, perl, r, lua, boost, icu, readline, clang, mediawiki, qt6-base, protobuf, jsoncpp, grpc, libssl, libcrypto, spdlog, fmt, openmpi, libgit2。**两类型**：**版本归一型**（`from_pattern`→`to_pattern` 取归一版本：python/ruby/perl/r/lua/boost/mediawiki/qt6-base 取**主.次版本** `^(\d+\.\d+)\..*`，仅 icu/readline/clang 取**主版本** `^(\d+)\..*`）vs **soname 提供型**（protobuf/jsoncpp/grpc/libssl/libcrypto/spdlog/fmt/openmpi/libgit2，用 `provided`+`strip_release` 比 `.so` 版本）。

### 4.3 repo_depends / repo_makedepends（目标打包仓库内构建顺序）
- 作用：声明**仅目标仓库提供**、Arch/AUR 无此包的依赖，控制构建拓扑顺序；**不是 Arch/AUR 依赖**（Arch 依赖照常写在 PKGBUILD 的 depends）。
- 写法：`- <pkg>`（pkgbase=pkgname）或 `- <pkgbase>: <pkgname>`（dict 的 value 是**包名**，不是版本）；`repo_makedepends` 只影响构建期顺序。示例 `repo_depends: [<pkg-in-this-repo>]`。

### 4.4 选型表（按上游形态）
| 上游形态 | 推荐 source | 备注 |
|---|---|---|
| GitHub 有版本 tag | `github` + `use_max_tag` + `prefix` | 仅 tag 为干净 semver 且与发布资产一致时用 `use_max_tag`（否则 `parse_version` 排序不保证时序，改用 `include_regex`/`use_latest_release`） |
| GitHub 只在 Releases 发版 | `github` + `use_latest_release` | 不用 use_max_tag |
| GitLab | `gitlab` + `host` | branch 可选 |
| 自建 git / Gitea / Bitbucket | `git` / `gitea`+`host` / `bitbucket` | |
| 生态包（pypi/cratesio/npm/cpan/gems/hackage/go） | 对应 source | 版本即发布版 |
| Arch 官方包 / soname | `archpkg` / `alpm`(+provided+strip_release) | |
| 跟随 AUR 上已有包的版本 | `aur`（常与 `alias` 条目并列） | 与推送 AUR（`update_aur_repo()`）是两件事，按实际上游取数选 source；依赖解释器/库时另加对应 `alias` 条目 |
| 网页版本 | `regex` + `lilac_throttle` | 抑制触发（不防检查）；上游挡默认 UA 时 `regex`/`htmlparser` 等加 `user_agent` |
| 命令输出版本 | `cmd` | 输出须为干净版本串；登录态或需脚本取数时用 `source: cmd`，勿误落 `manual` |
| 无法自动检测 | `manual: <实际版本号>` | |
| VCS 包（-git 等） | 主流 `github` + `github: owner/repo`（无 tag 策略）+ `pre_build: vcs_update`，版本由 PKGBUILD `pkgver()` 产生；`vcs` 源为另一形态 | 与 §4.1 `use_commit`（仅 `source: git` 按 branch 取最新 commit）不同：`vcs` 无 use_max_tag 时版本为 `1.<count+1>.<rev>`（PROT_VER=1）；`vcs` 需要语义版本再加 use_max_tag（返回 tag 列表，仅 git 支持） |

### 4.5 `update_on_build`（按其他包构建触发重建）
当本包需要「依赖包一旦重新构建就跟着重建」时（如 A 提供头文件但 so 未变、或版本归一型依赖），用此字段而非 `alias`/`update_on`。
- 机制：由 `build_reasons` 的传递闭包生成 `BuildReason.OnBuild`，**不查 db，无 db 仍触发**；db 的 `get_update_on_build_vers` 只在「仅 OnBuild 原因且 old==new」时跳过无变化重建，无 db 时 `vers=[]` 该跳过失效且 `_G.on_build_vers` 为空（db.py 告警仅指 db 启用但无 pkglog 时）。可选 `from_pattern`/`to_pattern` 对版本做变换后再比较（两者默认 None，缺一则跳过变换不报错）。
- **schema 建议**（`should also be added to repo_depends`，`schema:87`）：把被引用的 `pkgbase` 同时列入 `repo_depends`；但 lilac 实际按 `pkgbase` 直接查 pkglog，**不强制校验**。
```yaml
update_on_build:
  - pkgbase: boost          # 该包重建时本包跟着重建（schema 建议同时列入 repo_depends）
  - pkgbase: <dep-pkgbase>
    from_pattern: ^(\d+)\.\d+
    to_pattern: \1
```

### 4.6 多 source、split 包与别名边界（易错点）
**多 source**：`update_on` 是 list，可同时写多个条目（如一个 git tag + 一个 submodule 的 aur 跟随）。`_G.newver`/`_G.oldver` 仅取**第一个** source 的版本（单值快捷方式）；`_G.newvers`/`_G.oldvers` 为 list，**与 `update_on` 条目顺序一一对应**——pre_build 里需逐源处理时用它，上游版本在**多个位置**需联合判断（如主程序 tag + 数据版本）时列多个 source 并以 `_G.newvers[i]` 逐源改写对应 PKGBUILD 段。
**split 包（一个 PKGBUILD 产多个 pkgname）**：默认从 `package()` / `package_<name>()` 正则推断 pkgname（`packages.py` `_re_package` 捕获 pkgname）；推断失败（动态/条件性 split）时建 `package.list` 每行一个包名（权威见 §1 特殊文件）——它**优先于 PKGBUILD 正则**决定 `get_package_names()`→`get_built_package_files()`（`sign_and_copy` 签名/硬链接产物据此），不写且无 `package_<pkgname>()` 会漏签漏拷；`Dependency.resolve()` 则独立按实际产物文件名匹配，与 `package.list` 无关（§1）。lilac 的包标识是 `(pkgbase, pkgname)` 二元组；`repo_depends` 的 dict 形式 `<pkgbase>: <pkgname>` 正是在 split 场景下精确指定依赖哪个产出包。
**别名边界**：`alpm` 系列别名探测的是**官方仓库（Arch/alpm db）**版本；若依赖的是**目标打包仓库自己打的包**，要用 `alpm-lilac`（取目标打包仓库 alpm 数据库，见 §4.2），而非 `alpm`——这是别名选择时易混淆的一类。

### 4.7 soname 自动触发规范与 lilac 护栏（关键）
lilac 对 soname 有**两端互补**的规范，配置 soname 触发时**两端都要做对**。`check_library_provides()`（`api.py:632`）是 **opt-in 校验函数**，全仓库仅定义、无自动调用点，worker 管线**不会自动调用它**；要启用需在包的 `post_build`/`post_build_script` 里**显式调用**（很多仓库放在共享 post_build 中统一启用）。
**(A) 提供方（打包含 `.so` 的库）必须写「版本化 provides」**
- `check_library_provides()` 扫描产物 `.PKGINFO`，凡 `provides = ...*.so$`（**未带版本号**，如 `libfoo.so`）一律**抛异常中断构建**——但仅在显式启用该函数的包才生效。因此 PKGBUILD 里 `provides=('libfoo.so')` 必须写成**版本化**形式：`provides=('libfoo.so=1')` 或 `provides=('libfoo.so=1.2.3')`；钩子里 `add_provides('libfoo.so')` 同理，**务必传版本化字符串**（`add_provides('libfoo.so=1')`），纯 `libfoo.so` 会在调用校验时触发拒绝。
- 未版本化 provides **不在自动护栏范围**：未启用该函数的包不会因此失败；但作为良好实践（且 Arch 打包规范要求），库包应始终写版本化 provides。
**(B) 消费方（链接别人 so 的下游包）用 `alias` 探版本变化**
- 下游在 `lilac.yaml` 加 `- alias: <名>`（名取自 §4.2 完整目录，**判定规则与别名键≠包名情形见 §4.2 判定表**）。lilac 通过对应上游的 `provided: libxxx.so` + `strip_release` 探到 so 版本变化，从而触发下游重建；下游**自身也应写版本化 provides**（若它同时也是提供方）。
- 只有别名目录列出的 so 提供型/版本归一型包能用 `alias` 自动触发；**目录外冷门 so 退回手写 `source: alpm` + `provided`/`strip_release`**（§4.2 判定表），必要时手动 `lilac <pkg>` 重建。`repo_depends`（构建顺序）/ `update_on_build`（连带重建）**仅作补充，不替代 so 探测**。
**(C) 判定流程**
```
包是否提供 .so？
├─ 是（提供方）→ PKGBUILD/lilac.py 的 provides 必须版本化（'=N'），若该包启用 check_library_provides 则中断
└─ 否（消费方）→ 依赖的 so 在 §4.2 别名目录？
                 ├─ 是 → 加 alias: <名> 自动触发重建
                 └─ 否 → 退回手写 source: alpm + provided/strip_release；repo_depends/update_on_build 仅作补充，或手动重建
```
> 权威源：`lilac2/aliases.yaml`（so 提供型别名 + `provided:` + `strip_release`）与 `lilac2/api.py` `check_library_provides()`。新增 so 提供型别名时按 §8 扩展 SOP 同步更新 §4.2。

### 4.8 常见 pre_build 配方（可直接套用）
**配方 1：`_tagname` 派生 pkgver 的标准 `pre_build_script`**（tag 与 pkgver 有 `-`→`_` 等映射、或资产名依赖原始 tag 时）：
```yaml
pre_build_script: |
  if _G.newver is None:
    raise RuntimeError('no new version')
  oldver, oldrel = get_pkgver_and_pkgrel()
  for line in edit_file('PKGBUILD'):
    if line.startswith('_tagname='):
      line = f'_tagname={_G.newver}'
    print(line)
  newver, newrel = get_pkgver_and_pkgrel()
  update_pkgrel(1 if newver != oldver else None)
  run_protected(["updpkgsums"])
```
- **pkgrel 判定**：对比 `edit_file` 前后的**派生 pkgver**（`newver` vs `oldver`），而非 `_G.newver` 与 `oldver`——避免 `_tagname` 映射/前缀不同导致误 bump；`newver == oldver` 时 `update_pkgrel(None)` 自动 +1。
- **为何不用 source 级 `from_pattern`/`to_pattern` 改 `-`**：会改写 `_G.newver` 本身，导致 pre_build 里取到的 tag/资产 URL 与上游实际 tag 失配；**为何不用 `update_pkgver_and_pkgrel(_G.newver)`**：它直接覆写 `pkgver=` 行（§2），破坏 `_tagname` 派生关系。
**配方 2：release 资产名与 tag 解耦**（上游只有带平台后缀的 release 资产、无纯版本 tag）：`update_on` 只抓**纯版本**（单捕获组正则；上游挡默认 UA 时透传 `user_agent`；JSON/HTML 需锚定成对字段如 `file_name`+`file_url` 时用正则锁定目标资产所在行）：
```yaml
- source: regex
  url: https://<host>/<path>/releases/latest
  regex: '<name>[_-]v?([\d.]+)[^"]*\.deb'                  # .deb 资产
  # regex: '<name>[_-]v?([\d.]+)\.tar\.gz'                 # .tar.gz 资产
  # regex: '<name>[_-]v?(20\d{2}\.\d{2}\.\d{2})[^"]*\.tar\.gz'  # 日期版
  user_agent: '<ua>'
```
PKGBUILD 用 source 的 `文件名::URL` 别名把 `_tagname` 与 `pkgver` 分开拼接（非 `update_on` 的 `alias`；配合配方 1 更新 `_tagname` 与 `pkgrel`）：
```bash
source=("<别名>::${url}/releases/download/v${_tagname}/<资产>_${pkgver}.<ext>")
```
**配方 3：pre_build 高阶注意**
1. `_G.newver is None` 防护：`if _G.newver is None: raise RuntimeError(...)`（诊断见 §7 #1）。钩子内禁用 `raise SystemExit`/其它 `BaseException`：`worker.py` 只 `except Exception`，`SystemExit` 逃逸致结果 JSON 不落盘、主控报 `worker did not return a proper result!` 且无失败报告邮件；版本异常应用 `raise RuntimeError(...)` 等普通异常。
2. 依赖新源码的脚本与 `updpkgsums` 合并为**单次** `run_protected(["sh", "-c", "updpkgsums && <cmd>"])`——每次 `run_protected` 是独立 bwrap 沙箱。
3. **`makepkg` 依赖检查陷阱**：禁用**不带 `-d`** 的 `makepkg -o/--nobuild`（会做依赖检查，在 pre_build 必失败 exit 8）；改用 `makepkg -do` 或 `makepkg -od`（`-d` 跳依赖检查、`-o` 解压；`vcs_update()` 即跑 `makepkg -od`，对非 VCS 源同样下载）。git 源用 `updpkgsums` 会检出源码；`vcs_update()` 由 worker 在 `pre_build()` 后固定再调用一次；`updpkgsums`/`makepkg -g` 对 git 源也会检出源码，并非「只下载不解压」。故 `pre_build: vcs_update` 也可下载 tarball 等非 VCS 源（同 §1）。
4. `cmd` source 的工作目录是 **目标打包仓库根（`REPO.repodir`，不是包目录）**，脚本路径需带包名前缀。
5. 动态 URL 用 `edit_file` + `re.sub` 重写含 `::` 的 source 行，保留 `<别名>::` 前缀只替换 URL 部分。
6. **`srcdir ≠ ./src`**：lilac 设 `BUILDDIR` 时 srcdir 为 `$BUILDDIR/$pkgbase/src`，辅助脚本只找 `./src` 会找不到文件，须按同规则计算或可搜索。
**配方 4：上游版本与 PKGBUILD 所需形态不同时的映射**：内联 `*_script` 可 `import re` 等标准库，`edit_file` 中用 `re.fullmatch` 抽取并映射版本；按 PKGBUILD 派生关系分两种情形：
**情形①：直接覆写 `pkgver=`**（PKGBUILD 直接写 `pkgver=`、不依赖 `_tagname` 派生时用，同时 `elif line.startswith('pkgrel=')` 重置 `pkgrel=1`）：
```yaml
pre_build_script: |
  import re
  m = re.fullmatch(r'(\d)(\d+)([a-z])', _G.newver)   # 占位正则
  if not m:
    raise RuntimeError(f'unexpected version: {_G.newver}')
  mapped = f'{m.group(1)}.{m.group(2)}{m.group(3)}'  # 占位映射
  for line in edit_file('PKGBUILD'):
    if line.startswith('pkgver='):
      line = f'pkgver={mapped}'
    elif line.startswith('pkgrel='):
      line = 'pkgrel=1'
    print(line)
  run_protected(["updpkgsums"])
```
- **情形②：`pkgver` 由 `_tagname` 派生**（如 `pkgver=${_tagname//./}`）：改用配方 1 的 `edit_file` 改 `_tagname` + 重置 `pkgrel=1`，**不覆写 `pkgver=`**（`pkgver` 与 source URL 自动派生）。
- **regex 捕获组必须保留版本排序语义**：如 `[a-z]` 后缀不可丢，否则 `pkg_resources.parse_version` 将纯数字版本判大于带字母后缀的同前缀版本，映射后触发降级拒绝（§7 #2、#4）。
**配方 5：动态生成 PKGBUILD 后的依赖存在性核验**
- 生成后用 `makepkg --printsrcinfo` 提取 `depends`/`optdepends`/`makedepends`，批量查官方 `pacman -Si <p>` 与 AUR RPC：`curl -sS 'https://aur.archlinux.org/rpc/?v=5&type=info&arg=<p>' | jq .resultcount`（为 0 即不存在）。注意 Arch 真名可能含下划线，拿不准用 `pacman -Qo` 查证，勿凭 PyPI 名硬套。
- 生成模板中的变量一律**双引号**（单引号致 `${pkgbase}` 等不展开）；pyproject extra 标记 `[...]` 须剥离（否则 optdepends 报非法字符 `[]`）；meta 依赖（仅拉入实际包）勿加版本锁。

---

## 5. 仓库级配置（config.toml，非 lilac.yaml）
lilac.yaml 是**包级**；以下在 **`~/.lilac/config.toml`**（`lilac2/tools.py` `mydir / 'config.toml'`、`const.py` `mydir = Path('~/.lilac').expanduser()`、`docs/setup.rst`）配置，对所有包生效，不写进单个包。仓库根的 `config.toml.sample` 只是**模板，须复制到 `~/.lilac/config.toml`**；放仓库根 lilac 读不到（启动 FileNotFoundError）且凭证误入 git。`github_token`、smtp `password` 等**仓库级凭证只在此处**，绝不进包级 lilac.yaml。
**配置键**
- `[bindmounts]`（`{src: dst}` 字典，如 `~/.cargo` → `/build/.cargo`）：devtools 构建环境内绑定挂载用于缓存，**仅 devtools `-d`/`-t` 生效**（`worker.py`），`build_prefix='makepkg'` 忽略；源目录不存在会自动创建。`tmpfs`（`[misc]` 段）：chroot 内挂 tmpfs 的路径列表（如 bazel 缓存），同样经 devtools `-t` 生效、`build_prefix='makepkg'` 忽略。
- `[nvchecker] proxy` 与 `~/.lilac/nvchecker_keyfile.toml`：nvchecker 取数密钥走独立 keyfile（仓库级凭证见上）。`max_concurrency`：**local** 取 `[lilac] max_concurrency`（默认 1）；**remote** 取 `[[remoteworker]] max_concurrency`（默认 1），二者独立。**`post_build` 全局串行锁**：`worker.py` 用 `with file_lock(mydir / 'post_build.lock'): post_build()`（flock 阻塞等待），故 `max_concurrency>1` 时各主机本地 `post_build` 仍串行（跨远程 worker 不共享）；与 `~/.lilac/.lock`（单实例锁）区分。
- `rebuild_failed_pkgs` 等运行参数同理为仓库级。`rebuild_failed_pkgs` **须显式配置**（直接索引无默认，sample 显式给出；省略会在本轮末尾抛 KeyError）；其真实语义是**控制 nvtake（oldver 记录）范围**：`true` 时构建成功的包都记录新版本；`false` 时仅 NvChecker 原因触发且实际构建过的包才记录——它**不是**「失败自动重试」开关（sample 注释有误导）。
- `[repository] destdir` **可省略**（sample 显式说明）：省略时得 `Path('')` = `.`（即仓库工作目录 `REPO.repodir`），`sign_and_copy` 仍签名并硬链接到该目录；包级 `staging: true` 则进 `./staging` 并邮件 `package-staged`。
- `[smtp]`：`host` 默认 `''`、`port` 默认 `0`、`use_ssl` 默认 False 时 `connect()` 走 localhost 的 25 端口（sample 注释把端口误写为 53）；`username` 与 `password` **同时存在**才 `login`；`use_ansi` 控制邮件正文是否保留 ANSI 色码。
- 其余仓库级项（`config.toml.sample`）：`[lilac] logurl`（模板占位 `${pkgbase}`/`${datetime}`/`${timestamp}`）、`commit_msg_prefix`、`user_agent`（设 `api.s.headers['User-Agent']`，与包级 `update_on.user_agent` 不同）、`unsubscribe_address`、`[envvars]`；`[misc] prerun`/`pacman_conf`（本地与远端 pacman 更新均传 `--config`）。
- `dburl` / `schema`（[lilac] 段）：构建历史库连接（**PostgreSQL**，如 `postgresql:///`），schema 默认 `lilac`；**需先手动执行 `scripts/dbsetup.sql` 初始化一次**；`db.py` 用 psycopg2 连接池。`UpdatedFailed`（目录有 git 变更）与 `FailedByDeps`（上次缺的依赖已补齐）**与 db 无关**：来自 `~/.lilac/store` 的 `failed_info` 与 git diff；db **仅**影响 `is_last_build_failed`、throttle 及 OnBuild 的版本比对抑制/`on_build_vers` 填充（OnBuild 触发本身不查 db）。**无 db 时**：OnBuild 仍触发，仅不做版本比对跳过、`_G.on_build_vers` 为空；`is_last_build_failed`、throttle 不生效，不影响 `UpdatedFailed`/`FailedByDeps`。
- `disable_local_worker`（禁用本地 worker，仅用远程）、`[lilac] git_push`（调度结束后是否 `git_push()` 同步仓库）、`[lilac] send_email`（是否实际发送构建邮件，`false` 则 `sendmail` 直接返回）。
- `postbuild`（[misc] 段）：**每包**构建结束后执行的命令列表，环境变量注入 `PKGBASE`/`RESULT`/`VERSION`/`PACKAGE_FILES`（命令异常只记录日志）。`postrun`（[misc] 段）：每轮调度结束后执行的命令（如 `upload-packages` 上传产物到外部服务器）；`[misc] prerun`/`postrun` 是**本地 argv 列表**（`subprocess.check_call`），`prerun` 在 `git_reset_hard`/`git_pull` 之前。
- **产物收尾**：lilac 只做 `sign_and_copy`（gpg `--detach-sign` + 硬链接）进仓库目录，**不更新 pacman 仓库 db**（`docs/setup.rst`：用外部 `archrepo2`，或 `postrun` 上传到另一台服务器跑 `archrepo2` + HTTP）。
- **必需配置段**：`[repository]`（`name`/`email`/`repodir` 直接索引）、`[lilac] name`/`email`/`master`/`send_email`/`git_push`、`[nvchecker]`、`[misc]`、`[smtp]`、`rebuild_failed_pkgs`；缺段/缺键启动期 KeyError（`rebuild_failed_pkgs` 与 `[lilac] git_push` 在收尾期访问，见上）。
- **远程 worker**：`[[remoteworker]]` 需 `enabled=true` 才纳入，且**排在 local 之前**；`name`/`host`/`repodir` 三键必需：`name` 兼作 git remote 名、`host` 为 SSH 目标、`repodir` 为远端库路径；`[[remoteworker]] prerun`/`postrun` 是远端 shell **字符串**（`ssh -T <host> <cmd>`），与 `[misc]` 的本地 argv 列表在类型与执行端均不同。远端 worker 进程独立读**本机** `~/.lilac/config.toml`（`remote/worker.py` `read_config()`）与 `[envvars]`（`os.environ.update`），否则启动即 FileNotFoundError；`[envvars]` 与 `~/.lilac/gnupg` 不自动同步到远端，需各自部署。依赖产物与构建产物靠 **rsync 双向同步**：`sync_depended_packages` 将依赖包推到 `<host>:<repodir>`，`fetch_files` 将 `*.pkg.tar.zst/xz` 从远端 rsync 回本地——「远端缺依赖包 / 产物未回传」按此排障。
**顶层调度与日志**（`lilac`）
- **调度防护与收尾**：分支守卫（非 `master`/`main` 中止）；单实例锁 `~/.lilac/.lock`；顶层未捕获异常邮件发 **`[lilac] master`（`config['lilac']['master']`）而非包维护者**（该邮件仅覆盖 `main()` 捕获的异常；`setup` 失败或 `start_build` 之外的 Ctrl-C 不在此列，退出码非 0）；`finally` 无条件执行 `finish_batch` / 写 `D['failed']` / `nvtake` / `git_reset_hard`，`git_push` 与 `postrun` 按配置执行。
- **日志位置与启动边界**（`setup()`）：建 `~/.lilac/log/<时间戳>/lilac-main.log`（重定向 stdout/stderr）、`~/.lilac/build.log` 与 `~/.lilac/build-log.json`（structlog JSON）；未设 `MAKEFLAGS` 时自动 `-j<CPU>`；`prctl.set_child_subreaper(1)`；取 `~/.lilac/.lock` 后 `chdir(REPO.repodir)`。
- **命令行模式 nvdata 覆盖与跳过**：`pkgs_from_args` 非空时 `care_pkgs` 仅含点名包、`DEPMAP[pkg]`、`UpdatedFailed`/`UpdatedPkgrel`，nvchecker 只检这些包；OnBuild 闭包引入但不在 `nvdata` 的包打 `X not in nvdata, skipping` 并 `buildsorter.done()`、回退 `current_task_count`。
- **防过载与饥饿单包启动**：`overloaded` 时 `futures_wait` 以 60s 超时重试；`starving`（无运行中任务）且正常挑选为空时，仅在 `workermans[0]` 按「优先级＋上次内存（无记录按 10GiB）」排序启 1 包——解释「并发>1 却只跑 1 个 / 每 60s 停顿」。
- **构建优先级**（`buildreason_priority`，数值越小越先）：`UpdatedPkgrel`=0；`NvChecker` 含 `manual` source=0；`NvChecker` 仅当 `len(r.items) > 1 or r.items[0][0] > 0`（多 source 或非首项 rebuild）时=1，**首项单 source 普通 `NvChecker` 落到 `return 3`**；`UpdatedFailed`=2；`Depended` 沿 `revdepmap` 继承 `building_priority(revdepmap, r.depender)`；其余=3（`building_priority` 对包自身及 `revdepmap` 传递闭包的构建原因取 `min`）。**nonexistent-deps 邮件**：逐包 `send_error_report` 给维护者发「lilac.yaml 指定了不存在的依赖」并列直接/间接缺失项，**不中止本轮**（见 §7 #5）。
- **首次运行与落盘边界**：无 `D['last_commit']` 时用 `EMPTY_COMMIT`（空树）使全仓视为 changed；`finally` 记 `git_last_commit()`；`failed_info` 仅持久化有 `nvdata` 的失败包并删成功/已移除包；`lilac2.db` ImportError 时降级 `db.USE=False`。
**部署与运维前置速查**（基于 docs/setup.rst、cleanup.rst、alarm.rst；以下为上游 `docs/` 的部署示例，按实际环境调整）
- **运行环境**：完整 Arch（非 Docker/异发行版），`lilac-git` + `devtools-archlinuxcn`（规避 `--keep-unit` MR197）、`python-psycopg2`、Python≥3.13；PostgreSQL 需 `initdb --locale en_US.UTF-8` + `createuser/createdb -O lilac lilac`。
- **用户/权限**：`useradd -m -g pkg lilac`；sudoers 需 `Defaults env_keep += "PACKAGER MAKEFLAGS GNUPGHOME BUILDTOOL LOGDEST"` 与 `%pkg ALL= NOPASSWD: /usr/bin/build-cleaner, /usr/bin/extra-x86_64-build, /usr/bin/multilib-build`（自定义 `build_prefix` 缺对应条目会直接构建失败）。
- **GPG**：构建用户生成无口令 key，`GNUPGHOME=~/.lilac/gnupg`（`const.py:11`），用于 loopback 签名与 `recv_gpg_keys` 收 `validpgpkeys`。**常驻与调度**：cron/systemd.timer + `loginctl enable-linger`（worker 经 `systemd-run --user` 依赖 `/run/user/$UID/bus`，`systemd.py`）；用 `machinectl shell lilac@` 而非 su/sudo。
- **清理**：tmpfiles.d 30d 与 `systemd-tmpfiles-clean.timer`、root 跑 `build-cleaner` 清 chroot、`lilac-cleaner -f` 清仓库下载/解包文件（取 `~/.lilac/.lock`，`scripts/lilac-cleaner`）。**易踩坑**：`makepkg.conf` 改 `PKGDEST` 致找不到产物；git 配 committer 名/邮箱及 `git config --global maintenance.autoDetach false` 防 `HEAD.lock`；SSH 推送需先 `ssh aur@aur.archlinux.org` 接受主机密钥。
- **ARM 跨架构**：ARM 用 `devtools-archlinuxcn`/`devtools-cn-git`/`devtools-arm-git`，`alarm/devtools-alarm` 与 `extra/devtools` 不可用，`any` 包跨架构 chroot 可能因签名不匹配失败（alarm.rst）。

---

## 6. 自纠错表（生成后逐条核对：配置静态自检；运行故障见 §7）
| 检查项 | 错误表现 | 修正 |
|---|---|---|
| `maintainers` 为空 | 构建失败通知缺失（与 `aur_pre_build` 白名单形参无关） | schema 必填（唯一顶层 required）；运行时容忍省略并回退，但按规范应填写；可只写 `github`（`email` 形如 `"Name <user@host>"`），空值有继承/回退链（§1） |
| `source` 非法 | nvchecker 报错 | 参考 §4.2 与 nvchecker 文档，不凭空写 |
| `github:` 非 `owner/repo` | 解析失败 | 两段式；`gitlab`/`gitea` 需 `host:` |
| `pre_build`/`post_build` 引用的函数不存在 | AttributeError（加载时 getattr(api,name)） | 仅用 lilac2/api.py 导出函数 |
| `post_build_always` 函数签名缺 `success` | 构建报错 | 写 `def post_build_always(success)` |
| `prefix` 与实际 tag 不符 | 版本带多余前缀 | 去掉或修正 prefix |
| `time_limit_hours < 0` | ValueError | 改正数（=0 合法） |
| `pre_build` 与 `pre_build_script` 同时写 | 不报错，但优先级取决于 YAML 键顺序（后遍历者覆盖前者，见 §1），非固定胜出 | 二选一，避免混淆 |
| 取数规则产出版本 ≤ 仓库现有 | 构建前降级检查拒绝 | 修正 tag 策略/prefix 保证单调递增 |
| PKGBUILD groups/replaces 命中官方包 | 构建前冲突检查拒绝 | 与官方协商或改名 |
| `repo_depends` 名非目标打包仓库包 | 构建顺序/触发失败 | 只列目标打包仓库提供的包 |
| `aur_pre_build` 白名单实参与实际 AUR 打包者不符 / 命中 `AUR_BLACKLIST` | `aur_pre_build` 校验失败（构建前，下载 AUR 文件前） | 按 AUR 页面 Last Packager 校验；若为 `'lilac'`（已被接管）则改取 Maintainer 栏，且不在 `AUR_BLACKLIST`（见 §2）；黑名单命中非配置可修，需换维护者/包名 |
| 可自动检测版本却用 `manual` | 版本永不自动更新，须人工改所填版本号 | 优先自动 source；仅上游无取数手段才用 `manual` |
| VCS 包误加 `use_max_tag` 或误以为必须 | 版本语义变化 | 默认 `1.<count+1>.<rev>` 协议版本即可，要语义版本再加（仅 git 支持，返回 tag 列表） |
| 依赖 soname/ABI 破坏事务 / 下游漏加 `alias` | — | **见 §7 #9**（权威）；别名目录与触发见 §4.2、§4.7 |
| 提供方写未版本化 `provides: libfoo.so` | — | **见 §7 #10b**（权威）；规则见 §4.7 |
| `optdepends` 含 `[]`、模板变量不展开 / 依赖不存在 | — | **见 §7 #14、#15**（权威）；配方见 §4.8 配方 5 |

---

## 7. 故障速查（按构建生命周期）
统一诊断模板：**先读 lilac 邮件/日志的失败类型**（邮件模板来自 `lilac2/l10n/*/mail.ftl`，文案随版本，关键看**类型**而非逐字），再定位「生命周期阶段」。下表为各阶段失败类型与处置；具体文案以实际邮件为准。
| # | 阶段 | 失败类型（语义） | 典型触发 | 处置方向 |
|---|---|---|---|---|
| 1 | 版本探查 | nvchecker 取数失败 / 无新版本 | token 失效、源 404、正则不匹配 | 查 `update_on` 配置与 keyfile；`lilac <pkg>` 重探查；若 `_G.newver is None`：先核对服务器实际 yaml + 复现 nvchecker 配置 + `pre_build` 加 None 防护（§4.8 配方 3） |
| 2 | 版本探查 | 版本非单调递增（降级） | tag 策略产版本 ≤ 仓库现有 | 修正 `prefix`/`use_max_tag`；必要时 `updpkgsums` |
| 3 | 构建前 | 重建被跳过（无需重建） | 依赖未变 / alias 未声明 | 确认是否真需重建；缺失则补 `alias`/`update_on_build` |
| 4 | 构建前 | 官方 groups/replaces 冲突 + 目标打包仓库降级 | srcinfo `groups =` 命中 `_official_groups`、`replaces =` 命中 `_official_packages`，或 pkgname 版本 ≤ 目标打包仓库现有（`pkgbuild.check_srcinfo`；不查重名或 provides 冲突） | 改名或与官方协商，或修正 tag 策略保证版本递增 |
| 5 | 构建前 | 依赖环 / 依赖不存在 | `repo_depends` 指向目标打包仓库不存在的包 | 修正 `repo_depends`/`repo_makedepends`；会逐包发 `nonexistent-deps` 邮件给维护者（列直接/间接缺失项）但**不中止本轮**（§5） |
| 6 | 构建前 | 触发原因判定异常 | `_G` 上下文未填充或 source 配置错 | 检查 `update_on` 与钩子取 `_G` 方式 |
| 7 | 构建中 | 超时（time_limit） | 构建超 `time_limit_hours` | 调大时限或优化构建 |
| 8 | 构建中 | 构建失败 | PKGBUILD 错、patch 失败、编译错 | 本地 `single_main` 复现；改 PKGBUILD/钩子 |
| 9 | 构建中 | 依赖事务破坏（soname/ABI，**权威处置**） | 依赖升级 so 版本，下游 `<pkg>` 链接旧 so 未重建（`:: 安装 <dep> (<newver>) 破坏依赖 'libxxx.so=N.M.0-64'（<pkg> 需要）` → `无法准备事务处理`/`更新已中止`） | 下游 `<pkg>` 的 `lilac.yaml` 加 `alias: <名>`（§4.2 别名目录）随依赖版本变化触发重建；目录外冷门 so 退回手写 `source: alpm` + `provided`/`strip_release`；`repo_depends`/`update_on_build` 仅作补充不替代 so 探测；已加 alias 仍报则手动 `lilac <pkg>` 重建并检查进仓库顺序（§4.7） |
| 10 | 构建后 | 推送/commit 失败 | git push 冲突、AUR 推送无权限 | rebase 重试；确认 co-maintainer 权限 |
| 10b | post_build 校验（仅启用该函数的包） | 未版本化 `.so` provides 被 `check_library_provides()` 拒绝 | 提供方 `provides=('libfoo.so')` 无版本 / `add_provides('libfoo.so')` 无版本，且该包 post_build 显式调用了校验 | 改为版本化 `libfoo.so=1`（§4.7） |
| 11 | 构建前 | `aur_pre_build` 校验失败（maintainers 白名单不符 / 命中 `AUR_BLACKLIST`） | `aur_pre_build` 内、下载 AUR 文件前校验页面解析出的 `who`：`maintainers` 白名单不符或命中硬编码 `AUR_BLACKLIST` | 按 AUR 页面 Last Packager 校验；若 Last Packager 为 `'lilac'`（已被接管）则改取 Maintainer 栏，且不在 `AUR_BLACKLIST`（§2）；黑名单命中非配置可修（改 `maintainers` 白名单无法绕过），需换维护者/包名 |
| 12 | 全周期 | 限频（throttle）抑制触发 | `lilac_throttle` 周期内**照常检查**但该 source 不加入触发原因（非漏检） | 确认是否真需立即重建；必要时移除/缩短 `lilac_throttle` |
| 13 | 构建后 | 包构建成功但仓库没更新 | lilac 只产出并签名包目录，**不更新 pacman 仓库 db**（repo-add 由外部 `archrepo2`/`postrun` 处理） | 检查上传/`archrepo2` 链路、staging 目录是否已 promote、硬链接目标目录 |
| 14 | 构建前 | 动态生成 PKGBUILD 的 `optdepends` 报非法字符 `[]` | pyproject extra 标记 `[...]` 未剥离 | 剥离 `[...]`（§4.8 配方 5） |
| 15 | 构建前 | 生成模板变量不展开 / 依赖不存在 | 单引号致 `${pkgbase}` 不展开、meta 依赖加了版本锁、PyPI 名 ≠ Arch 真名 | 变量一律双引号、meta 依赖勿加版本锁；用 `makepkg --printsrcinfo` + `pacman -Si`/AUR RPC/`pacman -Qo` 核验（§4.8 配方 5） |
| 16 | 构建前 | 依赖本批/此前失败（dependency-issue-failed / -this-batch） | 本批缺依赖产物，按 e.deps==faileddeps 分本批失败与此前失败 | 先修失败依赖包再重建本包 |
| 17 | 构建前 | 维护者信息/github 邮箱错误（maintainers-error、github-token-not-set/github-email-error/github-email-private/unsupported-maintainer-info） | 未配 github_token、邮箱不公开、条目格式非法（发信给 git 维护者） | 配置 github_token、公开邮箱或改写 {github,email} / 修正条目格式（§1 maintainers 解析链） |
| 18 | 构建前 | lilac.yaml 加载错误（lilac-yaml-loadding-error） | YAML 语法/钩子函数名 getattr/字段类型等加载期异常，该包整包不入本轮构建（§1 容错边界） | 按 §1 加载期报错清单修正 PKGBUILD/lilac.yaml |
| 19 | 构建后 | AUR 上游获取失败（packaging-error-aur / AurDownloadError） | aur_pre_build 抓取 AUR 包失败 | 查 AUR 网络/包名/权限，与 #10 推送失败区分 |
| 20 | 全周期 | update_on_build 的 db 查询异常（update_on_build-error） | get_update_on_build_vers 查构建库异常 | 查 dburl/schema 与 pkglog（§5），非 _G/source 配置问题 |

### #1 诊断骨架（版本探查 / `_G.newver is None`）
- **先 `git status`/`cat` 核对服务器实际 lilac.yaml**（本地未跟踪或 remote 不同步时，本地与服务器**不是同一份**，勿改错文件）。
- 复现 nvchecker 配置：从 `load_managed_lilacinfos(<目标打包仓库目录>)` 得 `infos`，调 `_gen_config_from_lilacinfos(infos)` 仅得三元组 `(newconfig, counts, errors)`（**不写文件、不加 `__config__`**）；手动补 `__config__`（`oldver`=`~/.lilac/oldver`、`newver`=`~/.lilac/newver`）写成 TOML，再以 `cwd=<目标打包仓库目录>`、`PYTHONPATH=<lilac 源码根>` 跑 `nvchecker -c <生成的 toml> --keyfile ~/.lilac/nvchecker_keyfile.toml` 观察每源事件（写 `~/.lilac/nvchecker.toml`、`--keyfile`、`PYTHONPATH` 与 `cwd` 实由 `packages_need_update` 完成）。对照表：

| 现象 | 判别 | 处置 |
|---|---|---|
| `'NoneType' object has no attribute 'items'` | `~/.lilac/oldver` 损坏（非合法 TOML） | 备份并清空/修复 `~/.lilac/oldver` |
| 空 `<source>:` 值 | `_gen_config_from_lilacinfos` 将已存在的空值键填为 `pkgbase`，退化成包名查上游→404→`_G.newver is None` | 显式填写上游仓库名/包名；`vcs:`/`use_max_tag:` 等须整键省略（§1） |
| `update_on` 空条目（非 dict） | `errors[name]='not array of dicts'`，加载/生成阶段 AttributeError | 补完整 dict 条目 |
| `nvdata` 首条为 `(None, None)` | 本轮无 updated/up-to-date 事件即填 `(None, None)`，临时失败同样如此，须结合 nvchecker 日志判别 | 核查 source 配置/keyfile/上游取数，先手动跑通 nvchecker 再重建 |
> 扩展阅读：`lilac2/l10n/*/mail.ftl`（`zh_CN`/`en`）是失败邮件模板的权威源；排查时以实际邮件「类型字段」为准，不在本表逐字对照。

---

## 8. 扩展 SOP（随 lilac 升级维护本技能）
lilac 自身会演进；本技能遇到下列变化时按图更新，避免快照失效：
| 变化 | 去哪改 | 动作 |
|---|---|---|
| 新增/调整 `update_on` source 或别名 | §4.2、§4.6 | 先查 `lilac2/aliases.yaml` 与 nvchecker 文档，补写法与分类 |
| 新增 LilacInfo 字段或钩子 | §1、§2 | 对照 `lilac2/lilacyaml.py` FUNCTIONS / `lilac2/typing.py` |
| API 签名/行为变化 | §2、§3 | 对照 `lilac2/api.py` 与各 api 小节函数 |
| 构建管线/触发原因变化 | SKILL 运行原理、§7 | 对照 `lilac2/worker.py` / `cmd.py` / `nomypy.py` |
| 失败类型文案变化 | §7 | 以 `lilac2/l10n/*/mail.ftl` 的**类型**为准，不逐字抄 |
| 仓库级配置项变化 | §5 | 对照 `config.toml.sample` |
原则：本技能写「规则与字段契约」，**不写具体包版本/快照**；一切易变量以 `lilac2/*` 源码与 `schema-docs/` 为权威源，生成配置时按 SKILL 步骤 2 实查上游。
