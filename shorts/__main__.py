"""Starts the program: python -m shorts"""

import threading
import webbrowser

import uvicorn

HOST, PORT = "127.0.0.1", 8010

if __name__ == "__main__":
    threading.Timer(1.5, webbrowser.open, [f"http://{HOST}:{PORT}"]).start()
    uvicorn.run("shorts.web:app", host=HOST, port=PORT, log_level="warning")
