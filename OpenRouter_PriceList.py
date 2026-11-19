import os
import sys
from datetime import datetime
import requests

# OpenRouter 公開模型列表 API（無須 API Key 即可查詢）
API_URL = "https://openrouter.ai/api/v1/models"


def fetch_models_sorted_by_price() -> list[dict]:
    """抓取 OpenRouter 全量模型，並依 (廠商, 價格) 由低到高排序"""
    try:
        res = requests.get(API_URL, timeout=30)
        res.raise_for_status()
    except requests.RequestException as e:
        print(f"【錯誤】無法連線至 OpenRouter API：{e}")
        sys.exit(1)

    raw_models = res.json().get("data", [])
    parsed = []

    for model in raw_models:
        model_id = model.get("id", "")
        model_name = model.get("name") or model_id
        pricing = model.get("pricing", {})

        # 解析廠商名稱 (Provider)，例如 google/gemini-2.5-flash -> google
        provider = model_id.split("/", 1)[0] if "/" in model_id else "other"

        # 強制轉型防呆，避免非預期格式造成 NaN 或程式中斷
        try:
            prompt_price = float(pricing.get("prompt", 0))
            completion_price = float(pricing.get("completion", 0))
        except (ValueError, TypeError):
            prompt_price = 0.0
            completion_price = 0.0

        try:
            context_length = int(model.get("context_length") or 0)
        except (ValueError, TypeError):
            context_length = 0

        # 換算為每百萬 Token 美元單價
        input_per_m = prompt_price * 1_000_000
        output_per_m = completion_price * 1_000_000

        # 判斷是否為特殊負數／動態費率，以及完全免費模型
        is_negative = (prompt_price < 0 or completion_price < 0)
        is_free = (input_per_m == 0 and output_per_m == 0 and not is_negative)

        parsed.append({
            "id": model_id,
            "name": model_name,
            "provider": provider,
            "context_length": context_length,
            "input_per_m": input_per_m,
            "output_per_m": output_per_m,
            "is_free": is_free,
            "is_negative": is_negative,
        })

    # 排序規則：依廠商字母順序（移除別名前綴 ~ 以便同廠商集中）→ 正常費率優先 → Input 單價 → Output 單價 → 名稱
    parsed.sort(key=lambda m: (
        m["provider"].lstrip("~").lower(),
        m["is_negative"],
        m["input_per_m"],
        m["output_per_m"],
        m["name"].lower(),
    ))
    return parsed


def export_markdown(models: list[dict], output_path: str) -> None:
    """將依 (廠商, 價格) 排序後的模型清單匯出為 Markdown 檔案"""
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    free_count = sum(1 for m in models if m["is_free"])
    provider_count = len({m["provider"].lstrip("~").lower() for m in models})

    lines = [
        "# OpenRouter 模型清單 (依廠商與價格排序)",
        "",
        f"- **更新時間**：{now_str}",
        f"- **模型總數**：{len(models)} 款（涵蓋 {provider_count} 家廠商，含免費模型 {free_count} 款）",
        "- **排序規則**：廠商 (Provider) → 免費模型優先 → Input 單價 ($/M) → Output 單價 ($/M)",
        "",
        "| 序號 | 廠商 | 模型名稱 | 模型 ID | Context 視窗 | Input ($/M) | Output ($/M) | 類型 |",
        "| :---: | :--- | :--- | :--- | :---: | :---: | :---: | :---: |",
    ]

    for idx, m in enumerate(models, start=1):
        ctx = m["context_length"]
        ctx_str = f"{ctx // 1000}k" if ctx >= 1000 else str(ctx)

        if m["is_free"]:
            in_str, out_str, tag = "$0.0000", "$0.0000", "免費"
        elif m["is_negative"]:
            in_str, out_str, tag = "動態", "動態", "動態/特殊"
        else:
            in_str = f"${m['input_per_m']:.4f}"
            out_str = f"${m['output_per_m']:.4f}"
            tag = "計費"

        lines.append(
            f"| {idx} | `{m['provider']}` | {m['name']} | `{m['id']}` | {ctx_str} | {in_str} | {out_str} | {tag} |"
        )

    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def main() -> None:
    print("正在抓取 OpenRouter 模型清單...")
    models = fetch_models_sorted_by_price()
    print(f"抓取完成，共 {len(models)} 款模型。\n")

    # 終端機預覽前 15 筆排序結果
    print(f"{'廠商':<16} | {'模型 ID':<40} | {'Input($/M)':>10} | {'Output($/M)':>11}")
    print("-" * 86)
    for m in models[:15]:
        if m["is_negative"]:
            continue
        print(f"{m['provider']:<16} | {m['id']:<40} | ${m['input_per_m']:>9.4f} | ${m['output_per_m']:>10.4f}")

    # 輸出至與腳本相同目錄的 OpenRouter_GuardrailSync.md
    base_dir = os.path.dirname(os.path.abspath(__file__))
    out_file = os.path.join(base_dir, "OpenRouter_GuardrailSync.md")
    export_markdown(models, out_file)
    print(f"\n完整清單已匯出至：{out_file}")


if __name__ == "__main__":
    main()

