"""EDA 智绘大师 · 本地桌面客户端。Python 3.11+，默认离线。"""

import os
from pathlib import Path
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

sys.path.insert(0, str(Path(__file__).resolve().parent))
import desktop_engine as engine
import eda_agent as agent
import eda_native as native
import model_api
from eda_agent import ROOT, pretty

INK = "#152B3E"
TEXT = "#455E70"
MUTED = "#647A8B"
SEA = "#00756B"
NAV = "#102939"
PALE = "#EEF3F6"
WHITE = "#FFFFFF"
LINE = "#D6E2E8"
MINT = "#BEF4DD"
BLUE = "#205CA6"
FONT = "Microsoft YaHei UI"


def frame(p, bg=None, **kw):
    return tk.Frame(p, bg=bg or p.cget("bg"), **kw)


def label(p, text, size=14, color=INK, bold=False, **kw):
    return tk.Label(
        p,
        text=text,
        fg=color,
        bg=p.cget("bg"),
        font=(FONT, -size, "bold" if bold else "normal"),
        anchor="w",
        justify="left",
        borderwidth=0,
        **kw,
    )


def button(p, text, action, *, primary=False):
    return tk.Button(
        p,
        text=text,
        command=action,
        bg=SEA if primary else "#E5EEF2",
        fg=WHITE if primary else INK,
        relief="flat",
        overrelief="flat",
        borderwidth=0,
        activebackground="#126359" if primary else "#D9E7EC",
        activeforeground=WHITE if primary else INK,
        font=(FONT, -14, "bold"),
        padx=14,
        pady=8,
        cursor="hand2",
        highlightthickness=0,
    )


def bar(p, top=10, bottom=0):
    f = frame(p)
    f.pack(fill="x", pady=(top, bottom))
    return f


def field(p, title, initial="", values=None, secret=False):
    label(p, title, 13, TEXT, True).pack(fill="x", pady=(12, 5))
    v = tk.StringVar(value=initial)
    if values is not None:
        w = ttk.Combobox(
            p, textvariable=v, state="readonly", values=values, font=(FONT, -14)
        )
    else:
        w = tk.Entry(
            p,
            textvariable=v,
            show="*" if secret else "",
            bg="#F6F9FA",
            fg=INK,
            relief="flat",
            font=(FONT, -15),
            highlightthickness=1,
            highlightbackground=LINE,
            highlightcolor=SEA,
        )
    w.pack(fill="x", ipady=5)
    return v


def box(p, height=5, expand=False, mono=False, readonly=False):
    f = frame(p, "#F6F9FB", highlightbackground=LINE, highlightthickness=1)
    f.pack(fill="both" if expand else "x", expand=expand)
    text = tk.Text(
        f,
        bg=f.cget("bg"),
        fg=INK,
        font=("Consolas" if mono else FONT, -14),
        wrap="word" if not mono else "char",
        height=height,
        width=12,
        padx=13,
        pady=10,
        spacing2=2,
        spacing3=3,
        relief="flat",
        undo=not readonly,
        insertbackground=SEA,
    )
    scroll = ttk.Scrollbar(f, command=text.yview)
    scroll.pack(side="right", fill="y")
    text.config(yscrollcommand=scroll.set)
    text.pack(fill="both", expand=True)
    if readonly:
        text.config(state="disabled")
    return text


def read(w):
    return w.get("1.0", "end-1c").strip()


def put(w, text):
    state = w["state"]
    w.config(state="normal")
    w.delete("1.0", "end")
    w.insert("1.0", text)
    w.config(state=state)


class Studio:
    def __init__(self, root, incoming=None):
        self.root = root
        root.title("EDA 智绘大师    /    本地工作台")
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        root.geometry(f"{min(sw - 48, 1230)}x{min(sh - 84, 816)}")
        root.minsize(970, 655)
        root.configure(bg=PALE)
        root.option_add("*TCombobox*Listbox.font", (FONT, -14))
        theme = ttk.Style()
        theme.theme_use("clam")
        theme.configure(
            "TCombobox", arrowsize=14, bordercolor=LINE, lightcolor=LINE, darkcolor=LINE
        )
        theme.map(
            "TCombobox",
            fieldbackground=[("readonly", "#F6F9FA")],
            foreground=[("readonly", INK)],
        )
        theme.configure(
            "TScrollbar", troughcolor="#F6F9FA", background="#D4E2E7", arrowsize=11
        )
        self.busy = False
        self.queue = queue.Queue()
        self.nav = []
        self.pages = []
        self.proposal = None
        self.records = []
        self.authority = None
        self.catalog = agent.catalog()
        self.views = [
            ("设计任务", "用现有 AI 助手，或选用自己的模型接口。", self.task_page),
            ("模型接入", "仅在确认请求后联系所选服务。", self.model_page),
            ("工程操作", "样板副本与正式项目分开处理。", self.board_page),
            ("工具与规范", "按编号或名称查找，调用本地工具复算。", self.library_page),
            ("连接与记录", "诊断本机环境，查看本次运行记录。", self.status_page),
        ]
        rail = frame(root, NAV, width=193)
        rail.pack(side="left", fill="y")
        rail.pack_propagate(False)
        mark = tk.Canvas(rail, bg=NAV, width=150, height=53, highlightthickness=0)
        mark.pack(anchor="w", padx=21, pady=(28, 8))
        for pts in (
            (6, 37, 6, 14, 15, 5, 42, 5),
            (15, 43, 15, 23, 24, 14, 34, 14),
            (25, 42, 25, 29, 34, 22, 43, 22),
            (34, 43, 43, 34),
        ):
            mark.create_line(*pts, fill=MINT, width=3)
            for x, y in (pts[:2], pts[-2:]):
                mark.create_oval(x - 3, y - 3, x + 3, y + 3, fill=MINT, outline=MINT)
        mark.create_text(
            62, 24, anchor="w", text="EDA", font=("Segoe UI", -29, "bold"), fill=WHITE
        )
        label(rail, "智绘大师", 23, WHITE, True).pack(anchor="w", padx=22)
        label(rail, "本地桌面客户端", 13, "#A5C2CF").pack(
            anchor="w", padx=22, pady=(5, 28)
        )
        for i, (name, _, _) in enumerate(self.views):
            b = tk.Button(
                rail,
                text=f"  0{i + 1}    " + name,
                font=(FONT, -15),
                borderwidth=0,
                anchor="w",
                relief="flat",
                padx=8,
                pady=12,
                cursor="hand2",
                command=lambda i=i: self.show(i),
                activebackground="#285062",
                activeforeground=WHITE,
            )
            b.pack(fill="x", padx=10, pady=2)
            self.nav.append(b)
        label(rail, "本机运行  /  不监听端口", 12, "#A4BEC9").pack(
            side="bottom", anchor="w", padx=20, pady=(0, 24)
        )
        label(rail, "●   100 项组成", 14, MINT, True).pack(
            side="bottom", anchor="w", padx=20, pady=8
        )
        base = frame(root)
        base.pack(fill="both", expand=True, padx=25, pady=20)
        head = bar(base, 0, 17)
        self.tag = label(head, "●  离线就绪", 13, SEA, True, padx=14, pady=7)
        self.tag.config(bg="#DFF3EC")
        self.tag.pack(side="right")
        self.head = label(head, "", 26, INK, True)
        self.head.pack(anchor="w")
        self.desc = label(head, "", 14, MUTED)
        self.desc.pack(anchor="w", pady=(5, 0))
        footer = bar(base, 0, 0)
        footer.pack_configure(side="bottom", pady=(12, 0))
        self.foot = label(footer, "就绪   ·   当前使用本地工具", 13, TEXT)
        self.foot.pack(fill="x")
        body = frame(base)
        body.pack(fill="both", expand=True)
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=11, uniform="body")
        body.columnconfigure(1, weight=10, uniform="body")
        left = frame(body, WHITE, padx=20, pady=16)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        left.rowconfigure(0, weight=1)
        left.columnconfigure(0, weight=1)
        right = frame(body, WHITE, padx=18, pady=16)
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        h = bar(right, 0, 12)
        label(h, "运行结果", 18, INK, True).pack(side="left")
        button(h, "复制内容", lambda: self.copy(read(self.output))).pack(side="right")
        self.to_board = button(
            right, "查看重绘提案  →", self.use_proposal, primary=True
        )
        self.output = box(right, expand=True, readonly=True)
        for _, _, maker in self.views:
            page = frame(left)
            page.grid(row=0, column=0, sticky="nsew")
            self.pages.append(page)
            maker(page)
        self.search()
        self.show(0)
        self.records.clear()
        self.note("本机就绪，尚未发送模型请求")
        self.welcome()
        root.report_callback_exception = lambda kind, err, tb: self.error(err)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(110, self.poll)
        if incoming:
            put(self.reply, incoming)
            self.accept()

    def welcome(self):
        put(
            self.output,
            "从一次本地核对开始\n\n选择「试跑网表核对」，用公开示例比较原理图和 PCB 的引脚。整个过程无需联网或密钥。\n\n"
            "已有 AI 助手\n\n写下需求，复制接入说明，交给能打开本仓库的助手。普通聊天窗口可用「复制提问」和下方 JSON 回传。\n\n"
            "使用自己的模型\n\n在「模型接入」选择服务，预览请求，再决定是否发送。支持本机 Ollama。\n\n"
            "准备绘图\n\n到「工程操作」选择公开样板副本，或用已有的 M14 声明继续正式工程。模型回复不会自动写入。",
        )

    def show(self, i):
        self.pages[i].tkraise()
        self.head.config(text=self.views[i][0])
        self.desc.config(text=self.views[i][1])
        for j, b in enumerate(self.nav):
            b.config(bg="#225565" if i == j else NAV, fg=MINT if i == j else "#C8DAE2")
        if i == 3 and not self.busy:
            self.select()
        if i == 4:
            self.refresh()

    def note(self, msg):
        line = time.strftime("%H:%M:%S   ") + str(msg)
        self.records.append(line)
        self.foot.config(text=line[:82])
        self.refresh()

    def refresh(self):
        put(self.log, "\n".join(reversed(self.records[-60:])) or "还没有运行记录。")

    def copy(self, value):
        if value:
            self.root.clipboard_clear()
            self.root.clipboard_append(value)
            self.note("已复制到剪贴板，请在分享前检查内容")

    def result(self, data, title="已完成"):
        self.proposal = None
        self.to_board.pack_forget()
        put(self.output, data if isinstance(data, str) else pretty(data))
        self.note(title)

    def error(self, err):
        hint = "请检查输入与依赖。未取得通过记录。"
        if isinstance(err, (ImportError, ModuleNotFoundError)):
            hint = "缺少依赖。请查看 docs/桌面工作台.md 的环境准备部分。"
        elif isinstance(err, (ValueError, RuntimeError)):
            hint = str(err)[:500]
        elif isinstance(err, OSError):
            hint = "请查看文件是否存在、客户端是否可用，以及本地目录权限。"
        self.result("未完成\n\n" + hint, "操作未完成，请查看右侧原因")

    def run(self, title, fn, done):
        if self.busy:
            return self.note("请等待当前任务结束，未重复执行")
        self.busy = True
        self.started = time.monotonic()
        self.result(title + "…\n\n请稍候，执行进度显示在下方。", title)

        def worker():
            try:
                self.queue.put(("done", fn(), done))
            except Exception as err:
                self.queue.put(("error", err, None))

        threading.Thread(target=worker, daemon=True).start()

    def progress(self, msg):
        self.queue.put(("note", msg, None))

    def poll(self):
        try:
            while not self.queue.empty():
                kind, data, done = self.queue.get()
                if kind == "note":
                    self.note(data)
                    continue
                self.busy = False
                self.tag.config(text="●  本机待命")
                if kind == "error":
                    self.error(data)
                else:
                    done(data)
            if self.busy:
                self.tag.config(
                    text=f"●  运行中   {int(time.monotonic() - self.started)} s"
                )
        finally:
            self.root.after(140, self.poll)

    def close(self):
        if self.busy:
            return self.note("正在完成操作与会话清理，请稍候再关闭")
        self.key.set("")
        self.root.destroy()

    def task_page(self, p):
        h = bar(p, 0, 10)
        label(h, "描述需求", 18, INK, True).pack(side="left")
        self.module = tk.StringVar(value="M01")
        ttk.Combobox(
            h,
            textvariable=self.module,
            values=agent.mt.MODULES,
            width=7,
            state="readonly",
            font=(FONT, -14),
        ).pack(side="right", ipady=4)
        label(h, "当前模块  ", 13, TEXT).pack(side="right")
        self.task = box(p, 4, expand=True)
        h = bar(p, 10, 16)
        button(
            h,
            "复制接入说明",
            lambda: self.copy(agent.HOST + read(self.task)),
            primary=True,
        ).pack(side="left")
        button(
            h,
            "复制提问",
            lambda: self.copy(agent.prompt(self.module.get(), read(self.task))),
        ).pack(side="left", padx=7)
        button(h, "用 API", lambda: self.show(1)).pack(side="left")
        label(p, "接收助手回复", 17, INK, True).pack(fill="x")
        label(p, "粘贴 JSON，可在本地运行允许的工具。", 13, MUTED).pack(
            fill="x", pady=(5, 8)
        )
        self.reply = box(p, 4, expand=True, mono=True)
        h = bar(p, 10)
        button(h, "本地核对", self.accept, primary=True).pack(side="left")
        button(h, "试跑网表核对", self.sample).pack(side="left", padx=8)
        button(h, "清空", lambda: put(self.reply, "")).pack(side="right")

    def sample(self):
        put(self.reply, pretty(agent.SAMPLE))
        self.accept()

    def accept(self):
        text = read(self.reply)
        self.run("核对结构与工具参数", lambda: agent.review(text), self.present)

    def present(self, value):
        r = value.get("proposal", value)
        self.result(value, "提案已读，工程未修改")
        if r.get("tool") == "redraw":
            self.proposal = dict(r["model_supplied_arguments"])
            self.to_board.pack(side="bottom", fill="x", pady=(10, 0))

    def use_proposal(self):
        if self.proposal:
            self.tabs.select(0)
            self.chip.set(self.proposal["chip"])
            self.style.set(self.proposal["style"])
            self.show(2)
            self.sample_preview(False)

    def model_page(self, p):
        label(p, "单次模型请求", 18, INK, True).pack(fill="x")
        self.provider = field(p, "服务平台", "ollama", list(model_api.PROVIDERS))
        self.model = field(p, "模型 ID  ·  按服务商或本机模型填写")
        self.base = field(p, "自定义地址  ·  仅 custom 使用")
        self.key = field(p, "API Key  ·  仅本次使用，留空读取平台环境变量", secret=True)
        self.hint = label(p, "", 13, TEXT, wraplength=320)
        self.hint.pack(fill="x", pady=(15, 4))
        h = bar(p)
        button(h, "预览请求", self.preview_model).pack(side="left")
        button(h, "核对并发送", self.send, primary=True).pack(side="left", padx=8)
        button(h, "返回任务", lambda: self.show(0)).pack(side="left")
        self.provider.trace_add("write", self.service_changed)
        self.base.trace_add("write", lambda *_: self.key.set(""))
        self.service_changed()

    def service_changed(self, *_):
        self.key.set("")
        self.base.set("")
        self.model.set("")
        provider = self.provider.get()
        spec = model_api.PROVIDERS[provider]
        self.hint.config(
            text=spec.name
            + "  ·  "
            + (spec.key or "无需密钥")
            + "\n请先在「设计任务」填写脱敏需求。只发送该任务、模块规则及工具说明。"
        )

    def preview_model(self):
        job = engine.model_job(
            self.provider.get(),
            self.model.get().strip(),
            self.base.get(),
            read(self.task),
            self.module.get(),
        )
        if self.key.get() and any(self.key.get() in item for item in job[3:]):
            raise ValueError("请从任务或地址中移除密钥")
        self.result(job[3] + "\n\n" + job[4], "请求预览，尚未发送")
        return job

    def send(self):
        if self.busy:
            return self.note("已有任务正在运行")
        job = self.preview_model()
        key = self.key.get()
        if job[0] == "ollama" and key:
            raise ValueError("本机 Ollama 无需密钥，请清空此栏")
        if not messagebox.askokcancel(
            "发送本次请求",
            job[3]
            + "\n\n模型  "
            + job[1]
            + "\n正文  "
            + str(len(job[4]))
            + " 字符\n\n请核对右侧内容。外部服务可能计费。确认只发送这一次？",
            default="cancel",
            parent=self.root,
        ):
            return
        self.key.set("")
        self.run("等待所选模型回复", lambda: engine.request(job, key), self.present)

    def board_page(self, p):
        self.tabs = ttk.Notebook(p)
        self.tabs.pack(fill="both", expand=True)
        sample = tk.Frame(self.tabs, bg=WHITE, padx=10, pady=12)
        advanced = tk.Frame(self.tabs, bg=WHITE, padx=10, pady=12)
        self.tabs.add(sample, text="  公开样板  ")
        self.tabs.add(advanced, text="  M14 工程流水线  ")
        label(sample, "新建样板副本", 18, INK, True).pack(fill="x")
        self.chip = field(sample, "STM32F103  样板型号", "C8T6", agent.CHIPS)
        self.style = field(sample, "原理图画法", "仅检查", ["仅检查", *agent.STYLES])
        label(
            sample,
            "「随便」交由 AI 按规则选择，最终效果可能不理想。",
            13,
            TEXT,
            wraplength=315,
        ).pack(fill="x", pady=(7, 0))
        label(sample, "其它画法的 JSON 规则", 13, TEXT, True).pack(
            fill="x", pady=(10, 5)
        )
        self.rules = box(sample, 2, mono=True)
        put(self.rules, '{"description":"以标签为主","base":"标签画法"}')
        h = bar(sample, 14)
        button(h, "查看计划", lambda: self.sample_preview(False)).pack(side="left")
        button(h, "确认并运行", lambda: self.sample_preview(True), primary=True).pack(
            side="left", padx=10
        )
        label(
            sample,
            "保留原 PCB。未通过检查的副本仅供排查。",
            13,
            MUTED,
            wraplength=295,
        ).pack(fill="x", pady=7)
        label(advanced, "已完成 M04、M05 的工程", 17, INK, True).pack(fill="x")
        self.path = field(advanced, "声明文件  ·  仅接受 .local 子目录")
        button(advanced, "选择声明", self.choose).pack(anchor="w", pady=(6, 0))
        self.pcb = field(advanced, "PCB 的 CLI 会话 ID")
        self.sch = field(advanced, "原理图的 CLI 会话 ID")
        label(
            advanced,
            "要求同一工程副本、上游记录有效、导出清单为空。依次核对 autoNC 和写入计划。输入变化后重新确认。",
            13,
            TEXT,
            wraplength=315,
        ).pack(fill="x", pady=(14, 4))
        self.advance = button(advanced, "检查前置条件", self.pipeline, primary=True)
        self.advance.pack(anchor="w", pady=10)
        for v in (self.path, self.pcb, self.sch):
            v.trace_add("write", self.reset)

    def sample_preview(self, run):
        if self.busy:
            return self.note("请等待当前任务结束")
        chip = self.chip.get()
        style = self.style.get() if self.style.get() != "仅检查" else None
        rules = agent.mt.decode(read(self.rules)) if style == "其它" else None
        info = native.preview(chip, style, rules)
        self.result(info, "已生成计划，尚未操作专业版")
        if not run:
            return
        if not messagebox.askokcancel(
            "授权独立样板副本",
            info["target"]
            + "   /   "
            + info["operation"]
            + "\n画法  "
            + (info["style"] or "保持现状")
            + "\n"
            + (info["warning"] or "")
            + "\n只在新建的 .local 子目录中工作。确认执行？",
            parent=self.root,
            default="cancel",
        ):
            return
        self.run(
            "启动专业版离线副本",
            lambda: native.execute(chip, info["approval"], style, rules, self.progress),
            self.checked,
        )

    def checked(self, data):
        info = data["review"]
        status = "原生检查通过" if info["clear"] else "存在待处理项，副本未通过"
        self.result(
            status
            + "\n\nERC  "
            + str(sum(info["erc"].values()))
            + "    DRC  "
            + str(info["drc_count"])
            + "    飞线  "
            + str(info["ratlines"])
            + "\n仅作工程复核，未作实物验证。\n\n"
            + pretty(data),
            status,
        )

    def choose(self):
        path = filedialog.askopenfilename(
            initialdir=ROOT / ".local", filetypes=[("M14", "build-*-authoring.py")]
        )
        if path:
            self.path.set(str(engine.local_copy(path).relative_to(ROOT)))

    def reset(self, *_):
        self.authority = None
        self.advance.config(text="检查前置条件")

    def pipeline(self):
        if self.busy:
            return self.note("请等待当前任务结束")
        settings = (
            self.path.get().strip(),
            self.pcb.get().strip(),
            self.sch.get().strip(),
        )
        nc = write = None
        if self.authority:
            old, prior, data = self.authority
            if old != settings:
                self.reset()
                raise ValueError("会话或声明改变，请重新检查")
            nc = data.get("approval", prior)
            write = data.get("write_plan")
            self.result(data, "等待本机确认")
            ask = (
                "试写并执行 PCB 布局、布线与收尾。仅限此副本。"
                if write
                else "已核对右侧 autoNC 清单，继续生成写入计划。"
            )
            if not messagebox.askokcancel(
                "M14 本次授权",
                ask
                + "\n\n目标  "
                + data["target"]
                + "\n会话  "
                + settings[1]
                + " / "
                + settings[2]
                + "\n确认继续？",
                default="cancel",
                parent=self.root,
            ):
                return
        self.reset()

        def done(data):
            self.result(data, "流水线完成" if data["complete"] else "需要核对下一步")
            if not data["complete"] and settings == (
                self.path.get().strip(),
                self.pcb.get().strip(),
                self.sch.get().strip(),
            ):
                self.authority = (settings, nc, data)
                self.advance.config(
                    text="核对写入计划" if "write_plan" in data else "核对 autoNC"
                )

        self.run(
            "执行 M14 检查",
            lambda: engine.authoring(*settings, nc, write, self.progress),
            done,
        )

    def library_page(self, p):
        label(p, "工具库", 18, INK, True).pack(fill="x")
        self.filter = field(p, "搜索  ·  例如 M04、压降、阻抗")
        f = bar(p, 11)
        f.pack_configure(expand=True, fill="both")
        self.list = tk.Listbox(
            f,
            relief="flat",
            borderwidth=0,
            height=8,
            width=15,
            bg="#F5F9FA",
            fg=INK,
            font=(FONT, -15),
            selectbackground="#C9F1E5",
            selectforeground=INK,
            highlightthickness=0,
            activestyle="none",
            exportselection=False,
        )
        scroll = ttk.Scrollbar(f, command=self.list.yview)
        self.list.config(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.list.pack(fill="both", expand=True)
        self.list.bind("<<ListboxSelect>>", self.select)
        self.list.bind("<Double-Button-1>", lambda _: self.load())
        self.filter.trace_add("write", self.search)
        label(
            p, "双击查看规范或载入示例。合成数据可编辑。", 13, MUTED, wraplength=310
        ).pack(fill="x", pady=(9, 0))
        h = bar(p)
        self.load_button = button(h, "使用所选项", self.load, primary=True)
        self.load_button.pack(side="left")
        button(h, "复制验证命令", self.command).pack(side="left", padx=8)

    def search(self, *_):
        val = self.filter.get().strip().upper()
        self.filtered = [
            r
            for r in self.catalog
            if val in (r["code"] + r["name"] + r["category"]).upper()
        ]
        self.list.delete(0, "end")
        for r in self.filtered:
            self.list.insert("end", "  " + r["code"] + "     " + r["name"])
        if self.filtered:
            self.list.selection_set(0)
            self.select()
        else:
            self.result("没有匹配项。请调整搜索内容。")

    def selected(self):
        if not self.list.curselection():
            raise ValueError("请先选择一项")
        return self.filtered[self.list.curselection()[0]]

    def select(self, *_):
        if not self.list.curselection():
            return
        r = self.selected()
        c = r["code"]
        text = (
            c
            + "   /   "
            + r["name"]
            + "\n"
            + r["category"]
            + "     "
            + r["source"]
            + "\n\n"
        )
        if c in agent.mt.MODULES:
            text += agent.mt.module_text(c) + "\n\n"
            action = "用于设计任务"
        elif c.startswith(("G", "T")):
            text += (
                "可载入的合成示例\n\n" + pretty(engine.example(c)["arguments"]) + "\n\n"
            )
            action = "载入示例"
        else:
            action = "查看接入说明"
        self.load_button.config(text=action)
        self.result(
            text + "关联测试\n" + "\n".join(r["cases"]),
            "工具库   ·   " + str(len(self.filtered)) + " 项",
        )

    def load(self):
        c = self.selected()["code"]
        if c in agent.mt.MODULES:
            self.module.set(c)
            self.show(0)
            self.task.focus_set()
        elif c.startswith(("G", "T")):
            data = pretty(engine.example(c))
            if read(self.reply) and not messagebox.askokcancel(
                "载入示例", "将替换「设计任务」中的 JSON 输入。确认？", parent=self.root
            ):
                return
            put(self.reply, data)
            self.show(0)
            self.accept()
        else:
            self.show(4)
            self.result(
                {
                    "MCP": agent.HOST,
                    "CLI": "python -B -X utf8 src/eda_agent.py --help",
                    "HTML": "python -B -X utf8 src/bench_report.py --help",
                }[c]
            )

    def command(self):
        command = (
            ".local/desktop/runtime/python.exe"
            if (ROOT / ".local/desktop/runtime/python.exe").exists()
            else "python"
        )
        self.copy(
            command
            + " -B -X utf8 src/checkup.py --isolated --parts "
            + self.selected()["code"]
        )

    def status_page(self, p):
        label(p, "本机连接", 18, INK, True).pack(fill="x")
        label(
            p,
            "初始化会生成本机 MCP 配置并验证握手。已有文件保留，配置含令牌，请勿外发。",
            13,
            TEXT,
            wraplength=330,
        ).pack(fill="x", pady=(8, 2))
        h = bar(p)
        button(h, "初始化 MCP", lambda: self.diagnose(True), primary=True).pack(
            side="left"
        )
        button(h, "检测 EDA", lambda: self.diagnose(False)).pack(side="left", padx=9)
        label(p, "本次运行记录", 16, INK, True).pack(fill="x", pady=(22, 9))
        self.log = box(p, expand=True, readonly=True)

    def diagnose(self, mcp):
        def done(result):
            ok = result["mcp"]["passed"] if mcp else result["eda"]["ready"]
            self.result(
                result, "连接检查通过" if ok else "请查看连接诊断，离线工具仍可用"
            )

        self.run(
            "正在检测 " + ("MCP" if mcp else "专业版"),
            lambda: agent.setup(mcp, not mcp),
            done,
        )


def main(incoming=None):
    os.chdir(ROOT)
    from review_copy import workspace, plain

    path = workspace(ROOT) / "desktop"
    for d in (path, path / "tmp"):
        d.mkdir(exist_ok=True)
        plain(d)
    for name in ("TMP", "TEMP", "TMPDIR"):
        os.environ[name] = str(path / "tmp")
    engine.dependencies()
    from studio_transport import launch

    if launch(incoming):
        return 0
    root = tk.Tk()
    Studio(root, incoming)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
