from fastapi import APIRouter, Request


router = APIRouter(prefix="/api/app")


@router.get("/status")
async def app_status(request: Request) -> dict[str, str | bool]:
    return {
        "ok": True,
        "mode": "local",
        "health": "ok",
        "root": str(request.app.state.root),
        "output_dir": str(request.app.state.output_dir),
        "db_path": str(request.app.state.db_path),
    }
