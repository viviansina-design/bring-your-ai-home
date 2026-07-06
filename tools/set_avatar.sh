#!/bin/bash
# 用法: ./set_avatar.sh <图片路径>
# 把图片设置为 AI 伙伴的头像 + App图标（自动裁方形、生成各尺寸）
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$1"
[ -f "$SRC" ] || { echo "找不到图片: $SRC"; exit 1; }
[ -f "$ROOT/voice/.venv/bin/activate" ] && source "$ROOT/voice/.venv/bin/activate"
ROOT="$ROOT" python3 - "$SRC" <<'EOF'
import os
import sys
from PIL import Image, ImageDraw, ImageOps

root = os.environ["ROOT"]
src = Image.open(sys.argv[1]).convert("RGB")
src = ImageOps.exif_transpose(src)
# 居中裁成正方形（人脸一般居中偏上，稍微往上取）
w, h = src.size
side = min(w, h)
top = max(0, int((h - side) * 0.3))
left = (w - side) // 2
sq = src.crop((left, top, left + side, top + side))

# 头像（聊天界面用，圆形由CSS处理）
os.makedirs(os.path.join(root, "data"), exist_ok=True)
sq.resize((256, 256), Image.LANCZOS).save(os.path.join(root, "data", "avatar.png"))

# App 图标：加一点边框
for size in (192, 512):
    icon = sq.resize((size, size), Image.LANCZOS)
    d = ImageDraw.Draw(icon)
    bw = max(4, size // 24)
    for i in range(bw):
        d.rectangle([i, i, size - 1 - i, size - 1 - i], outline="#7f0909")
    icon.save(os.path.join(root, "app", "static", f"icon-{size}.png"))
print("头像和图标已更新")
EOF
echo "完成！手机上需要删掉旧的主屏幕图标重新添加，图标才会换新。"
