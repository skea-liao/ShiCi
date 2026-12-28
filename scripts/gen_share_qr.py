#!/usr/bin/env python3
"""生成分享图右下角二维码矩阵（web/share-card.js 中的 SHARE_QR）。

分享图不依赖前端第三方库，二维码矩阵以常量形式内嵌在 web/share-card.js。
需要更换网址（例如域名备案通过后切换到正式域名）时：

    python3 scripts/gen_share_qr.py "https://laoliao.net.cn/app/"
    # 把输出的 SHARE_QR 常量替换掉 web/share-card.js 里的同名常量，再发版

依赖：pip install qrcode（仅生成时使用，运行时不需要）。
"""
from __future__ import annotations

import sys

DEFAULT_URL = "http://101.34.205.36:8100/app/"


def main() -> int:
    url = (sys.argv[1] if len(sys.argv) > 1 else DEFAULT_URL).strip()
    try:
        import qrcode
    except ImportError:
        print("需要先生成依赖：pip install qrcode", file=sys.stderr)
        return 1
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=0)
    qr.add_data(url)
    qr.make(fit=True)
    matrix = qr.get_matrix()
    n = len(matrix)
    assert n == len(matrix[0])
    print(f"// 二维码内容：{url}（{n}×{n}，ECC M；由 scripts/gen_share_qr.py 生成）")
    print("const SHARE_QR = [")
    for row in matrix:
        print("  '" + "".join("1" if c else "0" for c in row) + "',")
    print("];")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
