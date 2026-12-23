# TutorOS Paper

TutorOS Paper 是从 [TutorOS 教师工作台](https://github.com/naogua690-hue/TutorOS) 独立出来的本地出卷与试卷排版工具。老师可以用它把命题要求、AI 草稿或已有试题整理成可编辑、可打印的试卷。

- **直接出题**：在「AI 设置」中配置自己的模型接口，然后输入命题要求。
- **生成命题指令**：把指令复制到常用 AI，拿到回复后粘贴回 Paper。这条路径无需在 Paper 中配置 API Key。
- **整理已有试题**：直接粘贴题目，核对题组、分值和答案，再预览和导出。这条路径无需调用 AI。

支持导出 Word 和 PDF，可切换学生卷、教师版和答案简版。Word 数学公式可以继续编辑。正式印发前，请在预览中核对题目、答案和配图。

## 本地启动

安装 **Python 3.11+** 和 **Node.js 24+**，然后从 [v1.0.0 发布页](https://github.com/naogua690-hue/TutorOS-Paper/releases/tag/v1.0.0) 下载源码并解压。首次启动需要联网安装依赖。

- **Windows**：双击 `start.bat`。
- **macOS / Linux**：在项目目录运行 `bash start.sh`。

启动后打开 [本机工作台](http://127.0.0.1:18799)。Linux 导出中文 PDF 时，请安装中文字体，例如 Noto CJK。

采用 [MIT 许可证](LICENSE)。内置教学技能的来源和许可见[教学技能说明](education/README.md)。
