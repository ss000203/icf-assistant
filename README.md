# 知情书 · 临床试验知情同意书生成助手

面向 8 岁以下儿童疫苗试验，帮助医学撰写人员根据临床试验方案，起草供监护人阅读的知情同意书（ICF）。

上传方案、选定试验阶段和组别后，助手按模板起草各章节。撰写人员可以点击段落回看方案原文，通过对话修改措辞，最后导出可编辑的 Word 初稿。

[使用流程](#使用流程) · [快速开始](#快速开始) · [工作原理](#工作原理) · [测试与开发](#测试与开发)

## 使用流程

1. **上传方案。** 注册账号后上传 DOCX 或 PDF，单个文件最大 50 MB。也可以先打开内置的虚构示例，熟悉编辑界面。
2. **确认告知范围。** 核对年龄、阶段和组别。若一份方案包含多个人群，可以分别建立项目，起草不同版本。
3. **逐段核对初稿。** 固定条款沿用模板。点击生成段落可查看关联依据，PDF 会高亮原页区域，Word 可定位到正文、表格行或注释。
4. **修改正文和引用。** 可以直接编辑，也可以选中段落、章节或全文提出修改要求，逐条决定是否采纳。引用不准确时，可手动查找并调整。
5. **导出 Word。** 补齐待确认内容、项目编号、版本号和日期，导出后由医学撰写人员复核。

例如，核对访视安排时，可以先点击段落查看方案中的访视表和脚注，再提出修改要求。

> 请按访视顺序写清楚家长每次需要带孩子做什么。把仅在特定情况下才做的检查单独说明，保留原来的时间范围。

## 快速开始

**运行前需要准备模板。** 将有权使用的 Word 模板命名为 `template.docx`，放在项目根目录。公开仓库不含内部模板。当前版本按段落位置回填，更换模板时需同步调整 [documents.py](documents.py) 中的章节位置和导出逻辑。

如需自动起草和自然语言修改，请参考 [.env.example](.env.example) 在本机创建 `.env`，填写 `DEEPSEEK_API_KEY`。未配置密钥时，可以整理方案摘录、手工编辑、核对引用和导出。示例项目包含预写段落。

### Docker 部署

适用于 Docker Desktop 的 Linux 容器或安装了 Docker Compose 的 Linux x86-64 主机。在项目根目录执行以下命令。

```sh
docker compose up -d --build
docker compose ps
```

打开 [工作台](http://127.0.0.1:8766/)。首次启动时，OCR 服务会下载约 2.1 GB 的模型文件。等 `ocr` 显示 `healthy` 后再上传扫描件。模型在本机用 CPU 推理，长篇扫描件处理较慢。

| 操作 | 方法 |
| --- | --- |
| 查看模型加载进度 | `docker compose logs -f ocr` |
| 修改端口 | 在 `.env` 中设置 `ICF_WEB_PORT` |
| 切换模型下载源 | 将 `ICF_MODEL_SOURCE` 设为 `modelscope` 或 `huggingface` |
| 应用配置变更 | `docker compose up -d` |
| 停止服务并保留数据 | `docker compose down` |

模板以只读方式挂载。账号、原始方案和草稿保存在 `projects` 数据卷，模型缓存在 `models` 卷。请备份项目卷，避免执行会删除数据卷的 `docker compose down -v`。

### 直接运行 Python

使用 Python 3.11 或以上版本。在项目根目录执行以下命令，Windows 用户安装依赖后也可双击 `start.cmd`。

```sh
python -m pip install -r requirements.txt
python app.py
```

打开 [本机工作台](http://127.0.0.1:8765/)。此方式将数据保存在 `data/`，与 Docker 版的账号和项目相互独立。切换运行方式不会自动迁移历史项目。

扫描页默认使用 Windows 系统 OCR，其他系统需安装 Tesseract 和中英文语言包。若已单独部署本项目的 PaddleOCR-VL 服务，可将 `ICF_PADDLE_URL` 设为其根地址并重启。

## 工作原理

| 环节 | 实现方式 |
| --- | --- |
| 方案解析 | python-docx 读取 Word 正文、表格和注释。PyMuPDF 提取 PDF 文本、表格和位置坐标。 |
| 扫描页识别 | Docker 版将可提取文字少于 30 个字符的 PDF 页面交给 PP-DocLayoutV3 和 PaddleOCR-VL-1.5 处理。表格按行整理并附上首行表头，保留原页位置。 |
| 查找依据 | 按章节和关键词从当前方案中选取相关片段。可选用向量相似度辅助检索。 |
| 起草与修改 | LangGraph 编排撰写流程。访视章节先整理时间、适用组别、检查条件和出处，再改写为方便监护人阅读的说明。 |
| 在线编辑与导出 | HTML、CSS、JavaScript 和 Tiptap 实现编辑与引用查看。FastAPI 提供接口，SQLAlchemy 和 SQLite 保存项目，python-docx 回填模板。 |

**如何确认 OCR 是否生效？** 展开工作台的“解析提示”，可查看各扫描页实际使用的引擎。PaddleOCR-VL 超时或未返回可用结果时，Docker 版会尝试 Tesseract。若需要重新识别，请在模型就绪后重新上传。

**哪些内容需要重点核对？** 请对照原件检查访视时间、数字、空白单元格、跨页表头和脚注适用条件。Word 内嵌图片可转为 PDF 后上传。生成结果仅供起草，递交伦理审查前仍需人工复核。

## 模型配置与数据范围

- **撰写模型**默认使用 DeepSeek。可通过 `ICF_MODEL_URL` 和 `ICF_MODEL` 切换到兼容 Chat Completions 的服务。启用后，相关方案片段、人群信息、撰写要求和待修改正文会发送至所配置的服务。
- **向量检索**默认关闭。设置 `ICF_EMBED_URL` 和 `ICF_EMBED_MODEL` 后，方案分块会发送至向量服务。变更后请重启并新建项目。
- **访问范围**默认仅限本机。处理真实资料前，请确认模板及外部模型服务的使用授权。对外部署时需另行配置 HTTPS 和访问控制。请勿提交密钥、原始方案或项目数据。

## 测试与开发

Docker 环境已通过 8 项测试，覆盖中文扫描页、模拟访视表、原文定位、备用 OCR、项目隔离、对话修改和 Word 导出等流程。测试使用虚构材料，尚未评估真实临床方案的识别准确率。

- 本地运行 `python -m unittest -v`。依赖外部 OCR 环境的用例默认跳过。
- 修改 [网页源码](ui/main.js) 后，执行 `npm ci` 和 `npm run build`。仓库已包含编译后的静态页面。
- [浏览器回归脚本](test_browser.cjs) 需要 Playwright 和 Chrome。请通过 `ICF_TEST_URL` 指向临时服务，脚本会创建测试账号和项目。

要单独验证 PaddleOCR-VL，请在两个容器启动后执行以下命令。测试会生成中文扫描页和访视表，并检查识别结果、表头与行内容、页码及定位信息。

```sh
docker compose cp test_paddle.py web:/tmp/test_paddle.py
docker compose exec -e PYTHONPATH=/app -e ICF_TEST_PADDLE=http://ocr:8000 web python -m unittest discover -s /tmp -p test_paddle.py -v
```

CPU 版使用[逐个参数加载权重的实现](model_cache.py)降低启动时的内存占用。升级 PaddleOCR、PaddleX 或模型版本后，请重新运行上述测试。
