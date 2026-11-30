# 云记 · Yunji

一个**文本查看器**，右侧挂着一个可展开的**文本加工台**。

查看器负责把文件看清楚：行号、语法高亮、查找、跳行、缩放，打开即用、只读不误改。
需要处理文本时，点右侧的「加工台」竖条展开侧边栏——它会把剪贴板里的 JSON、SQL、时间戳、URL、Base64、JWT、颜色、表格认出来，再一键转成你要的样子。

![文本查看器](https://raw.githubusercontent.com/YSP0Github/yunji/main/docs/demo-viewer.png)

![加工台展开](https://raw.githubusercontent.com/YSP0Github/yunji/main/docs/demo-workbench.png)

## 默认功能：文本查看器

- 行号 + 语法高亮：`.py` `.json` `.sql` `.md` `.yaml` `.ini`/`.toml` `.log`
- 查找（`Ctrl+F`，带命中计数、回车下一个、`Shift+回车`上一个）
- 跳到指定行（`Ctrl+G`）、自动换行（`Ctrl+Shift+W`）、`Ctrl+滚轮` 缩放
- 拖入文件、`Ctrl+O`、命令行传路径都能打开
- 编码自动识别（UTF-8 优先，失败时用 chardet 兜底）
- 超过 10 MB 只预览前 10 MB 并标注；二进制文件直接提示，不硬塞进编辑器
- 只读：查看器不会写回原文件，避免误改

## 侧边栏：文本加工台

侧边栏默认收起，点右侧竖条或按 `Ctrl+B` 展开，再点一次收起。

- **自动识别**：JSON、JSON Lines、Python 字面量、SQL、时间戳、ISO 时间、URL、Base64、JWT、颜色、UUID、CSV、Markdown 表格、数字列表
- **40+ 个动作**，按类型分组，默认推荐项高亮，`Ctrl+Enter` 直接执行

| 识别到 | 可用动作 |
| --- | --- |
| JSON | 美化、压缩成一行、键名排序、转 Python 字面量、转 CSV、提取所有键路径 |
| JSON Lines | 合并成 JSON 数组、转 CSV |
| Python 字面量 | 转 JSON、pprint 美化 |
| SQL | 格式化（关键字大写、按子句换行）、压成一行 |
| 时间戳 / ISO 时间 | 转本地时间、转 ISO 8601、秒↔毫秒、日期转时间戳 |
| URL | 解码、编码、拆解查询参数、去掉 utm_* 等追踪参数 |
| Base64 | 解码、编码、解码后顺手美化 JSON |
| JWT | 解析 Header / Payload，标注签发、生效、过期时间 |
| 颜色 | HEX / RGB / HSL 互转、深浅字判断、五档色阶 |
| CSV / Markdown 表格 | 转 JSON、转 Markdown 表格、对齐列宽、转 Tab 分隔 |
| 数字列表 | 合计、均值、极值、中位、极差 |
| 任意文本 | 去重行、排序、删空行、加行号、大小写、字数统计、提取链接 / 邮箱 / 数字、转义为字符串 |

- **取用选中内容**：查看器里选中一段文字 → 点「加工选中」，直接进加工台
- **链式加工**：结果可以「替换回输入」，接着做下一道工序
- **历史**：最近 40 次加工可回溯（时间、动作、输入预览）

![浅色主题](https://raw.githubusercontent.com/YSP0Github/yunji/main/docs/demo-light.png)

## 快捷键

| 快捷键 | 作用 |
| --- | --- |
| `Ctrl+Alt+Space` | 全局呼出加工台并抓取剪贴板（窗口在后台也能用） |
| `Ctrl+B` | 展开 / 收起加工台 |
| `Ctrl+O` | 打开文件 |
| `Ctrl+F` | 查找 |
| `Ctrl+G` | 跳到行 |
| `Ctrl+Shift+W` | 自动换行开关 |
| `Ctrl+L` | 展开加工台并抓取剪贴板 |
| `Ctrl+Shift+C` | 复制加工结果 |
| `Ctrl+Enter` | 执行推荐动作 |
| `F5` | 重新加载当前文件 |
| `Esc` | 依次关查找条 → 关加工台 → 收起窗口 |

> 全局热键被别的软件占用时，程序会在托盘提示，双击托盘图标同样能唤回。

## 安装运行

```bash
pip install yunji          # 发布到 PyPI 后即可直接装
yunji                      # 打开空的查看器
yunji path/to/file.log     # 直接打开一个文件
```

开发时也可以：

```bash
python -m yunji path/to/file
```

Windows 上双击仓库根目录的 `启动云记.bat` 也可以（脚本会优先用 `G:\miniconda3\envs\python_3.11` 的解释器，找不到就退回 `pythonw`）。

其他参数：

```bash
yunji --workbench      # 启动时就展开加工台
yunji --no-hotkey      # 不注册全局快捷键
yunji --hidden         # 只留托盘
yunji --classic        # 打开旧版纯文本编辑器
yunji --version
```

## 在 SeisY 里怎么用

单实例设计：已经开着一个云记窗口时，再次执行 `yunji 新文件` 不会开第二个进程，而是把文件送到现有窗口并置前。

```python
import subprocess
subprocess.Popen(["yunji", str(sac_or_log_path)])
```

如果 SeisY 本身就是 PyQt 程序、想共用同一个事件循环，用 `create_viewer()`：它复用宿主已有的 `QApplication`，只建窗口、不进事件循环，拿回来自己 `show()` 即可。

```python
import yunji

win = yunji.create_viewer(r"G:\data\run.log")
win.show()                      # 之后 SeisY 正常跑自己的 app.exec_()
win.open_path(r"G:\data\other.log")   # 想换文件随时调
win.set_drawer_open(True)       # 需要加工文本时展开侧栏
```

`open_viewer(path)` 是另一条路：先尝试把文件交给已运行的云记（立即返回 0），没有在跑时自己起完整实例并阻塞到窗口关闭，所以别在 SeisY 的 UI 线程里直接调它。

`import yunji` 本身只拿到 `__version__`，PyQt5 要等到 `create_viewer()` 被调用时才导入，不会拖慢宿主启动。

## 配置

配置与历史存在 `%APPDATA%\Yunji\`：

- `settings.json`：主题、置顶、是否自动抓剪贴板、加工台是否展开、窗口位置
- `history.json`：最近 40 次加工记录

删掉即恢复默认。

## 开发

```bash
python -m pytest          # 纯逻辑测试，不需要图形界面
```

项目结构：

```text
yunji/
  app.py              # 入口：单实例、托盘、全局热键、文件转发
  main_window.py      # 主窗口：查看器 + 侧边栏抽屉
  viewer.py           # 文本查看器：行号、高亮、查找、跳行、缩放
  workbench.py        # 加工台：抓取、识别、动作、结果
  detectors.py        # 内容识别（纯 Python）
  transforms.py       # 40+ 加工动作（纯 Python）
  filetypes.py        # 文件后缀 → 高亮语言（纯 Python）
  highlighters.py     # JSON / Python / SQL / Markdown / YAML / INI / 日志高亮
  theme.py            # 深色 / 浅色配色
  settings.py         # 配置与历史持久化
  hotkey.py           # Windows 全局热键
  editor.py           # 旧版纯文本编辑器（--classic）
```

## 打包

```bash
python -m pip install pyinstaller
pyinstaller --noconfirm --windowed --icon yunji/editor.ico --name yunji yunji/app.py
```

`dist/` 里现成的 `editor.exe` 是 0.5.0 的旧产物，重新打包后请以新生成的 `yunji.exe` 为准。

## License

MIT
