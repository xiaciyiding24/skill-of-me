# 国际字体版权数据库要点

> 完整数据见 `data/fonts_db.json`。

## 主要国际字体厂商

| 厂商 | 典型字体 | 商用授权 |
|------|----------|----------|
| Monotype（蒙纳） | Helvetica, Arial, Times New Roman, Futura, Optima, Myriad | 商用付费 |
| Adobe Fonts | Source Han Sans/Serif, Adobe Garamond | CC 订阅内商用免费 |
| Google Fonts | Noto Sans CJK, Roboto, Open Sans | SIL OFL 1.1 免费商用 |
| Linotype | FF DIN, Sabon | 商用付费 |
| Berthold | Akzidenz-Grotesk | 商用付费 |
| Hoefler & Co. | Gotham, Hoefler Text | 商用付费 |
| Commercial Type | Atlas, Söhne | 商用付费 |

## 免费商用英文字体（推荐替代）

- **Inter**（SIL OFL）— UI/屏幕显示优秀
- **Roboto**（Apache 2.0）— Android 默认
- **Open Sans**（SIL OFL）
- **Source Sans/Serif/Code Pro**（SIL OFL）— Adobe 开源
- **Lato**（SIL OFL）
- **Nunito / Poppins**（SIL OFL）

## 多语种/中英混排

- Noto Sans CJK SC/TC/JP/KR（SIL OFL）— Google + Adobe
- Source Han Sans/Serif（SIL OFL）
- 思源黑体/思源宋体（中文名）

## 字体嵌入与网页版权

- `@font-face` 嵌入需确认协议
- WOFF2 嵌入通常免费（OFL/WOFF 协议）
- 自托管字体必须保留版权声明

## 移动 App 字体

- iOS 系统字体 SF Pro：可在 App 内商用
- Android Roboto：可在 App 内商用
- 自带字体文件 → 受协议约束

## 软件 EULA 中的字体条款

- Microsoft Office 自带字体（Calibri 等）：商用受限
- Adobe CC 自带字体：可在 CC 内商用
- 系统字体 vs 应用字体授权不同

## 关键风险

1. **Helvetica/Arial 是商业字体**，不可免费商用（除系统预装场景）
2. **Times New Roman** 在某些国家/地区已版权过期，但 Monotype 在多个司法区仍有版权
3. **Comic Sans MS** 等微软字体不可分发