"""CLI entry points. External model access is opt-in per invocation."""

import argparse
import json
from pathlib import Path

from .agent import Investigation
from .demo import example
from .records import MAX_BYTES, DataError
from .report import markdown


def _read(path: Path):
    if path.stat().st_size > MAX_BYTES:
        raise DataError("每个文件最大 4 MiB")
    return path.read_text(encoding="utf-8-sig")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="slicepilot", description="配对评测回归诊断")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="启动本地工作台")
    serve.add_argument("--port", type=int, default=8765)
    demo = sub.add_parser("demo", help="运行合成示例")
    compare = sub.add_parser("compare", help="对齐两次评测的逐样本分数")
    compare.add_argument("baseline", type=Path)
    compare.add_argument("candidate", type=Path)
    for p in (compare, demo):
        p.add_argument("--mode", choices=["offline", "model"], default="offline")
        p.add_argument("--format", choices=["md", "json"], default="md")
        p.add_argument("--review", choices=["acknowledge", "investigate"])
        p.add_argument("--output", type=Path, help="写入新文件，已有文件不会被覆盖")
    args = parser.parse_args(argv)
    if args.command == "serve":
        import uvicorn

        uvicorn.run("slicepilot.web:app", host="127.0.0.1", port=args.port, access_log=False)
        return
    try:
        pair = (
            example() if args.command == "demo" else (_read(args.baseline), _read(args.candidate))
        )
        run = Investigation(*pair, mode=args.mode)
        result = run.review(args.review) if args.review else run.snapshot()
        content = (
            markdown(result)
            if args.format == "md"
            else json.dumps(result, ensure_ascii=False, indent=2)
        )
        if args.output:
            with args.output.open("x", encoding="utf-8") as output:
                output.write(content)
        else:
            print(content)
    except (OSError, UnicodeError, DataError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
