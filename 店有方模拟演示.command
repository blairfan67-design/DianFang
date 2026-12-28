#!/bin/zsh
cd "${0:A:h}" || exit 1
umask 077
exec .venv/bin/python -B -m tools.demo_launch
