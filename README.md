# PDF Text Editor

本地 PDF 文字层编辑器，用于在浏览器中点选 PDF 文本并修改内容。适合编辑带文本层的 PDF，例如成绩单、表格、证明类文档。

## 文件模型

项目采用三层文件管理：

| 层级 | 目录 | 用途 |
| --- | --- | --- |
| 原 PDF | `documents/original/` | 用户放入的源文件，系统只读取 |
| 工作 PDF | `outputs/working/` | 每次编辑后的当前工作副本，会被连续覆盖 |
| 最终 PDF | `outputs/final/` | 点击“导出最终 PDF”后生成的交付文件 |

默认加载 `1.pdf` 时，系统会优先查找 `documents/original/1.pdf`。第一次编辑会生成 `outputs/working/1.pdf`，后续继续编辑这个工作副本。导出最终文件时默认生成 `outputs/final/1_edited.pdf`，也可以在客户端里改成自定义文件名。

## 使用

首次安装依赖：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\bootstrap.ps1
```

启动客户端：

```powershell
.\启动PDF编辑器.cmd
```

浏览器地址：

```text
http://127.0.0.1:8768/pdf-editor
```

## 连续编辑体验

点击 PDF 中的文字后，右侧输入框会自动聚焦并选中文本。输入新内容后可以直接按 `Enter` 保存当前文本，按 `Tab` 保存并跳到下一个文本块。直接点击下一个文本块时，当前输入有变化会先保存。

## 开发

```powershell
python -m pytest -q
python -m ruff check src tests
python -m compileall src tests
```

## 目录

```text
documents/original/     原 PDF 放置目录
outputs/working/        当前编辑工作副本
outputs/final/          最终导出文件
scripts/                安装与启动脚本
src/pdf_text_editor/    后端服务、PDF 编辑服务和前端页面
tests/                  自动化测试
tmp/                    运行日志和临时文件
```
