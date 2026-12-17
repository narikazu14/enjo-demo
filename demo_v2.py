# -*- coding: utf-8 -*-
"""
自律型SNS炎上予兆検知・対策提案Agent — Streamlit ダッシュボード (VS Code 実行用)
---------------------------------------------------------------------------------
VS Code ターミナルでの起動手順:
  1. pip install streamlit janome google-genai matplotlib pandas
  2. streamlit run app_streamlit.py
  ※GEMINI_API_KEY が未設定でも自動で [MOCK] モードで動作します。
"""

import json
import os
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

# --- オプションライブラリの安全読み込み ---
try:
    from janome.tokenizer import Tokenizer
    JANOME_AVAILABLE = True
    _tokenizer = Tokenizer()
except ImportError:
    JANOME_AVAILABLE = False
    _tokenizer = None

try:
    from google import genai
    GENAI_AVAILABLE = True
except ImportError:
    GENAI_AVAILABLE = False


# ============================================================
# 辞書・データ取得・判定ロジック
# ============================================================
NEGATIVE_DICT = {
    "最悪", "異物", "混入", "炎上", "危険", "不誠実", "謝罪",
    "雑", "高い", "値上げ", "二度と", "保健所", "ひどい", "不満",
    "問題", "やばい", "遅い", "欠陥", "クレーム", "返品",
}


def score_sentiment(text: str) -> tuple[bool, list[str]]:
    if _tokenizer:
        words = [token.base_form for token in _tokenizer.tokenize(text)]
        matched = sorted({w for w in words if w in NEGATIVE_DICT})
    else:
        matched = sorted({w for w in NEGATIVE_DICT if w in text})
    return (len(matched) > 0, matched)


def fetch_google_news_rss(query: str, max_items: int = 5) -> list[dict]:
    encoded = urllib.parse.quote(query)
    url = f"https://news.google.com/rss/search?q={encoded}&hl=ja&gl=JP&ceid=JP:ja"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    items = []
    try:
        with urllib.request.urlopen(req, timeout=8) as res:
            xml_data = res.read()
        root = ET.fromstring(xml_data)
        for item in root.findall("./channel/item")[:max_items]:
            title = item.findtext("title", "")
            pub_date = item.findtext("pubDate", "")
            items.append({"時刻": pub_date[:16], "テキスト": title})
    except Exception as e:
        st.warning(f"RSS取得をスキップしました（オフラインまたは接続制限）: {e}")
    return items


def load_simulated_stream() -> list[dict]:
    return [
        # Phase 1: 平常時
        {"window": "10:00", "text": "駅前カフェの新作ラテ、甘さ控えめでおいしい"},
        {"window": "10:00", "text": "朝の作業にぴったりでWi-Fiも安定している"},
        {"window": "10:00", "text": "店員さんの接客が丁寧で気分が良い"},
        {"window": "10:00", "text": "ちょっと混んでるけど席はなんとか確保"},
        # Phase 2: やや不満増（しきい値未満）
        {"window": "10:10", "text": "またコーヒー値上げ？少し高い気もする"},
        {"window": "10:10", "text": "カップが小さくなった気がする"},
        {"window": "10:10", "text": "限定サンドイッチは普通においしかった"},
        {"window": "10:10", "text": "提供スピードはいつも通りでスムーズ"},
        # Phase 3: 炎上スパイク（異常検知トリガー）
        {"window": "10:20", "text": "アイスコーヒーに異物混入していた。最悪すぎる"},
        {"window": "10:20", "text": "衛生管理どうなってるの？保健所に相談レベル"},
        {"window": "10:20", "text": "店員に言ったのに謝罪も対応も雑で炎上しそう"},
        {"window": "10:20", "text": "もう二度と行かない。不誠実で危険すぎる"},
    ]


def judge_with_agent(window: str, posts: list[str], neg_ratio: float, api_key: str) -> dict:
    prompt = f"""
あなたは企業のSNS炎上監視AI Agentです。
時刻 {window} の投稿群（ネガティブ率 {neg_ratio:.0%}）を分析し、
単なる愚痴か、炎上の予兆かを文脈から判断してください。

投稿データ:
{chr(10).join('- ' + p for p in posts)}

以下のJSON形式のみで返答してください:
{{
  "should_alert": true または false,
  "severity_score": 0〜100の整数,
  "category": "衛生・安全 / 接客 / 価格不満 / その他",
  "summary": "原因の1文要約",
  "recommended_action": "初動対応の具体案（2文以内）",
  "draft_statement": "SNS謝罪・状況説明ドラフト（100字程度）"
}}
"""
    if GENAI_AVAILABLE and api_key:
        try:
            client = genai.Client(api_key=api_key)
            response = client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=prompt,
                config={"response_mime_type": "application/json"},
            )
            data = json.loads(response.text)
            data["mode"] = "GEMINI_LIVE"
            return data
        except Exception as e:
            st.warning(f"Gemini API呼び出しに失敗したためMOCKに切り替えます: {e}")

    return {
        "mode": "MOCK_FALLBACK",
        "should_alert": True,
        "severity_score": 88,
        "category": "衛生・安全 / 接客",
        "summary": "異物混入の報告と、その後の不誠実な対応への怒りが短時間で急増している。",
        "recommended_action": "①該当店舗の事実確認と防犯カメラ・ロット調査を即時実施。②保健所相談の言及があるため広報・法務へエスカレーション。",
        "draft_statement": "このたび当店でご提供した商品に関し、お客様にご不快な思いをおかけしましたことを深くお詫び申し上げます。現在、事実関係の確認を進めております。判明次第、速やかにご報告いたします。",
    }


def notify_slack(webhook_url: str, message: str) -> bool:
    if not webhook_url:
        return False
    payload = json.dumps({"text": message}).encode("utf-8")
    req = urllib.request.Request(
        webhook_url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=8) as res:
        return res.status == 200


# ============================================================
# Streamlit 画面構築
# ============================================================
st.set_page_config(page_title="自律型SNS炎上予兆検知Agent", layout="wide")

st.title("自律型SNS炎上予兆検知・対策提案Agent")
st.caption("NLP定量異常検知 × LLM文脈推論のハイブリッド監視ダッシュボード（ゼミ発表用デモ）")

# サイドバー設定
with st.sidebar:
    st.header("監視設定")
    target_keyword = st.text_input("GoogleニュースRSS検索語", value="カフェ チェーン 値上げ")
    threshold_pct = st.slider("アラートしきい値（ネガティブ率 %）", 10, 90, 40, step=5)
    threshold = threshold_pct / 100.0
    use_rss = st.checkbox("GoogleニュースRSSの疎通確認を実行", value=True)
    st.divider()
    api_key = st.text_input(
        "Gemini APIキー（空欄ならMOCK動作）",
        value=os.environ.get("GEMINI_API_KEY", ""),
        type="password",
    )
    slack_url = st.text_input(
        "Slack Webhook URL（任意）",
        value=os.environ.get("SLACK_WEBHOOK_URL", ""),
        type="password",
    )
    st.caption(f"Janome形態素解析: {'有効' if JANOME_AVAILABLE else '未導入（簡易辞書）'}")
    st.caption(f"Gemini SDK: {'有効' if GENAI_AVAILABLE else '未導入（MOCK）'}")
    run_btn = st.button("▶ デモ監視を実行", type="primary", use_container_width=True)

if not run_btn:
    st.info("左のサイドバーから **「▶ デモ監視を実行」** を押すと、RSS疎通確認と疑似炎上データの自律監視が始まります。")
    st.stop()

# 1. GoogleニュースRSS疎通確認
if use_rss:
    with st.expander(f"リアルデータ疎通確認：GoogleニュースRSS（検索語: {target_keyword}）", expanded=False):
        rss_items = fetch_google_news_rss(target_keyword, max_items=5)
        if rss_items:
            rss_rows = []
            for item in rss_items:
                is_neg, words = score_sentiment(item["テキスト"])
                rss_rows.append({
                    "時刻": item["時刻"],
                    "判定": f"ネガ ({','.join(words)})" if is_neg else "平常",
                    "見出し": item["テキスト"],
                })
            st.dataframe(pd.DataFrame(rss_rows), use_container_width=True, hide_index=True)
        else:
            st.write("取得できませんでした（オフライン環境または検索結果なし）。")

# 2. 疑似SNSストリームの分析
stream = load_simulated_stream()
windows = sorted({row["window"] for row in stream})

timeline_rows = []
summary_rows = []
alerts = []

for w in windows:
    posts = [r["text"] for r in stream if r["window"] == w]
    neg_count = 0
    for p in posts:
        is_neg, words = score_sentiment(p)
        if is_neg:
            neg_count += 1
        timeline_rows.append({
            "時刻": w,
            "状態": "要注意/ネガ" if is_neg else "正常",
            "検知語": ", ".join(words) if words else "-",
            "投稿内容": p,
        })

    neg_ratio = neg_count / len(posts)
    triggered = neg_ratio >= threshold and len(posts) >= 3
    summary_rows.append({
        "時刻": w,
        "投稿数": len(posts),
        "ネガ件数": neg_count,
        "ネガ率(%)": round(neg_ratio * 100, 1),
        "判定": "異常検知（LLM起動）" if triggered else "平常（スルー）",
    })

    if triggered:
        result = judge_with_agent(w, posts, neg_ratio, api_key)
        if result.get("should_alert"):
            alerts.append({"window": w, "neg_ratio": neg_ratio, **result})
            if slack_url:
                msg = (
                    f"【緊急アラート】時刻 {w} | 危険度: {result['severity_score']}/100 ({result['category']})\n"
                    f"・原因要約: {result['summary']}\n"
                    f"・推奨初動: {result['recommended_action']}\n"
                    f"・声明文ドラフト: {result['draft_statement']}"
                )
                try:
                    if notify_slack(slack_url, msg):
                        st.toast(f"Slack通知を送信しました ({w})")
                except Exception as e:
                    st.warning(f"Slack通知失敗: {e}")

# 3. KPI サマリー
col1, col2, col3 = st.columns(3)
col1.metric("監視対象投稿数", f"{len(stream)} 件")
col2.metric("ピーク時ネガティブ率", f"{max(r['ネガ率(%)'] for r in summary_rows):.0f} %")
col3.metric("緊急アラート発報数", f"{len(alerts)} 件")

# 4. グラフ ＋ Agentの判断ログ
left, right = st.columns([1.15, 1])

with left:
    st.subheader("ネガティブ率の推移と異常検知")
    fig, ax = plt.subplots(figsize=(6, 3.2))
    times = [r["時刻"] for r in summary_rows]
    vals = [r["ネガ率(%)"] for r in summary_rows]
    ax.plot(times, vals, marker="o", linewidth=2.5, color="#0284C7", label="Negative Ratio")
    ax.axhline(threshold_pct, color="#D97706", linestyle="--", linewidth=1.8, label=f"Threshold ({threshold_pct}%)")
    ax.set_ylim(0, 105)
    ax.set_xlabel("Time Window")
    ax.set_ylabel("Negative Ratio (%)")
    ax.legend(loc="upper left")
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    st.pyplot(fig)

    st.subheader("フェーズ別の判断ログ")
    st.dataframe(pd.DataFrame(summary_rows), use_container_width=True, hide_index=True)

with right:
    st.subheader("AI Agent 緊急アラート・思考ログ")
    if not alerts:
        st.success("しきい値を超えた異常は検知されませんでした（APIコスト0円・通知なし）。")
    else:
        for a in alerts:
            st.error(
                f"**【緊急アラート】時刻 {a['window']} ｜ 危険度: {a['severity_score']}/100 ({a['category']})**\n\n"
                f"**原因要約:** {a['summary']}\n\n"
                f"**推奨初動:** {a['recommended_action']}\n\n"
                f"**声明文ドラフト:**\n> {a['draft_statement']}\n\n"
                f"*(推論モード: {a.get('mode', 'LIVE')})*"
            )

# 5. 投稿タイムライン
st.subheader("監視中の投稿タイムライン")
for row in timeline_rows:
    if row["状態"] == "正常":
        st.markdown(f"🟢 `{row['時刻']}` {row['投稿内容']}")
    else:
        st.markdown(f"🔴 `{row['時刻']}` **[{row['検知語']}]** {row['投稿内容']}")