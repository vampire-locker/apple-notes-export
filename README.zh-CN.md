# Apple Notes 导出工具

一个运行在 macOS 本地的 CLI 工具，用来把 Apple Notes 备忘录导出为适合长期保存的本地归档，当前以 Markdown 为主输出，同时尽量保留文件夹结构和附件。

English documentation: [README.md](README.md)

## 这个工具解决什么问题

Apple Notes 本身没有一个适合长期文件化管理的批量导出方式。这个工具提供一个完全本地的 CLI 流程，用来预览 Notes 结构，并导出为便于长期保存、阅读和后续迁移的 Markdown 文件与配套资源目录。

## 功能特性

- 导出前先预览账户和文件夹
- 预览时可选统计笔记数量
- 保留 Apple Notes 原有文件夹层级
- 每条笔记导出为 `笔记名.md`
- 每条笔记默认额外生成同名 `笔记名.meta.json` 元数据文件
- 附件导出到同名 `笔记名.assets/` 目录
- 可通过 `--include-raw-html` 额外导出 `笔记名.source.html`
- Markdown 中使用相对路径引用附件和内嵌图片
- 生成 `export-report.json` 和 `export-report.txt`
- 锁定笔记默认延期到最后统一重试，不打断主导出流程

## 运行要求

- macOS
- `python3` 3.8+
- `osascript`
- 正常的 macOS 桌面登录会话
- 当前终端或代理宿主已被允许控制“备忘录”
- 不依赖第三方 Python 包

## 安装

在仓库根目录执行：

```bash
python3 -m pip install .
```

安装后，当前 Python 环境里会得到 `notes-export` 命令。

如果你是在本地参与开发，也可以用可编辑安装：

```bash
python3 -m pip install -e .
```

## 快速开始

已安装 CLI：

```bash
notes-export preview
notes-export preview --count-notes
notes-export export --output ./exports
```

直接在本地克隆仓库里运行：

```bash
python3 scripts/notes_export.py preview
python3 scripts/notes_export.py preview --count-notes
python3 scripts/notes_export.py export --output ./exports
```

导出指定账户和文件夹：

```bash
notes-export export --output ./exports --account iCloud --folder 示例分类/示例子分类
```

定位慢导出时，可以开启性能分析：

```bash
notes-export export --output ./exports --account iCloud --folder 示例分类/示例子分类 --profile
```

如果你也想保留原始 HTML sidecar：

```bash
notes-export export --output ./exports --include-raw-html
```

## 导出结构

```text
exports/
  iCloud/
    示例分类/
      示例子分类/
        示例笔记.md
        示例笔记.meta.json
        示例笔记.source.html
        示例笔记.assets/
          inline-image-1.png
          附件.pdf
```

其中 `*.source.html` 只会在启用 `--include-raw-html` 时生成。

## 锁定笔记处理方式

锁定笔记默认不会打断主导出阶段。

CLI 的处理顺序是：

1. 先导出当前可读取的未锁定笔记
2. 将锁定笔记加入延期列表
3. 主阶段完成后提示你去 Notes 中统一解锁
4. 回车后一次性重试所有延期锁定笔记
5. 如果仍有笔记不可读，可选择再次重试，或结束并跳过剩余锁定笔记

## 报告文件

`export-report.json` 提供机器可读的导出结果，包含：

- 已导出笔记数量
- 失败笔记数量
- 延期锁定笔记数量
- 延期后成功导出的锁定笔记数量
- 最终仍跳过的锁定笔记数量
- 附件与内嵌图片数量
- 元数据文件与原始 HTML sidecar 数量
- 总时长秒数

`export-report.txt` 提供面向用户的摘要。

如果在 `export` 时加上 `--profile`，两个报告里还会附带一组耗时拆解，覆盖：

- 扫描 Notes 库耗时
- 查找笔记耗时
- 正文抓取耗时
- plaintext 抓取耗时
- 附件枚举耗时
- 附件暂存耗时
- Python 侧复制、渲染、写盘耗时

如果 profile 里主要时间集中在“正文 body 耗时”，瓶颈通常在 Apple Notes 自动化本身，而不是本地写文件。

## 仓库说明

- 运行时交互提示默认使用中文
- 命令名和参数保持英文
- `exports/` 之类目录属于本地导出产物，不建议提交到仓库
- GitHub Actions CI 会在 macOS 上跑单元测试，覆盖支持的 Python 版本

## 已知限制

- 在受限沙箱、无头会话、远程自动化环境中，Apple Events 可能不可用
- 导出速度主要受 Apple Notes 脚本接口和 Apple Events 响应速度限制，尤其是在抓取笔记正文 HTML 时
- Apple Notes 的复杂格式能力强于 Markdown，部分复杂样式仍可能退化
- 常见 HTML 表格会转换为 Markdown 表格，但非常复杂的表格仍可能需要手工调整
- 附件导出已覆盖常见情况，但并未对所有 Notes 附件类型做完整验证
- Notes 官方脚本接口不支持通过传入密码来自动解锁笔记

## 隐私说明

- 工具仅在本地运行
- 不会主动上传笔记内容
- 导出结果会写入你指定的本地输出目录
- 附件在导出过程中会短暂落到 macOS 临时目录，再在复制到最终导出目录后立即清理
- 如果导出过程中被强制中断，系统临时目录里可能残留尚未来得及清理的附件暂存文件
