# course-study · 课程备考助手

把几节课的录像、字幕和课件整理成一章可以直接练的题。适用于 **Windows 上的 Codex 桌面端**，中文优先。

[下载安装包](https://github.com/vmikasa/course-study-skill/releases/latest/download/course-study.zip) · [下载示例手册](https://github.com/vmikasa/course-study-skill/releases/latest/download/demo-handbook.html) · [下载示例学习包](https://github.com/vmikasa/course-study-skill/releases/latest/download/demo-study.zip) · [MIT 许可证](LICENSE)

考前只剩半小时，先做哪道题？一道往年考过的计算题，今年老师又说“电路会少考一点”，还要不要练？`course-study` 把这些话放回前后几次课里看，按命题可能性给题目分级，另外告诉你时间有限时值得先练什么。你可以展开依据，回查老师原话和课件图。

| 想做什么 | 打开什么 |
| --- | --- |
| 跟着 AI 学一章，卡住了就追问 | **AI 学习包 ZIP**。内含带学说明、章节资料、原文、练习和进度文件 |
| 自己闭卷答题，考前快速回顾 | **离线答题手册 HTML**。按题型筛选、隐藏答案、查看自评要点、标记错题，按剩余时间安排练习 |
| 边看回放边读字幕 | 处理前说明还要 **逐字 SRT**，默认优先整理备考资料 |

![虚构统计学课程的离线答题手册，展示章节、剩余时间、题型选择和闭卷自测](docs/handbook.png)

## 先试一题

下载上面的示例手册，在浏览器本地打开。先答 Q01，再点「查看答案」。把时间改成 5 分钟，点「预览题单」，看看这一轮会练哪些题。示例来自两节虚构的统计学课，不需要账号、课程录像或模型。

想试带学，可以把示例学习包交给支持读取 ZIP 的 AI，发送这段话。

> 请先读根目录 START_HERE.md，再从第一章带我学。我只剩 10 分钟，先让我闭卷做一道题，等我回答后再讲解。请指出我漏了哪个得分点，最后给我本轮的进度增量。

如果对方打不开 ZIP，手动解压，先提供 `START_HERE.md`、`课程总览.md`、对应章节的教学资料和相关图片。

## 安装

1. 准备支持 Skill 的 Codex 桌面端和 Python 3.11 或更高版本。处理音视频时，另需将 `ffmpeg` 和 `ffprobe` 加入 PATH。已有字幕可以直接开始。
2. 下载 [course-study.zip](https://github.com/vmikasa/course-study-skill/releases/latest/download/course-study.zip)，把里面的 **course-study 文件夹** 放到用户的 `.codex\skills` 目录下。最终应能找到 `%USERPROFILE%\.codex\skills\course-study\SKILL.md`。已有同名目录时请先备份本地改动。
3. 在 Codex 里打开存放课程资料的工作区，新建会话并输入 `$course-study`。

也可以从源码安装。在仓库根目录打开 PowerShell 执行以下命令。

```powershell
$skills = Join-Path $HOME ".codex\skills"
New-Item -ItemType Directory -Force -Path $skills | Out-Null
if (Test-Path -LiteralPath (Join-Path $skills "course-study")) {
    throw "已存在 course-study，请先检查本地版本。"
}
Copy-Item -LiteralPath ".\course-study" -Destination $skills -Recurse
```

## 用自己的资料

把每门课放在单独的目录中。可以混放课堂录像、高清投屏录像、已有字幕、PPT、PDF 和考试通知，也可以直接粘贴老师发的消息。题型、范围和老师常用的说法记得多少就说多少，之后还可以补。

**已经有字幕和课件**

```text
$course-study 资料在 D:\Study\统计学。前三次课合起来讲完了第一章。
请直接用已有字幕，对照课件核对公式，整理这一章的 AI 学习包和考前答题手册。
老师说会有计算和简答，具体分数不清楚。不调用 Gemini。
```

**只有课堂录像，想先处理一节课**

```text
$course-study 这个文件夹里有两段同一节课的视频，教室全景有声音，高清投屏没有声音。
请先盘点文件，说明能读取哪些音画、需要哪些服务、预计处理多少分钟。
这次只保留课堂原文和随课标记，等这一章讲完再整合。
```

### 从一节课到一章

1. **按课记录。** 保留完整课堂原文、时间位置、改口和疑点。结合课件图和课间答疑，像听课的学生一样圈出值得回看的地方。口头禅只帮助定位。
2. **按章出题。** 同一位整合 Agent 通读相关课次，写出具体题目、可直接作答的答案和自评要点。独立审查者再检查「只学 S 会漏掉哪些容易拿的分」。一节课横跨两章时可以复用。
3. **按人复习。** 每完成一章，更新同一门课的资料包。带学时逐题试答，考前可以让导师根据错题和剩余时间另写一份个人精简手册，保留初稿供回查。

默认导出到课程目录的 `07_综合复习资料`。手册里的 **S / A+ / A / B** 依次表示很可能考、较可能考、有一定可能、通常不考。它们是基于现有资料的预测。题目没有固定配额，练习顺序可以根据时间和薄弱点调整。换浏览器、设备或更新手册前，先导出学习进度。

## 能力、成本与隐私

- **音画输入**取决于当前会话和可用工具。模型负责听辨、读图与判断，Python 脚本负责切片、归档、校验与导出。没有音频能力时可导入现有字幕，无法确认的内容保留疑点。
- **长课**默认按停顿切成约 180 秒的窗口，可分组交给子代理。主听模型通听，另外检查课间线索。正式收音核验需要 Windows 本地英语语音或自备数字音库。收音校验通过仍可能存在转录错误。
- **可选工具**包括本地 Qwen3-ASR、Whisper 和 Gemini。默认不启用本地 ASR，不捆绑模型和第三方程序。启用 Gemini 复听时，通过 `agy` 处理已授权的短片。主听与复核都会消耗相应服务的额度。详见[长课处理与复核成本](docs/advanced.md)。
- **分享前检查内容。** 只处理有权使用的材料。标准包和完整包可能含整节课原文、随课标记和课件图片。精简包省略课次全文。离线手册可以本地打开，处理过程使用的模型仍可能收到材料。不要把私人资料、进度或凭据提交到公开仓库。

## 开发与验证

从仓库根目录运行。示例使用预先写好的虚构材料和题目，演示本地导出，不调用在线服务。目标目录需尚未创建。

```powershell
python -X utf8 examples/demo.py "$HOME\course-study-demo"
python -X utf8 -m unittest discover -s tests
```

音视频测试需要 FFmpeg。可选的离线页面测试使用 Node.js、Playwright Core 和 Chromium，可通过 `PLAYWRIGHT_CORE` 和 `CHROMIUM_EXE` 指定路径。提交问题时请用虚构数据复现。

[Skill 入口](course-study/SKILL.md) · [音画处理](course-study/references/media.md) · [章节整合](course-study/references/synthesis.md) · [答题手册格式](course-study/references/exam.md) · [学习进度](course-study/references/sprint.md) · [维护与回归案例](docs/规则边界与回归案例.md)

项目代码、文档和虚构示例采用 [MIT 许可证](LICENSE)。第三方工具、模型和用户课程材料各自适用其原有许可。
