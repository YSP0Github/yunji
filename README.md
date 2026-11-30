# 云记 · 文本加工台

> 把剪贴板里的东西认出来，一键变成你要的样子。

JSON 压成一行、SQL 排好版、时间戳翻成日期、URL 拆出参数、Base64 解出原文、JWT 看清过期时间、CSV 转成 Markdown 表格——这些都是每次都要开一次网页工具、或者手敲几行脚本的活。云记把它们收进一个 `Ctrl+Alt+Space` 里。

![界面示意](docs/demo-dark.png)

浅色主题：

![浅色主题](docs/demo-light.png)

## 它解决了什么问题

旧版云记是一个 PyQt5 文本编辑器：打开、保存、查找替换、Python 高亮。功能没错，但记事本能做、VSCode 做得更好，所以装上之后大概率不会再打开第二次。

1.0 把它改成只做一件事：**识别 + 加工**。你不需要先告诉它"这是 JSON"，它自己认；认完直接把能做的动作列出来，默认推荐的那个按 `Ctrl+Enter` 就执行。

## 核心体验

- **全局热键**：`Ctrl+Alt+Space` 随时呼出，自动抓走剪贴板内容，不打断手上的活
- **自动识别**：JSON、JSON Lines、Python 字面量、SQL、时间戳、ISO 时间、URL、Base64、JWT、颜色、UUID、CSV、Markdown 表格、数字列表
- **三栏布局**：左输入、中动作、右输出，输入输出都带语法高亮
- **链式加工**：输出可以一键"替换回输入"，接着做下一道工序
- **托盘常驻**：关窗口不退出，双击托盘图标即可唤回；历史记录里能翻回上一次的结果
- **深色 / 浅色**：两套配色，跟随你的习惯

## 能做什么

| 识别到 | 可用动作 |
| --- | --- |
| JSON | 美化、压缩成一行、键名排序、转 Python 字面量、转 CSV、提取所有键路径 |
| JSON Lines | 合并成 JSON 数组、转 CSV |
| Python 字面量 | 转 JSON、pprint 美化 |
| SQL | 格式化（关键字大写、按子句换行）、压成一行 |
| 时间戳 / ISO 时间 | 转本地时间、转 ISO 8601、秒↔毫秒、日期转时间戳 |
| URL | 解码、编码、拆解查询参数、去掉 utm_* 等追踪参数 |
| Base64 | 解码（自动识别 UTF-8 / GBK）、编码、解码后顺手美化 JSON |
| JWT | 解析 Header / Payload，标注签发、生效、过期时间 |
| 颜色 | HEX / RGB / HSL 互转、判断该配深色字还是浅色字、生成五档色阶 |
| CSV / Markdown 表格 | 转 JSON、转 Markdown 表格、对齐列宽、转 Tab 分隔 |
| 数字列表 | 合计、均值、极值、中位、极差 |
| 任意文本 | 去重行、排序、删空行、加行号、大小写、字数统计、提取链接 / 邮箱 / 数字、转义为字符串 |

共 40 多个动作，全部是纯函数实现，可单独测试。

## 快捷键

| 快捷键 | 作用 |
| --- | --- |
| `Ctrl+Alt+Space` | 全局呼出 / 收起窗口 |
| `Ctrl+Enter` | 执行推荐动作 |
| `Ctrl+Shift+C` | 复制结果 |
| `Ctrl+L` | 从剪贴板抓取 |
| `Ctrl+O` | 打开文件到输入区 |
| `Ctrl+S` | 保存结果 |
| `Ctrl+H` | 加工历史 |
| `Esc` | 收起窗口 |

> 全局热键被别的软件占用时，程序会在托盘提示，双击托盘图标同样能唤出。

## 安装运行

```bash
# 直接用（需要 Python 3.9+ 与 PyQt5）
python -m yunji

# 或者安装成命令
pip install -e .
yunji
```

Windows 上也可以直接双击仓库根目录的 `启动云记.bat`（默认调用 `G:\miniconda3\envs\python_3.11` 的解释器，找不到就退回系统 `pythonw`）。

启动时可以直接带一个文件：

```bash
yunji notes.sql
```

其他参数：

```bash
yunji --classic        # 打开旧版纯文本编辑器
yunji --no-hotkey      # 不注册全局快捷键
yunji --hidden         # 只在托盘里待着
yunji --version
```

## 开发

```bash
python -m pytest          # 纯逻辑测试，不需要图形界面
```

项目结构：

```text
yunji/
  app.py              # 入口：托盘、全局热键、单实例
  main_window.py      # 三栏主窗口
  detectors.py        # 内容识别（纯 Python）
  transforms.py       # 40+ 加工动作（纯 Python）
  highlighters.py     # JSON / Python / SQL / Markdown 高亮
  theme.py            # 深色 / 浅色配色
  settings.py         # 配置与历史持久化
  hotkey.py           # Windows 全局热键
  editor.py           # 旧版纯文本编辑器（--classic）
  text_editor.py      # 旧版编辑器控件
  find_replace.py     # 旧版查找替换对话框
  syntax_highlighter.py
```

配置和历史写在 `%APPDATA%\Yunji\` 下（`settings.json` / `history.json`），删掉即恢复默认。

## 打包

```bash
python -m pip install pyinstaller
pyinstaller --noconfirm --windowed --icon yunji/editor.ico --name yunji yunji/app.py
```

注意：`dist/` 里现成的 `editor.exe` 是 0.5.0 的旧版编辑器产物，重新打包后请以新生成的 `yunji.exe` 为准。

## License

MIT
