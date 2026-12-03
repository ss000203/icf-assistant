import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / ".deps"))

import hashlib
import hmac
import json
import os
import secrets
import time
import uuid
from threading import Lock
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from urllib.parse import quote, urlsplit

import pymupdf
import sqlalchemy as sa
from dotenv import dotenv_values
from fastapi import FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import writing
from documents import META, SLOTS, export, layout, parse

if not os.getenv("ICF_DATA"):
    settings = {
        "ICF_MODEL",
        "ICF_MODEL_URL",
        "ICF_EMBED_URL",
        "ICF_EMBED_MODEL",
        "ICF_PADDLE_URL",
    }
    for key, value in dotenv_values(ROOT / ".env", encoding="utf-8-sig").items():
        if key in settings and value:
            os.environ.setdefault(key, value)

DATA = Path(os.getenv("ICF_DATA", ROOT / "data")).resolve()
DATA.mkdir(exist_ok=True, parents=True)
db = sa.create_engine(
    os.getenv("DATABASE_URL", "sqlite:///" + (DATA / "app.db").as_posix())
)
schema = sa.MetaData()
C = sa.Column
users = sa.Table(
    "users", schema, C("name", sa.String, primary_key=True), C("password", sa.String)
)
sessions = sa.Table(
    "sessions",
    schema,
    C("token", sa.String, primary_key=True),
    C("owner", sa.String),
    C("expires", sa.Float),
)
projects = sa.Table(
    "projects",
    schema,
    C("id", sa.String, primary_key=True),
    C("owner", sa.String, index=True),
    C("version", sa.Integer),
    C("updated", sa.Float),
    C("state", sa.JSON),
)
schema.create_all(db)
pool = ThreadPoolExecutor(max_workers=3)
pdf_lock = Lock()


def fail(status, message):
    raise HTTPException(status, message)


def read(pid, owner=None):
    with db.connect() as conn:
        row = (
            conn.execute(sa.select(projects).where(projects.c.id == pid))
            .mappings()
            .first()
        )
    if not row or (owner is not None and row["owner"] != owner):
        fail(404, "项目不存在")
    return dict(row["state"], id=pid, version=row["version"], updated=row["updated"])


def save(p):
    state = {k: v for k, v in p.items() if k not in ("id", "version", "updated")}
    stamp = time.time()
    with db.begin() as conn:
        result = conn.execute(
            projects.update()
            .where(projects.c.id == p["id"], projects.c.version == p["version"])
            .values(version=p["version"] + 1, updated=stamp, state=state)
        )
        if not result.rowcount:
            fail(409, "项目已更新，请刷新后核对最新内容。")
    p.update(version=p["version"] + 1, updated=stamp)
    return p


def path(p):
    return DATA / (p["id"] + Path(p["file"]).suffix.lower())


def sources(p):
    return json.loads((DATA / (p["id"] + ".json")).read_text(encoding="utf8"))


def build_section(p, chunks, a):
    if writing.enabled() != p["model"]:
        raise ValueError("模型配置发生变化，请重新确认处理方式。")
    if p.get("sample") and not writing.enabled():
        return writing.sample_section(a, p["groups"], chunks)
    task = {"anchor": a, "chunks": chunks, "groups": p["groups"]}
    result = writing.workflow.invoke(task)
    if result.get("visits"):
        p["visits"] = result["visits"]
    return result["result"]


def process(pid):
    p = read(pid)
    try:
        if p["status"] == "parsing":
            with pdf_lock:
                chunks, warnings = parse(path(p))
            if os.getenv("ICF_EMBED_URL"):
                try:
                    vectors = writing.embed(
                        [c["heading"] + " " + c["text"] for c in chunks]
                    )
                    for c, v in zip(chunks, vectors):
                        c["vector"] = v
                except Exception:
                    warnings.append("向量服务不可用，本次使用章节和关键词检索。")
            (DATA / (pid + ".json")).write_text(
                json.dumps(chunks, ensure_ascii=False), encoding="utf8"
            )
            p.update(
                status="configure",
                candidates=writing.candidates(chunks),
                warnings=warnings,
                progress="",
            )
            save(p)
            return
        chunks = sources(p)
        if p["status"] == "revising":
            q = p["request"]
            targets = [
                b for b in p["blocks"] if b["kind"] == "slot" and b["id"] in q["ids"]
            ]
            changes = writing.suggest(
                targets, q["text"], q["scope"], chunks, p["groups"], p["history"][:-1]
            )
            p.update(
                proposals=changes,
                status="ready",
                progress="",
                message="" if changes else "没有匹配的改动。",
            )
            save(p)
            return
        for a in p["queue"][:]:
            p["progress"] = "正在整理 " + SLOTS[a][1]
            save(p)
            try:
                result = build_section(p, chunks, a)
            except Exception:
                result = writing.pending(a, chunks)
                if a not in p["failed"]:
                    p["failed"].append(a)
            else:
                if a in p["failed"]:
                    p["failed"].remove(a)
            pos = next(i for i, b in enumerate(p["blocks"]) if b["anchor"] == a)
            p["blocks"][pos : pos + 1] = result
            p["queue"].remove(a)
            save(p)
        p.update(
            status="ready",
            progress="",
            message="部分章节生成失败，可单独重试。" if p["failed"] else "",
        )
        save(p)
    except HTTPException:
        return
    except Exception as exc:
        if p["status"] == "revising":
            message = (
                str(exc)
                if type(exc) is ValueError
                else "修改失败，请检查模型服务后重试。原稿已保留。"
            )
            p.update(status="ready", message=message, progress="")
        else:
            message = (
                str(exc)
                if type(exc) is ValueError
                else "处理失败，请核对文件格式或模型配置后重试。"
            )
            p.update(status="error", message=message, progress="")
        save(p)


@asynccontextmanager
async def lifespan(app):
    with db.connect() as conn:
        ids = list(conn.scalars(sa.select(projects.c.id)))
    for pid in ids:
        if read(pid)["status"] in ("parsing", "generating", "revising"):
            pool.submit(process, pid)
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


@app.get("/")
def home():
    return FileResponse(ROOT / "static/index.html")


def token(request):
    return hashlib.sha256(request.cookies.get("icf_session", "").encode()).hexdigest()


@app.middleware("http")
async def protect(request, call_next):
    from fastapi.responses import JSONResponse

    origin = request.headers.get("origin")
    if (
        request.method != "GET"
        and origin
        and urlsplit(origin).netloc != request.headers.get("host")
    ):
        return JSONResponse({"detail": "来源不匹配"}, 403)
    if request.url.path.startswith("/api/"):
        with db.connect() as conn:
            request.state.owner = conn.scalar(
                sa.select(sessions.c.owner).where(
                    sessions.c.token == token(request), sessions.c.expires > time.time()
                )
            )
        if not request.state.owner and request.url.path not in ("/api/auth", "/api/me"):
            return JSONResponse({"detail": "请先登录"}, 401)
    res = await call_next(request)
    res.headers["Cache-Control"] = "no-store"
    res.headers["X-Content-Type-Options"] = "nosniff"
    res.headers["X-Frame-Options"] = "DENY"
    return res


class Auth(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    password: str = Field(min_length=8, max_length=200)
    signup: bool = Field(default=False, alias="register")


def digest(password, salt):
    return hashlib.scrypt(
        password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1
    ).hex()


@app.post("/api/auth")
def auth(a: Auth, response: Response):
    name = a.name.strip().lower()
    if len(name) < 2:
        fail(400, "请输入至少两位的账号")
    key = secrets.token_urlsafe(32)
    with db.begin() as conn:
        if a.signup:
            salt = secrets.token_hex(16)
            try:
                conn.execute(
                    users.insert().values(
                        name=name, password=salt + ":" + digest(a.password, salt)
                    )
                )
            except sa.exc.IntegrityError:
                fail(409, "该账号已注册")
        else:
            value = conn.scalar(sa.select(users.c.password).where(users.c.name == name))
            if not value:
                fail(401, "账号或密码错误")
            salt, expected = value.split(":")
            if not hmac.compare_digest(expected, digest(a.password, salt)):
                fail(401, "账号或密码错误")
        conn.execute(
            sessions.insert().values(
                token=hashlib.sha256(key.encode()).hexdigest(),
                owner=name,
                expires=time.time() + 604800,
            )
        )
    response.set_cookie(
        "icf_session",
        key,
        max_age=604800,
        httponly=True,
        samesite="strict",
        secure=os.getenv("ICF_HTTPS") == "1",
    )
    return {"name": name}


@app.post("/api/logout")
def logout(request: Request, response: Response):
    with db.begin() as conn:
        conn.execute(sessions.delete().where(sessions.c.token == token(request)))
    response.delete_cookie("icf_session")
    return {}


@app.get("/api/me")
def me(request: Request):
    return dict(name=request.state.owner, model=writing.enabled(), meta=META)


@app.get("/api/projects")
def listing(request: Request):
    with db.connect() as conn:
        rows = conn.execute(
            sa.select(projects)
            .where(projects.c.owner == request.state.owner)
            .order_by(projects.c.updated.desc())
        )
        return [
            dict(
                id=r.id,
                updated=r.updated,
                **{k: r.state[k] for k in ("name", "file", "status", "groups")},
            )
            for r in rows
        ]


@app.post("/api/projects")
def create(request: Request, file: UploadFile = File(...), name: str = Form("")):
    filename = Path(file.filename or "").name
    if Path(filename).suffix.lower() not in (".pdf", ".docx"):
        fail(400, "请选择 .docx 或 .pdf 文件")
    raw = file.file.read(50 * 1024 * 1024 + 1)
    if not raw or len(raw) > 50 * 1024 * 1024:
        fail(400, "文件为空或超过 50 MB")
    return new_project(request, name, filename, raw)


@app.post("/api/sample")
def sample(request: Request):
    with pymupdf.open() as doc:
        for lines in [
            [
                "演示方案（虚构，仅供试用）",
                "1 研究概况",
                "研究名称为儿童家庭沟通示例。研究目的为了解家长的阅读体验。",
                "第一部分包括甲组和乙组。两个组的家长均可向研究人员提问。",
                "研究背景：家长需要了解整个研究期间的安排。",
            ],
            [
                "2 访视安排",
                "第一次访视：研究人员介绍项目，家长可以提问。",
                "第二次访视：研究人员与家长交流，了解阅读体验。",
                "注：仅甲组家长需要带回记录卡。",
                "费用与补偿：具体金额待项目组确认。",
            ],
        ]:
            page = doc.new_page()
            for i, line in enumerate(lines):
                page.insert_text(
                    (44, 75 + i * 48),
                    line,
                    fontname="china-s",
                    fontsize=16 if i == 0 else 12,
                )
        return new_project(
            request, "家庭沟通研究 · 示例", "演示方案.pdf", doc.tobytes(), sample=True
        )


def new_project(request, name, filename, raw, sample=False):
    pid = uuid.uuid4().hex
    p = dict(
        name=name.strip()[:100] or Path(filename).stem,
        file=filename,
        sample=sample,
        status="parsing",
        groups=[],
        warnings=[],
        blocks=[],
        failed=[],
        meta={},
        proposals=[],
        history=[],
        message="",
        progress="正在读取正文、表格和注释",
        queue=[],
    )
    path(dict(p, id=pid)).write_bytes(raw)
    with db.begin() as conn:
        conn.execute(
            projects.insert().values(
                id=pid,
                owner=request.state.owner,
                state=p,
                updated=time.time(),
                version=1,
            )
        )
    pool.submit(process, pid)
    return {"id": pid}


@app.get("/api/projects/{pid}")
def project(pid: str, request: Request):
    return read(pid, request.state.owner)


@app.get("/api/projects/{pid}/sources")
def evidence(pid: str, request: Request):
    p = read(pid, request.state.owner)
    return [{k: v for k, v in c.items() if k != "vector"} for c in sources(p)]


@app.get("/api/projects/{pid}/page/{number}")
def page(pid: str, number: int, request: Request):
    p = read(pid, request.state.owner)
    if path(p).suffix != ".pdf":
        fail(404, "仅 PDF 支持页面预览")
    with pdf_lock, pymupdf.open(path(p)) as doc:
        if not 1 <= number <= len(doc):
            fail(404, "页码无效")
        pg = doc[number - 1]
        scale = 1600 / max(pg.rect.width, pg.rect.height)
        return Response(
            pg.get_pixmap(matrix=pymupdf.Matrix(scale, scale)).tobytes(),
            media_type="image/png",
        )


class Action(BaseModel):
    version: int
    action: str
    groups: list[str] = Field(default_factory=list)
    ids: list[str] = Field(default_factory=list)
    text: str = Field(default="", max_length=30000)
    scope: str = ""
    meta: dict[str, str] = Field(default_factory=dict)
    refs: list[int] | None = None


@app.post("/api/projects/{pid}")
def update(pid: str, a: Action, request: Request):
    p = read(pid, request.state.owner)
    if p["version"] != a.version:
        fail(409, "当前内容已有更新，请刷新后核对。")
    p["message"] = ""
    if a.action == "generate" and p["status"] == "configure":
        groups = list(dict.fromkeys(g.strip() for g in a.groups if g.strip()))
        if not groups:
            fail(400, "至少选择一个人群")
        p.update(
            groups=groups,
            status="generating",
            queue=list(SLOTS),
            blocks=layout(),
            model=writing.enabled(),
        )
    elif a.action == "retry" and p["status"] == "error":
        p["status"] = "generating" if p["queue"] else "parsing"
    elif p["status"] != "ready":
        fail(409, "项目当前无法编辑")
    else:
        editable = {b["id"]: b for b in p["blocks"] if b["kind"] == "slot"}
        if any(i not in editable for i in a.ids):
            fail(400, "请选择可编辑段落")
        if a.action == "meta":
            p["meta"] = {k: v.strip()[:120] for k, v in a.meta.items() if k in META}
        elif a.action == "retry_section" and len(a.ids) == 1:
            b = editable[a.ids[0]]
            if b["anchor"] not in p["failed"] or b["origin"] != "待补充":
                fail(409, "此段已经修改，请使用对话调整")
            p.update(status="generating", queue=[b["anchor"]])
        elif a.action == "suggest" and a.text.strip() and a.ids:
            if p["proposals"]:
                fail(409, "请先处理上次的修改建议")
            p.update(
                status="revising", progress="正在准备修改建议", request=a.model_dump()
            )
            p["history"].append({"text": a.text, "scope": a.scope})
        elif a.action in ("edit", "accept", "reject") and a.ids:
            chunks = sources(p)
            for i in a.ids:
                b = editable[i]
                if a.action == "edit":
                    if not a.text.strip() or len(a.ids) != 1:
                        fail(400, "请保留正文或填写待补说明")
                    refs = b["refs"] if a.refs is None else list(dict.fromkeys(a.refs))
                    if any(n < 0 or n >= len(chunks) for n in refs):
                        fail(400, "引用位置无效")
                    change = dict(text=a.text, refs=refs, origin="人工补充")
                else:
                    change = next((c for c in p["proposals"] if c["id"] == i), None)
                    if not change:
                        fail(409, "建议已处理")
                    if a.action == "accept" and b["text"] != change["before"]:
                        fail(409, "原段落已修改，请放弃旧建议后重新生成。")
                    p["proposals"].remove(change)
                if a.action != "reject":
                    p.setdefault("revisions", []).append(dict(b))
                    b.update({k: change[k] for k in ("text", "refs", "origin")})
                    b["checks"] = writing.check(b["text"], b["refs"], chunks)
                    if b["anchor"] in p["failed"]:
                        p["failed"].remove(b["anchor"])
        else:
            fail(400, "请检查操作范围和内容")
    save(p)
    if p["status"] in ("generating", "revising", "parsing"):
        pool.submit(process, pid)
    return p


@app.get("/api/projects/{pid}/export")
def download(pid: str, request: Request):
    p = read(pid, request.state.owner)
    if p["status"] != "ready":
        fail(409, "初稿尚未就绪")
    return Response(
        export(p),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={
            "Content-Disposition": "attachment; filename*=UTF-8''"
            + quote(p["name"] + "-知情同意书初稿.docx")
        },
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host=os.getenv("ICF_HOST", "127.0.0.1"),
        port=int(os.getenv("ICF_PORT", "8765")),
    )
