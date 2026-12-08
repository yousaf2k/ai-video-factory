"""
ComfyUI server pool API — the ComfyUI instances behind the generation queue.

CRUD, live status and connection tests for core.comfyui_servers. The default
server is the legacy .env setup: its URL / directories / concurrency are
written back to .env through the same path the Configuration page uses, so
everything that reads those settings and the queue see one consistent server.
"""
import asyncio
import logging
from typing import List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from core import comfyui_servers
from web_ui.backend.api.config_api import apply_env_updates

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/config/comfyui-servers", tags=["config"])


class ServerFields(BaseModel):
    """Editable server fields — only the keys present in the request change."""
    name: Optional[str] = None
    url: Optional[str] = None
    output_dir: Optional[str] = None      # "" = auto-detect
    input_dir: Optional[str] = None       # "" = auto-detect (HTTP upload when unreachable)
    enabled: Optional[bool] = None
    max_concurrent: Optional[int] = None
    asset_types: Optional[List[str]] = None


class ServerTestRequest(BaseModel):
    server_id: Optional[str] = None  # probe a saved server ...
    url: Optional[str] = None        # ... or an unsaved URL straight from the form


def _wake_processor() -> None:
    """Let the queue pick up the changed pool right away (no-op before it starts)."""
    try:
        from web_ui.backend.services.generation_service import get_generation_service
        get_generation_service()._wake_up_processor()
    except Exception as e:
        logger.debug(f"Could not wake the queue processor: {e}")


@router.get("")
async def list_servers():
    """All servers (the env-backed default first) plus the asset type catalog."""
    try:
        return {
            "servers": [server.to_dict() for server in comfyui_servers.load_servers()],
            "default_server_id": comfyui_servers.DEFAULT_SERVER_ID,
            "asset_types": comfyui_servers.asset_type_catalog(),
        }
    except Exception as e:
        logger.error(f"Error listing ComfyUI servers: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to list ComfyUI servers: {str(e)}")


@router.get("/status")
async def servers_status():
    """Live probe of every server — online flag, GPU, queue depth — plus the
    number of items this app currently has running on each."""
    try:
        return {"servers": await asyncio.to_thread(comfyui_servers.server_status)}
    except Exception as e:
        logger.error(f"Error probing ComfyUI servers: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to probe ComfyUI servers: {str(e)}")


@router.post("/test")
async def test_server(request: ServerTestRequest):
    """Probe one server: an unsaved URL from the form (url) or a saved one
    (server_id). Never changes the saved configuration."""
    url = request.url
    if not url and request.server_id:
        server = comfyui_servers.get_server(request.server_id)
        if server is None:
            raise HTTPException(status_code=404, detail=f"ComfyUI server '{request.server_id}' not found")
        url = server.url
    if not url:
        raise HTTPException(status_code=400, detail="Provide a url or a saved server_id")

    info = await asyncio.to_thread(comfyui_servers.probe_server, url)
    return {"url": url, **info}


@router.post("", status_code=201)
async def add_server(fields: ServerFields):
    """Add a server to the pool."""
    if not fields.url:
        raise HTTPException(status_code=400, detail="url is required")
    try:
        server = comfyui_servers.add_server(fields.model_dump(exclude_unset=True))
    except comfyui_servers.ServerAlreadyExists as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Error adding ComfyUI server: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to add ComfyUI server: {str(e)}")

    _wake_processor()
    return server.to_dict()


@router.put("/{server_id}")
async def update_server(server_id: str, fields: ServerFields):
    """Edit a server (partial update). Toggling `enabled` and changing the
    concurrency apply immediately."""
    try:
        server, env_updates = comfyui_servers.update_server(
            server_id, fields.model_dump(exclude_unset=True))
    except KeyError:
        raise HTTPException(status_code=404, detail=f"ComfyUI server '{server_id}' not found")
    except comfyui_servers.ServerAlreadyExists as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Error updating ComfyUI server {server_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to update ComfyUI server: {str(e)}")

    # The default server's URL / directories / concurrency are .env settings
    if env_updates:
        apply_env_updates(env_updates, dict(env_updates))

    _wake_processor()
    return server.to_dict()


@router.delete("/{server_id}")
async def delete_server(server_id: str):
    """Remove a server from the pool. The default server cannot be deleted
    (it is the .env setup) — disable it instead."""
    try:
        comfyui_servers.delete_server(server_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"ComfyUI server '{server_id}' not found")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Error deleting ComfyUI server {server_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to delete ComfyUI server: {str(e)}")

    _wake_processor()
    return {"status": "success", "message": f"ComfyUI server '{server_id}' deleted"}
