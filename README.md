# ⚡ Ollama & Gemini LAN Room Hub

A collaborative, multi-device AI chat hub for your local network (LAN). Run local models (like **Llama 3.2**) via Ollama and cloud vision models via **Google Gemini API**, and let any device on your Wi-Fi (phones, tablets, laptops) join **collaborative chatrooms with shared context memory**!

---

## 🌟 Key Features

- **🌐 Local Network Access**: Query Ollama and Gemini from any phone or PC on the same Wi-Fi by visiting `http://<YOUR_IP>:8080`.
- **💬 Collaborative Chatrooms**: Multiple users can join rooms (e.g. `#general`, `#vision-ai`, `#tech`) or create custom rooms (`+ Room`).
- **🧠 Shared Room Context**: Conversation context is maintained per room. Follow-ups from different devices all share the room's memory.
- **🔒 Isolated Memory**: Topics discussed in `#general` do not bleed into other rooms.
- **🖼️ Multimodal Vision (Google Gemini API)**: Attach or paste images (`Ctrl+V` or camera/gallery on phones). The server automatically routes images to Gemini Vision with real-time streaming.
- **📝 ChatGPT-Style Markdown & Code Blocks**:
  - Full GitHub-Flavored Markdown (GFM) support.
  - Syntax highlighting for 50+ languages with language headers.
  - 1-Click **"Copy code"** button with animation (`✓ Copied!`).
  - 1-Click **"Copy message"** action bar.
- **⚡ Real-Time Streaming (WebSockets)**: Responses stream token-by-token simultaneously to every member in the room.
- **📦 100% Offline Static Assets**: `marked.js`, `highlight.js`, and themes are packaged locally for instant rendering.

---

## 🚀 Quick Start

### 1. Prerequisites
- Python 3.10+
- [Ollama](https://ollama.com/) (installed and running)
- Any Ollama model downloaded (e.g., `ollama pull llama3.2`)
- *(Optional)* [Google AI Studio Gemini API Key](https://aistudio.google.com/app/apikey) for image vision support.

### 2. Installation
Clone the repository:
```bash
git clone https://github.com/Rajojha-1/ollama-gemini-lan-rooms.git
cd ollama-gemini-lan-rooms
```

Install dependencies:
```bash
pip install -r requirements.txt
```

### 3. Run
On Windows:
Double-click **`start.bat`** (or run in terminal):
```bash
python server.py
```

### 4. Open & Share
- On the host machine: `http://localhost:8080`
- On any mobile phone, tablet, or laptop on the same Wi-Fi:
  ```text
  http://<YOUR_LOCAL_IP>:8080
  ```
  *(The exact LAN IP is displayed in the console when `server.py` starts)*.

---

## ⚙️ Configuration

### Gemini API Key (for Image Analysis)
You can set your Gemini API key in any of the following ways:
1. **In the Web UI**: Click the **`🔑 API Key`** button in the top navigation bar.
2. **Environment Variable**: Set `GEMINI_API_KEY=your_key_here`.
3. **Config File**: Copy `config.example.json` to `config.json` and insert your key:
   ```json
   {
     "gemini_api_key": "YOUR_KEY_HERE"
   }
   ```

---

## 🏗️ Architecture

```
📱 Phone A (Wi-Fi)  \
💻 Laptop B (Wi-Fi)  -- [WebSocket /ws/{room_id}] --> FastAPI Hub (Port 8080)
📱 Tablet C (Wi-Fi) /                                     |
                                                          +---> Local Ollama (Port 11434) [Text Chat]
                                                          |
                                                          +---> Google Gemini API [Vision & Multimodal]
```

---

## 📄 License
MIT License. Feel free to use and modify for your personal or team projects!
