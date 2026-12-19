from fastapi import APIRouter, Request

from backend.services.research import load_stock_research


router = APIRouter(prefix="/api/research")


@router.get("/stocks/{symbol}")
async def stock_research(symbol: str, request: Request) -> dict:
    return load_stock_research(request.app.state.output_dir, symbol)
