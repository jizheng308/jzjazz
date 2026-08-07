# jzjazz · GeoTIFF 影像浏览器

打开 GeoTIFF / TIFF，读取地理信息头文件（CRS、仿射变换、范围、波段与标签），并在浏览器中平移、缩放浏览影像。

## 功能

- 打开本地 `.tif` / `.tiff` / `.geotiff` 文件（也可拖放）
- 解析并展示地理信息头文件：
  - 坐标系 CRS（EPSG / WKT / PROJ）
  - 仿射变换 Affine Transform
  - 空间范围 Bounds（含 WGS84）
  - 波段统计、TIFF 标签、分块与驱动信息
- 影像浏览：滚轮缩放、拖拽平移、适应窗口、1:1
- 鼠标位置显示像素坐标与地理坐标
- 多波段切换（RGB / 单波段）
- 一键加载内置示例影像

## 快速开始

```bash
python3 -m pip install -r requirements.txt
python3 samples/generate_sample.py   # 可选：生成示例影像
bash run.sh
```

浏览器打开 [http://127.0.0.1:8000](http://127.0.0.1:8000)

## 技术栈

- 后端：FastAPI + Rasterio（GDAL）
- 前端：原生 HTML / CSS / Canvas
- 预览：服务端百分位拉伸后输出 PNG，浏览器 Canvas 交互浏览

## 项目结构

```
backend/           # API 与 GeoTIFF 读取
frontend/          # 浏览器界面
samples/           # 示例影像生成脚本
uploads/           # 运行时上传缓存（自动创建）
run.sh             # 启动脚本
requirements.txt
```

## API 摘要

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/open` | 上传并打开 GeoTIFF |
| GET  | `/api/sample` | 打开示例影像 |
| GET  | `/api/{id}/metadata` | 地理信息头文件 |
| GET  | `/api/{id}/preview` | PNG 预览 |
| GET  | `/api/{id}/geo?col=&row=` | 像素转地理坐标 |
