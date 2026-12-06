"""What may be given to a container (agents/sandbox.py) and which PC folders may be
authorized (identity/schemas.py): never more than one area, never where keys live."""

import pytest

from src.agents import sandbox
from src.core.config import Settings
from src.identity.schemas import unsafe_folder


def test_only_an_area_of_the_workspace_goes_into_a_container(tmp_path):
    s = Settings(workspace_dir=tmp_path / "ws")
    area = tmp_path / "ws" / "user-1" / "chat-1"
    area.mkdir(parents=True)
    assert sandbox.mountable(s, area) is None
    assert sandbox.mountable(s, area / "sub") is None
    for bad in [
        tmp_path / "ws",
        tmp_path / "ws" / "user-1",
        tmp_path,
        tmp_path / "ws" / ".." / "x",
    ]:
        assert "espaço de trabalho" in sandbox.mountable(s, bad), bad
    link = tmp_path / "ws" / "user-1" / "fuga"
    link.symlink_to(tmp_path)  # a link out of the workspace counts as where it leads
    assert sandbox.mountable(s, link) is not None


async def test_the_container_tools_refuse_it(tmp_path, monkeypatch):
    s = Settings(workspace_dir=tmp_path / "ws")
    monkeypatch.setattr(sandbox, "available", lambda: True)
    assert "espaço de trabalho" in (await sandbox.run(s, tmp_path, "ls"))["error"]
    assert "espaço de trabalho" in (await sandbox.run_engine(s, tmp_path, "claude", "x"))["error"]


@pytest.mark.parametrize(
    "folder",
    [
        "C:\\", "C:", "/", "C:\\Users\\ana", "C:\\Users\\ana\\", "/home/ana", "/Users/ana",
        "C:\\Windows", "c:\\program files (x86)", "/etc", "C:\\Users\\ana\\.ssh",
        "/home/ana/.aws/config", "C:\\Users\\ana\\AppData\\Roaming\\x", "/home/ana/.config/gcloud",
    ],
)  # fmt: skip
def test_pc_folders_never_wide_nor_keys(folder):
    assert unsafe_folder(folder), folder


def test_pc_work_folders_are_fine():
    for folder in ["C:\\Users\\ana\\Documents\\BAIO", "D:\\Dados", "/home/ana/projetos"]:
        assert unsafe_folder(folder) is None


async def test_settings_refuse_them(settings, client):
    from tests.conftest import signup

    auth = await signup(client)
    r = await client.patch(
        "/me/settings", headers=auth, json={"pc_folders": ["C:\\Users\\ana\\.ssh"]}
    )
    assert r.status_code == 422 and "chaves" in r.text
    r = await client.patch("/me/settings", headers=auth, json={"pc_folders": ["C:\\"]})
    assert r.status_code == 422 and "largo demais" in r.text
