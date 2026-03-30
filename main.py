"""
株式分析API - FastAPI バックエンド
"""
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import Optional
import os
import time
import json

from stock_analyzer import (
    get_stock_info, search_news, analyze_with_ai,
    screen_similar_stocks, format_ticker
)

app = FastAPI(title="株式分析ツール API", version="1.0.0")

# CORS設定
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# フロントエンドの静的ファイルを配信
frontend_build = os.path.join(os.path.dirname(__file__), "../frontend/dist")
if os.path.exists(frontend_build):
    app.mount("/assets", StaticFiles(directory=f"{frontend_build}/assets"), name="assets")
    app.mount("/static", StaticFiles(directory=frontend_build), name="static_root")


class AnalyzeRequest(BaseModel):
    ticker: str
    api_key: str
    base_url: str = "https://api.openai.com/v1"


class ConfigRequest(BaseModel):
    api_key: str
    base_url: str = "https://api.openai.com/v1"


@app.get("/api/health")
async def health():
    return {"status": "ok", "timestamp": time.time()}


@app.post("/api/analyze")
async def analyze_stock(request: AnalyzeRequest):
    """株式の総合分析を実行"""
    ticker = request.ticker.strip()
    if not ticker:
        raise HTTPException(status_code=400, detail="銘柄コードを入力してください")
    
    try:
        # 1. 株式データ取得
        stock_data = get_stock_info(ticker)
        if "error" in stock_data and not stock_data.get("name"):
            raise HTTPException(
                status_code=404,
                detail=f"銘柄データを取得できませんでした: {stock_data.get('error', '不明なエラー')}"
            )
        
        # 2. ニュース検索
        name = stock_data.get("name", ticker)
        search_query = f"{name} 株価 業績 ニュース"
        news_articles = search_news(search_query, max_results=10)
        
        # 英語でも検索
        if stock_data.get("country") != "Japan":
            en_query = f"{name} stock news earnings"
            en_news = search_news(en_query, max_results=5)
            news_articles = (news_articles + en_news)[:12]
        
        # 3. AI分析
        analysis = analyze_with_ai(
            stock_data, news_articles,
            request.api_key, request.base_url
        )
        
        return {
            "success": True,
            "stock_data": stock_data,
            "news": news_articles,
            "analysis": analysis
        }
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"分析中にエラーが発生しました: {str(e)}")


@app.post("/api/similar-stocks")
async def find_similar_stocks(request: AnalyzeRequest):
    """類似銘柄のスクリーニング"""
    ticker = request.ticker.strip()
    if not ticker:
        raise HTTPException(status_code=400, detail="銘柄コードを入力してください")
    
    try:
        # 基本データ取得
        stock_data = get_stock_info(ticker)
        if "error" in stock_data and not stock_data.get("name"):
            raise HTTPException(status_code=404, detail="銘柄データを取得できませんでした")
        
        # AI分析（類似銘柄候補生成用）
        name = stock_data.get("name", ticker)
        news_articles = search_news(f"{name} 株価", max_results=5)
        analysis = analyze_with_ai(
            stock_data, news_articles,
            request.api_key, request.base_url
        )
        
        # 類似銘柄スクリーニング
        similar = screen_similar_stocks(
            stock_data, analysis,
            request.api_key, request.base_url
        )
        
        return {
            "success": True,
            "base_stock": {
                "ticker": stock_data.get("ticker"),
                "name": stock_data.get("name"),
                "sector": stock_data.get("sector"),
                "industry": stock_data.get("industry"),
            },
            "similar_stocks": similar
        }
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"類似銘柄検索中にエラー: {str(e)}")


@app.get("/api/quick-info")
async def quick_info(ticker: str = Query(..., description="銘柄コード")):
    """銘柄の簡易情報を取得（APIキー不要）"""
    try:
        data = get_stock_info(ticker)
        if "error" in data:
            raise HTTPException(status_code=404, detail=data["error"])
        return {"success": True, "data": data}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/news")
async def get_news(query: str = Query(..., description="検索クエリ")):
    """ニュース検索"""
    try:
        articles = search_news(query, max_results=10)
        return {"success": True, "articles": articles, "count": len(articles)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ルートとSPAフォールバック
@app.get("/")
async def serve_root():
    index_path = os.path.join(frontend_build, "index.html")
    if os.path.exists(index_path):
        return FileResponse(index_path, media_type="text/html")
    return {"message": "株式分析API is running. Access /docs for API docs."}

@app.get("/{full_path:path}")
async def serve_spa(full_path: str):
    # 静的ファイルが存在すれば返す
    file_path = os.path.join(frontend_build, full_path)
    if os.path.exists(file_path) and os.path.isfile(file_path):
        return FileResponse(file_path)
    # SPAフォールバック
    index_path = os.path.join(frontend_build, "index.html")
    if os.path.exists(index_path):
        return FileResponse(index_path, media_type="text/html")
    return {"message": "株式分析API is running."}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=False)
