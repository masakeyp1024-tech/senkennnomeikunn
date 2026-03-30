"""
株式分析エンジン - ニュース検索・財務分析・株価予測・類似銘柄スクリーニング
"""
import yfinance as yf
import requests
import json
import re
from datetime import datetime, timedelta
from typing import Optional
import time
import random


def format_ticker(ticker: str) -> str:
    """銘柄コードをyfinance形式に変換"""
    ticker = ticker.strip().upper()
    # 日本株の場合（4桁または5桁数字）
    if re.match(r'^\d{4,5}$', ticker):
        return f"{ticker}.T"
    # すでに.Tがついている場合
    if ticker.endswith('.T') or ticker.endswith('.O'):
        return ticker
    return ticker


def get_stock_info(ticker: str) -> dict:
    """株式の基本情報・財務データを取得"""
    formatted = format_ticker(ticker)
    try:
        stock = yf.Ticker(formatted)
        info = stock.info
        
        # 財務諸表
        try:
            cashflow = stock.cashflow
            cf_data = {}
            if cashflow is not None and not cashflow.empty:
                latest = cashflow.iloc[:, 0]
                operating_cf = None
                investing_cf = None
                financing_cf = None
                
                for key in latest.index:
                    key_lower = str(key).lower()
                    if 'operating' in key_lower and 'cash' in key_lower:
                        operating_cf = float(latest[key]) if latest[key] is not None else None
                    elif 'investing' in key_lower and 'cash' in key_lower:
                        investing_cf = float(latest[key]) if latest[key] is not None else None
                    elif 'financing' in key_lower and 'cash' in key_lower:
                        financing_cf = float(latest[key]) if latest[key] is not None else None
                
                cf_data = {
                    "operating_cf": operating_cf,
                    "investing_cf": investing_cf,
                    "financing_cf": financing_cf,
                    "free_cf": (operating_cf + investing_cf) if (operating_cf and investing_cf) else None,
                    "net_cf": (operating_cf + (investing_cf or 0) + (financing_cf or 0)) 
                              if operating_cf else None
                }
        except Exception:
            cf_data = {}

        # 価格履歴（過去1年）
        hist = stock.history(period="1y")
        price_history = []
        if not hist.empty:
            monthly = hist.resample('ME').last()
            price_history = [
                {"date": str(idx.date()), "close": round(float(row['Close']), 2)}
                for idx, row in monthly.iterrows()
            ]

        # 直近52週の高値・安値
        hist_52w = stock.history(period="1y")
        week52_high = float(hist_52w['High'].max()) if not hist_52w.empty else None
        week52_low = float(hist_52w['Low'].min()) if not hist_52w.empty else None

        result = {
            "ticker": formatted,
            "original_ticker": ticker,
            "name": info.get("longName") or info.get("shortName", ticker),
            "sector": info.get("sector", "N/A"),
            "industry": info.get("industry", "N/A"),
            "country": info.get("country", "N/A"),
            "currency": info.get("currency", "JPY"),
            "current_price": info.get("currentPrice") or info.get("regularMarketPrice"),
            "market_cap": info.get("marketCap"),
            "pe_ratio": info.get("trailingPE") or info.get("forwardPE"),
            "pbr": info.get("priceToBook"),
            "roe": info.get("returnOnEquity"),
            "roa": info.get("returnOnAssets"),
            "dividend_yield": info.get("dividendYield"),
            "dividend_rate": info.get("dividendRate"),
            "eps": info.get("trailingEps"),
            "book_value": info.get("bookValue"),
            "revenue": info.get("totalRevenue"),
            "net_income": info.get("netIncomeToCommon"),
            "gross_margins": info.get("grossMargins"),
            "operating_margins": info.get("operatingMargins"),
            "profit_margins": info.get("profitMargins"),
            "total_debt": info.get("totalDebt"),
            "total_cash": info.get("totalCash"),
            "equity": info.get("totalStockholderEquity") or info.get("bookValue"),
            "debt_to_equity": info.get("debtToEquity"),
            "current_ratio": info.get("currentRatio"),
            "quick_ratio": info.get("quickRatio"),
            "beta": info.get("beta"),
            "week52_high": week52_high,
            "week52_low": week52_low,
            "avg_volume": info.get("averageVolume"),
            "shares_outstanding": info.get("sharesOutstanding"),
            "float_shares": info.get("floatShares"),
            "description": info.get("longBusinessSummary", ""),
            "website": info.get("website", ""),
            "employees": info.get("fullTimeEmployees"),
            "price_history": price_history,
            "cashflow": cf_data,
            # 自己資本比率の推定
            "equity_ratio": _calc_equity_ratio(info),
        }
        return result
    except Exception as e:
        return {"error": str(e), "ticker": formatted}


def _calc_equity_ratio(info: dict) -> Optional[float]:
    """自己資本比率を推定"""
    try:
        total_assets = info.get("totalAssets")
        equity = info.get("totalStockholderEquity") or info.get("bookValue")
        shares = info.get("sharesOutstanding")
        
        if total_assets and equity:
            if total_assets > 0:
                return equity / total_assets
        # book_value * shares / total_assetsで推定
        if equity and shares and total_assets and total_assets > 0:
            return (equity * shares) / total_assets
    except Exception:
        pass
    return None


def search_news(query: str, max_results: int = 10) -> list:
    """ニュース検索（Google News RSS + DuckDuckGo）"""
    articles = []
    
    # Google News RSS
    try:
        import urllib.parse
        encoded = urllib.parse.quote(query)
        url = f"https://news.google.com/rss/search?q={encoded}&hl=ja&gl=JP&ceid=JP:ja"
        headers = {"User-Agent": "Mozilla/5.0 (compatible; StockAnalyzer/1.0)"}
        resp = requests.get(url, headers=headers, timeout=10)
        if resp.status_code == 200:
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(resp.content, 'xml')
            items = soup.find_all('item')[:max_results]
            for item in items:
                title = item.find('title')
                pub_date = item.find('pubDate')
                link = item.find('link')
                description = item.find('description')
                
                articles.append({
                    "title": title.text if title else "",
                    "url": link.text if link else "",
                    "published": pub_date.text if pub_date else "",
                    "snippet": _clean_html(description.text[:300] if description else ""),
                    "source": "Google News"
                })
    except Exception as e:
        pass

    return articles[:max_results]


def _clean_html(text: str) -> str:
    """HTMLタグを除去"""
    import re
    clean = re.compile('<.*?>')
    return re.sub(clean, '', text).strip()


def analyze_with_ai(stock_data: dict, news_articles: list, api_key: str, base_url: str) -> dict:
    """OpenAI APIを使って総合分析・予測を生成"""
    
    # 財務サマリーを作成
    cf = stock_data.get("cashflow", {})
    operating_cf = cf.get("operating_cf")
    investing_cf = cf.get("investing_cf")
    financing_cf = cf.get("financing_cf")
    
    cf_summary = ""
    if operating_cf:
        cf_summary = f"""
キャッシュフロー:
- 営業CF: {_fmt_num(operating_cf)}
- 投資CF: {_fmt_num(investing_cf)}
- 財務CF: {_fmt_num(financing_cf)}
- フリーCF (営業+投資): {_fmt_num(cf.get('free_cf'))}
- ネットCF (営業+投資+財務): {_fmt_num(cf.get('net_cf'))}
"""

    # ニュースサマリー
    news_summary = ""
    if news_articles:
        news_lines = []
        for i, a in enumerate(news_articles[:8], 1):
            pub = a.get("published", "")[:16] if a.get("published") else ""
            news_lines.append(f"{i}. [{pub}] {a.get('title','')}")
            if a.get("snippet"):
                news_lines.append(f"   概要: {a.get('snippet','')[:150]}")
        news_summary = "\n".join(news_lines)

    prompt = f"""あなたは株式アナリストです。以下の情報をもとに、詳細な株式分析レポートを日本語で作成してください。

【銘柄情報】
銘柄名: {stock_data.get('name', 'N/A')} ({stock_data.get('ticker', 'N/A')})
セクター: {stock_data.get('sector', 'N/A')} / 業種: {stock_data.get('industry', 'N/A')}
現在株価: {_fmt_price(stock_data.get('current_price'), stock_data.get('currency','JPY'))}
時価総額: {_fmt_num(stock_data.get('market_cap'))}
PER: {_fmt_ratio(stock_data.get('pe_ratio'))}
PBR: {_fmt_ratio(stock_data.get('pbr'))}
ROE: {_fmt_pct(stock_data.get('roe'))}
ROA: {_fmt_pct(stock_data.get('roa'))}
配当利回り: {_fmt_pct(stock_data.get('dividend_yield'))}
自己資本比率: {_fmt_pct(stock_data.get('equity_ratio'))}
営業利益率: {_fmt_pct(stock_data.get('operating_margins'))}
純利益率: {_fmt_pct(stock_data.get('profit_margins'))}
ベータ値: {_fmt_ratio(stock_data.get('beta'))}
52週高値: {_fmt_price(stock_data.get('week52_high'), stock_data.get('currency','JPY'))}
52週安値: {_fmt_price(stock_data.get('week52_low'), stock_data.get('currency','JPY'))}
{cf_summary}
事業概要: {stock_data.get('description', 'N/A')[:500] if stock_data.get('description') else 'N/A'}

【最新ニュース】
{news_summary if news_summary else "ニュース情報なし"}

【分析タスク】
以下の全項目を必ず含む、詳細な分析レポートをJSON形式で返してください:

{{
  "overall_rating": "強気/やや強気/中立/やや弱気/弱気",
  "rating_reason": "総合評価の理由（3-4文）",
  "strengths": ["強み1", "強み2", "強み3"],
  "weaknesses": ["弱み1", "弱み2", "弱み3"],
  "opportunities": ["機会1", "機会2"],
  "threats": ["脅威1", "脅威2"],
  "world_situation_impact": "昨今の世界情勢がこの銘柄に与える影響（3-5文）",
  "financial_analysis": "財務状況の詳細分析（3-5文）",
  "competitive_advantage": "競合優位性の分析（3-5文）",
  "news_impact": "最新ニュースが株価に与える影響分析（3-4文）",
  "price_forecast": {{
    "upside": {{
      "6months": {{"price": 数値, "reason": "理由"}},
      "1year": {{"price": 数値, "reason": "理由"}},
      "3years": {{"price": 数値, "reason": "理由"}},
      "5years": {{"price": 数値, "reason": "理由"}}
    }},
    "downside": {{
      "6months": {{"price": 数値, "reason": "理由"}},
      "1year": {{"price": 数値, "reason": "理由"}},
      "3years": {{"price": 数値, "reason": "理由"}},
      "5years": {{"price": 数値, "reason": "理由"}}
    }}
  }},
  "investment_horizon": "短期/中期/長期のどれに適しているか",
  "key_risks": ["リスク1", "リスク2", "リスク3"],
  "catalysts": ["株価上昇のカタリスト1", "カタリスト2"],
  "similar_stocks_criteria": "類似銘柄を探す際のキーワード・業種・ビジネスモデル（カンマ区切り）"
}}

重要: 必ずJSON形式のみで返してください。現在株価を基準に上振れ・下振れの株価予測を具体的な数値で示してください。"""

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }
    
    payload = {
        "model": "gpt-4o",
        "messages": [
            {"role": "system", "content": "あなたは経験豊富な株式アナリストです。財務データとニュースを基に客観的な分析を行います。"},
            {"role": "user", "content": prompt}
        ],
        "temperature": 0.3,
        "response_format": {"type": "json_object"}
    }
    
    resp = requests.post(
        f"{base_url}/chat/completions",
        headers=headers,
        json=payload,
        timeout=60
    )
    resp.raise_for_status()
    
    content = resp.json()["choices"][0]["message"]["content"]
    return json.loads(content)


def screen_similar_stocks(base_stock: dict, analysis: dict, api_key: str, base_url: str) -> dict:
    """類似銘柄をスクリーニング（財務条件付き）"""
    
    sector = base_stock.get("sector", "")
    industry = base_stock.get("industry", "")
    country = base_stock.get("country", "Japan")
    keywords = analysis.get("similar_stocks_criteria", f"{sector},{industry}")
    
    prompt = f"""以下の銘柄と類似したビジネスモデルを持つ日本株・米国株の銘柄を提案してください。

【基準銘柄】
名前: {base_stock.get('name')}
セクター: {sector}
業種: {industry}
ビジネスモデルキーワード: {keywords}

【スクリーニング条件】
以下の条件を満たす候補銘柄を探してください:
1. 高配当（配当利回り2%以上が望ましい）
2. PER 17倍以下
3. PBR 1.0倍以下
4. 自己資本比率 60%以上
5. 営業CFがプラス
6. 営業CF + 投資CF + 財務CF がプラス（純CF黒字）
7. 基準銘柄と類似したビジネスモデル

以下のJSON形式で、条件を満たす可能性が高い銘柄を5-8銘柄提案してください:
{{
  "candidates": [
    {{
      "ticker": "銘柄コード（日本株は4桁.T形式）",
      "name": "銘柄名",
      "reason": "類似している理由・特徴（2-3文）",
      "expected_strengths": "財務的な強みの予測"
    }}
  ],
  "screening_comment": "スクリーニング条件に関するコメント"
}}

JSONのみ返してください。"""

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }
    
    payload = {
        "model": "gpt-4o",
        "messages": [
            {"role": "system", "content": "あなたは株式スクリーニングの専門家です。"},
            {"role": "user", "content": prompt}
        ],
        "temperature": 0.2,
        "response_format": {"type": "json_object"}
    }
    
    resp = requests.post(
        f"{base_url}/chat/completions",
        headers=headers,
        json=payload,
        timeout=45
    )
    resp.raise_for_status()
    
    content = resp.json()["choices"][0]["message"]["content"]
    candidates_data = json.loads(content)
    
    # 各候補銘柄の実際の財務データを取得して条件チェック
    verified_candidates = []
    screening_results = []
    
    for candidate in candidates_data.get("candidates", [])[:8]:
        ticker = candidate.get("ticker", "")
        if not ticker:
            continue
        
        time.sleep(0.3)  # レート制限対策
        stock_data = get_stock_info(ticker)
        
        if "error" in stock_data:
            # データ取得できなかった場合も候補として表示
            screening_results.append({
                **candidate,
                "data_available": False,
                "passes_screen": None,
                "actual_data": {}
            })
            continue
        
        # スクリーニング条件チェック
        checks = _run_screening_checks(stock_data)
        passes = sum(checks.values()) >= 3  # 6条件中3つ以上クリア
        
        screening_results.append({
            **candidate,
            "data_available": True,
            "passes_screen": passes,
            "screening_checks": checks,
            "actual_data": {
                "current_price": stock_data.get("current_price"),
                "currency": stock_data.get("currency", "JPY"),
                "pe_ratio": stock_data.get("pe_ratio"),
                "pbr": stock_data.get("pbr"),
                "dividend_yield": stock_data.get("dividend_yield"),
                "equity_ratio": stock_data.get("equity_ratio"),
                "operating_margins": stock_data.get("operating_margins"),
                "cashflow": stock_data.get("cashflow", {}),
                "market_cap": stock_data.get("market_cap"),
            }
        })
        
        if passes:
            verified_candidates.append(screening_results[-1])
    
    return {
        "verified_candidates": verified_candidates,
        "all_candidates": screening_results,
        "screening_comment": candidates_data.get("screening_comment", ""),
        "total_checked": len(screening_results),
        "total_passed": len(verified_candidates)
    }


def _run_screening_checks(stock_data: dict) -> dict:
    """スクリーニング条件をチェック"""
    cf = stock_data.get("cashflow", {})
    operating_cf = cf.get("operating_cf", 0) or 0
    investing_cf = cf.get("investing_cf", 0) or 0
    financing_cf = cf.get("financing_cf", 0) or 0
    net_cf = operating_cf + investing_cf + financing_cf
    
    dy = stock_data.get("dividend_yield")
    pe = stock_data.get("pe_ratio")
    pbr = stock_data.get("pbr")
    equity_ratio = stock_data.get("equity_ratio")
    
    return {
        "high_dividend": bool(dy and dy >= 0.02),
        "low_per": bool(pe and pe <= 17),
        "low_pbr": bool(pbr and pbr <= 1.0),
        "high_equity_ratio": bool(equity_ratio and equity_ratio >= 0.6),
        "positive_operating_cf": bool(operating_cf > 0),
        "positive_net_cf": bool(net_cf > 0),
    }


# ユーティリティ関数
def _fmt_num(val) -> str:
    if val is None:
        return "N/A"
    try:
        v = float(val)
        if abs(v) >= 1e12:
            return f"{v/1e12:.2f}兆"
        elif abs(v) >= 1e8:
            return f"{v/1e8:.2f}億"
        elif abs(v) >= 1e4:
            return f"{v/1e4:.1f}万"
        else:
            return f"{v:,.0f}"
    except:
        return str(val)


def _fmt_price(val, currency="JPY") -> str:
    if val is None:
        return "N/A"
    try:
        v = float(val)
        if currency == "JPY":
            return f"¥{v:,.0f}"
        else:
            return f"${v:,.2f}"
    except:
        return str(val)


def _fmt_ratio(val) -> str:
    if val is None:
        return "N/A"
    try:
        return f"{float(val):.2f}x"
    except:
        return str(val)


def _fmt_pct(val) -> str:
    if val is None:
        return "N/A"
    try:
        v = float(val)
        if abs(v) < 1:
            return f"{v*100:.1f}%"
        else:
            return f"{v:.1f}%"
    except:
        return str(val)
