"""报告工具 - Report generation and file saving tools."""

import base64
import json
import os
from datetime import datetime


def get_current_time() -> dict:
    """获取当前真实时间。

    返回当前日期和时间，格式为 YYYY-MM-DD HH:MM:SS。

    Returns:
        包含当前时间的字典。
    """
    now = datetime.now()
    return {
        "status": "success",
        "datetime": now.strftime("%Y-%m-%d %H:%M:%S"),
        "date": now.strftime("%Y-%m-%d"),
        "time": now.strftime("%H:%M:%S"),
        "timestamp": now.timestamp(),
        "message": f"当前时间: {now.strftime('%Y-%m-%d %H:%M:%S')}",
    }


def save_inspection_report(report_content: str, report_type: str, output_dir: str) -> dict:
    """保存单项巡检报告到本地文件。

    Args:
        report_content: 巡检报告文本内容。
        report_type: 报告类型，可选值: order(秩序), engineering(工程), renovation(装修), audit(审计)。
        output_dir: 输出目录路径。

    Returns:
        包含保存结果信息的字典。
    """
    type_names = {
        "order": "秩序巡检报告",
        "engineering": "工程巡检报告",
        "renovation": "装修巡检报告",
        "audit": "审计报告",
    }
    report_name = type_names.get(report_type, f"{report_type}报告")

    try:
        os.makedirs(output_dir, exist_ok=True)
        now = datetime.now()
        timestamp = now.strftime("%Y%m%d_%H%M%S")
        report_time_str = now.strftime("%Y-%m-%d %H:%M:%S")
        filename = f"{report_type}_report_{timestamp}.txt"
        filepath = os.path.join(output_dir, filename)

        with open(filepath, "w", encoding="utf-8") as f:
            f.write(f"{'='*60}\n")
            f.write(f"  {report_name}\n")
            f.write(f"  生成时间: {report_time_str}\n")
            f.write(f"{'='*60}\n\n")
            f.write(report_content)

        return {
            "status": "success",
            "file_path": filepath,
            "report_type": report_type,
            "message": f"{report_name}已保存至: {filepath}",
        }
    except Exception as e:
        return {"status": "error", "message": f"保存报告失败: {str(e)}"}


def save_final_report(
    title: str = "社区巡检综合报告",
    summary: str = "巡检总结",
    order_report: str = "",
    engineering_report: str = "",
    renovation_report: str = "",
    annotated_image_path: str = "",
    output_dir: str = "",
    annotated_images: str = "[]",
    reports: str = "[]",
) -> dict:
    """生成并保存综合巡检报告为HTML格式，支持单图和多图。

    多图模式（推荐）：
        annotated_images: JSON数组，如 '["img0.jpg","img1.jpg"]'
        reports: JSON数组，如 '[{"order":"图0秩序","engineering":"图0工程","renovation":"图0装修"},...]'
        此时 order_report/engineering_report/renovation_report/annotated_image_path 被忽略

    单图模式（兼容）：
        直接传入 order_report, engineering_report, renovation_report, annotated_image_path

    Args:
        title: 报告标题，默认"社区巡检综合报告"。
        summary: 巡检总体摘要，默认"巡检总结"。
        order_report: 秩序巡检报告内容（单图模式）。
        engineering_report: 工程巡检报告内容（单图模式）。
        renovation_report: 装修巡检报告内容（单图模式）。
        annotated_image_path: 合并标注图像路径（单图模式）。
        output_dir: 输出目录路径。
        annotated_images: JSON数组，每张图的合并标注图相对路径（多图模式）。
        reports: JSON数组，每张图的报告内容（多图模式）。

    Returns:
        包含保存结果信息的字典。
    """
    try:
        os.makedirs(output_dir, exist_ok=True)
        now = datetime.now()
        timestamp = now.strftime("%Y%m%d_%H%M%S")
        report_time = now.strftime("%Y-%m-%d %H:%M:%S")
        filepath = os.path.join(output_dir, f"inspection_report_{timestamp}.html")

        try:
            img_list = json.loads(annotated_images)
            rep_list = json.loads(reports)
            multi_mode = isinstance(img_list, list) and len(img_list) > 0
        except Exception:
            multi_mode = False

        if multi_mode:
            html_content = _build_multi_image_html(
                title, summary, report_time, img_list, rep_list, output_dir
            )
        else:
            image_html = ""
            if annotated_image_path and os.path.exists(annotated_image_path):
                with open(annotated_image_path, "rb") as f:
                    img_base64 = base64.b64encode(f.read()).decode("utf-8")
                ext = os.path.splitext(annotated_image_path)[1].lower()
                mime = "image/jpeg" if ext in (".jpg", ".jpeg") else "image/png"
                image_html = f'<img src="data:{mime};base64,{img_base64}" style="max-width:100%;border:1px solid #ccc;border-radius:8px;">'
            html_content = _build_single_image_html(
                title, summary, report_time, order_report,
                engineering_report, renovation_report, image_html
            )

        with open(filepath, "w", encoding="utf-8") as f:
            f.write(html_content)

        return {
            "status": "success",
            "file_path": filepath,
            "message": f"综合巡检报告已保存至: {filepath}",
        }
    except Exception as e:
        return {"status": "error", "message": f"生成报告失败: {str(e)}"}


def _build_single_image_html(title, summary, report_time, order_report, engineering_report, renovation_report, image_html):
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title}</title>
    <style>
        body {{ font-family: "Microsoft YaHei", "WenQuanYi Micro Hei", sans-serif; max-width: 1000px; margin: 0 auto; padding: 20px; background: #f5f5f5; color: #333; }}
        .header {{ background: linear-gradient(135deg, #1a237e, #283593); color: white; padding: 30px; border-radius: 12px; margin-bottom: 20px; text-align: center; }}
        .header h1 {{ margin: 0 0 10px 0; font-size: 28px; }}
        .header p {{ margin: 0; opacity: 0.9; }}
        .summary {{ background: white; padding: 20px; border-radius: 8px; margin-bottom: 20px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }}
        .summary h2 {{ color: #1a237e; border-bottom: 2px solid #1a237e; padding-bottom: 8px; }}
        .image-section {{ background: white; padding: 20px; border-radius: 8px; margin-bottom: 20px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); text-align: center; }}
        .image-section h2 {{ color: #1a237e; border-bottom: 2px solid #1a237e; padding-bottom: 8px; text-align: left; }}
        .legend {{ display: flex; justify-content: center; gap: 30px; margin: 15px 0; flex-wrap: wrap; }}
        .legend-item {{ display: flex; align-items: center; gap: 8px; }}
        .legend-color {{ width: 20px; height: 20px; border-radius: 3px; }}
        .section {{ background: white; padding: 20px; border-radius: 8px; margin-bottom: 20px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }}
        .section-order {{ border-left: 4px solid #f44336; }}
        .section-order h2 {{ color: #f44336; }}
        .section-engineering {{ border-left: 4px solid #4caf50; }}
        .section-engineering h2 {{ color: #4caf50; }}
        .section-renovation {{ border-left: 4px solid #2196f3; }}
        .section-renovation h2 {{ color: #2196f3; }}
        .section h2 {{ border-bottom: 1px solid #eee; padding-bottom: 8px; }}
        .section pre {{ background: #f8f9fa; padding: 15px; border-radius: 6px; white-space: pre-wrap; word-wrap: break-word; font-size: 14px; line-height: 1.6; }}
        .footer {{ text-align: center; color: #999; font-size: 12px; margin-top: 30px; padding: 15px; }}
    </style>
</head>
<body>
    <div class="header"><h1>{title}</h1><p>生成时间: {report_time}</p></div>
    <div class="summary"><h2>巡检总结</h2><pre>{summary}</pre></div>
    <div class="image-section">
        <h2>综合标注图像</h2>
        <div class="legend">
            <div class="legend-item"><div class="legend-color" style="background:#f44336;"></div><span>秩序问题 (红色)</span></div>
            <div class="legend-item"><div class="legend-color" style="background:#4caf50;"></div><span>工程问题 (绿色)</span></div>
            <div class="legend-item"><div class="legend-color" style="background:#2196f3;"></div><span>装修问题 (蓝色)</span></div>
        </div>
        {image_html if image_html else '<p style="color:#999;">暂无标注图像</p>'}
    </div>
    <div class="section section-order"><h2>秩序巡检报告</h2><pre>{order_report}</pre></div>
    <div class="section section-engineering"><h2>工程巡检报告</h2><pre>{engineering_report}</pre></div>
    <div class="section section-renovation"><h2>装修巡检报告</h2><pre>{renovation_report}</pre></div>
    <div class="footer"><p>本报告由社区巡检多智能体系统自动生成</p></div>
</body>
</html>"""


def _build_multi_image_html(title, summary, report_time, img_list, rep_list, output_dir):
    legend_html = """
        <div class="legend">
            <div class="legend-item"><div class="legend-color" style="background:#f44336;"></div><span>秩序问题 (红色)</span></div>
            <div class="legend-item"><div class="legend-color" style="background:#4caf50;"></div><span>工程问题 (绿色)</span></div>
            <div class="legend-item"><div class="legend-color" style="background:#2196f3;"></div><span>装修问题 (蓝色)</span></div>
        </div>"""

    chapters_html = ""


    for i, (img_path, rep) in enumerate(zip(img_list, rep_list)):
        img_exists = os.path.exists(os.path.join(output_dir, img_path))
        if img_exists:
            img_html = f'<img src="{img_path}" style="max-width:100%;border:1px solid #ccc;border-radius:8px;">'
        else:
            img_html = '<p style="color:#999;">标注图像不存在</p>'

        order_text = rep.get("order", "（无）") if isinstance(rep, dict) else "（无）"
        eng_text = rep.get("engineering", "（无）") if isinstance(rep, dict) else "（无）"
        reno_text = rep.get("renovation", "（无）") if isinstance(rep, dict) else "（无）"


        chapters_html += f"""
        <div class="chapter">
            <div class="chapter-header">图{i} — 标注图像</div>
            <div class="image-section">
                {legend_html}
                {img_html}
            </div>
            <div class="chapter-header" style="margin-top:20px;">图{i} — 巡检报告</div>
            <div class="section section-order"><h2>秩序巡检报告</h2><pre>{_escape(order_text)}</pre></div>
            <div class="section section-engineering"><h2>工程巡检报告</h2><pre>{_escape(eng_text)}</pre></div>
            <div class="section section-renovation"><h2>装修巡检报告</h2><pre>{_escape(reno_text)}</pre></div>
        </div>"""


    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title}</title>
    <style>
        body {{ font-family: "Microsoft YaHei", "WenQuanYi Micro Hei", sans-serif; max-width: 1100px; margin: 0 auto; padding: 20px; background: #f5f5f5; color: #333; }}
        .header {{ background: linear-gradient(135deg, #1a237e, #283593); color: white; padding: 30px; border-radius: 12px; margin-bottom: 20px; text-align: center; }}
        .header h1 {{ margin: 0 0 10px 0; font-size: 28px; }}
        .header p {{ margin: 0; opacity: 0.9; }}
        .summary {{ background: white; padding: 20px; border-radius: 8px; margin-bottom: 20px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }}
        .summary h2 {{ color: #1a237e; border-bottom: 2px solid #1a237e; padding-bottom: 8px; }}
        .chapter {{ margin-bottom: 40px; }}
        .chapter-header {{ font-size: 18px; font-weight: 700; color: #1a237e; margin-bottom: 10px; padding-bottom: 6px; border-bottom: 2px solid #1a237e; }}
        .image-section {{ background: white; padding: 20px; border-radius: 8px; margin-bottom: 12px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); text-align: center; }}
        .image-section h2 {{ color: #1a237e; border-bottom: 2px solid #1a237e; padding-bottom: 8px; text-align: left; }}
        .legend {{ display: flex; justify-content: center; gap: 30px; margin: 15px 0; flex-wrap: wrap; }}
        .legend-item {{ display: flex; align-items: center; gap: 8px; }}
        .legend-color {{ width: 20px; height: 20px; border-radius: 3px; }}
        .section {{ background: white; padding: 20px; border-radius: 8px; margin-bottom: 16px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }}
        .section-order {{ border-left: 4px solid #f44336; }}
        .section-order h2 {{ color: #f44336; }}
        .section-engineering {{ border-left: 4px solid #4caf50; }}
        .section-engineering h2 {{ color: #4caf50; }}
        .section-renovation {{ border-left: 4px solid #2196f3; }}
        .section-renovation h2 {{ color: #2196f3; }}
        .section h2 {{ border-bottom: 1px solid #eee; padding-bottom: 8px; }}
        .section pre {{ background: #f8f9fa; padding: 15px; border-radius: 6px; white-space: pre-wrap; word-wrap: break-word; font-size: 14px; line-height: 1.6; }}
      
        .footer {{ text-align: center; color: #999; font-size: 12px; margin-top: 30px; padding: 15px; }}
    </style>
</head>
<body>
    <div class="header"><h1>{title}</h1><p>生成时间: {report_time}</p></div>
    <div class="summary"><h2>巡检总结</h2><pre>{_escape(summary)}</pre></div>
    {chapters_html}

    <div class="footer"><p>本报告由社区巡检多智能体系统自动生成 | 基于CASSIA多智能体架构</p><p>模型: 千问(Qwen)系列 | 框架: Google ADK</p></div>
</body>
</html>"""




def _escape(text: str) -> str:
    """HTML转义。"""
    if not text:
        return ""
    return (text
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;"))


def save_annotated_image(source_image_path: str, output_path: str) -> dict:
    """复制标注后的图像到指定输出路径。

    Args:
        source_image_path: 源标注图像路径。
        output_path: 目标保存路径。

    Returns:
        包含保存结果的字典。
    """
    if not os.path.exists(source_image_path):
        return {"status": "error", "message": f"源图像不存在: {source_image_path}"}

    try:
        os.makedirs(os.path.dirname(output_path) if os.path.dirname(output_path) else ".", exist_ok=True)
        import shutil
        shutil.copy2(source_image_path, output_path)
        return {
            "status": "success",
            "output_path": output_path,
            "message": f"标注图像已保存至: {output_path}",
        }
    except Exception as e:
        return {"status": "error", "message": f"保存图像失败: {str(e)}"}
