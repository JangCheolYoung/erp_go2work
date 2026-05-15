#!/usr/bin/env python3
"""erp.checkmal.com 자동 출퇴근 스크립트.

사용법:
  python auto_attend.py probe              # 로그인 폼 구조 분석
  python auto_attend.py login              # 즉시 로그인
  python auto_attend.py logout             # 즉시 로그아웃
  python auto_attend.py login  --jitter 540 # 0~540초 랜덤 대기 후 로그인 (cron용)
  python auto_attend.py logout --jitter 600 # 0~600초 랜덤 대기 후 로그아웃 (cron용)

cron 등록 예 (평일):
  50 7  * * 1-5 /usr/bin/python3 /opt/erp_go2work/auto_attend.py login  --jitter 540 >> /opt/erp_go2work/logs/login.log  2>&1
   0 16 * * 1-5 /usr/bin/python3 /opt/erp_go2work/auto_attend.py logout --jitter 600 >> /opt/erp_go2work/logs/logout.log 2>&1
"""
from __future__ import annotations

import argparse
import json
import logging
import random
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

from erp_client import ErpClient, ErpConfig

ROOT = Path(__file__).resolve().parent


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def sleep_jitter(seconds: int) -> None:
    if seconds <= 0:
        return
    wait = random.randint(0, seconds)
    logging.info("지터 대기: %d초 (최대 %d)", wait, seconds)
    time.sleep(wait)


def cmd_probe(_args: argparse.Namespace) -> int:
    cfg = ErpConfig.from_env()
    client = ErpClient(cfg)
    info = client.probe()
    # 비밀번호 값은 안 들어있지만 안전을 위해 inputs 값은 그대로 출력
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


def cmd_login(args: argparse.Namespace) -> int:
    sleep_jitter(args.jitter)
    cfg = ErpConfig.from_env()
    client = ErpClient(cfg)
    ok = client.login()
    logging.info("로그인 결과: %s", "성공" if ok else "실패")
    return 0 if ok else 1


def cmd_logout(args: argparse.Namespace) -> int:
    sleep_jitter(args.jitter)
    cfg = ErpConfig.from_env()
    client = ErpClient(cfg)
    # 로그아웃 전에 세션이 필요하므로 먼저 로그인
    if not client.login():
        logging.error("로그아웃 위한 로그인 실패")
        return 1
    ok = client.logout()
    logging.info("로그아웃 결과: %s", "성공" if ok else "실패")
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="ERP 자동 출퇴근")
    sub = p.add_subparsers(dest="command", required=True)

    sp = sub.add_parser("probe", help="로그인 폼 구조 분석")
    sp.set_defaults(func=cmd_probe)

    for name, func, default_jitter in (
        ("login", cmd_login, 0),
        ("logout", cmd_logout, 0),
    ):
        sp = sub.add_parser(name, help=f"{name} 실행")
        sp.add_argument(
            "--jitter",
            type=int,
            default=default_jitter,
            help="실행 전 최대 N초 랜덤 대기 (cron의 정해진 윈도우 내 분산용)",
        )
        sp.set_defaults(func=func)

    return p


def main(argv: list[str] | None = None) -> int:
    setup_logging()
    load_dotenv(ROOT / ".env")
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
