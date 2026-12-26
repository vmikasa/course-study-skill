# 音画处理

以下从 scripts 目录运行，路径一律用绝对路径。课程初始化见 course.md。只受托听辨已给片段时，直接执行独立听辨与报告即可。

## 实际听音

只受托核听零散片段时可以直接听写并报告范围。要累计整课覆盖并发布正式字幕，按下文逐窗登记。先听原音再看候选稿。音频无法呈现、被省略、截断或听不全，一律留待重试。不得按课件或相邻片段推写。禁止用工具读出校验码或把文件生成、工具调用成功、对齐成功当作已听。

**完整初听，按需重听。** 听者直接取音，完整听到后先留稿。回听针对具体疑点，保留完整问答、否定和改口。固定秒点或分块边界本身不要求重放。若有缺字、听感断裂或漏收，仍须核实并补齐。无法定位缺口就重新完整听。独立复听仍须另听完整选段。

1. `python media.py prepare ROOT LESSON 原音文件` 返回任务目录 D。新任务默认等效于 `--step 180000 --pad 3000 --adaptive`，时间单位毫秒。--track 从 0 起选音轨，--settings 指定单次配置。恢复时先查原计划，再用相同参数重做 prepare 验证来源。旧版固定 90 秒用 `--step 90000 --no-adaptive`。打开 `python media.py status D` 查缺口。主会话在首次取票前按[长课处理](long.md)运行 `python groups.py dispatch D`。长课默认直接委派子代理，已有分组用 work 接手。clip 只生成原片，不能登记。
2. 单会话用 `python media.py present D 0`，已分组用 `python media.py present D 窗号 --group 组号 --digits 数字目录`，返回一份 JSON 试听票。默认用 Windows 本地英语语音一次性生成数字音库。也可加 --digits 指向自备目录，内含 0.wav 到 9.wav 的独立英文读音，16 kHz 单声道 PCM16。试听副本在原片结束后加入一秒间隔和六位随机数字。它们不入正文、切片或时间轴。一次只呈现一个窗口。
3. 在支持 functions.exec 的桌面端可用以下 JS。只加载本机已检查的 Skill 自带 play.js，不执行课程目录中的脚本。初次缓存助手，后续每次用下一段自己的票。可在同一调用中取票并呈现，输出只留票号、原片哈希及音频，禁止打印编码。

~~~js
const dir = "C:/path/to/course-study/scripts"
const cmd = "Get-Content -Raw -Encoding utf8 -LiteralPath '" + dir.replaceAll("'","''") + "/play.js'"
const helper = await tools.exec_command({cmd})
if (helper.exit_code!==0) throw Error("找不到本机助手")
store("coursePlay",helper.output)
~~~

~~~js
const r = await tools.exec_command({cmd:"python -X utf8 'C:/path/to/course-study/scripts/media.py' present 'D:/path/to/D' 0"})
if (r.exit_code!==0) throw Error(r.output.slice(-300))
const ticket = JSON.parse(r.output)
store("lastTicket",ticket)
text({attempt:ticket.attempt,sha:ticket.sha,core:ticket.core})
await eval(load("coursePlay"))(ticket)
~~~

4. **在下一次调用中**，只有实际听清了课堂内容或确认无可辨语音，且听到末尾完整六位数字，才写入私有临时 JSON，执行 `python media.py record D 0 文件.json`。校验码用字符串保留前导零。票的 sha 与 attempt 原样复制，数字只从音频得出。课件、上下文、路径和哈希不能代替原音。试听码只能核对收到末尾，不证明听写正确。成功后可丢弃临时输入，保留 .heard.json、.receipt.json 与原片供审计。

~~~json
{"sha":"本票的原片哈希","attempt":"本票的尝试编号","audio_code":"实际听到的六位数字","model":"真实模型或会话标识","heard":true,"kind":"正课","text":"包含两端上下文的逐字稿","cues":["原话与位置"]}
~~~

kind 可选 正课、课间、课前后、答疑、拓展、混合、静音、待定。cues 仅用于标记值得回看的原话，可省略。无可靠语音时 text 留空，并写 silence_reason。单独记录疑点，未确认处标出听不清。已登记窗口只有明确需要撤回重听时加 --redo，原记录留历史，对齐和分组摘要需重核。没有收音证据的旧稿标为 legacy，可保留作底稿，不能直接提升为新核听结果。若多次故障，报告缺口并继续无关工作。

**断点续作。** 先查 `media.py status` 或分组 `work`。取票、工具成功呈现、实际听完整、成功登记是不同的事。主听以 `recorded` 计覆盖。若只是登记格式有误，原听者保有完整听辨且票仍有效时修正重交。缺音、截断、校验失败或换人后无可靠登记时，保留缺口，按原窗重新取票完整听并注明原因。不能只补听尾码。

按实际能力选能回传音画的视频工具。需要时先在本地截成短片，视频工具读取本地路径可能上传整个指定文件。用同一时间段的画面和声音，动作快时加密取帧，读小字取高清单帧。留意老师圈画或口头提示时指向的内容，标记时区分录屏新增批注与课件原有强调。缺动态画面时可退到原音配截图并注明。切勿仅传路径给纯文本模型就算听过。

## 任务记录

1. A 只追加复听疑点，B 独立通听并标记考点再精听，C 全正课逐句精校。没有底稿时首次大模型转写仍需完整听音。独立转写和巡听可以同一次完成。课间也检查教师补充。开启第二模型时先盲听，记录原始结果、证据和分歧，保留缺失的复核。可使用 gemini.py，见下文。
2. 用 `python media.py window D 12000 34000` 切带前后文的课堂短片。另加 `--screen 高清录屏 --anchors 映射.json` 合成高清画面和教师原声。逐段匹配翻页、光标或板书，映射形如 [[0,800],[60000,61000]]，每项为原音和录屏时间。仅一个锚点按固定偏移，未实测不得宣称同步。跨剪切分开处理。独立 PPT 按页核对并说明对应程度。
3. `python media.py inspect 草稿.srt 总时长毫秒` 只报告时间异常和空白。由 Agent 审查全稿，注意改口。保留原语逐字稿，另按需生成清洁版。资料不足时交付可用部分，绝不均分时间伪造同步。

## 独立复听

按用户确认的复核范围选段。课次整合者保留初稿和时间清单。默认包括所有可能改变备考判断的表述，不以主听模型是否自信为筛选条件。已启用的本地稿可用来发现疑点。给片段保留完整问答、转折、限定和改口，合并重叠区间，先统计片段数与预计听音分钟。若选段接近整课，先报告开销并让用户决定取舍。

**中性课程背景。** 主 Agent 按需给 GPT 和 Gemini 一小段背景。可从已核课件、课程档案或用户补充中提炼课名、章节、当前话题、常用术语、惯用语或发音习惯。只选对该听者获准分享的内容，不转发笔记、课件原件、聊天或个人信息。只授权音频或没有合适背景时就省略。

独立盲听从选背景开始。凡会暗示答案的内容都不带，包括初稿、候选词、他人判断和考试倾向。比如正在核对芯片型号，就只说“这节课讲可编程定时器”，连章节名里透露的型号也略去。背景只帮助理解，不能据此补词或改写原音。听不清就标疑点。

**默认允许自主补听。** 先独立听完整个目标片段。若指代不清、问答未完或可能还有转折、限定和改口，自行决定向前、向后或两侧多听，直到能理解这段话。按语义取舍，不设固定秒数，语境已足就停。补听继续盲听，不透露其他听者的结果。

按[听音分批](long.md#听音分批)交接，说明目标时间窗和该听者获准听取的范围。只授权指定短片时不越界，需要更多原音就报告方向和原因。遵守用户对服务、预算和复听范围的选择，不自动扩到整课。未启用 Gemini 或额度不足时，如允许 GPT 复听，另派全新 GPT 子代理。不因换模型重听已有有效结果。

**GPT 复听。** 新上下文的委派消息中直接写入筛选后的背景，附短片路径、原音起止毫秒和独立输出位置。可补听时提供取音方法。有任务目录 D 时，用 `python media.py window D 起点毫秒 终点毫秒` 取所需原音，听导出的 WAV，不翻阅任务目录中的稿件和复核资料。无法直接取音时，请主 Agent 按需补给相邻短片，不附判断。

**Gemini 复听。** 用 `--background "中性背景短句"` 传入已筛选的文字，不传文件路径。若工作路径含身份信息或暗示答案，用中性目录作 `--cache`。每次调用独立，补听时按需重带背景。若 Gemini 在 `uncertain` 指出缺哪一侧的上下文，主 Agent 在已授权的外发范围和预算内按下方流程另选补片，累计核对复听范围。把相关原句和必要的前后文放在同一片中，不附上次答案。保留原回执，补片单独登记。

交回实际听到的原音区间、原话、改口和仍存的疑点，注明补听与原片的关系。未收到或截断的部分保留缺口。GPT 听辨数组由主 Agent 按[二次整合](integrate.md#二次整合)用 `integrate.py register` 登记，不替代主听或 Gemini 回执。

分开报告主听、同模型独立复听、跨模型复听及未完成范围。主会话自己回听只能算自查，不能算独立复听。同一听者补听仍属同一次复核。

复听者交回原始结果后，由课次整合者对照课件、原文和必要原音裁决。发布正式字幕时，若有复听清单或已登记笔记，用 `python integrate.py reconcile D 字幕审核.json`，在返回的 final.json 核对 rulings 和 rows。可复用全文阶段同一证据的决定，采纳文字要在对应时间段的字幕中找得到。只影响考试判断、不改变字幕的，注明保留原稿理由。将完成核对的文件交给 media.py publish。纯字幕任务可直接用此流程。

### Gemini 估算与外发

- `python operations.py estimate D --intervals 范围.json --minutes 12` 估算本地主听时长、PCM、缓存、工作盘和复听去重时长。区间按原音毫秒写为 `[[11000,24000],[23000,31000]]`。minutes 为本次原音上限，示例值不作为默认。用户未限制时省略。用 `python operations.py prepare-review D --intervals 范围.json` 生成本地去重清单和短片，传相同 --minutes。达到全课 80% 时需重新确认后传 --full-confirmed。没有任何命令自动发整批。
- 在授权范围内逐个提交该目录的 WAV，输出放同目录同名 .json。用 `python operations.py coverage 清单目录` 区分实际返回、缺口及听不清等疑点。speech_ms、silent_ms、unclear_ms 分别代表有正文、明确无人声、收到但难辨的时长。只有 speech_state 为 silent 且提供理由、没有冲突时，才按无人声处理。空 cues 不等于无考点。无回执看 missing，校验异常看 invalid，需复核看 needs_check。不能仅凭收到音频宣称内容准确。receipt_input_ms 只累计留有结果的提交，包含校验音和间隔，不等同计费。若要限制请求时长，先在工作区创建独立预算文件 `{"minutes":15}`，本轮每次 gemini.py **都带同一个** --budget 文件。将按发送前 WAV 时长连同工具音累计，包括失败的尝试，超限不发。默认不设限。无法得到账户回执时不编造用量。主听和复核分别核算。
- 用户选择 Gemini 主听时用 `python gemini.py D 模型名 数字目录 新结果.json --primary-index 0 --consent`。该路径自行取票、验证尾码并登记，失败需核查 status。主听与子代理分组分别试验，不混用。普通复听仍按下方短片命令。两种入口都可指定 --cache 本地临时目录（默认结果目录）、--effort 档位（按本机 agy 支持情况选择）。不自动重发。外发前核实命令可用性与用户授权。

## 本地可选工具

模型配置 JSON 只放私人目录。路径相对该配置或绝对。qwen 指向 qwen3-asr-cli.exe，model 指向转写 GGUF，aligner 指向强制对齐 GGUF。whisper 指向 whisper-cli.exe，whisper_model 指向完整 large-v3。可复用已有工具配置。仅时间对齐只需 qwen 与 aligner。模型和驱动安装前说明大小、位置和许可，得到同意后才下载校验，优先复用。

local.py 默认 CPU。将 qwen_cpu 指向已核实的纯 CPU 版程序，缺失时停止该路。Whisper 使用支持 -ng 的 whisper.cpp。只有用户选用 GPU 才传 --device gpu。Windows 旧版 Qwen 通过本地代码页传递 UTF-8 字节，原生 UTF-8 版本设 legacy_argv 为 false。

- 用 `python local.py D 0 配置.json qwen` 或 `whisper` 生成独立本地稿。只用所选路，双稿分别运行。不要先给主听模型看本地答案。
- 用 `python local.py D 0 配置.json align --text 逐字稿.txt` 强制对齐。对齐字词时间以当前片段为零点。按短语合并、加 start 偏移并对照原音检查，错误时间需回听修正。
- 用户允许 Gemini 接收此片段且 agy 可用时，用 `python gemini.py 短片.wav 模型名 校验语音目录 新结果.json --consent`。可选参数 `--background` 只用于复听，脚本按原样发送所填文字，不读取课程档案或判断是否中性。校验语音目录为 0.wav 至 9.wav 的英文数字，每个 16 kHz 单声道 PCM16。无语音时可在本机用 Windows 语音合成准备。校验失败不得计入已听。可用其他真实音频入口替代。

### 时间证据

默认设置为 200 毫秒锚点、5000 毫秒空白、5000 毫秒单元拖尾。可根据课程停顿和录音质量在 prepare 的 --settings 文件中加入 `{"timing_limits":{"anchor_ms":200,"pause_ms":6500,"span_ms":5000}}`。各值用毫秒整数，anchor_ms 可为零。单独执行 inspect 时指定 --pause-ms 保持一致。参数随计划和对齐证据保存。调整前说明依据，不得为消除报警放宽阈值。不得跳过课间核查，越界、逆序、重叠和文本冲突仍然阻止批准。

- 优先用现有环境。可选 CPU safetensors 路径为 `python timing.py cpu D 本地对齐器目录 0 1 2 --threads 2`。在已安装 torch、numpy 和 qwen_asr 的环境运行。模型离线加载一次，按编号串行，只处理已登记且有正文的片段，不加载 ASR。GGUF 路径仍用 local.py align。两条路径都核对已登记原文。不要并行加载本地模型。
- .timing.json 保存原始单元、处理后的正时长行、签名和异常。时间相对片段起点，毫秒制。邻近零时长字合并到有时间的相邻文本，偏远锚点、长停顿和拖尾须对照原声，用 `python timing.py approve D 0 签名 "实际核听位置和处理"` 复核。越界、重叠、逆序或文字不符不可直接批准。先修正并重对齐，或对照原声逐句标时后 `python timing.py import D 0 文件.json`，输入形如 `{"ref":"status 中该窗口的 receipts 摘要","source":"时间依据","rows":[[0,1200,"完整原文"]]}`。禁止直接截短、均分捏造同步。
- 交付目标 A 可直接做[全文整合](integrate.md)，无需 align 或 publish。正式字幕选 qwen 对齐时所有有正文的已听窗口必须有时间证据。原稿改变需要重算。先核定重叠原话，再加 start 偏移按时间归属，不能按 core 裁掉文字。逐一另查接缝、长空白和末尾。

## 正式字幕

每对连续已听窗口都要在复核 JSON 的 seams 中写实际处理结论，例如 `"seams":{"0-1":"左右都收到了同一问句，保留一次，接下句否定"}`。分组时另填 groups 为 collect 的 signature。单会话同样核查组内接缝。只带已有字幕和零散选段时，仍须通读全稿。

只在核对完整性、接缝、考试语义与实际同步后用 `python media.py publish D 复核.json`。复核文件示意如下，布尔字段必须反映实际操作。

~~~json
{"source":"原稿和修订来源","timing":"句级时间依据","review_notes":"独立复核覆盖与不足","sync_checked":true,"gaps_checked":true,"rows":[[180,2100,"可辨认的原话"]],"decisions":[[180,2100,"待定","候选和影响"]]}
~~~

C 另需 sentence_checked。已有成稿先核对人工修订，合入后以 supersedes 提供前版 SHA256。正式字幕保留复述、改口、限定词和口误。只有 SRT 时按其时轴校验并标明未听原音。
