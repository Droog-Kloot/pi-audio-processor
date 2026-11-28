"""Test the local CamillaDSP WebSocket API."""
import json
import websocket

def main():
    ws = websocket.create_connection("ws://127.0.0.1:1234", timeout=5)
    try:
        for command in ("GetVersion", "GetState", "GetCaptureSignalPeak", "GetPlaybackSignalPeak", "GetConfigJson"):
            ws.send(json.dumps(command))
            response = json.loads(ws.recv())
            if command == "GetConfigJson":
                result = response.get(command, {})
                print(command, result.get("result", response))
            else:
                print(command, json.dumps(response))
    finally:
        ws.close()

if __name__ == "__main__":
    main()
