import os
import requests

with open(".env", encoding="utf-8") as f:
    for line in f:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        os.environ.setdefault(name.strip(), value.strip().strip('"').strip("'"))

webhook = os.environ.get("FEISHU_WEBHOOK")
if not webhook:
    raise SystemExit("没有读到 FEISHU_WEBHOOK，请检查桌面上的 .env 文件。")

payload = {
    "msg_type": "text",
    "content": {
        "text": "日报测试：发信已经通了。",
    },
}

response = requests.post(webhook, json=payload, timeout=60)
response.raise_for_status()
data = response.json()
print("飞书返回：")
print(data)
if data.get("code") == 0 or data.get("StatusCode") == 0:
    print("测试消息已发送，请到飞书练习群里查看。")
else:
    print("发送可能没有成功，请把上面的返回内容发给我。不要附带 webhook 地址，也不要附带密钥。")