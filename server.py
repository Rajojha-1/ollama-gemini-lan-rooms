import asyncio
import base64
import json
import os
import socket
import subprocess
import time
import uuid
from typing import Dict, List, Set, Optional
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
import httpx
import uvicorn

PORT = 8080
OLLAMA_URL = "http://127.0.0.1:11434"

# Global Config / Keys
CONFIG_FILE = os.path.join(os.path.dirname(__file__), "config.json")

def load_config() -> dict:
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r") as f:
                return json.load(f)
        except Exception:
            pass
    return {"gemini_api_key": os.environ.get("GEMINI_API_KEY", "")}

def save_config(cfg: dict):
    with open(CONFIG_FILE, "w") as f:
        json.dump(cfg, f, indent=2)

server_config = load_config()

def get_local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
    except Exception:
        ip = '127.0.0.1'
    finally:
        s.close()
    return ip

def is_ollama_running():
    import urllib.request
    try:
        with urllib.request.urlopen(f"{OLLAMA_URL}/api/version", timeout=1.5) as res:
            return res.status == 200
    except Exception:
        return False

def ensure_ollama():
    if is_ollama_running():
        return True
    print("[*] Starting Ollama in background...")
    env = os.environ.copy()
    env["OLLAMA_HOST"] = "0.0.0.0:11434"
    env["OLLAMA_ORIGINS"] = "*"
    try:
        subprocess.Popen(["ollama", "serve"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(15):
            time.sleep(1)
            if is_ollama_running():
                print("[+] Ollama started!")
                return True
    except Exception as e:
        print(f"[-] Could not start Ollama: {e}")
    return False

# Room & Context Management
class Room:
    def __init__(self, room_id: str, name: str):
        self.room_id = room_id
        self.name = name
        # Each message: {"id": str, "user": str, "role": "user"|"assistant", "content": str, "image": str|None, "timestamp": float}
        self.history: List[dict] = []
        self.connections: Set[WebSocket] = set()
        self.users: Dict[str, str] = {} # socket_id -> username

    def get_ollama_context(self, max_messages: int = 40) -> List[dict]:
        messages = [
            {
                "role": "system",
                "content": (
                    f"You are an assistant in a collaborative room named '{self.name}'. "
                    "Multiple users participate in this conversation. Remember what users have discussed. "
                    "Address users by name when appropriate. Always format answers with clean Markdown, code fences with language tags, lists, and bold text."
                )
            }
        ]
        recent = self.history[-max_messages:]
        for msg in recent:
            if msg["role"] == "user":
                messages.append({
                    "role": "user",
                    "content": f"[{msg['user']}]: {msg['content']}"
                })
            elif msg["role"] == "assistant":
                messages.append({
                    "role": "assistant",
                    "content": msg["content"]
                })
        return messages

    def get_gemini_contents(self, latest_user: str, latest_text: str, latest_image: Optional[str] = None, max_messages: int = 20) -> tuple[dict, list]:
        system_instruction = {
            "parts": [{
                "text": (
                    f"You are an intelligent assistant in a collaborative group room named '{self.name}'. "
                    "Always format your responses with structured, rich Markdown: use bold headings, bullet points, clean tables, and markdown code blocks with language identifiers. "
                    "Multiple people may chat here. Address users by name when relevant."
                )
            }]
        }
        contents = []
        recent = self.history[-max_messages:]
        for msg in recent[:-1]:
            role = "user" if msg["role"] == "user" else "model"
            text_prefix = f"[{msg['user']}]: " if role == "user" else ""
            contents.append({
                "role": role,
                "parts": [{"text": f"{text_prefix}{msg['content']}"}]
            })

        current_parts = []
        if latest_image and latest_image.startswith("data:"):
            try:
                header, b64_data = latest_image.split(",", 1)
                mime = header.split(";")[0].split(":")[1]
                current_parts.append({
                    "inlineData": {
                        "mimeType": mime,
                        "data": b64_data
                    }
                })
            except Exception as e:
                print("Error parsing image for Gemini:", e)

        current_parts.append({"text": f"[{latest_user}]: {latest_text}"})
        contents.append({
            "role": "user",
            "parts": current_parts
        })

        clean_contents = []
        last_role = None
        for item in contents:
            if not clean_contents and item["role"] != "user":
                continue
            if item["role"] == last_role and clean_contents:
                clean_contents[-1]["parts"].extend(item["parts"])
            else:
                clean_contents.append(item)
                last_role = item["role"]

        if not clean_contents:
            clean_contents = [{"role": "user", "parts": current_parts}]

        return system_instruction, clean_contents

    async def broadcast(self, data: dict, exclude: WebSocket = None):
        msg_str = json.dumps(data)
        to_remove = set()
        for conn in list(self.connections):
            if conn != exclude:
                try:
                    await conn.send_text(msg_str)
                except Exception:
                    to_remove.add(conn)
        for conn in to_remove:
            self.connections.discard(conn)

class RoomManager:
    def __init__(self):
        self.rooms: Dict[str, Room] = {}
        self.get_or_create_room("general", "General Chat")
        self.get_or_create_room("vision-ai", "Vision & Images")
        self.get_or_create_room("tech", "Tech & Coding")

    def get_or_create_room(self, room_id: str, name: str = None) -> Room:
        clean_id = room_id.strip().lower().replace(" ", "-")
        if clean_id not in self.rooms:
            disp_name = name or clean_id.capitalize()
            self.rooms[clean_id] = Room(clean_id, disp_name)
        return self.rooms[clean_id]

    def list_rooms(self) -> List[dict]:
        return [
            {
                "id": r.room_id,
                "name": r.name,
                "users_count": len(r.connections),
                "messages_count": len(r.history)
            }
            for r in self.rooms.values()
        ]

room_manager = RoomManager()

# FastAPI App
app = FastAPI(title="Ollama & Gemini LAN Room Hub")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("startup")
async def startup_event():
    ensure_ollama()

@app.get("/", response_class=HTMLResponse)
async def serve_index():
    index_path = os.path.join(os.path.dirname(__file__), "index.html")
    with open(index_path, "r", encoding="utf-8") as f:
        return f.read()

# Serve static JS and CSS locally for 100% offline support
@app.get("/marked.min.js")
async def get_marked():
    return FileResponse(os.path.join(os.path.dirname(__file__), "marked.min.js"), media_type="application/javascript")

@app.get("/highlight.min.js")
async def get_hljs():
    return FileResponse(os.path.join(os.path.dirname(__file__), "highlight.min.js"), media_type="application/javascript")

@app.get("/github-dark.min.css")
async def get_css():
    return FileResponse(os.path.join(os.path.dirname(__file__), "github-dark.min.css"), media_type="text/css")

@app.get("/api/info")
async def get_info():
    local_ip = get_local_ip()
    has_gemini = bool(server_config.get("gemini_api_key"))
    return {
        "local_ip": local_ip,
        "port": PORT,
        "ollama_running": is_ollama_running(),
        "has_gemini_key": has_gemini,
        "web_url": f"http://{local_ip}:{PORT}"
    }

@app.post("/api/settings")
async def update_settings(payload: dict):
    key = payload.get("gemini_api_key", "").strip()
    server_config["gemini_api_key"] = key
    save_config(server_config)
    return {"status": "ok", "has_gemini_key": bool(key)}

@app.get("/api/rooms")
async def get_rooms():
    return room_manager.list_rooms()

@app.post("/api/rooms")
async def create_room(payload: dict):
    name = payload.get("name", "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Room name required")
    room_id = payload.get("id") or name.lower().replace(" ", "-")
    room = room_manager.get_or_create_room(room_id, name)
    return {"id": room.room_id, "name": room.name}

@app.delete("/api/rooms/{room_id}/history")
async def clear_room_history(room_id: str):
    room = room_manager.rooms.get(room_id)
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")
    room.history.clear()
    await room.broadcast({"type": "history_cleared"})
    return {"status": "cleared", "room_id": room_id}

@app.get("/api/tags")
async def get_tags():
    models = []
    # Gemini models first
    models.append({"name": "✨ Gemini 3 Flash (Vision & Cloud)", "provider": "gemini", "value": "gemini-3-flash-preview"})
    models.append({"name": "✨ Gemini 3.8 Flash (Vision & Cloud)", "provider": "gemini", "value": "gemini-3.8-flash"})
    # Ollama models
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(f"{OLLAMA_URL}/api/tags")
            data = resp.json()
            for m in data.get("models", []):
                models.append({"name": f"🦙 {m['name']} (Local)", "provider": "ollama", "value": m["name"]})
    except Exception:
        models.append({"name": "🦙 llama3.2 (Local)", "provider": "ollama", "value": "llama3.2"})
    return {"models": models}

# WebSocket Endpoint for Shared Room Chat
@app.websocket("/ws/{room_id}")
async def websocket_endpoint(websocket: WebSocket, room_id: str):
    await websocket.accept()
    query_params = dict(websocket.query_params)
    username = query_params.get("user", "Anonymous").strip() or "Anonymous"
    conn_id = str(uuid.uuid4())

    room = room_manager.get_or_create_room(room_id)
    room.connections.add(websocket)
    room.users[conn_id] = username

    # Send room history & active participants
    await websocket.send_text(json.dumps({
        "type": "init",
        "room_id": room.room_id,
        "room_name": room.name,
        "history": room.history,
        "online_count": len(room.connections),
        "users": list(room.users.values())
    }))

    # Notify others
    await room.broadcast({
        "type": "user_joined",
        "user": username,
        "online_count": len(room.connections)
    }, exclude=websocket)

    try:
        while True:
            text = await websocket.receive_text()
            data = json.loads(text)
            action = data.get("action")

            if action == "chat":
                user_msg = data.get("content", "").strip()
                image_data = data.get("image") # base64 data url or None
                requested_model = data.get("model", "llama3.2")
                custom_api_key = data.get("api_key", "").strip()

                if not user_msg and not image_data:
                    continue

                msg_id = str(uuid.uuid4())
                user_record = {
                    "id": msg_id,
                    "user": username,
                    "role": "user",
                    "content": user_msg or "(Sent an image)",
                    "image": image_data,
                    "timestamp": time.time()
                }

                # Store & broadcast user's message + image
                room.history.append(user_record)
                await room.broadcast({
                    "type": "message",
                    "message": user_record
                })

                # Decide provider: Gemini or Ollama
                # If an image is provided OR user selected a gemini model -> Use Gemini!
                use_gemini = bool(image_data) or "gemini" in requested_model.lower()
                ai_model_name = "gemini-3-flash-preview" if ("gemini" not in requested_model.lower() and use_gemini) else requested_model

                ai_msg_id = str(uuid.uuid4())
                display_model = f"✨ Gemini ({ai_model_name})" if use_gemini else f"🦙 Ollama ({requested_model})"

                await room.broadcast({
                    "type": "ai_start",
                    "msg_id": ai_msg_id,
                    "model": display_model,
                    "reply_to": username
                })

                full_ai_response = ""

                if use_gemini:
                    # GEMINI API STREAMING
                    gemini_key = custom_api_key or server_config.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY", "")
                    if not gemini_key:
                        err_text = "⚠️ **Gemini API Key missing!** Please click the '🔑 API Key' button in the top menu and enter your Google AI Studio key to analyze images."
                        await room.broadcast({
                            "type": "ai_done",
                            "msg_id": ai_msg_id,
                            "full_content": err_text
                        })
                        continue

                    system_instruction, contents = room.get_gemini_contents(username, user_msg, image_data)
                    gemini_url = f"https://generativelanguage.googleapis.com/v1beta/models/{ai_model_name}:streamGenerateContent?alt=sse&key={gemini_key}"

                    try:
                        async with httpx.AsyncClient(timeout=180.0) as client:
                            payload = {
                                "systemInstruction": system_instruction,
                                "contents": contents
                            }
                            async with client.stream("POST", gemini_url, json=payload) as resp:
                                if resp.status_code != 200:
                                    err_json = await resp.aread()
                                    full_ai_response = f"Gemini Error ({resp.status_code}): {err_json.decode('utf-8', errors='ignore')}"
                                else:
                                    async for line in resp.aiter_lines():
                                        if line.startswith("data: "):
                                            try:
                                                chunk_json = json.loads(line[6:])
                                                candidates = chunk_json.get("candidates", [])
                                                if candidates:
                                                    parts = candidates[0].get("content", {}).get("parts", [])
                                                    for part in parts:
                                                        delta = part.get("text", "")
                                                        if delta:
                                                            full_ai_response += delta
                                                            await room.broadcast({
                                                                "type": "ai_chunk",
                                                                "msg_id": ai_msg_id,
                                                                "delta": delta
                                                            })
                                            except Exception:
                                                pass

                        if not full_ai_response:
                            full_ai_response = "I couldn't generate a response for this image."

                    except Exception as e:
                        full_ai_response = f"Connection Error to Gemini: {str(e)}"

                else:
                    # OLLAMA API STREAMING
                    context_messages = room.get_ollama_context()
                    try:
                        async with httpx.AsyncClient(timeout=300.0) as client:
                            async with client.stream(
                                "POST",
                                f"{OLLAMA_URL}/api/chat",
                                json={
                                    "model": requested_model,
                                    "messages": context_messages,
                                    "stream": True
                                }
                            ) as resp:
                                async for line in resp.aiter_lines():
                                    if not line:
                                        continue
                                    try:
                                        chunk_data = json.loads(line)
                                        delta = chunk_data.get("message", {}).get("content", "")
                                        if delta:
                                            full_ai_response += delta
                                            await room.broadcast({
                                                "type": "ai_chunk",
                                                "msg_id": ai_msg_id,
                                                "delta": delta
                                            })
                                    except Exception:
                                        pass
                    except Exception as e:
                        full_ai_response = f"Error from Ollama: {str(e)}"

                # Save AI response to history
                ai_record = {
                    "id": ai_msg_id,
                    "user": display_model,
                    "role": "assistant",
                    "content": full_ai_response,
                    "image": None,
                    "timestamp": time.time()
                }
                room.history.append(ai_record)

                await room.broadcast({
                    "type": "ai_done",
                    "msg_id": ai_msg_id,
                    "full_content": full_ai_response
                })

    except WebSocketDisconnect:
        pass
    finally:
        room.connections.discard(websocket)
        room.users.pop(conn_id, None)
        await room.broadcast({
            "type": "user_left",
            "user": username,
            "online_count": len(room.connections)
        })

def run():
    local_ip = get_local_ip()
    print("=" * 65)
    print("   Ollama + Gemini Vision Multi-User Hub")
    print("=" * 65)
    print(f"[*] Access on this machine:  http://localhost:{PORT}")
    print(f"[*] Access on ANY device:   http://{local_ip}:{PORT}")
    print("=" * 65)
    print("Features: Image Upload, Gemini Multimodal, Local Ollama, Shared Rooms.")
    print("Press Ctrl+C to stop.\n")
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="warning")

if __name__ == "__main__":
    run()
