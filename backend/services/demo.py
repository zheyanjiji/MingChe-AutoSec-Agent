"""只将内置合成字段交给固定容器检查。"""

import io
import json
import subprocess
import zipfile

IMAGE = "python:3.12-alpine"
CHECK = """
import json,sys
fields=json.load(sys.stdin)
print(json.dumps({"T01":set(fields)<= {"display_name"}, "T02":"display_name" in fields}))
"""


def sample(version):
    """生成可重复打包的用户中心样例。"""
    if version == "multi":
        return multi_stack()
    fields = ["display_name", "internal_label"] if version == "v1" else ["display_name"]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for name, body in {
            "requirements.txt": "fastapi\n",
            "fields.json": json.dumps(fields),
            "profile.py": "# 按清单返回展示字段\ndef present(row, fields):\n    return {k: row[k] for k in fields}\n",
        }.items():
            z.writestr(zipfile.ZipInfo(name), body)
    return buffer.getvalue()


def multi_stack():
    """准备五组静态清单，刻意混合已记录和待复核的配套文件。"""
    files = {
        "api/pyproject.toml": '[project]\nrequires-python=">=3.12"\ndependencies=["fastapi"]',
        "api/uv.lock": "version = 1",
        "web/package.json": '{"dependencies":{"vue":"3"}}',
        "orders/pom.xml": "<project><properties><java.version>21</java.version></properties></project>",
        "gateway/go.mod": "module example.local/gateway\ngo 1.22",
        "worker/Cargo.toml": '[package]\nrust-version="1.80"',
        "worker/Cargo.lock": "version = 3",
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for path, body in files.items():
            archive.writestr(zipfile.ZipInfo(path), body)
    return buffer.getvalue()


def regression(data, seconds=30):
    """在断网容器中验证样例的两条字段约束。"""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        fixture = z.read("fields.json")
    cmd = [
        "docker",
        "run",
        "--rm",
        "--pull=never",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user=65534:65534",
        "--memory=64m",
        "--cpus=0.5",
        "--pids-limit=16",
        "-i",
        IMAGE,
        "python",
        "-I",
        "-c",
        CHECK,
    ]
    result = subprocess.run(
        cmd, input=fixture, capture_output=True, check=True, timeout=seconds
    )
    return json.loads(result.stdout)
