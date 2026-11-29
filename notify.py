import os
import re
import requests
import pandas as pd

with open(".env", encoding="utf-8") as f:
    for line in f:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        os.environ.setdefault(name.strip(), value.strip().strip('"').strip("'"))

api_key = os.environ.get("DEEPSEEK_API_KEY")
webhook = os.environ.get("FEISHU_WEBHOOK")
if not api_key:
    raise SystemExit("没有读到 DEEPSEEK_API_KEY，请检查桌面上的 .env 文件。")
if not webhook:
    raise SystemExit("没有读到 FEISHU_WEBHOOK，请检查桌面上的 .env 文件。")

try:
    df = pd.read_excel("sales.xlsx")
except FileNotFoundError:
    raise SystemExit("没有找到 sales.xlsx，请先在桌面运行：python3 make_sales.py")

summary = df.groupby(["销售员", "日期"], as_index=False)["成交额"].sum()
summary.to_excel("sales_summary.xlsx", index=False)
region = df.groupby("地区", as_index=False)["成交额"].sum()

print("按销售员和日期汇总：")
print(summary)
print("按地区汇总：")
print(region)

table_text = (
    "按销售员和日期汇总：\n"
    + summary.to_string(index=False)
    + "\n\n按地区汇总：\n"
    + region.to_string(index=False)
)

url = "https://api.deepseek.com/chat/completions"
headers = {
    "Authorization": "Bearer " + api_key,
    "Content-Type": "application/json",
}
payload = {
    "model": "deepseek-flash",
    "messages": [
        {
            "role": "system",
            "content": "你是销售日报助理。根据汇总表写简短、具体的点评，不要编造表里没有的数字。",
        },
        {
            "role": "user",
            "content": "请根据下面这张销售汇总表，写一段中文日报点评，指出谁卖得好、哪个地区或日期表现如何，不超过 200 字。\n\n"
            + table_text,
        },
    ],
    "thinking": {"type": "disabled"},
    "stream": False,
}

response = requests.post(url, headers=headers, json=payload, timeout=60)
response.raise_for_status()
comment = response.json()["choices"][0]["message"]["content"]
print("日报点评：")
print(comment)

allowed = set()
allowed.update(int(v) for v in df["成交额"].tolist())
allowed.add(int(df["成交额"].sum()))
allowed.update(int(v) for v in df.groupby("销售员")["成交额"].sum().tolist())
allowed.update(int(v) for v in df.groupby("地区")["成交额"].sum().tolist())
allowed.update(int(v) for v in df.groupby("日期")["成交额"].sum().tolist())
allowed.update(int(v) for v in summary["成交额"].tolist())

date_parts = set()
for value in df["日期"].astype(str):
    date_parts.update(int(n) for n in re.findall(r"\d+", value))

comment_amounts = []
for n in re.findall(r"\d+", comment):
    amount = int(n)
    if amount >= 100 and amount not in date_parts:
        comment_amounts.append(amount)

bad = [n for n in comment_amounts if n not in allowed]
if bad:
    print("数字核对未通过，这些数字在表里对不上：", bad)
    print("先不推送到飞书。请对照上面的汇总表检查点评。")
    raise SystemExit(0)

text = "日报点评：\n" + comment
feishu_payload = {
    "msg_type": "text",
    "content": {"text": text},
}
feishu_response = requests.post(webhook, json=feishu_payload, timeout=60)
feishu_response.raise_for_status()
data = feishu_response.json()
print("飞书返回：")
print(data)
if data.get("code") == 0 or data.get("StatusCode") == 0:
    print("日报已推送到飞书，请到练习群里查看。")
else:
    print("推送可能没有成功，请把上面的返回内容发给我。不要附带 webhook 地址，也不要附带密钥。")