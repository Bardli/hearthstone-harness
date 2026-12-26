#!/bin/sh
# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

set -eu
cd "$(dirname "$0")"
xcrun clang -O2 -Wall -fobjc-arc -framework Cocoa -framework CoreGraphics input.m -o native
xcrun clang -O2 -Wall -fobjc-arc -framework Cocoa -framework Carbon -framework QuartzCore overlay.m -o overlay
