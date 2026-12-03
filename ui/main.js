import { Editor } from "@tiptap/core";
import StarterKit from "@tiptap/starter-kit";
import {
  createElement,
  BookOpen,
  ArrowLeft,
  ArrowRight,
  Upload,
  Plus,
  Download,
  FileText,
  Check,
  Flag,
  MessagesSquare,
  Sparkles,
  PanelLeft,
  PanelRight,
  X,
  LogOut,
  FolderOpen,
  Minus,
  PenLine,
  Search,
  ChevronRight,
  RefreshCw,
  Save,
  Settings2,
  Undo2,
  Redo2,
} from "lucide";
const icons = {
  BookOpen,
  ArrowLeft,
  ArrowRight,
  Upload,
  Plus,
  Download,
  FileText,
  Check,
  Flag,
  MessagesSquare,
  Sparkles,
  PanelLeft,
  PanelRight,
  X,
  LogOut,
  FolderOpen,
  Minus,
  PenLine,
  Search,
  ChevronRight,
  RefreshCw,
  Save,
  Settings2,
  Undo2,
  Redo2,
};
const $ = (s) => document.querySelector(s),
  app = $("#app"),
  modal = $("#modal");
const esc = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const icon = (name) => createElement(icons[name]).outerHTML;
const btn = (act, label, ic = "", cls = "", id = "") =>
  `<button type="button" data-act="${act}" data-id="${esc(id)}" class="${cls}" aria-label="${esc(label)}" title="${esc(label)}">${ic ? icon(ic) : ""}${cls.includes("icon") ? "" : esc(label)}</button>`;
const brand = `<div class="brand">${icon("BookOpen")}知情书</div>`;
let me,
  p,
  refs = [],
  list = [],
  active = "",
  tab = "source",
  zoom = 18,
  editor,
  editing = "",
  timer,
  toastTimer,
  dirty = false,
  query = "",
  scope = "one",
  selected = "",
  busy = false;
const statuses = {
  parsing: "解析中",
  configure: "选择人群",
  generating: "起草中",
  ready: "可编辑",
  revising: "修改中",
  error: "需要处理",
};
const url = () => "/api/projects/" + p.id;
function notify(message) {
  clearTimeout(toastTimer);
  const n = $("#notice");
  n.textContent = message;
  n.hidden = false;
  toastTimer = setTimeout(() => (n.hidden = true), 4800);
}
async function api(path, body) {
  const options =
    body === undefined
      ? {}
      : body instanceof FormData
        ? { method: "POST", body }
        : {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
          };
  const r = await fetch(path, options);
  const data = await r.json().catch(() => ({}));
  if (!r.ok)
    throw Error(
      typeof data.detail === "string"
        ? data.detail
        : "请求失败，请检查输入或重新登录。",
    );
  return data;
}
const mode = () => (me.model ? "已配置医学写作模型" : "本地摘录模式");
function header(content = "") {
  return `<header class="bar">${brand}${content || `<div class="grow"></div><span class="muted desktop">${mode()}</span><span class="avatar" title="${esc(me.name)}">${esc(me.name[0].toUpperCase())}</span>${btn("logout", "退出登录", "LogOut", "icon")}`}</header>`;
}
function login(reg = false) {
  app.innerHTML = `<div class="auth"><section class="intro">${brand}<h1>把试验方案写成<br>家长读得懂的知情同意书</h1><p>从方案中整理访视安排，在起草时逐段核对原文。<br>适用于 8 岁以下儿童疫苗临床试验。</p><div class="sample"><small>知情告知页　 /　 写作示例</small><h3>第一次访视 · 知情同意和筛选</h3>在您决定是否让孩子参加前，<mark>研究医生会向您介绍试验内容。</mark>您可以随时提出问题。<div class="float">${icon("BookOpen")}　查看方案原文</div></div></section><section class="login"><form id="auth" data-register="${reg}"><h2>${reg ? "创建账号" : "登录工作台"}</h2><p class="muted">${reg ? "使用账号保存和管理自己的项目。" : "继续撰写和查看你的知情同意书。"}</p><label>账号<input name="name" autocomplete="username" placeholder="输入账号" minlength="2" maxlength="80" required></label><label>密码<input name="password" type="password" minlength="8" maxlength="200" autocomplete="${reg ? "new" : "current"}-password" placeholder="至少 8 位" required></label><button class="wide primary">${reg ? "注册并进入" : "登录"} ${icon("ArrowRight")}</button><div style="text-align:center">${btn(reg ? "login" : "register", reg ? "已有账号，去登录" : "首次使用？创建账号", "", "link")}</div></form></section></div>`;
}
async function home() {
  list = await api("/api/projects");
  app.innerHTML =
    header() +
    `<section class="shell"><div class="between wrap"><div><h1>我的项目</h1><p class="muted">8 岁以下儿童疫苗试验 · 主知情同意书</p></div>${btn("new", "新建项目", "Plus", "primary")}</div><div class="between wrap" style="margin-top:35px"><strong>全部项目　${list.length}</strong><input class="search" id="search" placeholder="搜索项目名称或方案文件"></div><div id="items" class="card list"></div></section>`;
  renderList("");
}
function renderList(q) {
  const rows = list.filter((x) =>
    (x.name + x.file).toLowerCase().includes(q.toLowerCase()),
  );
  $("#items").innerHTML =
    rows
      .map(
        (x) =>
          `<button class="project" data-act="open" data-id="${x.id}"><span class="tile">${icon("FileText")}</span><div class="grow"><div class="truncate"><b>${esc(x.name)}</b></div><div class="muted truncate">${esc(x.groups.join("、") || x.file)}</div></div><span class="muted desktop">${new Date(x.updated * 1000).toLocaleString("zh-CN")}</span><span class="tag">${statuses[x.status]}</span>${icon("ChevronRight")}</button>`,
      )
      .join("") ||
    `<div class="empty">${icon("FolderOpen")}<h3>${q ? "没有匹配的项目" : "从一份试验方案开始"}</h3><p class="muted">上传 Word 或 PDF，选择需要告知的研究人群。</p>${btn("new", "上传试验方案", "Upload", "primary")} ${btn("demo", "体验示例项目", "BookOpen", "outline")}</div>`;
}
function formPage() {
  app.innerHTML =
    header() +
    `<section class="shell narrow">${btn("home", "我的项目", "ArrowLeft")}<div class="card"><h1>新建知情同意书</h1><form id="upload"><label>项目名称<input name="name" placeholder="留空时使用文件名"></label><label>临床试验方案</label><label class="drop">${icon("Upload")}选择或拖入方案文件<small>DOCX 或 PDF，最大 50 MB</small><input type="file" name="file" accept=".docx,.pdf" required></label><label>内置模板</label><div class="hint">知情同意书 · 8 岁以下（监护人版）</div><p class="muted" style="margin:18px 0">${me.model ? "提交后将由配置的服务处理方案摘录，请使用获准处理的材料。" : "当前使用本地摘录模式。系统整理原文和待补项，需由撰写人员确认并改写。配置模型后可自动撰写。"}</p><button class="primary wide">解析方案 ${icon("ArrowRight")}</button></form></div></section>`;
}
function warning() {
  return p.warnings.length
    ? `<details class="hint warn"><summary>有 ${p.warnings.length} 条解析提示</summary>${p.warnings.map((w) => `<p>${esc(w)}</p>`).join("")}</details>`
    : "";
}
function configure() {
  app.innerHTML =
    header() +
    `<section class="shell narrow">${btn("home", "我的项目", "ArrowLeft")}<form class="card" id="groups"><h1>这份知情同意书写给谁？</h1><p class="muted">${esc(p.file)}　·　8 岁以下模板</p>${warning()}<p style="margin:22px 0 12px">请核对从方案中找到的阶段和人群。勾选的内容将合写在同一份初稿中。</p>${p.candidates.map((c) => `<label class="choice"><input type="checkbox" name="group" value="${esc(c.name)}"><div class="grow">${esc(c.name)}<div class="muted">${esc(refs[c.ref]?.loc)} · ${esc(refs[c.ref]?.text.slice(0, 110))}</div></div></label>`).join("")}<label>手动填写或补充范围<input name="extra" placeholder="例如：第一部分，甲组、乙组"></label><p class="hint ${me.model ? "" : "warn"}">${p.sample && !me.model ? "这是虚构项目。系统使用预先编写的示例展示引用和修改流程。" : me.model ? "将按选择的人群起草。" : "本地模式只整理候选摘录，可能包含其他组的内容。请逐段确认。"}</p><button class="primary wide" style="margin-top:20px">${p.sample ? "打开示例初稿" : me.model ? "生成初稿" : "整理工作稿"} ${icon("ArrowRight")}</button></form></section>`;
}
function progress() {
  const err = p.status === "error";
  app.innerHTML =
    header() +
    `<section class="shell narrow"><div class="card stack"><span class="tag">${statuses[p.status]}</span><h2>${esc(p.name)}</h2><p>${esc(p.message || p.progress || "正在准备材料…")}</p>${err ? btn("retry", "重试", "RefreshCw", "primary") : "<progress></progress>"}<p class="muted">任务保存在项目中，可以返回项目列表。</p>${btn("home", "返回我的项目", "ArrowLeft")}</div></section>`;
}
async function route() {
  clearTimeout(timer);
  if (editor) {
    editor.destroy();
    editor = null;
  }
  editing = "";
  dirty = false;
  const hash = location.hash.slice(1);
  me = await api("/api/me");
  if (!me.name) return login(hash === "register");
  if (hash === "new") return formPage();
  if (!/^[a-f0-9]{32}$/.test(hash)) return home();
  const next = await api("/api/projects/" + hash);
  if (location.hash !== "#" + hash) return;
  if (p?.id !== next.id) {
    active = "";
    refs = [];
    query = "";
    selected = "";
    tab = "source";
    scope = "one";
  }
  p = next;
  if (!refs.length && ["configure", "ready"].includes(p.status)) {
    const loaded = await api(url() + "/sources");
    if (location.hash !== "#" + hash) return;
    refs = loaded;
  }
  if (p.status === "configure") configure();
  else if (p.status === "ready") {
    if (p.proposals.length) tab = "chat";
    workspace();
  } else {
    progress();
    if (p.status !== "error")
      timer = setTimeout(() => route().catch(report), 950);
  }
}
function report(e) {
  notify(e.message || "操作失败");
  console.error(e);
}
function go(hash) {
  if (location.hash === "#" + hash || (!hash && !location.hash)) return route();
  location.hash = hash;
}
async function action(action, fields = {}) {
  p = await api(url(), { version: p.version, action, ...fields });
}
const current = () => p.blocks.find((b) => b.id === active);
const pending = () =>
  p.blocks.filter(
    (b) => b.kind === "slot" && (/【待/.test(b.text) || b.checks?.length),
  );
const missing = () => me.meta.filter((k) => !p.meta[k]);
function workspace() {
  if (!current()) active = p.blocks.find((b) => b.kind === "slot").id;
  const compact = innerWidth <= 850;
  app.innerHTML =
    header(
      `<div class="grow truncate crumb">${esc(p.name)}</div><span id="saved" class="muted grow right">已保存</span>${btn("meta", "文档信息", "Settings2", "icon")}${btn("export", "导出 Word", "Download", "primary")}`,
    ) +
    `<div class="work ${compact ? "hideleft hideright" : ""}"><aside class="side">${btn("home", "返回项目", "ArrowLeft")}<div class="between"><h3>文档目录</h3>${btn("left", "收起目录", "X", "icon mobile")}</div><nav class="toc">${p.blocks
      .filter((b) => b.kind === "heading")
      .map((b) =>
        btn(
          "jump",
          b.text,
          "",
          b.id === "2" || b.id === "112" ? "major" : "",
          b.id,
        ),
      )
      .join(
        "",
      )}</nav>${btn("pending", "待补与核对", "Flag", "pending")}</aside><section class="canvas"><div class="toolbar">${btn("left", "文档目录", "PanelLeft", "icon")}${btn("minus", "缩小", "Minus", "icon")}<span id="zoom"></span>${btn("plus", "放大", "Plus", "icon")}<span class="grow"></span><span class="muted desktop">${p.sample ? "虚构示例 · 仅供体验" : p.model ? "模型初稿" : "本地摘录 · 待人工撰写"}</span>${btn("meta", "项目资料", "Settings2", "sm")}${btn("pending", "待补项", "Flag", "sm mobile")}${btn("right", "侧栏", "PanelRight", "icon")}</div><div class="scroll"><article class="paper"></article></div></section><aside class="panel"><div class="grip"></div><div class="tabs">${btn("chat", "对话修改", "MessagesSquare")}${btn("source", "原文依据", "BookOpen")}${btn("right", "收起", "X", "icon mobile")}</div><div class="panelbody"></div><div id="composer"></div></aside></div>`;
  const grip = $(".grip");
  grip.onpointerdown = (e) => grip.setPointerCapture(e.pointerId);
  grip.onpointermove = (e) => {
    if (grip.hasPointerCapture(e.pointerId))
      $(".work").style.setProperty(
        "--right",
        Math.max(310, Math.min(innerWidth - 610, innerWidth - e.clientX)) +
          "px",
      );
  };
  paint();
  if (tab === "chat" && p.proposals.length) {
    active = p.proposals[0].id;
    tools();
    panel();
    $("#b" + active).scrollIntoView({ block: "center" });
  }
  if (p.message) notify(p.message);
}
function paint() {
  $(".paper").innerHTML = p.blocks
    .map((b) =>
      b.kind === "heading"
        ? `<h2 id="b${b.id}">${esc(b.text)}</h2>`
        : `<div tabindex="0" data-act="block" data-id="${b.id}" id="b${b.id}" class="block ${b.id === active ? "active" : ""} ${b.kind === "slot" && (/【待/.test(b.text) || b.checks?.length) ? "todo" : ""}">${esc(b.text)}${b.refs.length ? `<sup>[${b.refs.length}]</sup>` : ""}</div>`,
    )
    .join("");
  $(".paper").style.fontSize = zoom + "px";
  $("#zoom").textContent = Math.round((zoom / 18) * 100) + "%";
  $(".pending").innerHTML =
    icon("Flag") + " 待补与核对　" + (pending().length + missing().length);
  tools();
  panel();
}
function tools() {
  $(".tools")?.remove();
  const b = current();
  document
    .querySelectorAll(".block")
    .forEach((el) => el.classList.toggle("active", el.dataset.id === active));
  const actions = editing
    ? btn("undo", "撤销", "Undo2", "icon") +
      btn("redo", "重做", "Redo2", "icon") +
      btn("cancel", "取消") +
      btn("save", "保存段落", "Save", "primary")
    : (b.kind === "slot"
        ? btn("edit", "编辑", "PenLine") + btn("chat", "帮我改写", "Sparkles")
        : "") + btn("source", "查看出处", "BookOpen");
  $("#b" + active)?.insertAdjacentHTML(
    "afterend",
    `<div class="tools">${actions}</div>`,
  );
  const heading = p.blocks
    .slice(0, p.blocks.indexOf(b) + 1)
    .filter((x) => x.kind === "heading")
    .at(-1);
  document
    .querySelectorAll(".toc button")
    .forEach((el) =>
      el.classList.toggle("active", el.dataset.id === heading?.id),
    );
}
function sourceCard(c, open = false) {
  const pic = c.page
    ? `<a class="pdf" href="${url()}/page/${c.page}" target="_blank" title="打开整页"><img loading="lazy" src="${url()}/page/${c.page}" alt="原始页面"><i style="${["left", "top", "width", "height"].map((k, i) => k + ":" + 100 * c.box[i] + "%").join(";")}"></i></a>`
    : "";
  return `<details class="source" ${open ? "open" : ""}><summary>${esc(c.loc)} · ${esc(c.kind)}</summary><div class="excerpt"><small>${esc(c.heading)}</small><br><mark>${esc(c.text)}</mark></div>${pic}</details>`;
}
function panel() {
  const b = current(),
    body = $(".panelbody");
  document
    .querySelectorAll(".tabs button")
    .forEach((el) => el.classList.toggle("active", el.dataset.act === tab));
  $("#composer").innerHTML = "";
  if (tab === "source") {
    body.innerHTML =
      `<div class="stack"><div class="between"><h3>${b.refs.length ? "本段关联 " + b.refs.length + " 处方案原文" : esc(b.origin)}</h3><span class="tag">${esc(b.origin)}</span></div><div class="row muted">${icon("FileText")}<span class="truncate">${esc(p.file)}</span></div>${warning()}${b.checks?.map((x) => `<div class="hint warn">${esc(x)}</div>`).join("") || ""}${b.origin.startsWith("人工") ? '<div class="hint">本段含人工修改，请核对关联原文是否仍适用。</div>' : ""}${p.failed.includes(b.anchor) ? btn("retrySection", "重新生成本节", "RefreshCw", "outline") : ""}${b.kind === "slot" ? btn("attach", "查找或调整引用", "Search", "outline") : ""}</div>` +
      b.refs.map((id, i) => sourceCard(refs[id], i === 0)).join("") +
      (b.refs.length
        ? ""
        : `<p class="muted" style="margin-top:18px">${b.kind === "fixed" ? "本段沿用内置模板。" : "当前段落没有关联方案原文。"}</p>`);
    return;
  }
  body.innerHTML = `<div class="hint">${me.model ? "说明希望怎样修改，查看建议后再采纳。" : "本地模式支持“改为：新内容”和“将旧词替换为新词”。配置模型后可自由改写。"}</div>${selected ? `<div class="excerpt">选中 · ${esc(selected.slice(0, 150))}</div>` : ""}${p.history
    .slice(-3)
    .map((q) => `<div class="bubble">${esc(q.text)}</div>`)
    .join(
      "",
    )}${p.proposals.map((c) => `<div class="diff"><button data-act="locate" data-id="${c.id}" class="link">${esc(p.blocks.find((x) => x.id === c.id).label)}</button><del>${esc(c.before)}</del><ins>${esc(c.text)}</ins><div class="row">${btn("accept", "采纳", "Check", "primary", c.id)}${btn("reject", "放弃", "X", "outline", c.id)}</div></div>`).join("")}`;
  $("#composer").innerHTML =
    `<form class="ask" id="ask"><select id="scope" aria-label="修改范围"><option value="one">当前段落</option><option value="section">当前章节</option><option value="all">全文可编辑部分</option></select><textarea id="query" required placeholder="例如，把这段话改得更容易理解">${esc(query)}</textarea><button class="primary" ${p.proposals.length ? "disabled" : ""}>${icon("Sparkles")} ${p.proposals.length ? "请先处理以上建议" : "生成修改建议"}</button></form>`;
  $("#scope").value = scope;
}

function show(title, html) {
  modal.innerHTML =
    `<div class="between"><h3>${title}</h3>${btn("close", "关闭", "X", "icon")}</div>` +
    html;
  if (!modal.open) modal.showModal();
}
function metadata() {
  show(
    "项目与文档信息",
    `<form id="meta"><p class="muted">${esc(p.groups.join("、"))} · 8 岁以下</p>${warning()}${me.meta.map((k) => `<label>${k}<input name="${k}" maxlength="120" value="${esc(p.meta[k])}" placeholder="填写后显示在 Word 页眉"></label>`).join("")}<button class="primary">保存</button></form>`,
  );
}
function locate(id) {
  modal.close();
  const el = $("#b" + id);
  if (el.classList.contains("block")) active = id;
  else {
    const first = p.blocks
      .slice(p.blocks.findIndex((b) => b.id === id) + 1)
      .find((b) => b.kind !== "heading");
    if (first) active = first.id;
  }
  selected = "";
  tools();
  panel();
  if (innerWidth <= 850) $(".work").classList.add("hideleft", "hideright");
  el.scrollIntoView({ block: "start" });
}
function startEdit() {
  editing = active;
  const el = $("#b" + active);
  el.innerHTML = "";
  editor = new Editor({
    element: el,
    extensions: [
      StarterKit.configure({
        heading: false,
        bulletList: false,
        orderedList: false,
        blockquote: false,
        codeBlock: false,
        link: false,
      }),
    ],
    content: {
      type: "doc",
      content: current()
        .text.split("\n")
        .map((text) => ({
          type: "paragraph",
          content: text ? [{ type: "text", text }] : [],
        })),
    },
    onUpdate() {
      dirty = true;
      $("#saved").textContent = "编辑中 · 请保存段落";
    },
  });
  tools();
  editor.commands.focus("end");
}
function finish() {
  editor?.destroy();
  editor = null;
  editing = "";
  dirty = false;
  $("#saved").textContent = "已保存";
  paint();
}
let chosen = new Set();
function findRefs(q) {
  $("#matches").innerHTML = refs
    .filter((c) => c.text.includes(q) || c.heading.includes(q))
    .slice(0, 100)
    .map(
      (c) =>
        `<label class="choice"><input type="checkbox" data-ref="${c.id}" ${chosen.has(c.id) ? "checked" : ""}><div><small>${esc(c.loc)}</small><p>${esc(c.text.slice(0, 480))}</p></div></label>`,
    )
    .join("");
}
async function click(act, id) {
  if (
    editing &&
    !["undo", "redo", "save", "cancel", "block", "right", "left"].includes(act)
  ) {
    notify("请先保存或取消本段编辑");
    return;
  }
  if (act === "block") {
    if (editing) {
      if (id !== editing) notify("请先保存当前段落");
      return;
    }
    selected = window.getSelection()?.toString().trim() || "";
    active = id;
    tab = "source";
    tools();
    panel();
    if (innerWidth <= 850 && !selected)
      $(".work").classList.remove("hideright");
  } else if (act === "home") go("");
  else if (act === "register" || act === "login") {
    history.replaceState(null, "", "#" + act);
    login(act === "register");
  } else if (act === "new") go(act);
  else if (act === "open") go(id);
  else if (act === "logout") {
    await api("/api/logout", {});
    p = null;
    refs = [];
    go("login");
  } else if (act === "demo") {
    const r = await api("/api/sample", {});
    go(r.id);
  } else if (act === "close") modal.close();
  else if (act === "meta") metadata();
  else if (act === "retry" || act === "retrySection") {
    await action(act === "retry" ? "retry" : "retry_section", {
      ids: [active],
    });
    await route();
  } else if (act === "left" || act === "right")
    $(".work").classList.toggle("hide" + act);
  else if (act === "plus" || act === "minus") {
    zoom = Math.min(28, Math.max(14, zoom + (act === "plus" ? 1 : -1)));
    paint();
  } else if (act === "jump" || act === "locate") locate(id);
  else if (act === "chat" || act === "source") {
    tab = act;
    $(".work").classList.remove("hideright");
    panel();
  } else if (act === "edit") startEdit();
  else if (act === "undo") editor.commands.undo();
  else if (act === "redo") editor.commands.redo();
  else if (act === "cancel") finish();
  else if (act === "save") {
    const text = editor.getText({ blockSeparator: "\n" }).trim();
    if (text !== current().text) await action("edit", { ids: [active], text });
    finish();
  } else if (act === "pending") {
    show(
      "待补与核对",
      `<p class="muted">点击项目定位。签名及现场填写栏保留空白。</p>${missing().length ? btn("meta", "页眉 · " + missing().join("、"), "Flag", "item") : ""}${
        pending()
          .map((b) =>
            btn(
              "locate",
              b.label + " · " + (b.checks?.join(" ") || b.text).slice(0, 85),
              "",
              "item",
              b.id,
            ),
          )
          .join("") || "<p>正文暂无待补标记。</p>"
      }`,
    );
  } else if (act === "attach") {
    chosen = new Set(current().refs);
    show(
      "选择本段引用的原文",
      `<div class="stack"><input id="find" placeholder="按关键词搜索，展示前 100 条">${btn("setRefs", "保存引用", "Check", "primary")}<div id="matches"></div></div>`,
    );
    findRefs("");
  } else if (act === "setRefs") {
    await action("edit", {
      ids: [active],
      text: current().text,
      refs: [...chosen],
    });
    modal.close();
    paint();
  } else if (act === "accept" || act === "reject") {
    await action(act, { ids: [id] });
    active = id;
    paint();
    $("#b" + id).scrollIntoView({ block: "center" });
  } else if (act === "export") {
    const count = pending().length + missing().length;
    show(
      "导出 Word 初稿",
      `<div class="stack"><p>${p.sample ? "虚构演示文档，仅供体验。" : !p.model ? "本地工作稿含方案摘录，请核对选定人群和模板适用性。" : ""}${count ? "还有 " + count + " 项待补或待核对。原位标记会保留在 Word 中。" : "将使用当前已保存的正文。"}${p.proposals.length ? "未采纳的建议不写入 Word。" : ""}</p><a href="${url()}/export" class="btn primary" download>${icon("Download")} 下载 Word</a></div>`,
    );
  }
}
async function submit(form) {
  const data = new FormData(form);
  if (form.id === "auth") {
    await api("/api/auth", {
      ...Object.fromEntries(data),
      register: form.dataset.register === "true",
    });
    go("");
  } else if (form.id === "upload") {
    const r = await api("/api/projects", data);
    go(r.id);
  } else if (form.id === "groups") {
    const groups = [...data.getAll("group"), data.get("extra")].filter(Boolean);
    await action("generate", { groups });
    await route();
  } else if (form.id === "meta") {
    await action("meta", { meta: Object.fromEntries(data) });
    modal.close();
    paint();
  } else if (form.id === "ask") {
    if (editing) throw Error("请先保存当前段落");
    let section = "",
      currentSection = "";
    const sections = new Map();
    for (const b of p.blocks) {
      if (b.kind === "heading") section = b.id;
      sections.set(b.id, section);
      if (b.id === active) currentSection = section;
    }
    const ids = p.blocks
      .filter(
        (b) =>
          b.kind === "slot" &&
          (scope === "all" ||
            (scope === "one"
              ? b.id === active
              : sections.get(b.id) === currentSection)),
      )
      .map((b) => b.id);
    if (!ids.length) throw Error("请选择可编辑的正文段落");
    let text = query.trim();
    if (scope === "one" && selected && me.model)
      text = "只修改本段中的「" + selected + "」，返回完整段落。" + text;
    await action("suggest", { ids, text, scope });
    query = "";
    selected = "";
    await route();
  }
}
async function guard(fn) {
  if (busy) return;
  busy = true;
  try {
    await fn();
  } catch (e) {
    if (modal.open) modal.close();
    report(e);
  } finally {
    busy = false;
  }
}
document.addEventListener("click", (e) => {
  const el = e.target.closest("[data-act]");
  if (el) guard(() => click(el.dataset.act, el.dataset.id));
});
document.addEventListener("dblclick", (e) => {
  if (
    e.target.closest(".block") &&
    !editing &&
    current().kind === "slot" &&
    innerWidth > 850
  )
    startEdit();
});
document.addEventListener("submit", (e) => {
  e.preventDefault();
  guard(() => submit(e.target));
});
document.addEventListener("input", (e) => {
  const t = e.target;
  if (t.id === "search") renderList(t.value);
  if (t.id === "query") query = t.value;
  if (t.id === "scope") scope = t.value;
  if (t.id === "find") findRefs(t.value);
  if (t.hasAttribute("data-ref"))
    t.checked ? chosen.add(+t.dataset.ref) : chosen.delete(+t.dataset.ref);
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && e.target.classList.contains("block"))
    e.target.click();
});
document.addEventListener("dragover", (e) => {
  if (e.target.closest(".drop")) e.preventDefault();
});
document.addEventListener("drop", (e) => {
  if (e.target.closest(".drop")) {
    e.preventDefault();
    $(".drop input").files = e.dataTransfer.files;
  }
});
window.addEventListener("beforeunload", (e) => {
  if (dirty) {
    e.preventDefault();
    e.returnValue = true;
  }
});
window.addEventListener("hashchange", () => {
  if (dirty && !confirm("放弃尚未保存的段落？")) {
    history.replaceState(null, "", "#" + p.id);
    return;
  }
  route().catch(report);
});
route().catch(report);
