"""J10: the workspace, the web, the sandbox and plan_steps (tools and the pieces under them)."""

import uuid
from pathlib import Path

import httpx
import pytest

from src.agents import sandbox, web, workspace
from src.agents.policy import decide
from src.agents.tools import TOOLS, ToolContext
from src.agents.tools import files as file_tools
from src.agents.tools import web as web_tools
from src.core.config import Settings


@pytest.fixture
def ctx(tmp_path: Path) -> ToolContext:
    s = Settings(
        workspace_dir=tmp_path / "ws",
        workspace_quota_mb=1,
        sandbox_image="alpine:3.21",
        gemini_api_key=None,  # never the real keys of backend/.env
        deepseek_api_key=None,
    )
    return ToolContext(settings=s, user_id=uuid.uuid4(), chat_id=uuid.uuid4())


async def test_files_stay_in_their_area(ctx):
    run = lambda name, **a: TOOLS[name].run(ctx, a)  # noqa: E731
    assert (await run("write_file", path="site/index.html", content="<h1>Olá</h1>"))["bytes"] == 13
    assert (await run("list_files"))["files"] == [{"path": "site/index.html", "bytes": 13}]
    assert (await run("read_file", path="site/index.html"))["text"] == "<h1>Olá</h1>"
    assert (await run("search_files", query="olá"))["hits"][0]["line"] == 1
    assert (await run("search_files", query="index"))["hits"][0]["text"] == "(no nome)"
    assert "sai da pasta" in (await run("read_file", path="../../segredo"))["error"]
    assert "não existe" in (await run("read_file", path="nada.md"))["error"]
    assert "nome do ficheiro" in (await run("write_file", path="site", content="x"))["error"]
    assert "conteúdo" in (await run("write_file", path="a.md"))["error"]
    assert "procurar" in (await run("search_files", query=" "))["error"]
    assert "cheia" in (await run("write_file", path="big.txt", content="x" * 1_000_001))["error"]

    # a big page in parts: the start, then the rest appended to the same file
    await run("write_file", path="p.html", content="<!DOCTYPE html>")
    assert (await run("write_file", path="p.html", content="<p>fim", append=True))["bytes"] == 21
    assert (await run("read_file", path="p.html"))["text"] == "<!DOCTYPE html><p>fim"
    assert (await run("write_file", path="p.html", content="novo"))["bytes"] == 4  # replaces
    room = "x" * 999_990  # with what is there, over the 1 MB quota
    assert "cheia" in (await run("write_file", path="p.html", content=room, append=True))["error"]
    folder = workspace.area_dir(ctx.settings, ctx.user_id, ctx.workspace())
    (folder / "p.html").unlink()

    (folder / "img.png").write_bytes(b"\x89PNG")
    (folder / ".escondido").write_text("x")
    assert workspace.read_file(folder, "img.png")["binary"] is True
    assert [f["path"] for f in workspace.list_files(folder)] == ["img.png", "site/index.html"]
    assert workspace.save_bytes(folder, "capturas/a.png", b"x") == "capturas/a.png"
    assert workspace.file_path(folder, "capturas/a.png").read_bytes() == b"x"
    with pytest.raises(workspace.WorkspaceError):
        workspace.file_path(folder, "nada")
    assert workspace.zip_folder(folder)[:2] == b"PK"
    assert workspace.list_files(folder, "nada") == []
    assert workspace.used_bytes(ctx.settings, uuid.uuid4()) == 0
    with pytest.raises(workspace.WorkspaceError):
        workspace.area_dir(ctx.settings, ctx.user_id, "../fora")
    workspace.remove_area(ctx.settings, ctx.user_id, ctx.workspace())
    assert not folder.exists()
    # a project's chats share a folder; an agent has its own
    assert (
        ToolContext(ctx.settings, ctx.user_id, None, area="projects/x").workspace() == "projects/x"
    )


def test_html_text():
    title, text = web.html_text(
        "<html><head><title> Banco </title><style>p{}</style></head>"
        "<body><nav>menu</nav><script>x()</script><p>Olá</p><p>mundo</p></body></html>"
    )
    assert title == "Banco"
    assert "x()" not in text and "Olá" in text and "mundo" in text


async def test_only_public_addresses(monkeypatch):
    for bad in ["ftp://x.com", "http://localhost/a", "http://srv.local/", "file:///etc/passwd"]:
        with pytest.raises(web.WebError):
            await web.check_url(bad)

    async def resolve(self, host, port, *a, **k):
        ips = {
            "interno.bai.ao": "10.0.0.5",
            "metadata.cloud": "169.254.169.254",
            "ok.ao": "93.184.216.34",
        }
        if host not in ips:
            import socket

            raise socket.gaierror
        return [(2, 1, 6, "", (ips[host], port))]

    monkeypatch.setattr("asyncio.unix_events._UnixSelectorEventLoop.getaddrinfo", resolve)
    for host in ["interno.bai.ao", "metadata.cloud"]:
        with pytest.raises(web.WebError, match="não é público"):
            await web.check_url(f"https://{host}/")
    with pytest.raises(web.WebError, match="não encontrei"):
        await web.check_url("https://nada.ao/")
    await web.check_url("https://ok.ao/")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/ir":
            return httpx.Response(302, headers={"location": "/pagina"})
        if request.url.path == "/fora":
            return httpx.Response(302, headers={"location": "https://interno.bai.ao/"})
        if request.url.path == "/pdf":
            return httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"%PDF")
        if request.url.path == "/erro":
            return httpx.Response(404)
        if request.url.path == "/json":
            return httpx.Response(200, json={"a": 1})
        return httpx.Response(200, html="<title>T</title><p>texto</p>")

    t = httpx.MockTransport(handler)
    s = Settings(gemini_api_key=None, deepseek_api_key=None)
    page = await web.fetch(s, "https://ok.ao/ir", t)
    assert (page["url"], page["title"], page["text"]) == ("https://ok.ao/pagina", "T", "texto")
    assert (await web.fetch(s, "https://ok.ao/json", t))["text"] == '{"a":1}'
    with pytest.raises(web.WebError, match="não é público"):
        await web.fetch(s, "https://ok.ao/fora", t)  # a redirect into the bank's network
    with pytest.raises(web.WebError, match="não é uma página"):
        await web.fetch(s, "https://ok.ao/pdf", t)
    with pytest.raises(web.WebError, match="404"):
        await web.fetch(s, "https://ok.ao/erro", t)


async def test_web_tools(ctx, monkeypatch):
    assert "procurar" in (await web_tools.web_search(ctx, {"query": ""}))["error"]
    assert "GEMINI" in (await web_tools.web_search(ctx, {"query": "x"}))["error"]
    keyed = ToolContext(
        ctx.settings.model_copy(update={"gemini_api_key": "k"}), ctx.user_id, ctx.chat_id
    )

    async def search(settings, query):
        return "resposta", [{"title": "t", "url": "u"}]

    monkeypatch.setattr("src.agents.providers.gemini.search", search)
    assert (await web_tools.web_search(keyed, {"query": "x"}))["answer"] == "resposta"
    assert "http" in (await web_tools.web_fetch(ctx, {"url": "ftp://a"}))["error"]

    async def fetch(settings, url):
        return {"url": url, "text": "ok"}

    monkeypatch.setattr(web, "fetch", fetch)
    assert (await web_tools.web_fetch(ctx, {"url": "https://a.ao"}))["text"] == "ok"


@pytest.mark.parametrize(
    ("command", "level"),
    [
        ("python script.py", "safe"),
        ("ls -la && cat a.txt | wc -l", "safe"),
        ("echo ok 2>&1", "safe"),
        ("", "block"),
        ("x" * 5000, "block"),
        (":(){ :|:& };:", "block"),
        ("sudo apt update", "block"),
        ("mkfs.ext4 /dev/sda1", "block"),
        ("dd if=/dev/zero of=/dev/sda", "block"),
        ("cat /dev/mem", "block"),
        ("shutdown -h now", "block"),
        ("docker run alpine", "block"),
        ("echo 1 > /proc/sys/kernel/x", "block"),
        ("rm -rf /", "block"),
        ("rm -rf ~", "block"),
        ("rm notas.txt", "ask"),
        ("mv a b", "ask"),
        ("chmod +x run.sh", "ask"),
        ("git push origin main", "ask"),
        ("pip install pandas", "ask"),
        ("curl https://x", "ask"),
        ("echo x > a.txt", "ask"),
        ("find . -name '*.tmp' -delete", "ask"),
        ("cd /work && python3 - <<'PY'\nif a > 1:\n    print(a)\nPY", "safe"),
        ('python3 -c "print(2 > 1)"', "safe"),
        ("which node deno 2>/dev/null || echo none", "safe"),
        ("cat > index.html <<'EOF'\n<h1>x</h1>\nEOF", "ask"),
        ('echo "x" > a.txt', "ask"),
        ('sh -c "sudo apt update"', "block"),
        ("python3 - <<'PY'\nimport os; os.system('sudo reboot')\nPY", "block"),
    ],
)
def test_command_classifier(command, level):
    assert sandbox.classify(command)[0] == level


def test_command_policy():
    tool = TOOLS["run_command"]
    assert decide(tool, {"command": "ls"}).level == "safe"
    assert decide(tool, {"command": "rm a"}).level == "ask"
    assert decide(tool, {"command": "sudo x"}).level == "block"


def test_the_box_is_closed(tmp_path):
    args = sandbox.docker_args(Settings(), tmp_path, "ls", "n")
    for flag in ["--network", "none", "--cap-drop", "ALL", "--read-only", "--pids-limit"]:
        assert flag in args
    assert f"{tmp_path}:/work:rw" in args


@pytest.mark.skipif(not sandbox.available(), reason="sem docker")
async def test_run_command_in_the_box(ctx):
    run = TOOLS["run_command"].run
    await TOOLS["write_file"].run(ctx, {"path": "a.txt", "content": "olá"})
    out = await run(ctx, {"command": "cat a.txt && ls / | head -1"})
    assert out["exit_code"] == 0 and out["stdout"].startswith("olá")
    assert "não corri" in (await run(ctx, {"command": "rm a.txt"}))["error"]  # needs the yes
    yes = ToolContext(ctx.settings, ctx.user_id, ctx.chat_id, confirmed=True)
    assert (await run(yes, {"command": "rm a.txt"}))["exit_code"] == 0
    no_net = await run(ctx, {"command": "wget -q -T 3 -O- http://1.1.1.1 || echo semrede"})
    assert "não corri" in no_net["error"]  # wget asks first
    net = await run(yes, {"command": "wget -q -T 3 -O- http://1.1.1.1 || echo semrede"})
    assert "semrede" in net["stdout"]
    slow = ToolContext(
        ctx.settings.model_copy(update={"sandbox_timeout_s": 1}), ctx.user_id, ctx.chat_id
    )
    assert (await run(slow, {"command": "sleep 5"}))["timed_out"] is True
    _args, label = await TOOLS["run_command"].prepare(ctx, {"command": "rm x"})
    assert label == "Correr «rm x» na caixa de areia"


async def test_run_command_without_docker(ctx, monkeypatch):
    monkeypatch.setattr(sandbox, "available", lambda: False)
    assert "docker" in (await TOOLS["run_command"].run(ctx, {"command": "ls"}))["error"]


async def test_plan_steps(ctx):
    plan = TOOLS["plan_steps"]
    assert (await plan.run(ctx, {"steps": ["ler", " ", "escrever"]}))["plan"] == ["ler", "escrever"]
    assert "passos" in (await plan.run(ctx, {"steps": []}))["error"]
    assert plan.label({"steps": ["a", "b"]}) == "Plano: a → b"


async def test_files_tool_labels():
    assert (
        next(t for t in file_tools.TOOLS if t.name == "write_file").label({"path": "a.md"})
        == "Escrevi a.md"
    )


def test_a_whole_page_is_not_too_big_for_write_file():
    from src.agents.policy import decide

    page = {"path": "index.html", "content": "x" * 34_000}  # a real page DeepSeek wrote
    assert decide(TOOLS["write_file"], page).level == "safe"
    huge = decide(TOOLS["write_file"], {"path": "a", "content": "x" * 1_000_001})
    assert huge.level == "block" and "1 000 000" in huge.reason
    assert decide(TOOLS["read_file"], {"path": "x" * 20_001}).level == "block"
