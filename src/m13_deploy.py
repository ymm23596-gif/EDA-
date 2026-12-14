"""生成位于工程目录内的 Ubuntu systemd 服务定义。"""

import argparse
import re
import secrets
from pathlib import PurePosixPath

from m13_runtime import LOCAL, SERVICES


def render(root, user, python):
    for path in (root, python):
        if (
            not re.fullmatch(r"/[a-zA-Z0-9_./-]+", path)
            or ".." in PurePosixPath(path).parts
        ):
            raise ValueError(
                "请填写服务器上的绝对路径，目录名使用英文数字、点、短横线和下划线"
            )
    if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,30}", user) or user == "root":
        raise ValueError("需要非 root 的服务用户")
    local = root + "/.eda-master/local/m13"
    run = f"{python} -B -X utf8 {root}/src/m13.py"
    env = f"""User={user}
WorkingDirectory={root}
UMask=0077
Environment=DISPLAY=:97
Environment=XAUTHORITY={local}/xauth
Environment=EDA_ROOT={root}
Environment=EDA_PYTHON={python}
Environment=OPENCLAW_STATE_DIR={local}/openclaw
Environment=OPENCLAW_CONFIG_PATH={local}/openclaw/openclaw.json
Environment=TMPDIR={local}/tmp
Environment=XDG_CONFIG_HOME={local}/config
Environment=XDG_CACHE_HOME={local}/cache
Environment=XDG_DATA_HOME={local}/data
Environment=PYTHONTWRITEBYTECODE=1
Environment=PATH=/usr/local/bin:/usr/bin:/bin
NoNewPrivileges=yes
ProtectSystem=strict
BindPaths={local}/tmp:/tmp
ReadWritePaths={local} {root}/.eda-master {root}/docs {root}/exports {root}/projects {root}/tests
"""
    commands = {
        "eda-client": f'/usr/bin/xvfb-run -n 97 -f {local}/xauth -s "-screen 0 1920x1080x24 -nolisten tcp" {run} client',
        "bridge": run + " bridge",
        "clawbot": "/usr/bin/env openclaw gateway run --bind loopback --auth token",
    }
    files = {}
    for name in SERVICES:
        order = "After=network-online.target"
        if name == "bridge":
            order += " eda-client.service clawbot.service\nWants=eda-client.service clawbot.service"
        if name == "clawbot":
            order += " eda-client.service"
        auth = "" if name == "eda-client" else f"EnvironmentFile={local}/service.env\n"
        files[name + ".service"] = f"""[Unit]
Description=EDA {name}
{order}
StartLimitIntervalSec=300
StartLimitBurst=4
OnFailure=eda-report@{name}.service

[Service]
Type=simple
{env}{auth}ExecStart={commands[name]}
Restart=on-failure
RestartSec=15
TimeoutStopSec=45
KillMode=control-group

[Install]
WantedBy=multi-user.target
"""
    files["eda-report@.service"] = f"""[Unit]
Description=EDA failure report %i

[Service]
Type=oneshot
{env}EnvironmentFile=-{local}/service.env
ExecStart={run} failure --unit %i
"""
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True)
    parser.add_argument("--user", required=True)
    parser.add_argument("--python", required=True)
    args = parser.parse_args()
    files = render(args.root, args.user, args.python)
    for name in ("units", "tmp", "openclaw", "config", "cache", "data"):
        (LOCAL / name).mkdir(mode=0o700, parents=True, exist_ok=True)
    (LOCAL / "xauth").touch(mode=0o600, exist_ok=True)
    for name, body in files.items():
        (LOCAL / "units" / name).write_text(body, encoding="utf8", newline="\n")
    auth = LOCAL / "service.env"
    if not auth.exists():
        with auth.open("x", encoding="utf8", newline="\n") as out:
            auth.chmod(0o600)
            out.write(
                "OPENCLAW_GATEWAY_TOKEN="
                + secrets.token_hex(32)
                + "\nEDA_ACCOUNT=\nEDA_SENDER=\n"
            )
    print("已生成本机服务文件。请按操作单配置微信身份与系统服务。")


if __name__ == "__main__":
    main()
