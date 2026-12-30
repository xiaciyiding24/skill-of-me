# 图像相似度方法

## 1. 感知哈希（pHash / dHash / aHash）

### pHash（DCT-based）
1. 缩小到 32x32 灰度
2. 计算 DCT（离散余弦变换）
3. 取左上 8x8 DCT 系数（除 DC）
4. 计算中位数，大于中位数记 1，否则 0
5. 得到 64 位二进制指纹

### dHash（差异哈希）
1. 缩小到 9x8 灰度
2. 相邻像素比较，左 > 右记 1，否则 0
3. 得到 64 位二进制指纹
4. 速度最快

### aHash（均值哈希）
1. 缩小到 8x8 灰度
2. 计算平均值
3. 大于平均记 1，否则 0
4. 速度最快但精度最低

### 距离度量
- **汉明距离**（Hamming Distance）：不同位数
- 0-5：几乎相同
- 6-10：相似
- 11-15：可能相似
- > 15：不同

## 2. 颜色直方图

- RGB/HSV 空间分 bin（如 8x8x8 = 512 bins）
- 比较 Bhattacharyya 距离或余弦相似度
- 对颜色敏感，对结构不敏感

## 3. 结构相似度（SSIM）

- 亮度、对比度、结构三要素
- 取值范围 [-1, 1]，越接近 1 越相似
- 常用于图像质量评估

## 4. 特征点匹配（SIFT/ORB/AKAZE）

- 检测关键点
- 提取局部描述子
- 匹配并计算内点率
- 适用于旋转/缩放/视角变化

## 5. 深度学习嵌入

- **CLIP Image Embedding**：语义级相似
- **DINOv2 / ResNet**：视觉特征
- **ArcFace**：人脸
- **pHash + Embedding** 组合最稳健

## 6. 反向图像搜索（Reverse Image Search）

### 工具
- **Google Lens**：最强，免费
- **TinEye**：老牌，专注图像版权追踪
- **百度识图**：中文场景
- **Yandex Images**：俄/欧洲场景
- **Bing Visual Search**：微软

### API
- Google Cloud Vision API（含 Safe Search + Web Detection）
- 百度图像搜索 API
- TinEye API（商业）

## 7. 实际工作流

### 第一层：粗筛（pHash）
- 缩小到 32x32
- 计算 pHash
- 汉明距离 < 10 视为候选

### 第二层：细筛（CLIP Embedding）
- 提取 512/768 维向量
- 余弦相似度 > 0.85 视为命中

### 第三层：人工确认
- 可视化对比
- 来源 URL 核对

## 8. 实现示例

```python
from PIL import Image
import imagehash

def phash_compare(img1_path, img2_path):
    img1 = Image.open(img1_path)
    img2 = Image.open(img2_path)
    h1 = imagehash.phash(img1)
    h2 = imagehash.phash(img2)
    return h1 - h2  # 汉明距离

def dhash_compare(img1_path, img2_path):
    img1 = Image.open(img1_path)
    img2 = Image.open(img2_path)
    h1 = imagehash.dhash(img1)
    h2 = imagehash.dhash(img2)
    return h1 - h2
```

## 9. 局限

- **pHash**：对旋转/裁剪/色彩调整敏感度有限
- **特征点**：纯色/低纹理图失效
- **深度学习**：需要 GPU + 训练数据
- **反向搜索**：依赖搜索引擎索引

## 10. 字体识别（OCR + 字形匹配）

### OCR
- **Tesseract**（开源）
- **PaddleOCR**（百度开源）
- **EasyOCR**（开源多语言）
- **百度 OCR API**（商用）
- **腾讯云 OCR API**
- **Google Cloud Vision OCR**

### 字形特征
1. 提取字符轮廓（contour）
2. 计算 Hu 不变矩
3. 与预置字体库对比

### 商用字体识别工具
- **方正字体卫士**（方正官方）
- **WhatTheFont**（MyFonts）
- **Font Squirrel Matcherator**
- **FontSpring Matcherator**

## 11. 多模态检索

- **CLIP**：图像 ↔ 文本联合嵌入
- **BLIP**：图像描述生成
- **Grounding DINO**：物体定位
- **Detectron2**：通用物体检测

## 12. 推荐组合

| 场景 | 推荐方法 |
|------|----------|
| 快速查重 | dHash + 汉明距离 |
| 版权追溯 | Google Lens / TinEye |
| 字体识别 | OCR + WhatTheFont |
| Logo 识别 | pHash + 商标库比对 |
| 内容相似度 | CLIP Embedding + 余弦 |
| 整体检测 | 多方法融合 |